"""Génère le trafic du centre de Tunis : voitures + ambulances qui partent d'un lieu d'urgence vers un hôpital.

  - On lit le réseau (tunis_final.net.xml.gz) et on ne garde que les routes de la plus grande zone où l'on peut
    aller de n'importe quelle route à n'importe quelle autre (sinon SUMO ne trouverait pas d'itinéraire).
  - Voitures : trajets aléatoires d'au moins 600 m, plus nombreux sur les grands axes.
  - Ambulances : un lieu d'urgence au hasard -> l'hôpital adapté parmi les 5 hôpitaux réels de la zone.
  - Les hôpitaux et leurs routes d'accès sont écrits dans hospitals.json (utilisé aussi par l'application web).

Usage :
    python src/generate_routes_tunis.py
"""
import argparse
import gzip
import json
import math
import os
import random
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(__file__))
from generate_routes import VTYPES  # noqa: E402
from geo import NetGeo  # noqa: E402

HOSPITALS = {   # nom affiché : (latitude, longitude, spécialité)
    "Hôpital Charles Nicolle": (36.80326, 10.16006, "générale"),
    "Hôpital La Rabta": (36.80210, 10.15570, "générale"),
    "Hôpital Aziza Othmana": (36.79673, 10.16874, "générale"),
    "Hôpital d'enfants Béchir Hamza": (36.80649, 10.15897, "enfants"),
    "Institut national de neurologie": (36.80095, 10.15819, "neurologie"),
}
# Véhicules par heure sur toute la zone (épisode d'entraînement de 30 min)
DEMAND = {"low": 450, "medium": 750, "high": 1050}
TYPE_W = {"primary": 4, "trunk": 4, "secondary": 3, "tertiary": 2, "primary_link": 2, "secondary_link": 2}


