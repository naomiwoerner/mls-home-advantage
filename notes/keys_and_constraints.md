# Keys and constraints

Database rules defined in `sql/schema.sql`. The database rejects any row that breaks them.

## Primary keys

| Table | Column | Meaning |
|---|---|---|
| team | team_id | Each team appears once |
| stadium | stadium_id | Each stadium appears once |
| game | game_id | Each game appears once |
| game_weather | game_id | Each game has at most one weather row |

## Foreign keys

| Table | Column | Refers to | Meaning |
|---|---|---|---|
| game | home_team_id | team (team_id) | The home team must exist |
| game | away_team_id | team (team_id) | The away team must exist |
| game | stadium_id | stadium (stadium_id) | The stadium must exist |
| game_weather | game_id | game (game_id) | Weather must belong to an existing game |

## Check constraints

| Table | Rule | Meaning |
|---|---|---|
| stadium | latitude BETWEEN -90 AND 90 | Valid latitude |
| stadium | longitude BETWEEN -180 AND 180 | Valid longitude |
| game | season NOT IN (2020, 2021) | Excluded seasons cannot be loaded |
| game | home_score >= 0 | No negative home score |
| game | away_score >= 0 | No negative away score |
| game | attendance >= 0 | No negative attendance |
| game | home_team_id <> away_team_id | A team cannot play itself |
| game_weather | humidity_pct BETWEEN 0 AND 100 | Valid humidity percentage |
| game_weather | precipitation_mm >= 0 | No negative precipitation |
| game_weather | wind_kmh >= 0 | No negative wind speed |

## NOT NULL constraints

Primary key columns are also required automatically.

| Table | Required columns |
|---|---|
| team | team_name |
| stadium | name, timezone, roof |
| game | season, kickoff_utc, home_team_id, away_team_id, stadium_id, home_score, away_score, stadium_imputed |
| game_weather | temperature_c, humidity_pct, apparent_temp_c, precipitation_mm, wind_kmh |

## Columns that may be empty

| Table | Columns | Note |
|---|---|---|
| stadium | city, latitude, longitude, elevation_m, turf | Currently filled for all 47 stadiums; `04_transform.py` also checks coordinates and elevation before loading |
| game | attendance | NULL when not recorded: 53 games with recorded values below 1,000 (52 zeros, one value of 16) |

## Indexes

Every primary key has an index automatically (`team_pkey`, `stadium_pkey`, `game_pkey`, `game_weather_pkey`). PostgreSQL does not index foreign keys on its own. Step 6 adds two indexes in `sql/indexes.sql`, which `run_pipeline.py` runs after every load (a `--reset` drops them together with the tables).

| Index | Columns | Serves |
|---|---|---|
| game_season_idx | game (season) | Season filters in the app and in the views when a season filter is pushed into them |
| game_home_team_season_idx | game (home_team_id, season, stadium_id) | `team_home_base` (groups by these columns) and one team's home games in a season |

Tested on Supabase (in a transaction that was rolled back) and left out: `game (away_team_id, season)`, because only `s6_rest_days` used it and it made that query slower (297 → 359 ms), and `game (stadium_id)`, because no test query used it. Measurements: `notes/explain_report.txt` (from `scripts/explain_step6.py`) and `notes/research_notes.md` ("Query performance (Step 6)").

## Views

Defined in `sql/views.sql` and recreated by `05_load.py` after every load. A view stores no data; it is recalculated from `game` each time it is queried, so it cannot drift from the loaded games.

| View | Columns | Meaning |
|---|---|---|
| team_home_base | team_id, season, base_stadium_id, games_at_base, home_games | One row per team and season (185 rows). The base is the stadium where the team played the most regular-season home games that season (ties go to the lower stadium_id; none occur). `home_games` is the team's total home games that season (sum 3,145). Starting point of the away team's trip. |
| game_conditions | game_id, season, kickoff_utc, kickoff_local, home_team_id, away_team_id, stadium_id, away_base_stadium_id, home_at_base, travel_km, tz_shift_h, time_zones_crossed, travel_direction, altitude_diff_m, outdoor | One row per game (3,145 rows): away trip origin (away team's home base), travel_km, tz_shift_h, time_zones_crossed, travel_direction, altitude_diff_m, outdoor, home_at_base, kickoff_local. Derived from game, stadium and team_home_base; not stored. |
| game_analysis | all game_conditions columns, home_score, away_score, goal_diff, home_points, result, temperature_c, humidity_pct, precipitation_mm, wind_kmh | One row per game (3,145 rows): conditions plus result, points and kickoff weather. Derived from game_conditions, game and game_weather; not stored. Used by the analysis queries and later the app. |

All three views are created with `security_invoker = true`, so they use the caller's rights and Row Level Security on the underlying tables also applies to them.

## Row Level Security

Row Level Security is enabled on all four tables. It is an access rule rather than a data constraint: with no policies, it blocks access through Supabase's web API. The login used by the scripts owns the tables, so it is not affected.

## Read-only login (Step 7)

`sql/readonly_access.sql` creates the role `mls_readonly`, used by the app and offered to the instructor. `run_pipeline.py` reruns the file after every load, because `05_load.py --reset` drops the tables and with them their grants and policies (the role and its password stay).

| Rule | Effect |
|---|---|
| GRANT USAGE ON SCHEMA public; GRANT SELECT on the 4 tables and 3 views | Can read; no INSERT, UPDATE, DELETE, TRUNCATE, CREATE |
| Policy `mls_readonly_select` (FOR SELECT, USING true) on each table | Row Level Security lets this role read every row. Without it the role would see 0 rows, in the tables and in the views (`security_invoker = true`). `anon` and `authenticated` stay blocked |
| `default_transaction_read_only = on` | Every session is read-only, so even a wrong GRANT could not write |
| `statement_timeout = 30s`, `idle_in_transaction_session_timeout = 60s` | A runaway query or forgotten transaction ends on its own |

The password is set once by hand in the Supabase SQL Editor and is kept only in `.env`. `scripts/check_readonly.py` tests the login: all 7 relations return their full row counts and 8 kinds of write are refused (report `notes/readonly_check.txt`).
