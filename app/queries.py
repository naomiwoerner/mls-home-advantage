"""
queries.py - The SQL the app sends to the database.

Every analysis query reads the view game_analysis (sql/views.sql) and takes the
same parameters from the sidebar:
    %(season_from)s, %(season_to)s   season range (2020 and 2021 are not in the data)
    %(team)s                         a team_id, or NULL for all teams. In the
                                     overview, travel, altitude and weather
                                     sections it means "games hosted by this team".
The groupings (bands) are the same as in sql/queries.sql (Step 4), so the app
with all seasons and all teams shows the same numbers as the analysis queries.

Shared measures per group:
    games, home_win_pct, draw_pct, away_win_pct,
    home_ppg (3 win / 1 draw / 0 loss), ppg_ci95 (+/- half-width of an
    approximate 95% interval for home_ppg), goal_diff (home minus away goals).
    ppg_exact and ci_exact are the same two values unrounded. The app shows the
    rounded ones and uses the unrounded ones only to decide whether an interval
    lies above or below the average (app/insights.py), so rounding cannot flip
    a borderline group.
"""
from insights import MIN_GAMES   # fixed constant (30), not user input

# Games that pass the sidebar filters. Used as the first CTE of each query.
FILTERED = """
filtered AS (
    SELECT *
    FROM game_analysis
    WHERE season BETWEEN %(season_from)s AND %(season_to)s
      AND (%(team)s::text IS NULL OR home_team_id = %(team)s::text)
)"""

MEASURES = """
       COUNT(*)                                                        AS games,
       ROUND(100.0 * AVG((result = 'home win')::int), 1)               AS home_win_pct,
       ROUND(100.0 * AVG((result = 'draw')::int), 1)                   AS draw_pct,
       ROUND(100.0 * AVG((result = 'away win')::int), 1)               AS away_win_pct,
       ROUND(AVG(home_points), 2)                                      AS home_ppg,
       ROUND(COALESCE(1.96 * STDDEV_SAMP(home_points) / SQRT(COUNT(*)), 0)::numeric, 2) AS ppg_ci95,
       ROUND(AVG(goal_diff), 2)                                        AS goal_diff,
       AVG(home_points)::float8                                        AS ppg_exact,
       COALESCE(1.96 * STDDEV_SAMP(home_points) / SQRT(COUNT(*)), 0)::float8 AS ci_exact"""

# --------------------------------------------------------------- lookups
SEASONS = "SELECT DISTINCT season FROM game ORDER BY season"

TEAMS = """
SELECT team_id, team_name
FROM team
ORDER BY team_name"""

# Seasons in which the host team (%(team)s, required) has home games within the
# selected range, for the selection banner and the scope lines (Austin FC with
# 2017-2025 selected: 2022-2025). Reads the game table only.
HOST_SEASONS = """
SELECT MIN(season)  AS first_season,
       MAX(season)  AS last_season,
       COUNT(*)     AS home_games
FROM game
WHERE home_team_id = %(team)s
  AND season BETWEEN %(season_from)s AND %(season_to)s"""

# --------------------------------------------------------------- overview
OVERVIEW_TOTALS = f"""
WITH {FILTERED}
SELECT {MEASURES},
       ROUND(AVG(CASE home_points WHEN 0 THEN 3 WHEN 1 THEN 1 ELSE 0 END), 2) AS away_ppg,
       ROUND(AVG(home_points) - AVG(CASE home_points WHEN 0 THEN 3 WHEN 1 THEN 1 ELSE 0 END), 2)
                                                                       AS home_road_gap,
       -- points per team and game, home and away together (each game gives both)
       ROUND((AVG(home_points) + AVG(CASE home_points WHEN 0 THEN 3 WHEN 1 THEN 1 ELSE 0 END)) / 2, 2)
                                                                       AS team_ppg,
       -- host team and season pairs, for "home games per team and season" (scale note)
       COUNT(DISTINCT home_team_id || '-' || season)                   AS team_seasons
FROM filtered"""

# Per season, with the change from the previous season in the data (LAG),
# like s6_season_trend in sql/queries.sql.
OVERVIEW_BY_SEASON = f"""
WITH {FILTERED},
per_season AS (
    SELECT season,
           {MEASURES.strip()},
           ROUND(AVG(CASE home_points WHEN 0 THEN 3 WHEN 1 THEN 1 ELSE 0 END), 2) AS away_ppg,
           ROUND(AVG(home_points) - AVG(CASE home_points WHEN 0 THEN 3 WHEN 1 THEN 1 ELSE 0 END), 2)
                                                                       AS home_road_gap
    FROM filtered
    GROUP BY season
)
SELECT *,
       ROUND(home_ppg - LAG(home_ppg) OVER (ORDER BY season), 2)       AS home_ppg_change
FROM per_season
ORDER BY season"""

