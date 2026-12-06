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
import streamlit.components.v1 as components

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from auth import DEMO_ACCOUNTS, ROLE_LABEL, ROLE_PAGES, authenticate  # noqa: E402
from engine import AMB_PAR_HOPITAL, STOP_S, URGENCES, Engine, fmt_s  # noqa: E402
from history import HISTORY_ERRORS, history_backend, list_missions  # noqa: E402
import theme  # noqa: E402
from theme import hexrgb  # noqa: E402

st.set_page_config(page_title="RESCUE GREEN", page_icon=":material/emergency:", layout="wide", initial_sidebar_state="auto")

ENDED = ("arrivée", "annulée", "interrompue")
# Temps perdu / temps de trajet libre sur les scénarios de test de Tunis : préemption ≈ 0,9 ; IPPO ≈ 0,2.
LOSS_RATIO_PREEMPTION = 0.9

theme.inject()


@st.cache_resource(show_spinner="Démarrage de la ville de Tunis…")
def get_engine():
    return Engine(speed=3.0)


# ===================================================================== utilitaires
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
        st.error(f"L'opération n'a pas pu aboutir : {exc}", icon=":material/error:")
        return None


def html(markup):
    st.markdown(markup, unsafe_allow_html=True)


def scroll_to_top():
    """Replace le contenu principal en haut après un changement de page."""
    components.html(
        """<script>
        const doc = window.parent.document;
        const reset = () => {
            const pageTop = doc.querySelector('[data-testid="stMainBlockContainer"]') ||
                            doc.querySelector('.block-container');
            if (pageTop) pageTop.scrollIntoView({block: 'start', inline: 'nearest', behavior: 'instant'});
            const targets = new Set([
                doc.scrollingElement,
                doc.documentElement,
                doc.body,
                doc.querySelector('[data-testid="stMain"]'),
                doc.querySelector('[data-testid="stAppViewContainer"]'),
                doc.querySelector('.stApp')
            ].filter(Boolean));
            let ancestor = window.frameElement;
            while (ancestor) {
                targets.add(ancestor);
                ancestor = ancestor.parentElement;
            }
            targets.forEach((el) => {
                el.scrollTop = 0;
                if (typeof el.scrollTo === 'function') el.scrollTo({top: 0, left: 0, behavior: 'instant'});
            });
            window.parent.scrollTo({top: 0, left: 0, behavior: 'instant'});
        };
        window.parent.requestAnimationFrame(reset);
        [60, 180, 500, 1000].forEach((delay) => window.parent.setTimeout(reset, delay));
        </script>""",
        height=0,
        width=0,
    )


def icon(name):
    """Icône Material Symbols (la même bibliothèque que les icônes natives de Streamlit)."""
    return f'<span class="rg-icon" aria-hidden="true">{name}</span>'


def warning_notice(text, title="Attention"):
    """Alerte visuelle cohérente avec le design, sans icône native rendue comme du texte."""
    html(f'<div class="rg-notice rg-tone--amber" role="status">'
         f'<span class="rg-notice__icon">{icon("warning")}</span>'
         f'<div><b>{title}</b><p>{text}</p></div></div>')


def panel(key, **kwargs):
    """Panneau blanc à bord arrondi (style « st-key-panel* » dans styles.css). La clé doit être unique."""
    return st.container(border=True, key=f"panel-{key}", **kwargs)


def chip(ic):
    return f'<span class="rg-chip">{icon(ic)}</span>'


def section(text, ic=None, hint=None, tone="teal"):
    """Titre de section ; la pastille d'icône prend la couleur du ton (teal, blue, gray, green, amber, red)."""
    html(f'<div class="rg-section-title rg-tone--{tone}">{chip(ic) if ic else ""}<span>{text}</span>'
         f'{f"<small>· {hint}</small>" if hint else ""}</div>')


def spark(values):
    if len(values) < 2:
        values = [0, 0]
    lo, hi = min(values), max(values)
    pts = " ".join(f"{i * 100 / (len(values) - 1):.1f},{24 - (v - lo) / ((hi - lo) or 1) * 20:.1f}"
                   for i, v in enumerate(values))
    return (f'<svg class="rg-kpi__spark" viewBox="0 0 100 26" preserveAspectRatio="none" aria-hidden="true">'
            f'<polyline points="{pts}" fill="none" stroke="currentColor" stroke-width="2.2" '
            f'vector-effect="non-scaling-stroke"/></svg>')


def kpis(items, compact=False):
    """items : (titre, valeur, série pour la courbe ou None, ton, icône).
    Le ton dit le sens du chiffre : blue (ambulances, hôpitaux), green (bonne nouvelle), amber (attention),
    red (urgence), gray (neutre), teal (marque) ou "highlight" (le chiffre clé de la page, un seul par page).
    Grille 4 colonnes sur grand écran ; `compact` garde 2 colonnes (colonne latérale)."""
    cells = []
    for label, value, points, tone, ic in items:
        live = '<span class="rg-live" aria-hidden="true"></span>' if points is not None else ""
        cls = "rg-kpi--highlight" if tone == "highlight" else f"rg-tone--{tone}"
        cells.append(f'<div class="rg-kpi {cls}"><div class="rg-kpi__head">{chip(ic)}'
                     f'<div class="rg-kpi__label"><span>{label}</span>{live}</div></div>'
                     f'<div class="rg-kpi__value">{value}</div>{spark(points) if points is not None else ""}</div>')
    html(f'<div class="rg-kpis {"rg-kpis--compact" if compact else ""}">{"".join(cells)}</div>')


def series(key):
    points = getattr(eng, "series", None)
    if points is None:
        return None
    return [p[key] for p in points] or [0]


def badge(text, warning=False):
    return (f'<span class="rg-badge {"rg-badge--warning" if warning else ""}">'
            f'<span class="rg-live" aria-hidden="true"></span>{text}</span>')


def title(text, sub, right=None):
    with st.container(key="pagehead"):
        _title_row(text, sub, right)


