"""Diagnostic municipal : simule une situation avec et sans RESCUE GREEN et produit un rapport PDF.

Sans RESCUE GREEN = la pratique actuelle : feux à cycle fixe + priorité donnée à l'ambulance au dernier
moment (préemption, 100 m). Avec RESCUE GREEN = coordination des 31 feux dans la simulation.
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
    s = SITUATIONS[situation] if isinstance(situation, str) else situation
    env = CityEnv(NET, [os.path.join(SCEN, "routes", "test", s["routes"])], sim_end=duration,
                  label=f"diag_{int(time.time() * 1000)}")
    try:
        obs = env.reset()
        if s["accident"]:
            speed = s.get("accident_speed_kmh", 5) / 3.6
            for e in env.conn.edge.getIDList():
                if not e.startswith(":") and s["accident"] in (env.conn.edge.getStreetName(e) or ""):
                    env.conn.edge.setMaxSpeed(e, speed)
        done, info = False, {}
        while not done:
            obs, _, done, info = env.step(policy(env, obs))
        return info
    finally:
        env.close()


def compare(situation, duration=900, progress=None):
    from marl import load_policy  # noqa: WPS433
    label = situation if isinstance(situation, str) else situation["label"]
    res = {}
    plan = [("sans", PreemptionMulti())]
    if os.path.exists(MODEL):
        plan.append(("avec", load_policy(MODEL)))
    for i, (k, pol) in enumerate(plan):
        if progress:
            progress(i / len(plan), f"Simulation {k} · {label}…")
        res[k] = _run(situation, pol, duration)
    if progress:
        progress(1.0, "Terminé")
    return res


def report_pdf(situation, res, description=None):
    """Rapport PDF d'une page (matplotlib, aucune dépendance en plus)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages

    navy, green, red, mint = "#14213D", "#1F8A7A", "#E63946", "#F2FAF6"
    a, b = res["sans"], res.get("avec")
    description = description or SITUATIONS.get(situation, {}).get("desc", "")
    buf = io.BytesIO()
    with PdfPages(buf) as pdf:
        fig = plt.figure(figsize=(8.27, 11.69), facecolor=mint)
        fig.text(0.08, 0.94, "RESCUE GREEN", fontsize=26, fontweight="bold", color=green)
        fig.text(0.08, 0.91, "Diagnostic municipal · centre de Tunis", fontsize=13, color=navy)
        fig.text(0.08, 0.875, f"Situation : {situation}", fontsize=12, color=navy, fontweight="bold")
        fig.text(0.08, 0.855, description, fontsize=10, color="#5B7268")
        rows = [
            ("Trajet moyen d'une ambulance", a["amb_travel_mean"], b["amb_travel_mean"] if b else None, "s"),
            ("Temps perdu par ambulance (feux, bouchons)", a["amb_timeloss_mean"],
             b["amb_timeloss_mean"] if b else None, "s"),
            ("Attente cumulée des automobilistes", a["total_wait_veh_s"] / 60,
             b["total_wait_veh_s"] / 60 if b else None, "min"),
            ("Ambulances arrivées", a["amb_arrived"], b["amb_arrived"] if b else None, ""),
        ]
        y = 0.80
        fig.text(0.08, y, "Indicateur", fontsize=10, color="#5B7268")
        fig.text(0.60, y, "Sans", fontsize=10, color=red)
        fig.text(0.76, y, "Avec", fontsize=10, color=green)
        for lab, va, vb, u in rows:
            y -= 0.035
            fig.text(0.08, y, lab, fontsize=11, color=navy)
            fig.text(0.60, y, f"{va:.0f} {u}", fontsize=11, color=red)
            fig.text(0.76, y, f"{vb:.0f} {u}" if vb is not None else "—",
                     fontsize=11, color=green, fontweight="bold")
        if b:
            gain = a["amb_timeloss_mean"] - b["amb_timeloss_mean"]
            wait_change = 100 * (b["total_wait_veh_s"] / max(a["total_wait_veh_s"], 1) - 1)
            fig.text(0.08, y - 0.06, f"Gain de temps estimé par ambulance dans ce scénario : {gain:.0f} s",
                     fontsize=13,
                     color=green, fontweight="bold")
            fig.text(0.08, y - 0.09, f"Variation de l'attente autos : {wait_change:+.0f} %",
                     fontsize=13, color=navy)
        else:
            fig.text(0.08, y - 0.06, "Comparaison RESCUE GREEN indisponible pour cette simulation.",
                     fontsize=12, color=red, fontweight="bold")
        ax = fig.add_axes([0.1, 0.12, 0.8, 0.35], facecolor=mint)
        labels = ["Trajet\nambulance (s)", "Temps perdu\nambulance (s)", "Attente autos\n(×100 min)"]
        va = [a["amb_travel_mean"], a["amb_timeloss_mean"], a["total_wait_veh_s"] / 6000]
        x = range(3)
        ax.bar([i - 0.2 for i in x], va, 0.4, color=red, label="Sans RESCUE GREEN")
        if b:
            vb = [b["amb_travel_mean"], b["amb_timeloss_mean"], b["total_wait_veh_s"] / 6000]
            ax.bar([i + 0.2 for i in x], vb, 0.4, color=green, label="Avec RESCUE GREEN")
        ax.set_xticks(list(x), labels)
        ax.spines[["top", "right"]].set_visible(False)
        ax.legend(frameon=False)
        conclusion = ("Sans = feux à cycle fixe + priorité ambulance au dernier moment. Avec = coordination des "
                      "31 feux dans la simulation." if b else
                      "Référence simulée ; les résultats avec RESCUE GREEN ne sont pas disponibles.")
        fig.text(0.08, 0.05, conclusion + " Résultats de simulation, sans garantie de résultat en circulation réelle.",
                 fontsize=7.5, color="#5B7268", wrap=True)
        pdf.savefig(fig, facecolor=mint)
        plt.close(fig)
    return buf.getvalue()
