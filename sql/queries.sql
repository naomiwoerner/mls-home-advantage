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


-- ===========================================================================
-- Step 6: advanced SQL (CTEs and window functions).
-- Each query starts with a "-- name:" line, so 06_run_queries.py runs it and
-- scripts/inspect_step6.py can check it against Python.
-- League reference (all 3,145 games): home PPG 1.72, away PPG 1.03,
-- home-road gap 0.68, home win 49.0%.
-- ===========================================================================


-- name: s6_season_trend
-- Home advantage per season, with the change from the previous season in the
-- data (LAG) and a 3-season moving average (window frame of 3 rows).
-- The moving average is weighted by games: it sums points and games over the
-- frame and divides, instead of averaging three averages.
-- 2020 and 2021 are not in the data, so the row for 2022 compares with 2019.
WITH per_season AS (
    SELECT season,
           COUNT(*)                                            AS games,
           SUM(home_points)                                    AS home_pts,
           SUM(CASE home_points WHEN 0 THEN 3 WHEN 1 THEN 1 ELSE 0 END) AS away_pts,
           AVG((result = 'home win')::int)                     AS home_win_share,
           AVG(goal_diff)                                      AS goal_diff
    FROM game_analysis
    GROUP BY season
)
SELECT season,
       games,
       ROUND(100.0 * home_win_share, 1)                                   AS home_win_pct,
       ROUND(home_pts::numeric / games, 2)                                AS home_ppg,
       ROUND((home_pts - away_pts)::numeric / games, 2)                   AS home_road_gap,
       ROUND(goal_diff, 2)                                                AS goal_diff,
       ROUND(home_pts::numeric / games
             - LAG(home_pts::numeric / games) OVER w, 2)                  AS home_ppg_change,
       ROUND(SUM(home_pts) OVER (w ROWS BETWEEN 2 PRECEDING AND CURRENT ROW)::numeric
           / SUM(games)    OVER (w ROWS BETWEEN 2 PRECEDING AND CURRENT ROW), 2)
                                                                          AS home_ppg_3season_avg
FROM per_season
WINDOW w AS (ORDER BY season)
ORDER BY season;


-- name: s6_team_gap_by_season
-- Is a team's home-road gap stable from season to season? Step 4 (q2_altitude_teams)
-- ranked teams over all seasons together; here each team is ranked within each
-- season (RANK ... PARTITION BY season), then the ranks are summarised per team.
-- A team that is near the top in most seasons has a consistent home edge; one
-- that is there in a single season was probably a one-off.
-- Single team-seasons have only about 17 home and 17 away games, so one
-- season's rank is noisy. Teams with fewer than 3 seasons are listed last.
WITH team_games AS (
    SELECT season, home_team_id AS team_id, home_points AS points, 'home' AS venue
    FROM game_analysis
    UNION ALL
    SELECT season, away_team_id, CASE home_points WHEN 0 THEN 3 WHEN 1 THEN 1 ELSE 0 END, 'away'
    FROM game_analysis
),
team_season AS (
    SELECT team_id,
           season,
           -- rounded so that teams with the same gap really tie in RANK
           -- (unrounded averages can differ in the 20th decimal)
           ROUND(AVG(points) FILTER (WHERE venue = 'home')
               - AVG(points) FILTER (WHERE venue = 'away'), 6)             AS gap
    FROM team_games
    GROUP BY team_id, season
),
ranked AS (
    SELECT *,
           RANK() OVER (PARTITION BY season ORDER BY gap DESC)             AS season_rank
    FROM team_season
)
SELECT t.team_name,
       COUNT(*)                                                            AS seasons,
       ROUND(AVG(r.gap), 2)                                                AS avg_season_gap,
       ROUND(AVG(r.season_rank), 1)                                        AS avg_rank,
       COUNT(*) FILTER (WHERE r.season_rank <= 5)                          AS top5_seasons,
       COUNT(*) FILTER (WHERE r.gap > 0)                                   AS seasons_gap_positive,
       MIN(r.season_rank)                                                  AS best_rank,
       MAX(r.season_rank)                                                  AS worst_rank
FROM ranked r
JOIN team t ON t.team_id = r.team_id
GROUP BY t.team_name
ORDER BY (COUNT(*) < 3), AVG(r.season_rank), t.team_name;


-- name: s6_rest_days
-- Rest before each game: time since the team's previous regular-season game
-- in the same season (LAG over each team's own schedule). Step 4 listed rest
-- as not controlled; this query adds it as a descriptive check.
-- Rest is measured in hours / 24 from kickoff to kickoff. Each team's first
-- game of a season has no previous game and is left out (games with no rest
-- value for either team). Only MLS regular-season games are in the data, so a
-- team that also played a cup, CONCACAF or Leagues Cup game in between had
-- less rest than shown here.
-- Groups: rest advantage = home rest minus away rest, in days.
WITH team_games AS (
    SELECT game_id, season, kickoff_utc, home_team_id AS team_id, 'home' AS venue FROM game
    UNION ALL
    SELECT game_id, season, kickoff_utc, away_team_id, 'away' FROM game
),
rest AS (
    SELECT game_id,
           venue,
           EXTRACT(EPOCH FROM kickoff_utc
                   - LAG(kickoff_utc) OVER (PARTITION BY team_id, season
                                            ORDER BY kickoff_utc)) / 86400.0 AS rest_days
    FROM team_games
),
per_game AS (
    SELECT ga.game_id,
           ga.home_points,
           ga.goal_diff,
           ga.result,
           MAX(r.rest_days) FILTER (WHERE r.venue = 'home')               AS home_rest,
           MAX(r.rest_days) FILTER (WHERE r.venue = 'away')               AS away_rest
    FROM game_analysis ga
    JOIN rest r ON r.game_id = ga.game_id
    GROUP BY ga.game_id, ga.home_points, ga.goal_diff, ga.result
)
SELECT CASE WHEN home_rest - away_rest >= 2  THEN '1: home rested 2+ days longer'
            WHEN home_rest - away_rest > -2  THEN '2: within 2 days'
            ELSE                                  '3: away rested 2+ days longer' END AS rest_advantage,
       COUNT(*)                                                           AS games,
       ROUND(AVG(home_rest)::numeric, 1)                                  AS avg_home_rest,
       ROUND(AVG(away_rest)::numeric, 1)                                  AS avg_away_rest,
       ROUND(100.0 * AVG((result = 'home win')::int), 1)                  AS home_win_pct,
       ROUND(AVG(home_points), 2)                                         AS home_ppg,
       ROUND((1.96 * STDDEV_SAMP(home_points) / SQRT(COUNT(*)))::numeric, 2) AS ppg_ci95,
       ROUND(AVG(goal_diff), 2)                                           AS goal_diff
FROM per_game
WHERE home_rest IS NOT NULL AND away_rest IS NOT NULL
GROUP BY 1
ORDER BY 1;
