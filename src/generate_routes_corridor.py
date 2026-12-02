"""Génère le trafic du corridor (avenue Ouest-Est avec 3 carrefours) : voitures + ambulances.

Chaque fichier = une heure de simulation, avec :
  - un flux principal sur l'avenue (Ouest <-> Est) et des flux plus faibles sur les rues transversales ;
  - des ambulances : 70 % traversent toute l'avenue (le cas où les feux doivent coopérer),
    30 % arrivent d'une rue transversale et rejoignent l'avenue.
Les trajets sont donnés par leur départ et leur arrivée (from / to) : SUMO calcule l'itinéraire.

Usage :
    python src/generate_routes_corridor.py
"""
import argparse
import os
import random

from generate_routes import VTYPES   # mêmes voitures (7 modèles) et même ambulance qu'à l'étape 1

ENDS = {"W": ("W_J1", "J1_W"), "E": ("E_J3", "J3_E")}            # (entrée, sortie) aux bouts de l'avenue
for i in (1, 2, 3):
    ENDS[f"N{i}"] = (f"N{i}_J{i}", f"J{i}_N{i}")
    ENDS[f"S{i}"] = (f"S{i}_J{i}", f"J{i}_S{i}")
SIDES = [k for k in ENDS if k not in ("W", "E")]

# Voitures par seconde : (avenue, par sens) et (rue transversale, par entrée)
DEMAND = {"low": (0.05, 0.020), "medium": (0.09, 0.035), "high": (0.13, 0.050)}


def write_routes(path, demand, seed, end=3600, amb_every=240):
    rng = random.Random(seed)
    p_main, p_side = DEMAND[demand]
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', "<routes>", VTYPES]

    def flow(fid, o, d, p):
        lines.append(f'    <flow id="{fid}" type="car" from="{ENDS[o][0]}" to="{ENDS[d][1]}" begin="0" end="{end}" '
                     f'probability="{min(p, 1.0):.4f}" departLane="best" departSpeed="max"/>')

    # Avenue : 60 % traversent tout, 40 % tournent vers une des 6 rues transversales
    for o, other in (("W", "E"), ("E", "W")):
        p = p_main * rng.uniform(0.85, 1.15)
        flow(f"f_{o}_{other}", o, other, 0.6 * p)
        for s in SIDES:
            flow(f"f_{o}_{s}", o, s, 0.4 * p / len(SIDES))
    # Rues transversales : 50 % traversent tout droit, 25 % vers l'Ouest, 25 % vers l'Est
    for s in SIDES:
        p = p_side * rng.uniform(0.75, 1.25)
        across = ("S" if s[0] == "N" else "N") + s[1]
        flow(f"f_{s}_{across}", s, across, 0.5 * p)
        flow(f"f_{s}_W", s, "W", 0.25 * p)
        flow(f"f_{s}_E", s, "E", 0.25 * p)

    # Ambulances
    t, k = rng.uniform(60, amb_every), 0
    while t < end - 150:
        if rng.random() < 0.7:
            o, d = rng.choice([("W", "E"), ("E", "W")])
        else:
            o, d = rng.choice(SIDES), rng.choice(["W", "E"])
        lines.append(f'    <trip id="amb_{k}" type="ambulance" from="{ENDS[o][0]}" to="{ENDS[d][1]}" '
                     f'depart="{t:.1f}" departLane="best" departSpeed="max"/>')
        k += 1
        t += rng.uniform(0.6 * amb_every, 1.4 * amb_every)

    lines.append("</routes>")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return k


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="scenarios/corridor/routes")
    ap.add_argument("--n-train", type=int, default=20)
    args = ap.parse_args()
    train_dir, test_dir = os.path.join(args.out, "train"), os.path.join(args.out, "test")
    os.makedirs(train_dir, exist_ok=True)
    os.makedirs(test_dir, exist_ok=True)

    rng = random.Random(0)
    for s in range(args.n_train):
        demand = rng.choice(list(DEMAND))
        n = write_routes(os.path.join(train_dir, f"train_{s:02d}_{demand}.rou.xml"), demand, seed=s)
        print(f"train seed {s:02d} ({demand}) : {n} ambulances")
    for demand in DEMAND:
        for s in (100, 101, 102):
            n = write_routes(os.path.join(test_dir, f"test_{demand}_{s}.rou.xml"), demand, seed=s)
            print(f"test  seed {s} ({demand}) : {n} ambulances")


if __name__ == "__main__":
    main()
