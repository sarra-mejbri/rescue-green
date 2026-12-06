"""Environnement multi-agents RESCUE GREEN : une avenue avec plusieurs carrefours à feux.

Un AGENT par feu (J1, J2, J3). À chaque pas (delta_time secondes), chaque agent choisit sa phase verte.

  - Observation d'un agent (nombres entre 0 et 1) :
      phase actuelle (one-hot), temps depuis le dernier changement, densité et file de chaque voie entrante,
      ambulance qui APPROCHE de ce carrefour (présente ?, proximité, voie d'arrivée), y compris quand elle
      est encore 1 ou 2 carrefours avant : c'est ce qui permet d'ANTICIPER et de coopérer ;
      identifiant de l'agent (one-hot), pour pouvoir partager un même réseau de neurones entre agents.
  - Action d'un agent : indice de sa phase verte.
  - Récompense locale d'un agent : − files de son carrefour − w_amb × temps perdu par les ambulances
    qui se dirigent vers son carrefour.  Récompense d'équipe : somme des récompenses locales.

Sécurité : vert minimum et jaune obligatoire avant chaque changement, pour chaque feu.
Les résultats (metrics) sont calculés comme dans rescue_env.py (v2) : toutes les ambulances sont comptées.
"""
import os
import sys

import numpy as np

if "SUMO_HOME" in os.environ:
    sys.path.append(os.path.join(os.environ["SUMO_HOME"], "tools"))
import traci  # noqa: E402
import sumolib  # noqa: E402

from rescue_env import read_ambulances, AMB_TYPE, VEH_GAP  # noqa: E402


