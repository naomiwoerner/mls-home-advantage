"""
inspect_step6.py - Python cross-check of the Step 6 queries (read-only).

Runs the three Step 6 queries (-- name: s6_*) from sql/queries.sql against the
database and recomputes them in Python from the raw game file, with the same
rules as the pipeline (common.py: regular season only, 2020 and 2021 removed).
Only scores, teams, seasons and kickoff times are needed, so no weather or
stadium data is involved.

Writes notes/step6_check.txt. Does not change any data.

Run from the project folder:  python3 scripts/inspect_step6.py
Needs DATABASE_URL in .env (same as 05_load.py).
"""
import os
import re

import polars as pl

from common import load_regular_games

REPORT = "notes/step6_check.txt"
QUERIES = "sql/queries.sql"
EXCLUDED_SEASONS = [2020, 2021]

pl.Config.set_tbl_rows(40)
pl.Config.set_tbl_width_chars(200)
pl.Config.set_tbl_cols(12)
pl.Config.set_fmt_str_lengths(40)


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
    text = open(path).read()
    parts = re.split(r"^-- name:\s*(\S+)\s*$", text, flags=re.M)
    return {parts[i]: parts[i + 1].strip() for i in range(1, len(parts), 2)}


# ---------------------------------------------------------------- Python side
hs, as_ = pl.col("home_score"), pl.col("away_score")
games = (load_regular_games()
         .filter(~pl.col("season_name").is_in(EXCLUDED_SEASONS))
         .rename({"season_name": "season"})
         .with_columns(
             kick=pl.col("date_time_utc").str.to_datetime("%Y-%m-%d %H:%M:%S UTC", time_zone="UTC"),
             home_pts=pl.when(hs > as_).then(3).when(hs == as_).then(1).otherwise(0),
             away_pts=pl.when(hs < as_).then(3).when(hs == as_).then(1).otherwise(0),
             gd=hs - as_,
             win=(hs > as_).cast(pl.Float64)))
teams = pl.read_csv("data/raw/mls_teams.csv").select("team_id", "team_name")
results = {}

# s6_season_trend
s = (games.group_by("season").agg(games=pl.len(), home_pts=pl.col("home_pts").sum(),
                                   away_pts=pl.col("away_pts").sum(),
                                   home_win_pct=pl.col("win").mean() * 100,
                                   goal_diff=pl.col("gd").mean())
     .sort("season")
     .with_columns(home_ppg=pl.col("home_pts") / pl.col("games"),
                   home_road_gap=(pl.col("home_pts") - pl.col("away_pts")) / pl.col("games")))
s = s.with_columns(
    home_ppg_change=pl.col("home_ppg") - pl.col("home_ppg").shift(1),
    home_ppg_3season_avg=pl.col("home_pts").rolling_sum(3, min_samples=1)
                         / pl.col("games").rolling_sum(3, min_samples=1))
results["s6_season_trend"] = (["season"], s.select(
    "season", "games", "home_win_pct", "home_ppg", "home_road_gap", "goal_diff",
    "home_ppg_change", "home_ppg_3season_avg"))

# s6_team_gap_by_season
long = pl.concat([
    games.select("season", team_id="home_team_id", venue=pl.lit("home"), points="home_pts"),
    games.select("season", team_id="away_team_id", venue=pl.lit("away"), points="away_pts")])
ts = (long.group_by("team_id", "season")
      .agg(gap=pl.col("points").filter(pl.col("venue") == "home").mean()
           - pl.col("points").filter(pl.col("venue") == "away").mean())
      .with_columns(gap=pl.col("gap").round(6))
      .with_columns(season_rank=pl.col("gap").rank("min", descending=True).over("season")))
results["s6_team_gap_by_season"] = (["team_name"], ts.group_by("team_id").agg(
    seasons=pl.len(), avg_season_gap=pl.col("gap").mean(),
    avg_rank=pl.col("season_rank").mean(),
    top5_seasons=(pl.col("season_rank") <= 5).sum(),
    seasons_gap_positive=(pl.col("gap") > 0).sum(),
    best_rank=pl.col("season_rank").min(), worst_rank=pl.col("season_rank").max())
    .join(teams, on="team_id").drop("team_id"))