def load_net(net_file):
    op = gzip.open if net_file.endswith(".gz") else open
    root = ET.parse(op(net_file)).getroot()
    geo = NetGeo(root.find("location").attrib)
    edges = {}
    for e in root.findall("edge"):
        if e.get("function") == "internal":
            continue
        lanes = e.findall("lane")
        allow = lanes[0].get("allow")
        disallow = lanes[0].get("disallow", "")
        if (allow and "passenger" not in allow) or "passenger" in disallow.split():
            continue
        shape = [tuple(map(float, p.split(","))) for p in lanes[0].get("shape").split()]
        edges[e.get("id")] = {"len": float(lanes[0].get("length")), "lanes": len(lanes),
                              "type": (e.get("type") or "").split(".")[-1], "name": e.get("name", ""),
                              "mid": shape[len(shape) // 2], "start": shape[0], "end": shape[-1],
                              "shape": shape}
    succ = {e: set() for e in edges}
    for c in root.findall("connection"):
        f, t = c.get("from"), c.get("to")
        if f in edges and t in edges:
            succ[f].add(t)
    return geo, edges, succ


def largest_scc(succ):
    """Plus grande composante fortement connexe (Kosaraju, version itérative)."""
    order, seen = [], set()
    for s in succ:
        if s in seen:
            continue
        stack = [(s, iter(succ[s]))]
        seen.add(s)
        while stack:
            v, it = stack[-1]
            nxt = next((w for w in it if w not in seen), None)
            if nxt is None:
                order.append(v)
                stack.pop()
            else:
                seen.add(nxt)
                stack.append((nxt, iter(succ[nxt])))
    pred = {v: set() for v in succ}
    for v, ws in succ.items():
        for w in ws:
            pred[w].add(v)
    best, seen = set(), set()
    for s in reversed(order):
        if s in seen:
            continue
        comp, stack = set(), [s]
        seen.add(s)
        while stack:
            v = stack.pop()
            comp.add(v)
            for w in pred[v]:
                if w not in seen:
                    seen.add(w)
                    stack.append(w)
        if len(comp) > len(best):
            best = comp
    return best


def hospital_edges(geo, edges, ok):
    """Pour chaque hôpital : la route (de la zone connexe) la plus proche de son entrée."""
    out = {}
    for name, (lat, lon, spec) in HOSPITALS.items():
        x, y = geo.to_xy(lat, lon)
        cand = sorted((math.dist((x, y), edges[e]["end"]), e) for e in ok if edges[e]["len"] > 15)
        d, e = cand[0]
        out[name] = {"lat": lat, "lon": lon, "specialite": spec, "edge": e, "distance_m": round(d)}
    return out


def write_routes(path, edges, ok, hosp, demand, seed, end=1800, amb_every=120):
    rng = random.Random(seed)
    ok = sorted(ok)
    w = [edges[e]["len"] * edges[e]["lanes"] * TYPE_W.get(edges[e]["type"], 1) for e in ok]
    n_cars = int(DEMAND[demand] * end / 3600 * rng.uniform(0.9, 1.1))
    items = []
    for i in range(n_cars):
        for _ in range(30):
            o, d = rng.choices(ok, weights=w, k=2)
            if o != d and math.dist(edges[o]["mid"], edges[d]["mid"]) >= 600:
                break
        t = rng.uniform(0, end)
        items.append((t, f'    <trip id="c{i}" type="car" from="{o}" to="{d}" depart="{t:.1f}" '
                         f'departLane="best" departSpeed="max"/>'))
    names = list(hosp)
    t, k = rng.uniform(30, amb_every), 0
    while t < end - 300:
        h = rng.choice(names)
        dest = hosp[h]["edge"]
        for _ in range(50):
            o = rng.choice(ok)
            if math.dist(edges[o]["mid"], edges[dest]["end"]) >= 700:
                break
        items.append((t, f'    <trip id="amb_{k}" type="ambulance" from="{o}" to="{dest}" depart="{t:.1f}" '
                         f'departLane="best" departSpeed="max"/>  <!-- {h} -->'))
        k += 1
        t += rng.uniform(0.6, 1.4) * amb_every
    items.sort(key=lambda x: x[0])
    with open(path, "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n<routes>\n' + VTYPES + "\n")
        f.write("\n".join(s for _, s in items) + "\n</routes>\n")
    return n_cars, k


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--net", default="scenarios/tunis/tunis_final.net.xml.gz")
    ap.add_argument("--out", default="scenarios/tunis/routes")
    ap.add_argument("--train", type=int, default=20)
    ap.add_argument("--end", type=int, default=1800, help="durée d'un épisode (s)")
    ap.add_argument("--scale", type=float, default=1.0, help="multiplie le nombre de voitures (ex. 0.8 ou 1.2)")
    args = ap.parse_args()
    for k in DEMAND:
        DEMAND[k] = int(DEMAND[k] * args.scale)

    geo, edges, succ = load_net(args.net)
    ok = largest_scc(succ)
    print(f"Routes : {len(edges)} | zone connexe utilisée : {len(ok)} routes")
    hosp = hospital_edges(geo, edges, ok)
    for n, h in hosp.items():
        print(f"  {n:34s} -> route {h['edge']} ({h['distance_m']} m de l'entrée)")
    folder = os.path.dirname(args.net)
    with open(os.path.join(folder, "hospitals.json"), "w", encoding="utf-8") as f:
        json.dump(hosp, f, ensure_ascii=False, indent=2)

    for sub in ("train", "test"):
        os.makedirs(os.path.join(args.out, sub), exist_ok=True)
    levels = list(DEMAND)
    for i in range(args.train):
        d = levels[i % 3]
        n, k = write_routes(os.path.join(args.out, "train", f"train_{i:02d}_{d}.rou.xml"), edges, ok, hosp, d, i,
                            end=args.end)
    for d in levels:
        for s in (100, 101, 102):
            n, k = write_routes(os.path.join(args.out, "test", f"test_{d}_{s}.rou.xml"), edges, ok, hosp, d, s,
                                end=args.end)
    print(f"{args.train} fichiers d'entraînement + 9 de test écrits dans {args.out} "
          f"(ex. dernier fichier : {n} voitures, {k} ambulances)")


if __name__ == "__main__":
    main()
