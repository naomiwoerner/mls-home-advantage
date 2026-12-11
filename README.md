# MLS Home Advantage

**Databases for Data Science, New College of Florida, Fall 2026: "Bring Your Own Data" final project**
Team: Naomi Woerner, Brian Fischer and Shane McCarthy

- **Presentation video:** https://www.youtube.com/watch?v=GJlAOqJaIjk
- **Repository:** https://github.com/naomiwoerner/mls-home-advantage
- **Run the app:** see [How to run](#7-how-to-run). It is a Python (Streamlit) app that runs from this repository and queries our PostgreSQL database live through a read-only login.

This README is our written explanation. It covers what we built, how the raw data becomes information, why we made our key choices, and what the results can and cannot tell us. It also explains how to run everything.

## Contents

1. [What we built](#1-what-we-built)
2. [Data sources](#2-data-sources)
3. [How the data becomes information](#3-how-the-data-becomes-information)
4. [Findings](#4-findings)
5. [Why we made the key choices](#5-why-we-made-the-key-choices)
6. [Limitations](#6-limitations)
7. [How to run](#7-how-to-run)
8. [Repository layout](#8-repository-layout)
9. [Attribution](#9-attribution)

---

## 1. What we built

Home teams in Major League Soccer (MLS) win far more often than away teams. MLS is also unusual among soccer leagues: away teams fly up to 4,500 km, cross up to three time zones, may play a mile above sea level in Denver or Salt Lake City, and play in anything from −7 °C in Minnesota to 39 °C in Houston. Our question:

> **How much of MLS home advantage is associated with the conditions the away team faces: travel distance, time zones crossed, altitude, and weather at kickoff?**

- **Q1:** How do home results (points per game, goal difference, win %) change with away travel distance and time zones crossed, eastward vs westward?
- **Q2:** Are altitude differences and kickoff weather (outdoor stadiums only) associated with stronger or weaker home results?

**Scope:** MLS regular-season games 2017–2025, without 2020 and 2021 (COVID seasons) and without playoffs. That leaves 3,145 games, 30 teams and 47 stadiums.

**What we built:**

- **A reproducible data pipeline** (Python) that downloads games, stadiums and teams from the American Soccer Analysis API and hourly weather from Open-Meteo. It cleans and checks the data, matches every game to the weather at its kickoff hour, and loads everything into **PostgreSQL** (hosted on Supabase). The whole pipeline reruns in about 20 seconds without duplicating data.
- **A normalized database** (3NF, four tables) with primary keys, foreign keys, check constraints, indexes, Row Level Security and a separate read-only login.
- **Derived information in SQL views.** Each team's home base per season; each away trip's great-circle distance, time zones crossed (with daylight saving time), direction and altitude change; and an analysis view combining conditions, results and kickoff weather.
- **Analysis queries** (grouping, CTEs, window functions), each cross-checked against an independent Python calculation, plus a regression that controls for team strength.
- **An interactive Streamlit app** that sends every query live to the database. It has season and team filters and tabs for Findings, Overview, Travel, Time zones, Altitude, Weather, a Map of stadiums and away trips, and a Team explorer. Every chart has a "How to read" note and a "Details" box showing the exact SQL and parameters it ran.

**The short answer:** In 2017–2025, MLS home advantage is **not** associated with travel distance or time zones crossed. The clearest condition is **altitude**: teams hosting Colorado or Real Salt Lake do well, because those two teams are weak away from home. There are tentative signs that cold and rainy kickoffs favour the home team. Team strength explains far more than any condition. Home advantage itself shrank steadily over the period, from 1.91 home points per game in 2017 to 1.56 in 2025.

---

## 2. Data sources

| Source | What we took | Access |
|---|---|---|
| **American Soccer Analysis (ASA) public API** (https://app.americansocceranalysis.com/api/v1/mls/) | Games (4,088 incl. playoffs and 2020–21), stadiums (56), teams (31) | No key; `scripts/01_extract.py` |
| **Open-Meteo Historical Weather API** (ERA5 reanalysis), https://open-meteo.com | Hourly temperature, humidity, apparent temperature, precipitation and wind at each stadium, plus stadium elevation (273 files) | No key, CC BY 4.0; `scripts/03_weather.py` |
| **Manual supplement** `data/manual/stadium_coords_manual.csv` | Coordinates, city, roof and turf for 4 stadiums missing them in ASA | GeoHack/Wikipedia and the sources listed in the file |

The raw files are included in `data/raw/`, so the pipeline runs without internet access and gives the same results as ours.

---

## 3. How the data becomes information

```
ASA API ───────► data/raw/ ─────────┐
Open-Meteo ────► data/raw/weather/ ─┼─► 04_transform.py ─► data/processed/ ─► 05_load.py ─► PostgreSQL ─► views ─► queries ─► Streamlit app
manual CSV ─────────────────────────┘     (rules + checks)                     (upsert)      (Supabase)   (derived     (live, read-only)
                                                                                                           measures)
```

`scripts/run_pipeline.py` runs all of this in order. It also checks row counts, recreates the views, indexes and read-only permissions after each load, and (with `--checks`) runs the Python cross-checks.

### 3.1 Extract and check

`01_extract.py` and `03_weather.py` download the raw data. `02_check_raw.py` and `inspect_data_quality.py` report missing values, duplicates and odd values (`notes/data_quality_report.txt`). We found no missing game IDs, kickoff times, teams or scores. The problems we did find are fixed in the transform step.

### 3.2 Transform (ETL rules)

`04_transform.py` applies the shared rules in `scripts/common.py`, then checks the result before anything is loaded:

- **Scope:** drop playoff games and the 2020 and 2021 seasons (3,145 games remain).
- **Missing stadiums:** 12 games from 2017 have no stadium. They get the home team's most-used stadium that season and are flagged (`stadium_imputed`).
- **Missing stadium details:** 4 stadiums lack coordinates or roof status. These are filled from the manual supplement, with sources.
- **Time zones:** each stadium's IANA time zone (for example `America/Denver`) is derived from its coordinates with `timezonefinder`. This gives 6 zones, and there are no gaps.
- **Weather:** each game is matched to the weather at its kickoff hour (in UTC, so daylight saving time cannot cause a mismatch). All 3,145 games matched.
- **Attendance:** values below 1,000 are stored as NULL (53 games: 52 zeros meaning "not recorded" and one value of 16).
- **Weather extremes** were checked by hand and kept (for example 21.6 mm/h of rain at FC Dallas vs Houston on Apr 27, 2024 matches a reported weather delay).

### 3.3 Load

`05_load.py` creates the tables from `sql/schema.sql` and **upserts** the rows, so a rerun updates rows instead of duplicating them. `--reset` drops and rebuilds everything. A rerun test (loading twice) gives identical counts.

### 3.4 Database model

Four tables in third normal form (3NF):

Diagram source: [`notes/er_diagram.mmd`](notes/er_diagram.mmd); image for the report: [`notes/er_diagram.png`](notes/er_diagram.png).

```mermaid
erDiagram
    TEAM ||--o{ GAME : "hosts (home_team_id)"
    TEAM ||--o{ GAME : "visits (away_team_id)"
    STADIUM ||--o{ GAME : "is played at"
    GAME ||--o| GAME_WEATHER : "has kickoff weather"

    TEAM {
        text team_id PK
        text team_name "NOT NULL"
    }
    STADIUM {
        text stadium_id PK
        text name "NOT NULL"
        text city
        float latitude "-90 to 90"
        float longitude "-180 to 180"
        float elevation_m
        text timezone "NOT NULL, IANA name"
        boolean roof "NOT NULL"
        boolean turf
    }
    GAME {
        text game_id PK
        int season "NOT NULL, not 2020 or 2021"
        timestamptz kickoff_utc "NOT NULL"
        text home_team_id FK "team, NOT NULL"
        text away_team_id FK "team, NOT NULL, differs from home"
        text stadium_id FK "stadium, NOT NULL"
        int home_score "NOT NULL, >= 0"
        int away_score "NOT NULL, >= 0"
        int attendance ">= 0, NULL if not recorded"
        boolean stadium_imputed "NOT NULL"
    }
    GAME_WEATHER {
        text game_id PK, FK "game"
        float temperature_c "NOT NULL"
        float humidity_pct "NOT NULL, 0 to 100"
        float apparent_temp_c "NOT NULL"
        float precipitation_mm "NOT NULL, >= 0"
        float wind_kmh "NOT NULL, >= 0"
    }
```

**Why this is 3NF:** every table has a single-column primary key, so no column can depend on only part of a key (2NF). Every non-key column describes only its own table's key. Team names and stadium details are stored once and reached from `game` through foreign keys instead of being repeated in every game row. Values that can be calculated (result, points, travel distance, time zones, altitude difference) are **not stored**. They are computed in views, so they can never disagree with the base data. `game_weather` is one-to-one with `game` and could be merged into it. We keep it separate because it comes from a different source and is only used for the weather analysis.

**Constraints** (full list in `notes/keys_and_constraints.md`):

- Primary keys on all four tables.
- Foreign keys from `game` to `team` (home and away) and `stadium`, and from `game_weather` to `game`.
- Check constraints: valid latitude and longitude, no negative scores, attendance, rain or wind, humidity between 0 and 100, a team cannot play itself, and the excluded seasons cannot be loaded.
- NOT NULL on all required columns.
- **Indexes:** `game_season_idx (season)` and `game_home_team_season_idx (home_team_id, season, stadium_id)`. They were kept only after `EXPLAIN ANALYZE` showed the planner using them (see 3.6).
- **Security:** Row Level Security is on for every table. The app uses a separate role, `mls_readonly`. It has SELECT only, one read policy per table, read-only sessions and a 30-second statement timeout. `scripts/check_readonly.py` confirms that it can read every row and that 8 kinds of write are refused.

### 3.5 Derived information (SQL views)

The raw data has no "travel distance" or "time zones crossed". We derive them in three views (`sql/views.sql`):

| View | What it adds |
|---|---|
| `team_home_base` | Each team's home base per season: the stadium where it played the most home games (185 team-seasons, no ties). This is where the away team's trip starts. |
| `game_conditions` | One row per game. `travel_km` is the haversine great-circle distance from the away team's base to the stadium actually used (16.7 to 4,477.8 km, mean 1,609). `tz_shift_h` and `time_zones_crossed` are UTC offsets compared **at kickoff**, so daylight saving time is handled. `travel_direction` is eastward, westward or none. `altitude_diff_m` ranges from −1,581 to +1,581 m. `outdoor` marks stadiums without a roof. `home_at_base` flags games not at the home team's usual stadium. Local kickoff time is computed with `AT TIME ZONE`. |
| `game_analysis` | `game_conditions` plus scores, goal difference, home points, result and kickoff weather. Every analysis query becomes a plain `GROUP BY` over this view. |

Every value in `game_conditions` is cross-checked for all 3,145 games against an independent Python calculation from the raw files (`scripts/inspect_conditions.py`: PASS).

### 3.6 Queries and advanced SQL

- **Analysis queries** (`sql/queries.sql`, `q1_*` and `q2_*`): home PPG, goal difference and win % by distance band, time zones crossed, direction, altitude group, temperature, rain and wind band. Every group has at least 100 games and an approximate 95% interval. `scripts/inspect_findings.py` reproduces all of them in Python: PASS.
- **CTEs and window functions** (`s6_*`): a season trend with `LAG` and a 3-season moving average weighted by games; each team's home-road gap ranked within every season with `RANK`; and rest days between games with `LAG` over each team's schedule. Cross-checked by `scripts/inspect_step6.py`: PASS.
- **Regression** (`scripts/analysis_regression.py`): home points and goal difference on all conditions at once. It controls for both teams' season strength and for season, and uses robust standard errors. Report: `notes/regression_report.txt`.
- **Query performance** (`scripts/explain_step6.py`, `notes/explain_report.txt`, Supabase PostgreSQL 17.11, median of 7 runs):

| Query | No indexes | With indexes | Materialized view (test) |
|---|---|---|---|
| App query (one team, one season) | 12.8 ms, 2,917 pages | 3.1 ms, 600 pages | 0.3 ms, 49 pages |
| `q1_distance` (all games) | 150 ms | 147 ms | 3.0 ms |
| `s6_rest_days` (all games) | 314 ms | 297 ms | 33 ms |

The indexes help the app's filtered queries (a sequential scan run 31 times becomes index scans). They barely help full-table queries, where most of the time goes into recomputing the views. Two other candidate indexes were tested in a rolled-back transaction and left out: one made a query slower, and no query used the other.

### 3.7 The app

`app/app.py` (Streamlit and Altair, map in pydeck) connects **only** with the read-only login. All filters are sent as query parameters, so user input never becomes part of the SQL text. Results are cached for 10 minutes. The first load takes about 2.4 s.

- **Findings:** a one-paragraph answer, one card per finding with a status badge, and the regression chart.
- **Overview:** home advantage by season and the trend.
- **Travel, Time zones, Altitude, Weather:** dot-and-interval charts against the league average, with a generated answer card. The text rules live in `app/insights.py` and are worded to avoid claiming causes.
- **Map:** stadiums coloured by home-road gap and sized by games, with arcs for the chosen team's away trips.
- **Team explorer:** home vs away PPG for every team, rankings, and a team's own breakdown.

Empty selections show "No games match" instead of an error. Groups with too few games are shown grey and are not ranked.

---

## 4. Findings

League reference: 3,145 games, home PPG 1.72 (away 1.03), home win 49.0%, home goal difference +0.52. All results are **associations in observational data, not causal effects**.

| # | Condition | Result | Regression (team strength and season held equal) |
|---|---|---|---|
| 1 | Travel distance | Home PPG flat across bands: 1.70 / 1.71 / 1.73 / 1.72 for <500 / 500–1,500 / 1,500–3,000 / >3,000 km | +0.00 PPG per 1,000 km (CI −0.09 to +0.10) |
| 2 | Time zones crossed | 1.70 / 1.73 / 1.76 / 1.68 for 0 / 1 / 2 / 3 zones | −0.01 PPG per zone (CI −0.11 to +0.09) |
| 3 | Direction | Eastward 1.72 vs westward 1.74 | −0.02 (CI −0.13 to +0.09) |
| 4 | **Altitude** | Hosts facing Colorado or Real Salt Lake (away team coming down >1,000 m): **1.96 PPG**, 57.3% wins (220 games). Colorado has the league's largest home-road gap (0.97 vs league 0.68). | **+0.17 PPG per 1,000 m** of descent (CI +0.04 to +0.30) |
| 5 | Cold (outdoor) | Below 10 °C: 1.84–1.90 PPG vs 1.62–1.67 at 10–20 °C; heat (30 °C+) is average | +0.18 (CI +0.02 to +0.33), holds with month added |
| 6 | Rain (outdoor) | 1 mm/h or more: 1.97 PPG, 59.6% wins (104 games) vs 1.71 dry | +0.29 (CI +0.04 to +0.55); **tentative**, small sample |
| 7 | Wind (outdoor) | No pattern (1.68–1.84 across bands) | +0.03 (CI −0.20 to +0.26) |
| 8 | Season trend | Home PPG 1.91 (2017) → 1.56 (2025); home-road gap 1.06 → 0.38; the 3-season average falls every season | (descriptive) |
| 9 | Rest days | Home team rested 2+ days longer: 1.82; away team rested longer: 1.67; intervals overlap | (descriptive only) |

**Answer to Q1:** longer trips and more time zones are not associated with better home results. Distance and time zones are strongly correlated (r = 0.88), but neither shows an effect alone or together.
**Answer to Q2:** altitude is the clearest condition. Because only two teams play at altitude, it cannot be separated from other things special about those two teams, and several sea-level teams have home-road gaps almost as large. Cold and rain show modest positive associations that we treat as tentative.
**Overall:** team strength (home and away season PPG) is by far the strongest predictor. Single results are noisy, and the full models explain only about 5% of the variation (R² ≈ 0.05).

The results do not change when the 66 games played away from the home team's usual stadium are removed. More detail: `notes/research_notes.md`.

---

## 5. Why we made the key choices

| Choice | Why | Alternative we considered |
|---|---|---|
| **PostgreSQL (Supabase)** | Our data is relational (games reference teams and stadiums) and our questions are joins and aggregations. PostgreSQL has time zone support (`AT TIME ZONE` with IANA zones), views, window functions, Row Level Security and roles for a safe read-only login. Supabase hosts it for free, so the instructor can query the same database. | Compared in `Database Comparison.xlsx` (MongoDB, SQL Server, Cosmos DB, RDS, DynamoDB, Redshift, Snowflake, Databricks, BigQuery). A document store like MongoDB makes joins harder, and a data warehouse like Snowflake is far larger than ~4,000 games need. |
| **Exclude 2020–21 and playoffs** | COVID seasons had a bubble tournament, empty stadiums and relocated teams. Playoff hosts are the stronger team by design. Both would distort home advantage. Agreed with the professor. | Keeping them with a flag. That was rejected because the bubble games have no real "home" team. |
| **3NF with four tables** | Team and stadium details are stored once, and the constraints catch bad data at load time. | A single wide table would have been simpler for the app but would repeat data in every row. |
| **Derived measures as views, not stored columns** | Views always match the loaded games and need no update step. Stored travel distances would depend on the home base, which is derived from other game rows, so adding or changing a game could leave them wrong (and it would break 3NF). | A **materialized view** (tested: 150 → 3 ms for full-table queries). It was rejected for now because it needs a refresh after every load, can be stale, and does not support `security_invoker`. At 3,145 games plain views are fast enough. |
| **Home base = most-used stadium per season** | Teams move (Atlanta changed stadiums mid-2017; Columbus played in Cleveland in 2025). A per-season rule follows the data instead of a hand-made list. | A fixed stadium per team, which would be wrong for teams that moved. |
| **Haversine distance** | Simple, reproducible in SQL and Python, and close to the flight distance. | Actual flight routes, which are not available. |
| **Time zones from coordinates, compared at kickoff** | IANA zones carry the daylight saving rules, so the offset is correct for the game date. | Fixed UTC offsets, which would be wrong for half the year. |
| **Weather at the kickoff hour, outdoor stadiums only** | One weather row per game keeps the model simple and matches the question. Under a roof the weather does not reach the pitch. | All match hours, which would multiply the rows and need a rule for which hour counts. The hourly raw files are kept, so this can be revisited. |
| **Bands with ≥100 games, plus a regression** | Bands are easy to read in the app and keep extreme-weather games from dominating. The regression holds team strength equal, which the bands cannot. | Bands only, which would mix condition effects with team quality. |
| **Indexes only where a measured plan used them** | Each index costs space and load time. We kept only the two that `EXPLAIN ANALYZE` showed helping. | Indexing every foreign key. Tested, and one candidate made a query slower. |
| **Read-only login for the app** | The app and the instructor can never change data, even by mistake. | Sharing the owner login. Rejected as unsafe. |

---

## 6. Limitations

- **Correlation, not causation.** Rest days (checked only descriptively), fixture congestion, roster rotation and crowd size are not controlled.
- **Altitude rests on two teams.** It cannot be separated from anything else special about Colorado and Real Salt Lake.
- **Many tests.** About nine conditions are tested per model, so one result below p = 0.05 can appear by chance. This is why the cold and rain results are labelled tentative.
- **Weather** is ERA5 grid data (cells about 25–30 km wide) at the kickoff hour, not a reading at the stadium, and it misses changes during the game.
- **Distance** is a straight line from the away team's home base. Teams sometimes travel from a previous away game.
- **Rest days** count only MLS regular-season games, not cup, CONCACAF or Leagues Cup games.
- **Gaps in the data:** 2020–21 and playoffs are excluded, so the season trend has a gap. 12 stadiums are imputed (flagged), and attendance is not recorded for 53 games.
- **Small effects, noisy outcomes:** about 17 home games per team-season, and R² ≈ 0.05.

---

## 7. How to run

Requirements: Python 3.10+ (tested with 3.14) and the read-only connection string. We send the connection string separately; it is never in this repository.

```bash
git clone https://github.com/naomiwoerner/mls-home-advantage.git
cd mls-home-advantage
python3 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                 # then paste the connection string into .env
```

The app and the tests need only one line in `.env`:

```
READONLY_DATABASE_URL=postgresql://mls_readonly.REF:PASSWORD@HOST:5432/postgres
```

### App

```bash
python3 -m streamlit run app/app.py
```

The app opens at http://localhost:8501. If the first load is slow, the free database may have been paused for inactivity; contact us and we will wake it.

### Checks

```bash
python3 tests/test_insights.py    # unit checks of the app's text rules (no database)
python3 tests/smoke_app.py        # runs the app against the live database
```

### Pipeline (rebuilding the database)

Rebuilding our database needs our owner login (`DATABASE_URL` in `.env`), which we do not share. The commands and their outputs are documented in `notes/`. You can also build your own copy of the database (see below).

```bash
python3 scripts/run_pipeline.py                   # transform, load, views, indexes, queries, count check
python3 scripts/run_pipeline.py --reset --checks  # rebuild from scratch, plus Python cross-checks
python3 scripts/run_pipeline.py --download        # also re-download the raw data first (about 10 min)
```

**Running it with your own database:** create an empty PostgreSQL database (for example a free Supabase project, or PostgreSQL on your own computer) and put its connection string in `.env` as both `DATABASE_URL` and `READONLY_DATABASE_URL`. Then run `python3 scripts/run_pipeline.py --reset` to build all tables, views and indexes from the raw files in `data/raw/` (about 10 seconds), and start the app as above. Tested on an empty PostgreSQL 16 database.

Single steps: `04_transform.py` (raw → `data/processed/`), `05_load.py [--reset]`, `06_run_queries.py`, `inspect_conditions.py`, `inspect_findings.py`, `inspect_step6.py`, `analysis_regression.py`, `explain_step6.py` and `check_readonly.py`, all in `scripts/`. The read-only role is created with `sql/readonly_access.sql`.

---

## 8. Repository layout

```
app/             Streamlit app: app.py (page), queries.py (SQL), insights.py (text rules), style.py (charts), db.py (connection, cache)
sql/             schema.sql, views.sql, queries.sql, indexes.sql, readonly_access.sql
scripts/         pipeline (01–06, run_pipeline.py), shared rules (common.py, timezones.py), checks (inspect_*.py, check_readonly.py), regression, EXPLAIN
tests/           unit checks for the app text and a scripted app smoke test
data/raw/        downloaded source files (never edited; weather_hourly.csv and data/processed/ are rebuilt by the pipeline)
data/manual/     manual stadium supplement with sources
notes/           research notes and findings, keys and constraints, ER diagram, check and EXPLAIN reports
```

Course deliverables from earlier milestones are in the root: `Database Comparison.xlsx`, `Project Data Readiness Check` and `Final_Project_Plan.pdf`.

---

## 9. Attribution

- Game, stadium and team data: **American Soccer Analysis** (https://www.americansocceranalysis.com).
- Weather and elevation: **Open-Meteo.com**, CC BY 4.0, based on ERA5 reanalysis from Copernicus/ECMWF.
- Stadium details for the manual supplement: GeoHack/Wikipedia and the sources listed in `data/manual/stadium_coords_manual.csv`.
- Background reading: ASA Roundtable, "The one about home field advantage" (2019); Gilbert, Dixon & Loughead (2020), *Journal of Applied Sport Management* 12(1).