# s6_rest_days
team_games = pl.concat([
    games.select("game_id", "season", "kick", team_id="home_team_id", venue=pl.lit("home")),
    games.select("game_id", "season", "kick", team_id="away_team_id", venue=pl.lit("away"))])
team_games = (team_games.sort("kick")
              .with_columns(rest=(pl.col("kick") - pl.col("kick").shift(1).over(["team_id", "season"]))
                            .dt.total_seconds() / 86400))
per_game = (games.select("game_id", "home_pts", "gd", "win")
            .join(team_games.filter(pl.col("venue") == "home").select("game_id", home_rest="rest"), on="game_id")
            .join(team_games.filter(pl.col("venue") == "away").select("game_id", away_rest="rest"), on="game_id")
            .drop_nulls(["home_rest", "away_rest"])
            .with_columns(d=(pl.col("home_rest") - pl.col("away_rest")).round(6)))
per_game = per_game.with_columns(rest_advantage=
    pl.when(pl.col("d") >= 2).then(pl.lit("1: home rested 2+ days longer"))
      .when(pl.col("d") > -2).then(pl.lit("2: within 2 days"))
      .otherwise(pl.lit("3: away rested 2+ days longer")))
results["s6_rest_days"] = (["rest_advantage"], per_game.group_by("rest_advantage").agg(
    games=pl.len(), avg_home_rest=pl.col("home_rest").mean(), avg_away_rest=pl.col("away_rest").mean(),
    home_win_pct=pl.col("win").mean() * 100, home_ppg=pl.col("home_pts").mean(),
    goal_diff=pl.col("gd").mean()))


# ---------------------------------------------------------------- compare
# SQL rounds to 1 or 2 decimals, so a difference up to half the last digit
# (plus a little) is a match.
TOL = {"home_win_pct": 0.06, "avg_rank": 0.06, "avg_home_rest": 0.06, "avg_away_rest": 0.06}
DEFAULT_TOL = 0.006

out = [f"Step 6 query cross-check (inspect_step6.py)\n\nGames in Python: {games.height}\n"]
queries = named_queries(QUERIES)
all_ok = True
for name, (keys, py_df) in results.items():
    if name not in queries:
        out.append(f"\n== {name}: MISSING from {QUERIES} ==\n")
        all_ok = False
        continue
    sql_df = run(queries[name])
    both = sql_df.join(py_df, on=keys, how="full", suffix="_py", coalesce=True)
    bad = pl.lit(False)
    for col in [c for c in py_df.columns if c not in keys]:
        tol = TOL.get(col, DEFAULT_TOL)
        diff = (pl.col(col).cast(pl.Float64) - pl.col(f"{col}_py").cast(pl.Float64)).abs()
        # NULL on both sides (the first season's change) is a match;
        # NULL on one side only is a mismatch
        bad = (bad | (diff > tol).fill_null(False)
               | (pl.col(col).is_null() != pl.col(f"{col}_py").is_null()))
    n_bad = both.filter(bad).height
    all_ok &= n_bad == 0 and sql_df.height == py_df.height
    status = "OK" if n_bad == 0 else f"{n_bad} MISMATCHED ROWS"
    out.append(f"\n== {name}: {status} (rows: SQL {sql_df.height}, Python {py_df.height}) ==\n"
               f"{sql_df if n_bad == 0 else both.filter(bad)}\n")

out.append("\n== Result ==\n" + ("PASS: every Step 6 query matches Python" if all_ok
                                 else "CHECK FAILED: see mismatches above") + "\n")
text = "".join(out)
os.makedirs("notes", exist_ok=True)
with open(REPORT, "w") as f:
    f.write(text)
print(text)
print(f"Saved {REPORT}")
