-- queries.sql - First working queries for Milestone 1.
-- Sample: regular-season games 2017-2025, without the 2020 and 2021 seasons.
;
-- 1. Home advantage by season.
-- Check against home_advantage_summary.py: 55.6% home wins in 2017.
SELECT season,
       count(*) AS games,
       round(100.0 * avg((home_score > away_score)::int), 1) AS home_win_pct,
       round(avg(CASE WHEN home_score > away_score THEN 3
                      WHEN home_score = away_score THEN 1 ELSE 0 END), 2) AS home_ppg,
       round(avg(home_score - away_score), 2) AS home_goal_diff
FROM game
GROUP BY season
ORDER BY season;

-- 2. Home advantage overall.
-- Check against home_advantage_summary.py: 3,145 games, 49.0% home wins.
SELECT count(*) AS games,
       round(100.0 * avg((home_score > away_score)::int), 1) AS home_win_pct,
       round(100.0 * avg((home_score = away_score)::int), 1) AS draw_pct,
       round(100.0 * avg((home_score < away_score)::int), 1) AS away_win_pct
FROM game;

-- 3. One team's home games in one season, joining team and stadium.
-- game_date is the local date at the stadium (kickoff_utc is timestamptz, so
-- AT TIME ZONE gives local time. An evening kickoff can be the next day in UTC).
SELECT (g.kickoff_utc AT TIME ZONE s.timezone)::date AS game_date,
       away.team_name AS opponent,
       s.name AS stadium,
       g.home_score,
       g.away_score
FROM game g
JOIN team home ON home.team_id = g.home_team_id
JOIN team away ON away.team_id = g.away_team_id
JOIN stadium s ON s.stadium_id = g.stadium_id
WHERE home.team_name = 'Atlanta United FC'
  AND g.season = 2024
ORDER BY g.kickoff_utc;

-- 4. Games joined with kickoff weather. Should show 3,145 games and no missing weather.
SELECT count(*) AS games,
       count(w.game_id) AS games_with_weather,
       round(avg(w.temperature_c)::numeric, 1) AS avg_temp_c,
       round(avg(w.wind_kmh)::numeric, 1) AS avg_wind_kmh
FROM game g
LEFT JOIN game_weather w ON w.game_id = g.game_id;


-- ===========================================================================
-- Step 4: analysis queries for Q1 (travel, time zones) and Q2 (altitude,
-- weather). All read the view game_analysis (sql/views.sql).
--
-- Every query returns the same measures per group:
--   games          number of games in the group (groups are kept at 100+)
--   home_win_pct, draw_pct, away_win_pct   result shares in %
--   home_ppg       home points per game (3 win, 1 draw, 0 loss)
--   ppg_ci95       +/- half-width of an approximate 95% confidence interval
--                  for home_ppg (1.96 * standard deviation / sqrt(games)).
--                  Two groups whose intervals overlap a lot are not clearly
--                  different.
--   goal_diff      average home goals minus away goals
-- League reference (all 3,145 games): home_ppg 1.72, home win 49.0%,
-- goal_diff +0.52.
--
-- Each query starts with a "-- name:" line. scripts/inspect_findings.py
-- uses these names to run the queries and compare them with Python.
-- ===========================================================================


-- name: q1_distance
-- Q1a. Home results by away travel distance (away team's home base to the
-- game stadium, great-circle km). Bands from the Step 4 plan.
SELECT CASE WHEN travel_km < 500  THEN '1: <500 km'
            WHEN travel_km < 1500 THEN '2: 500-1,500 km'
            WHEN travel_km < 3000 THEN '3: 1,500-3,000 km'
            ELSE                       '4: >3,000 km' END            AS distance_band,
       COUNT(*)                                                       AS games,
       ROUND(100.0 * AVG((result = 'home win')::int), 1)              AS home_win_pct,
       ROUND(100.0 * AVG((result = 'draw')::int), 1)                  AS draw_pct,
       ROUND(100.0 * AVG((result = 'away win')::int), 1)              AS away_win_pct,
       ROUND(AVG(home_points), 2)                                     AS home_ppg,
       ROUND((1.96 * STDDEV_SAMP(home_points) / SQRT(COUNT(*)))::numeric, 2)     AS ppg_ci95,
       ROUND(AVG(goal_diff), 2)                                       AS goal_diff
FROM game_analysis
GROUP BY 1
ORDER BY 1;


