"""Moteur de la plateforme RESCUE GREEN : fait vivre la ville de Tunis en continu (SUMO) et pilote les feux.

  - Un fil d'exécution (thread) fait avancer la simulation 5 secondes par 5 secondes, au rythme `speed`
    (3 = trois fois plus vite que la réalité) ; les 31 feux sont pilotés par le modèle IPPO entraîné
    (mode « intelligent ») ou par la préemption classique (mode « preemption »).
  - Toutes les commandes SUMO passent par ce fil (file de requêtes) : l'interface web ne touche jamais
    SUMO directement, elle lit un « instantané » (snapshot) mis à jour à chaque pas.
  - Missions : une ambulance part d'une base, va chercher le patient (arrêt 30 s), puis va à l'hôpital.
    En route : itinéraire recalculé si un bouchon apparaît, notifications aux acteurs, heure d'arrivée.
"""
import collections
import gzip
import itertools
import json
import math
import os
import queue
import sqlite3
import sys
import threading
import time
import uuid
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
os.environ.setdefault("RG_NO_LIBSUMO", "1")      # TraCI : un processus SUMO séparé (plus sûr pour un site web)

from city_env import CityEnv  # noqa: E402
from generate_routes_tunis import load_net, largest_scc  # noqa: E402
from policies_corridor import PreemptionMulti  # noqa: E402
from history import record_mission  # noqa: E402

SCEN = os.path.join(ROOT, "scenarios", "tunis")
NET = os.path.join(SCEN, "tunis_final.net.xml.gz")
BACKGROUND = os.path.join(SCEN, "app_background.rou.xml")
MODEL = os.path.join(ROOT, "models", "ippo_tunis.pt")

# Ambulances : comme les SMUR (ambulances du SAMU), elles sont stationnées aux hôpitaux généraux de la zone.
# Nombre d'ambulances par hôpital : hypothèse de démonstration.
AMB_PAR_HOPITAL = 2
URGENCES = {
    "Urgence vitale (arrêt cardiaque, accident grave)": ("vitale", "générale"),
    "Urgence adulte": ("urgent", "générale"),
    "Enfant": ("urgent", "enfants"),
    "AVC / malaise neurologique": ("vitale", "neurologie"),
}
STOP_S = 30           # durée de prise en charge du patient sur place (s simulées)
REROUTE_EVERY = 30    # recalcul d'itinéraire (s simulées)


def fmt_s(s):
    s = max(0, int(round(s)))
    return f"{s // 60} min {s % 60:02d} s" if s >= 60 else f"{s} s"