def _title_row(text, sub, right):
    c1, c2 = st.columns([3, 1.2], vertical_alignment="center")
    c1.markdown(f'<div class="rg-page-header"><h1>{text}</h1><p>{sub}</p></div>', unsafe_allow_html=True)
    with c2:
        if right is None:
            on = eng.mode == "intelligent"
            html(f'<div class="rg-header-aside">{badge("Coordination active" if on else "Préemption classique", not on)}'
                 f'</div>')
        else:
            right()


def card(label, value, sub="", tone="blue", highlight=False):
    cls = "rg-card--highlight" if highlight else f"rg-tone--{tone}"
    html(f'<div class="rg-card {cls}"><div class="rg-card__label">{label}</div>'
         f'<div class="rg-card__value">{value}</div>{f"<div class=rg-card__hint>{sub}</div>" if sub else ""}</div>')


def empty(ic, head, text, tone="blue"):
    html(f'<div class="rg-empty rg-tone--{tone}">{icon(ic)}<b>{head}</b><span>{text}</span></div>')


def legend(congestion=False):
    def item(kind, color, text):
        return (f'<span class="rg-legend__item"><span class="rg-swatch rg-swatch--{kind} rg-swatch--{color}">'
                f'</span>{text}</span>')
    groups = []
    if congestion:
        groups.append(("Circulation", [item("line", "fluid", "Fluide"), item("line", "slow", "Ralenti"),
                                       item("line", "jam", "Bouchon")]))
    groups += [("Feux", [item("dot", "tl-ambulance", "Ouvert pour une ambulance"),
                         item("dot", "tl-wait", "Ambulance en approche"), item("dot", "tl-normal", "Normal")]),
               ("Lieux", [item("dot", "hospital", "Hôpital"), item("dot", "base", "Base SMUR"),
                          item("ring", "ambulance", "Ambulance"), item("line", "trail", "Trajet")])]
    html('<div class="rg-legend">' + "".join(f'<div class="rg-legend__group"><b>{name}</b>{"".join(items)}</div>'
                                             for name, items in groups) + "</div>")


def timeline(m):
    phase = m["phase"]
    elapsed = max(0.0, (m["t_end"] or now()) - m["t0"])
    prog = 1.0 if phase == "arrivée" else elapsed / max(elapsed + m["eta"], 1)
    p1 = min(1.0, prog / 0.5) if phase == "vers le patient" else 1.0
    p2 = 0.0 if phase in ("vers le patient", "sur place") else (1.0 if phase == "arrivée" else max(0.0, (prog - .5) / .5))
    d2 = "is-done" if phase in ("sur place", "vers l'hôpital", "arrivée") else ""
    d3 = "is-done is-arrived" if phase == "arrivée" else ""
    return (f'<div class="rg-timeline" role="img" aria-label="Progression : {phase}">'
            f'<div class="rg-timeline__step is-done">1</div>'
            f'<div class="rg-timeline__track"><span class="rg-timeline__fill" style="width:{p1 * 100:.0f}%"></span></div>'
            f'<div class="rg-timeline__step {d2}">2</div>'
            f'<div class="rg-timeline__track"><span class="rg-timeline__fill" style="width:{p2 * 100:.0f}%"></span></div>'
            f'<div class="rg-timeline__step {d3}">3</div></div>'
            f'<div class="rg-timeline__labels"><span>Départ</span><span>Patient</span><span>Hôpital</span></div>')


def notifications(role, hospital=None):
    key = f"seen_{role}"
    last = st.session_state.get(key, 0)
    new = [e for e in eng.events if e["id"] > last and (role is None or e["role"] in (role, "all"))
           and (hospital is None or e["hospital"] in (None, hospital))]
    toast_icon = {"samu": ":material/ambulance:", "hopital": ":material/local_hospital:"}.get(role, ":material/traffic:")
    for e in new[-3:]:
        st.toast(e["text"], icon=toast_icon)
    if eng.events:
        st.session_state[key] = eng.events[-1]["id"]


def feed(role, hospital=None, n=7):
    evs = [e for e in reversed(eng.events) if (role is None or e["role"] in (role, "all"))
           and (hospital is None or e["hospital"] in (None, hospital))][:n]
    if not evs:
        st.caption("Aucune notification pour le moment.")
        return
    html('<div class="rg-feed">' + "".join(f'<div class="rg-feed__item is-{e["level"]}"><time>{fmt_clock(e["t"])}</time>'
                                           f'<span>{e["text"]}</span></div>' for e in evs) + "</div>")


# ===================================================================== cartes
PLACES = [{"name": n, "lat": la, "lon": lo} for n, la, lo in [
    ("BAB SAADOUN", 36.8097, 10.1640), ("BAB SOUIKA", 36.8048, 10.1695), ("MEDINA", 36.7985, 10.1705),
    ("EL MELLASSINE", 36.7945, 10.1575), ("KASBAH", 36.7995, 10.1660), ("BAB EL KHADRA", 36.8075, 10.1745),
    ("BAB LAASSAL", 36.8100, 10.1700)]]


def road_layer(snap, congestion=False, pickable=False, selected_edge=None):
    mc = theme.map_colors()
    cong = snap.get("congestion", {}) if congestion else {}
    width = {"primary": 16, "trunk": 16, "secondary": 13, "tertiary": 9}
    data = []
    for r in eng.roads:
        if r["edge"] == selected_edge:
            col = hexrgb(mc["selected"])
        elif r["edge"] in cong:
            v = cong[r["edge"]]
            col = hexrgb(mc["fluid"]) if v > 0.7 else (hexrgb(mc["slow"]) if v > 0.35 else hexrgb(mc["jam"]))
        else:
            col = hexrgb(mc["road"], mc["road-alpha"])
        data.append({"edge": r["edge"], "path": r["path"], "color": col, "name": r["name"] or "rue sans nom",
                     "w": 24 if r["edge"] == selected_edge else width.get(r["type"], 5)})
    return pdk.Layer("PathLayer", data, id="roads", get_path="path", get_color="color", get_width="w",
                     width_min_pixels=1.5, pickable=pickable, auto_highlight=pickable)


