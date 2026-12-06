"""RESCUE GREEN — plateforme web (Streamlit).

Lancer :  streamlit run app/app.py
Comptes de démonstration : app/auth.py (affichés aussi sur la page de connexion).
"""
import math
import os
import random
import sys
import time

import pandas as pd
import pydeck as pdk
import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from auth import DEMO_ACCOUNTS, ROLE_LABEL, ROLE_PAGES, authenticate  # noqa: E402
from engine import AMB_PAR_HOPITAL, STOP_S, URGENCES, Engine, fmt_s  # noqa: E402
from history import HISTORY_ERRORS, history_backend, list_missions  # noqa: E402

st.set_page_config(page_title="RESCUE GREEN", page_icon="🚑", layout="wide", initial_sidebar_state="auto")

NAVY, ROAD, GREEN, NEON, RED, AMBER, MINT, WATER = ("#14213D", "#1E2D50", "#1F8A7A", "#2EE6A8", "#E63946",
                                                    "#F4A261", "#F2FAF6", "#D8F0E6")
ENDED = ("arrivée", "annulée", "interrompue")
# Temps perdu / temps de trajet libre sur les scénarios de test de Tunis : préemption ≈ 0,9 ; IPPO ≈ 0,2.
LOSS_RATIO_PREEMPTION = 0.9

