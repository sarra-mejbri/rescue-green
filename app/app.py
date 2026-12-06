"""RESCUE GREEN — plateforme web (Streamlit).

Lancer :  streamlit run app/app.py
"""
import os
import sqlite3
import sys
import time

import pandas as pd
import pydeck as pdk
import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from engine import Engine, URGENCES, fmt_s  # noqa: E402
from history import list_missions  # noqa: E402

st.set_page_config(page_title="RESCUE GREEN", page_icon="🚑", layout="wide")

NAVY, GREEN, RED, AMBER, MINT = "#14213D", "#1F8A7A", "#E63946", "#F4A261", "#F2FAF6"
st.markdown(f"""<style>
.block-container {{padding: 1.2rem 2rem 3rem; max-width: 1800px;}}
.rg-head {{display:flex;align-items:center;gap:14px;background:#1E2D50;border-radius:12px;padding:10px 18px;margin-bottom:14px}}
.rg-sign {{background:{GREEN};color:#fff;font-weight:700;padding:6px 16px;border-radius:8px;border:3px solid #fff;letter-spacing:1px;font-size:20px}}
.rg-sub {{color:#D8F0E6;font-size:15px}}
.rg-card {{background:#fff;border-radius:12px;padding:14px 16px;margin-bottom:10px;border:1px solid #DDEFE7}}
.rg-big {{font-size:30px;font-weight:700;color:{NAVY};line-height:1.1}}
.rg-lab {{font-size:14px;color:#40584F}}
.rg-green {{background:{GREEN};color:#fff}} .rg-green .rg-lab {{color:#D8F0E6}} .rg-green .rg-big {{color:#fff}}
.rg-ev {{font-size:14px;padding:6px 10px;border-radius:8px;margin-bottom:6px;background:#fff;border-left:5px solid {GREEN}}}
.rg-ev.alerte {{border-left-color:{AMBER}}} .rg-ev.ok {{border-left-color:#2EB872}}
div[data-testid="stCaptionContainer"] p {{color:#40584F;font-size:0.9rem;}}
div[data-testid="stWidgetLabel"] p {{font-size:0.95rem;font-weight:600;}}
div[data-testid="stMetricValue"] {{font-size:1.8rem;}}
.stButton > button {{min-height:2.55rem;border-radius:9px;font-weight:600;}}
.rg-legend {{display:flex;flex-wrap:wrap;gap:8px 18px;padding:8px 10px;margin:6px 0 12px;
             background:#fff;border:1px solid #DDEFE7;border-radius:9px;color:#33483F;font-size:13px;}}
@media (max-width: 900px) {{.block-container {{padding-left:1rem;padding-right:1rem;}}}}
</style>""", unsafe_allow_html=True)


@st.cache_resource(show_spinner="Démarrage de la ville de Tunis…")
def get_engine():
    return Engine(speed=3.0)


eng = get_engine()


@st.cache_data
def base_roads():
    return eng.roads


def header(sub):
    st.markdown(f'<div class="rg-head"><span class="rg-sign">RESCUE GREEN</span>'
                f'<span class="rg-sub">{sub}</span></div>', unsafe_allow_html=True)


def card(label, value, sub="", green=False):
    st.markdown(f'<div class="rg-card {"rg-green" if green else ""}"><div class="rg-lab">{label}</div>'
                f'<div class="rg-big">{value}</div><div class="rg-lab">{sub}</div></div>', unsafe_allow_html=True)


# Noms de quartiers affichés sur la carte (le fond de carte est sans étiquettes : écriture arabe mal rendue)
PLACES = [{"name": n, "lat": la, "lon": lo} for n, la, lo in [
    ("BAB SAADOUN", 36.8097, 10.1640), ("BAB SOUIKA", 36.8048, 10.1695), ("MEDINA", 36.7985, 10.1705),
    ("EL MELLASSINE", 36.7945, 10.1575), ("KASBAH", 36.7995, 10.1660), ("BAB EL KHADRA", 36.8075, 10.1745),
    ("BAB LAASSAL", 36.8100, 10.1700)]]


def ascii_label(text):
    """Étiquettes de carte en caractères simples (le calque de texte de la carte ne gère que l'ASCII)."""
    import unicodedata
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().replace("'", " ")