# --------------------------------------------------------------- travel and time zones
TRAVEL_DISTANCE = f"""
WITH {FILTERED}
SELECT CASE WHEN travel_km < 500  THEN '1: <500 km'
            WHEN travel_km < 1500 THEN '2: 500-1,500 km'
            WHEN travel_km < 3000 THEN '3: 1,500-3,000 km'
            ELSE                       '4: >3,000 km' END             AS distance_band,
       {MEASURES.strip()},
       ROUND(AVG(travel_km))                                           AS avg_travel_km
FROM filtered
GROUP BY 1
ORDER BY 1"""

TIME_ZONES = f"""
WITH {FILTERED}
SELECT time_zones_crossed,
       travel_direction,
       {MEASURES.strip()}
FROM filtered
GROUP BY 1, 2
ORDER BY 1, 2"""

# --------------------------------------------------------------- altitude
ALTITUDE = f"""
WITH {FILTERED}
SELECT CASE WHEN f.altitude_diff_m < -1000 THEN '1: < -1,000 m (Colorado or RSL away)'
            WHEN f.altitude_diff_m <= 1000 THEN '2: -1,000 to +1,000 m'
            WHEN t.team_name = 'Real Salt Lake' THEN '3: > +1,000 m, at Real Salt Lake'
            ELSE                                     '4: > +1,000 m, at Colorado' END AS altitude_group,
       {MEASURES.strip()}
FROM filtered f
JOIN team t ON t.team_id = f.home_team_id
GROUP BY 1
ORDER BY 1"""

# Home-road gap per team for the selected seasons (team filter not applied:
# the point is to compare all teams). Like q2_altitude_teams in sql/queries.sql.
# Ranks count only teams with at least MIN_GAMES home games (ranked = true); teams
# with fewer (e.g. San Diego FC, 17 home games in 2025) get no rank and sort last.
# If no team reaches MIN_GAMES (a one-season selection: every team has about 17
# home games), the bar is half the home games of the team with the most, so all
# regular teams are ranked. Same rule as insights.enough_games (map).
TEAM_GAPS = f"""
WITH seasons AS (
    SELECT * FROM game_analysis
    WHERE season BETWEEN %(season_from)s AND %(season_to)s
),
team_games AS (
    SELECT home_team_id AS team_id, 'home' AS venue, home_points AS points FROM seasons
    UNION ALL
    SELECT away_team_id, 'away', CASE home_points WHEN 0 THEN 3 WHEN 1 THEN 1 ELSE 0 END FROM seasons
),
per_team AS (
    SELECT team_id,
           COUNT(*) FILTER (WHERE venue = 'home')      AS home_games,
           COUNT(*) FILTER (WHERE venue = 'away')      AS away_games,
           AVG(points) FILTER (WHERE venue = 'home')   AS home_ppg,
           AVG(points) FILTER (WHERE venue = 'away')   AS away_ppg,
           AVG(points)                                 AS all_ppg
    FROM team_games
    GROUP BY team_id
),
flagged AS (
    SELECT *,
           home_games >= CASE WHEN MAX(home_games) OVER () >= {MIN_GAMES} THEN {MIN_GAMES}
                              ELSE MAX(home_games) OVER () / 2.0 END     AS ranked
    FROM per_team
)
SELECT CASE WHEN p.ranked THEN RANK() OVER (PARTITION BY p.ranked
                                            ORDER BY p.home_ppg - p.away_ppg DESC) END
                                                                 AS gap_rank,
       t.team_id,
       t.team_name,
       p.ranked,
       p.home_games,
       p.home_games + p.away_games                               AS games,
       ROUND(p.home_ppg, 2)                                      AS home_ppg,
       ROUND(p.away_ppg, 2)                                      AS away_ppg,
       ROUND(p.home_ppg - p.away_ppg, 2)                         AS home_road_gap,
       ROUND(p.all_ppg, 2)                                       AS all_ppg,
       CASE WHEN p.ranked THEN RANK() OVER (PARTITION BY p.ranked
                                            ORDER BY p.away_ppg DESC) END AS away_rank,
       ROUND(MAX(s.elevation_m))                                 AS home_elevation_m
FROM flagged p
JOIN team t ON t.team_id = p.team_id
LEFT JOIN team_home_base b ON b.team_id = p.team_id
                          AND b.season BETWEEN %(season_from)s AND %(season_to)s
LEFT JOIN stadium s ON s.stadium_id = b.base_stadium_id
GROUP BY t.team_id, t.team_name, p.ranked, p.home_games, p.away_games, p.home_ppg, p.away_ppg,
         p.all_ppg
ORDER BY p.ranked DESC, p.home_ppg - p.away_ppg DESC, t.team_name"""