def make_map(snap, congestion=False, hospital=None, cars=False, three_d=False, zoom=None, pickable=False,
             selected_edge=None):
    mc = theme.map_colors()
    zoom = zoom or (14.55 if three_d else 14.2)
    ambs = snap.get("ambulances", [])
    if hospital:
        ambs = [a for a in ambs if eng.missions.get(a["id"], {}).get("hospital") == hospital]
    layers = [road_layer(snap, congestion, pickable=pickable, selected_edge=selected_edge)]
    by_edge = {r["edge"]: r["path"] for r in eng.roads}
    trails = [{"path": [p for e in a.get("route", []) if e in by_edge for p in by_edge[e]]} for a in ambs]
    if trails:
        layers.append(pdk.Layer("PathLayer", trails, get_path="path", get_color=hexrgb(mc["trail"], 225), get_width=24,
                                width_min_pixels=5, joint_rounded=True, cap_rounded=True))
    if cars and snap.get("cars"):
        layers.append(pdk.Layer("ScatterplotLayer", [{"p": c} for c in snap["cars"]], get_position="p",
                                get_fill_color=hexrgb(mc["car"], 200), get_radius=10, radius_min_pixels=2.5,
                                radius_max_pixels=7))
    buildings = getattr(eng, "buildings", [])
    if three_d and buildings:
        layers.append(pdk.Layer("PolygonLayer", buildings, get_polygon="polygon", extruded=True,
                                get_elevation="h",
                                get_fill_color=f"hospital ? {hexrgb(mc['building-hospital'], 240)} : "
                                               f"{hexrgb(mc['building'], 235)}",
                                get_line_color=hexrgb(mc["building-line"]), line_width_min_pixels=0.5, wireframe=False))
    col = {"ambulance": mc["tl-ambulance"], "attente": mc["tl-wait"], "normal": mc["tl-normal"]}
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
                                get_line_color=hexrgb(mc["tl-stroke"]), stroked=True, line_width_min_pixels=3,
                                get_radius="r", radius_min_pixels=6, radius_max_pixels=11))
        active_tls = [t for t in tls if t["state"] in ("ambulance", "attente")]
        if active_tls:
            layers.append(pdk.Layer("TextLayer", active_tls, get_position="[lon, lat, 20]", get_text="label",
                                    get_size=11, get_color=hexrgb(mc["label"]), get_pixel_offset=[0, -25],
                                    font_weight=800))
    hos = [{"lon": h["lon"], "lat": h["lat"], "name": ascii_label(n.replace("Hôpital ", ""))}
           for n, h in eng.hospitals.items()]
    bas = [{"lon": b["lon"], "lat": b["lat"]} for b in eng.bases.values()]
    z = 48 if three_d else 0
    layers += [pdk.Layer("ScatterplotLayer", hos, get_position="[lon, lat]", get_fill_color=hexrgb(mc["hospital"]),
                         get_line_color=hexrgb(mc["tl-stroke"]), stroked=True, line_width_min_pixels=3, get_radius=40,
                         radius_min_pixels=10, radius_max_pixels=16),
               pdk.Layer("ScatterplotLayer", bas, get_position="[lon, lat]", get_fill_color=hexrgb(mc["base"]),
                         get_radius=18, radius_min_pixels=5, radius_max_pixels=8),
               pdk.Layer("TextLayer", hos, get_position=f"[lon, lat, {z}]", get_text="name", get_size=12,
                         get_color=hexrgb(mc["hospital-label"]), get_pixel_offset=[0, -16], font_weight=700)]
    inc = [{"lon": m["lon"], "lat": m["lat"]} for m in eng.missions.values()
           if m["phase"] == "vers le patient" and (hospital is None or m["hospital"] == hospital)]
    if inc:
        layers.append(pdk.Layer("ScatterplotLayer", inc, get_position="[lon, lat]",
                                get_fill_color=hexrgb(mc["incident"], 140), get_radius=50, radius_min_pixels=13,
                                radius_max_pixels=20))
    if ambs:
        layers += [pdk.Layer("ScatterplotLayer", ambs, get_position="[lon, lat, 2]",
                             get_fill_color=hexrgb(mc["ambulance"]), get_line_color=hexrgb(mc["ambulance-ring"]),
                             stroked=True, line_width_min_pixels=4, get_radius=36, radius_min_pixels=10,
                             radius_max_pixels=15),
                   pdk.Layer("ScatterplotLayer", ambs, get_position="[lon, lat, 3]",
                             get_fill_color=hexrgb(mc["ambulance-ring"], 45), get_radius=70, radius_min_pixels=17,
                             radius_max_pixels=24),
                   pdk.Layer("TextLayer", ambs, get_position=f"[lon, lat, {z}]", get_text="label", get_size=14,
                             get_color=hexrgb(mc["label"]), get_pixel_offset=[0, -18], font_weight=800)]
    layers.append(pdk.Layer("TextLayer", PLACES, get_position=f"[lon, lat, {z + 20}]", get_text="name", get_size=13,
                            get_color=hexrgb(mc["place"], 230), font_weight=700))
    view = pdk.ViewState(latitude=36.8018, longitude=10.1645, zoom=zoom, pitch=52 if three_d else 0,
                         bearing=-17 if three_d else 0)
    return pdk.Deck(layers=layers, initial_view_state=view, map_provider="carto", map_style=mc["basemap"],
                    tooltip={"html": "<b>{label}</b><br/>État : {state}<br/>Route : {route}",
                             "style": {"backgroundColor": mc["tooltip-bg"], "color": mc["tooltip-text"]}})