def hexrgb(h, a=255):
    h = h.lstrip("#")
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)] + [a]


def make_deck(snap, congestion=False, pickable=False, show_cars=True, height=520, selected_edge=None):
    roads = base_roads()
    cong = snap.get("congestion", {}) if congestion else {}
    width = {"primary": 16, "trunk": 16, "secondary": 13, "tertiary": 9}
    data = []
    for r in roads:
        if r["edge"] in cong:
            v = cong[r["edge"]]
            col = hexrgb("#2EB872") if v > 0.7 else (hexrgb(AMBER) if v > 0.35 else hexrgb(RED))
        else:
            col = hexrgb("#1E2D50", 150)
        if r["edge"] == selected_edge:
            col = hexrgb("#0B8F72")
        data.append({"edge": r["edge"], "path": r["path"], "color": col,
                     "w": 22 if r["edge"] == selected_edge else width.get(r["type"], 5),
                     "name": r["name"] or "rue sans nom"})
    layers = [pdk.Layer("PathLayer", data, id="roads", get_path="path", get_color="color", get_width="w",
                        width_min_pixels=1.5, pickable=pickable, auto_highlight=pickable)]
    # trajets restants des ambulances
    by_edge = {r["edge"]: r["path"] for r in roads}
    trails = [{"path": [p for e in a.get("route", []) if e in by_edge for p in by_edge[e]]}
              for a in snap.get("ambulances", [])]
    if trails:
        layers.append(pdk.Layer("PathLayer", trails, get_path="path", get_color=hexrgb("#2EE6A8", 200),
                                get_width=18, width_min_pixels=4))
    if show_cars and snap.get("cars"):
        layers.append(pdk.Layer("ScatterplotLayer", [{"p": c} for c in snap["cars"]], get_position="p",
                                get_fill_color=hexrgb("#5B6B85", 200), get_radius=12, radius_min_pixels=3, radius_max_pixels=9))
    tl_col = {"ambulance": hexrgb("#2EE6A8"), "attente": hexrgb(AMBER), "normal": hexrgb(NAVY)}
    layers.append(pdk.Layer("ScatterplotLayer", [dict(t, c=tl_col[t["state"]]) for t in snap.get("tls", [])],
                            get_position="[lon, lat]", get_fill_color="c", get_line_color=[255, 255, 255],
                            stroked=True, line_width_min_pixels=2, get_radius=28, radius_min_pixels=7, radius_max_pixels=13))
    hos = [{"lon": h["lon"], "lat": h["lat"], "name": ascii_label(n.replace("Hôpital ", ""))} for n, h in eng.hospitals.items()]
    layers += [pdk.Layer("ScatterplotLayer", hos, get_position="[lon, lat]", get_fill_color=hexrgb(RED),
                         get_line_color=[255, 255, 255], stroked=True, line_width_min_pixels=3, get_radius=44, radius_min_pixels=11, radius_max_pixels=17),
               pdk.Layer("TextLayer", hos, get_position="[lon, lat]", get_text="name", get_size=13,
                         get_color=hexrgb("#A32D2D"), get_pixel_offset=[0, -20])]
    bas = [{"lon": b["lon"], "lat": b["lat"], "name": n} for n, b in eng.bases.items()]
    layers.append(pdk.Layer("ScatterplotLayer", bas, get_position="[lon, lat]", get_fill_color=hexrgb("#378ADD"),
                            get_radius=32, radius_min_pixels=8, radius_max_pixels=14))
    inc = [{"lon": m["lon"], "lat": m["lat"]} for m in eng.missions.values() if m["phase"] == "vers le patient"]
    if inc:
        layers.append(pdk.Layer("ScatterplotLayer", inc, get_position="[lon, lat]", get_fill_color=hexrgb(RED, 160),
                                get_radius=56, radius_min_pixels=14, radius_max_pixels=20))
    amb = snap.get("ambulances", [])
    if amb:
        layers += [pdk.Layer("ScatterplotLayer", amb, get_position="[lon, lat]", get_fill_color=[255, 255, 255],
                             get_line_color=hexrgb(RED), stroked=True, line_width_min_pixels=4, get_radius=40, radius_min_pixels=10, radius_max_pixels=16),
                   pdk.Layer("TextLayer", amb, get_position="[lon, lat]", get_text="label", get_size=14,
                             get_color=hexrgb(NAVY), get_pixel_offset=[0, -22])]
    layers.append(pdk.Layer("TextLayer", PLACES, get_position="[lon, lat]", get_text="name", get_size=15,
                            get_color=hexrgb("#5B7268", 230), font_weight=700))
    view = pdk.ViewState(latitude=36.8025, longitude=10.1640, zoom=14.2, pitch=0)
    return pdk.Deck(layers=layers, initial_view_state=view, map_provider="carto",
                    map_style="https://basemaps.cartocdn.com/gl/positron-nolabels-gl-style/style.json", tooltip={"text": "{name}"} if pickable else False)


