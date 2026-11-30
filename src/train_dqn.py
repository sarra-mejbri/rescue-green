"""Entraîne un agent DQN (réseau de neurones à 2 couches cachées) sur le carrefour.

L'entraînement peut être coupé et repris :
  - une sauvegarde automatique est faite tous les 10 000 pas (dossier <out>_checkpoints/) ;
  - Ctrl+C dans le terminal sauvegarde aussi avant de s'arrêter ;
  - --resume reprend à partir de la dernière sauvegarde.

Usage :
    python src/train_dqn.py --steps 100000            # nouvel entraînement (modèle v2)
    python src/train_dqn.py --steps 100000 --resume   # reprendre là où on s'est arrêté
    python src/train_dqn.py --steps 2000              # test rapide
"""
import argparse
import glob
import os
import re

from stable_baselines3 import DQN
from stable_baselines3.common.callbacks import CheckpointCallback
from stable_baselines3.common.monitor import Monitor

from rescue_env import RescueEnv

PREFIX = "dqn"
CKPT_DIR = None   # défini dans main() à partir de --out : chaque version a ses propres sauvegardes


def latest_checkpoint():
    """Renvoie (chemin du modèle, chemin de la mémoire) de la sauvegarde la plus avancée, ou None."""
    best, best_steps = None, -1
    for path in glob.glob(os.path.join(CKPT_DIR, f"{PREFIX}_*_steps.zip")):
        m = re.search(r"_(\d+)_steps\.zip$", path)
        if m and int(m.group(1)) > best_steps:
            best, best_steps = path, int(m.group(1))
    if best is None:
        return None
    buffer = best.replace(f"{PREFIX}_", f"{PREFIX}_replay_buffer_").replace(".zip", ".pkl")
    return best, buffer


def save_checkpoint(model):
    os.makedirs(CKPT_DIR, exist_ok=True)
    path = os.path.join(CKPT_DIR, f"{PREFIX}_{model.num_timesteps}_steps")
    model.save(path)
    model.save_replay_buffer(os.path.join(CKPT_DIR, f"{PREFIX}_replay_buffer_{model.num_timesteps}_steps"))
    print(f"\nSauvegarde : {path}.zip ({model.num_timesteps} pas)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--net", default="scenarios/single/single.net.xml")
    ap.add_argument("--routes", default="scenarios/single/routes/train/*.rou.xml")
    ap.add_argument("--steps", type=int, default=100_000, help="nombre TOTAL de pas visé")
    ap.add_argument("--out", default="models/dqn_v2", help="nom du modèle (v1 : models/dqn_single)")
    ap.add_argument("--resume", action="store_true", help="reprendre depuis la dernière sauvegarde")
    ap.add_argument("--save-every", type=int, default=10_000)
    args = ap.parse_args()

    route_files = sorted(glob.glob(args.routes))
    assert route_files, "Aucun fichier de routes : lancez d'abord src/generate_routes.py"

    global CKPT_DIR
    CKPT_DIR = args.out + "_checkpoints"
    run_name = os.path.basename(args.out)
    os.makedirs("logs", exist_ok=True)
    os.makedirs(CKPT_DIR, exist_ok=True)
    ckpt = latest_checkpoint() if args.resume else None
    if args.resume and ckpt is None:
        print("Aucune sauvegarde trouvée : démarrage d'un nouvel entraînement.")

    # En reprise, on ajoute les nouveaux épisodes au journal au lieu de l'écraser.
    env = Monitor(RescueEnv(args.net, route_files, label="train"),
                  filename=f"logs/{run_name}_monitor", override_existing=ckpt is None)

    if ckpt is not None:
        model_path, buffer_path = ckpt
        model = DQN.load(model_path, env=env)
        if os.path.exists(buffer_path):
            model.load_replay_buffer(buffer_path)
        print(f"Reprise depuis {model_path} ({model.num_timesteps} pas déjà faits)")
    else:
        model = DQN(
            "MlpPolicy", env,
            policy_kwargs=dict(net_arch=[128, 128]),   # l'ANN : 2 couches cachées de 128 neurones
            learning_rate=5e-4,
            buffer_size=50_000,
            learning_starts=2_000,
            batch_size=64,
            gamma=0.95,
            train_freq=1,
            target_update_interval=1_000,
            exploration_fraction=0.3,
            exploration_final_eps=0.05,
            verbose=1,
            seed=0,
        )

    remaining = args.steps - model.num_timesteps
    if remaining <= 0:
        print(f"Déjà {model.num_timesteps} pas faits : rien à faire.")
    else:
        checkpoint = CheckpointCallback(save_freq=args.save_every, save_path=CKPT_DIR, name_prefix=PREFIX,
                                        save_replay_buffer=True)
        try:
            model.learn(total_timesteps=remaining, callback=checkpoint, log_interval=1,
                        reset_num_timesteps=ckpt is None)
        except KeyboardInterrupt:
            print("\nArrêt demandé (Ctrl+C).")
            save_checkpoint(model)
            print("Pour reprendre : python src/train_dqn.py --steps", args.steps, "--resume")
            env.close()
            return

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    model.save(args.out)
    env.close()
    print(f"Modèle sauvegardé : {args.out}.zip")


if __name__ == "__main__":
    main()
