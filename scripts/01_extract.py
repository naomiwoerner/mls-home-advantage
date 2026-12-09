"""
01_extract.py - Download raw MLS data from the American Soccer Analysis (ASA) API.

Output (data/raw/):
    mls_games_<season>.csv     one file per season (2017-2025)
    mls_games_2017_2025.csv    all seasons combined
    mls_stadia.csv             stadiums: location, capacity, roof, turf
    mls_teams.csv              teams: IDs and names

Raw files are never edited by hand. Corrections live in data/manual/.

Run from the Final Project folder:
    python3 scripts/01_extract.py
"""
import os
import time

import polars as pl
import requests

BASE_URL = "https://app.americansocceranalysis.com/api/v1/mls"
SEASONS = range(2017, 2026)  # 2017 through 2025
RAW_DIR = "data/raw"


def fetch(endpoint, params=None):
    """Call one ASA API endpoint and return the result as a DataFrame."""
    response = requests.get(f"{BASE_URL}/{endpoint}", params=params, timeout=60)
    response.raise_for_status()
    return pl.DataFrame(response.json())


def main():
    os.makedirs(RAW_DIR, exist_ok=True)

    # 1. Games, one season at a time
    frames = []
    for season in SEASONS:
        df = fetch("games", {"season_name": str(season)})
        df.write_csv(f"{RAW_DIR}/mls_games_{season}.csv")
        frames.append(df)
        print(f"Games {season}: {df.height}")
        time.sleep(1)  # be polite to the API

    games = pl.concat(frames, how="diagonal_relaxed")
    games.write_csv(f"{RAW_DIR}/mls_games_2017_2025.csv")
    duplicates = games.height - games["game_id"].n_unique()
    print(f"Games total: {games.height} (duplicate game IDs: {duplicates})")

    # 2. Stadiums (called directly: the itscalledsoccer package's
    #    get_stadia() fails when combining leagues with different columns)
    stadia = fetch("stadia")
    stadia.write_csv(f"{RAW_DIR}/mls_stadia.csv")
    print(f"Stadiums: {stadia.height}")

    # 3. Teams
    teams = fetch("teams")
    teams.write_csv(f"{RAW_DIR}/mls_teams.csv")
    print(f"Teams: {teams.height}")

    print(f"\nAll raw files saved to {RAW_DIR}/")


if __name__ == "__main__":
    main()