def map_legend(congestion=False):
    items = []
    if congestion:
        items.extend(["🟢 Circulation fluide", "🟠 Ralentie", "🔴 Bouchon"])
    items.extend(["🔴 Hôpital", "🔵 Base SMUR", "⚫ Feu", "🟢 Feu servant une ambulance", "⚪ Ambulance"])
    st.markdown('<div class="rg-legend">' + "".join(f"<span>{item}</span>" for item in items) + "</div>",
                unsafe_allow_html=True)


def on_street_change():
    street = st.session_state.get("street_choice", "—")
    st.session_state.location_edge = eng.streets.get(street)


def notifications(role, hospital=None):
    key = f"seen_{role}"
    last = st.session_state.get(key, 0)
    new = [e for e in eng.events if e["id"] > last and e["role"] in (role, "all")
           and (hospital is None or e["hospital"] in (None, hospital))]
    for e in new[-3:]:
        st.toast(e["text"], icon="🚑" if role == "samu" else ("🏥" if role == "hopital" else "🚦"))
    if eng.events:
        st.session_state[key] = eng.events[-1]["id"]


def feed(role, hospital=None, n=8):
    evs = [e for e in reversed(eng.events) if e["role"] in (role, "all")
           and (hospital is None or e["hospital"] in (None, hospital))][:n]
    if not evs:
        st.caption("Aucune notification pour le moment.")
    for e in evs:
        st.markdown(f'<div class="rg-ev {e["level"]}"><b>{fmt_clock(e["t"])}</b> · {e["text"]}</div>',
                    unsafe_allow_html=True)


def fmt_clock(t):
    t = int(t) + 8 * 3600          # la journée simulée commence à 8 h
    return f"{t // 3600 % 24:02d}:{t // 60 % 60:02d}"


def fmt_signed_s(seconds):
    sign = "+" if seconds >= 0 else "−"
    return f"{sign}{fmt_s(abs(seconds))}"


def estimated_mission_gain(mission, now):
    if mission["phase"] == "arrivée":
        elapsed_and_remaining = mission["t_end"] - mission["t0"]
    else:
        elapsed_and_remaining = max(0.0, now - mission["t0"]) + mission["eta"]
    return mission["eta_initial"] - elapsed_and_remaining


