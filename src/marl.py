"""Apprentissage multi-agents pour le corridor : IPPO et MAPPO (PPO avec réseaux de neurones, PyTorch).

Un agent par feu. Les agents PARTAGENT le même réseau acteur (l'identifiant de l'agent est dans son observation).

  - IPPO  (Independent PPO) : chaque agent apprend avec SA récompense locale et un critique qui ne voit
                              que SON carrefour. Pas de coordination explicite.
  - MAPPO (Multi-Agent PPO) : récompense d'ÉQUIPE (somme des récompenses locales) et critique CENTRALISÉ
                              qui voit les 3 carrefours pendant l'entraînement. Les agents apprennent à coopérer.
    Dans les deux cas, pendant l'utilisation, chaque feu décide seul avec SA propre observation.

Réseaux (ANN) : acteur et critique = perceptrons multicouches (2 couches cachées de 128 neurones).

Usage :
    python src/marl.py --algo mappo --episodes 100            # entraînement (≈ 1 épisode = 1 heure simulée)
    python src/marl.py --algo ippo  --episodes 100
    python src/marl.py --algo mappo --episodes 100 --resume   # reprendre après une coupure
    python src/marl.py --algo mappo --episodes 2              # test rapide
"""
import argparse
import csv
import glob
import os
import time

import numpy as np
import torch
import torch.nn as nn
from torch.distributions import Categorical

from corridor_env import CorridorEnv


def make_env(name, net, route_files, label, gui=False, sim_end=None):
    """corridor : 3 carrefours (étape 2) | city : vraie ville, ex. Tunis (étape 3)."""
    if name == "city":
        from city_env import CityEnv  # noqa: WPS433
        return CityEnv(net, route_files, gui=gui, label=label, sim_end=sim_end or 1800)
    return CorridorEnv(net, route_files, gui=gui, label=label)


# --------------------------------------------------------------------------- réseaux
class Actor(nn.Module):
    """Réseau acteur (ANN) : observation d'un feu -> probabilité de chaque phase verte."""

    def __init__(self, obs_dim, n_act, hidden=128):
        super().__init__()
        self.net = nn.Sequential(nn.Linear(obs_dim, hidden), nn.Tanh(),
                                 nn.Linear(hidden, hidden), nn.Tanh(),
                                 nn.Linear(hidden, n_act))

    def forward(self, x, mask):
        logits = self.net(x)
        return logits.masked_fill(~mask, -1e9)     # phases qui n'existent pas pour ce feu : interdites


class Critic(nn.Module):
    """Réseau critique (ANN) : estime la valeur d'une situation (la somme des récompenses futures)."""

    def __init__(self, in_dim, hidden=128):
        super().__init__()
        self.net = nn.Sequential(nn.Linear(in_dim, hidden), nn.Tanh(),
                                 nn.Linear(hidden, hidden), nn.Tanh(),
                                 nn.Linear(hidden, 1))

    def forward(self, x):
        return self.net(x).squeeze(-1)


def action_mask(env, n_act):
    mask = torch.zeros(len(env.agents), n_act, dtype=torch.bool)
    for i, a in enumerate(env.agents):
        mask[i, :env.n_actions[a]] = True
    return mask


def critic_input(env, obs, algo):
    """IPPO : le critique voit l'observation de l'agent. MAPPO : il voit l'état GLOBAL (les 3 carrefours)
    + l'identifiant de l'agent."""
    local = np.stack([obs[a] for a in env.agents])
    if algo == "ippo":
        return local
    g = env.global_state(obs)
    ids = np.eye(len(env.agents), dtype=np.float32)
    return np.concatenate([np.repeat(g[None, :], len(env.agents), axis=0), ids], axis=1)


# --------------------------------------------------------------------------- utilisation (évaluation)
def load_policy(path, stochastic=False, seed=0):
    """Charge un agent entraîné : renvoie une politique utilisable par evaluate_corridor.py.
    stochastic=False : on prend toujours l'action la plus probable (argmax).
    stochastic=True  : on tire l'action selon les probabilités apprises, comme pendant l'entraînement."""
    gen = torch.Generator().manual_seed(seed)
    ck = torch.load(path, map_location="cpu", weights_only=False)
    actor = Actor(ck["obs_dim"], ck["n_act"], ck["hidden"])
    actor.load_state_dict(ck["actor"])
    actor.eval()

    def policy(env, obs):
        o = torch.as_tensor(np.stack([obs[a] for a in env.agents]))
        with torch.no_grad():
            logits = actor(o, action_mask(env, ck["n_act"]))
            if stochastic:
                act = torch.multinomial(torch.softmax(logits, -1), 1, generator=gen).squeeze(-1)
            else:
                act = logits.argmax(-1)
        return {a: int(act[i]) for i, a in enumerate(env.agents)}

    return policy