# ===================================================================== style
st.markdown(f"""<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;800&display=swap');
html, body, [class*="css"], .stMarkdown, button, input, textarea, select {{font-family: Inter, sans-serif !important;}}
header[data-testid="stHeader"] {{background:rgba(242,250,246,.94);backdrop-filter:blur(10px);
    border-bottom:1px solid #DDEFE7;}}
.stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"] {{background:{MINT};color:{NAVY};}}
.block-container {{padding: 2.35rem 2rem 3rem; max-width: 1560px;}}
/* ---- barre latérale ---- */
section[data-testid="stSidebar"] {{background:{NAVY};}}
section[data-testid="stSidebar"] p, section[data-testid="stSidebar"] span, section[data-testid="stSidebar"] div {{color:#D8F0E6;}}
section[data-testid="stSidebar"] button {{justify-content:flex-start !important;border:0 !important;box-shadow:none !important;
    border-radius:11px !important;min-height:2.6rem;font-weight:500 !important;}}
section[data-testid="stSidebar"] button[kind="secondary"],
section[data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"] {{background:transparent !important;}}
section[data-testid="stSidebar"] button[kind="secondary"] p,
section[data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"] p {{color:#AFC6C0 !important;}}
section[data-testid="stSidebar"] button[kind="secondary"]:hover,
section[data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"]:hover {{background:rgba(255,255,255,.07) !important;}}
section[data-testid="stSidebar"] button[kind="secondary"]:hover p,
section[data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"]:hover p {{color:#fff !important;}}
section[data-testid="stSidebar"] button[kind="primary"],
section[data-testid="stSidebar"] button[data-testid="stBaseButton-primary"] {{background:{GREEN} !important;}}
section[data-testid="stSidebar"] button[kind="primary"] p,
section[data-testid="stSidebar"] button[data-testid="stBaseButton-primary"] p {{color:#fff !important;font-weight:600;}}
.rg-brand {{display:inline-block;background:{GREEN};color:#fff !important;font-weight:800;padding:7px 13px;border-radius:10px;
    border:3px solid #fff;letter-spacing:1.5px;font-size:16px;margin:2px 0 14px}}
.rg-side {{background:{ROAD};border-radius:13px;padding:10px 12px;font-size:12.5px;line-height:1.8;margin-bottom:12px}}
.rg-side b {{color:#fff !important;font-size:14px}}
.rg-live {{display:inline-block;width:9px;height:9px;border-radius:50%;background:{NEON};margin-right:7px;
    animation:rgp 1.4s infinite;vertical-align:middle}}
@keyframes rgp {{50% {{opacity:.25}}}}
/* ---- contenu ---- */
.rg-title {{padding-bottom:12px;border-bottom:1px solid #DDEFE7}}
.rg-title h2 {{margin:0;font-weight:800;font-size:26px;letter-spacing:-.35px;color:{NAVY}}}
.rg-title p {{margin:4px 0 0;color:#5B7268;font-size:14px}}
.rg-pill {{display:inline-block;background:{GREEN};color:#fff;border-radius:999px;padding:6px 14px;font-size:13px;font-weight:600}}
.rg-pill.off {{background:{AMBER};color:{NAVY}}}
.rg-kpi {{background:#fff;border:1px solid #DDEFE7;border-radius:16px;padding:13px 15px;height:100%}}
.rg-kpi .t {{font-size:12.5px;color:#5B7268;display:flex;justify-content:space-between;align-items:center}}
.rg-kpi .v {{font-weight:800;font-size:27px;color:{NAVY};margin:3px 0 2px;line-height:1.15}}
.rg-kpi.g {{background:{GREEN};border-color:{GREEN}}} .rg-kpi.g .t {{color:{WATER}}} .rg-kpi.g .v {{color:#fff}}
.rg-card {{background:#fff;border:1px solid #DDEFE7;border-radius:16px;padding:13px 15px;margin-bottom:11px}}
.rg-card.g {{background:{GREEN};border-color:{GREEN}}} .rg-card.g .rg-lab {{color:{WATER}}} .rg-card.g .rg-big {{color:#fff}}
.rg-big {{font-weight:800;font-size:26px;color:{NAVY};line-height:1.12}}
.rg-lab {{font-size:13px;color:#5B7268}}
.rg-ev {{font-size:13.5px;padding:8px 11px;border-radius:11px;margin-bottom:7px;background:{MINT};border-left:5px solid {GREEN}}}
.rg-ev.alerte {{border-left-color:{AMBER}}} .rg-ev.ok {{border-left-color:#2EB872}}
.rg-tl {{display:flex;align-items:center;margin:9px 0 3px}}
.rg-dot {{width:26px;height:26px;border-radius:50%;background:#E3EFEA;color:#5B7268;font-size:12px;font-weight:700;
    display:flex;align-items:center;justify-content:center;flex-shrink:0}}
.rg-dot.ok {{background:{GREEN};color:#fff}}
.rg-seg {{flex:1;height:6px;background:#E3EFEA;position:relative;border-radius:3px}}
.rg-seg span {{position:absolute;left:0;top:0;height:6px;background:{GREEN};border-radius:3px}}
.rg-steps {{display:flex;justify-content:space-between;font-size:12px;color:#5B7268}}
.rg-mini {{background:{MINT};border-radius:12px;padding:8px 11px}} .rg-mini.g {{background:{GREEN}}}
.rg-mini.g .rg-lab {{color:{WATER}}} .rg-mini.g b {{color:#fff}}
.rg-smur {{background:#fff;border:1px solid #DDEFE7;border-radius:14px;padding:10px 14px}}
.rg-bar {{height:7px;border-radius:4px;background:#E3EFEA;margin-top:7px}}
.rg-bar span {{display:block;height:7px;border-radius:4px;background:{GREEN}}}
.rg-legend {{display:flex;flex-wrap:wrap;gap:5px 15px;padding:7px 11px;margin:7px 0 4px;background:{MINT};
    border-radius:10px;color:#33483F;font-size:12.5px}}
.rg-empty {{text-align:center;padding:28px 14px}} .rg-empty .ic {{font-size:38px}}
.rg-cmp {{background:#fff;border:1px solid #DDEFE7;border-radius:16px;padding:15px 17px}}
.rg-cmp .h {{font-size:12px;font-weight:600;letter-spacing:.5px}} .rg-cmp .n {{font-weight:800;font-size:32px}}
.rg-fill {{height:11px;border-radius:6px;margin-top:4px}}
div[data-testid="stVerticalBlockBorderWrapper"] {{background:#fff;border-radius:16px !important;border-color:#DDEFE7 !important}}
div[data-testid="stVerticalBlockBorderWrapper"] {{box-shadow:0 6px 22px rgba(20,33,61,.045)}}
.stButton > button, .stDownloadButton > button, .stFormSubmitButton > button {{
    border-radius:11px;font-weight:600;min-height:2.65rem;transition:all .16s ease;
    border-color:#D4E5DC;background:#fff;color:{NAVY};}}
.stButton > button:hover, .stDownloadButton > button:hover, .stFormSubmitButton > button:hover {{
    border-color:{GREEN};color:{GREEN};box-shadow:0 4px 12px rgba(31,138,122,.12);}}
.stButton > button[kind="primary"], .stButton > button[data-testid="stBaseButton-primary"],
.stDownloadButton > button[kind="primary"], .stFormSubmitButton > button[kind="primary"] {{
    background:{GREEN} !important;border-color:{GREEN} !important;color:#fff !important;}}
.stButton > button[kind="primary"]:hover, .stButton > button[data-testid="stBaseButton-primary"]:hover,
.stDownloadButton > button[kind="primary"]:hover, .stFormSubmitButton > button[kind="primary"]:hover {{
    background:#176E62 !important;border-color:#176E62 !important;transform:translateY(-1px);}}
div[data-testid="stMetric"] {{background:#fff;border:1px solid #DDEFE7;border-radius:14px;padding:11px 14px;}}
div[data-testid="stMetricLabel"] {{color:#5B7268;font-size:12px;}}
div[data-testid="stMetricValue"] {{font-size:1.45rem;font-weight:800;color:{NAVY}}}
div[data-testid="stAlert"] {{border-radius:13px;border-left-width:4px;}}
div[data-testid="stDataFrame"] {{border:1px solid #DDEFE7;border-radius:13px;overflow:hidden;}}
div[data-baseweb="select"] > div, div[data-testid="stTextInput"] input,
div[data-testid="stNumberInput"] input {{background:#fff;border-color:#D4E5DC;border-radius:10px;}}
div[data-baseweb="select"] > div:focus-within, div[data-testid="stTextInput"] input:focus,
div[data-testid="stNumberInput"] input:focus {{border-color:{GREEN};box-shadow:0 0 0 2px rgba(31,138,122,.13);}}
div[data-testid="stCaptionContainer"] {{color:#60766E;}}
.st-key-hero {{background:{NAVY};border-radius:20px;padding:18px 18px 14px}}
.st-key-hero p, .st-key-hero span {{color:#D8F0E6}}
@media (max-width: 900px) {{.block-container {{padding-left:1rem;padding-right:1rem}}}}
@media (max-width: 700px) {{
    .block-container {{padding:1.65rem .75rem 1.25rem}}
    .rg-title h2 {{font-size:21px}}
    .rg-kpi {{padding:11px 12px}}
    .rg-kpi .v {{font-size:23px}}
    .rg-cmp {{padding:12px}}
    .rg-cmp .n {{font-size:25px}}
    .rg-steps {{font-size:10px}}
    div[data-testid="stMetric"] {{padding:9px 10px}}
    .stButton > button, .stDownloadButton > button, .stFormSubmitButton > button {{min-height:2.85rem}}
}}
/* ---- identité visuelle hôpital / secours ---- */
.stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"] {{background:radial-gradient(circle at 80% -10%,#d8f7ef 0,transparent 35%),linear-gradient(135deg,#f4fbfa,#e8f5f3) !important;color:#12324b;}}
header[data-testid="stHeader"] {{background:rgba(244,251,250,.92);border-bottom:1px solid #cfe5e0;}}
.block-container {{max-width:1680px;padding:2.4rem 2.8rem 4rem;}}
.rg-title {{border-bottom:1px solid #c8e1dc;padding-bottom:18px;}}
.rg-title h2 {{color:#12324b;font-size:30px;letter-spacing:-.7px;}}
.rg-title p,.rg-lab {{color:#55756f;}}
.rg-brand {{background:linear-gradient(135deg,#0b9b86,#0877a5);border:3px solid #fff;box-shadow:0 7px 20px rgba(8,119,165,.2);}}
.rg-brand::before {{content:'✚';font-size:14px;margin-right:8px;color:#bfffee;}}
.rg-kpi,.rg-card,.rg-cmp,.rg-smur {{background:rgba(255,255,255,.94);border:1px solid #cfe5e0;box-shadow:0 10px 28px rgba(19,69,78,.09);}}
.rg-kpi .t,.rg-kpi .v,.rg-big {{color:#12324b;}}
.rg-kpi .t,.rg-lab {{color:#55756f;}}
.rg-kpi.g,.rg-card.g {{background:linear-gradient(135deg,#0c9f89,#087ba0);border-color:#21c9ab;box-shadow:0 12px 30px rgba(12,159,137,.22);}}
.rg-kpi.g .t,.rg-kpi.g .v,.rg-card.g .rg-lab,.rg-card.g .rg-big {{color:#fff;}}
.rg-mini {{background:#e6f6f2;color:#12324b;}}
.rg-legend {{background:#fff;border:1px solid #cfe5e0;color:#315a58;padding:12px 15px;box-shadow:0 5px 15px rgba(19,69,78,.06);}}
.rg-ev {{color:#173b4e;background:#fff;border:1px solid #d4e9e4;box-shadow:0 4px 12px rgba(19,69,78,.06);}}
div[data-testid="stVerticalBlockBorderWrapper"] {{background:rgba(255,255,255,.78) !important;border-color:#cfe5e0 !important;border-radius:20px !important;box-shadow:0 14px 35px rgba(19,69,78,.08);}}
.st-key-hero {{background:linear-gradient(145deg,#123b59,#087f83);border:1px solid #79dcca;box-shadow:0 22px 60px rgba(19,69,78,.2);}}
.st-key-hero p,.st-key-hero span {{color:#d9fff5;}}
div[data-testid="stMetric"] {{background:#fff;border-color:#cfe5e0;}}
div[data-testid="stMetricLabel"] {{color:#55756f;}} div[data-testid="stMetricValue"] {{color:#12324b;}}
.stButton > button,.stFormSubmitButton > button {{border:1px solid #b9d9d2;background:#fff;color:#12324b;box-shadow:0 4px 12px rgba(19,69,78,.06);}}
.stButton > button[kind="primary"],.stFormSubmitButton > button[kind="primary"] {{background:linear-gradient(135deg,#0caa91,#087ca0) !important;border-color:#0caa91 !important;box-shadow:0 8px 22px rgba(12,170,145,.2);}}
section[data-testid="stSidebar"] {{background:linear-gradient(180deg,#dff4ef,#c9e9e5) !important;border-right:1px solid #b5d8d2;}}
section[data-testid="stSidebar"] p,section[data-testid="stSidebar"] span,section[data-testid="stSidebar"] div {{color:#123f54;}}
section[data-testid="stSidebar"] button[kind="primary"] {{background:linear-gradient(135deg,#0caa91,#087ca0) !important;}}
section[data-testid="stSidebar"] button[kind="secondary"] p,
section[data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"] p {{color:#28596d !important;font-weight:600 !important;}}
section[data-testid="stSidebar"] button[kind="secondary"]:hover p,
section[data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"]:hover p {{color:#087c83 !important;}}
.rg-side {{background:#fff;border:1px solid #b9dcd6;color:#28596d;box-shadow:0 6px 18px rgba(19,69,78,.08);}}
.rg-side b {{color:#12324b !important;}}
.rg-legend span {{display:inline-flex;align-items:center;gap:4px;font-weight:600;}}
</style>""", unsafe_allow_html=True)


@st.cache_resource(show_spinner="Démarrage de la ville de Tunis…")
def get_engine():
    return Engine(speed=3.0)


# ===================================================================== utilitaires
def hexrgb(h, a=255):
    h = h.lstrip("#")
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)] + [a]


def ascii_label(text):
    """Étiquettes de carte en caractères simples (le calque de texte de la carte ne gère que l'ASCII)."""
    import unicodedata
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().replace("'", " ").upper()


