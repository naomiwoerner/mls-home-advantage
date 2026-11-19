-- views.sql - Derived tables, recreated by the pipeline after each load.
-- Run after schema.sql and the data load. Safe to rerun.
-- 05_load.py runs this file after loading, so a full rebuild recreates all views.

-- Drop in dependency order: game_analysis uses game_conditions, which uses
-- team_home_base.
DROP VIEW IF EXISTS game_analysis;
DROP VIEW IF EXISTS game_conditions;
DROP VIEW IF EXISTS team_home_base;

-- ---------------------------------------------------------------------------
-- team_home_base: each team's home base per season
-- Rule: the stadium where the team played the most regular-season home games
-- that season. Ties (none in the current data) go to the lower stadium_id so
-- the result is always the same.
-- Used by game_conditions: away travel is measured from the away team's home
-- base to the stadium where the game was actually played.
-- ---------------------------------------------------------------------------
CREATE VIEW team_home_base WITH (security_invoker = true) AS
WITH counts AS (
    SELECT home_team_id AS team_id,
           season,
           stadium_id,
           COUNT(*) AS games_at_stadium,
           SUM(COUNT(*)) OVER (PARTITION BY home_team_id, season) AS home_games
    FROM game
    GROUP BY home_team_id, season, stadium_id
),
ranked AS (
    SELECT *,
           ROW_NUMBER() OVER (PARTITION BY team_id, season
                              ORDER BY games_at_stadium DESC, stadium_id) AS rn
    FROM counts
)
SELECT team_id,
       season,
       stadium_id                AS base_stadium_id,
       games_at_stadium::int     AS games_at_base,
       home_games::int           AS home_games
FROM ranked
WHERE rn = 1;

-- ---------------------------------------------------------------------------
-- game_conditions: conditions the away team faces, one row per game
--
--   away_base_stadium_id  away team's home base that season (trip origin)
--   home_at_base          true when the home team played at its own base
--                         (false for the 66 alternate-venue games)
--   travel_km             great-circle (haversine) distance, away base ->
--                         game stadium, earth radius 6,371 km
--   tz_shift_h            UTC offset of the game stadium minus UTC offset of
--                         the away base, both at kickoff (so daylight saving
--                         time is applied). Positive = the away team's body
--                         clock is behind local time (it travelled east).
--   time_zones_crossed    absolute value of tz_shift_h (0-3)
--   travel_direction      'eastward', 'westward' or 'none', from tz_shift_h
--                         (a trip with no time-zone change is 'none' even if
--                         it goes east, for example Chicago -> Columbus)
--   altitude_diff_m       game stadium elevation minus away base elevation
--                         (positive = the away team plays higher than home)
--   outdoor               true when the stadium has no roof (weather analysis)
--
-- Kickoff type: the LATERAL "k" below turns kickoff_utc into a TIMESTAMPTZ.
-- Check once in the SQL Editor:  SELECT pg_typeof(kickoff_utc) FROM game LIMIT 1;
--   timestamp with time zone     -> keep  g.kickoff_utc
--   timestamp without time zone  -> use   g.kickoff_utc AT TIME ZONE 'UTC'
-- (With the wrong line east and west swap; inspect_conditions.py catches it.)
-- For a TIMESTAMPTZ, "kick AT TIME ZONE tz" is the local wall-clock time in
-- that zone, so the difference of two local times is the difference of the
-- two UTC offsets at that moment.
-- ---------------------------------------------------------------------------
CREATE VIEW game_conditions WITH (security_invoker = true) AS
SELECT g.game_id,
       g.season,
       g.kickoff_utc,
       (k.kick AT TIME ZONE s.timezone)                            AS kickoff_local,
       g.home_team_id,
       g.away_team_id,
       g.stadium_id,
       ab.base_stadium_id                                          AS away_base_stadium_id,
       (g.stadium_id = hb.base_stadium_id)                         AS home_at_base,
       ROUND((2 * 6371 * ASIN(SQRT(LEAST(1.0,
               POWER(SIN(RADIANS(s.latitude - a.latitude) / 2), 2)
             + COS(RADIANS(a.latitude)) * COS(RADIANS(s.latitude))
             * POWER(SIN(RADIANS(s.longitude - a.longitude) / 2), 2)))))::numeric, 1)
                                                                   AS travel_km,
       tz.tz_shift_h,
       ABS(tz.tz_shift_h)                                          AS time_zones_crossed,
       CASE WHEN tz.tz_shift_h > 0 THEN 'eastward'
            WHEN tz.tz_shift_h < 0 THEN 'westward'
            ELSE 'none' END                                        AS travel_direction,
       ROUND(s.elevation_m - a.elevation_m)::int                   AS altitude_diff_m,
       NOT s.roof                                                  AS outdoor
FROM game g
JOIN stadium s         ON s.stadium_id = g.stadium_id
JOIN team_home_base hb ON hb.team_id = g.home_team_id AND hb.season = g.season
JOIN team_home_base ab ON ab.team_id = g.away_team_id AND ab.season = g.season
JOIN stadium a         ON a.stadium_id = ab.base_stadium_id
CROSS JOIN LATERAL (
    SELECT g.kickoff_utc AS kick              -- see "Kickoff type" above
) k
CROSS JOIN LATERAL (
    SELECT (EXTRACT(EPOCH FROM (k.kick AT TIME ZONE s.timezone)
                             - (k.kick AT TIME ZONE a.timezone)) / 3600)::int
           AS tz_shift_h
) tz;

-- ---------------------------------------------------------------------------
-- game_analysis: one row per game with result, points and kickoff weather
-- (Step 4). Joins game_conditions to the scores and to game_weather, so each
-- analysis query in queries.sql is a plain GROUP BY over one view. The app
-- (Step 7) can read the same view.
--   home_points   3 win / 1 draw / 0 loss, from the home team's view
--   goal_diff     home_score - away_score
--   result        'home win', 'draw' or 'away win'
-- Weather columns are at the kickoff hour. Use them with WHERE outdoor only.
-- ---------------------------------------------------------------------------
CREATE VIEW game_analysis WITH (security_invoker = true) AS
SELECT c.*,
       g.home_score,
       g.away_score,
       g.home_score - g.away_score                       AS goal_diff,
       CASE WHEN g.home_score > g.away_score THEN 3
            WHEN g.home_score = g.away_score THEN 1
            ELSE 0 END                                   AS home_points,
       CASE WHEN g.home_score > g.away_score THEN 'home win'
            WHEN g.home_score = g.away_score THEN 'draw'
            ELSE 'away win' END                          AS result,
       w.temperature_c,
       w.humidity_pct,
       w.precipitation_mm,
       w.wind_kmh
FROM game_conditions c
JOIN game g         ON g.game_id = c.game_id
JOIN game_weather w ON w.game_id = c.game_id;
