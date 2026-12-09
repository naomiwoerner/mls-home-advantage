# Research notes

## Possible extension / future research
- Why has home advantage in MLS declined since 2017, and do changes in
  travel, scheduling or venues explain it?
- Evidence: home win rate 55.6% (2017) -> 43.7% (2025); home goal
  difference +0.78 -> +0.28 (scripts/home_advantage_summary.py, 2026-10-28)
- Note: 2020 and 2021 are not in the data, so the trend has a gap

## Decisions
- Playoff games excluded (playoff hosts are usually the stronger team)
- 2020 and 2021 seasons removed completely (COVID: Orlando bubble, no fans,
  relocations); agreed with professor, 2026-11-05. Leaves 3,145 games
- 12 games from 2017 without stadium_id: assigned home team's usual stadium, flagged
- 4 stadiums without coordinates or roof status: filled in data/manual/
  (coordinates from GeoHack/Wikipedia; all 4 open-air, sources in the file)
- Roofed stadiums (233 games): excluded from weather analysis only
- Weather extremes checked (scripts/inspect_followup.py, 2026-11-10): all plausible,
  none removed. Coldest -16.9 °C was Montréal at roofed Stade Olympique (excluded
  from weather analysis); coldest outdoor -6.9 °C Minnesota, March 2018; hottest
  39.3 °C Houston, August 2023; lowest humidity 5% Salt Lake, June 2025; 21.6 mm/h
  at FC Dallas vs Houston 2024-04-27 matches a reported weather delay. ERA5 values
  are grid estimates, not stadium readings.
- Attendance below 1,000 loaded as NULL (53 games: 52 zeros = not recorded, one
  value of 16). Lowest real attendance is 5,128. Checked in Supabase 2026-11-10.
- Time zones (2026-11-18): each stadium's IANA time zone (e.g. America/Denver) is
  derived from its coordinates with timezonefinder (scripts/timezones.py) and
  stored in stadium.timezone (NOT NULL). 47 stadiums, 6 zones: New_York 21,
  Chicago 11, Los_Angeles 9, Toronto 3, Denver 2, Vancouver 1. IANA names carry the
  daylight saving rules, so local kickoff time is computed in SQL with
  AT TIME ZONE; 1,549 of 3,145 games have a different local date than UTC date.
- Home base (2026-11-18): per team and season, the stadium with the most
  regular-season home games that season (tie -> lower stadium_id; no ties occur).
  Computed by the view team_home_base (sql/views.sql), not stored, so it always
  matches the game table. 185 team-seasons; every away team-season has a base.
- Alternate venues (2026-11-18): 66 of 3,145 games are not at the home team's
  base (64 within 50 km; far ones: NYCFC at Rentschler Field 2017, 150 km;
  Columbus at FirstEnergy Stadium, Cleveland 2025, 204 km). All 66 are kept. Away
  travel is measured from the away team's base to the stadium actually used.
  Step 3 adds a home_at_base flag so results can be checked without these games.
- Atlanta 2017: moved from Bobby Dodd Stadium to Mercedes-Benz Stadium mid-season
  (9 vs 8 home games, 2 km apart). One base per season is used (Bobby Dodd); the 8
  Mercedes-Benz games count as not at base. The 2 km difference does not matter
  for travel distance.
- Analysis bands (Step 4): every group has at least 100 games; open-ended outer
  bands hold the few extreme-weather games. Distance <500 / 500–1,500 /
  1,500–3,000 / >3,000 km; temperature in 5 °C bands from <5 to 30 °C and above;
  rain dry / 0.1–0.9 / 1 mm/h and more; wind <10 / 10–20 / 20–25 / 25 km/h and
  above; altitude difference below −1,000 m, −1,000 to +1,000 m, above +1,000 m
  (split by host: Real Salt Lake or Colorado). A view game_analysis (scores,
  points, result and kickoff weather on top of game_conditions) keeps each query
  a plain GROUP BY.

## Database design: third normal form (3NF)
The model has four tables, each with a single-column primary key: team (team_id),
stadium (stadium_id), game (game_id) and game_weather (game_id). Every column holds
one value (1NF), and because no key has more than one column, no column can depend
on only part of a key (2NF). Every non-key column describes only its own table's key
and nothing else (3NF): team names and stadium details are stored once and reached
from game through foreign keys instead of being repeated in every game row, and
kickoff weather sits in its own table keyed by game_id. Stadium coordinates are unique
per stadium, so city, elevation and time zone depend on the stadium itself, not on
another non-key column. Values that can be calculated (result, points, travel
distance, time zones crossed, altitude difference) are not stored but computed in
queries or the planned view, so they cannot become inconsistent with the base data.
game_weather is one-to-one with game and could be merged into it; it is kept separate
because it comes from a different source (Open-Meteo) and is only used for the
weather analysis.

