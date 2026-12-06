"""Persistence de l'historique des interventions (PostgreSQL ou SQLite local)."""
from datetime import datetime, timezone
import os
from pathlib import Path
import sqlite3

import psycopg
from psycopg.rows import dict_row

HISTORY_ERRORS = (OSError, sqlite3.Error, psycopg.Error)


def history_backend():
    return "PostgreSQL" if os.environ.get("RESCUE_GREEN_DATABASE_URL") else "SQLite local"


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
    database_url = os.environ.get("RESCUE_GREEN_DATABASE_URL")
    if database_url:
        conn = psycopg.connect(database_url, row_factory=dict_row, connect_timeout=5)
        try:
            schema = Path(__file__).with_name("schema_postgresql.sql").read_text(encoding="utf-8")
            conn.execute(schema)
            conn.commit()
        except HISTORY_ERRORS:
            conn.close()
            raise
        return conn, True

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
    return conn, False


def record_mission(mission, mission_key, status, ended_at):
    duration = max(0.0, ended_at - mission["t0"])
    conn, is_postgresql = _connect()
    placeholder = "%s" if is_postgresql else "?"
    placeholders = ", ".join([placeholder] * 12)
    query = f"""INSERT INTO missions
                   (mission_key, ambulance, base, hospital, urgency, status, started_at,
                    duration_s, timeloss_s, reroutes, opened_lights, closed_at)
                   VALUES ({placeholders})
                   ON CONFLICT (mission_key) DO UPDATE SET
                    ambulance = excluded.ambulance,
                    base = excluded.base,
                    hospital = excluded.hospital,
                    urgency = excluded.urgency,
                    status = excluded.status,
                    started_at = excluded.started_at,
                    duration_s = excluded.duration_s,
                    timeloss_s = excluded.timeloss_s,
                    reroutes = excluded.reroutes,
                    opened_lights = excluded.opened_lights,
                    closed_at = excluded.closed_at"""
    closed_at = datetime.now(timezone.utc)
    if not is_postgresql:
        closed_at = closed_at.isoformat(timespec="seconds")
    try:
        with conn:
            conn.execute(
                query,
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
                    closed_at,
                ),
            )
    finally:
        conn.close()


def list_missions(limit=100):
    conn, is_postgresql = _connect()
    placeholder = "%s" if is_postgresql else "?"
    try:
        rows = conn.execute(
            f"""SELECT ambulance, base, hospital, urgency, status, duration_s,
                       timeloss_s, reroutes, opened_lights, closed_at
                FROM missions ORDER BY closed_at DESC, mission_key DESC LIMIT {placeholder}""",
            (max(1, min(int(limit), 500)),),
        ).fetchall()
        result = [dict(row) for row in rows]
        for row in result:
            if isinstance(row["closed_at"], datetime):
                row["closed_at"] = row["closed_at"].isoformat(timespec="seconds")
        return result
    finally:
        conn.close()
