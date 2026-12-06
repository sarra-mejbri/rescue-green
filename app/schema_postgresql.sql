CREATE TABLE IF NOT EXISTS missions (
    mission_key TEXT PRIMARY KEY,
    ambulance INTEGER NOT NULL,
    base TEXT NOT NULL,
    hospital TEXT NOT NULL,
    urgency TEXT NOT NULL,
    status TEXT NOT NULL,
    started_at DOUBLE PRECISION NOT NULL,
    duration_s DOUBLE PRECISION NOT NULL,
    timeloss_s DOUBLE PRECISION NOT NULL,
    reroutes INTEGER NOT NULL,
    opened_lights INTEGER NOT NULL,
    closed_at TIMESTAMPTZ NOT NULL
);