-- name: q1_time_zones
-- Q1b. Home results by number of time zones the away team crossed (0-3),
-- measured at kickoff, so daylight saving time is applied.
SELECT time_zones_crossed,
       COUNT(*)                                                       AS games,
       ROUND(100.0 * AVG((result = 'home win')::int), 1)              AS home_win_pct,
       ROUND(100.0 * AVG((result = 'draw')::int), 1)                  AS draw_pct,
       ROUND(100.0 * AVG((result = 'away win')::int), 1)              AS away_win_pct,
       ROUND(AVG(home_points), 2)                                     AS home_ppg,
       ROUND((1.96 * STDDEV_SAMP(home_points) / SQRT(COUNT(*)))::numeric, 2)     AS ppg_ci95,
       ROUND(AVG(goal_diff), 2)                                       AS goal_diff
FROM game_analysis
GROUP BY 1
ORDER BY 1;


-- name: q1_direction
-- Q1c. Eastward vs westward travel, split by time zones crossed. Eastward =
-- local clock ahead of the away team's body clock. 'none' = same time zone.
-- Smallest group: 3 zones westward, 157 games.
SELECT time_zones_crossed,
       travel_direction,
       COUNT(*)                                                       AS games,
       ROUND(100.0 * AVG((result = 'home win')::int), 1)              AS home_win_pct,
       ROUND(AVG(home_points), 2)                                     AS home_ppg,
       ROUND((1.96 * STDDEV_SAMP(home_points) / SQRT(COUNT(*)))::numeric, 2)     AS ppg_ci95,
       ROUND(AVG(goal_diff), 2)                                       AS goal_diff
FROM game_analysis
GROUP BY ROLLUP (travel_direction, time_zones_crossed)
HAVING travel_direction IS NOT NULL
ORDER BY travel_direction, time_zones_crossed NULLS LAST;
-- Rows with time_zones_crossed NULL are the total for that direction
-- (eastward all, westward all, none).


-- name: q2_altitude
-- Q2a. Home results by altitude difference (game stadium minus away team's
-- home base). Only Colorado (1,586 m) and Real Salt Lake (1,350 m) host above
-- 400 m, so every game with a difference above +1,000 m is a lower-altitude
-- team visiting one of them (split by host), and every game below -1,000 m is
-- Colorado or Real Salt Lake playing away. Games between the two (difference
-- about 236 m) fall in the middle group.
SELECT CASE WHEN ga.altitude_diff_m < -1000 THEN '1: < -1,000 m (Colorado or RSL away)'
            WHEN ga.altitude_diff_m <= 1000 THEN '2: -1,000 to +1,000 m'
            WHEN t.team_name = 'Real Salt Lake' THEN '3: > +1,000 m, at Real Salt Lake'
            ELSE                                     '4: > +1,000 m, at Colorado' END AS altitude_group,
       COUNT(*)                                                       AS games,
       ROUND(100.0 * AVG((ga.result = 'home win')::int), 1)           AS home_win_pct,
       ROUND(100.0 * AVG((ga.result = 'draw')::int), 1)               AS draw_pct,
       ROUND(100.0 * AVG((ga.result = 'away win')::int), 1)           AS away_win_pct,
       ROUND(AVG(ga.home_points), 2)                                  AS home_ppg,
       ROUND((1.96 * STDDEV_SAMP(ga.home_points) / SQRT(COUNT(*)))::numeric, 2) AS ppg_ci95,
       ROUND(AVG(ga.goal_diff), 2)                                    AS goal_diff
FROM game_analysis ga
JOIN team t ON t.team_id = ga.home_team_id
GROUP BY 1
ORDER BY 1;


-- name: q2_altitude_teams
-- Q2b. Home-road gap per team, all 30 teams ranked. Q2a mixes altitude with
-- team strength (a weak Colorado side lowers the home PPG of its hosts and
-- of its own home games). Comparing each team's home PPG with its own away
-- PPG takes most of team strength out: if altitude helps the home side,
-- Colorado and Real Salt Lake should have unusually large gaps.
-- Teams that joined later (Charlotte, St. Louis, San Diego, ...) have fewer
-- games, so their gaps are less reliable.
WITH team_games AS (
    SELECT home_team_id AS team_id, 'home' AS venue, home_points AS points
    FROM game_analysis
    UNION ALL
    SELECT away_team_id, 'away',
           CASE home_points WHEN 0 THEN 3 WHEN 1 THEN 1 ELSE 0 END
    FROM game_analysis
),
per_team AS (
    SELECT team_id,
           COUNT(*) FILTER (WHERE venue = 'home')                      AS home_games,
           AVG(points) FILTER (WHERE venue = 'home')                   AS home_ppg,
           AVG(points) FILTER (WHERE venue = 'away')                   AS away_ppg
    FROM team_games
    GROUP BY team_id
)
SELECT RANK() OVER (ORDER BY home_ppg - away_ppg DESC)                 AS gap_rank,
       t.team_name,
       p.home_games,
       ROUND(p.home_ppg, 2)                                            AS home_ppg,
       ROUND(p.away_ppg, 2)                                            AS away_ppg,
       ROUND(p.home_ppg - p.away_ppg, 2)                               AS home_road_gap
