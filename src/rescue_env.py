"""Environnement RESCUE GREEN (Gymnasium) : un carrefour à feux piloté par un agent RL.

À chaque pas (delta_time secondes), l'agent choisit la phase verte du feu.
    - État   : files et densité par voie entrante, phase actuelle, temps depuis le dernier
               changement, présence / distance / voie de l'ambulance.
    - Action : indice de la phase verte à appliquer.
    - Récompense : pénalité pour les files des voitures + forte pénalité pour chaque seconde
               où une ambulance est arrêtée.
Sécurité : durée minimale de vert et phase jaune obligatoire avant chaque changement.

La simulation est faite par SUMO, contrôlé en Python via TraCI.
"""
import os
import sys

import numpy as np
import gymnasium as gym
from gymnasium import spaces

if "SUMO_HOME" in os.environ:
    sys.path.append(os.path.join(os.environ["SUMO_HOME"], "tools"))
import traci  # noqa: E402
import sumolib  # noqa: E402

AMB_TYPE = "ambulance"
VEH_GAP = 7.5  # place occupée par un véhicule dans une file (m)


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
        self.w_queue = w_queue
        self.w_amb = w_amb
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

        self.amb_depart, self.amb_travel, self.amb_wait = {}, {}, {}
        self.total_wait = 0      # somme, seconde par seconde, des véhicules arrêtés (véh·s)
        self.arrived = 0
        return self._obs(), {}

    def step(self, action):
        action = int(action)
        amb_halt = 0

        # Changement de phase autorisé seulement après le vert minimum, avec un jaune entre les deux.
        if action != self.green_idx and self.time_since_change >= self.min_green:
            self.conn.trafficlight.setRedYellowGreenState(self.tls, self._yellow_state(action))
            amb_halt += self._simulate(self.yellow_time)
            self.green_idx = action
            self.conn.trafficlight.setRedYellowGreenState(self.tls, self.green_states[action])
            self.time_since_change = 0.0

        amb_halt += self._simulate(self.delta_time)
        self.time_since_change += self.delta_time

        queue = sum(self.conn.lane.getLastStepHaltingNumber(ln) for ln in self.in_lanes)
        reward = -self.w_queue * queue / (self.n_lanes * 10.0) - self.w_amb * amb_halt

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
        Renvoie le nombre de secondes où une ambulance était arrêtée."""
        c = self.conn
        amb_halt = 0
        for _ in range(int(seconds)):
            c.simulationStep()
            t = c.simulation.getTime()
            for v in c.simulation.getDepartedIDList():
                if c.vehicle.getTypeID(v) == AMB_TYPE:
                    self.amb_depart[v] = t
            for v in c.simulation.getArrivedIDList():
                self.arrived += 1
                if v in self.amb_depart and v not in self.amb_travel:
                    self.amb_travel[v] = t - self.amb_depart[v]
            for v in c.vehicle.getIDList():
                if c.vehicle.getSpeed(v) < 0.1:
                    self.total_wait += 1
                    if v in self.amb_depart:
                        amb_halt += 1
                        self.amb_wait[v] = self.amb_wait.get(v, 0) + 1
        return amb_halt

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
        travel = list(self.amb_travel.values())
        waits = [self.amb_wait.get(v, 0) for v in self.amb_travel]
        return {
            "amb_count": len(travel),
            "amb_travel_mean": float(np.mean(travel)) if travel else float("nan"),
            "amb_wait_mean": float(np.mean(waits)) if waits else float("nan"),
            "total_wait_veh_s": int(self.total_wait),
            "arrived": int(self.arrived),
        }
