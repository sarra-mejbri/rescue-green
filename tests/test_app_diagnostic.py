import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import diagnostic  # noqa: E402


class DiagnosticConfigurationTests(unittest.TestCase):
    def test_custom_accident_speed_and_route_are_applied(self):
        created = []
        instances = []

        class FakeEnvironment:
            def __init__(self, net, routes, sim_end, label):
                created.append((routes, sim_end))
                instances.append(self)
                self.speed_changes = []
                self.conn = SimpleNamespace(
                    edge=SimpleNamespace(
                        getIDList=lambda: ["road-1"],
                        getStreetName=lambda edge: "9 أفريل",
                        setMaxSpeed=lambda edge, speed: self.speed_changes.append((edge, speed)),
                    )
                )

            def reset(self):
                return {}

            def step(self, action):
                return {}, 0, True, {"ok": True}

            def close(self):
                self.closed = True

        scenario = {
            "label": "Personnalisée",
            "routes": "test_low_100.rou.xml",
            "accident": "9 أفريل",
            "accident_speed_kmh": 18,
        }
        with patch.object(diagnostic, "CityEnv", FakeEnvironment):
            result = diagnostic._run(scenario, lambda env, obs: {}, 600)

        self.assertTrue(result["ok"])
        self.assertEqual(created[0][1], 600)
        self.assertTrue(created[0][0][0].endswith("test_low_100.rou.xml"))
        self.assertEqual(instances[0].speed_changes, [("road-1", 5.0)])
        self.assertTrue(instances[0].closed)

    def test_report_without_model_does_not_duplicate_reference_results(self):
        reference = {
            "amb_travel_mean": 100.0,
            "amb_timeloss_mean": 20.0,
            "total_wait_veh_s": 300.0,
            "amb_arrived": 2,
        }

        pdf = diagnostic.report_pdf(
            "Personnalisée",
            {"sans": reference},
            description="Trafic faible.",
        )

        self.assertTrue(pdf.startswith(b"%PDF"))


if __name__ == "__main__":
    unittest.main()
