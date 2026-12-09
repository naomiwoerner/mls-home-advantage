-- indexes.sql - Step 6: indexes that serve the views, the analysis queries
-- and the app's filters. Safe to rerun (IF NOT EXISTS).
-- run_pipeline.py runs this file after 05_load.py, so indexes come back after
-- a --reset (which drops the tables and with them their indexes).
--
-- PostgreSQL already has an index for every primary key (game_pkey, ...).
-- It does not create indexes for foreign keys, and nothing else was indexed
-- before Step 6. Measured effect: scripts/explain_step6.py,
-- report notes/explain_report.txt.

-- Season filter. Every query that filters on season (the app's season filter,
-- and team_home_base when a season filter is pushed into it) can read one
-- season (about 490 rows) instead of all 3,145.
CREATE INDEX IF NOT EXISTS game_season_idx
    ON game (season);

-- One team's home games in a season. Matches team_home_base, which groups by
-- (home_team_id, season, stadium_id), and the app's team filter on home games.
CREATE INDEX IF NOT EXISTS game_home_team_season_idx
    ON game (home_team_id, season, stadium_id);

-- Tested on Supabase (rolled back) and left out:
--   (away_team_id, season)  only s6_rest_days used it, and it made that query
--                           slower (297 -> 359 ms, more pages read)
--   (stadium_id)            no test query used it
-- An index that does not help still has to be updated on every load.

ANALYZE game;