# --------------------------------------------------------------------------- entraînement
def train(args):
    torch.manual_seed(args.seed)
    np.random.seed(args.seed)
    route_files = sorted(glob.glob(args.routes))
    assert route_files, "Aucun fichier de routes : lancez d'abord src/generate_routes_corridor.py"
    env = make_env(args.env, args.net, route_files, label=f"train_{args.algo}", sim_end=args.sim_end)
    env.rng = np.random.default_rng(args.seed)
    N, obs_dim = env.n_agents, env.obs_dim
    n_act = max(env.n_actions.values())
    cin_dim = obs_dim if args.algo == "ippo" else N * obs_dim + N
    mask = action_mask(env, n_act)

    actor, critic = Actor(obs_dim, n_act, args.hidden), Critic(cin_dim, args.hidden)
    opt = torch.optim.Adam(list(actor.parameters()) + list(critic.parameters()), lr=args.lr)

    tag = "corridor" if args.env == "corridor" else "tunis"
    out = args.out or f"models/{args.algo}_{tag}.pt"
    ckpt_path = out.replace(".pt", "_checkpoint.pt")
    log_path = f"logs/{args.algo}_{tag}.csv"
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    os.makedirs("logs", exist_ok=True)

    start = 0
    if args.resume and os.path.exists(ckpt_path):
        ck = torch.load(ckpt_path, map_location="cpu", weights_only=False)
        actor.load_state_dict(ck["actor"]); critic.load_state_dict(ck["critic"]); opt.load_state_dict(ck["opt"])
        start = ck["episode"]
        env.rng = np.random.default_rng(args.seed + start)
        print(f"Reprise depuis {ckpt_path} ({start} épisodes déjà faits)")
    elif args.resume:
        print("Aucune sauvegarde trouvée : démarrage d'un nouvel entraînement.")
    new_log = start == 0 or not os.path.exists(log_path)
    logf = open(log_path, "w" if new_log else "a", newline="")
    log = csv.writer(logf)
    if new_log:
        log.writerow(["episode", "team_return", "amb_travel_mean", "amb_timeloss_mean", "amb_arrived",
                      "amb_count", "total_wait_veh_s", "seconds"])

    def save(path, episode):
        torch.save({"algo": args.algo, "obs_dim": obs_dim, "n_act": n_act, "hidden": args.hidden,
                    "cin_dim": cin_dim, "agents": env.agents, "episode": episode,
                    "actor": actor.state_dict(), "critic": critic.state_dict(), "opt": opt.state_dict()}, path)

    print(f"{args.algo.upper()} | {env.n_agents} feux | observation {obs_dim} | actions {n_act} | "
          f"entrée du critique {cin_dim}")
    try:
        for ep in range(start, args.episodes):
            t0 = time.time()
            obs = env.reset()
            B = {k: [] for k in ("obs", "cin", "act", "logp", "val", "rew")}
            done, team_return, info = False, 0.0, {}
            while not done:
                o = np.stack([obs[a] for a in env.agents])
                ci = critic_input(env, obs, args.algo)
                with torch.no_grad():
                    dist = Categorical(logits=actor(torch.as_tensor(o), mask))
                    act = dist.sample()
                    logp = dist.log_prob(act)
                    val = critic(torch.as_tensor(ci))
                obs, rew, done, info = env.step({a: int(act[i]) for i, a in enumerate(env.agents)})
                if args.algo == "ippo":
                    r = np.array([rew[a] for a in env.agents], dtype=np.float32)             # récompense locale
                else:
                    r = np.full(N, info["team_reward"], dtype=np.float32)                     # récompense d'équipe
                team_return += info["team_reward"]
                for k, v in (("obs", o), ("cin", ci), ("act", act.numpy()), ("logp", logp.numpy()),
                             ("val", val.numpy()), ("rew", r * args.reward_scale)):
                    B[k].append(v)

            # Avantages (GAE), agent par agent
            rew = np.array(B["rew"])                       # (T, N)
            val = np.array(B["val"])
            T = len(rew)
            adv = np.zeros_like(rew)
            last = np.zeros(N, dtype=np.float32)
            for t in reversed(range(T)):
                next_val = val[t + 1] if t + 1 < T else np.zeros(N, dtype=np.float32)
                nonterminal = 0.0 if t == T - 1 else 1.0
                delta = rew[t] + args.gamma * next_val * nonterminal - val[t]
                last = delta + args.gamma * args.lam * nonterminal * last
                adv[t] = last
            ret = adv + val

            # Mise à jour PPO
            f = lambda x: torch.as_tensor(np.array(x).reshape(T * N, *np.array(x).shape[2:]))  # noqa: E731
            o_b, ci_b = f(B["obs"]).float(), f(B["cin"]).float()
            act_b, logp_b = f(B["act"]).long(), f(B["logp"]).float()
            adv_b = torch.as_tensor(adv.reshape(-1)).float()
            ret_b = torch.as_tensor(ret.reshape(-1)).float()
            adv_b = (adv_b - adv_b.mean()) / (adv_b.std() + 1e-8)
            mask_b = mask.repeat(T, 1)
            n = T * N
            for _ in range(args.epochs):
                perm = torch.randperm(n)
                for s in range(0, n, args.minibatch):
                    idx = perm[s:s + args.minibatch]
                    dist = Categorical(logits=actor(o_b[idx], mask_b[idx]))
                    new_logp = dist.log_prob(act_b[idx])
                    ratio = torch.exp(new_logp - logp_b[idx])
                    surr = torch.min(ratio * adv_b[idx],
                                     torch.clamp(ratio, 1 - args.clip, 1 + args.clip) * adv_b[idx])
                    v_loss = ((critic(ci_b[idx]) - ret_b[idx]) ** 2).mean()
                    loss = -surr.mean() + args.vf_coef * v_loss - args.ent_coef * dist.entropy().mean()
                    opt.zero_grad()
                    loss.backward()
                    nn.utils.clip_grad_norm_(list(actor.parameters()) + list(critic.parameters()), 0.5)
                    opt.step()

            secs = time.time() - t0
            log.writerow([ep + 1, round(team_return, 2), round(info.get("amb_travel_mean", float("nan")), 2),
                          round(info.get("amb_timeloss_mean", float("nan")), 2), info.get("amb_arrived"),
                          info.get("amb_count"), info.get("total_wait_veh_s"), round(secs, 1)])
            logf.flush()
            print(f"épisode {ep + 1:4d}/{args.episodes} | récompense d'équipe {team_return:9.1f} | "
                  f"temps perdu ambulance {info.get('amb_timeloss_mean', float('nan')):6.1f} s | "
                  f"attente totale {info.get('total_wait_veh_s')} | {secs:5.0f} s")
            if (ep + 1) % args.save_every == 0:
                save(ckpt_path, ep + 1)
    except KeyboardInterrupt:
        print("\nArrêt demandé (Ctrl+C).")
        save(ckpt_path, ep)
        print(f"Sauvegarde : {ckpt_path}. Pour reprendre : python src/marl.py --algo {args.algo} "
              f"--episodes {args.episodes} --resume")
        logf.close(); env.close()
        return
    save(out, args.episodes)
    save(ckpt_path, args.episodes)
    logf.close()
    env.close()
    print(f"Modèle sauvegardé : {out}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--algo", choices=["ippo", "mappo"], default="mappo")
    ap.add_argument("--env", choices=["corridor", "city"], default="corridor")
    ap.add_argument("--net", default=None)
    ap.add_argument("--routes", default=None)
    ap.add_argument("--sim-end", type=int, default=None, help="durée d'un épisode (s) pour --env city (défaut 1800)")
    ap.add_argument("--episodes", type=int, default=100, help="nombre TOTAL d'épisodes (1 épisode = 1 h simulée)")
    ap.add_argument("--out", default=None)
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--save-every", type=int, default=5)
    ap.add_argument("--hidden", type=int, default=128)
    ap.add_argument("--lr", type=float, default=3e-4)
    ap.add_argument("--gamma", type=float, default=0.97, help="importance de l'avenir (0.97 ≈ 30 décisions ≈ 2,5 min)")
    ap.add_argument("--lam", type=float, default=0.95)
    ap.add_argument("--clip", type=float, default=0.2)
    ap.add_argument("--epochs", type=int, default=4)
    ap.add_argument("--minibatch", type=int, default=256)
    ap.add_argument("--vf-coef", type=float, default=0.5)
    ap.add_argument("--ent-coef", type=float, default=0.01, help="bonus d'exploration")
    ap.add_argument("--reward-scale", type=float, default=0.1)
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()
    if args.env == "city":
        args.net = args.net or "scenarios/tunis/tunis_final.net.xml.gz"
        args.routes = args.routes or "scenarios/tunis/routes/train/*.rou.xml"
    else:
        args.net = args.net or "scenarios/corridor/corridor.net.xml"
        args.routes = args.routes or "scenarios/corridor/routes/train/*.rou.xml"
    train(args)


if __name__ == "__main__":
    main()