def fmt_clock(t):
    t = int(t) + 8 * 3600          # la journée simulée commence à 8 h
    return f"{t // 3600 % 24:02d}:{t // 60 % 60:02d}"


def fmt_signed_s(seconds):
    return ("+" if seconds >= 0 else "−") + fmt_s(abs(seconds))


def now():
    return eng.snapshot.get("t", 0)


def eta_gap(m):
    """Écart à l'estimation faite au départ : positif = en avance, négatif = en retard."""
    total = (m["t_end"] - m["t0"]) if m["phase"] == "arrivée" else max(0.0, now() - m["t0"]) + m["eta"]
    return m["eta_initial"] - total


def time_saved(m):
    """Temps gagné estimé par rapport à la préemption classique (rapports mesurés sur les scénarios de test)."""
    if m.get("mode", "intelligent") != "intelligent":
        return 0.0
    end = m["t_end"] if m.get("t_end") is not None else now()
    free = max(0.0, end - m["t0"] - STOP_S - m.get("timeloss", 0.0))
    return max(0.0, free * LOSS_RATIO_PREEMPTION - m.get("timeloss", 0.0))


def safe(fn, *args):
    """Appelle le moteur ; en cas d'échec, message simple au lieu d'une erreur Python."""
    try:
        return fn(*args)
    except Exception as exc:          # message lisible pour l'utilisateur
        st.error(f"L'opération n'a pas pu aboutir : {exc}")
        return None


def spark(values, color):
    if len(values) < 2:
        values = [0, 0]
    lo, hi = min(values), max(values)
    pts = " ".join(f"{i * 100 / (len(values) - 1):.1f},{24 - (v - lo) / ((hi - lo) or 1) * 20:.1f}"
                   for i, v in enumerate(values))
    return (f'<svg viewBox="0 0 100 26" preserveAspectRatio="none" style="width:100%;height:24px">'
            f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="2.2" '
            f'vector-effect="non-scaling-stroke"/></svg>')


def kpis(items):
    """items : (titre, valeur, série pour la courbe ou None, vert ?)."""
    cols = st.columns(len(items))
    for col, (title, value, series, green) in zip(cols, items):
        curve = spark(series, "#FFFFFF" if green else GREEN) if series is not None else ""
        col.markdown(f'<div class="rg-kpi {"g" if green else ""}"><div class="t"><span>{title}</span>'
                     f'<span class="rg-live"></span></div><div class="v">{value}</div>{curve}</div>',
                     unsafe_allow_html=True)


def series(key):
    points = getattr(eng, "series", None)
    if points is None:
        return None
    return [p[key] for p in points] or [0]


def title(text, sub, right=None):
    c1, c2 = st.columns([3, 1.2], vertical_alignment="center")
    c1.markdown(f'<div class="rg-title"><h2>{text}</h2><p>{sub}</p></div>', unsafe_allow_html=True)
    with c2:
        if right is None:
            on = eng.mode == "intelligent"
            st.markdown(f'<div style="text-align:right"><span class="rg-pill {"" if on else "off"}">● '
                        f'{"Coordination active" if on else "Préemption classique"}</span></div>',
                        unsafe_allow_html=True)
        else:
            right()


def card(label, value, sub="", green=False):
    st.markdown(f'<div class="rg-card {"g" if green else ""}"><div class="rg-lab">{label}</div>'
                f'<div class="rg-big">{value}</div><div class="rg-lab">{sub}</div></div>', unsafe_allow_html=True)


def empty(icon, head, text):
    st.markdown(f'<div class="rg-card rg-empty"><div class="ic">{icon}</div><b>{head}</b><br>'
                f'<span class="rg-lab">{text}</span></div>', unsafe_allow_html=True)


def legend(congestion=False):
    items = ["🟢 Fluide", "🟠 Ralenti", "🔴 Bouchon"] if congestion else []
    items += ["🟢 Feu ouvert pour une ambulance", "🟠 Ambulance en approche", "⚫ Feu normal", "🔴 Hôpital",
              "🔵 Ambulances (SMUR)", "⚪ Ambulance et son trajet"]
    st.markdown('<div class="rg-legend">' + "".join(f"<span>{i}</span>" for i in items) + "</div>",
                unsafe_allow_html=True)


def timeline(m):
    phase = m["phase"]
    elapsed = max(0.0, (m["t_end"] or now()) - m["t0"])
    prog = 1.0 if phase == "arrivée" else elapsed / max(elapsed + m["eta"], 1)
    p1 = min(1.0, prog / 0.5) if phase == "vers le patient" else 1.0
    p2 = 0.0 if phase in ("vers le patient", "sur place") else (1.0 if phase == "arrivée" else max(0.0, (prog - .5) / .5))
    d2 = "ok" if phase in ("sur place", "vers l'hôpital", "arrivée") else ""
    d3 = "ok" if phase == "arrivée" else ""
    return (f'<div class="rg-tl"><div class="rg-dot ok">1</div><div class="rg-seg"><span style="width:{p1 * 100:.0f}%">'
            f'</span></div><div class="rg-dot {d2}">2</div><div class="rg-seg"><span style="width:{p2 * 100:.0f}%">'
            f'</span></div><div class="rg-dot {d3}">3</div></div><div class="rg-steps"><span>Départ</span>'
            f'<span>Patient</span><span>Hôpital</span></div>')


def notifications(role, hospital=None):
    key = f"seen_{role}"
    last = st.session_state.get(key, 0)
    new = [e for e in eng.events if e["id"] > last and (role is None or e["role"] in (role, "all"))
           and (hospital is None or e["hospital"] in (None, hospital))]
    for e in new[-3:]:
        st.toast(e["text"], icon="🚑" if role == "samu" else ("🏥" if role == "hopital" else "🚦"))
    if eng.events:
        st.session_state[key] = eng.events[-1]["id"]


def feed(role, hospital=None, n=7):
    evs = [e for e in reversed(eng.events) if (role is None or e["role"] in (role, "all"))
           and (hospital is None or e["hospital"] in (None, hospital))][:n]
    if not evs:
        st.caption("Aucune notification pour le moment.")
    for e in evs:
        st.markdown(f'<div class="rg-ev {e["level"]}"><b>{fmt_clock(e["t"])}</b> · {e["text"]}</div>',
                    unsafe_allow_html=True)


# ===================================================================== cartes
PLACES = [{"name": n, "lat": la, "lon": lo} for n, la, lo in [
    ("BAB SAADOUN", 36.8097, 10.1640), ("BAB SOUIKA", 36.8048, 10.1695), ("MEDINA", 36.7985, 10.1705),
    ("EL MELLASSINE", 36.7945, 10.1575), ("KASBAH", 36.7995, 10.1660), ("BAB EL KHADRA", 36.8075, 10.1745),
    ("BAB LAASSAL", 36.8100, 10.1700)]]
BASEMAP = "https://basemaps.cartocdn.com/gl/positron-nolabels-gl-style/style.json"


def road_layer(snap, congestion=False, pickable=False, selected_edge=None):
    cong = snap.get("congestion", {}) if congestion else {}
    width = {"primary": 16, "trunk": 16, "secondary": 13, "tertiary": 9}
    data = []
    for r in eng.roads:
        if r["edge"] == selected_edge:
            col = hexrgb("#0B8F72")
        elif r["edge"] in cong:
            v = cong[r["edge"]]
            col = hexrgb("#2EB872") if v > 0.7 else (hexrgb(AMBER) if v > 0.35 else hexrgb(RED))
        else:
            col = hexrgb(ROAD, 165)
        data.append({"edge": r["edge"], "path": r["path"], "color": col, "name": r["name"] or "rue sans nom",
                     "w": 24 if r["edge"] == selected_edge else width.get(r["type"], 5)})
    return pdk.Layer("PathLayer", data, id="roads", get_path="path", get_color="color", get_width="w",
                     width_min_pixels=1.5, pickable=pickable, auto_highlight=pickable)


