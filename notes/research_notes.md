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
Not controlled: rest days, fixture congestion, roster rotation, crowd size.
