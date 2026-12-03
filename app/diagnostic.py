"""Diagnostic municipal : simule une situation AVEC et SANS RESCUE GREEN et produit un rapport PDF.

Sans RESCUE GREEN = la pratique actuelle : feux à cycle fixe + priorité donnée à l'ambulance au dernier
moment (préemption, 100 m). Avec RESCUE GREEN = les 31 feux pilotés par le modèle appris.
"""
import io
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
os.environ.setdefault("RG_NO_LIBSUMO", "1")

from city_env import CityEnv  # noqa: E402
from policies_corridor import PreemptionMulti  # noqa: E402

SCEN = os.path.join(ROOT, "scenarios", "tunis")
NET = os.path.join(SCEN, "tunis_final.net.xml.gz")
MODEL = os.path.join(ROOT, "models", "ippo_tunis.pt")
SITUATIONS = {
    "Journée normale": {"routes": "test_medium_100.rou.xml", "accident": None,
                        "desc": "Trafic habituel d'une journée en semaine."},
    "Heure de pointe": {"routes": "test_high_100.rou.xml", "accident": None,
                        "desc": "Trafic dense du matin ou du soir."},
    "Accident boulevard du 9 Avril": {"routes": "test_medium_101.rou.xml", "accident": "9 أفريل",
                                      "desc": "Le boulevard du 9 Avril 1938 est ralenti à 5 km/h (accident)."},
}


def _run(situation, policy, duration):
    s = SITUATIONS[situation]
    env = CityEnv(NET, [os.path.join(SCEN, "routes", "test", s["routes"])], sim_end=duration,
                  label=f"diag_{int(time.time() * 1000)}")
    obs = env.reset()
    if s["accident"]:
        for e in env.conn.edge.getIDList():
            if not e.startswith(":") and s["accident"] in (env.conn.edge.getStreetName(e) or ""):
                env.conn.edge.setMaxSpeed(e, 1.4)
    done, info = False, {}
    while not done:
        obs, _, done, info = env.step(policy(env, obs))
    env.close()
    return info


def compare(situation, duration=900, progress=None):
    from marl import load_policy  # noqa: WPS433
    res = {}
    plan = [("sans", PreemptionMulti())]
    if os.path.exists(MODEL):
        plan.append(("avec", load_policy(MODEL)))
    for i, (k, pol) in enumerate(plan):
        if progress:
            progress(i / len(plan), "Simulation sans RESCUE GREEN…" if k == "sans" else "Simulation avec RESCUE GREEN…")
        res[k] = _run(situation, pol, duration)
    if progress:
        progress(1.0, "Terminé")
    return res


def report_pdf(situation, res):
    """Rapport PDF d'une page (matplotlib, aucune dépendance en plus)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages

    navy, green, red, mint = "#14213D", "#1F8A7A", "#E63946", "#F2FAF6"
    a, b = res["sans"], res.get("avec", res["sans"])
    buf = io.BytesIO()
    with PdfPages(buf) as pdf:
        fig = plt.figure(figsize=(8.27, 11.69), facecolor=mint)
        fig.text(0.08, 0.94, "RESCUE GREEN", fontsize=26, fontweight="bold", color=green)
        fig.text(0.08, 0.91, "Diagnostic municipal · centre de Tunis", fontsize=13, color=navy)
        fig.text(0.08, 0.875, f"Situation : {situation}", fontsize=12, color=navy, fontweight="bold")
        fig.text(0.08, 0.855, SITUATIONS[situation]["desc"], fontsize=10, color="#5B7268")
        rows = [("Trajet moyen d'une ambulance", a["amb_travel_mean"], b["amb_travel_mean"], "s"),
                ("Temps perdu par ambulance (feux, bouchons)", a["amb_timeloss_mean"], b["amb_timeloss_mean"], "s"),
                ("Attente cumulée des automobilistes", a["total_wait_veh_s"] / 60, b["total_wait_veh_s"] / 60, "min"),
                ("Ambulances arrivées", a["amb_arrived"], b["amb_arrived"], "")]
        y = 0.80
        fig.text(0.08, y, "Indicateur", fontsize=10, color="#5B7268")
        fig.text(0.60, y, "Sans", fontsize=10, color=red)
        fig.text(0.76, y, "Avec", fontsize=10, color=green)
        for lab, va, vb, u in rows:
            y -= 0.035
            fig.text(0.08, y, lab, fontsize=11, color=navy)
            fig.text(0.60, y, f"{va:.0f} {u}", fontsize=11, color=red)
            fig.text(0.76, y, f"{vb:.0f} {u}", fontsize=11, color=green, fontweight="bold")
        gain = a["amb_timeloss_mean"] - b["amb_timeloss_mean"]
        wait = 100 * (1 - b["total_wait_veh_s"] / max(a["total_wait_veh_s"], 1))
        fig.text(0.08, y - 0.06, f"Temps gagné par intervention : {gain:.0f} s", fontsize=15, color=green,
                 fontweight="bold")
        fig.text(0.08, y - 0.09, f"Attente des automobilistes : {wait:+.0f} %" .replace("+-", "−"),
                 fontsize=13, color=navy)
        ax = fig.add_axes([0.1, 0.12, 0.8, 0.35], facecolor=mint)
        labels = ["Trajet\nambulance (s)", "Temps perdu\nambulance (s)", "Attente autos\n(×100 min)"]
        va = [a["amb_travel_mean"], a["amb_timeloss_mean"], a["total_wait_veh_s"] / 6000]
        vb = [b["amb_travel_mean"], b["amb_timeloss_mean"], b["total_wait_veh_s"] / 6000]
        x = range(3)
        ax.bar([i - 0.2 for i in x], va, 0.4, color=red, label="Sans RESCUE GREEN")
        ax.bar([i + 0.2 for i in x], vb, 0.4, color=green, label="Avec RESCUE GREEN")
        ax.set_xticks(list(x), labels)
        ax.spines[["top", "right"]].set_visible(False)
        ax.legend(frameon=False)
        fig.text(0.08, 0.05, "Sans = feux à cycle fixe + priorité ambulance au dernier moment. Avec = 31 feux pilotés "
                 "par apprentissage par renforcement. Résultats issus de la simulation SUMO du réseau réel.",
                 fontsize=7.5, color="#5B7268", wrap=True)
        pdf.savefig(fig, facecolor=mint)
        plt.close(fig)
    return buf.getvalue()