def make_map(snap, congestion=False, hospital=None, cars=False, three_d=False, zoom=None, pickable=False,
             selected_edge=None):
    zoom = zoom or (14.55 if three_d else 14.2)
    ambs = snap.get("ambulances", [])
    if hospital:
        ambs = [a for a in ambs if eng.missions.get(a["id"], {}).get("hospital") == hospital]
    layers = [road_layer(snap, congestion, pickable=pickable, selected_edge=selected_edge)]
    by_edge = {r["edge"]: r["path"] for r in eng.roads}
    trails = [{"path": [p for e in a.get("route", []) if e in by_edge for p in by_edge[e]]} for a in ambs]
    if trails:
        layers.append(pdk.Layer("PathLayer", trails, get_path="path", get_color=hexrgb(NEON, 225), get_width=24,
                                width_min_pixels=5, joint_rounded=True, cap_rounded=True))
    if cars and snap.get("cars"):
        layers.append(pdk.Layer("ScatterplotLayer", [{"p": c} for c in snap["cars"]], get_position="p",
                                get_fill_color=hexrgb("#5B6B85", 200), get_radius=10, radius_min_pixels=2.5,
                                radius_max_pixels=7))
    buildings = getattr(eng, "buildings", [])
    if three_d and buildings:
        layers.append(pdk.Layer("PolygonLayer", buildings, get_polygon="polygon", extruded=True,
                                get_elevation="h", get_fill_color="c",
                                get_line_color=[200, 214, 208], line_width_min_pixels=0.5, wireframe=False))
    col = {"ambulance": "#13C98B", "attente": "#F59E45", "normal": "#203A5B"}
    tls = [dict(t, c=hexrgb(col[t["state"]]), e=65 if t["state"] == "ambulance" else 34,
                r=34 if t["state"] == "ambulance" else 24,
                label=("FEU VERT · AMBULANCE" if t["state"] == "ambulance" else
                       ("AMBULANCE PROCHE" if t["state"] == "attente" else "FEU NORMAL")))
           for t in snap.get("tls", [])]
    if three_d:
        layers.append(pdk.Layer("ColumnLayer", tls, get_position="[lon, lat]", get_elevation="e", radius=9,
                                get_fill_color="c", extruded=True, disk_resolution=12))
    else:
        layers.append(pdk.Layer("ScatterplotLayer", tls, get_position="[lon, lat]", get_fill_color="c",
                                get_line_color=[255, 255, 255], stroked=True, line_width_min_pixels=3, get_radius="r",
                                radius_min_pixels=6, radius_max_pixels=11))
        active_tls = [t for t in tls if t["state"] in ("ambulance", "attente")]
        if active_tls:
            layers.append(pdk.Layer("TextLayer", active_tls, get_position="[lon, lat, 20]", get_text="label",
                                    get_size=11, get_color=[18, 50, 75, 255], get_pixel_offset=[0, -25],
                                    font_weight=800))
    hos = [{"lon": h["lon"], "lat": h["lat"], "name": ascii_label(n.replace("Hôpital ", ""))}
           for n, h in eng.hospitals.items()]
    bas = [{"lon": b["lon"], "lat": b["lat"]} for b in eng.bases.values()]
    z = 48 if three_d else 0
    layers += [pdk.Layer("ScatterplotLayer", hos, get_position="[lon, lat]", get_fill_color=hexrgb(RED),
                         get_line_color=[255, 255, 255], stroked=True, line_width_min_pixels=3, get_radius=40,
                         radius_min_pixels=10, radius_max_pixels=16),
               pdk.Layer("ScatterplotLayer", bas, get_position="[lon, lat]", get_fill_color=hexrgb("#378ADD"),
                         get_radius=18, radius_min_pixels=5, radius_max_pixels=8),
               pdk.Layer("TextLayer", hos, get_position=f"[lon, lat, {z}]", get_text="name", get_size=12,
                         get_color=hexrgb("#A32D2D"), get_pixel_offset=[0, -16], font_weight=700)]
    inc = [{"lon": m["lon"], "lat": m["lat"]} for m in eng.missions.values()
           if m["phase"] == "vers le patient" and (hospital is None or m["hospital"] == hospital)]
    if inc:
        layers.append(pdk.Layer("ScatterplotLayer", inc, get_position="[lon, lat]", get_fill_color=hexrgb(RED, 140),
                                get_radius=50, radius_min_pixels=13, radius_max_pixels=20))
    if ambs:
        layers += [pdk.Layer("ScatterplotLayer", ambs, get_position="[lon, lat, 2]", get_fill_color=[255, 255, 255],
                             get_line_color=hexrgb(RED), stroked=True, line_width_min_pixels=4, get_radius=36,
                             radius_min_pixels=10, radius_max_pixels=15),
                   pdk.Layer("ScatterplotLayer", ambs, get_position="[lon, lat, 3]", get_fill_color=hexrgb(RED, 45),
                             get_radius=70, radius_min_pixels=17, radius_max_pixels=24),
                   pdk.Layer("TextLayer", ambs, get_position=f"[lon, lat, {z}]", get_text="label", get_size=14,
                             get_color=hexrgb(NAVY), get_pixel_offset=[0, -18], font_weight=800)]
    layers.append(pdk.Layer("TextLayer", PLACES, get_position=f"[lon, lat, {z + 20}]", get_text="name", get_size=13,
                            get_color=hexrgb("#5B7268", 230), font_weight=700))
    view = pdk.ViewState(latitude=36.8018, longitude=10.1645, zoom=zoom, pitch=52 if three_d else 0,
                         bearing=-17 if three_d else 0)
    return pdk.Deck(layers=layers, initial_view_state=view, map_provider="carto", map_style=BASEMAP,
                    tooltip={"html": "<b>{label}</b><br/>État : {state}<br/>Route : {route}",
                             "style": {"backgroundColor": "#10233f", "color": "white"}})


# ===================================================================== connexion
def page_login():
    left, right = st.columns([1.3, 1], gap="large", vertical_alignment="center")
    with left:
        with st.container(key="hero"):
            st.markdown(f'<span class="rg-brand">RESCUE GREEN</span>'
                        f'<div style="font-weight:800;font-size:27px;color:#fff;line-height:1.25">Des feux coordonnés '
                        f'qui ouvrent la route aux ambulances</div><p style="margin:6px 0 10px;font-size:14px">'
                        f'Réseau routier du centre de Tunis simulé en direct</p>',
                        unsafe_allow_html=True)
            st.pydeck_chart(make_map(eng.snapshot, three_d=False, zoom=14.3), height=300, key="login_map")
            stats = [("−61 à −86 %", "de temps perdu en test"), ("31", "feux dans la zone simulée"),
                     ("5", "hôpitaux réels")]
            cols = st.columns(3)
            for c, (v, l) in zip(cols, stats):
                c.markdown(f'<div style="background:{ROAD};border-radius:12px;padding:9px 11px">'
                           f'<div style="font-weight:800;font-size:20px;color:{NEON}">{v}</div>'
                           f'<div style="font-size:12px;color:#AFC6C0">{l}</div></div>', unsafe_allow_html=True)
            st.caption("Écarts mesurés dans les scénarios de test simulés, pas une garantie en circulation réelle.")
    with right:
        with st.container(border=True):
            st.markdown("## Connexion")
            st.caption("Chaque compte ouvre l'espace de son métier : SAMU, centre de trafic, hôpital ou mairie.")
            with st.form("login", border=False):
                user = st.text_input("Identifiant", placeholder="samu")
                pwd = st.text_input("Mot de passe", type="password")
                ok = st.form_submit_button("Se connecter", type="primary", use_container_width=True)
            if ok:
                if not user or not pwd:
                    st.error("Saisissez votre identifiant et votre mot de passe.")
                else:
                    profile = authenticate(user, pwd)
                    if profile is None:
                        st.error("Identifiant ou mot de passe incorrect.")
                    else:
                        st.session_state.user = profile
                        st.session_state.page = "Tableau de bord"
                        st.rerun()
            with st.expander("Comptes de démonstration"):
                st.dataframe(pd.DataFrame(DEMO_ACCOUNTS, columns=["Identifiant", "Mot de passe", "Espace"]),
                             hide_index=True, use_container_width=True)
                st.caption("Authentification de démonstration : mots de passe stockés sous forme d'empreinte.")


