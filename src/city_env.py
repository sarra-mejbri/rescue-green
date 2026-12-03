"""Environnement RESCUE GREEN sur une VRAIE ville (réseau OpenStreetMap, ex. centre de Tunis).

Différences avec corridor_env.py :
  - n'importe quel nombre de feux (31 à Tunis), chacun avec son propre nombre de phases ;
  - observation construite PAR PHASE (et non par voie) et SANS identifiant d'agent : tous les feux ont une
    observation de même taille, et UN SEUL réseau de neurones peut piloter n'importe quel feu, même un feu
    qu'il n'a jamais vu (généralisation) ;
  - l'ambulance est repérée par son MOUVEMENT (route d'arrivée -> route suivante sur son itinéraire) : on sait
    exactement quelle phase lui donne le vert (tout droit, à gauche...) ;
  - libsumo (beaucoup plus rapide que TraCI) utilisé automatiquement pour l'entraînement s'il est disponible.

Observation d'un feu (taille fixe = 3 + 4 × max_phases) :
    [phase actuelle (one-hot)] [temps depuis le dernier changement]
    pour chaque phase : [densité des voies servies] [file des voies servies] [ambulance servie par cette phase : proximité]
    [une ambulance approche ? ] [proximité de l'ambulance la plus proche]
Action : indice de la phase verte (les phases qui n'existent pas pour ce feu sont masquées).
Récompense locale : − files du carrefour − w_amb × temps perdu par les ambulances dont c'est le prochain feu.
"""
import os
import sys

import numpy as np

if "SUMO_HOME" in os.environ:
    sys.path.append(os.path.join(os.environ["SUMO_HOME"], "tools"))
import sumolib  # noqa: E402

from corridor_env import CorridorEnv  # noqa: E402
from rescue_env import VEH_GAP  # noqa: E402


def _libsumo():
    if os.environ.get("RG_NO_LIBSUMO"):
        return None
    try:
        import libsumo  # noqa: WPS433
        return libsumo
    except Exception:
        return None