# ===================================================================== connexion
def page_login():
    with st.container(key="login"):
        left, right = st.columns([1.3, 1], gap="large", vertical_alignment="center")
        with left, st.container(key="hero"):
            html(f'<div class="rg-hero"><span class="rg-brand">{icon("emergency")}RESCUE GREEN</span>'
                 f'<h1 class="rg-hero__title">Des feux coordonnés qui ouvrent la route aux ambulances</h1>'
                 f'<p class="rg-hero__lead">Réseau routier du centre de Tunis simulé en direct</p></div>')
            st.pydeck_chart(make_map(eng.snapshot, three_d=False, zoom=14.3), height=theme.MAP_HEIGHT["login"],
                            key="login_map")
            stats = [("−61 à −86 %", "de temps perdu en test"), ("31", "feux dans la zone simulée"),
                     ("5", "hôpitaux réels")]
            html('<div class="rg-hero-stats">' + "".join(f"<div><b>{v}</b><span>{label}</span></div>"
                                                         for v, label in stats) + "</div>")
            st.caption("Écarts mesurés dans les scénarios de test simulés, pas une garantie en circulation réelle.")
        with right, panel("login"):
            html('<div class="rg-page-header"><h1>Connexion</h1><p>Chaque compte ouvre l\'espace de son métier : '
                 'SAMU, centre de trafic, hôpital ou mairie.</p></div>')
            with st.form("login", border=False):
                user = st.text_input("Identifiant", placeholder="samu", autocomplete="username")
                pwd = st.text_input("Mot de passe", type="password", autocomplete="current-password")
                ok = st.form_submit_button("Se connecter", type="primary", icon=":material/login:",
                                           use_container_width=True)
            if ok:
                if not user or not pwd:
                    st.error("Saisissez votre identifiant et votre mot de passe.", icon=":material/error:")
                else:
                    profile = authenticate(user, pwd)
                    if profile is None:
                        st.error("Identifiant ou mot de passe incorrect.", icon=":material/error:")
                    else:
                        st.session_state.user = profile
                        st.session_state.page = "Tableau de bord"
                        st.rerun()
            with st.expander("Comptes de démonstration", icon=":material/key:"):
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
    st.toast(f"Démonstration lancée : {sent} ambulance(s) envoyée(s).", icon=":material/ambulance:")


def page_dashboard():
    u = st.session_state.user

    def demo_btn():
        if u["role"] in ("admin", "samu") and st.button("Lancer la démonstration", type="primary",
                                                         icon=":material/play_arrow:", use_container_width=True):
            launch_demo()
    title(f"Bonjour, {u['name']}", "Centre de Tunis · 31 feux connectés · simulation en direct", demo_btn)
    live_dashboard()


@st.fragment(run_every="4s")
def live_dashboard():
    u = st.session_state.user
    k = eng.kpis()
    gain = sum(time_saved(m) for m in eng.missions.values() if m["phase"] == "arrivée")
    kpis([("Temps gagné estimé · journée simulée", fmt_s(gain), None, "highlight", "timer"),
          ("Ambulances en route", k["active"], series("active"), "blue", "ambulance"),
          ("Feux ouverts pour les ambulances", k["opened"], series("opened"), "green", "traffic"),
          ("Axes en bouchon", f"{k['jams']} / {k['roads_watched']}", series("jams"), "amber", "warning")])
    left, right = st.columns([1.7, 1], gap="medium")
    with left, panel("dash-map"):
        section("Tunis en direct", "map")
        st.pydeck_chart(make_map(eng.snapshot, congestion=True, three_d=False), height=theme.MAP_HEIGHT["panel"],
                        key="dash_map")
        legend(congestion=True)
    with right:
        act = sorted([m for m in eng.missions.values() if m["phase"] not in ENDED], key=lambda m: m["num"])
        with panel("dash-mission"):
            if act:
                m = act[0]
                section(f"Mission en cours · Ambulance {m['num']}", "ambulance")
                html(f"<div class='rg-muted'>{m['urgence']} · {m['base']} → "
                     f"{m['hospital'].replace('Hôpital ', '')}</div>{timeline(m)}"
                     f'<div class="rg-tiles"><div class="rg-tile rg-tone--blue"><div class="rg-tile__label">Arrivée estimée dans</div>'
                     f'<div class="rg-tile__value">{fmt_s(m["eta"])}</div></div>'
                     f'<div class="rg-tile rg-tone--green"><div class="rg-tile__label">Temps gagné estimé</div>'
                     f'<div class="rg-tile__value">{fmt_s(time_saved(m))}</div></div></div>')
                if len(act) > 1:
                    st.caption(f"+ {len(act) - 1} autre(s) ambulance(s) en route")
            else:
                empty("ambulance", "Aucune mission en cours", "Lancez la démonstration ou créez une intervention.")
        with panel("dash-feed"):
            section("Notifications", "notifications", tone="amber")
            role = {"samu": "samu", "trafic": "trafic", "hopital": "hopital"}.get(u["role"])
            feed(role, hospital=u.get("hospital"), n=5)


# ===================================================================== statistiques (admin)
TEST_RESULTS = pd.DataFrame(
    [("Faible", 194.8, 136.9, 19.8), ("Moyen", 159.9, 74.5, 22.3), ("Fort", 222.0, 142.9, 55.9)],
    columns=["Trafic", "Feux fixes", "Préemption", "RESCUE GREEN"]).set_index("Trafic")


