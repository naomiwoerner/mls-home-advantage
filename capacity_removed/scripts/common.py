"""
common.py - Shared helpers used by several pipeline scripts.

Keeping these rules in one place means every script (checks, weather,
later the database load) uses exactly the same definition of the data.
"""
import polars as pl

RAW_DIR = "data/raw"
MANUAL_COORDS = "data/manual/stadium_coords_manual.csv"
EXCLUDED_SEASONS = [2020, 2021]


def load_regular_games():
    """Regular-season MLS games in the study, with missing stadiums filled in.

    Rule 1: playoff games (knockout_game = true) are excluded. Playoff hosts are
            usually the stronger team, which would inflate home advantage.
    Rule 2: the 2020 and 2021 seasons are excluded because COVID changed what a
            home game was (Orlando bubble, no fans, relocated teams). Agreed with
            the professor.
    Rule 3: 12 games from 2017 have no stadium_id in the ASA data. Each is given
            the home team's most-used stadium in that same season. These games
            are flagged with stadium_imputed = true so they can be checked or
            excluded later.
    """
    games = (pl.read_csv(f"{RAW_DIR}/mls_games_2017_2025.csv")
             .filter(~pl.col("knockout_game"),
                     ~pl.col("season_name").is_in(EXCLUDED_SEASONS)))

    usual_stadium = (games
                     .filter(pl.col("stadium_id").is_not_null())
                     .group_by("home_team_id", "season_name", "stadium_id").len()
                     .sort("len", descending=True)
                     .unique(subset=["home_team_id", "season_name"], keep="first",
                             maintain_order=True)
                     .select("home_team_id", "season_name",
                             pl.col("stadium_id").alias("usual_stadium_id")))

    return (games
            .join(usual_stadium, on=["home_team_id", "season_name"], how="left")
            .with_columns(
                pl.col("stadium_id").is_null().alias("stadium_imputed"),
                pl.coalesce("stadium_id", "usual_stadium_id").alias("stadium_id"))
            .drop("usual_stadium_id"))


def load_stadium_coords():
    """Stadium city, coordinates, roof and turf from ASA, with gaps filled from the manual file."""
    stadia = pl.read_csv(f"{RAW_DIR}/mls_stadia.csv")
    manual = pl.read_csv(MANUAL_COORDS).select(
        "stadium_id",
        pl.col("city").alias("city_manual"),
        pl.col("latitude").alias("lat_manual"),
        pl.col("longitude").alias("lon_manual"),
        pl.col("roof").alias("roof_manual"),
        pl.col("turf").alias("turf_manual"),
    )
    return (stadia.join(manual, on="stadium_id", how="left")
            .with_columns(
                pl.coalesce("city", "city_manual").alias("city"),
                pl.coalesce("latitude", "lat_manual").alias("latitude"),
                pl.coalesce("longitude", "lon_manual").alias("longitude"),
                pl.coalesce("roof", "roof_manual").alias("roof"),
                pl.coalesce("turf", "turf_manual").alias("turf"))
            .drop("city_manual", "lat_manual", "lon_manual", "roof_manual",
                  "turf_manual"))
