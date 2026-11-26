"""
run_pipeline.py - Run the whole data pipeline in order, then check the result.

Steps (each is a separate script; the pipeline stops at the first failure):
    1. 01_extract.py      download ASA games, stadia, teams   (only with --download)
    2. 03_weather.py      download Open-Meteo weather         (with --download, or
                          when data/raw/weather_hourly.csv is missing; files that
                          already exist in data/raw/weather/ are not downloaded again,
                          so with a complete weather folder this only rebuilds the
                          combined file and needs no internet)
    3. 04_transform.py    raw files -> data/processed/ (with checks)
    4. 05_load.py         create tables, upsert rows, run sql/views.sql
                          (--reset: drop the 4 tables first and rebuild from scratch)
    5. sql/indexes.sql    Step 6 indexes (IF NOT EXISTS, so safe on every run;
                          needed after --reset, which drops them with the tables)
    6. sql/readonly_access.sql
                          Step 7 read-only login: SELECT grants and Row Level
                          Security policies for mls_readonly (safe on every run;
                          needed after --reset, which drops them with the tables;
                          the role and its password are not changed)
    7. 06_run_queries.py  row counts and analysis query results
    8. verify             compare database counts with EXPECTED below
    9. checks             inspect_conditions.py, inspect_findings.py,
                          inspect_step6.py and check_readonly.py (with --checks)

Rerun test (--rerun-test): runs 05_load.py a second time after step 4 and
verifies again, to show that loading twice does not duplicate or change rows.

Run from the project folder:
    python3 scripts/run_pipeline.py                      # transform, load, queries, verify
    python3 scripts/run_pipeline.py --reset --checks     # fresh rebuild test (Step 5)
    python3 scripts/run_pipeline.py --reset --rerun-test --checks
    python3 scripts/run_pipeline.py --download           # also re-download the raw data

Needs DATABASE_URL in .env (same as 05_load.py).
"""
import argparse
import os
import subprocess
import sys
import time

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEATHER_COMBINED = "data/raw/weather_hourly.csv"
INDEXES_SQL = "sql/indexes.sql"
READONLY_SQL = "sql/readonly_access.sql"

# Expected values after a full rebuild from the raw files (Nov 19 load).
# If a change to the data rules is intended, update these numbers and note why
# in notes/project_status.md.
EXPECTED = {
    "teams":                       ("SELECT COUNT(*) FROM team", 30),
    "stadiums":                    ("SELECT COUNT(*) FROM stadium", 47),
    "games":                       ("SELECT COUNT(*) FROM game", 3145),
    "weather rows":                ("SELECT COUNT(*) FROM game_weather", 3145),
    "distinct game_id in game":    ("SELECT COUNT(DISTINCT game_id) FROM game", 3145),
    "games in 2020 or 2021":       ("SELECT COUNT(*) FROM game WHERE season IN (2020, 2021)", 0),
    "attendance NULL":             ("SELECT COUNT(*) FROM game WHERE attendance IS NULL", 53),
    "stadiums without timezone":   ("SELECT COUNT(*) FROM stadium WHERE timezone IS NULL", 0),
    "team_home_base rows":         ("SELECT COUNT(*) FROM team_home_base", 185),
    "game_conditions rows":        ("SELECT COUNT(*) FROM game_conditions", 3145),
    "game_analysis rows":          ("SELECT COUNT(*) FROM game_analysis", 3145),
    "distinct game_id in analysis": ("SELECT COUNT(DISTINCT game_id) FROM game_analysis", 3145),
    "outdoor games":               ("SELECT COUNT(*) FROM game_analysis WHERE outdoor", 2912),
    "home wins":                   ("SELECT COUNT(*) FROM game_analysis WHERE result = 'home win'", 1542),
    "sum of home points":          ("SELECT SUM(home_points) FROM game_analysis", 5403),
    "Step 6 indexes on game":      ("SELECT COUNT(*) FROM pg_indexes WHERE tablename = 'game' "
                                    "AND indexname IN ('game_season_idx', 'game_home_team_season_idx')", 2),
    # Step 7: read-only login (sql/readonly_access.sql)
    "read-only: SELECT on tables/views": (
        "SELECT COUNT(*) FROM (VALUES ('team'), ('stadium'), ('game'), ('game_weather'), "
        "('team_home_base'), ('game_conditions'), ('game_analysis')) v(rel) "
        "WHERE has_table_privilege('mls_readonly', rel, 'SELECT')", 7),
    "read-only: write rights":     (
        "SELECT COUNT(*) FROM (VALUES ('team'), ('stadium'), ('game'), ('game_weather')) v(rel) "
        "WHERE has_table_privilege('mls_readonly', rel, 'INSERT, UPDATE, DELETE, TRUNCATE')", 0),
    "read-only: RLS read policies": ("SELECT COUNT(*) FROM pg_policies "
                                    "WHERE policyname = 'mls_readonly_select' AND cmd = 'SELECT'", 4),
}


