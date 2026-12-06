import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import history  # noqa: E402
from history import list_missions, record_mission  # noqa: E402


class MissionHistoryTests(unittest.TestCase):
    class FakePostgresConnection:
        def __init__(self):
            self.executed = []
            self.closed = False

        def execute(self, query, params=None):
            self.executed.append((query, params))
            return self

        def commit(self):
            pass

        def fetchall(self):
            return []

        def close(self):
            self.closed = True

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return False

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

    def test_postgresql_url_selects_postgresql_and_initializes_schema(self):
        connection = self.FakePostgresConnection()
        url = "postgresql://rescue_green:secret@127.0.0.1:5432/rescue_green"
        with patch.dict(os.environ, {"RESCUE_GREEN_DATABASE_URL": url}):
            with patch.object(history.psycopg, "connect", return_value=connection) as connect:
                self.assertEqual(list_missions(), [])

        connect.assert_called_once_with(url, row_factory=history.dict_row, connect_timeout=5)
        self.assertIn("CREATE TABLE IF NOT EXISTS missions", connection.executed[0][0])
        self.assertIn("LIMIT %s", connection.executed[1][0])
        self.assertEqual(connection.executed[1][1], (100,))
        self.assertTrue(connection.closed)

    def test_postgresql_mission_write_uses_conflict_update(self):
        connection = self.FakePostgresConnection()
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
        with patch.dict(os.environ, {"RESCUE_GREEN_DATABASE_URL": "postgresql://localhost/rescue_green"}):
            with patch.object(history.psycopg, "connect", return_value=connection):
                record_mission(mission, "session:amb_4", "arrivée", 175.0)

        query, params = connection.executed[1]
        self.assertIn("ON CONFLICT (mission_key) DO UPDATE", query)
        self.assertEqual(query.count("%s"), 12)
        self.assertEqual(params[:6], ("session:amb_4", 4, "SMUR Aziza Othmana",
                                      "Hôpital Charles Nicolle", "Urgence vitale", "arrivée"))
        self.assertEqual(params[7:11], (75.0, 12.5, 2, 2))
        self.assertTrue(connection.closed)


if __name__ == "__main__":
    unittest.main()
