"""
inspect_findings.py - Python cross-check of the Step 4 analysis queries (read-only).

Runs every query marked "-- name: ..." in sql/queries.sql against the database
and recomputes the same groups in Python from the raw files:
  - scores and results from data/raw/mls_games_2017_2025.csv (common.py rules),
  - kickoff weather from data/raw/weather/*.csv (hour in which kickoff falls),
  - roof from data/raw/mls_stadia.csv (the 4 manual stadiums are open-air),
  - travel, time zones and altitude from the game_conditions view, which
    inspect_conditions.py already checked game by game against Python.
So the check covers the new Step 4 logic: points, results, band edges,
outdoor filter, group counts and averages.

Writes notes/findings_check.txt. Does not change any data.

Run from the project folder:  python3 scripts/inspect_findings.py
Needs DATABASE_URL in .env (same as 05_load.py).
"""
import glob
import os
import re

import polars as pl

from common import load_regular_games, load_stadium_coords

REPORT = "notes/findings_check.txt"
QUERIES = "sql/queries.sql"
EXCLUDED_SEASONS = [2020, 2021]
TOL = {"games": 0, "home_ppg": 0.006, "home_win_pct": 0.06, "goal_diff": 0.006,
       "away_ppg": 0.006, "home_road_gap": 0.011}

pl.Config.set_tbl_rows(40)
pl.Config.set_tbl_width_chars(200)
pl.Config.set_tbl_cols(12)
pl.Config.set_fmt_str_lengths(45)


# ---------------------------------------------------------------- database
def database_url():
    if os.environ.get("DATABASE_URL"):
        return os.environ["DATABASE_URL"]
    with open(".env") as f:
        for line in f:
            if line.strip().startswith("DATABASE_URL"):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    raise SystemExit("DATABASE_URL not found in the environment or .env")


try:
    import psycopg2 as driver
except ImportError:
    import psycopg as driver
con = driver.connect(database_url())


def run(sql):
    cur = con.cursor()
    cur.execute(sql)
    cols = [d[0] for d in cur.description]
    rows = [[float(v) if type(v).__name__ == "Decimal" else v for v in r] for r in cur.fetchall()]
    return pl.DataFrame(rows, schema=cols, orient="row")


def named_queries(path):
    """{name: sql} for every block that starts with a '-- name:' line."""
    text = open(path).read()
    parts = re.split(r"^-- name:\s*(\S+)\s*$", text, flags=re.M)
    return {parts[i]: parts[i + 1].strip() for i in range(1, len(parts), 2)}


# ---------------------------------------------------------------- Python side
games = (load_regular_games()
         .filter(~pl.col("season_name").is_in(EXCLUDED_SEASONS))
         .with_columns(kick=pl.col("date_time_utc")
                       .str.to_datetime("%Y-%m-%d %H:%M:%S UTC", time_zone="UTC")))

weather = (pl.concat([pl.read_csv(f) for f in glob.glob("data/raw/weather/*.csv")],
                     how="vertical_relaxed")
           .with_columns(time=pl.col("time").str.to_datetime("%Y-%m-%dT%H:%M", time_zone="UTC"))
           .select("stadium_id", "time", "temperature_2m", "precipitation", "wind_speed_10m"))

roof = load_stadium_coords().select("stadium_id", pl.col("roof").fill_null(False))
teams = pl.read_csv("data/raw/mls_teams.csv").select("team_id", "team_name")

cond = run("""SELECT game_id, travel_km::float8 AS travel_km, time_zones_crossed,
                     travel_direction, altitude_diff_m FROM game_conditions""")

hs, as_ = pl.col("home_score"), pl.col("away_score")
py = (games
      .with_columns(time=pl.col("kick").dt.truncate("1h"))
      .join(weather, on=["stadium_id", "time"], how="left")
      .join(roof, on="stadium_id", how="left")
      .join(cond, on="game_id", how="left")
      .join(teams.rename({"team_id": "home_team_id", "team_name": "home_name"}),
            on="home_team_id", how="left")
      .with_columns(
          pts=pl.when(hs > as_).then(3).when(hs == as_).then(1).otherwise(0).cast(pl.Int64),
          gd=hs - as_,
          win=(hs > as_).cast(pl.Float64),
          outdoor=~pl.col("roof")))

missing = py.filter(pl.col("temperature_2m").is_null() | pl.col("travel_km").is_null()).height


def summarize(df, key):
    return (df.group_by(key)
              .agg(games=pl.len(),
                   home_win_pct=pl.col("win").mean() * 100,
                   home_ppg=pl.col("pts").mean(),
                   goal_diff=pl.col("gd").mean())
              .sort(key))


def band(col, edges, labels):
    """Label each value with the band it falls in; edges are lower bounds."""
    expr = pl.lit(labels[0])
    for edge, label in zip(edges, labels[1:]):
        expr = pl.when(pl.col(col) >= edge).then(pl.lit(label)).otherwise(expr)
    return expr


