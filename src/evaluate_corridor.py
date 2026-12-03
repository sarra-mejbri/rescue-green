"""Compare les politiques sur le corridor (3 carrefours) : cycle fixe, préemption, et plus tard IPPO / MAPPO.

Usage :
    python src/evaluate_corridor.py                                   # cycle fixe + préemption
    python src/evaluate_corridor.py --policies preemption --gui --routes "scenarios/corridor/routes/test/test_medium_100.rou.xml"

Sorties (dossier --results) : results.csv, summary.csv, comparison.png
"""
import argparse
import glob
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from policies_corridor import FixedTimeMulti, PreemptionMulti  # noqa: E402

COLS = ["amb_travel_mean", "amb_timeloss_mean", "amb_wait_mean", "total_wait_veh_s", "amb_arrived", "amb_count"]


def run_episode(env, policy, route_file):
    obs = env.reset(route_file)
    done, info = False, {}
    while not done:
        obs, _, done, info = env.step(policy(env, obs))
    return info


def load_learned(kind, path, stochastic=False):
    """Charge un agent appris (IPPO ou MAPPO) — disponible à l'étape 2b."""
    from marl import load_policy  # noqa: WPS433 (import tardif : fichier ajouté à l'étape 2b)
    return load_policy(path, stochastic=stochastic)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--env", choices=["corridor", "city"], default="corridor")
    ap.add_argument("--net", default=None)
    ap.add_argument("--routes", default=None)
    ap.add_argument("--policies", nargs="+", default=["fixed_time", "preemption"])
    ap.add_argument("--ippo", default=None)
    ap.add_argument("--mappo", default=None)
    ap.add_argument("--results", default=None)
    ap.add_argument("--gui", action="store_true")
    ap.add_argument("--stochastic", action="store_true",
                    help="IPPO/MAPPO tirent leur action au hasard selon leurs probabilités (au lieu de l'argmax)")
    args = ap.parse_args()
    tag = "corridor" if args.env == "corridor" else "tunis"
    if args.env == "city":
        args.net = args.net or "scenarios/tunis/tunis_final.net.xml.gz"
        args.routes = args.routes or "scenarios/tunis/routes/test/*.rou.xml"
    else:
        args.net = args.net or "scenarios/corridor/corridor.net.xml"
        args.routes = args.routes or "scenarios/corridor/routes/test/*.rou.xml"
    args.ippo = args.ippo or f"models/ippo_{tag}.pt"
    args.mappo = args.mappo or f"models/mappo_{tag}.pt"
    args.results = args.results or f"results_{tag}"

    route_files = sorted(glob.glob(args.routes))
    assert route_files, "Aucun fichier de test trouvé : lancez src/generate_routes_corridor.py"
    from marl import make_env  # noqa: WPS433
    env = make_env(args.env, args.net, route_files, label="eval_" + tag, gui=args.gui)
    print(f"Carrefours (agents) : {env.agents} | phases vertes : {env.n_actions} | taille de l'observation : {env.obs_dim}")

    policies = {}
    if "fixed_time" in args.policies:
        policies["fixed_time"] = FixedTimeMulti()
    if "preemption" in args.policies:
        policies["preemption"] = PreemptionMulti()
    if "ippo" in args.policies:
        policies["ippo"] = load_learned("ippo", args.ippo, args.stochastic)
    if "mappo" in args.policies:
        policies["mappo"] = load_learned("mappo", args.mappo, args.stochastic)

    rows = []
    for name, pol in policies.items():
        for rf in route_files:
            m = run_episode(env, pol, rf)
            demand = os.path.basename(rf).split("_")[1]
            rows.append({"policy": name, "scenario": os.path.basename(rf), "demand": demand, **m})
            print(f"{name:12s} {os.path.basename(rf):26s} ambulances {m['amb_arrived']}/{m['amb_count']} | "
                  f"trajet {m['amb_travel_mean']:6.1f} s | temps perdu {m['amb_timeloss_mean']:6.1f} s | "
                  f"attente totale {m['total_wait_veh_s']}")
    env.close()

    os.makedirs(args.results, exist_ok=True)
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(args.results, "results.csv"), index=False)
    summary = df.groupby(["policy", "demand"])[COLS].mean()
    summary.to_csv(os.path.join(args.results, "summary.csv"))
    print("\n", summary.round(1))

    order = [d for d in ("low", "medium", "high") if d in df["demand"].unique()]
    fig, axes = plt.subplots(1, 3, figsize=(16, 4.5))
    for ax, col, title in [(axes[0], "amb_travel_mean", "Trajet moyen de l'ambulance (s)"),
                           (axes[1], "amb_timeloss_mean", "Temps perdu moyen de l'ambulance (s)"),
                           (axes[2], "total_wait_veh_s", "Attente totale des véhicules (véh·s)")]:
        df.groupby(["demand", "policy"])[col].mean().unstack().reindex(order).plot.bar(ax=ax, rot=0)
        ax.set_title(title)
        ax.set_xlabel("Niveau de trafic")
    plt.tight_layout()
    out = os.path.join(args.results, "comparison.png")
    plt.savefig(out, dpi=150)
    print("Graphique :", out)


if __name__ == "__main__":
    main()