# ===================================================================== tableau de bord
DEMO_URGENCES = ["Urgence vitale (arrêt cardiaque, accident grave)", "Enfant", "AVC / malaise neurologique"]


def launch_demo():
    """Mode démonstration : 3 interventions simultanées vers 3 hôpitaux différents."""
    rng = random.Random(int(time.time()))
    hosp_mid = [eng.edges[h["edge"]]["mid"] for h in eng.hospitals.values()]
    cands = [e for e in eng.ok if eng.edges[e]["len"] > 60 and eng.edges[e]["type"] in ("primary", "secondary",
                                                                                          "tertiary", "residential")
             and min(math.dist(eng.edges[e]["mid"], h) for h in hosp_mid) > 600]
    sent = 0
    for urg in DEMO_URGENCES:
        for _ in range(6):
            prop = safe(eng.propose, rng.choice(cands), urg)
            if prop and "error" not in prop and safe(eng.dispatch, prop):
                sent += 1
                break
    st.toast(f"Démonstration lancée : {sent} ambulance(s) envoyée(s).", icon="🚑")


def page_dashboard():
    u = st.session_state.user

    def demo_btn():
        if u["role"] in ("admin", "samu") and st.button("▶  Lancer la démonstration", type="primary",
                                                         use_container_width=True):
            launch_demo()
    title(f"Bonjour, {u['name']}", "Centre de Tunis · 31 feux connectés · simulation en direct", demo_btn)
    live_dashboard()


@st.fragment(run_every="4s")
def live_dashboard():
    u = st.session_state.user
    k = eng.kpis()
    gain = sum(time_saved(m) for m in eng.missions.values() if m["phase"] == "arrivée")
    kpis([("Temps gagné estimé · journée simulée", fmt_s(gain), None, True),
          ("Ambulances en route", k["active"], series("active"), False),
          ("Feux ouverts pour les ambulances", k["opened"], series("opened"), False),
          ("Axes en bouchon", f"{k['jams']} / {k['roads_watched']}", series("jams"), False)])
    st.write("")
    left, right = st.columns([1.7, 1], gap="medium")
    with left, st.container(border=True):
        st.markdown("**Tunis en direct**")
        st.pydeck_chart(make_map(eng.snapshot, congestion=True, three_d=False), height=470, key="dash_map")
        legend(congestion=True)
    with right:
        act = sorted([m for m in eng.missions.values() if m["phase"] not in ENDED], key=lambda m: m["num"])
        with st.container(border=True):
            if act:
                m = act[0]
                st.markdown(f"**Mission en cours · Ambulance {m['num']}**  \n"
                            f"<span class='rg-lab'>{m['urgence']} · {m['base']} → "
                            f"{m['hospital'].replace('Hôpital ', '')}</span>", unsafe_allow_html=True)
                st.markdown(timeline(m), unsafe_allow_html=True)
                a, b = st.columns(2)
                a.markdown(f'<div class="rg-mini"><div class="rg-lab">Arrivée estimée dans</div><b style="font-size:19px">'
                           f'{fmt_s(m["eta"])}</b></div>', unsafe_allow_html=True)
                b.markdown(f'<div class="rg-mini g"><div class="rg-lab">Temps gagné estimé</div>'
                           f'<b style="font-size:19px">{fmt_s(time_saved(m))}</b></div>', unsafe_allow_html=True)
                if len(act) > 1:
                    st.caption(f"+ {len(act) - 1} autre(s) ambulance(s) en route")
            else:
                empty("🚑", "Aucune mission en cours", "Lancez la démonstration ou créez une intervention.")
        with st.container(border=True):
            st.markdown("**Notifications**")
            role = {"samu": "samu", "trafic": "trafic", "hopital": "hopital"}.get(u["role"])
            feed(role, hospital=u.get("hospital"), n=5)


# ===================================================================== statistiques (admin)
TEST_RESULTS = pd.DataFrame(
    [("Faible", 194.8, 136.9, 19.8), ("Moyen", 159.9, 74.5, 22.3), ("Fort", 222.0, 142.9, 55.9)],
    columns=["Trafic", "Feux fixes", "Préemption", "RESCUE GREEN"]).set_index("Trafic")


def page_stats():
    title("Statistiques", "Bilan des interventions et résultats des scénarios de test")
    try:
        rows = list_missions(500)
    except HISTORY_ERRORS as exc:
        st.error(f"Historique local indisponible : {exc}")
        rows = []
    done = [r for r in rows if r["status"] == "arrivée"]
    live_done = [m for m in eng.missions.values() if m["phase"] == "arrivée"]
    st.caption("Les indicateurs d'historique portent sur les 500 interventions les plus récentes au maximum.")
    kpis([("Interventions affichées", len(rows), None, False),
          ("Taux d'arrivée à l'hôpital", f"{100 * len(done) / len(rows):.0f} %" if rows else "—", None, False),
          ("Temps gagné estimé · journée simulée", fmt_s(sum(time_saved(m) for m in live_done)), None, True),
          ("Feux ouverts · historique affiché", sum(r["opened_lights"] for r in rows), None, False)])
    st.write("")
    c1, c2 = st.columns(2, gap="medium")
    with c1, st.container(border=True):
        st.markdown("**Interventions par hôpital**")
        if rows:
            st.bar_chart(pd.Series([r["hospital"].replace("Hôpital ", "") for r in rows]).value_counts(),
                         color=GREEN, horizontal=True)
        else:
            st.caption("Aucune intervention enregistrée pour le moment.")
    with c2, st.container(border=True):
        st.markdown("**Interventions par type d'urgence**")
        if rows:
            st.bar_chart(pd.Series([r["urgency"].split(" (")[0] for r in rows]).value_counts(), color=NAVY,
                         horizontal=True)
        else:
            st.caption("Aucune intervention enregistrée pour le moment.")
    c3, c4 = st.columns(2, gap="medium")
    with c3, st.container(border=True):
        st.markdown("**Activité de la journée simulée**")
        trend = getattr(eng, "series", ())
        if len(trend) > 1:
            df = pd.DataFrame(list(trend))
            df["Heure"] = df["t"].map(fmt_clock)
            st.line_chart(df.set_index("Heure")[["active", "jams"]].rename(
                columns={"active": "Ambulances en route", "jams": "Axes en bouchon"}), color=[RED, AMBER])
        else:
            st.caption("Les courbes apparaissent après quelques minutes de simulation.")
    with c4, st.container(border=True):
        st.markdown("**Temps perdu par l'ambulance · scénarios de test (s)**")
        st.bar_chart(TEST_RESULTS, color=["#8A94A6", RED, GREEN], stack=False)
        st.caption("Moyenne sur 9 scénarios de test distincts : 61 à 86 % de temps perdu en moins "
                   "par rapport à la préemption.")


# ===================================================================== SAMU
def smur_strip():
    cols = st.columns(len(eng.bases))
    for col, (name, b) in zip(cols, eng.bases.items()):
        pct = int(100 * b["free"] / max(AMB_PAR_HOPITAL, 1))
        col.markdown(f'<div class="rg-smur"><b style="color:{NAVY}">🚑 {name}</b><br><span class="rg-lab">'
                     f'{b["free"]} / {AMB_PAR_HOPITAL} ambulance(s) disponible(s)</span>'
                     f'<div class="rg-bar"><span style="width:{pct}%"></span></div></div>', unsafe_allow_html=True)
    st.caption(f"Disponibilité de démonstration : {AMB_PAR_HOPITAL} ambulances par SMUR (hypothèse, non-inventaire réel).")