class Engine:
    def __init__(self, speed=3.0):
        self.speed = speed
        self.mode = "intelligent"
        self._load_static()
        self.requests = queue.Queue()
        self.events = collections.deque(maxlen=300)
        self._eid = itertools.count(1)
        self.missions = {}
        self._mid = itertools.count(1)
        self.session_id = uuid.uuid4().hex
        self.history_error = None
        self.snapshot = {"t": 0, "cars": [], "ambulances": [], "tls": [], "congestion": {}, "ready": False}
        self.series = collections.deque(maxlen=240)   # évolution des indicateurs (courbes du tableau de bord)
        self.error = None
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    # ------------------------------------------------------------------ données fixes (carte)
    def _load_static(self):
        self.geo, self.edges, succ = load_net(NET)
        self.ok = largest_scc(succ)
        with open(os.path.join(SCEN, "hospitals.json"), encoding="utf-8") as f:
            self.hospitals = json.load(f)
        self.roads = []
        for e in self.ok:
            info = self.edges[e]
            root_shape = info.get("shape")
            pts = root_shape or [info["start"], info["mid"], info["end"]]
            if len(pts) > 6:                     # tracé allégé pour la carte (6 points maximum par rue)
                step = (len(pts) - 1) / 5
                pts = [pts[round(i * step)] for i in range(6)]
            path = [[round(c, 5) for c in reversed(self.geo.to_latlon(x, y))] for x, y in pts]   # [lon, lat]
            self.roads.append({"edge": e, "path": path, "type": info["type"], "name": info["name"]})
        self.bases = {}
        for name, h in self.hospitals.items():
            if h["specialite"] == "générale":
                short = name.replace("Hôpital ", "")
                self.bases[f"SMUR {short}"] = {"lat": h["lat"], "lon": h["lon"], "edge": h["edge"],
                                               "free": AMB_PAR_HOPITAL, "hospital": name}
        # positions des feux (moyenne des carrefours contrôlés)
        root = ET.parse(gzip.open(NET)).getroot()
        junc = {j.get("id"): (float(j.get("x")), float(j.get("y"))) for j in root.findall("junction")}
        to_j = {e.get("id"): e.get("to") for e in root.findall("edge")}
        pts = collections.defaultdict(set)
        for c in root.findall("connection"):
            if c.get("tl") and c.get("from") in to_j:
                pts[c.get("tl")].add(to_j[c.get("from")])
        self.tls_pos = {}
        for tl, js in pts.items():
            xy = [junc[j] for j in js if j in junc]
            x, y = sum(p[0] for p in xy) / len(xy), sum(p[1] for p in xy) / len(xy)
            lat, lon = self.geo.to_latlon(x, y)
            self.tls_pos[tl] = (lat, lon)
        self.buildings = self._load_buildings()
        names = collections.defaultdict(list)
        for e in self.ok:
            if self.edges[e]["name"]:
                names[self.edges[e]["name"]].append(e)
        self.streets = {n: sorted(es, key=lambda e: -self.edges[e]["len"])[0] for n, es in sorted(names.items())}

    def _load_buildings(self):
        """Bâtiments OpenStreetMap du quartier (decor.poly.xml.gz) en GPS, avec une hauteur pour la carte 3D."""
        path = os.path.join(SCEN, "decor.poly.xml.gz")
        if not os.path.exists(path):
            return []
        out = []
        for p in ET.parse(gzip.open(path)).getroot().iter("poly"):
            kind = p.get("type", "")
            if not (kind.startswith("building") or kind in ("amenity.hospital", "amenity.place_of_worship",
                                                              "historic.castle")):
                continue
            pts = [tuple(map(float, xy.split(","))) for xy in p.get("shape", "").split()]
            if len(pts) < 3:
                continue
            xs, ys = [q[0] for q in pts], [q[1] for q in pts]
            if (max(xs) - min(xs)) * (max(ys) - min(ys)) < 150 and kind != "amenity.hospital":
                continue                         # petits bâtiments ignorés : carte 3D plus légère
            if len(pts) > 10:
                step = (len(pts) - 1) / 9
                pts = [pts[round(i * step)] for i in range(10)]
            seed = sum(ord(ch) for ch in p.get("id", "")) % 97
            height = 28 if kind == "amenity.hospital" else (14 + seed % 22)
            out.append({"polygon": [[round(c, 5) for c in reversed(self.geo.to_latlon(x, y))] for x, y in pts],
                        "h": height, "hospital": kind == "amenity.hospital",
                        "c": [247, 193, 193, 240] if kind == "amenity.hospital" else [236, 243, 240, 235]})
        return out

    def nearest_edge(self, lat, lon):
        x, y = self.geo.to_xy(lat, lon)
        return min((math.dist((x, y), self.edges[e]["mid"]), e) for e in self.ok if self.edges[e]["len"] > 10)[1]

    def edge_latlon(self, e):
        return self.geo.to_latlon(*self.edges[e]["mid"])

    # ------------------------------------------------------------------ boucle de simulation
    def _run(self):
        try:
            self.env = CityEnv(NET, [BACKGROUND], sim_end=10 ** 7, label="plateforme")
            self.env.light = True        # n'interroge que les ambulances à chaque seconde (site plus fluide)
            self.preemption = PreemptionMulti()
            self.ai = None
            if os.path.exists(MODEL):
                from marl import load_policy  # noqa: WPS433
                self.ai = load_policy(MODEL)
            if self.ai is None:
                self.mode = "preemption"
            obs = self.env.reset(BACKGROUND)
            if self.ai is None:
                self._event("all", "alerte",
                            "Coordination RESCUE GREEN indisponible : préemption classique activée.")
            else:
                self._event("all", "info", "Plateforme démarrée : 31 feux connectés au centre de Tunis.")
            last_reroute, step = 0.0, 0
            while True:
                t0 = time.time()
                self._serve_requests()
                policy = self._current_policy()
                obs, _, done, _ = self.env.step(policy(self.env, obs))
                t = self.env.conn.simulation.getTime()
                if t - last_reroute >= REROUTE_EVERY:
                    self._reroute()
                    last_reroute = t
                self._update_missions(t)
                self._make_snapshot(t, congestion=(step % 3 == 0))
                if step % 6 == 0:
                    k = self.kpis()
                    self.series.append({"t": t, "active": k["active"], "done": k["done"], "opened": k["opened"],
                                        "jams": k["jams"], "cars": self.snapshot.get("n_cars", 0)})
                step += 1
                if done:
                    t_end = self.env.conn.simulation.getTime()
                    for m in self.missions.values():
                        if m["phase"] not in ("arrivée", "annulée", "interrompue"):
                            m["phase"], m["t_end"], m["eta"] = "interrompue", t_end, 0
                            self._save_mission(m, "interrompue", t_end)
                    obs = self.env.reset(BACKGROUND)
                    self.missions.clear()
                    for b in self.bases.values():
                        b["free"] = AMB_PAR_HOPITAL
                    self._event("all", "info", "Nouvelle journée simulée.")
                time.sleep(max(0.0, self.env.delta_time / self.speed - (time.time() - t0)))
        except Exception as exc:          # affiché dans le site
            import traceback
            self.error = f"{exc}\n{traceback.format_exc()}"

    def _serve_requests(self):
        while True:
            try:
                fn, box, ev = self.requests.get_nowait()
            except queue.Empty:
                return
            try:
                box["result"] = fn()
            except Exception as exc:
                box["error"] = str(exc)
            ev.set()

    def call(self, fn, timeout=20):
        """Exécute fn() dans le fil de simulation (seul autorisé à parler à SUMO) et renvoie son résultat."""
        if self.error:
            raise RuntimeError(f"La simulation est arrêtée : {self.error.splitlines()[0]}")
        if not self.thread.is_alive():
            raise RuntimeError("Le fil de simulation est arrêté.")
        box, ev = {}, threading.Event()
        self.requests.put((fn, box, ev))
        if not ev.wait(timeout):
            raise TimeoutError("La simulation ne répond pas.")
        if "error" in box:
            raise RuntimeError(box["error"])
        return box["result"]

    # ------------------------------------------------------------------ notifications
    def _event(self, role, level, text, hospital=None):
        t = self.snapshot.get("t", 0)
        self.events.append({"id": next(self._eid), "t": t, "role": role, "level": level,
                            "text": text, "hospital": hospital, "wall": time.time()})

    def _save_mission(self, mission, status, ended_at):
        key = f"{self.session_id}:{mission['id']}"
        try:
            record_mission(mission, key, status, ended_at)
        except (OSError, sqlite3.Error) as exc:
            self.history_error = str(exc)
            self._event("all", "alerte", f"Historique non sauvegardé : {exc}")
        else:
            self.history_error = None

    def _current_policy(self):
        if self.mode == "intelligent" and self.ai is not None:
            return self.ai
        return self.preemption

    def _estimated_route_time(self, route, current=False):
        """Adds an observed wait at the next red light and an average wait at later lights."""
        wait = 0.0
        edges = route.edges
        for i, (incoming, outgoing) in enumerate(zip(edges, edges[1:])):
            agent = self.env.edge_to_agent.get(incoming)
            if agent is None:
                continue
            movement = (incoming, outgoing)
            green = self.env.green_moves[agent][self.env.green_idx[agent]]
            if current and i == 0:
                if movement not in green:
                    wait += max(0.0, self.env.min_green - self.env.time_since_change[agent])
                    wait += self.env.yellow_time + self.env.delta_time
            else:
                wait += self.env.min_green / 2 + self.env.yellow_time + self.env.delta_time / 2
        return route.travelTime + wait

    # ------------------------------------------------------------------ missions (appelées via call)
    def propose(self, edge, urgence_label):
        """Suggestion intelligente : quelle ambulance (base la plus rapide) et quel hôpital."""
        def fn():
            c = self.env.conn
            gravite, spec = URGENCES[urgence_label]
            cands = []
            for name, b in self.bases.items():
                if b["free"] <= 0:
                    continue
                r = c.simulation.findRoute(b["edge"], edge, vType="ambulance")
                if r.edges:
                    cands.append((self._estimated_route_time(r), name))
            if not cands:
                return {"error": "Aucune ambulance disponible pour le moment."}
            cands.sort()
            hops = []
            for name, h in self.hospitals.items():
                if spec != "générale" and h["specialite"] != spec:
                    continue
                if spec == "générale" and h["specialite"] != "générale":
                    continue
                r = c.simulation.findRoute(edge, h["edge"], vType="ambulance")
                if r.edges:
                    load = sum(1 for m in self.missions.values()
                               if m["hospital"] == name and m["phase"] not in ("arrivée", "annulée", "interrompue"))
                    travel_time = self._estimated_route_time(r)
                    hops.append((travel_time + 60 * load, travel_time, name, load))
            hops.sort()
            if not hops:
                return {"error": "Aucun hôpital accessible depuis ce lieu."}
            base_tt, base = cands[0]
            _, hosp_tt, hosp, load = hops[0]
            return {"edge": edge, "urgence": urgence_label, "gravite": gravite, "base": base,
                    "eta_patient": base_tt, "hospital": hosp, "eta_hopital": hosp_tt, "hospital_load": load,
                    "eta_total": base_tt + STOP_S + hosp_tt,
                    "alternatives": [{"base": n, "eta": tt} for tt, n in cands[1:3]],
                    "other_hospitals": [{"hospital": n, "eta": tt, "load": ld} for _, tt, n, ld in hops[1:3]]}
        return self.call(fn)

    def dispatch(self, prop):
        def fn():
            c = self.env.conn
            b = self.bases[prop["base"]]
            h = self.hospitals[prop["hospital"]]
            r1 = c.simulation.findRoute(b["edge"], prop["edge"], vType="ambulance")
            r2 = c.simulation.findRoute(prop["edge"], h["edge"], vType="ambulance")
            edges = list(r1.edges) + list(r2.edges)[1:]
            k = next(self._mid)
            vid = f"amb_{k}"
            c.route.add(f"r_{vid}", edges)
            c.vehicle.add(vid, f"r_{vid}", typeID="ambulance", depart="now", departLane="best", departSpeed="max")
            L = self.edges[prop["edge"]]["len"]
            try:
                c.vehicle.setStop(vid, prop["edge"], pos=max(1.0, L * 0.5), laneIndex=0, duration=STOP_S)
            except Exception:
                c.vehicle.remove(vid)
                raise
            t = c.simulation.getTime()
            self.env.amb_planned[vid] = t
            self.env.amb_timeloss[vid] = 0.0
            self.env.amb_depart_delay[vid] = 0.0
            b["free"] -= 1
            lat, lon = self.edge_latlon(prop["edge"])
            self.missions[vid] = {"id": vid, "num": k, "base": prop["base"], "hospital": prop["hospital"],
                                  "urgence": prop["urgence"], "gravite": prop["gravite"], "edge": prop["edge"],
                                  "lat": lat, "lon": lon, "t0": t, "phase": "vers le patient",
                                  "eta": prop["eta_total"], "eta_initial": prop["eta_total"], "opened": set(),
                                  "reroutes": 0, "timeloss": 0.0, "t_end": None, "dest": h["edge"],
                                  "mode": self.mode}
            self._event("samu", "info", f"Ambulance {k} partie de {prop['base']} ({prop['urgence']}).")
            self._event("trafic", "info", f"Onde verte en préparation pour l'ambulance {k}.")
            self._event("hopital", "alerte" if prop["gravite"] == "vitale" else "info",
                        f"Ambulance {k} prévue : {prop['urgence']}, arrivée estimée dans {fmt_s(prop['eta_total'])}.",
                        hospital=prop["hospital"])
            return vid
        return self.call(fn)

    def set_mode(self, mode):
        if mode not in ("intelligent", "preemption"):
            raise ValueError(f"Mode de feux inconnu : {mode}")
        if mode == "intelligent" and getattr(self, "ai", None) is None:
            self.mode = "preemption"
            self._event("trafic", "alerte",
                        "Coordination RESCUE GREEN indisponible : la préemption classique reste activée.")
            return
        self.mode = mode
        self._event("trafic", "info", "Coordination RESCUE GREEN activée." if mode == "intelligent"
                    else "Préemption classique activée.")

    def cancel_mission(self, vid):
        def fn():
            mission = self.missions.get(vid)
            if mission is None or mission["phase"] in ("arrivée", "annulée", "interrompue"):
                return False
            c = self.env.conn
            if vid in c.vehicle.getIDList():
                c.vehicle.remove(vid)
            t = c.simulation.getTime()
            mission["phase"], mission["t_end"], mission["eta"] = "annulée", t, 0
            base = self.bases[mission["base"]]
            base["free"] = min(AMB_PAR_HOPITAL, base["free"] + 1)
            self._save_mission(mission, "annulée", t)
            self._event("samu", "alerte", f"Intervention de l'ambulance {mission['num']} annulée.")
            self._event("hopital", "info", f"Arrivée de l'ambulance {mission['num']} annulée.",
                        hospital=mission["hospital"])
            return True
        return self.call(fn)

    # ------------------------------------------------------------------ suivi
    def _reroute(self):
        c = self.env.conn
        for vid, m in self.missions.items():
            if m["phase"] in ("arrivée", "sur place") or vid not in c.vehicle.getIDList():
                continue
            try:
                old = c.vehicle.getRoute(vid)
                c.vehicle.rerouteTraveltime(vid, True)
                new = c.vehicle.getRoute(vid)
                if tuple(old) != tuple(new):
                    m["reroutes"] += 1
                    self._event("samu", "info", f"Ambulance {m['num']} : bouchon détecté, itinéraire adapté.")
                    self._event("trafic", "alerte", f"Bouchon évité par l'ambulance {m['num']}, nouvel itinéraire.")
            except Exception:
                pass

    def _update_missions(self, t):
        c = self.env.conn
        present = set(c.vehicle.getIDList())
        for vid, m in self.missions.items():
            if m["phase"] in ("arrivée", "annulée", "interrompue"):
                continue
            if vid not in present:
                if vid in self.env.amb_arrival:
                    m["phase"], m["t_end"], m["eta"] = "arrivée", t, 0
                    self.bases[m["base"]]["free"] += 1
                    self._save_mission(m, "arrivée", t)
                    self._event("samu", "ok", f"Ambulance {m['num']} arrivée à {m['hospital']} "
                                f"en {fmt_s(t - m['t0'])}.")
                    self._event("hopital", "ok", f"Ambulance {m['num']} arrivée.", hospital=m["hospital"])
                continue
            m["timeloss"] = self.env.amb_timeloss.get(vid, 0.0)
            road = c.vehicle.getRoadID(vid)
            stopped = c.vehicle.isStopped(vid)
            if stopped and road == m["edge"]:
                if m["phase"] != "sur place":
                    m["pickup_t"] = t
                    self._event("hopital", "info", f"Ambulance {m['num']} : patient pris en charge, départ imminent.",
                                hospital=m["hospital"])
                m["phase"] = "sur place"
            elif m["phase"] == "sur place" and not stopped:
                m["phase"] = "vers l'hôpital"
            # heure d'arrivée restante
            try:
                route = c.vehicle.getRoute(vid)
                idx = c.vehicle.getRouteIndex(vid)
                cur = route[min(max(idx, 0), len(route) - 1)]
                if m["phase"] == "vers le patient":
                    to_patient = c.simulation.findRoute(cur, m["edge"], vType="ambulance")
                    to_hospital = c.simulation.findRoute(m["edge"], m["dest"], vType="ambulance")
                    tt = self._estimated_route_time(to_patient, current=True) + STOP_S + \
                        self._estimated_route_time(to_hospital)
                elif m["phase"] == "sur place":
                    to_hospital = c.simulation.findRoute(m["edge"], m["dest"], vType="ambulance")
                    pickup_t = m.get("pickup_t", t)
                    stop_remaining = max(0.0, STOP_S - (t - pickup_t))
                    tt = stop_remaining + self._estimated_route_time(to_hospital)
                else:
                    to_hospital = c.simulation.findRoute(cur, m["dest"], vType="ambulance")
                    tt = self._estimated_route_time(to_hospital, current=True)
                m["eta"] = tt
            except Exception:
                pass
            # feux ouverts devant l'ambulance
            nxt = self.env._approach(vid)
            if nxt:
                a, dist, move = nxt[0]
                if dist < 60:
                    if move in self.env.green_moves[a][self.env.green_idx[a]]:
                        m["opened"].add(a)

    def _make_snapshot(self, t, congestion=False):
        c = self.env.conn
        cars, ambs = [], []
        for v in c.vehicle.getIDList():
            x, y = c.vehicle.getPosition(v)
            lat, lon = (round(q, 5) for q in self.geo.to_latlon(x, y))
            if v in self.missions:
                m = self.missions[v]
                try:
                    route = c.vehicle.getRoute(v)
                    rest = list(route[max(c.vehicle.getRouteIndex(v), 0):])
                except Exception:
                    rest = []
                ambs.append({"id": v, "num": m["num"], "lat": lat, "lon": lon, "phase": m["phase"],
                             "label": f"A{m['num']}", "route": rest})
            else:
                cars.append([lon, lat])
        near = self.env.ambulance_near()
        tls = []
        for a in self.env.agents:
            lat, lon = self.tls_pos.get(a, (None, None))
            if lat is None:
                continue
            serving = a in near and near[a][1] in self.env.green_moves[a][self.env.green_idx[a]]
            tls.append({"id": a, "lat": lat, "lon": lon, "state": "ambulance" if serving else
                        ("attente" if a in near else "normal")})
        snap = dict(self.snapshot)
        snap.update({"t": t, "cars": cars, "ambulances": ambs, "tls": tls, "ready": True, "mode": self.mode,
                     "n_cars": len(cars)})
        if congestion:
            cong = {}
            for r in self.roads:
                if r["type"] in ("primary", "secondary", "tertiary", "trunk", "primary_link", "secondary_link"):
                    e = r["edge"]
                    vmax = c.lane.getMaxSpeed(f"{e}_0")
                    n = c.edge.getLastStepVehicleNumber(e)
                    cong[e] = 1.0 if n == 0 else min(1.0, c.edge.getLastStepMeanSpeed(e) / max(vmax, 1.0))
            snap["congestion"] = cong
        self.snapshot = snap

    # ------------------------------------------------------------------ indicateurs
    def kpis(self):
        done = [m for m in self.missions.values() if m["phase"] == "arrivée"]
        active = [m for m in self.missions.values() if m["phase"] not in ("arrivée", "annulée", "interrompue")]
        cancelled = [m for m in self.missions.values() if m["phase"] == "annulée"]
        cong = self.snapshot.get("congestion", {})
        jam = sum(1 for v in cong.values() if v < 0.35)
        return {"done": len(done), "active": len(active), "cancelled": len(cancelled),
                "travel_mean": (sum(m["t_end"] - m["t0"] for m in done) / len(done)) if done else None,
                "loss_mean": (sum(m["timeloss"] for m in done) / len(done)) if done else None,
                "opened": sum(len(m["opened"]) for m in self.missions.values()),
                "jams": jam, "roads_watched": len(cong)}