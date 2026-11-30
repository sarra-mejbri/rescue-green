"""Crée le décor de la simulation (affichage uniquement, aucun effet sur le trafic) :
herbe, trottoirs, immeubles, arbres et un hôpital autour du carrefour.

Usage (après build_net) :
    python src/make_decor.py
Sortie : scenarios/single/decor.poly.xml (chargé automatiquement en mode --gui)
"""
import argparse
import math
import random
import xml.etree.ElementTree as ET


def junction_center(net_file, jid="C"):
    """Position du carrefour dans les coordonnées du réseau (netconvert décale les coordonnées)."""
    for j in ET.parse(net_file).getroot().iter("junction"):
        if j.get("id") == jid:
            return float(j.get("x")), float(j.get("y"))
    return 300.0, 300.0


def rect(x0, y0, x1, y1):
    return f"{x0:.2f},{y0:.2f} {x1:.2f},{y0:.2f} {x1:.2f},{y1:.2f} {x0:.2f},{y1:.2f}"


def circle(cx, cy, r, n=10):
    return " ".join(f"{cx + r * math.cos(2 * math.pi * k / n):.2f},{cy + r * math.sin(2 * math.pi * k / n):.2f}"
                    for k in range(n))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--net", default="scenarios/single/single.net.xml")
    ap.add_argument("--out", default="scenarios/single/decor.poly.xml")
    ap.add_argument("--length", type=float, default=300.0, help="longueur de chaque branche (m)")
    args = ap.parse_args()

    cx, cy = junction_center(args.net)
    L = args.length
    road = 3.3            # demi-largeur de la chaussée (1 voie par sens)
    walk = 2.6            # largeur du trottoir
    gap = 12.0            # pas de trottoir dans le carrefour
    rnd = random.Random(7)
    polys = []

    def add(pid, ptype, color, layer, shape):
        polys.append(f'    <poly id="{pid}" type="{ptype}" color="{color}" fill="1" layer="{layer}" shape="{shape}"/>')

    # 1. Herbe sur toute la zone
    add("herbe", "grass", "0.56,0.74,0.46", -3, rect(cx - L - 20, cy - L - 20, cx + L + 20, cy + L + 20))

    # 2. Trottoirs le long des 4 branches (des deux côtés)
    side = "0.78,0.78,0.76"
    for s in (-1, 1):
        # branches Est et Ouest (route horizontale)
        y0, y1 = sorted((cy + s * road, cy + s * (road + walk)))
        add(f"trottoir_E_{s}", "sidewalk", side, -1, rect(cx + gap, y0, cx + L, y1))
        add(f"trottoir_O_{s}", "sidewalk", side, -1, rect(cx - L, y0, cx - gap, y1))
        # branches Nord et Sud (route verticale)
        x0, x1 = sorted((cx + s * road, cx + s * (road + walk)))
        add(f"trottoir_N_{s}", "sidewalk", side, -1, rect(x0, cy + gap, x1, cy + L))
        add(f"trottoir_S_{s}", "sidewalk", side, -1, rect(x0, cy - L, x1, cy - gap))

    # 3. Immeubles dans les 4 coins, le long des deux routes (deux rangées), sauf l'emplacement de l'hôpital
    palette = ["0.80,0.52,0.38", "0.86,0.78,0.62", "0.66,0.66,0.72", "0.90,0.86,0.80",
               "0.72,0.58,0.50", "0.60,0.70,0.78", "0.85,0.70,0.55"]
    setback = road + walk + 6
    b = 0
    for qx in (-1, 1):
        for qy in (-1, 1):
            for along_x in (True, False):          # le long de la route horizontale, puis verticale
                for row in range(2):
                    d0 = setback + row * 32
                    pos = 22.0 if along_x else 90.0  # côté vertical : on laisse le coin aux immeubles horizontaux
                    while pos < L - 25:
                        w = rnd.uniform(16, 26)
                        depth = rnd.uniform(14, 22)
                        if qx == 1 and qy == 1 and along_x and pos < 80:
                            pos += w + 6           # place réservée à l'hôpital (coin Nord-Est)
                            continue
                        a0, a1 = pos, pos + w        # le long de la route
                        o0, o1 = d0, d0 + depth      # distance à la route
                        if along_x:
                            xa, xb = sorted((cx + qx * a0, cx + qx * a1)); ya, yb = sorted((cy + qy * o0, cy + qy * o1))
                        else:
                            xa, xb = sorted((cx + qx * o0, cx + qx * o1)); ya, yb = sorted((cy + qy * a0, cy + qy * a1))
                        add(f"immeuble_{b}", "building", rnd.choice(palette), 1, rect(xa, ya, xb, yb)); b += 1
                        pos += w + rnd.uniform(5, 10)

    # 4. L'hôpital (bâtiment blanc + croix rouge), au coin Nord-Est
    hx0, hy0 = cx + setback + 6, cy + setback + 6
    add("hopital", "hospital", "0.97,0.97,0.97", 1, rect(hx0, hy0, hx0 + 50, hy0 + 40))
    hcx, hcy = hx0 + 25, hy0 + 20
    add("croix_h", "hospital", "0.85,0.10,0.12", 2, rect(hcx - 12, hcy - 4, hcx + 12, hcy + 4))
    add("croix_v", "hospital", "0.85,0.10,0.12", 2, rect(hcx - 4, hcy - 12, hcx + 4, hcy + 12))

    # 5. Arbres entre le trottoir et les immeubles
    t = 0
    tree_off = road + walk + 3
    for along in range(int(gap + 10), int(L - 5), 18):
        for s in (-1, 1):
            for (x, y) in [(cx + along, cy + s * tree_off), (cx - along, cy + s * tree_off),
                           (cx + s * tree_off, cy + along), (cx + s * tree_off, cy - along)]:
                if hx0 - 3 < x < hx0 + 53 and hy0 - 3 < y < hy0 + 43:
                    continue
                add(f"arbre_{t}", "tree", "0.20,0.50,0.22", 2, circle(x, y, rnd.uniform(2.0, 3.0))); t += 1

    with open(args.out, "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n<!-- Décor RESCUE GREEN (affichage uniquement) -->\n'
                "<additional>\n" + "\n".join(polys) + "\n</additional>\n")
    print(f"Décor créé : {args.out} ({b} immeubles, {t} arbres, 1 hôpital, centre du carrefour {cx:.0f},{cy:.0f})")


if __name__ == "__main__":
    main()
