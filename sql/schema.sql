-- schema.sql - MLS home advantage database (PostgreSQL / Supabase).
-- Safe to run repeatedly: existing tables and data are left in place.

CREATE TABLE IF NOT EXISTS team (
    team_id    TEXT PRIMARY KEY,
    team_name  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS stadium (
    stadium_id   TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    city         TEXT,
    latitude     DOUBLE PRECISION CHECK (latitude BETWEEN -90 AND 90),
    longitude    DOUBLE PRECISION CHECK (longitude BETWEEN -180 AND 180),
    elevation_m  DOUBLE PRECISION,
    timezone     TEXT NOT NULL,     -- IANA name from coordinates (timezones.py)
    roof         BOOLEAN NOT NULL,
    turf         BOOLEAN
);

CREATE TABLE IF NOT EXISTS game (
    game_id          TEXT PRIMARY KEY,
    season           INTEGER NOT NULL CHECK (season NOT IN (2020, 2021)),
    kickoff_utc      TIMESTAMPTZ NOT NULL,
    home_team_id     TEXT NOT NULL REFERENCES team (team_id),
    away_team_id     TEXT NOT NULL REFERENCES team (team_id),
    stadium_id       TEXT NOT NULL REFERENCES stadium (stadium_id),
    home_score       INTEGER NOT NULL CHECK (home_score >= 0),
    away_score       INTEGER NOT NULL CHECK (away_score >= 0),
    attendance       INTEGER CHECK (attendance >= 0),
    stadium_imputed  BOOLEAN NOT NULL,  -- stadium filled in by rule (12 games, 2017)
    CHECK (home_team_id <> away_team_id)
);

CREATE TABLE IF NOT EXISTS game_weather (
    game_id           TEXT PRIMARY KEY REFERENCES game (game_id),
    temperature_c     DOUBLE PRECISION NOT NULL,
    humidity_pct      DOUBLE PRECISION NOT NULL CHECK (humidity_pct BETWEEN 0 AND 100),
    apparent_temp_c   DOUBLE PRECISION NOT NULL,
    precipitation_mm  DOUBLE PRECISION NOT NULL CHECK (precipitation_mm >= 0),
    wind_kmh          DOUBLE PRECISION NOT NULL CHECK (wind_kmh >= 0)
);

-- Supabase exposes tables in the public schema through its web API. Row Level
-- Security with no policies blocks that route. The login used by the scripts
-- owns the tables, so it is not affected.
ALTER TABLE team ENABLE ROW LEVEL SECURITY;
ALTER TABLE stadium ENABLE ROW LEVEL SECURITY;
ALTER TABLE game ENABLE ROW LEVEL SECURITY;
ALTER TABLE game_weather ENABLE ROW LEVEL SECURITY;
