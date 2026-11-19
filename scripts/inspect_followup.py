"""
inspect_followup.py - Step 1 follow-up checks on the current data
(regular season, 2017-2025 without 2020 and 2021). Read-only: changes no data.

Checks:
    1. Weather extremes at kickoff: the 5 coldest, hottest, driest,
       wettest and windiest kickoffs, with stadium, roof and teams
    2. Attendance: zeros and other implausibly low values

Output: printed report + notes/followup_report.txt
Run from the Final Project folder:
    python3 scripts/inspect_followup.py
"""
import io
import os
from contextlib import redirect_stdout

import polars as pl

from common import RAW_DIR, MANUAL_COORDS, load_regular_games

pl.Config.set_tbl_rows(60)
pl.Config.set_tbl_cols(20)
pl.Config.set_tbl_width_chars(200)
pl.Config.set_fmt_str_lengths(40)

EXCLUDED_SEASONS = [2020, 2021]
LOW_ATTENDANCE = 1000  # below this, a "recorded" attendance is not plausible for MLS


def build():
    """One row per game: game, teams, stadium, roof and weather at the kickoff hour."""
    games = (load_regular_games()  # already drops 2020-21 if common.py does; repeated here to be safe
             .filter(~pl.col("season_name").is_in(EXCLUDED_SEASONS))
             .with_columns(kickoff=pl.col("date_time_utc").str.to_datetime(
                 "%Y-%m-%d %H:%M:%S UTC", time_zone="UTC")))

    stadia = pl.read_csv(f"{RAW_DIR}/mls_stadia.csv").select("stadium_id", "stadium_name", "city", "roof")
    manual = pl.read_csv(MANUAL_COORDS)
    if "roof" in manual.columns:  # supplement fills roof for the 4 stadiums ASA leaves empty
        stadia = (stadia.join(manual.select("stadium_id", pl.col("roof").alias("roof_manual")),
                              on="stadium_id", how="left")
                  .with_columns(pl.coalesce("roof", "roof_manual").alias("roof"))
                  .drop("roof_manual"))

    teams = pl.read_csv(f"{RAW_DIR}/mls_teams.csv")
    home = teams.select(pl.col("team_id").alias("home_team_id"), pl.col("team_abbreviation").alias("home"))
    away = teams.select(pl.col("team_id").alias("away_team_id"), pl.col("team_abbreviation").alias("away"))

    weather = (pl.read_csv(f"{RAW_DIR}/weather_hourly.csv")
               .with_columns(time=pl.col("time").str.to_datetime("%Y-%m-%dT%H:%M", time_zone="UTC")))

    df = (games
          .with_columns(time=pl.col("kickoff").dt.truncate("1h"))
          .join(weather, on=["stadium_id", "time"], how="left")
          .join(stadia, on="stadium_id", how="left")
          .join(home, on="home_team_id", how="left")
          .join(away, on="away_team_id", how="left"))
    assert df.height == games.height, "weather join duplicated games"
    return df


def show(df, col, descending, label, n=5):
    print(f"\n{label}")
    print(df.sort(col, descending=descending, nulls_last=True)
          .select("game_id", "date_time_utc", "home", "away", "stadium_name", "city", "roof",
                  "temperature_2m", "apparent_temperature", "relative_humidity_2m",
                  "precipitation", "wind_speed_10m")
          .head(n))


def report():
    df = build()
    n = df.height
    print("=" * 70)
    print(f"Games checked: {n} (seasons {sorted(df['season_name'].unique().to_list())})")
    print("Games without weather at kickoff hour:", df["temperature_2m"].null_count())
    print("Games with unknown roof status:", df["roof"].null_count())

    print("\n" + "=" * 70)
    print("1. WEATHER EXTREMES AT KICKOFF (UTC time shown; local evening = next UTC day)")
    print("=" * 70)
    print(df.select(
        pl.col("temperature_2m").min().alias("temp_min"), pl.col("temperature_2m").max().alias("temp_max"),
        pl.col("relative_humidity_2m").min().alias("hum_min"), pl.col("relative_humidity_2m").max().alias("hum_max"),
        pl.col("precipitation").max().alias("rain_max"), pl.col("wind_speed_10m").max().alias("wind_max")))
    show(df, "temperature_2m", False, "Coldest kickoffs:")
    show(df, "temperature_2m", True, "Hottest kickoffs:")
    show(df, "relative_humidity_2m", False, "Driest kickoffs (lowest humidity):")
    show(df, "precipitation", True, "Wettest kickoffs (mm in the kickoff hour):")
    show(df, "wind_speed_10m", True, "Windiest kickoffs:")

    print("\nHow many games sit in the tails (outdoor games only):")
    outdoor = df.filter(pl.col("roof") == False)
    print(outdoor.select(
        below_0c=(pl.col("temperature_2m") < 0).sum(),
        above_35c=(pl.col("temperature_2m") > 35).sum(),
        humidity_below_10=(pl.col("relative_humidity_2m") < 10).sum(),
        rain_above_10mm=(pl.col("precipitation") > 10).sum(),
        wind_above_40kmh=(pl.col("wind_speed_10m") > 40).sum(),
    ))

    print("\n" + "=" * 70)
    print("2. ATTENDANCE")
    print("=" * 70)
    low = df.filter(pl.col("attendance") < LOW_ATTENDANCE)
    print(f"Games with attendance below {LOW_ATTENDANCE}: {low.height} "
          f"(zeros: {(df['attendance'] == 0).sum()})")
    print(low.group_by("season_name").len().sort("season_name"))
    print(low.select("game_id", "date_time_utc", "home", "away", "stadium_name", "attendance")
          .sort("date_time_utc"))
    print("Lowest attendances at or above the cutoff:")
    print(df.filter(pl.col("attendance") >= LOW_ATTENDANCE).sort("attendance")
          .select("date_time_utc", "home", "stadium_name", "attendance").head(5))


if __name__ == "__main__":
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        report()
    text = buffer.getvalue()
    print(text)
    os.makedirs("notes", exist_ok=True)
    with open("notes/followup_report.txt", "w") as f:
        f.write(text)
    print("Saved to notes/followup_report.txt")