def select_street():
    name = st.session_state.get("street_choice", "—")
    st.session_state.location_edge = eng.streets.get(name)
    st.session_state.last_map_edge = None


def page_samu():
    title("Régulateur SAMU", "Créer une intervention et suivre les ambulances en direct")
    notifications("samu")
    smur_strip()
    st.write("")
    left, right = st.columns([1, 1.55], gap="medium")
    with left, st.container(border=True):
        st.markdown("**1 · Lieu de l'urgence**")
        st.selectbox("Rue de l'urgence", ["—"] + list(eng.streets), key="street_choice",
                     on_change=select_street)
        st.caption("Vous pouvez aussi choisir la rue en cliquant dessus sur la carte à droite.")
        edge = st.session_state.get("location_edge")
        if edge:
            st.success(f"📍 Lieu choisi : {eng.edges[edge]['name'] or 'rue sans nom'}")
        st.markdown("**2 · Type d'urgence**")
        urg = st.radio("Type", list(URGENCES), label_visibility="collapsed")
        context = (edge, urg)
        if st.session_state.get("prop_context") != context:
            st.session_state.pop("prop", None)
            st.session_state.pop("prop_context", None)
        if st.button("Proposer une ambulance et un hôpital", type="primary", use_container_width=True):
            if not edge:
                st.error("Choisissez d'abord le lieu de l'urgence.")
            else:
                prop = safe(eng.propose, edge, urg)
                if prop is not None:
                    st.session_state.prop, st.session_state.prop_context = prop, context
        prop = st.session_state.get("prop")
        if prop:
            if "error" in prop:
                st.error(prop["error"])
            else:
                st.markdown("**3 · Vérifier la proposition**")
                a, b = st.columns(2)
                with a:
                    card("Ambulance suggérée", prop["base"].replace("SMUR ", ""),
                         f"chez le patient dans {fmt_s(prop['eta_patient'])}")
                with b:
                    card("Hôpital suggéré", prop["hospital"].replace("Hôpital ", ""),
                         f"{prop['hospital_load']} patient(s) déjà attendu(s)")
                card("Arrivée à l'hôpital estimée", fmt_s(prop["eta_total"]),
                     "trajet, attente prévisible aux feux et prise en charge de 30 s comprises", green=True)
                if st.button("🚑  Envoyer l'ambulance", type="primary", use_container_width=True):
                    if safe(eng.dispatch, prop) is not None:
                        st.session_state.pop("prop", None)
                        st.session_state.pop("prop_context", None)
                        st.rerun()
    with right:
        live_samu()


@st.fragment(run_every="4s")
def live_samu():
    with st.container(border=True):
        h1, h2 = st.columns([3, 1], vertical_alignment="center")
        h1.markdown("**Carte en direct · cliquez une rue pour choisir le lieu**")
        h2.toggle("Vue 3D", value=True, key="v3d_samu")
        ev = st.pydeck_chart(
            make_map(eng.snapshot, three_d=st.session_state.get("v3d_samu", True), pickable=True,
                     selected_edge=st.session_state.get("location_edge")),
            height=420, on_select="rerun", selection_mode="single-object", key="samu_live")
        selection = getattr(ev, "selection", None)
        if selection:
            roads = selection.get("objects", {}).get("roads", [])
            map_edge = roads[0].get("edge") if roads else None
            if map_edge and map_edge != st.session_state.get("last_map_edge"):
                st.session_state.last_map_edge = map_edge
                st.session_state.location_edge = map_edge
                st.session_state.street_choice = "—"
                st.rerun()
        legend()
    if eng.history_error:
        st.warning(f"Historique local non sauvegardé : {eng.history_error}")
    act = sorted([m for m in eng.missions.values() if m["phase"] not in ENDED], key=lambda m: m["num"])
    if not act:
        empty("🚑", "Aucune ambulance en route", "Créez une intervention à gauche : elle apparaîtra ici en direct.")
    for m in act:
        with st.container(border=True):
            top = st.columns([2.2, 1, 1, 1, 0.8], vertical_alignment="center")
            top[0].markdown(f"**Ambulance {m['num']}** · {m['phase']}  \n<span class='rg-lab'>{m['urgence']} → "
                            f"{m['hospital'].replace('Hôpital ', '')}</span>", unsafe_allow_html=True)
            top[1].metric("Arrivée estimée", fmt_s(m["eta"]))
            top[2].metric("Temps gagné estimé", fmt_s(time_saved(m)),
                          help="Estimation par rapport à la préemption classique, fondée sur les scénarios de test.")
            top[3].metric("Écart estimation", fmt_signed_s(eta_gap(m)),
                          help="Écart à l'heure d'arrivée estimée au départ : positif = en avance.")
            if top[4].button("Annuler", key=f"cancel_{m['id']}"):
                if safe(eng.cancel_mission, m["id"]):
                    st.toast(f"Intervention de l’ambulance {m['num']} annulée.", icon="↩️")
                st.rerun()
            st.markdown(timeline(m), unsafe_allow_html=True)
    for m in [m for m in eng.missions.values() if m["phase"] == "arrivée"][-3:]:
        st.caption(f"✅ Ambulance {m['num']} arrivée à {m['hospital']} en {fmt_s(m['t_end'] - m['t0'])} · "
                   f"{len(m['opened'])} feux ouverts · environ {fmt_s(time_saved(m))} gagnées.")
    for m in [m for m in eng.missions.values() if m["phase"] == "annulée"][-2:]:
        st.caption(f"↩️ Intervention de l’ambulance {m['num']} annulée.")


# ===================================================================== trafic
def page_trafic():
    title("Centre de trafic", "Circulation en temps réel et pilotage des 31 feux")
    notifications("trafic")
    c1, c2 = st.columns([1.7, 1], gap="medium")
    with c2:
        with st.container(border=True):
            mode = st.radio("Pilotage des feux", ["Coordination RESCUE GREEN",
                                                  "Préemption classique (référence)"],
                            index=0 if eng.mode == "intelligent" else 1)
            new = "intelligent" if mode.startswith("Coordination") else "preemption"
            if new != eng.mode:
                eng.set_mode(new)
                st.rerun()
            if getattr(eng, "ai", None) is None and eng.snapshot.get("ready"):
                st.warning("La coordination RESCUE GREEN est indisponible ; la préemption classique sert de référence.")
        live_trafic_side()
    with c1:
        live_trafic_map()


@st.fragment(run_every="4s")
def live_trafic_map():
    with st.container(border=True):
        h1, h2 = st.columns([3, 1], vertical_alignment="center")
        h1.markdown("**Circulation en direct**")
        h2.toggle("Vue 3D", value=True, key="v3d_trafic")
        st.pydeck_chart(make_map(eng.snapshot, congestion=True, cars=True,
                                 three_d=st.session_state.get("v3d_trafic", True)), height=600, key="traf_live")
        legend(congestion=True)


@st.fragment(run_every="4s")
def live_trafic_side():
    k, s = eng.kpis(), eng.snapshot
    a, b = st.columns(2)
    with a:
        card("Véhicules en circulation", s.get("n_cars", 0))
        card("Ambulances en route", k["active"])
    with b:
        card("Axes en bouchon", f"{k['jams']} / {k['roads_watched']}")
        card("Feux pilotés", len(s.get("tls", [])), green=True)
    with st.container(border=True):
        st.markdown("**Alertes**")
        feed("trafic", n=6)


# ===================================================================== hôpital
def page_hopital():
    u = st.session_state.user
    h = u.get("hospital")
    if not h:
        h = st.selectbox("Établissement", list(eng.hospitals))
    title(h, "Arrivées d'ambulances et préparation de l'accueil")
    notifications("hopital", hospital=h)
    live_hopital(h)