# ===================================================================== pages
def page_accueil():
    header("Des feux intelligents qui ouvrent la route aux ambulances · Centre de Tunis")
    st.markdown("### Bienvenue. Qui êtes-vous ?")
    cols = st.columns(4)
    roles = [("🚑", "Régulateur SAMU", "J'envoie une ambulance"), ("🚦", "Centre de trafic", "Je surveille la ville"),
             ("🏥", "Hôpital", "Je prépare l'accueil"), ("📊", "Mairie", "Je teste des situations")]
    for col, (ic, name, sub) in zip(cols, roles):
        with col:
            st.markdown(f'<div class="rg-card" style="text-align:center"><div style="font-size:34px">{ic}</div>'
                        f'<div style="font-weight:700;font-size:17px;color:{NAVY}">{name}</div>'
                        f'<div class="rg-lab">{sub}</div></div>', unsafe_allow_html=True)
            if st.button("Entrer", key=f"go_{name}", use_container_width=True):
                st.session_state.page = name
                st.rerun()
    k = eng.kpis()
    c = st.columns(4)
    with c[0]:
        card("Interventions terminées", k["done"])
    with c[1]:
        card("Ambulances en route", k["active"])
    with c[2]:
        card("Feux servis sur les trajets", k["opened"], green=True)
    with c[3]:
        card("Feux connectés", len(eng.tls_pos), "carrefours principaux de Tunis")
    st.markdown("#### Activité récente")
    try:
        recent = list_missions(5)
    except (OSError, sqlite3.Error) as exc:
        st.error(f"Historique local indisponible : {exc}")
        recent = []
    if recent:
        st.dataframe(
            pd.DataFrame([{
                "Date": row["closed_at"],
                "Ambulance": f"A{row['ambulance']}",
                "Urgence": row["urgency"],
                "Hôpital": row["hospital"],
                "État": row["status"].capitalize(),
            } for row in recent]),
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("Les interventions terminées ou annulées apparaîtront ici.")
    if st.button("Ouvrir l’historique complet"):
        st.session_state.page = "Historique"
        st.rerun()


def page_samu():
    header("Régulateur SAMU · Envoyer une ambulance")
    notifications("samu")
    left, right = st.columns([1, 1.6])
    with left:
        st.markdown("#### 1. Lieu de l'urgence")
        st.caption("Cliquez sur la rue concernée sur la carte, ou choisissez-la dans la liste.")
        ev = st.pydeck_chart(make_deck(
            eng.snapshot,
            pickable=True,
            show_cars=False,
            selected_edge=st.session_state.get("location_edge"),
        ), height=330,
                             on_select="rerun", selection_mode="single-object", key="pick_map")
        try:
            objs = ev.selection.get("objects", {}).get("roads", [])
            map_edge = objs[0]["edge"] if objs else None
            if map_edge and map_edge != st.session_state.get("last_map_edge"):
                st.session_state.last_map_edge = map_edge
                st.session_state.location_edge = map_edge
                st.session_state.street_choice = "—"
        except Exception:
            pass
        st.selectbox("Ou choisissez une rue", ["—"] + list(eng.streets), key="street_choice",
                     on_change=on_street_change)
        edge = st.session_state.get("location_edge")
        if edge:
            st.success(f"Lieu choisi : {eng.edges[edge]['name'] or 'rue sans nom'}")
        st.markdown("#### 2. Type d'urgence")
        urg = st.radio("Type", list(URGENCES), label_visibility="collapsed")
        context = (edge, urg)
        if st.session_state.get("prop_context") != context:
            st.session_state.pop("prop", None)
            st.session_state.pop("prop_context", None)
        if st.button("Proposer une ambulance et un hôpital", type="primary", use_container_width=True):
            if not edge:
                st.error("Choisissez d'abord le lieu de l'urgence.")
            else:
                try:
                    st.session_state.prop = eng.propose(edge, urg)
                    st.session_state.prop_context = context
                except (RuntimeError, TimeoutError) as exc:
                    st.session_state.pop("prop", None)
                    st.session_state.pop("prop_context", None)
                    st.error(f"Impossible de calculer la proposition : {exc}")
        prop = st.session_state.get("prop")
        if prop:
            if "error" in prop:
                st.error(prop["error"])
            else:
                st.markdown("#### 3. Proposition")
                card("Ambulance suggérée", prop["base"],
                     f"chez le patient dans {fmt_s(prop['eta_patient'])} · "
                     f"{eng.bases[prop['base']]['free']} ambulance(s) libre(s) sur place")
                card("Hôpital suggéré", prop["hospital"].replace("Hôpital ", ""),
                     f"trajet {fmt_s(prop['eta_hopital'])} · {prop['hospital_load']} patient(s) déjà attendu(s)")
                card("Arrivée à l'hôpital estimée", fmt_s(prop["eta_total"]), "prise en charge de 30 s comprise",
                     green=True)
                if st.button("🚑 Envoyer l'ambulance", type="primary", use_container_width=True):
                    try:
                        vid = eng.dispatch(prop)
                    except (RuntimeError, TimeoutError) as exc:
                        st.error(f"Envoi impossible : {exc}")
                    else:
                        st.session_state.prop = None
                        st.session_state.pop("prop_context", None)
                        st.session_state.follow = vid
                        st.rerun()
    with right:
        live_samu()


@st.fragment(run_every="2s")
def live_samu():
    st.markdown("#### Suivi en direct")
    if eng.error:
        st.error(eng.error)
    st.pydeck_chart(make_deck(eng.snapshot), height=430, key="samu_live")
    map_legend()
    if eng.history_error:
        st.warning(f"Historique local non sauvegardé : {eng.history_error}")
    act = [m for m in eng.missions.values()
           if m["phase"] not in ("arrivée", "annulée", "interrompue")]
    if not act:
        st.caption("Aucune ambulance en route. Créez une intervention à gauche.")
    for m in sorted(act, key=lambda m: m["num"]):
        c = st.columns([1.2, 0.95, 0.8, 0.9, 1.15, 0.7])
        c[0].markdown(f"**Ambulance {m['num']}** · {m['phase']}  \n<span class='rg-lab'>{m['urgence']}</span>",
                      unsafe_allow_html=True)
        c[1].metric("Arrivée hôpital", fmt_s(m["eta"]))
        c[2].metric("Feux servis", len(m["opened"]))
        c[3].metric("Temps perdu", fmt_s(m["timeloss"]))
        c[4].metric("Gain estimé", fmt_signed_s(estimated_mission_gain(m, eng.snapshot.get("t", m["t0"]))),
                    help="Écart à l’estimation d’arrivée faite au départ ; positif = avance, négatif = retard.")
        if c[5].button("Annuler", key=f"cancel_{m['id']}"):
            if eng.cancel_mission(m["id"]):
                st.toast(f"Intervention de l’ambulance {m['num']} annulée.", icon="↩️")
            st.rerun()
    done = [m for m in eng.missions.values() if m["phase"] == "arrivée"][-3:]
    for m in done:
        gain = estimated_mission_gain(m, m["t_end"])
        st.caption(f"✅ Ambulance {m['num']} arrivée à {m['hospital']} en {fmt_s(m['t_end'] - m['t0'])} "
                   f"({len(m['opened'])} feux servis, {m['reroutes']} déviation(s), "
                   f"écart à l’ETA initiale : {fmt_signed_s(gain)}).")
    cancelled = [m for m in eng.missions.values() if m["phase"] == "annulée"][-3:]
    for m in cancelled:
        st.caption(f"↩️ Intervention de l’ambulance {m['num']} annulée.")


def page_trafic():
    header("Centre de trafic · Supervision de la ville")
    notifications("trafic")
    c1, c2 = st.columns([1.6, 1])
    with c2:
        mode = st.radio("Pilotage des feux", ["Feux intelligents (RESCUE GREEN)", "Préemption classique (référence)"],
                        index=0 if eng.mode == "intelligent" else 1)
        new = "intelligent" if mode.startswith("Feux intelligents") else "preemption"
        if new != eng.mode:
            eng.set_mode(new)
            st.rerun()
        if getattr(eng, "ai", None) is None and eng.snapshot.get("ready"):
            st.warning("Modèle entraîné introuvable : la préemption classique sert de référence.")
    with c1:
        live_trafic_map()
    with c2:
        live_trafic_side()


@st.fragment(run_every="3s")
def live_trafic_map():
    st.pydeck_chart(make_deck(eng.snapshot, congestion=True), height=560, key="traf_live")
    map_legend(congestion=True)


@st.fragment(run_every="3s")
def live_trafic_side():
    k = eng.kpis()
    s = eng.snapshot
    a, b = st.columns(2)
    with a:
        card("Véhicules en circulation", s.get("n_cars", 0))
        card("Ambulances en route", k["active"])
    with b:
        card("Axes en bouchon", f"{k['jams']} / {k['roads_watched']}")
        card("Feux pilotés", len(s.get("tls", [])), green=True)
    st.markdown("#### Alertes")
    feed("trafic", n=7)


def page_hopital():
    header("Hôpital · Arrivées des ambulances")
    h = st.selectbox("Votre établissement", list(eng.hospitals))
    notifications("hopital", hospital=h)
    live_hopital(h)


@st.fragment(run_every="2s")
def live_hopital(h):
    inc = sorted([m for m in eng.missions.values()
                  if m["hospital"] == h and m["phase"] not in ("arrivée", "annulée", "interrompue")],
                 key=lambda m: m["eta"])
    c1, c2 = st.columns([1.4, 1])
    with c1:
        st.markdown(f"#### {len(inc)} intervention(s) prévue(s) pour cet établissement")
        if not inc:
            st.markdown(
                '<div class="rg-card"><b>Aucune arrivée prévue</b><br>'
                '<span class="rg-lab">Les prochaines interventions apparaîtront ici en temps réel.</span></div>',
                unsafe_allow_html=True,
            )
        for m in inc:
            col = RED if m["gravite"] == "vitale" else AMBER
            st.markdown(f'<div class="rg-card" style="border-left:8px solid {col};border-radius:0 12px 12px 0">'
                        f'<div style="display:flex;justify-content:space-between;align-items:center">'
                        f'<div><b>Ambulance {m["num"]}</b> · <span style="color:{col}">{m["urgence"]}</span><br>'
                        f'<span class="rg-lab">{m["phase"]} · feux servis sur le trajet : '
                        f'{len(m["opened"])}</span></div>'
                        f'<div style="text-align:right"><div class="rg-lab">Arrivée estimée</div>'
                        f'<div class="rg-big">{fmt_s(m["eta"])}</div></div></div></div>', unsafe_allow_html=True)
        arr = [m for m in eng.missions.values() if m["hospital"] == h and m["phase"] == "arrivée"][-5:]
        if arr:
            st.markdown("#### Arrivées récentes")
            for m in reversed(arr):
                st.caption(f"✅ {fmt_clock(m['t_end'])} · Ambulance {m['num']} · {m['urgence']} · "
                           f"trajet {fmt_s(m['t_end'] - m['t0'])}")
    with c2:
        st.markdown("#### Notifications")
        feed("hopital", hospital=h)


def page_mairie():
    header("Mairie · Diagnostic et simulation")
    from diagnostic import SITUATIONS, compare, report_pdf  # noqa: WPS433
    c1, c2 = st.columns([1, 1.6])
    with c1:
        choices = list(SITUATIONS) + ["Situation personnalisée"]
        sit = st.selectbox("Situation à tester", choices)
        if sit == "Situation personnalisée":
            traffic = st.selectbox("Niveau de trafic", ["Faible", "Normal", "Dense"])
            traffic_key = {"Faible": "low", "Normal": "medium", "Dense": "high"}[traffic]
            accident = st.checkbox("Simuler un accident sur le boulevard du 9 Avril")
            accident_speed = st.slider("Vitesse résiduelle en cas d’accident (km/h)", 5, 30, 5,
                                       disabled=not accident)
            scenario = {
                "label": f"Personnalisée · trafic {traffic.lower()}",
                "routes": f"test_{traffic_key}_100.rou.xml",
                "accident": "9 أفريل" if accident else None,
                "accident_speed_kmh": accident_speed,
                "desc": f"Trafic {traffic.lower()}" +
                        (f", accident à {accident_speed} km/h sur le boulevard du 9 Avril." if accident else "."),
            }
            sit_label, description = scenario["label"], scenario["desc"]
        else:
            scenario = sit
            sit_label, description = sit, SITUATIONS[sit]["desc"]
        st.caption(description)
        dur = st.select_slider("Durée simulée", options=[600, 900, 1800], value=1800,
                               format_func=lambda s: f"{s // 60} min")
        diag_context = (sit_label, description, dur)
        if st.button("Comparer sans / avec RESCUE GREEN", type="primary", use_container_width=True):
            bar = st.progress(0.0, "Préparation…")
            res = compare(scenario, dur, progress=lambda p, t: bar.progress(p, t))
            st.session_state.diag_result = (diag_context, res)
    with c2:
        d = st.session_state.get("diag_result")
        if not d or d[0] != diag_context:
            st.info("Choisissez une situation puis lancez la comparaison (environ 1 minute).")
            return
        _, res = d
        st.markdown(f"#### Résultats · {sit_label} · {dur // 60} min")
        a, b = res["sans"], res.get("avec")
        if b is None:
            st.warning("Modèle entraîné introuvable : la comparaison avec RESCUE GREEN est indisponible.")
        x, y = st.columns(2)
        with x:
            card("Sans RESCUE GREEN", fmt_s(a["amb_travel_mean"]), "trajet moyen d'une ambulance")
        with y:
            if b is None:
                card("Avec RESCUE GREEN", "Indisponible", "modèle entraîné manquant")
            else:
                card("Avec RESCUE GREEN", fmt_s(b["amb_travel_mean"]), "trajet moyen d'une ambulance",
                     green=True)
        if b is not None:
            gain = a["amb_timeloss_mean"] - b["amb_timeloss_mean"]
            wait_change = 100 * (b["total_wait_veh_s"] / max(a["total_wait_veh_s"], 1) - 1)
            x, y, z = st.columns(3)
            x.metric("Temps gagné par intervention", fmt_s(gain))
            y.metric("Variation de l’attente auto", f"{wait_change:+.0f} %",
                     help="Une valeur positive indique une attente plus élevée avec RESCUE GREEN.")
            z.metric("Ambulances arrivées", f"{b['amb_arrived']} / {b['amb_count']}")
            chart = pd.DataFrame(
                {
                    "Sans RESCUE GREEN": [a["amb_travel_mean"], a["amb_timeloss_mean"]],
                    "Avec RESCUE GREEN": [b["amb_travel_mean"], b["amb_timeloss_mean"]],
                },
                index=["Trajet ambulance (s)", "Temps perdu ambulance (s)"],
            )
            st.bar_chart(chart, color=[RED, GREEN], horizontal=True, stack=False)
        else:
            st.info("Le rapport ne présentera que la simulation de référence.")
        st.download_button(
            "Télécharger le rapport PDF",
            report_pdf(sit_label, res, description=description),
            file_name="rapport_rescue_green.pdf",
            mime="application/pdf",
            use_container_width=True,
        )


def page_history():
    header("Historique · Interventions enregistrées localement")
    if eng.history_error:
        st.warning(f"Historique local non sauvegardé : {eng.history_error}")
    try:
        rows = list_missions(200)
    except (OSError, sqlite3.Error) as exc:
        st.error(f"Impossible de lire l’historique local : {exc}")
        return
    if not rows:
        st.info("Aucune intervention terminée ou annulée pour le moment.")
        return
    table = pd.DataFrame([{
        "Date de clôture": row["closed_at"],
        "Ambulance": f"A{row['ambulance']}",
        "Base": row["base"],
        "Urgence": row["urgency"],
        "Hôpital": row["hospital"],
        "État": row["status"].capitalize(),
        "Durée simulée": fmt_s(row["duration_s"]),
        "Temps perdu": fmt_s(row["timeloss_s"]),
        "Déviations": row["reroutes"],
        "Feux servis": row["opened_lights"],
    } for row in rows])
    st.dataframe(table, use_container_width=True, hide_index=True)
    st.caption("Historique conservé sur cet ordinateur, dans le dossier de données utilisateur de RESCUE GREEN.")


# ===================================================================== navigation
PAGES = {"Accueil": page_accueil, "Régulateur SAMU": page_samu, "Centre de trafic": page_trafic,
         "Hôpital": page_hopital, "Mairie": page_mairie, "Historique": page_history}
if "page" not in st.session_state:
    st.session_state.page = "Accueil"
with st.sidebar:
    st.markdown(f'<span class="rg-sign" style="font-size:16px">RESCUE GREEN</span>', unsafe_allow_html=True)
    st.write("")
    choice = st.radio("Espace", list(PAGES), index=list(PAGES).index(st.session_state.page),
                      label_visibility="collapsed")
    st.session_state.page = choice
    s = eng.snapshot
    st.caption(f"Heure simulée : {fmt_clock(s.get('t', 0))} · vitesse ×{eng.speed:g}")
if eng.error:
    st.error("La simulation s’est arrêtée. Consultez le détail pour corriger le démarrage.")
    with st.expander("Détail de l’erreur"):
        st.code(eng.error)
    st.stop()
if not eng.snapshot.get("ready"):
    with st.sidebar:
        st.info("La ville démarre…")
    time.sleep(1)
    st.rerun()
PAGES[st.session_state.page]()