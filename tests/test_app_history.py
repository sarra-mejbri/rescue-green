import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from history import list_missions, record_mission  # noqa: E402


class MissionHistoryTests(unittest.TestCase):
    def test_records_and_reads_completed_and_cancelled_missions(self):
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / "history.sqlite3")
            mission = {
                "num": 4,
                "base": "SMUR Aziza Othmana",
                "hospital": "Hôpital Charles Nicolle",
                "urgence": "Urgence vitale",
                "t0": 100.0,
                "timeloss": 12.5,
                "reroutes": 2,
                "opened": {"tls-1", "tls-2"},
            }
            with patch.dict(os.environ, {"RESCUE_GREEN_HISTORY_PATH": path}):
                record_mission(mission, "session:amb_4", "arrivée", 175.0)
                record_mission(mission, "session:amb_5", "annulée", 130.0)
                rows = list_missions()

            self.assertEqual([row["status"] for row in rows], ["annulée", "arrivée"])
            self.assertEqual(rows[1]["duration_s"], 75.0)
            self.assertEqual(rows[1]["opened_lights"], 2)

    def test_invalid_history_database_path_is_not_silently_ignored(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "not-a-directory"
            path.write_text("file", encoding="utf-8")
            with patch.dict(os.environ, {"RESCUE_GREEN_HISTORY_PATH": str(path / "history.sqlite3")}):
                with self.assertRaises((OSError, sqlite3.Error)):
                    list_missions()


if __name__ == "__main__":
    unittest.main()
