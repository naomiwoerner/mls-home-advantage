"""
03_weather.py - Download hourly historical weather for every stadium-season
from the Open-Meteo Historical Weather API (ERA5 reanalysis).

For each stadium and season, it downloads hourly weather from the first to the
last regular-season game played there. Times are in UTC so they line up with
date_time_utc in the games data.

Output:
    data/raw/weather/<stadium_id>_<season>.csv   one file per stadium-season
    data/raw/weather_hourly.csv                  all files combined

Rerunnable: files that already exist are skipped, so an interrupted run can
simply be started again.

Weather data by Open-Meteo.com (CC BY 4.0), free for non-commercial use.

Run from the Final Project folder (after 01_extract.py):
    python3 scripts/03_weather.py
"""
import glob
import os
import time

import polars as pl
import requests

from common import RAW_DIR, load_regular_games, load_stadium_coords

WEATHER_DIR = f"{RAW_DIR}/weather"
URL = "https://archive-api.open-meteo.com/v1/archive"
VARIABLES = [
    "temperature_2m",        # deg C, 2 m above ground
    "relative_humidity_2m",  # %
    "apparent_temperature",  # deg C, "feels like" (heat + humidity + wind)
    "precipitation",         # mm in the hour
    "wind_speed_10m",        # km/h
]
TEST_MODE = False   
PAUSE_SECONDS = 2  # wait between requests to stay within Open-Meteo's free limits


def stadium_seasons():
    """First and last regular-season game date (UTC) per stadium and season."""
    games = load_regular_games().with_columns(
        pl.col("date_time_utc").str.slice(0, 10).alias("date"))
    return (games.group_by("stadium_id", "season_name")
            .agg(pl.col("date").min().alias("start_date"),
                 pl.col("date").max().alias("end_date"))
            .sort("season_name", "stadium_id"))


def fetch_weather(lat, lon, start_date, end_date):
    """Download hourly weather for one location and date range."""
    params = {
        "latitude": lat,
        "longitude": lon,
        "start_date": start_date,
        "end_date": end_date,
        "hourly": ",".join(VARIABLES),
        "timezone": "GMT",
    }
    for _ in range(5):
        response = requests.get(URL, params=params, timeout=120)
        if response.status_code == 429:  # too many requests
            print("    Rate limit reached - waiting 65 seconds...")
            time.sleep(65)
            continue
        response.raise_for_status()
        data = response.json()
        return (pl.DataFrame(data["hourly"])
                .with_columns(pl.lit(data["elevation"]).alias("elevation_m")))
    raise RuntimeError("Still rate-limited after 5 tries. Wait a while and rerun.")


def main():
    coords = load_stadium_coords().select("stadium_id", "latitude", "longitude")
    jobs = stadium_seasons().join(coords, on="stadium_id", how="left")

    missing = jobs.filter(pl.col("latitude").is_null())
    if missing.height > 0:
        print("Stopping: these stadiums have no coordinates. Add them to the manual file:")
        print(missing)
        return

    if TEST_MODE:
        jobs = jobs.head(2)
        print("TEST MODE: downloading 2 stadium-seasons only.\n")

    os.makedirs(WEATHER_DIR, exist_ok=True)
    for i, job in enumerate(jobs.iter_rows(named=True), start=1):
        path = f"{WEATHER_DIR}/{job['stadium_id']}_{job['season_name']}.csv"
        label = f"[{i}/{jobs.height}] {job['stadium_id']} {job['season_name']}"
        if os.path.exists(path):
            print(f"{label}: already downloaded, skipping")
            continue
        df = fetch_weather(job["latitude"], job["longitude"], job["start_date"], job["end_date"])
        df = df.with_columns(pl.lit(job["stadium_id"]).alias("stadium_id"))
        df.write_csv(path)
        print(f"{label}: {df.height} hours ({job['start_date']} to {job['end_date']})")
        time.sleep(PAUSE_SECONDS)

    files = sorted(glob.glob(f"{WEATHER_DIR}/*.csv"))
    combined = pl.concat([pl.read_csv(f) for f in files], how="vertical_relaxed")
    combined.write_csv(f"{RAW_DIR}/weather_hourly.csv")
    print(f"\nCombined {len(files)} files: {combined.height} hourly rows -> {RAW_DIR}/weather_hourly.csv")
    print(combined.head(3))


if __name__ == "__main__":
    main()