def run_script(name, *args):
    """Run scripts/<name> with the same Python; stop the pipeline if it fails."""
    cmd = [sys.executable, os.path.join("scripts", name), *args]
    print(f"\n{'=' * 70}\n>>> {' '.join(cmd[1:])}\n{'=' * 70}", flush=True)
    start = time.time()
    result = subprocess.run(cmd, cwd=PROJECT_DIR)
    if result.returncode != 0:
        sys.exit(f"\nPIPELINE STOPPED: {name} failed (exit code {result.returncode}).")
    print(f"<<< {name} finished in {time.time() - start:.1f} s", flush=True)


def database_url():
    if os.environ.get("DATABASE_URL"):
        return os.environ["DATABASE_URL"]
    with open(os.path.join(PROJECT_DIR, ".env")) as f:
        for line in f:
            if line.strip().startswith("DATABASE_URL"):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("DATABASE_URL not found in the environment or .env (copy .env.example to .env)")


def connect():
    try:
        import psycopg2 as driver
    except ImportError:
        import psycopg as driver
    return driver.connect(database_url())


def apply_indexes():
    """Run sql/indexes.sql (CREATE INDEX IF NOT EXISTS ...; ANALYZE game)."""
    print(f"\n{'=' * 70}\n>>> {INDEXES_SQL}\n{'=' * 70}", flush=True)
    con = connect()
    con.cursor().execute(open(INDEXES_SQL).read())
    con.commit()
    con.close()
    print(f"<<< {INDEXES_SQL} applied", flush=True)


def apply_readonly():
    """Run sql/readonly_access.sql (grants and RLS policies for mls_readonly)."""
    print(f"\n{'=' * 70}\n>>> {READONLY_SQL}\n{'=' * 70}", flush=True)
    con = connect()
    con.cursor().execute(open(READONLY_SQL).read())
    con.commit()
    con.close()
    print(f"<<< {READONLY_SQL} applied", flush=True)


def verify(label):
    """Compare database counts with EXPECTED. Returns True when all match."""
    print(f"\n{'=' * 70}\n>>> verify ({label})\n{'=' * 70}")
    con = connect()
    cur = con.cursor()
    all_ok = True
    for name, (sql, expected) in EXPECTED.items():
        cur.execute(sql)
        value = cur.fetchone()[0]
        ok = value == expected
        all_ok &= ok
        print(f"  {'OK  ' if ok else 'DIFF'}  {name:<34} {value!s:>6}   expected {expected}")
    con.close()
    print("  PASS: all counts as expected" if all_ok
          else "  CHECK: some counts differ from EXPECTED (see DIFF lines)")
    return all_ok


def main():
    parser = argparse.ArgumentParser(description="Run the MLS home advantage pipeline.")
    parser.add_argument("--download", action="store_true",
                        help="re-download ASA data (01) and missing weather files (03) first")
    parser.add_argument("--reset", action="store_true",
                        help="pass --reset to 05_load.py (drop and rebuild the tables)")
    parser.add_argument("--rerun-test", action="store_true",
                        help="load a second time and verify that nothing changed")
    parser.add_argument("--checks", action="store_true",
                        help="also run inspect_conditions.py, inspect_findings.py, inspect_step6.py "
                             "and check_readonly.py")
    parser.add_argument("--skip-queries", action="store_true",
                        help="skip 06_run_queries.py")
    args = parser.parse_args()

    os.chdir(PROJECT_DIR)
    start = time.time()

    if args.download:
        run_script("01_extract.py")
    if args.download or not os.path.exists(WEATHER_COMBINED):
        run_script("03_weather.py")

    run_script("04_transform.py")
    run_script("05_load.py", *(["--reset"] if args.reset else []))
    apply_indexes()
    apply_readonly()
    ok = verify("after load")

    if args.rerun_test:
        run_script("05_load.py")
        apply_indexes()
        apply_readonly()
        ok &= verify("after second load, no --reset")

    if not args.skip_queries:
        run_script("06_run_queries.py")

    if args.checks:
        run_script("inspect_conditions.py")
        run_script("inspect_findings.py")
        run_script("inspect_step6.py")
        run_script("check_readonly.py")

    print(f"\nPipeline finished in {time.time() - start:.0f} s. "
          f"{'All counts as expected.' if ok else 'Some counts differ - see verify output.'}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