def page_stats():
    c = theme.colors()
    title("Statistiques", "Bilan des interventions et résultats des scénarios de test")
    try:
        rows = list_missions(500)
    except HISTORY_ERRORS as exc:
        st.error(f"Historique local indisponible : {exc}", icon=":material/error:")
        rows = []
    done = [r for r in rows if r["status"] == "arrivée"]
    live_done = [m for m in eng.missions.values() if m["phase"] == "arrivée"]
    st.caption("Les indicateurs d'historique portent sur les 500 interventions les plus récentes au maximum.")
    kpis([("Interventions affichées", len(rows), None, "blue", "assignment"),
          ("Taux d'arrivée à l'hôpital", f"{100 * len(done) / len(rows):.0f} %" if rows else "—", None, "green",
           "check_circle"),
          ("Temps gagné estimé · journée simulée", fmt_s(sum(time_saved(m) for m in live_done)), None, "highlight",
           "timer"),
          ("Feux ouverts · historique affiché", sum(r["opened_lights"] for r in rows), None, "gray", "traffic")])
    c1, c2 = st.columns(2, gap="medium")
    with c1, panel("stats-hospital"):
        section("Interventions par hôpital", "local_hospital")
        if rows:
            st.bar_chart(pd.Series([r["hospital"].replace("Hôpital ", "") for r in rows]).value_counts(),
                         color=c["info"], horizontal=True)
        else:
            st.caption("Aucune intervention enregistrée pour le moment.")
    with c2, panel("stats-urgency"):
        section("Interventions par type d'urgence", "emergency", tone="red")
        if rows:
            st.bar_chart(pd.Series([r["urgency"].split(" (")[0] for r in rows]).value_counts(), color=c["error"],
                         horizontal=True)
        else:
            st.caption("Aucune intervention enregistrée pour le moment.")
    c3, c4 = st.columns(2, gap="medium")
    with c3, panel("stats-trend"):
        section("Activité de la journée simulée", "show_chart", tone="gray")
        trend = getattr(eng, "series", ())
        if len(trend) > 1:
            df = pd.DataFrame(list(trend))
            df["Heure"] = df["t"].map(fmt_clock)
            st.line_chart(df.set_index("Heure")[["active", "jams"]].rename(
                columns={"active": "Ambulances en route", "jams": "Axes en bouchon"}), color=[c["info"], c["accent"]])
        else:
            st.caption("Les courbes apparaissent après quelques minutes de simulation.")
    with c4, panel("stats-tests"):
        section("Temps perdu par l'ambulance", "timer", "scénarios de test (s)", tone="green")
        st.bar_chart(TEST_RESULTS, color=[c["border-strong"], c["accent"], c["success"]], stack=False)
        st.caption("Moyenne sur 9 scénarios de test distincts : 61 à 86 % de temps perdu en moins "
                   "par rapport à la préemption.")


# ===================================================================== SAMU
def smur_strip():
    cells = []
    for name, b in eng.bases.items():
        pct = int(100 * b["free"] / max(AMB_PAR_HOPITAL, 1))
        tone = "green" if pct > 50 else ("amber" if pct > 0 else "red")
        cells.append(f'<div class="rg-smur rg-tone--{tone}"><b>{icon("ambulance")}{name}</b><span class="rg-muted">'
                     f'{b["free"]} / {AMB_PAR_HOPITAL} ambulance(s) disponible(s)</span>'
                     f'<div class="rg-progress" role="progressbar" aria-valuenow="{pct}" aria-valuemin="0" '
                     f'aria-valuemax="100"><span style="width:{pct}%"></span></div></div>')
    html(f'<div class="rg-smur-grid">{"".join(cells)}</div>')
    st.caption(f"Disponibilité de démonstration : {AMB_PAR_HOPITAL} ambulances par SMUR (hypothèse, non-inventaire réel).")


def select_street():
    name = st.session_state.get("street_choice", "—")
    st.session_state.location_edge = eng.streets.get(name)
    st.session_state.last_map_edge = None


def page_samu():
    title("Régulateur SAMU", "Créer une intervention et suivre les ambulances en direct")
    notifications("samu")
    smur_strip()
    left, right = st.columns([1, 1.55], gap="medium")
    with left, panel("samu-form"):
        section("1 · Lieu de l'urgence", "location_on", tone="red")
        st.selectbox("Rue de l'urgence", ["—"] + list(eng.streets), key="street_choice",
                     on_change=select_street)
        st.caption("Vous pouvez aussi choisir la rue en cliquant dessus sur la carte.")
        edge = st.session_state.get("location_edge")
        if edge:
            st.success(f"Lieu choisi : {eng.edges[edge]['name'] or 'rue sans nom'}", icon=":material/location_on:")
        section("2 · Type d'urgence", "emergency", tone="red")
        urg = st.radio("Type", list(URGENCES), label_visibility="collapsed")
        context = (edge, urg)
        if st.session_state.get("prop_context") != context:
            st.session_state.pop("prop", None)
            st.session_state.pop("prop_context", None)
        if st.button("Proposer une ambulance et un hôpital", type="primary", icon=":material/route:",
                     use_container_width=True, disabled=not edge,
                     help=None if edge else "Choisissez d'abord le lieu de l'urgence."):
            prop = safe(eng.propose, edge, urg)
            if prop is not None:
                st.session_state.prop, st.session_state.prop_context = prop, context
        prop = st.session_state.get("prop")
        if prop:
            if "error" in prop:
                st.error(prop["error"], icon=":material/error:")
            else:
                section("3 · Vérifier la proposition", "fact_check", tone="green")
                a, b = st.columns(2)
                with a:
                    card("Ambulance suggérée", prop["base"].replace("SMUR ", ""),
                         f"chez le patient dans {fmt_s(prop['eta_patient'])}")
                with b:
                    card("Hôpital suggéré", prop["hospital"].replace("Hôpital ", ""),
                         f"{prop['hospital_load']} patient(s) déjà attendu(s)", tone="blue")
                card("Arrivée à l'hôpital estimée", fmt_s(prop["eta_total"]),
                     "trajet, attente prévisible aux feux et prise en charge de 30 s comprises", highlight=True)
                if st.button("Envoyer l'ambulance", type="primary", icon=":material/ambulance:", key="dispatch",
                             use_container_width=True):
                    if safe(eng.dispatch, prop) is not None:
                        st.session_state.pop("prop", None)
                        st.session_state.pop("prop_context", None)
                        st.rerun()
    with right:
        live_samu()


