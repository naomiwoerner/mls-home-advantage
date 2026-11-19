"""
inspect_data_quality.py - Critical, read-only inspection of the game-weather link.
Answers: can every regular-season game be placed at the right stadium and matched
to the weather at the right hour? Changes no files except writing the report.

Output: printed report + notes/data_quality_report.txt
Run from the Final Project folder:
    python3 scripts/inspect_data_quality.py
"""
import io
import os
from contextlib import redirect_stdout

import polars as pl

from common import RAW_DIR, MANUAL_COORDS, load_regular_games, load_stadium_coords

pl.Config.set_tbl_rows(40)
pl.Config.set_tbl_cols(20)
pl.Config.set_tbl_width_chars(160)
pl.Config.set_fmt_str_lengths(40)

ORLANDO_BUBBLE = "EGMP1135aY"  # ESPN Wide World of Sports Complex (2020 "MLS is Back")


def pct(part, total):
    return f"{part} of {total} ({100 * part / total:.1f}%)" if total else "0"


def report():
    all_games = pl.read_csv(f"{RAW_DIR}/mls_games_2017_2025.csv")
    stadia = pl.read_csv(f"{RAW_DIR}/mls_stadia.csv")
    teams = pl.read_csv(f"{RAW_DIR}/mls_teams.csv")
    manual = pl.read_csv(MANUAL_COORDS)
    weather = pl.read_csv(f"{RAW_DIR}/weather_hourly.csv")
    games = load_regular_games()
    n = games.height

    print("=" * 70)
    print("A. DATASETS")
    print("=" * 70)
    for name, df in [("games (all)", all_games), ("games (regular season)", games),
                     ("stadiums", stadia), ("teams", teams),
                     ("manual coordinates", manual), ("weather (hourly)", weather)]:
        print(f"{name:26s} {df.height:>9,} rows  {df.width:>3} columns")
    print(f"Seasons: {games['season_name'].min()}-{games['season_name'].max()}")

    print("\n" + "=" * 70)
    print("B. COMPLETENESS - regular-season games (raw values, before any filling)")
    print("=" * 70)
    raw_regular = all_games.filter(~pl.col("knockout_game"))
    cols = ["game_id", "season_name", "date_time_utc", "home_team_id", "away_team_id",
            "home_score", "away_score", "stadium_id", "attendance"]
    print(pl.DataFrame({
        "variable": cols,
        "missing": [raw_regular[c].null_count() for c in cols],
    }).with_columns(total=pl.lit(raw_regular.height),
                    pct_missing=(pl.col("missing") / raw_regular.height * 100).round(2)))

    print("\nMissing stadium_id and attendance by season:")
    print(raw_regular.group_by("season_name").agg(
        games=pl.len(),
        missing_stadium=pl.col("stadium_id").is_null().sum(),
        missing_attendance=pl.col("attendance").is_null().sum(),
        zero_attendance=(pl.col("attendance") == 0).sum(),
    ).sort("season_name"))

    print("\nDuplicates and identifier checks:")
    print("  Duplicate game_id:", all_games.height - all_games["game_id"].n_unique())
    dup = games.group_by("date_time_utc", "home_team_id", "away_team_id").len().filter(pl.col("len") > 1)
    print("  Same teams + same kickoff more than once:", dup.height)
    known = teams["team_id"].implode()
    print("  Team IDs in games not in teams table:",
          games.filter(~pl.col("home_team_id").is_in(known) | ~pl.col("away_team_id").is_in(known)).height)
    print("  Team plays itself:", games.filter(pl.col("home_team_id") == pl.col("away_team_id")).height)
    print("  Negative scores:", games.filter((pl.col("home_score") < 0) | (pl.col("away_score") < 0)).height)
    print("  Duplicate stadium_id in stadiums table:", stadia.height - stadia["stadium_id"].n_unique())
    print("  Duplicate stadium names (different IDs):",
          stadia.group_by("stadium_name").len().filter(pl.col("len") > 1).height)

    print("\n" + "=" * 70)
    print("C. LOCATION")
    print("=" * 70)
    coords = load_stadium_coords()
    g = games.join(coords.select("stadium_id", "stadium_name", "latitude", "longitude", "roof"),
                   on="stadium_id", how="left")
    print("Games with stadium recorded in raw data:", pct(n - games["stadium_imputed"].sum(), n))
    print("Games with stadium filled by rule (home team's usual stadium):", pct(games["stadium_imputed"].sum(), n))
    raw_coords = stadia.filter(pl.col("latitude").is_not_null())["stadium_id"].implode()
    print("Games whose stadium has ASA coordinates:", pct(g.filter(pl.col("stadium_id").is_in(raw_coords)).height, n))
    print("Games with coordinates after manual file:", pct(g.filter(pl.col("latitude").is_not_null()).height, n))

    usual = (games.group_by("home_team_id", "season_name", "stadium_id").len()
             .sort("len", descending=True)
             .unique(subset=["home_team_id", "season_name"], keep="first", maintain_order=True)
             .select("home_team_id", "season_name", pl.col("stadium_id").alias("usual_stadium")))
    away_from_usual = (g.join(usual, on=["home_team_id", "season_name"])
                       .filter(pl.col("stadium_id") != pl.col("usual_stadium")))
    print("\nGames NOT at the home team's usual stadium that season:", pct(away_from_usual.height, n))
    print(away_from_usual.join(teams.select(pl.col("team_id").alias("home_team_id"), pl.col("team_name")),
                               on="home_team_id", how="left")
          .group_by("season_name", "team_name", "stadium_name").len()
          .sort("season_name", "team_name"))

    multi = (games.group_by("home_team_id", "season_name")
             .agg(stadiums=pl.col("stadium_id").n_unique())
             .filter(pl.col("stadiums") > 1))
    print(f"\nTeam-seasons with more than one home venue: {multi.height}")

    bubble = g.filter(pl.col("stadium_id") == ORLANDO_BUBBLE)
    print(f"\n2020 Orlando neutral-site games (stadium {ORLANDO_BUBBLE}):", pct(bubble.height, n))

    print("\n" + "=" * 70)
    print("D. ROOF / INDOOR")
    print("=" * 70)
    print(g.group_by("roof").len().sort("roof"))
    print("Roofed stadiums used:")
    print(g.filter(pl.col("roof") == True).group_by("stadium_name").len().sort("len", descending=True))

    print("\n" + "=" * 70)
    print("E. TIME")
    print("=" * 70)
    t = games.with_columns(kickoff=pl.col("date_time_utc").str.to_datetime(
        "%Y-%m-%d %H:%M:%S UTC", strict=False, time_zone="UTC"))
    print("Kickoff missing or unparseable:", pct(t["kickoff"].null_count(), n))
    print("Kickoff UTC hour distribution (MLS local evening = roughly 23-03 UTC):")
    print(t.group_by(pl.col("kickoff").dt.hour().alias("utc_hour")).len().sort("utc_hour"))
    odd = t.filter(pl.col("kickoff").dt.hour().is_between(6, 14))
    print("Suspicious kickoffs between 06:00 and 14:59 UTC (= night/early morning in US):", odd.height)
    if odd.height:
        print(odd.select("game_id", "date_time_utc", "season_name").head(10))
    print("Kickoff minute values:", sorted(t["kickoff"].dt.minute().unique().drop_nulls().to_list()))

    print("\n" + "=" * 70)
    print("F. WEATHER MATCH (hour in which kickoff falls, by stadium)")
    print("=" * 70)
    w = weather.with_columns(time=pl.col("time").str.to_datetime("%Y-%m-%dT%H:%M", time_zone="UTC"))
    print("Weather rows with any missing value:",
          pct(w.filter(pl.any_horizontal(pl.all().is_null())).height, w.height))
    print("Duplicate stadium + hour in weather:", w.height - w.select("stadium_id", "time").n_unique())
    m = (t.with_columns(time=pl.col("kickoff").dt.truncate("1h"))
         .join(w, on=["stadium_id", "time"], how="left"))
    print("Join row count equals game count (no duplication):", m.height == n)
    matched = m.filter(pl.col("temperature_2m").is_not_null())
    print("Games matched to weather at kickoff hour:", pct(matched.height, n))
    if matched.height < n:
        print(m.filter(pl.col("temperature_2m").is_null())
              .select("game_id", "date_time_utc", "stadium_id", "season_name").head(10))
    print("\nValue ranges at kickoff:")
    print(matched.select(
        pl.col("temperature_2m").min().alias("temp_min"), pl.col("temperature_2m").max().alias("temp_max"),
        pl.col("relative_humidity_2m").min().alias("hum_min"), pl.col("relative_humidity_2m").max().alias("hum_max"),
        pl.col("wind_speed_10m").max().alias("wind_max"), pl.col("precipitation").max().alias("rain_max")))
    elev = w.group_by("stadium_id").agg(pl.col("elevation_m").n_unique().alias("values"))
    print("Stadiums with more than one elevation value:", elev.filter(pl.col("values") > 1).height)

    print("\n" + "=" * 70)
    print("G. USABLE SAMPLE")
    print("=" * 70)
    full = m.join(coords.select("stadium_id", "roof"), on="stadium_id", how="left")
    travel_sample = full.filter(pl.col("stadium_id") != ORLANDO_BUBBLE)
    weather_sample = travel_sample.filter(pl.col("temperature_2m").is_not_null()
                                          & ~pl.col("roof").fill_null(False))
    print("Regular-season games:", n)
    print("Usable for travel/altitude analysis (excl. Orlando):", pct(travel_sample.height, n))
    print("  of which stadium filled by rule:", travel_sample["stadium_imputed"].sum())
    print("Usable for weather analysis (excl. Orlando, roofed, unmatched):", pct(weather_sample.height, n))
    print("  of which roof status unknown in ASA (kept, check by hand):",
          weather_sample.filter(pl.col("roof").is_null()).height)
    print("\nWeather sample by season (check for gaps):")
    print(weather_sample.group_by("season_name").len().sort("season_name"))


if __name__ == "__main__":
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        report()
    text = buffer.getvalue()
    print(text)
    os.makedirs("notes", exist_ok=True)
    with open("notes/data_quality_report.txt", "w") as f:
        f.write(text)
    print("Saved to notes/data_quality_report.txt")