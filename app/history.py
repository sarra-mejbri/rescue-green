"""Persistence locale de l'historique des interventions."""
from datetime import datetime, timezone
import os
from pathlib import Path
import sqlite3


def _database_path():
    configured = os.environ.get("RESCUE_GREEN_HISTORY_PATH")
    if configured:
        return Path(configured)
    if os.name == "nt":
        root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    else:
        root = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return root / "rescue-green" / "history.sqlite3"


def _connect():
    path = _database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS missions (
                mission_key TEXT PRIMARY KEY,
                ambulance INTEGER NOT NULL,
                base TEXT NOT NULL,
                hospital TEXT NOT NULL,
                urgency TEXT NOT NULL,
                status TEXT NOT NULL,
                started_at REAL NOT NULL,
                duration_s REAL NOT NULL,
                timeloss_s REAL NOT NULL,
                reroutes INTEGER NOT NULL,
                opened_lights INTEGER NOT NULL,
                closed_at TEXT NOT NULL
            )"""
        )
        conn.commit()
    except sqlite3.Error:
        conn.close()
        raise
    return conn


def record_mission(mission, mission_key, status, ended_at):
    duration = max(0.0, ended_at - mission["t0"])
    conn = _connect()
    try:
        with conn:
            conn.execute(
                """INSERT OR REPLACE INTO missions
                   (mission_key, ambulance, base, hospital, urgency, status, started_at,
                    duration_s, timeloss_s, reroutes, opened_lights, closed_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    mission_key,
                    mission["num"],
                    mission["base"],
                    mission["hospital"],
                    mission["urgence"],
                    status,
                    mission["t0"],
                    duration,
                    mission["timeloss"],
                    mission["reroutes"],
                    len(mission["opened"]),
                    datetime.now(timezone.utc).isoformat(timespec="seconds"),
                ),
            )
    finally:
        conn.close()


def list_missions(limit=100):
    conn = _connect()
    try:
        rows = conn.execute(
            """SELECT ambulance, base, hospital, urgency, status, duration_s,
                      timeloss_s, reroutes, opened_lights, closed_at
               FROM missions ORDER BY closed_at DESC, rowid DESC LIMIT ?""",
            (max(1, min(int(limit), 500)),),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()