@st.fragment(run_every="4s")
def live_samu():
    with panel("samu-map"):
        h1, h2 = st.columns([3, 1], vertical_alignment="center")
        with h1:
            section("Carte en direct", "map", "cliquez une rue pour choisir le lieu")
        h2.toggle("Vue 3D", value=True, key="v3d_samu")
        ev = st.pydeck_chart(
            make_map(eng.snapshot, three_d=st.session_state.get("v3d_samu", True), pickable=True,
                     selected_edge=st.session_state.get("location_edge")),
            height=theme.MAP_HEIGHT["panel"], on_select="rerun", selection_mode="single-object", key="samu_live")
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
        warning_notice(f"Historique local non sauvegardé : {eng.history_error}", "Sauvegarde indisponible")
    act = sorted([m for m in eng.missions.values() if m["phase"] not in ENDED], key=lambda m: m["num"])
    if not act:
        with panel("samu-empty"):
            empty("ambulance", "Aucune ambulance en route", "Créez une intervention : elle apparaîtra ici en direct.")
    for m in act:
        with panel(f"mission-{m['id']}"):
            head, cancel = st.columns([4, 1], vertical_alignment="center")
            with head:
                section(f"Ambulance {m['num']}", "ambulance", m["phase"])
                html(f"<div class='rg-muted'>{m['urgence']} → {m['hospital'].replace('Hôpital ', '')}</div>")
            if cancel.button("Annuler", key=f"cancel_{m['id']}", icon=":material/close:", use_container_width=True):
                if safe(eng.cancel_mission, m["id"]):
                    st.toast(f"Intervention de l’ambulance {m['num']} annulée.", icon=":material/undo:")
                st.rerun()
            stats = st.columns(3)
            stats[0].metric("Arrivée estimée", fmt_s(m["eta"]))
            stats[1].metric("Temps gagné estimé", fmt_s(time_saved(m)),
                            help="Estimation par rapport à la préemption classique, fondée sur les scénarios de test.")
            stats[2].metric("Écart estimation", fmt_signed_s(eta_gap(m)),
                            help="Écart à l'heure d'arrivée estimée au départ : positif = en avance.")
            html(timeline(m))
    for m in [m for m in eng.missions.values() if m["phase"] == "arrivée"][-3:]:
        st.caption(f":material/check_circle: Ambulance {m['num']} arrivée à {m['hospital']} en "
                   f"{fmt_s(m['t_end'] - m['t0'])} · {len(m['opened'])} feux ouverts · environ "
                   f"{fmt_s(time_saved(m))} gagnées.")
    for m in [m for m in eng.missions.values() if m["phase"] == "annulée"][-2:]:
        st.caption(f":material/undo: Intervention de l’ambulance {m['num']} annulée.")


# ===================================================================== trafic
def page_trafic():
    title("Centre de trafic", "Circulation en temps réel et pilotage des 31 feux")
    notifications("trafic")
    c1, c2 = st.columns([1.7, 1], gap="medium")
    with c2:
        with panel("traffic-mode"):
            section("Pilotage des feux", "traffic", tone="gray")
            mode = st.radio("Pilotage des feux", ["Coordination RESCUE GREEN", "Préemption classique (référence)"],
                            index=0 if eng.mode == "intelligent" else 1, label_visibility="collapsed")
            new = "intelligent" if mode.startswith("Coordination") else "preemption"
            if new != eng.mode:
                eng.set_mode(new)
                st.rerun()
            if getattr(eng, "ai", None) is None and eng.snapshot.get("ready"):
                warning_notice("La coordination intelligente est indisponible. Les feux utilisent automatiquement "
                               "la préemption classique pour maintenir la priorité des secours.",
                               "Mode de secours activé")
        live_trafic_side()
    with c1:
        live_trafic_map()


@st.fragment(run_every="4s")
def live_trafic_map():
    with panel("traffic-map"):
        h1, h2 = st.columns([3, 1], vertical_alignment="center")
        with h1:
            section("Circulation en direct", "map")
        h2.toggle("Vue 3D", value=True, key="v3d_trafic")
        st.pydeck_chart(make_map(eng.snapshot, congestion=True, cars=True,
                                 three_d=st.session_state.get("v3d_trafic", True)), height=theme.MAP_HEIGHT["large"],
                        key="traf_live")
        legend(congestion=True)


@st.fragment(run_every="4s")
def live_trafic_side():
    k, s = eng.kpis(), eng.snapshot
    kpis([("Véhicules en circulation", s.get("n_cars", 0), None, "gray", "directions_car"),
          ("Ambulances en route", k["active"], None, "blue", "ambulance"),
          ("Axes en bouchon", f"{k['jams']} / {k['roads_watched']}", None, "amber", "warning"),
          ("Feux pilotés", len(s.get("tls", [])), None, "highlight", "traffic")], compact=True)
    with panel("traffic-feed"):
        section("Alertes", "warning", tone="amber")
        feed("trafic", n=6)


# ===================================================================== hôpital
def page_hopital():
    u = st.session_state.user
    h = u.get("hospital")
    if h:
        title(h, "Arrivées d'ambulances et préparation de l'accueil")
    else:
        h = st.session_state.get("hop_choice") or next(iter(eng.hospitals))
        title(h, "Arrivées d'ambulances et préparation de l'accueil",
              lambda: st.selectbox("Établissement", list(eng.hospitals), key="hop_choice"))
    notifications("hopital", hospital=h)
    live_hopital(h)


