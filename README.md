# MLS Home Advantage

*Draft README (Milestone 2, Nov 19, 2026). The full written explanation follows for the final submission on Dec 11.*

Databases for Data Science, New College of Florida, Fall 2026 — "Bring Your Own Data" final project.
Team: Naomi Woerner and [group member].

## What this project asks

How much of MLS home advantage is associated with the conditions the away team faces: travel distance, time zones crossed, altitude, and weather at kickoff?

- **Q1:** How do home results (points per game, goal difference, win %) change with away travel distance and time zones crossed, eastward vs westward?
- **Q2:** Are altitude differences and kickoff weather (outdoor stadiums only) associated with stronger or weaker home results?

Scope: MLS regular-season games 2017–2025, without 2020 and 2021 (COVID seasons) and without playoffs. 3,145 games, 30 teams, 47 stadiums.

## Data sources

1. **American Soccer Analysis (ASA) public API** — games, stadiums, teams. https://app.americansocceranalysis.com/api/v1/mls/
2. **Open-Meteo Historical Weather API (ERA5)** — hourly temperature, humidity, apparent temperature, precipitation and wind at each stadium. Weather data by Open-Meteo.com, CC BY 4.0.
3. **Manual supplement** `data/manual/stadium_coords_manual.csv` — coordinates, city, roof and turf for 4 stadiums missing them in ASA, with sources.

## How it works

```
ASA API ──► data/raw/ ──┐
Open-Meteo ─► data/raw/weather/ ──┼─► 04_transform.py ─► data/processed/ ─► 05_load.py ─► PostgreSQL (Supabase)
manual CSV ─────────────┘          (rules + checks)                   (upsert)      tables + views ─► queries / app
```

- **Transform (ETL):** `04_transform.py` applies the shared rules in `common.py` (drop playoffs and 2020–21, fill 12 missing 2017 stadiums and flag them, merge the manual supplement), matches each game to the weather at its kickoff hour, sets attendance below 1,000 to NULL, and derives each stadium's IANA time zone from its coordinates.
- **Load:** `05_load.py` creates the tables from `sql/schema.sql` and upserts the rows, so it can be rerun without duplicating data. `--reset` drops and rebuilds the tables. It then runs `sql/views.sql`.
- **Model (3NF):** `team`, `stadium`, `game`, `game_weather` (1:1 with game). Keys and constraints: `notes/keys_and_constraints.md`. ER diagram: `notes/er_diagram.mmd`.
- **Derived information (views):** `team_home_base` (each team's main stadium per season), `game_conditions` (travel km, time zones crossed and direction, altitude difference, outdoor flag per game), `game_analysis` (conditions + results + kickoff weather, used by the analysis queries).
- **Queries:** `sql/queries.sql`. Each analysis query starts with a `-- name:` line.

## Setup

Requires Python 3.10+ (tested with 3.14) and access to the project's PostgreSQL database.

```bash
python3 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                 # then put the connection string(s) in .env
```

`.env` holds two lines:

```
DATABASE_URL=postgresql://USER:PASSWORD@HOST:5432/postgres                  # owner login: pipeline scripts
READONLY_DATABASE_URL=postgresql://mls_readonly.REF:PASSWORD@HOST:5432/postgres  # read-only login: the app
```

The app and the checks in `tests/` only need `READONLY_DATABASE_URL`; `DATABASE_URL` is only used by the pipeline scripts. `.env` is in `.gitignore` and is never committed. The read-only login is set up with `sql/readonly_access.sql` (see the comments in that file).

## Run

All commands run from the project folder.

```bash
python3 scripts/run_pipeline.py                   # transform, load, views, queries, count check
python3 scripts/run_pipeline.py --reset --checks  # rebuild from scratch, plus Python cross-checks
python3 scripts/run_pipeline.py --download        # also re-download the raw data first (about 10 min)
```

Single steps, if needed:

```bash
python3 scripts/04_transform.py          # raw files -> data/processed/
python3 scripts/05_load.py [--reset]     # tables, rows and views
python3 scripts/06_run_queries.py        # row counts and query results
python3 scripts/inspect_conditions.py    # game_conditions vs Python (expect PASS)
python3 scripts/inspect_findings.py      # analysis queries vs Python (expect PASS)
python3 scripts/analysis_regression.py   # regression controlling for team strength
python3 scripts/explain_step6.py         # EXPLAIN ANALYZE with/without indexes and materialized view
python3 scripts/inspect_step6.py         # Step 6 queries vs Python (expect PASS)
python3 scripts/check_readonly.py        # read-only login: reads work, writes refused (expect PASS)
```

## App

```bash
python3 -m streamlit run app/app.py
```

Opens in the browser (http://localhost:8501). The app connects with the read-only login (`READONLY_DATABASE_URL`) and sends every query live to PostgreSQL. Sidebar filters: season range and host team. Tabs: Findings (short answer, one card per finding, regression chart from `notes/regression_report.txt`), Overview (home advantage by season), Travel, Time zones, Altitude, Weather (outdoor stadiums only), Map (stadiums and away trips) and Team explorer. The host team in the sidebar and the Team explorer's team stay in sync: picking a team in either, or clicking a dot in the explorer's chart, sets both, and the Map arcs show that host team's away trips. Each chart has a "How to read" note and a "Details" box with the table and the exact SQL and parameters it ran. Code: `app/app.py` (page), `app/queries.py` (SQL), `app/insights.py` (rules for the generated text), `app/style.py` (colours and charts), `app/db.py` (connection and caching). Checks: `python3 tests/test_insights.py` (no database) and `python3 tests/smoke_app.py` (live database).

## Raw data in this repository

- ASA files (`data/raw/mls_*.csv`) and the 273 per-stadium weather files (`data/raw/weather/`) are included, so the pipeline runs without internet access and gives the same results as ours.
- `data/raw/weather_hourly.csv` (all weather files combined, about 75 MB) is not included; the pipeline rebuilds it from the weather folder.
- `data/processed/` is not included; `04_transform.py` rebuilds it.

## Repository layout

```
data/raw/        downloaded source files (never edited)
data/manual/     manual stadium supplement
scripts/         pipeline (01–06), shared rules (common.py), checks (inspect_*.py, check_readonly.py)
sql/             schema.sql, views.sql, queries.sql, indexes.sql, readonly_access.sql
app/             Streamlit app (app.py, queries.py, insights.py, style.py, db.py)
tests/           unit checks for the app text rules and a scripted app smoke test
notes/           project status, research notes and findings, keys and constraints, ER diagram, check reports
```

## Status

- Done: extraction, transformation, loading, views with derived measures, analysis queries, Python cross-checks, regression, indexes and advanced SQL, read-only login, first version of the app.
- Next: app polish (Dec 3 checkpoint), video (Dec 8), written explanation (Dec 11).

## Attribution

American Soccer Analysis (data). Open-Meteo.com (weather, CC BY 4.0, based on ERA5 from Copernicus/ECMWF). Stadium details for the manual supplement from GeoHack/Wikipedia and the sources listed in the file.
