"""Environnement RESCUE GREEN (Gymnasium) : un carrefour à feux piloté par un agent RL.

À chaque pas (delta_time secondes), l'agent choisit la phase verte du feu.
    - État   : files et densité par voie entrante, phase actuelle, temps depuis le dernier
               changement, présence / distance / voie de l'ambulance.
    - Action : indice de la phase verte à appliquer.
    - Récompense (v2) : pénalité pour les files des voitures + forte pénalité pour le TEMPS PERDU
               par les ambulances (time loss SUMO). Avant (v1), seul l'arrêt complet était pénalisé :
               une ambulance qui avançait au pas dans une file ne coûtait rien à l'agent.
Sécurité : durée minimale de vert et phase jaune obligatoire avant chaque changement.

Résultats (v2) : TOUTES les ambulances prévues dans le scénario sont comptées, y compris celles qui
ne sont pas arrivées à la fin (leur temps est compté jusqu'à la fin de la simulation).

La simulation est faite par SUMO, contrôlé en Python via TraCI.
"""
import os
import sys
import xml.etree.ElementTree as ET

import numpy as np
import gymnasium as gym
from gymnasium import spaces

if "SUMO_HOME" in os.environ:
    sys.path.append(os.path.join(os.environ["SUMO_HOME"], "tools"))
import traci  # noqa: E402
import sumolib  # noqa: E402

AMB_TYPE = "ambulance"
VEH_GAP = 7.5  # place occupée par un véhicule dans une file (m)


def read_ambulances(route_file):
    """Lit dans le fichier de trafic les ambulances prévues : {id: heure de départ prévue}."""
    out = {}
    root = ET.parse(route_file).getroot()
    for tag in ("vehicle", "trip"):          # le corridor décrit les ambulances avec <trip>
        for v in root.iter(tag):
            if v.get("type") == AMB_TYPE:
                out[v.get("id")] = float(v.get("depart"))
    return out