@st.fragment(run_every="4s")
def live_hopital(h):
    inc = sorted([m for m in eng.missions.values() if m["hospital"] == h and m["phase"] not in ENDED],
                 key=lambda m: m["eta"])
    arr = [m for m in eng.missions.values() if m["hospital"] == h and m["phase"] == "arrivée"]
    kpis([("Ambulances en approche", len(inc), None, "blue", "ambulance"),
          ("Prochaine arrivée", fmt_s(inc[0]["eta"]) if inc else "—", None, "highlight", "schedule"),
          ("Urgences vitales en cours", sum(1 for m in inc if m["gravite"] == "vitale"), None, "red", "emergency"),
          ("Arrivées depuis 8 h", len(arr), None, "green", "check_circle")])
    c1, c2 = st.columns([1.05, 1], gap="medium")
    with c1:
        with panel("hospital-arrivals"):
            section("Arrivées prévues", "schedule")
            if not inc:
                empty("local_hospital", "Aucune arrivée prévue",
                      "Les prochaines ambulances vers votre établissement apparaîtront ici.")
            for m in inc:
                vital = "rg-arrival--vital" if m["gravite"] == "vitale" else ""
                html(f'<div class="rg-arrival {vital}"><div class="rg-arrival__head"><div>'
                     f'<b>Ambulance {m["num"]}</b> · <span class="rg-arrival__urgency">{m["urgence"]}</span><br>'
                     f'<span class="rg-muted">partie de {m["base"]} · {len(m["opened"])} feux ouverts</span></div>'
                     f'<div class="rg-arrival__eta"><div class="rg-card__label">Arrivée estimée</div>'
                     f'<div class="rg-card__value">{fmt_s(m["eta"])}</div></div></div>{timeline(m)}</div>')
        with panel("hospital-feed"):
            section("Notifications", "notifications", tone="amber")
            feed("hopital", hospital=h, n=5)
    with c2, panel("hospital-map"):
        section("Ambulances vers l'établissement", "map")
        st.pydeck_chart(make_map(eng.snapshot, hospital=h, three_d=False), height=theme.MAP_HEIGHT["panel"],
                        key="hop_map")
        for m in reversed(arr[-4:]):
            st.caption(f":material/check_circle: {fmt_clock(m['t_end'])} · Ambulance {m['num']} · {m['urgence']} · "
                       f"trajet {fmt_s(m['t_end'] - m['t0'])}")


# ===================================================================== mairie
def meter(label, value, vmax):
    pct = 100 * value / max(vmax, 1e-9)
    return (f'<div class="rg-meter"><div class="rg-muted">{label}</div><div class="rg-progress" role="img" '
            f'aria-label="{label}"><span style="width:{pct:.0f}%"></span></div></div>')


def gauge(pct):
    pct = max(0.0, min(100.0, pct))
    return (f'<svg class="rg-gauge" viewBox="0 0 120 70" role="img" aria-label="Temps perdu réduit de {pct:.0f} %">'
            f'<path class="rg-gauge__track" d="M10 62 A50 50 0 0 1 110 62" fill="none" stroke-width="12" '
            f'stroke-linecap="round"/><path class="rg-gauge__fill" d="M10 62 A50 50 0 0 1 110 62" fill="none" '
            f'stroke-width="12" stroke-linecap="round" stroke-dasharray="157" '
            f'stroke-dashoffset="{157 * (1 - pct / 100):.0f}"/><text class="rg-gauge__text" x="60" y="57" '
            f'text-anchor="middle" font-size="17">−{pct:.0f} %</text></svg>')


def compare_card(after, eyebrow, body):
    return (f'<div class="rg-compare {"rg-compare--after" if after else ""}">'
            f'<div class="rg-compare__eyebrow">{eyebrow}</div>{body}</div>')


def page_mairie():
    from diagnostic import SITUATIONS, compare, report_pdf  # noqa: WPS433
    title("Mairie · Diagnostic", "Tester une situation avec et sans RESCUE GREEN, puis télécharger le rapport")
    c1, c2 = st.columns([1, 1.7], gap="medium")
    with c1, panel("city-form"):
        section("Situation à tester", "tune", tone="gray")
        choices = list(SITUATIONS) + ["Situation personnalisée"]
        sit = st.selectbox("Situation à tester", choices, label_visibility="collapsed")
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
        if st.button("Comparer sans / avec RESCUE GREEN", type="primary", icon=":material/compare_arrows:",
                     use_container_width=True):
            bar = st.progress(0.0, "Préparation…")
            res = safe(compare, scenario, dur, lambda p, t: bar.progress(p, t))
            if res is not None:
                st.session_state.diag_result = (diag_context, res)
    with c2:
        d = st.session_state.get("diag_result")
        if not d or d[0] != diag_context:
            html('<div class="rg-compare-grid">'
                 + compare_card(False, "Sans RESCUE GREEN", '<div class="rg-muted">Feux à cycle fixe, priorité donnée '
                                "à l'ambulance à 100 m : la pratique actuelle.</div>")
                 + compare_card(True, "Avec RESCUE GREEN", '<div class="rg-muted">Les 31 feux se coordonnent pour '
                                "faciliter le passage des ambulances.</div>") + "</div>")
            with panel("city-empty"):
                empty("bar_chart", "Lancez une comparaison", "Résultats et rapport PDF ici, en 1 à 3 minutes.")
            return
        _, res = d
        a, b = res["sans"], res.get("avec")
        if b is None:
            warning_notice("Les résultats avec RESCUE GREEN sont indisponibles ; aucun chiffre comparatif "
                           "n'est affiché.", "Comparaison incomplète")
            reference, unavailable = st.columns(2)
            with reference, panel("city-reference"):
                section("Référence · préemption classique")
                st.metric("Trajet moyen d'une ambulance", fmt_s(a["amb_travel_mean"]))
                st.metric("Temps perdu moyen", fmt_s(a["amb_timeloss_mean"]))
                st.metric("Attente cumulée des automobilistes", f"{a['total_wait_veh_s'] / 60:.0f} min")
                st.metric("Ambulances arrivées", f"{a['amb_arrived']} / {a['amb_count']}")
            with unavailable, panel("city-unavailable"):
                section("RESCUE GREEN")
                st.info("Aucune mesure disponible pour cette configuration.", icon=":material/info:")
            st.download_button("Télécharger le rapport PDF", report_pdf(sit_label, res, description=description),
                               file_name="rapport_rescue_green.pdf", mime="application/pdf", type="primary",
                               icon=":material/download:")
            return
        vmax_l = max(a["amb_timeloss_mean"], b["amb_timeloss_mean"])
        vmax_w = max(a["total_wait_veh_s"], b["total_wait_veh_s"])

        def body(r):
            return (f'<div class="rg-compare__value">{fmt_s(r["amb_travel_mean"])}</div>'
                    f'<div class="rg-muted">trajet moyen d\'une ambulance</div>'
                    + meter(f"Temps perdu · {fmt_s(r['amb_timeloss_mean'])}", r["amb_timeloss_mean"], vmax_l)
                    + meter(f"Attente des automobilistes · {r['total_wait_veh_s'] / 60:.0f} min",
                            r["total_wait_veh_s"], vmax_w))
        html('<div class="rg-compare-grid">' + compare_card(False, "Sans RESCUE GREEN · préemption", body(a))
             + compare_card(True, "Avec RESCUE GREEN · 31 feux pilotés", body(b)) + "</div>")
        loss_pct = 100 * (1 - b["amb_timeloss_mean"] / max(a["amb_timeloss_mean"], 1e-9))
        wait_pct = 100 * (b["total_wait_veh_s"] / max(a["total_wait_veh_s"], 1) - 1)
        with panel("city-result"):
            g, t = st.columns([1, 2.4], vertical_alignment="center")
            g.markdown(gauge(loss_pct), unsafe_allow_html=True)
            with t:
                section(f"Temps perdu en simulation : −{max(loss_pct, 0):.0f} %", "trending_down", tone="green")
                html(f"<div class='rg-muted'>Gain de temps estimé pour ce scénario : "
                     f"{fmt_s(a['amb_timeloss_mean'] - b['amb_timeloss_mean'])} · attente des automobilistes : "
                     f"{wait_pct:+.0f} % · {b['amb_arrived']} / {b['amb_count']} ambulances arrivées</div>")
                st.download_button("Télécharger le rapport PDF", report_pdf(sit_label, res, description=description),
                                   file_name="rapport_rescue_green.pdf", mime="application/pdf", type="primary",
                                   icon=":material/download:")


