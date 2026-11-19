"""
04_transform.py - Turn the raw files into four clean tables for the database.

Output (data/processed/):
    teams.csv         one row per team
    stadiums.csv      one row per stadium, with elevation from the weather files
    games.csv         regular-season games only (rules in common.py); attendance < 1,000 stored as NULL
    game_weather.csv  weather at the kickoff hour, one row per game

The script stops with an error if a check fails, so bad data never reaches the
database. Raw files are never changed.

Each stadium's time zone (IANA name) is derived from its coordinates
(timezones.py).

Run from the Final Project folder (after 03_weather.py):
    python3 scripts/04_transform.py
"""
import os

import polars as pl

from common import EXCLUDED_SEASONS, RAW_DIR, load_regular_games, load_stadium_coords
from timezones import add_timezone, check_timezones

OUT_DIR = "data/processed"
EXPECTED_GAMES = 3145
MIN_ATTENDANCE = 1000  # below this, attendance was not recorded (0) or is an entry error

def build_teams(games):
    # Only teams that appear in the study's games.
    used = games["home_team_id"].to_list() + games["away_team_id"].to_list()
    return (pl.read_csv(f"{RAW_DIR}/mls_teams.csv")
            .filter(pl.col("team_id").is_in(used))
            .select("team_id", "team_name"))


def build_games():
    return (load_regular_games()
            .with_columns(
                pl.col("date_time_utc").str.slice(0, 19)
                  .str.to_datetime("%Y-%m-%d %H:%M:%S").alias("kickoff"))
            .select(
                "game_id",
                pl.col("season_name").alias("season"),
                "kickoff",
                "home_team_id", "away_team_id", "stadium_id",
                "home_score", "away_score",
                # 52 zeros mean "not recorded" and one value of 16 is an entry
                # error; all are stored as NULL (unknown) instead of a fake number
                pl.when(pl.col("attendance") < MIN_ATTENDANCE).then(None)
                  .otherwise(pl.col("attendance")).alias("attendance"),
                "stadium_imputed"))


def load_weather():
    return (pl.read_csv(f"{RAW_DIR}/weather_hourly.csv",
                        schema_overrides={c: pl.Float64 for c in [
                            "temperature_2m", "relative_humidity_2m",
                            "apparent_temperature", "precipitation",
                            "wind_speed_10m", "elevation_m"]})
            .with_columns(pl.col("time").str.to_datetime("%Y-%m-%dT%H:%M")))


def build_stadiums(games, weather):
    # Only stadiums that host the study's games.
    # Open-Meteo returns one elevation per request; a stadium's value is the same
    # in every season, so the first one is used.
    elevation = (weather.group_by("stadium_id")
                 .agg(pl.col("elevation_m").first()))
    # Time zones are looked up after the coordinates are merged (ASA + manual file).
    stadiums = add_timezone(
        load_stadium_coords()
        .filter(pl.col("stadium_id").is_in(games["stadium_id"].to_list()))
        .join(elevation, on="stadium_id", how="left"))
    return (stadiums
            .select(pl.col("stadium_id"),
                    pl.col("stadium_name").alias("name"),
                    "city", "latitude", "longitude", "elevation_m", "timezone",
                    "roof", "turf"))


def build_game_weather(games, weather):
    # Weather is hourly, so each kickoff is matched to the start of its hour.
    return (games.select("game_id", "stadium_id",
                         pl.col("kickoff").dt.truncate("1h").alias("time"))
            .join(weather, on=["stadium_id", "time"], how="left")
            .select("game_id",
                    pl.col("temperature_2m").alias("temperature_c"),
                    pl.col("relative_humidity_2m").alias("humidity_pct"),
                    pl.col("apparent_temperature").alias("apparent_temp_c"),
                    pl.col("precipitation").alias("precipitation_mm"),
                    pl.col("wind_speed_10m").alias("wind_kmh")))


def check(condition, message):
    if not condition:
        raise SystemExit(f"CHECK FAILED: {message}")
    print(f"  ok: {message}")


def run_checks(teams, stadiums, games, game_weather):
    print("Checks:")
    check(games.height == EXPECTED_GAMES, f"{EXPECTED_GAMES} regular-season games")
    check(game_weather.height == EXPECTED_GAMES, f"{EXPECTED_GAMES} weather rows")
    check(teams["team_id"].n_unique() == teams.height, "team_id is unique")
    check(stadiums["stadium_id"].n_unique() == stadiums.height, "stadium_id is unique")
    check(games["game_id"].n_unique() == games.height, "game_id is unique")
    check(game_weather["game_id"].n_unique() == game_weather.height,
          "one weather row per game")

    team_ids = teams["team_id"].to_list()
    check(games["home_team_id"].is_in(team_ids).all()
          and games["away_team_id"].is_in(team_ids).all(),
          "every game's teams exist in teams")
    check(games["stadium_id"].is_in(stadiums["stadium_id"].to_list()).all(),
          "every game's stadium exists in stadiums")
    check(game_weather.null_count().sum_horizontal().item() == 0,
          "no missing weather values")

    check(stadiums.select("latitude", "longitude", "elevation_m", "roof")
          .null_count().sum_horizontal().item() == 0,
          "every stadium has coordinates, elevation and roof status")
    check(not games["season"].is_in(EXCLUDED_SEASONS).any(),
          "no games from excluded seasons")

    check(not (games["attendance"] < MIN_ATTENDANCE).any(),
          f"no attendance below {MIN_ATTENDANCE} (unrecorded values are NULL)")
    print(f"  info: {games['attendance'].null_count()} games with attendance NULL")

def main():
    weather = load_weather()
    games = build_games()
    teams = build_teams(games)
    stadiums = build_stadiums(games, weather)
    print("Time zones:")
    check_timezones(stadiums)
    game_weather = build_game_weather(games, weather)

    run_checks(teams, stadiums, games, game_weather)

    os.makedirs(OUT_DIR, exist_ok=True)
    tables = {"teams": teams, "stadiums": stadiums, "games": games,
              "game_weather": game_weather}
    print("\nWritten:")
    for name, table in tables.items():
        table.write_csv(f"{OUT_DIR}/{name}.csv")
        print(f"  {OUT_DIR}/{name}.csv: {table.height} rows")


if __name__ == "__main__":
    main()