class CityEnv(CorridorEnv):
    def __init__(self, net_file, route_files, gui=False, sim_end=1800, amb_horizon=500.0,
                 time_to_teleport=120, label="city", **kw):
        self.time_to_teleport = time_to_teleport
        self.lib = None if gui else _libsumo()          # libsumo : pas d'interface graphique, 1 seule simulation
        super().__init__(net_file, route_files, gui=gui, sim_end=sim_end, amb_horizon=amb_horizon,
                         label=label, **kw)

    # ------------------------------------------------------------------ SUMO
    def _start(self, route_file):
        binary = sumolib.checkBinary("sumo-gui" if self.gui else "sumo")
        cmd = [binary, "-n", self.net_file, "-r", route_file,
               "--no-step-log", "true", "--no-warnings", "true", "--ignore-route-errors", "true",
               "--time-to-teleport", str(self.time_to_teleport), "--ignore-junction-blocker", "20", "--waiting-time-memory", "10000",
               "--seed", str(self.sumo_seed), "--end", str(self.sim_end + 5)]
        if self.gui:
            cmd += ["--start", "true", "--quit-on-end", "true", "--delay", "50"]
            folder = os.path.dirname(self.net_file)
            for name, opt in (("view.xml", "--gui-settings-file"), ("decor.poly.xml.gz", "--additional-files")):
                if os.path.exists(os.path.join(folder, name)):
                    cmd += [opt, os.path.join(folder, name)]
        if self.lib is not None:
            self.lib.start(cmd)
            self.conn = self.lib
        else:
            import traci  # noqa: WPS433
            traci.start(cmd, label=self.label)
            self.conn = traci.getConnection(self.label)

    def _close(self):
        if self.conn is None:
            return
        try:
            if self.lib is not None:
                self.lib.close()
            else:
                import traci  # noqa: WPS433
                traci.switch(self.label)
                traci.close()
        except Exception:
            pass
        self.conn = None

    def _read_network(self):
        c = self.conn
        self.agents = sorted(c.trafficlight.getIDList())
        self.n_agents = len(self.agents)
        self.green_states, self.in_lanes, self.in_edges, self.lane_len = {}, {}, {}, {}
        self.green_moves = {}       # agent -> [ensemble des mouvements (route entrée, route sortie) verts, par phase]
        self.phase_lanes = {}       # agent -> [voies entrantes servies, par phase]
        for a in self.agents:
            logic = c.trafficlight.getAllProgramLogics(a)[0]
            greens = []
            for p in logic.phases:
                s = p.state
                if "y" not in s and any(ch in "Gg" for ch in s) and s not in greens:
                    greens.append(s)
            links = c.trafficlight.getControlledLinks(a)
            self.green_states[a] = greens
            lanes = sorted({lk[0][0] for lk in links if lk})
            self.in_lanes[a] = lanes
            self.in_edges[a] = {ln.rsplit("_", 1)[0] for ln in lanes}
            moves, plan = [], []
            for s in greens:
                mv, pl = set(), set()
                for i, ch in enumerate(s):
                    if ch in "Gg" and i < len(links) and links[i]:
                        inl, outl = links[i][0][0], links[i][0][1]
                        mv.add((inl.rsplit("_", 1)[0], outl.rsplit("_", 1)[0]))
                        pl.add(inl)
                moves.append(mv)
                plan.append(sorted(pl))
            self.green_moves[a] = moves
            self.phase_lanes[a] = plan
            for ln in lanes:
                self.lane_len[ln] = max(c.lane.getLength(ln), 1.0)
        # Pour la préemption de référence (policies_corridor.PreemptionMulti) : « voies » = mouvements
        self.green_lanes = self.green_moves
        self.edge_len = {e: c.lane.getLength(f"{e}_0") for e in c.edge.getIDList() if not e.startswith(":")}
        self.edge_to_agent = {}
        for a in self.agents:
            for e in self.in_edges[a]:
                self.edge_to_agent[e] = a
        self.max_green = max(len(g) for g in self.green_states.values())
        self.n_actions = {a: len(self.green_states[a]) for a in self.agents}
        self.obs_dim = self.max_green + 1 + 3 * self.max_green + 2

    # ------------------------------------------------------- ambulances
    def _approach(self, v):
        """Feux vers lesquels va l'ambulance : [(agent, distance, mouvement (entrée, sortie))], dans l'ordre."""
        c = self.conn
        route = c.vehicle.getRoute(v)
        idx = c.vehicle.getRouteIndex(v)
        road = c.vehicle.getRoadID(v)
        internal = road.startswith(":")
        out = []
        dist = 0.0
        for k in range(idx + 1 if internal else idx, len(route)):
            e = route[k]
            if k == idx:                       # route actuelle : distance jusqu'au bout (feu)
                dist = self.edge_len.get(e, 0.0) - c.vehicle.getLanePosition(v)
            else:
                dist += self.edge_len.get(e, 0.0)
            if dist > self.amb_horizon:
                break
            a = self.edge_to_agent.get(e)
            if a is not None and k + 1 < len(route):
                out.append((a, dist, (e, route[k + 1])))
        return out

    # ------------------------------------------------------- observation
    def _obs_all(self):
        c = self.conn
        near = self.ambulance_near()
        G = self.max_green
        dens_l = {ln: min(c.lane.getLastStepVehicleNumber(ln) * VEH_GAP / L, 1.0) for ln, L in self.lane_len.items()}
        queue_l = {ln: min(c.lane.getLastStepHaltingNumber(ln) * VEH_GAP / L, 1.0) for ln, L in self.lane_len.items()}
        obs = {}
        for a in self.agents:
            phase = np.zeros(G)
            phase[self.green_idx[a]] = 1.0
            tsc = [min(self.time_since_change[a] / self.min_green, 1.0)]
            dens, queue, ambp = np.zeros(G), np.zeros(G), np.zeros(G)
            for k, lanes in enumerate(self.phase_lanes[a]):
                if lanes:
                    dens[k] = np.mean([dens_l[ln] for ln in lanes])
                    queue[k] = np.mean([queue_l[ln] for ln in lanes])
            amb = [0.0, 0.0]
            if a in near:
                dist, move = near[a]
                prox = max(0.0, 1.0 - dist / self.amb_horizon)
                amb = [1.0, prox]
                for k, mv in enumerate(self.green_moves[a]):
                    if move in mv:
                        ambp[k] = prox
            obs[a] = np.concatenate([phase, tsc, dens, queue, ambp, amb]).astype(np.float32)
        return obs

    def global_state(self, obs):
        return np.concatenate([obs[a] for a in self.agents]).astype(np.float32)

