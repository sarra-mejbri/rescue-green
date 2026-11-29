"""Entraîne un agent DQN (réseau de neurones à 2 couches cachées) sur le carrefour.

Usage :
    python src/train_dqn.py --steps 100000
    python src/train_dqn.py --steps 2000      # test rapide (quelques minutes)
"""
import argparse
import glob
import os

from stable_baselines3 import DQN
from stable_baselines3.common.monitor import Monitor

from rescue_env import RescueEnv


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--net", default="scenarios/single/single.net.xml")
    ap.add_argument("--routes", default="scenarios/single/routes/train/*.rou.xml")
    ap.add_argument("--steps", type=int, default=100_000)
    ap.add_argument("--out", default="models/dqn_single")
    args = ap.parse_args()

    route_files = sorted(glob.glob(args.routes))
    assert route_files, "Aucun fichier de routes : lancez d'abord src/generate_routes.py"

    os.makedirs("logs", exist_ok=True)
    env = Monitor(RescueEnv(args.net, route_files, label="train"), filename="logs/train_monitor")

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
    model.learn(total_timesteps=args.steps, log_interval=1)
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    model.save(args.out)
    env.close()
    print(f"Modèle sauvegardé : {args.out}.zip")


if __name__ == "__main__":
    main()