# ===================================================================== historique
def page_history():
    title("Historique", "Interventions terminées, annulées ou interrompues")
    if eng.history_error:
        warning_notice(f"Historique local non sauvegardé : {eng.history_error}", "Sauvegarde indisponible")
    try:
        rows = list_missions(500)
    except HISTORY_ERRORS as exc:
        st.error(f"Impossible de lire l’historique local : {exc}", icon=":material/error:")
        return
    if not rows:
        with panel("history-empty"):
            empty("folder_open", "Aucune intervention enregistrée",
                  "Les interventions terminées ou annulées apparaîtront ici.")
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
        with panel("history-none"):
            empty("search_off", "Aucun résultat", "Modifiez les filtres pour afficher des interventions.")
        return
    done = [r for r in rows if r["status"] == "arrivée"]
    kpis([("Interventions affichées", len(rows), None, "blue", "assignment"),
          ("Arrivées à l'hôpital", len(done), None, "green", "check_circle"),
          ("Durée moyenne des arrivées", fmt_s(sum(r["duration_s"] for r in done) / len(done)) if done else "—",
           None, "highlight", "timer"),
          ("Feux ouverts · sélection", sum(r["opened_lights"] for r in rows), None, "gray", "traffic")])
    table = pd.DataFrame([{
        "Date de clôture": r["closed_at"], "Ambulance": f"A{r['ambulance']}", "Base": r["base"],
        "Urgence": r["urgency"], "Hôpital": r["hospital"], "État": r["status"].capitalize(),
        "Durée": fmt_s(r["duration_s"]), "Temps perdu": fmt_s(r["timeloss_s"]), "Déviations": r["reroutes"],
        "Feux ouverts": r["opened_lights"]} for r in rows])
    with panel("history-table"):
        st.dataframe(table, use_container_width=True, hide_index=True)
        st.download_button("Exporter les résultats filtrés en CSV", table.to_csv(index=False).encode("utf-8-sig"),
                           file_name="historique_rescue_green.csv", mime="text/csv", icon=":material/download:")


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
    st.error("La simulation s’est arrêtée. Consultez le détail pour corriger le démarrage.", icon=":material/error:")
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
    html(f'<span class="rg-brand">{icon("emergency")}RESCUE GREEN</span>')
    html(f'<div class="rg-side"><b>{user["name"]}</b>{user.get("hospital") or ROLE_LABEL[user["role"]]}</div>')
    for name in allowed:
        page_icon, _ = PAGES[name]
        if st.button(name, key=f"nav_{name}", icon=page_icon, use_container_width=True,
                     type="primary" if st.session_state.page == name else "secondary"):
            st.session_state.page = name
            st.session_state.scroll_to_top = True
            st.rerun()

    @st.fragment(run_every="5s")
    def sidebar_status():
        s = eng.snapshot
        mode = "Coordination active" if eng.mode == "intelligent" else "Préemption classique"
        items = [(None, "Simulation active" if s.get("ready") else "Démarrage…"),
                 ("schedule", f"{fmt_clock(s.get('t', 0))} · vitesse ×{eng.speed:g}"),
                 ("traffic", mode),
                 ("directions_car", f"{s.get('n_cars', 0)} véhicules · {eng.kpis()['active']} ambulance(s) en route"),
                 ("database", f"Historique : {history_backend()}")]
        html('<div class="rg-side"><ul class="rg-status">' + "".join(
            f'<li>{icon(ic) if ic else "<span class=rg-live aria-hidden=true></span>"}<span>{text}</span></li>'
            for ic, text in items) + "</ul></div>")
    sidebar_status()
    if st.button("Se déconnecter", key="logout", icon=":material/logout:", use_container_width=True):
        for key in list(st.session_state.keys()):
            del st.session_state[key]
        st.rerun()

if not eng.snapshot.get("ready"):
    html('<div class="rg-loading" role="status"><span class="rg-spinner" aria-hidden="true"></span>'
         'La ville de Tunis démarre… (quelques secondes)</div>')
    time.sleep(1)
    st.rerun()

# La clé change avec la page : le conteneur est recréé et joue son animation d'entrée une seule fois.
should_scroll_to_top = st.session_state.pop("scroll_to_top", False)
with st.container(key=f"page-{list(PAGES).index(st.session_state.page)}"):
    PAGES[st.session_state.page][1]()
if should_scroll_to_top:
    # Placé après la page afin de s'exécuter une fois les cartes et panneaux montés dans le DOM.
    scroll_to_top()
