"""
inspect_conditions.py - Python cross-check of the SQL view game_conditions (read-only).

Recomputes every derived measure from the raw files, independently of SQL:
home bases, haversine travel distance, time-zone shift at kickoff (zoneinfo,
so daylight saving time is applied), direction, altitude difference, outdoor.
Then reads game_conditions from the database and compares game by game.
Writes notes/conditions_report.txt. Does not change any data.

Run from the project folder:  python3 scripts/inspect_conditions.py
Needs DATABASE_URL in .env (same as 05_load.py).
"""
import glob
import math
import os
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import polars as pl

from common import load_regular_games, load_stadium_coords
from timezones import add_timezone

REPORT = "notes/conditions_report.txt"
EXCLUDED_SEASONS = [2020, 2021]
KM_TOLERANCE = 0.2      # view rounds to 0.1 km
ALT_TOLERANCE = 1       # view rounds to whole metres

pl.Config.set_tbl_rows(40)
pl.Config.set_tbl_width_chars(200)
pl.Config.set_tbl_cols(12)
pl.Config.set_fmt_str_lengths(28)


# ---------------------------------------------------------------- database
def database_url():
    if os.environ.get("DATABASE_URL"):
        return os.environ["DATABASE_URL"]
    with open(".env") as f:
        for line in f:
            if line.strip().startswith("DATABASE_URL"):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    raise SystemExit("DATABASE_URL not found in the environment or .env")


def read_view():
    sql = """SELECT game_id, travel_km::float8 AS travel_km, tz_shift_h,
                    time_zones_crossed, travel_direction, altitude_diff_m,
                    outdoor, home_at_base, away_base_stadium_id
             FROM game_conditions"""
    try:
        import psycopg2 as driver
    except ImportError:
        import psycopg as driver
    with driver.connect(database_url()) as con:
        cur = con.cursor()
        cur.execute(sql)
        cols = [d[0] for d in cur.description]
        return pl.DataFrame(cur.fetchall(), schema=cols, orient="row")


# ---------------------------------------------------------------- Python side
def haversine_km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


def utc_offset_h(kickoff, tz):
    return kickoff.astimezone(ZoneInfo(tz)).utcoffset().total_seconds() / 3600


games = load_regular_games().filter(~pl.col("season_name").is_in(EXCLUDED_SEASONS))
teams = dict(pl.read_csv("data/raw/mls_teams.csv").select("team_id", "team_name").iter_rows())

elev_all = pl.concat([pl.read_csv(f, columns=["stadium_id", "elevation_m"]).unique()
                      for f in glob.glob("data/raw/weather/*.csv")]).unique()
assert elev_all["stadium_id"].is_duplicated().sum() == 0, "A stadium has more than one elevation"

stadia = (add_timezone(load_stadium_coords()
                       .filter(pl.col("stadium_id").is_in(games["stadium_id"].unique().implode())))
          .join(elev_all, on="stadium_id", how="left"))
S = {r["stadium_id"]: r for r in stadia.iter_rows(named=True)}

# Home base: most home games that season, ties to the lower stadium_id (same rule as the view)
base = (games.group_by("home_team_id", "season_name", "stadium_id").len()
        .sort(["home_team_id", "season_name", "len", "stadium_id"],
              descending=[False, False, True, False])
        .unique(subset=["home_team_id", "season_name"], keep="first", maintain_order=True))
B = {(r["home_team_id"], r["season_name"]): r["stadium_id"] for r in base.iter_rows(named=True)}

rows = []
for g in games.iter_rows(named=True):
    k = datetime.strptime(g["date_time_utc"], "%Y-%m-%d %H:%M:%S UTC").replace(tzinfo=timezone.utc)
    s = S[g["stadium_id"]]
    a = S[B[(g["away_team_id"], g["season_name"])]]
    shift = utc_offset_h(k, s["timezone"]) - utc_offset_h(k, a["timezone"])
    rows.append({
        "game_id": g["game_id"], "season": g["season_name"],
        "home": teams[g["home_team_id"]], "away": teams[g["away_team_id"]],
        "stadium": s["stadium_name"], "away_base": a["stadium_name"],
        "py_away_base_id": a["stadium_id"],
        "py_home_at_base": g["stadium_id"] == B[(g["home_team_id"], g["season_name"])],
        "py_km": haversine_km(a["latitude"], a["longitude"], s["latitude"], s["longitude"]),
        "py_shift": int(shift),
        "py_dir": "eastward" if shift > 0 else "westward" if shift < 0 else "none",
        "py_alt": s["elevation_m"] - a["elevation_m"],
        "py_outdoor": not bool(s["roof"]),
    })