FROM per_team p
JOIN team t ON t.team_id = p.team_id
ORDER BY gap_rank, t.team_name;


-- name: q2_temperature
-- Q2c. Outdoor games only (roofed stadiums excluded). Temperature at the
-- kickoff hour in 5 degree bands; the open-ended bands collect the few
-- extreme games (30 below 0 C, 21 at 35 C or above) so they do not dominate.
SELECT CASE WHEN temperature_c < 5  THEN '1: < 5 C'
            WHEN temperature_c < 10 THEN '2: 5-10 C'
            WHEN temperature_c < 15 THEN '3: 10-15 C'
            WHEN temperature_c < 20 THEN '4: 15-20 C'
            WHEN temperature_c < 25 THEN '5: 20-25 C'
            WHEN temperature_c < 30 THEN '6: 25-30 C'
            ELSE                         '7: 30 C and above' END     AS temperature_band,
       COUNT(*)                                                       AS games,
       ROUND(100.0 * AVG((result = 'home win')::int), 1)              AS home_win_pct,
       ROUND(100.0 * AVG((result = 'draw')::int), 1)                  AS draw_pct,
       ROUND(AVG(home_points), 2)                                     AS home_ppg,
       ROUND((1.96 * STDDEV_SAMP(home_points) / SQRT(COUNT(*)))::numeric, 2)     AS ppg_ci95,
       ROUND(AVG(goal_diff), 2)                                       AS goal_diff
FROM game_analysis
WHERE outdoor
GROUP BY 1
ORDER BY 1;


-- name: q2_rain
-- Q2d. Outdoor games only. Precipitation in the kickoff hour (ERA5, mm/h).
-- Heavier bands are merged: only 42 games had 2.5 mm/h or more.
SELECT CASE WHEN precipitation_mm = 0 THEN '1: dry (0 mm/h)'
            WHEN precipitation_mm < 1 THEN '2: light (0.1-0.9 mm/h)'
            ELSE                           '3: rain (1 mm/h and more)' END AS rain_band,
       COUNT(*)                                                       AS games,
       ROUND(100.0 * AVG((result = 'home win')::int), 1)              AS home_win_pct,
       ROUND(100.0 * AVG((result = 'draw')::int), 1)                  AS draw_pct,
       ROUND(AVG(home_points), 2)                                     AS home_ppg,
       ROUND((1.96 * STDDEV_SAMP(home_points) / SQRT(COUNT(*)))::numeric, 2)     AS ppg_ci95,
       ROUND(AVG(goal_diff), 2)                                       AS goal_diff
FROM game_analysis
WHERE outdoor
GROUP BY 1
ORDER BY 1;


-- name: q2_wind
-- Q2e. Outdoor games only. Wind speed at 10 m in the kickoff hour (km/h).
-- 25 km/h and above merged (127 games).
SELECT CASE WHEN wind_kmh < 10 THEN '1: < 10 km/h'
            WHEN wind_kmh < 20 THEN '2: 10-20 km/h'
            WHEN wind_kmh < 25 THEN '3: 20-25 km/h'
            ELSE                    '4: 25 km/h and above' END       AS wind_band,
       COUNT(*)                                                       AS games,
       ROUND(100.0 * AVG((result = 'home win')::int), 1)              AS home_win_pct,
       ROUND(100.0 * AVG((result = 'draw')::int), 1)                  AS draw_pct,
       ROUND(AVG(home_points), 2)                                     AS home_ppg,
       ROUND((1.96 * STDDEV_SAMP(home_points) / SQRT(COUNT(*)))::numeric, 2)     AS ppg_ci95,
       ROUND(AVG(goal_diff), 2)                                       AS goal_diff
FROM game_analysis
WHERE outdoor
GROUP BY 1
ORDER BY 1;