@st.fragment(run_every="4s")
def live_hopital(h):
    inc = sorted([m for m in eng.missions.values() if m["hospital"] == h and m["phase"] not in ENDED],
                 key=lambda m: m["eta"])
    arr = [m for m in eng.missions.values() if m["hospital"] == h and m["phase"] == "arrivée"]
    kpis([("Ambulances en approche", len(inc), None, False),
          ("Prochaine arrivée", fmt_s(inc[0]["eta"]) if inc else "—", None, True),
          ("Urgences vitales en cours", sum(1 for m in inc if m["gravite"] == "vitale"), None, False),
          ("Arrivées depuis 8 h", len(arr), None, False)])
    st.write("")
    c1, c2 = st.columns([1.05, 1], gap="medium")
    with c1:
        with st.container(border=True):
            st.markdown("**Arrivées prévues**")
            if not inc:
                empty("🏥", "Aucune arrivée prévue", "Les prochaines ambulances vers votre établissement apparaîtront ici.")
            for m in inc:
                col = RED if m["gravite"] == "vitale" else AMBER
                st.markdown(f'<div class="rg-card" style="border-left:8px solid {col};border-radius:0 16px 16px 0">'
                            f'<div style="display:flex;justify-content:space-between;align-items:center">'
                            f'<div><b>Ambulance {m["num"]}</b> · <span style="color:{col};font-weight:600">'
                            f'{m["urgence"]}</span><br><span class="rg-lab">partie de {m["base"]} · '
                            f'{len(m["opened"])} feux ouverts</span></div><div style="text-align:right">'
                            f'<div class="rg-lab">Arrivée estimée</div><div class="rg-big">{fmt_s(m["eta"])}</div>'
                            f'</div></div>{timeline(m)}</div>', unsafe_allow_html=True)
        with st.container(border=True):
            st.markdown("**Notifications**")
            feed("hopital", hospital=h, n=5)
    with c2, st.container(border=True):
        st.markdown("**Ambulances vers l'établissement**")
        st.pydeck_chart(make_map(eng.snapshot, hospital=h, three_d=False), height=420, key="hop_map")
        for m in reversed(arr[-4:]):
            st.caption(f"✅ {fmt_clock(m['t_end'])} · Ambulance {m['num']} · {m['urgence']} · "
                       f"trajet {fmt_s(m['t_end'] - m['t0'])}")


# ===================================================================== mairie
def bar_row(label, value, vmax, color, bg):
    pct = 100 * value / max(vmax, 1e-9)
    return (f'<div class="rg-lab" style="margin-top:10px">{label}</div><div class="rg-fill" style="background:{bg}">'
            f'<div class="rg-fill" style="width:{pct:.0f}%;background:{color};margin:0"></div></div>')


def gauge(pct):
    pct = max(0.0, min(100.0, pct))
    return (f'<svg viewBox="0 0 120 70" style="width:170px"><path d="M10 62 A50 50 0 0 1 110 62" fill="none" '
            f'stroke="#E3EFEA" stroke-width="12" stroke-linecap="round"/><path d="M10 62 A50 50 0 0 1 110 62" '
            f'fill="none" stroke="{GREEN}" stroke-width="12" stroke-linecap="round" stroke-dasharray="157" '
            f'stroke-dashoffset="{157 * (1 - pct / 100):.0f}"/><text x="60" y="57" text-anchor="middle" '
            f'font-size="17" font-weight="800" fill="{NAVY}">−{pct:.0f} %</text></svg>')


def page_mairie():
    from diagnostic import SITUATIONS, compare, report_pdf  # noqa: WPS433
    title("Mairie · Diagnostic", "Tester une situation avec et sans RESCUE GREEN, puis télécharger le rapport")
    c1, c2 = st.columns([1, 1.7], gap="medium")
    with c1, st.container(border=True):
        choices = list(SITUATIONS) + ["Situation personnalisée"]
        sit = st.selectbox("Situation à tester", choices)
        if sit == "Situation personnalisée":
            traffic = st.selectbox("Niveau de trafic", ["Faible", "Normal", "Dense"])
            traffic_key = {"Faible": "low", "Normal": "medium", "Dense": "high"}[traffic]
            accident = st.checkbox("Simuler un accident sur le boulevard du 9 Avril")
            accident_speed = st.slider("Vitesse résiduelle en cas d’accident (km/h)", 5, 30, 5, disabled=not accident)
            scenario = {"label": f"Personnalisée · trafic {traffic.lower()}",
                        "routes": f"test_{traffic_key}_100.rou.xml",
                        "accident": "9 أفريل" if accident else None, "accident_speed_kmh": accident_speed,
                        "desc": f"Trafic {traffic.lower()}" + (f", accident à {accident_speed} km/h sur le "
                                                               f"boulevard du 9 Avril." if accident else ".")}
            sit_label, description = scenario["label"], scenario["desc"]
        else:
            scenario, sit_label, description = sit, sit, SITUATIONS[sit]["desc"]
        st.caption(description)
        dur = st.select_slider("Durée simulée", options=[600, 900, 1800], value=1800,
                               format_func=lambda s: f"{s // 60} min")
        st.caption("30 min recommandées : une douzaine d'ambulances, résultat plus fiable.")
        diag_context = (sit_label, description, dur)
        if st.button("Comparer sans / avec RESCUE GREEN", type="primary", use_container_width=True):
            bar = st.progress(0.0, "Préparation…")
            res = safe(compare, scenario, dur, lambda p, t: bar.progress(p, t))
            if res is not None:
                st.session_state.diag_result = (diag_context, res)
    with c2:
        d = st.session_state.get("diag_result")
        if not d or d[0] != diag_context:
            a, b = st.columns(2)
            a.markdown(f'<div class="rg-cmp" style="border-top:6px solid {RED}"><div class="h" style="color:#A32D2D">'
                       f'SANS RESCUE GREEN</div><div class="rg-lab">Feux à cycle fixe, priorité donnée à l\'ambulance '
                       f'à 100 m : la pratique actuelle.</div></div>', unsafe_allow_html=True)
            b.markdown(f'<div class="rg-cmp" style="border-top:6px solid {GREEN}"><div class="h" style="color:#0F6E56">'
                       f'AVEC RESCUE GREEN</div><div class="rg-lab">Les 31 feux se coordonnent pour faciliter '
                       f'le passage des ambulances.</div></div>', unsafe_allow_html=True)
            st.write("")
            empty("📊", "Lancez une comparaison", "Résultats et rapport PDF ici, en 1 à 3 minutes.")
            return
        _, res = d
        a, b = res["sans"], res.get("avec")
        if b is None:
            st.warning("Les résultats avec RESCUE GREEN sont indisponibles ; aucun chiffre comparatif n'est affiché.")
            reference, unavailable = st.columns(2)
            with reference, st.container(border=True):
                st.markdown("**Référence · préemption classique**")
                st.metric("Trajet moyen d'une ambulance", fmt_s(a["amb_travel_mean"]))
                st.metric("Temps perdu moyen", fmt_s(a["amb_timeloss_mean"]))
                st.metric("Attente cumulée des automobilistes", f"{a['total_wait_veh_s'] / 60:.0f} min")
                st.metric("Ambulances arrivées", f"{a['amb_arrived']} / {a['amb_count']}")
            with unavailable, st.container(border=True):
                st.markdown("**RESCUE GREEN**")
                st.info("Aucune mesure disponible pour cette configuration.")
            st.download_button("📄  Télécharger le rapport PDF", report_pdf(sit_label, res, description=description),
                               file_name="rapport_rescue_green.pdf", mime="application/pdf", type="primary")
            return
        vmax_l = max(a["amb_timeloss_mean"], b["amb_timeloss_mean"])
        vmax_w = max(a["total_wait_veh_s"], b["total_wait_veh_s"])
        x, y = st.columns(2)
        x.markdown(f'<div class="rg-cmp" style="border-top:6px solid {RED}"><div class="h" style="color:#A32D2D">SANS '
                   f'RESCUE GREEN · préemption</div><div class="n" style="color:#A32D2D">{fmt_s(a["amb_travel_mean"])}'
                   f'</div><div class="rg-lab">trajet moyen d\'une ambulance</div>'
                   + bar_row(f"Temps perdu · {fmt_s(a['amb_timeloss_mean'])}", a["amb_timeloss_mean"], vmax_l, RED,
                             "#FCEBEB")
                   + bar_row(f"Attente des automobilistes · {a['total_wait_veh_s'] / 60:.0f} min",
                             a["total_wait_veh_s"], vmax_w, RED, "#FCEBEB") + "</div>", unsafe_allow_html=True)
        y.markdown(f'<div class="rg-cmp" style="border-top:6px solid {GREEN}"><div class="h" style="color:#0F6E56">AVEC '
                   f'RESCUE GREEN · 31 feux pilotés</div><div class="n" style="color:#0F6E56">'
                   f'{fmt_s(b["amb_travel_mean"])}</div><div class="rg-lab">trajet moyen d\'une ambulance</div>'
                   + bar_row(f"Temps perdu · {fmt_s(b['amb_timeloss_mean'])}", b["amb_timeloss_mean"], vmax_l, GREEN,
                             "#E1F5EE")
                   + bar_row(f"Attente des automobilistes · {b['total_wait_veh_s'] / 60:.0f} min",
                             b["total_wait_veh_s"], vmax_w, GREEN, "#E1F5EE") + "</div>", unsafe_allow_html=True)
        st.write("")
        loss_pct = 100 * (1 - b["amb_timeloss_mean"] / max(a["amb_timeloss_mean"], 1e-9))
        wait_pct = 100 * (b["total_wait_veh_s"] / max(a["total_wait_veh_s"], 1) - 1)
        with st.container(border=True):
            g, t = st.columns([1, 2.4], vertical_alignment="center")
            g.markdown(gauge(loss_pct), unsafe_allow_html=True)
            t.markdown(f"**Temps perdu en simulation : −{max(loss_pct, 0):.0f} %**  \n"
                       f"<span class='rg-lab'>Gain de temps estimé pour ce scénario : "
                       f"{fmt_s(a['amb_timeloss_mean'] - b['amb_timeloss_mean'])} · attente des automobilistes : "
                       f"{wait_pct:+.0f} % · {b['amb_arrived']} / {b['amb_count']} ambulances arrivées</span>",
                       unsafe_allow_html=True)
            t.download_button("📄  Télécharger le rapport PDF", report_pdf(sit_label, res, description=description),
                              file_name="rapport_rescue_green.pdf", mime="application/pdf", type="primary")