km, alt = "travel_km", "altitude_diff_m"
outdoor = py.filter(pl.col("outdoor"))
python_results = {
    "q1_distance": summarize(py.with_columns(
        distance_band=band(km, [500, 1500, 3000],
                           ["1: <500 km", "2: 500-1,500 km", "3: 1,500-3,000 km", "4: >3,000 km"])),
        "distance_band"),
    "q1_time_zones": summarize(py, "time_zones_crossed"),
    "q1_direction": pl.concat([
        summarize(py, ["travel_direction", "time_zones_crossed"]),
        summarize(py, "travel_direction").with_columns(
            time_zones_crossed=pl.lit(None, pl.Int64)).select(
            "travel_direction", "time_zones_crossed", "games", "home_win_pct", "home_ppg", "goal_diff")]),
    "q2_altitude": summarize(py.with_columns(altitude_group=(
        pl.when(pl.col(alt) < -1000).then(pl.lit("1: < -1,000 m (Colorado or RSL away)"))
          .when(pl.col(alt) <= 1000).then(pl.lit("2: -1,000 to +1,000 m"))
          .when(pl.col("home_name") == "Real Salt Lake").then(pl.lit("3: > +1,000 m, at Real Salt Lake"))
          .otherwise(pl.lit("4: > +1,000 m, at Colorado")))), "altitude_group"),
    "q2_temperature": summarize(outdoor.with_columns(temperature_band=band(
        "temperature_2m", [5, 10, 15, 20, 25, 30],
        ["1: < 5 C", "2: 5-10 C", "3: 10-15 C", "4: 15-20 C", "5: 20-25 C", "6: 25-30 C",
         "7: 30 C and above"])), "temperature_band"),
    "q2_rain": summarize(outdoor.with_columns(rain_band=(
        pl.when(pl.col("precipitation") == 0).then(pl.lit("1: dry (0 mm/h)"))
          .when(pl.col("precipitation") < 1).then(pl.lit("2: light (0.1-0.9 mm/h)"))
          .otherwise(pl.lit("3: rain (1 mm/h and more)")))), "rain_band"),
    "q2_wind": summarize(outdoor.with_columns(wind_band=band(
        "wind_speed_10m", [10, 20, 25],
        ["1: < 10 km/h", "2: 10-20 km/h", "3: 20-25 km/h", "4: 25 km/h and above"])), "wind_band"),
}

# Home-road gap per team
long = pl.concat([
    py.select(team_id="home_team_id", venue=pl.lit("home"), points="pts"),
    py.select(team_id="away_team_id", venue=pl.lit("away"),
              points=pl.col("pts").replace_strict({3: 0, 1: 1, 0: 3}, return_dtype=pl.Int64))])
python_results["q2_altitude_teams"] = (
    long.group_by("team_id")
        .agg(home_games=(pl.col("venue") == "home").sum(),
             home_ppg=pl.col("points").filter(pl.col("venue") == "home").mean(),
             away_ppg=pl.col("points").filter(pl.col("venue") == "away").mean())
        .with_columns(home_road_gap=pl.col("home_ppg") - pl.col("away_ppg"))
        .join(teams, on="team_id")
        .select("team_name", "home_games", "home_ppg", "away_ppg", "home_road_gap"))


# ---------------------------------------------------------------- compare
out = []
def section(title, obj=""):
    out.append(f"\n== {title} ==\n{obj}\n")

section("Inputs", f"games {py.height}, outdoor {outdoor.height}, "
        f"games missing weather or conditions: {missing}")

queries = named_queries(QUERIES)
section("Named queries found in sql/queries.sql", ", ".join(queries) or "none")

all_ok = missing == 0 and len(queries) > 0
for name, py_df in python_results.items():
    if name not in queries:
        section(f"{name}: MISSING from {QUERIES}")
        all_ok = False
        continue
    sql_df = run(queries[name])
    keys = [c for c in py_df.columns if c in sql_df.columns and c not in TOL]
    # Keys as text, NULL (ROLLUP total rows) as "all", so both sides join cleanly
    as_key = [pl.col(k).cast(pl.Utf8).fill_null("all") for k in keys]
    both = sql_df.with_columns(as_key).join(py_df.with_columns(as_key), on=keys, how="full",
                                            suffix="_py", coalesce=True)
    bad = pl.lit(False)
    for col in [c for c in TOL if c in sql_df.columns and c in py_df.columns]:
        bad = bad | ((pl.col(col) - pl.col(f"{col}_py")).abs() > TOL[col]).fill_null(True)
    n_bad = both.filter(bad).height
    all_ok &= n_bad == 0
    section(f"{name}: {'OK' if n_bad == 0 else f'{n_bad} MISMATCHED ROWS'}",
            sql_df if n_bad == 0 else both.filter(bad))

section("Result", "PASS: every Step 4 query matches Python" if all_ok
        else "CHECK FAILED: see mismatches above")

text = "Step 4 findings cross-check (inspect_findings.py)\n" + "".join(out)
os.makedirs("notes", exist_ok=True)
with open(REPORT, "w") as f:
    f.write(text)
print(text)
print(f"Saved {REPORT}")