py = pl.DataFrame(rows)

# ---------------------------------------------------------------- compare
view = read_view()
both = py.join(view, on="game_id", how="full", coalesce=True)

out = []
def section(title, obj=""):
    out.append(f"\n== {title} ==\n{obj}\n")

section("Row counts", f"view {view.height}, Python {py.height}, "
        f"distinct game_id in view {view['game_id'].n_unique()}, "
        f"missing on either side {both.filter(pl.col('travel_km').is_null() | pl.col('py_km').is_null()).height}")

checks = {
    "away base": pl.col("away_base_stadium_id") != pl.col("py_away_base_id"),
    "home_at_base": pl.col("home_at_base") != pl.col("py_home_at_base"),
    "travel_km": (pl.col("travel_km") - pl.col("py_km")).abs() > KM_TOLERANCE,
    "tz_shift_h": pl.col("tz_shift_h") != pl.col("py_shift"),
    "time_zones_crossed": pl.col("time_zones_crossed") != pl.col("py_shift").abs(),
    "travel_direction": pl.col("travel_direction") != pl.col("py_dir"),
    "altitude_diff_m": (pl.col("altitude_diff_m") - pl.col("py_alt")).abs() > ALT_TOLERANCE,
    "outdoor": pl.col("outdoor") != pl.col("py_outdoor"),
}
mismatches = {name: both.filter(expr).height for name, expr in checks.items()}
section("Mismatches between view and Python (expect all 0)",
        "\n".join(f"{name:<20}{n}" for name, n in mismatches.items()))
for name, expr in checks.items():
    if mismatches[name]:
        section(f"First mismatches: {name}", both.filter(expr).head(10))

section("Sanity checks on the view",
        f"NULLs in any measure: {view.select(pl.all().null_count()).sum_horizontal().item()}\n"
        f"travel_km min / mean / max: {view['travel_km'].min():.1f} / "
        f"{view['travel_km'].mean():.0f} / {view['travel_km'].max():.1f}\n"
        f"tz_shift_h range: {view['tz_shift_h'].min()} to {view['tz_shift_h'].max()}\n"
        f"altitude_diff_m range: {view['altitude_diff_m'].min()} to {view['altitude_diff_m'].max()}\n"
        f"outdoor games: {view['outdoor'].sum()}   not at home base: {(~view['home_at_base']).sum()}")

section("Games by time zones crossed and direction",
        view.group_by("time_zones_crossed", "travel_direction").len()
            .sort("time_zones_crossed", "travel_direction"))

km = pl.col("travel_km")
bands = (view.with_columns(
            pl.when(km < 500).then(pl.lit("1: <500"))
              .when(km < 1500).then(pl.lit("2: 500-1,500"))
              .when(km < 3000).then(pl.lit("3: 1,500-3,000"))
              .otherwise(pl.lit("4: >3,000")).alias("band"))
         .group_by("band").len().sort("band"))
section("Games by travel distance band (planned Step 4 bands)", bands)

show = ["season", "home", "away", "stadium", "away_base", "travel_km", "tz_shift_h",
        "travel_direction", "altitude_diff_m", "outdoor"]
spot = (both.filter(
            (pl.col("away").str.contains("Seattle") & pl.col("home").str.contains("Atlanta"))
            | (pl.col("away").str.contains("New York City") & pl.col("stadium").str.contains("Red Bull"))
            | (pl.col("home").str.contains("Colorado") & pl.col("away").str.contains("Orlando")))
        .sort("season", descending=True).unique(["home", "away", "stadium"], keep="first")
        .select(show))
section("Spot checks (compare with a map)", spot)
section("Longest trips", both.sort("travel_km", descending=True).head(3).select(show))
section("Shortest trips", both.sort("travel_km").head(3).select(show))

ok = all(n == 0 for n in mismatches.values()) and view.height == py.height == view["game_id"].n_unique()
section("Result", "PASS: view matches Python for every game" if ok else "CHECK FAILED: see mismatches above")

text = "Derived measures report (inspect_conditions.py)\n" + "".join(out)
with open(REPORT, "w") as f:
    f.write(text)
print(text)
print(f"Saved {REPORT}")