class RescueEnv(gym.Env):
    metadata = {"render_modes": ["human"]}

    def __init__(self, net_file, route_files, gui=False, delta_time=5, yellow_time=3,
                 min_green=10, sim_end=3600, w_queue=1.0, w_amb=2.0, sumo_seed=0,
                 label="rescue"):
        super().__init__()
        self.net_file = net_file
        self.route_files = list(route_files)
        self.gui = gui
        self.delta_time = delta_time
        self.yellow_time = yellow_time
        self.min_green = min_green
        self.sim_end = sim_end
        self.w_queue = w_queue      # poids des files de voitures dans la récompense
        self.w_amb = w_amb          # poids de chaque seconde PERDUE par une ambulance
        self.sumo_seed = sumo_seed
        self.label = label
        self.conn = None

        # On lance SUMO une première fois pour lire la structure du carrefour.
        self._start(self.route_files[0])
        self._read_tls()
        self._close()

        self.observation_space = spaces.Box(0.0, 1.0, shape=(self.obs_dim,), dtype=np.float32)
        self.action_space = spaces.Discrete(self.n_green)

    # ------------------------------------------------------------------ SUMO
    def _start(self, route_file):
        binary = sumolib.checkBinary("sumo-gui" if self.gui else "sumo")
        cmd = [binary, "-n", self.net_file, "-r", route_file,
               "--no-step-log", "true", "--no-warnings", "true",
               "--time-to-teleport", "-1",          # pas de téléportation des véhicules bloqués
               "--waiting-time-memory", "10000",
               "--seed", str(self.sumo_seed)]
        if self.gui:
            cmd += ["--start", "true", "--quit-on-end", "true", "--delay", "100"]
            # Affichage embelli (si les fichiers existent) : style réaliste + décor (herbe, immeubles, hôpital…)
            folder = os.path.dirname(self.net_file)
            view, decor = os.path.join(folder, "view.xml"), os.path.join(folder, "decor.poly.xml")
            if os.path.exists(view):
                cmd += ["--gui-settings-file", view]
            if os.path.exists(decor):
                cmd += ["--additional-files", decor]
        traci.start(cmd, label=self.label)
        self.conn = traci.getConnection(self.label)

    def _close(self):
        if self.conn is not None:
            try:
                traci.switch(self.label)
                traci.close()
            except Exception:
                pass
            self.conn = None

    def _read_tls(self):
        """Lit le feu : ses phases vertes et les voies entrantes qu'il contrôle."""
        c = self.conn
        self.tls = c.trafficlight.getIDList()[0]
        logic = c.trafficlight.getAllProgramLogics(self.tls)[0]
        greens = []
        for p in logic.phases:
            s = p.state
            if "y" not in s and any(ch in "Gg" for ch in s) and s not in greens:
                greens.append(s)
        self.green_states = greens
        self.n_green = len(greens)

        links = c.trafficlight.getControlledLinks(self.tls)  # par indice de signal : [(entrée, sortie, via)]
        self.in_lanes = sorted({lk[0][0] for lk in links if lk})
        self.n_lanes = len(self.in_lanes)
        self.lane_len = {ln: c.lane.getLength(ln) for ln in self.in_lanes}

        # Pour chaque phase verte : les voies entrantes qui ont le vert
        self.green_lanes = []
        for s in greens:
            lanes = {links[i][0][0] for i, ch in enumerate(s) if ch in "Gg" and i < len(links) and links[i]}
            self.green_lanes.append(lanes)

        # phase (one-hot) + temps depuis changement + densité + file + ambulance (présence, proximité, voie)
        self.obs_dim = self.n_green + 1 + 2 * self.n_lanes + 2 + self.n_lanes

    # ------------------------------------------------------------- Gymnasium
    def reset(self, seed=None, options=None):
        super().reset(seed=seed)
        self._close()
        options = options or {}
        route_file = options.get("route_file")
        if route_file is None:
            route_file = self.route_files[self.np_random.integers(len(self.route_files))]
        self.current_route_file = route_file
        self._start(route_file)

        self.green_idx = 0
        self.time_since_change = 0.0
        self.conn.trafficlight.setRedYellowGreenState(self.tls, self.green_states[0])

        # Suivi des ambulances
        self.amb_planned = {v: d for v, d in read_ambulances(route_file).items() if d < self.sim_end}
        self.amb_depart_delay = {}   # attente avant d'entrer sur la route
        self.amb_timeloss = {}       # dernier temps perdu connu sur la route (SUMO)
        self.amb_arrival = {}        # heure d'arrivée
        self.amb_halt = {}           # secondes à l'arrêt complet (sur la route)

        self.total_wait = 0          # somme, seconde par seconde, des véhicules arrêtés (véh·s)
        self.arrived = 0
        return self._obs(), {}

    def step(self, action):
        action = int(action)
        amb_loss = 0.0

        # Changement de phase autorisé seulement après le vert minimum, avec un jaune entre les deux.
        if action != self.green_idx and self.time_since_change >= self.min_green:
            self.conn.trafficlight.setRedYellowGreenState(self.tls, self._yellow_state(action))
            amb_loss += self._simulate(self.yellow_time)
            self.green_idx = action
            self.conn.trafficlight.setRedYellowGreenState(self.tls, self.green_states[action])
            self.time_since_change = 0.0

        amb_loss += self._simulate(self.delta_time)
        self.time_since_change += self.delta_time

        queue = sum(self.conn.lane.getLastStepHaltingNumber(ln) for ln in self.in_lanes)
        # v2 : on pénalise chaque seconde PERDUE par une ambulance (même si elle avance au pas)
        reward = -self.w_queue * queue / (self.n_lanes * 10.0) - self.w_amb * amb_loss

        t = self.conn.simulation.getTime()
        terminated = t >= self.sim_end or self.conn.simulation.getMinExpectedNumber() == 0
        info = self.metrics() if terminated else {}
        return self._obs(), float(reward), terminated, False, info

    def close(self):
        self._close()

    # -------------------------------------------------------------- interne
    def _yellow_state(self, next_idx):
        cur, nxt = self.green_states[self.green_idx], self.green_states[next_idx]
        return "".join("y" if c in "Gg" and n in "rs" else c for c, n in zip(cur, nxt))

    def _simulate(self, seconds):
        """Avance la simulation seconde par seconde et met à jour les métriques.
        Renvoie le temps perdu par les ambulances pendant cette période (en secondes)."""
        c = self.conn
        amb_loss = 0.0
        for _ in range(int(seconds)):
            c.simulationStep()
            t = c.simulation.getTime()
            for v in c.simulation.getDepartedIDList():
                if v in self.amb_planned:
                    try:
                        delay = c.vehicle.getDepartDelay(v)
                    except Exception:
                        delay = max(0.0, t - self.amb_planned[v])
                    self.amb_depart_delay[v] = delay
                    self.amb_timeloss[v] = 0.0
                    if self.gui:
                        self._gui_follow(v, depart_delay=delay)
            for v in c.simulation.getArrivedIDList():
                self.arrived += 1
                if v in self.amb_planned and v not in self.amb_arrival:
                    self.amb_arrival[v] = t
                    if self.gui:
                        print(f"  {v} arrivée : trajet {t - self.amb_planned[v]:.0f} s, "
                              f"temps perdu {self._amb_loss(v, t):.0f} s")
                        self._gui_next()
            for v in c.vehicle.getIDList():
                if c.vehicle.getSpeed(v) < 0.1:
                    self.total_wait += 1
                    if v in self.amb_timeloss:
                        self.amb_halt[v] = self.amb_halt.get(v, 0) + 1
                if v in self.amb_timeloss:
                    tl = c.vehicle.getTimeLoss(v)          # temps perdu cumulé, calculé par SUMO
                    amb_loss += max(0.0, tl - self.amb_timeloss[v])
                    self.amb_timeloss[v] = tl
        return amb_loss

    def _amb_loss(self, v, t_end):
        """Temps perdu total d'une ambulance : attente pour entrer + temps perdu sur la route.
        Si elle n'est jamais entrée sur la route, tout le temps depuis son départ prévu est perdu."""
        if v in self.amb_depart_delay:
            return self.amb_depart_delay[v] + self.amb_timeloss.get(v, 0.0)
        return max(0.0, t_end - self.amb_planned[v])

    # ------------------------------------------------- affichage (mode --gui)
    def _gui_follow(self, veh, depart_delay=0.0):
        """Entoure l'ambulance d'un cercle rouge et la fait suivre par la caméra."""
        c = self.conn
        try:
            c.vehicle.highlight(veh, color=(255, 0, 0, 255), size=12)
        except Exception:
            pass
        try:
            c.gui.trackVehicle("View #0", veh)
            c.gui.setZoom("View #0", 400)
        except Exception:
            pass
        t = c.simulation.getTime()
        extra = f" (après {depart_delay:.0f} s d'attente pour entrer : route pleine)" if depart_delay >= 1 else ""
        print(f"[{t:6.0f} s] {veh} part{extra} : la caméra la suit")

    def _gui_next(self):
        """Après l'arrivée d'une ambulance : suivre la suivante encore en route, s'il y en a une."""
        c = self.conn
        active = [v for v in c.vehicle.getIDList() if v in self.amb_timeloss and v not in self.amb_arrival]
        try:
            c.gui.trackVehicle("View #0", active[0] if active else "")
        except Exception:
            pass

    def ambulance_info(self):
        """Ambulance la plus proche du carrefour sur une voie entrante (ou None)."""
        c, best = self.conn, None
        for ln in self.in_lanes:
            for v in c.lane.getLastStepVehicleIDs(ln):
                if c.vehicle.getTypeID(v) == AMB_TYPE:
                    dist = self.lane_len[ln] - c.vehicle.getLanePosition(v)
                    if best is None or dist < best["dist"]:
                        best = {"id": v, "lane": ln, "dist": dist}
        return best

    def _obs(self):
        c = self.conn
        phase = np.zeros(self.n_green)
        phase[self.green_idx] = 1.0
        tsc = [min(self.time_since_change / self.min_green, 1.0)]
        dens = [min(c.lane.getLastStepVehicleNumber(ln) * VEH_GAP / self.lane_len[ln], 1.0) for ln in self.in_lanes]
        queue = [min(c.lane.getLastStepHaltingNumber(ln) * VEH_GAP / self.lane_len[ln], 1.0) for ln in self.in_lanes]
        amb = self.ambulance_info()
        amb_lane = np.zeros(self.n_lanes)
        if amb is None:
            amb_feat = [0.0, 0.0]
        else:
            amb_feat = [1.0, max(0.0, 1.0 - amb["dist"] / self.lane_len[amb["lane"]])]
            amb_lane[self.in_lanes.index(amb["lane"])] = 1.0
        obs = np.concatenate([phase, tsc, dens, queue, amb_feat, amb_lane]).astype(np.float32)
        return obs

    def metrics(self):
        """Résultats de l'épisode. TOUTES les ambulances prévues sont comptées :
        une ambulance non arrivée est comptée jusqu'à la fin de la simulation."""
        t_end = self.conn.simulation.getTime()
        travel, loss, halt = [], [], []
        for v, dep in self.amb_planned.items():
            if dep > t_end:
                continue                                   # partirait après la fin : ignorée
            end = self.amb_arrival.get(v, t_end)
            travel.append(end - dep)
            loss.append(self._amb_loss(v, t_end))
            # temps à l'arrêt = arrêts sur la route + attente avant d'entrer
            # (une ambulance jamais entrée a attendu depuis son départ prévu jusqu'à la fin)
            waited_to_enter = self.amb_depart_delay.get(v, max(0.0, t_end - dep))
            halt.append(self.amb_halt.get(v, 0) + waited_to_enter)
        mean = lambda x: float(np.mean(x)) if x else float("nan")  # noqa: E731
        return {
            "amb_count": len(travel),
            "amb_arrived": len(self.amb_arrival),
            "amb_travel_mean": mean(travel),
            "amb_timeloss_mean": mean(loss),
            "amb_wait_mean": mean(halt),
            "total_wait_veh_s": int(self.total_wait),
            "arrived": int(self.arrived),
        }