class CorridorEnv:
    def __init__(self, net_file, route_files, gui=False, delta_time=5, yellow_time=3, min_green=10,
                 sim_end=3600, w_queue=1.0, w_amb=2.0, amb_horizon=600.0, sumo_seed=0, label="corridor"):
        self.net_file = net_file
        self.route_files = list(route_files)
        self.gui = gui
        self.delta_time = delta_time
        self.yellow_time = yellow_time
        self.min_green = min_green
        self.sim_end = sim_end
        self.w_queue = w_queue
        self.w_amb = w_amb
        self.amb_horizon = amb_horizon      # distance max (m) à laquelle un agent « voit » une ambulance arriver
        self.sumo_seed = sumo_seed
        self.label = label
        self.conn = None
        self.rng = np.random.default_rng(0)

        self._start(self.route_files[0])
        self._read_network()
        self._close()

    # ------------------------------------------------------------------ SUMO
    def _start(self, route_file):
        binary = sumolib.checkBinary("sumo-gui" if self.gui else "sumo")
        cmd = [binary, "-n", self.net_file, "-r", route_file,
               "--no-step-log", "true", "--no-warnings", "true",
               "--time-to-teleport", "-1", "--waiting-time-memory", "10000",
               "--seed", str(self.sumo_seed)]
        if self.gui:
            cmd += ["--start", "true", "--quit-on-end", "true", "--delay", "100"]
            view = os.path.join(os.path.dirname(self.net_file), "view.xml")
            if os.path.exists(view):
                cmd += ["--gui-settings-file", view]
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

    def _read_network(self):
        """Lit chaque feu : phases vertes, voies entrantes, routes entrantes. Un feu = un agent."""
        c = self.conn
        self.agents = sorted(c.trafficlight.getIDList())
        self.n_agents = len(self.agents)
        self.green_states, self.in_lanes, self.green_lanes, self.in_edges = {}, {}, {}, {}
        self.lane_len = {}
        for a in self.agents:
            logic = c.trafficlight.getAllProgramLogics(a)[0]
            greens = []
            for p in logic.phases:
                s = p.state
                if "y" not in s and any(ch in "Gg" for ch in s) and s not in greens:
                    greens.append(s)
            self.green_states[a] = greens
            links = c.trafficlight.getControlledLinks(a)
            lanes = sorted({lk[0][0] for lk in links if lk})
            self.in_lanes[a] = lanes
            self.in_edges[a] = {ln.rsplit("_", 1)[0] for ln in lanes}
            self.green_lanes[a] = [{links[i][0][0] for i, ch in enumerate(s) if ch in "Gg" and i < len(links) and links[i]}
                                   for s in greens]
            for ln in lanes:
                self.lane_len[ln] = c.lane.getLength(ln)
        # longueur de chaque route (pour calculer la distance d'une ambulance à un carrefour)
        self.edge_len = {}
        for e in c.edge.getIDList():
            if not e.startswith(":"):
                self.edge_len[e] = c.lane.getLength(f"{e}_0")
        # dimensions communes à tous les agents (on complète par des zéros si un feu a moins de phases / voies)
        self.max_green = max(len(g) for g in self.green_states.values())
        self.max_lanes = max(len(v) for v in self.in_lanes.values())
        self.n_actions = {a: len(self.green_states[a]) for a in self.agents}
        self.obs_dim = self.max_green + 1 + 2 * self.max_lanes + 2 + self.max_lanes + self.n_agents

    # ------------------------------------------------------------ interface
    def reset(self, route_file=None):
        self._close()
        if route_file is None:
            route_file = self.route_files[self.rng.integers(len(self.route_files))]
        self.current_route_file = route_file
        self._start(route_file)
        c = self.conn
        self.green_idx = {a: 0 for a in self.agents}
        self.time_since_change = {a: 0.0 for a in self.agents}
        for a in self.agents:
            c.trafficlight.setRedYellowGreenState(a, self.green_states[a][0])

        self.amb_planned = {v: d for v, d in read_ambulances(route_file).items() if d < self.sim_end}
        self.amb_depart_delay, self.amb_timeloss, self.amb_arrival, self.amb_halt = {}, {}, {}, {}
        self.total_wait = 0
        self.arrived = 0
        return self._obs_all()

    def step(self, actions):
        """actions : {agent: indice de phase}. Renvoie (obs, récompenses, terminé, info)."""
        c = self.conn
        switching = [a for a in self.agents
                     if int(actions[a]) != self.green_idx[a] and self.time_since_change[a] >= self.min_green]
        amb_loss = {a: 0.0 for a in self.agents}
        if switching:
            for a in switching:
                c.trafficlight.setRedYellowGreenState(a, self._yellow_state(a, int(actions[a])))
            self._simulate(self.yellow_time, amb_loss)
            for a in switching:
                self.green_idx[a] = int(actions[a])
                c.trafficlight.setRedYellowGreenState(a, self.green_states[a][self.green_idx[a]])
                self.time_since_change[a] = 0.0
            for a in self.agents:
                if a not in switching:
                    self.time_since_change[a] += self.yellow_time
        self._simulate(self.delta_time, amb_loss)
        for a in self.agents:
            self.time_since_change[a] += self.delta_time

        rewards = {}
        for a in self.agents:
            queue = sum(c.lane.getLastStepHaltingNumber(ln) for ln in self.in_lanes[a])
            rewards[a] = -self.w_queue * queue / (len(self.in_lanes[a]) * 10.0) - self.w_amb * amb_loss[a]
        t = c.simulation.getTime()
        done = t >= self.sim_end or c.simulation.getMinExpectedNumber() == 0
        info = {"team_reward": float(sum(rewards.values()))}
        if done:
            info.update(self.metrics())
        return self._obs_all(), rewards, done, info

    def close(self):
        self._close()

    # -------------------------------------------------------------- interne
    def _yellow_state(self, a, next_idx):
        cur, nxt = self.green_states[a][self.green_idx[a]], self.green_states[a][next_idx]
        return "".join("y" if ch in "Gg" and n in "rs" else ch for ch, n in zip(cur, nxt))

    def _approach(self, v):
        """Pour une ambulance sur la route : liste des carrefours vers lesquels elle va, avec
        (agent, distance restante en m, voie d'arrivée), dans l'ordre de son itinéraire."""
        c = self.conn
        route = c.vehicle.getRoute(v)
        idx = c.vehicle.getRouteIndex(v)
        road = c.vehicle.getRoadID(v)
        if road.startswith(":"):                 # au milieu d'un carrefour
            dist, start = 0.0, idx + 1
        else:
            dist, start = self.edge_len.get(road, 0.0) - c.vehicle.getLanePosition(v), idx
        out = []
        for k in range(max(start, 0), len(route)):
            e = route[k]
            if k > start:
                dist += self.edge_len.get(e, 0.0)
            elif k == start and start != idx:     # on vient de quitter un carrefour : route suivante entière
                dist += self.edge_len.get(e, 0.0)
            if dist > self.amb_horizon:
                break
            for a in self.agents:
                if e in self.in_edges[a]:
                    lane = c.vehicle.getLaneID(v) if (k == idx and not road.startswith(":")) else f"{e}_0"
                    if lane not in self.in_lanes[a]:
                        lane = next((ln for ln in self.in_lanes[a] if ln.startswith(e + "_")), None)
                    out.append((a, dist, lane))
        return out

    def _simulate(self, seconds, amb_loss):
        """Avance SUMO seconde par seconde ; ajoute dans amb_loss[agent] le temps perdu par les ambulances
        attribué au prochain carrefour qu'elles vont traverser."""
        c = self.conn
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
                        self._gui_follow(v)
            for v in c.simulation.getArrivedIDList():
                self.arrived += 1
                if v in self.amb_planned and v not in self.amb_arrival:
                    self.amb_arrival[v] = t
                    if self.gui:
                        print(f"  {v} arrivée : trajet {t - self.amb_planned[v]:.0f} s, "
                              f"temps perdu {self._amb_loss(v, t):.0f} s")
            ids = c.vehicle.getIDList()
            if getattr(self, "light", False):      # plateforme web : seules les ambulances sont suivies
                ids = [v for v in ids if v in self.amb_timeloss]
            for v in ids:
                if c.vehicle.getSpeed(v) < 0.1:
                    self.total_wait += 1
                    if v in self.amb_timeloss:
                        self.amb_halt[v] = self.amb_halt.get(v, 0) + 1
                if v in self.amb_timeloss:
                    tl = c.vehicle.getTimeLoss(v)
                    inc = max(0.0, tl - self.amb_timeloss[v])
                    self.amb_timeloss[v] = tl
                    nxt = self._approach(v)
                    if nxt and inc > 0:
                        amb_loss[nxt[0][0]] += inc     # attribué au prochain carrefour sur sa route

    def _amb_loss(self, v, t_end):
        if v in self.amb_depart_delay:
            return self.amb_depart_delay[v] + self.amb_timeloss.get(v, 0.0)
        return max(0.0, t_end - self.amb_planned[v])

    def _gui_follow(self, veh):
        c = self.conn
        try:
            c.vehicle.highlight(veh, color=(255, 0, 0, 255), size=12)
            c.gui.trackVehicle("View #0", veh)
            c.gui.setZoom("View #0", 250)
        except Exception:
            pass
        print(f"[{c.simulation.getTime():6.0f} s] {veh} part : la caméra la suit")

    def ambulance_near(self):
        """{agent: (distance, voie d'arrivée)} pour l'ambulance la plus proche qui se dirige vers chaque carrefour."""
        best = {}
        for v in self.conn.vehicle.getIDList():
            if v not in self.amb_timeloss:
                continue
            for a, dist, lane in self._approach(v):
                if lane is not None and (a not in best or dist < best[a][0]):
                    best[a] = (dist, lane)
        return best

    def _obs_all(self):
        c = self.conn
        near = self.ambulance_near()
        obs = {}
        for i, a in enumerate(self.agents):
            lanes = self.in_lanes[a]
            phase = np.zeros(self.max_green)
            phase[self.green_idx[a]] = 1.0
            tsc = [min(self.time_since_change[a] / self.min_green, 1.0)]
            dens = np.zeros(self.max_lanes)
            queue = np.zeros(self.max_lanes)
            for j, ln in enumerate(lanes):
                dens[j] = min(c.lane.getLastStepVehicleNumber(ln) * VEH_GAP / self.lane_len[ln], 1.0)
                queue[j] = min(c.lane.getLastStepHaltingNumber(ln) * VEH_GAP / self.lane_len[ln], 1.0)
            amb_feat = [0.0, 0.0]
            amb_lane = np.zeros(self.max_lanes)
            if a in near:
                dist, lane = near[a]
                amb_feat = [1.0, max(0.0, 1.0 - dist / self.amb_horizon)]
                amb_lane[lanes.index(lane)] = 1.0
            agent_id = np.zeros(self.n_agents)
            agent_id[i] = 1.0
            obs[a] = np.concatenate([phase, tsc, dens, queue, amb_feat, amb_lane, agent_id]).astype(np.float32)
        return obs

    def global_state(self, obs):
        """État global (pour le critique centralisé de MAPPO) : toutes les observations mises bout à bout."""
        return np.concatenate([obs[a] for a in self.agents]).astype(np.float32)

    def metrics(self):
        t_end = self.conn.simulation.getTime()
        travel, loss, halt = [], [], []
        for v, dep in self.amb_planned.items():
            if dep > t_end:
                continue
            travel.append(self.amb_arrival.get(v, t_end) - dep)
            loss.append(self._amb_loss(v, t_end))
            halt.append(self.amb_halt.get(v, 0) + self.amb_depart_delay.get(v, max(0.0, t_end - dep)))
        mean = lambda x: float(np.mean(x)) if x else float("nan")  # noqa: E731
        return {"amb_count": len(travel), "amb_arrived": len(self.amb_arrival),
                "amb_travel_mean": mean(travel), "amb_timeloss_mean": mean(loss), "amb_wait_mean": mean(halt),
                "total_wait_veh_s": int(self.total_wait), "arrived": int(self.arrived)}
