"""
02_check_raw.py - Quality checks on the raw downloads. Does not change any files.

Checks:
    1. Playoff flag and how many regular-season games remain
    2. Regular-season games per season
    3. Games with a missing or unknown stadium, and how missing ones were filled
    4. Stadiums without coordinates, and whether data/manual/ covers them
    5. Who played at the stadiums filled in by hand

Run after 01_extract.py, from the Final Project folder:
    python3 scripts/02_check_raw.py
"""
import polars as pl

from common import RAW_DIR, MANUAL_COORDS, load_regular_games, load_stadium_coords

pl.Config.set_tbl_rows(30)

all_games = pl.read_csv(f"{RAW_DIR}/mls_games_2017_2025.csv")
regular = load_regular_games()
stadia = pl.read_csv(f"{RAW_DIR}/mls_stadia.csv")
teams = pl.read_csv(f"{RAW_DIR}/mls_teams.csv")
manual = pl.read_csv(MANUAL_COORDS)
home = teams.select(pl.col("team_id").alias("home_team_id"), pl.col("team_name").alias("home"))
away = teams.select(pl.col("team_id").alias("away_team_id"), pl.col("team_name").alias("away"))
names = stadia.select("stadium_id", "stadium_name")

# 1. Playoff flag
print("1. knockout_game values (true = playoff game):")
print(all_games["knockout_game"].value_counts())
print(f"All games: {all_games.height} | Regular season: {regular.height} | "
      f"Playoffs removed: {all_games.height - regular.height}")

# 2. Regular-season games per season
print("\n2. Regular-season games per season:")
print(regular.group_by("season_name").len().sort("season_name"))

# 3. Missing and unknown stadiums
print(f"\n3. Games with no stadium_id in the raw data: {regular['stadium_imputed'].sum()}")
print("   Filled with the home team's usual stadium that season:")
print(regular.filter(pl.col("stadium_imputed"))
      .join(home, on="home_team_id", how="left")
      .join(names, on="stadium_id", how="left")
      .select("date_time_utc", "home", "stadium_name", "attendance")
      .sort("date_time_utc"))
still_missing = regular.filter(pl.col("stadium_id").is_null()).height
unknown = regular.filter(~pl.col("stadium_id").is_in(stadia["stadium_id"].implode())).height
print(f"   Still without a stadium after filling: {still_missing}")
print(f"   Games with a stadium_id not in the stadium list: {unknown}")

# 4. Missing coordinates and manual coverage
coords = load_stadium_coords()
no_coords_raw = stadia.filter(pl.col("latitude").is_null())["stadium_id"]
used = (regular.filter(pl.col("stadium_id").is_in(no_coords_raw.implode()))
        .join(names, on="stadium_id")
        .group_by("stadium_id", "stadium_name").len()
        .sort("len", descending=True))
print(f"\n4. Regular-season games at stadiums without ASA coordinates: {used['len'].sum()}")
print(used)
uncovered = (regular.join(coords, on="stadium_id", how="left")
             .filter(pl.col("latitude").is_null()).height)
if uncovered == 0:
    print("   All games have coordinates after applying the manual file.")
else:
    print(f"   STILL MISSING coordinates for {uncovered} games - check the manual file.")

# 5. Games at the manually filled stadiums
print("\n5. Regular-season games at manually filled stadiums:")
print(regular
      .filter(pl.col("stadium_id").is_in(manual["stadium_id"].implode()))
      .join(names, on="stadium_id")
      .join(home, on="home_team_id")
      .join(away, on="away_team_id")
      .group_by("stadium_name", "home", "away", "season_name").len()
      .sort("stadium_name", "season_name"))