# Games with a large altitude difference, by altitude team and side, for the
# altitude answer card. Run with team = NULL: the card always uses all teams.
#   side 'at altitude': the altitude team hosts a visitor from low altitude
#   side 'sea-level host': a low-altitude team hosts the altitude team
# (Colorado vs Real Salt Lake games have a small difference and are not here.)
ALTITUDE_VISITS = f"""
WITH {FILTERED}
SELECT CASE WHEN f.altitude_diff_m > 1000 THEN 'at altitude' ELSE 'sea-level host' END AS side,
       t.team_name                                                     AS altitude_team,
       {MEASURES.strip()}
FROM filtered f
JOIN team t ON t.team_id = CASE WHEN f.altitude_diff_m > 1000 THEN f.home_team_id
                                ELSE f.away_team_id END
WHERE ABS(f.altitude_diff_m) > 1000
GROUP BY 1, 2
ORDER BY 1, 2"""

# --------------------------------------------------------------- weather (outdoor only)
WEATHER_BANDS = {
    "Temperature": """CASE WHEN temperature_c < 5  THEN '1: < 5 °C'
            WHEN temperature_c < 10 THEN '2: 5-10 °C'
            WHEN temperature_c < 15 THEN '3: 10-15 °C'
            WHEN temperature_c < 20 THEN '4: 15-20 °C'
            WHEN temperature_c < 25 THEN '5: 20-25 °C'
            WHEN temperature_c < 30 THEN '6: 25-30 °C'
            ELSE                         '7: 30 °C and above' END""",
    "Rain": """CASE WHEN precipitation_mm = 0 THEN '1: dry (0 mm/h)'
            WHEN precipitation_mm < 1 THEN '2: light (0.1-0.9 mm/h)'
            ELSE                           '3: rain (1 mm/h and more)' END""",
    "Wind": """CASE WHEN wind_kmh < 10 THEN '1: < 10 km/h'
            WHEN wind_kmh < 20 THEN '2: 10-20 km/h'
            WHEN wind_kmh < 25 THEN '3: 20-25 km/h'
            ELSE                    '4: 25 km/h and above' END""",
}


def weather_query(measure):
    """Outdoor games only (roofed stadiums excluded), grouped by one weather band.
    `measure` must be a key of WEATHER_BANDS (fixed SQL, no user text)."""
    band = WEATHER_BANDS[measure]
    return f"""
WITH {FILTERED}
SELECT {band} AS band,
       {MEASURES.strip()}
FROM filtered
WHERE outdoor
GROUP BY 1
ORDER BY 1"""


WEATHER_TOTALS = f"""
WITH {FILTERED}
SELECT COUNT(*) FILTER (WHERE outdoor)                        AS outdoor_games,
       COUNT(*) FILTER (WHERE NOT outdoor)                    AS roofed_games,
       ROUND(AVG(temperature_c) FILTER (WHERE outdoor)::numeric, 1)   AS avg_temp_c,
       ROUND(AVG(wind_kmh) FILTER (WHERE outdoor)::numeric, 1)        AS avg_wind_kmh,
       COUNT(*) FILTER (WHERE outdoor AND precipitation_mm > 0) AS wet_games,
       ROUND(AVG(home_points) FILTER (WHERE outdoor), 2)      AS outdoor_home_ppg,
       (AVG(home_points) FILTER (WHERE outdoor))::float8      AS outdoor_ppg_exact
FROM filtered"""

# --------------------------------------------------------------- map
# One row per stadium and home team for the games that pass the filters.
# gap = home PPG of that team at that stadium minus the same team's away PPG in the
# selected seasons (all its away games, not limited by the host-team filter).
MAP_STADIUMS = f"""
WITH {FILTERED},
away AS (   -- from the game table: scores are enough, the view is not needed here
    SELECT away_team_id AS team_id,
           AVG(CASE WHEN away_score > home_score THEN 3
                    WHEN away_score = home_score THEN 1 ELSE 0 END) AS away_ppg
    FROM game
    WHERE season BETWEEN %(season_from)s AND %(season_to)s
    GROUP BY away_team_id
)
SELECT s.stadium_id,
       s.name                                         AS stadium,
       s.city,
       s.latitude,
       s.longitude,
       t.team_name                                    AS home_team,
       COUNT(*)                                       AS games,
       ROUND(AVG(f.home_points), 2)                   AS home_ppg,
       ROUND(a.away_ppg, 2)                           AS team_away_ppg,
       ROUND(AVG(f.home_points) - a.away_ppg, 2)      AS gap
FROM filtered f
JOIN stadium s ON s.stadium_id = f.stadium_id
JOIN team t    ON t.team_id = f.home_team_id
LEFT JOIN away a ON a.team_id = f.home_team_id
GROUP BY s.stadium_id, s.name, s.city, s.latitude, s.longitude, t.team_name, a.away_ppg
ORDER BY games DESC"""