# ===================================================================== historique
def page_history():
    title("Historique", "Interventions terminées, annulées ou interrompues")
    if eng.history_error:
        st.warning(f"Historique local non sauvegardé : {eng.history_error}")
    try:
        rows = list_missions(500)
    except HISTORY_ERRORS as exc:
        st.error(f"Impossible de lire l’historique local : {exc}")
        return
    if not rows:
        empty("🗂️", "Aucune intervention enregistrée", "Les interventions terminées ou annulées apparaîtront ici.")
        return
    st.caption("Filtres et export appliqués aux 500 interventions les plus récentes au maximum.")
    f1, f2, f3 = st.columns(3)
    hospital_filter = f1.selectbox("Hôpital", ["Tous"] + sorted({r["hospital"] for r in rows}))
    urgency_filter = f2.selectbox("Urgence", ["Toutes"] + sorted({r["urgency"] for r in rows}))
    status_labels = {"arrivée": "Arrivée", "annulée": "Annulée", "interrompue": "Interrompue"}
    status_filter = f3.selectbox("État", ["Tous"] + [status_labels.get(s, s.capitalize())
                                                       for s in sorted({r["status"] for r in rows})])
    selected_status = next((s for s, label in status_labels.items() if label == status_filter), None)
    rows = [r for r in rows if
            (hospital_filter == "Tous" or r["hospital"] == hospital_filter)
            and (urgency_filter == "Toutes" or r["urgency"] == urgency_filter)
            and (selected_status is None or r["status"] == selected_status)]
    if not rows:
        empty("🔎", "Aucun résultat", "Modifiez les filtres pour afficher des interventions.")
        return
    done = [r for r in rows if r["status"] == "arrivée"]
    kpis([("Interventions affichées", len(rows), None, False),
          ("Arrivées à l'hôpital", len(done), None, False),
          ("Durée moyenne des arrivées", fmt_s(sum(r["duration_s"] for r in done) / len(done)) if done else "—",
           None, True),
          ("Feux ouverts · sélection", sum(r["opened_lights"] for r in rows), None, False)])
    st.write("")
    table = pd.DataFrame([{
        "Date de clôture": r["closed_at"], "Ambulance": f"A{r['ambulance']}", "Base": r["base"],
        "Urgence": r["urgency"], "Hôpital": r["hospital"], "État": r["status"].capitalize(),
        "Durée": fmt_s(r["duration_s"]), "Temps perdu": fmt_s(r["timeloss_s"]), "Déviations": r["reroutes"],
        "Feux ouverts": r["opened_lights"]} for r in rows])
    with st.container(border=True):
        st.dataframe(table, use_container_width=True, hide_index=True)
        st.download_button("Exporter les résultats filtrés en CSV", table.to_csv(index=False).encode("utf-8-sig"),
                           file_name="historique_rescue_green.csv", mime="text/csv")


# ===================================================================== navigation
PAGES = {"Tableau de bord": (":material/dashboard:", page_dashboard),
         "Statistiques": (":material/insights:", page_stats),
         "Régulateur SAMU": (":material/emergency:", page_samu),
         "Centre de trafic": (":material/traffic:", page_trafic),
         "Hôpital": (":material/local_hospital:", page_hopital),
         "Mairie": (":material/account_balance:", page_mairie),
         "Historique": (":material/history:", page_history)}

eng = get_engine()

if eng.error:
    st.error("La simulation s’est arrêtée. Consultez le détail pour corriger le démarrage.")
    with st.expander("Détail de l’erreur"):
        st.code(eng.error)
    st.stop()

if "user" not in st.session_state:
    page_login()
    st.stop()

user = st.session_state.user
allowed = ROLE_PAGES[user["role"]]
if st.session_state.get("page") not in allowed:
    st.session_state.page = allowed[0]

with st.sidebar:
    st.markdown('<span class="rg-brand">RESCUE GREEN</span>', unsafe_allow_html=True)
    st.markdown(f'<div class="rg-side"><b>{user["name"]}</b><br>{user.get("hospital") or ROLE_LABEL[user["role"]]}'
                f'</div>', unsafe_allow_html=True)
    for name in allowed:
        icon, _ = PAGES[name]
        if st.button(f"{icon}  {name}", key=f"nav_{name}", use_container_width=True,
                     type="primary" if st.session_state.page == name else "secondary"):
            st.session_state.page = name
            st.rerun()

    @st.fragment(run_every="5s")
    def sidebar_status():
        s = eng.snapshot
        mode = "Coordination active" if eng.mode == "intelligent" else "Préemption classique"
        st.markdown(f'<div class="rg-side" style="margin-top:14px"><span class="rg-live"></span>'
                    f'{"Simulation active" if s.get("ready") else "Démarrage…"}<br>🕗 {fmt_clock(s.get("t", 0))} · '
                    f'vitesse ×{eng.speed:g}<br>🚦 {mode}<br>🚗 {s.get("n_cars", 0)} véhicules · 🚑 '
                    f'{eng.kpis()["active"]} en route<br>🗃️ Historique : {history_backend()}</div>',
                    unsafe_allow_html=True)
    sidebar_status()
    if st.button(":material/logout:  Se déconnecter", use_container_width=True):
        for key in list(st.session_state.keys()):
            del st.session_state[key]
        st.rerun()

if not eng.snapshot.get("ready"):
    st.info("La ville de Tunis démarre… (quelques secondes)")
    time.sleep(1)
    st.rerun()

PAGES[st.session_state.page][1]()