ER diagram: notes/er_diagram.mmd

## Derived measures
Defined in `sql/views.sql` (Step 3, 2026-11-18). Numbers from `notes/conditions_report.txt`.
- Stored as a SQL view `game_conditions` (default while the professor's answer is
  pending). It always follows the current tables, and nothing extra has to be
  stored or kept in sync. `security_invoker = true`, as for `team_home_base`.
- Trip origin: the away team's home base that season (`team_home_base`). The
  destination is the stadium actually used, so the 66 alternate-venue games keep
  their real distance. `home_at_base` marks them, so results can be rerun without them.
- `travel_km`: haversine great-circle distance, earth radius 6,371 km, rounded to
  0.1 km. This is straight-line distance, not the flight route. Range 16.7 km
  (LA Galaxy and LAFC) to 4,477.8 km (Inter Miami at Vancouver); mean 1,609 km.
- `tz_shift_h`: game stadium UTC offset minus away base UTC offset, both at kickoff.
  IANA zones apply daylight saving time. All MLS zones switch on the same dates, so
  DST does not change the shift. It is still computed at kickoff, which keeps the
  result correct if that ever changes. Positive means the trip went east (local
  clock ahead of the away team's body clock).
- `time_zones_crossed` = |tz_shift_h|, 0–3. `travel_direction` is eastward, westward
  or none, from the time-zone shift. A trip east within one zone counts as none.
  1,393 games cross no zone; eastward and westward are balanced (877 vs 875).
- `altitude_diff_m`: game stadium elevation minus away base elevation (Open-Meteo
  elevation). Range −1,581 to +1,581 m (Colorado vs New York Red Bulls). Colorado
  (1,586 m) and Real Salt Lake (1,350 m) are the only hosts above 400 m.
- `outdoor` = NOT roof: 2,912 outdoor games, 233 roofed (weather analysis uses
  outdoor only).
- Checked: 3,145 rows, one per game, no NULLs, no zero or negative distances. Spot
  checks against a map: Seattle at Atlanta 3,504 km, +3 eastward; NYCFC (Yankee
  Stadium) at Red Bull Arena 21.5 km, 0; Orlando at Colorado 2,487 km, −2 westward,
  +1,555 m. Python cross-check (`inspect_conditions.py`, zoneinfo + haversine,
  computed independently from the raw files) matches the view for every game.
- Distance bands for Step 4 (game counts): <500 km 355; 500–1,500 km 1,318;
  1,500–3,000 km 1,086; >3,000 km 386.

## Findings (Step 4)
Queries: `sql/queries.sql` (named blocks q1_* and q2_*), all reading the view
`game_analysis`. Python cross-check: `scripts/inspect_findings.py` (PASS, report
`notes/findings_check.txt`). Regression: `scripts/analysis_regression.py` (report
`notes/regression_report.txt`). League reference: 3,145 games, home PPG 1.72,
home win 49.0%, home goal difference +0.52. "±" is an approximate 95% interval for
home PPG. All results are associations in observational data, not causal effects.

Q1 – travel and time zones
1. Travel distance: home PPG is flat across distance bands (<500 km 1.70,
   500–1,500 km 1.71, 1,500–3,000 km 1.73, >3,000 km 1.72; intervals ±0.07 to ±0.14).
   Goal difference rises from +0.42 to +0.66, but with team strength and season
   controlled the effect is +0.07 goals per 1,000 km (CI −0.05 to +0.19).
   → Longer away trips are not associated with better home results in this data.
2. Time zones crossed: home PPG 1.70 / 1.73 / 1.76 / 1.68 for 0 / 1 / 2 / 3 zones;
   regression −0.01 PPG per zone (CI −0.11 to +0.09).
   → No measurable association with time zones. Travel distance and time zones are
   strongly correlated (r = 0.88), so the two cannot be separated well.
3. Direction: eastward 1.72 (877 games) vs westward 1.74 (875). The largest split
   is at 3 zones (eastward 1.75, westward 1.60, about 157 games each, ±0.2), which
   is within noise; regression eastward −0.02 (CI −0.13 to +0.09).
   → No evidence that eastward trips are harder for the away team.

Q2 – altitude and weather
4. Altitude: hosts facing Colorado or Real Salt Lake (away team coming down more
   than 1,000 m) average 1.96 PPG and 57.3% wins (220 games, ±0.17), vs 1.70 for
   games with little altitude difference. Visiting the altitude teams: at Real Salt
   Lake 1.85, at Colorado 1.65 (110 games each, ±0.25). Colorado has the largest
   home-road gap of all 30 teams (home 1.61, away 0.64, gap 0.97) and Real Salt Lake
   ranks 6th (0.86); league average 0.68. With team strength controlled, the home
   side gains +0.17 PPG per 1,000 m when the away team comes down from altitude
   (CI +0.04 to +0.30); playing up at altitude is +0.08 (CI −0.06 to +0.22).
   → Consistent with altitude adding to home advantage, mostly visible as weak away
   results of the two altitude teams. With only two such teams, altitude cannot be
   separated from other team-specific factors; several lower-altitude teams (Charlotte,
   Houston, NYCFC, Portland) have gaps almost as large.
5. Temperature (outdoor games): home PPG is higher in cold games (<5 °C 1.84,
   5–10 °C 1.90; 287 games) than at 10–20 °C (1.62–1.67); hot games (30 °C and
   above, 242 games) are average at 1.68. Regression: cold below 10 °C +0.18 PPG
   (CI +0.02 to +0.33), unchanged with month of kickoff added (+0.22).
   → Cold kickoffs are associated with somewhat better home results; heat is not.
6. Rain (outdoor games): kickoff hours with 1 mm/h or more (104 games) show home
   PPG 1.97 (±0.25) and 59.6% home wins, vs 1.71 when dry. Regression +0.29 PPG
   (CI +0.04 to +0.55); for goal difference the effect is not significant (p = 0.11).
   → Tentative: small sample, and with about nine conditions tested per model one
   result below p = 0.05 can appear by chance.
7. Wind (outdoor games): no pattern (1.68–1.84 across bands; 25 km/h and above,
   127 games, regression +0.03, CI −0.20 to +0.26).
8. Overall: team strength explains far more than any condition (home and away
   season PPG are by far the strongest variables; R-squared of the full models is
   about 0.05, because single results are noisy). In 2017–2025, MLS home advantage
   is not associated with travel distance or time zones. The clearest condition is
   altitude (two teams), followed by tentative cold and rain effects.

Robustness: results are the same without the 66 games played away from the home
team's base. Weather is ERA5 grid data at the kickoff hour, not stadium readings.
Not controlled: rest days (descriptive check only, finding 11), fixture congestion,
roster rotation, crowd size.

## Findings (Step 6)
Queries: `sql/queries.sql` (named blocks s6_*), using CTEs and window functions.
Python cross-check: `scripts/inspect_step6.py` (report `notes/step6_check.txt`).

9. Season trend (s6_season_trend; LAG and a 3-season moving average weighted by
   games): home PPG fell from 1.91 (2017) to 1.56 (2025), and the home-road gap
   from 1.06 to 0.38 points per game. The 3-season average falls every season
   (1.91, 1.87, 1.84, 1.77, 1.74, 1.67, 1.62); 2023 is the only season with a
   small rise (+0.01). The largest single drop is 2023 to 2024 (−0.13). 2020 and
   2021 are missing, so the 2022 row compares with 2019.
   → The decline is gradual rather than a single break.
10. Home-road gap by season (s6_team_gap_by_season; RANK within each season,
    then summarised per team): Colorado's gap is positive in all 7 seasons and in
    the top 5 in 3 of them (average rank 9.4, second only to Charlotte with 4
    seasons). Real Salt Lake averages rank 9.9 but varies more (worst rank 29).
    NYCFC (9.7) and Portland (10.0) are just as consistent.
    → Supports finding 4 (Colorado's large gap is not a one-season effect), but
    sea-level teams reach similar ranks, so altitude is one possible reason among
    several. One season has only about 17 home and 17 away games, so a single
    season's rank is noisy.
11. Rest days (s6_rest_days; LAG over each team's schedule): when the home team
    rested at least 2 days longer, home PPG is 1.82 (306 games, ±0.15, 52.9% home
    wins); with similar rest 1.71 (2,416 games); when the away team rested at least
    2 days longer 1.67 (326 games, ±0.14). The direction is as expected, but the
    intervals overlap. Rest only counts MLS regular-season games, so teams that
    also played cup, CONCACAF or Leagues Cup games had less rest than measured.
    → No clear rest effect; rest was not added to the regression.

## Query performance (Step 6)
Script: `scripts/explain_step6.py`, report `notes/explain_report.txt` (EXPLAIN
ANALYZE, median of 7 runs, times inside the database). Measured on Supabase
(PostgreSQL 17.11), Nov 25.

| query | without indexes | with indexes | materialized view |
|---|---|---|---|
| app query (Seattle, 2024) | 12.8 ms, 2,917 pages | 3.1 ms, 600 pages | 0.3 ms, 49 pages |
| q1_distance (all games) | 150 ms, 28,655 pages | 147 ms, 70,975 pages | 3.0 ms, 128 pages |
| s6_rest_days (all games) | 314 ms, 44,647 pages | 297 ms, 46,093 pages | 33 ms, 296 pages |

- Before Step 6 only the primary keys were indexed. Added (sql/indexes.sql):
  `game_season_idx (season)` and `game_home_team_season_idx (home_team_id,
  season, stadium_id)`.
- Two more indexes were tested on Supabase in a transaction that was rolled
  back, and left out. `(away_team_id, season)` is used only by s6_rest_days,
  and there it makes the query slower (297 → 359 ms, more pages read).
  `(stadium_id)` is not used by any of the three test queries.
- App-style query (one team's games in one season from game_analysis): the season
  and team filters are pushed down into the views, so PostgreSQL only needs one
  season. Without indexes it scans the whole game table 31 times (Seq Scan on
  game). With the indexes, team_home_base reads one season through
  game_season_idx (2 scans), and each home team's games that season are found
  through game_home_team_season_idx (Bitmap Index Scan, 29 times). Pages read
  2,917 → 600, time about 13 → 3 ms.
- Queries over all games (q1_distance, s6_rest_days): indexes make little
  difference in time (150 → 147 ms and 314 → 297 ms). They need every row
  anyway, and most of the time is spent recomputing the views (home base,
  haversine distance, time zone offsets) for every game. For q1_distance the
  planner uses game_home_team_season_idx in 4,955 small lookups, which reads
  more pages (28,655 → 70,975) without saving time. The plans also show a poor
  row estimate: the planner expects 1 row from the team_home_base joins where
  there are 3,145, and chooses nested loops for that reason.
- Materialized view test (game_analysis stored as a table, then rolled back):
  q1_distance 150 → 3 ms, app query 13 → 0.3 ms. Refreshing it takes about
  180 ms (timed from the laptop, so network time is included).
- Conclusion: at 3,145 games every query finishes in well under a second, which
  is acceptable for the app, and caching in the app (Step 8) avoids repeating
  the same query. The indexes are kept because they serve the app's
  season and team filters. The views stay plain views (see Design tradeoffs).

## Design tradeoffs
- Derived measures as views, not stored values. Plain views always match the
  loaded games and need no update step; the cost is that they are recomputed on
  every query (measured above). Storing travel distance, time zones and altitude
  as columns in game would also break 3NF: they depend on the team's home base,
  which is derived from other rows of game, so a changed or added game could make
  stored values wrong. A materialized view is the middle option: much faster
  for full-table queries (about 150 → 3 ms in the test), but it must be
  refreshed after every load, is stale if that is forgotten, and cannot use
  security_invoker, so Row Level Security does not apply to it and the
  read-only login needs its own grant. At this data size
  plain views are fast enough; if the app feels slow, a materialized view
  refreshed by run_pipeline.py is the next step. (Professor's view on this is
  still pending.)
- 3NF with four tables. Team and stadium details are stored once; game_weather
  is a separate 1:1 table because it comes from a different source and only
  serves the weather analysis. The cost is one more join per weather query; a
  single wide table would be simpler for the app but would repeat team and
  stadium data in every game row.
- Weather at the kickoff hour only. One weather row per game keeps the model
  simple and matches the question (conditions at kickoff). It misses changes
  during the game (for example rain starting in the second half) and uses ERA5
  grid values, not stadium readings. Storing all match hours would multiply the
  weather rows and need a rule for which hour counts; the hourly raw files are
  kept in data/raw/weather/, so this could be revisited.
- Indexes. Only indexes that a measured plan used are kept: each index has to be
  updated on every load and takes space, and on a small table the planner often
  prefers a sequential scan anyway.
