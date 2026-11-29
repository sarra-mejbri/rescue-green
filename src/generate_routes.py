"""Génère les fichiers de trafic SUMO (.rou.xml) : voitures + ambulances.

Chaque fichier = une heure de simulation, avec :
  - un flux de voitures depuis chaque branche (N, S, E, O) vers les 3 autres ;
  - des ambulances qui partent à des moments aléatoires.

Usage :
    python src/generate_routes.py            # jeu d'entraînement + jeu de test
"""
import argparse
import os
import random

ARMS = ["N", "S", "E", "W"]
OPPOSITE = {"N": "S", "S": "N", "E": "W", "W": "E"}

# Probabilité qu'une voiture parte d'une branche, à chaque seconde.
DEMAND = {"low": 0.05, "medium": 0.10, "high": 0.16}

VTYPES = """    <vType id="car" accel="2.6" decel="4.5" sigma="0.5" length="5" maxSpeed="13.9"/>
    <vType id="ambulance" vClass="emergency" guiShape="emergency" color="1,0,0"
           length="6" accel="3.0" decel="5.0" sigma="0" maxSpeed="20" speedFactor="1.3"/>
"""


def write_routes(path, demand, seed, end=3600, amb_every=240):
    rng = random.Random(seed)
    base = DEMAND[demand]
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', "<routes>", VTYPES]

    # Les 12 trajets possibles (pas de demi-tour)
    for o in ARMS:
        for d in ARMS:
            if o != d:
                lines.append(f'    <route id="{o}_{d}" edges="{o}2C C2{d}"/>')

    # Flux de voitures : 60 % tout droit, 20 % à gauche, 20 % à droite.
    # La demande varie de +/-25 % selon la branche et la graine, pour varier les épisodes.
    for o in ARMS:
        p_arm = base * rng.uniform(0.75, 1.25)
        for d in ARMS:
            if o == d:
                continue
            share = 0.6 if d == OPPOSITE[o] else 0.2
            lines.append(
                f'    <flow id="f_{o}_{d}" type="car" route="{o}_{d}" begin="0" end="{end}" '
                f'probability="{min(p_arm * share, 1.0):.4f}" departLane="best" departSpeed="max"/>'
            )

    # Ambulances : une en moyenne toutes les `amb_every` secondes, trajet aléatoire.
    t = rng.uniform(60, amb_every)
    k = 0
    while t < end - 120:
        o = rng.choice(ARMS)
        d = rng.choice([a for a in ARMS if a != o])
        lines.append(
            f'    <vehicle id="amb_{k}" type="ambulance" route="{o}_{d}" depart="{t:.1f}" '
            f'departLane="best" departSpeed="max"/>'
        )
        k += 1
        t += rng.uniform(0.6 * amb_every, 1.4 * amb_every)

    lines.append("</routes>")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return k


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="scenarios/single/routes")
    ap.add_argument("--n-train", type=int, default=20)
    args = ap.parse_args()

    train_dir = os.path.join(args.out, "train")
    test_dir = os.path.join(args.out, "test")
    os.makedirs(train_dir, exist_ok=True)
    os.makedirs(test_dir, exist_ok=True)

    # Entraînement : graines 0..n-1, niveau de trafic tiré au hasard
    rng = random.Random(0)
    for s in range(args.n_train):
        demand = rng.choice(list(DEMAND))
        n = write_routes(os.path.join(train_dir, f"train_{s:02d}_{demand}.rou.xml"), demand, seed=s)
        print(f"train seed {s:02d} ({demand}) : {n} ambulances")

    # Test : graines jamais vues à l'entraînement, 3 graines par niveau de trafic
    for demand in DEMAND:
        for s in (100, 101, 102):
            n = write_routes(os.path.join(test_dir, f"test_{demand}_{s}.rou.xml"), demand, seed=s)
            print(f"test  seed {s} ({demand}) : {n} ambulances")


if __name__ == "__main__":
    main()
