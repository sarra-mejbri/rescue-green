"""Compare les politiques (cycle fixe, préemption classique, DQN) sur les scénarios de test.

Usage :
    python src/evaluate.py                       # toutes les politiques, sans interface
    python src/evaluate.py --policies preemption dqn --gui --routes "scenarios/single/routes/test/test_high_100.rou.xml"

Sorties : results/results.csv, results/summary.csv, results/comparison.png
"""
import argparse
import glob
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from policies import FixedTime, Preemption  # noqa: E402
from rescue_env import RescueEnv  # noqa: E402


def run_episode(env, policy, route_file):
    obs, _ = env.reset(options={"route_file": route_file})
    done, info = False, {}
    while not done:
        action = policy(env, obs)
        obs, _, done, _, info = env.step(action)
    return info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--net", default="scenarios/single/single.net.xml")
    ap.add_argument("--routes", default="scenarios/single/routes/test/*.rou.xml")
    ap.add_argument("--model", default="models/dqn_single.zip")
    ap.add_argument("--policies", nargs="+", default=["fixed_time", "preemption", "dqn"])
    ap.add_argument("--gui", action="store_true")
    args = ap.parse_args()

    route_files = sorted(glob.glob(args.routes))
    assert route_files, "Aucun fichier de test trouvé."
    env = RescueEnv(args.net, route_files, gui=args.gui, label="eval")

    policies = {}
    if "fixed_time" in args.policies:
        policies["fixed_time"] = FixedTime()
    if "preemption" in args.policies:
        policies["preemption"] = Preemption()
    if "dqn" in args.policies:
        from stable_baselines3 import DQN
        model = DQN.load(args.model)
        policies["dqn"] = lambda e, o: int(model.predict(o, deterministic=True)[0])

    rows = []
    for name, pol in policies.items():
        for rf in route_files:
            m = run_episode(env, pol, rf)
            demand = os.path.basename(rf).split("_")[1]
            rows.append({"policy": name, "scenario": os.path.basename(rf), "demand": demand, **m})
            print(f"{name:12s} {os.path.basename(rf):28s} ambulance: {m['amb_travel_mean']:6.1f} s "
                  f"(attente {m['amb_wait_mean']:5.1f} s) | attente totale: {m['total_wait_veh_s']}")
    env.close()

    os.makedirs("results", exist_ok=True)
    df = pd.DataFrame(rows)
    df.to_csv("results/results.csv", index=False)
    summary = df.groupby(["policy", "demand"])[["amb_travel_mean", "amb_wait_mean", "total_wait_veh_s"]].mean()
    summary.to_csv("results/summary.csv")
    print("\n", summary.round(1))

    # Graphique : temps de trajet de l'ambulance et attente totale, par niveau de trafic
    order = [d for d in ("low", "medium", "high") if d in df["demand"].unique()]
    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    for ax, col, title in [(axes[0], "amb_travel_mean", "Temps de trajet moyen de l'ambulance (s)"),
                           (axes[1], "total_wait_veh_s", "Attente totale des véhicules (véh·s)")]:
        piv = df.groupby(["demand", "policy"])[col].mean().unstack().reindex(order)
        piv.plot.bar(ax=ax, rot=0)
        ax.set_title(title)
        ax.set_xlabel("Niveau de trafic")
    plt.tight_layout()
    plt.savefig("results/comparison.png", dpi=150)
    print("Graphique : results/comparison.png")


if __name__ == "__main__":
    main()
