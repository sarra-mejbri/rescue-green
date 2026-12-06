import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from engine import Engine  # noqa: E402
from policies_corridor import PreemptionMulti  # noqa: E402


class MissionCancellationTests(unittest.TestCase):
    def setUp(self):
        self.removed = []
        vehicle = SimpleNamespace(
            getIDList=lambda: ["amb_1"],
            remove=lambda vid: self.removed.append(vid),
        )
        simulation = SimpleNamespace(getTime=lambda: 130.0)
        self.engine = Engine.__new__(Engine)
        self.engine.env = SimpleNamespace(conn=SimpleNamespace(vehicle=vehicle, simulation=simulation))
        self.engine.missions = {
            "amb_1": {
                "id": "amb_1",
                "num": 1,
                "base": "SMUR Test",
                "hospital": "Hôpital Test",
                "phase": "vers le patient",
                "t0": 100.0,
            }
        }
        self.engine.bases = {"SMUR Test": {"free": 1}}
        self.engine.call = lambda fn: fn()
        self.engine._save_mission = Mock()
        self.engine._event = Mock()

    def test_cancellation_removes_vehicle_and_releases_base_once(self):
        self.assertTrue(self.engine.cancel_mission("amb_1"))
        self.assertEqual(self.removed, ["amb_1"])
        self.assertEqual(self.engine.missions["amb_1"]["phase"], "annulée")
        self.assertEqual(self.engine.bases["SMUR Test"]["free"], 2)
        self.engine._save_mission.assert_called_once_with(
            self.engine.missions["amb_1"], "annulée", 130.0
        )
        self.assertFalse(self.engine.cancel_mission("amb_1"))
        self.assertEqual(self.engine.bases["SMUR Test"]["free"], 2)

    def test_intelligent_mode_falls_back_to_preemption_without_a_model(self):
        self.engine.mode = "intelligent"
        self.engine.ai = None
        self.engine.preemption = PreemptionMulti()

        self.engine.set_mode("intelligent")

        self.assertEqual(self.engine.mode, "preemption")
        self.assertIs(self.engine._current_policy(), self.engine.preemption)
        self.engine._event.assert_called_once()

    def test_route_eta_includes_red_signal_wait_and_uses_actual_current_wait(self):
        self.engine.env = SimpleNamespace(
            edge_to_agent={"in": "tls"},
            green_moves={"tls": [{("other-in", "other-out")}]},
            green_idx={"tls": 0},
            min_green=10,
            time_since_change={"tls": 4},
            yellow_time=3,
            delta_time=5,
        )
        route = SimpleNamespace(edges=("in", "out"), travelTime=30.0)

        self.assertEqual(self.engine._estimated_route_time(route, current=True), 44.0)
        self.assertEqual(self.engine._estimated_route_time(route), 40.5)


if __name__ == "__main__":
    unittest.main()