# Away trips of one team (%(team)s, required) in the selected seasons, one row per
# destination stadium. The arc starts at the team's most recent home base in the
# selection (away_base_stadium_id of its latest away game), so trips
# from an earlier home base do not become separate arcs. avg_km is the actual trip
# length (from the home base of that season); seasons lists the seasons of the trips.
MAP_TRIPS = """
WITH trips AS (
    SELECT ga.stadium_id, ga.season, ga.travel_km, ga.home_points, ga.away_base_stadium_id,
           ga.kickoff_utc
    FROM game_analysis ga
    WHERE ga.away_team_id = %(team)s
      AND ga.season BETWEEN %(season_from)s AND %(season_to)s
),
latest_base AS (
    SELECT away_base_stadium_id AS stadium_id
    FROM trips
    ORDER BY kickoff_utc DESC
    LIMIT 1
)
SELECT o.name                                         AS origin,
       o.latitude                                     AS origin_lat,
       o.longitude                                    AS origin_lon,
       d.name                                         AS destination,
       d.city                                         AS destination_city,
       d.latitude                                     AS dest_lat,
       d.longitude                                    AS dest_lon,
       COUNT(*)                                       AS trips,
       ARRAY_AGG(DISTINCT t.season ORDER BY t.season) AS seasons,
       ROUND(AVG(t.travel_km))                        AS avg_km,
       ROUND(AVG(CASE t.home_points WHEN 0 THEN 3 WHEN 1 THEN 1 ELSE 0 END), 2) AS away_ppg
FROM trips t
JOIN stadium d ON d.stadium_id = t.stadium_id
CROSS JOIN latest_base lb
JOIN stadium o ON o.stadium_id = lb.stadium_id
GROUP BY o.name, o.latitude, o.longitude, d.stadium_id, d.name, d.city, d.latitude, d.longitude
ORDER BY trips DESC, d.name"""

# --------------------------------------------------------------- team explorer
# One team, home and away, per season. Uses %(team)s (required here).
TEAM_BY_SEASON = """
WITH team_games AS (
    SELECT season, 'home' AS venue, home_points AS points, goal_diff
    FROM game_analysis
    WHERE home_team_id = %(team)s AND season BETWEEN %(season_from)s AND %(season_to)s
    UNION ALL
    SELECT season, 'away', CASE home_points WHEN 0 THEN 3 WHEN 1 THEN 1 ELSE 0 END, -goal_diff
    FROM game_analysis
    WHERE away_team_id = %(team)s AND season BETWEEN %(season_from)s AND %(season_to)s
)
SELECT season,
       venue,
       COUNT(*)                     AS games,
       ROUND(AVG(points), 2)        AS ppg,
       ROUND(AVG(goal_diff), 2)     AS goal_diff
FROM team_games
GROUP BY season, venue
ORDER BY season, venue"""

# Every game of the team in the selected seasons. This is the query the Step 6
# indexes were measured for (game_season_idx, game_home_team_season_idx).
TEAM_GAMES = """
SELECT (ga.kickoff_local)::date                                    AS date_local,
       ga.season,
       CASE WHEN ga.home_team_id = %(team)s THEN 'home' ELSE 'away' END AS venue,
       opp.team_name                                               AS opponent,
       s.name                                                      AS stadium,
       CASE WHEN ga.home_team_id = %(team)s
            THEN ga.home_score || '-' || ga.away_score
            ELSE ga.away_score || '-' || ga.home_score END         AS score,
       CASE WHEN ga.result = 'draw' THEN 'D'
            WHEN (ga.result = 'home win') = (ga.home_team_id = %(team)s) THEN 'W'
            ELSE 'L' END                                           AS result,
       ga.travel_km                                                AS away_travel_km,
       ga.time_zones_crossed                                       AS away_time_zones,
       ga.travel_direction                                         AS away_direction,
       ga.altitude_diff_m                                          AS away_altitude_diff_m,
       CASE WHEN ga.outdoor THEN ROUND(ga.temperature_c::numeric, 1) END AS temp_c_outdoor
FROM game_analysis ga
JOIN team opp  ON opp.team_id = CASE WHEN ga.home_team_id = %(team)s
                                     THEN ga.away_team_id ELSE ga.home_team_id END
JOIN stadium s ON s.stadium_id = ga.stadium_id
WHERE ga.season BETWEEN %(season_from)s AND %(season_to)s
  AND (ga.home_team_id = %(team)s OR ga.away_team_id = %(team)s)
ORDER BY ga.kickoff_utc"""
