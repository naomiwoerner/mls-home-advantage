"""
inspect_venues.py - Read-only report on stadium time zones and team home bases.

Recomputes in Python, from the raw files, what the database derives in SQL
(stadium.timezone, view team_home_base), so the two can be compared:
    - stadiums per time zone, and a spot check of six known stadiums
    - home base per team and season, and teams whose base changes between seasons
    - games not played at the home team's base, with distance from the base
    - games whose local kickoff date differs from the UTC date

Output: notes/venues_report.txt. Nothing else is written.

Run from the Final Project folder:
    python3 scripts/inspect_venues.py
"""
import math
from datetime import timezone as dt_timezone
from zoneinfo import ZoneInfo

import polars as pl

from common import RAW_DIR, load_regular_games, load_stadium_coords
from timezones import add_timezone

REPORT = "notes/venues_report.txt"
SPOT_CHECK = {  # stadium name -> time zone it should be in
    "Lumen Field": "America/Los_Angeles",
    "Dick's Sporting Goods Park": "America/Denver",
    "America First Field": "America/Denver",
    "BMO Field": "America/Toronto",
    "Chase Stadium": "America/New_York",
    "BC Place": "America/Vancouver",
}


def haversine_km(lat1, lon1, lat2, lon2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def home_bases(games):
    """Most-used home stadium per team and season; ties go to the lower stadium_id."""
    counts = (games.group_by("home_team_id", "season_name", "stadium_id")
              .agg(pl.len().alias("games_at_base"))
              .sort(["home_team_id", "season_name", "games_at_base", "stadium_id"],
                    descending=[False, False, True, False]))
    totals = games.group_by("home_team_id", "season_name").agg(pl.len().alias("home_games"))
    return (counts.unique(subset=["home_team_id", "season_name"], keep="first",
                          maintain_order=True)
            .join(totals, on=["home_team_id", "season_name"])
            .select(pl.col("home_team_id").alias("team_id"),
                    pl.col("season_name").alias("season"),
                    pl.col("stadium_id").alias("base_stadium_id"),
                    "games_at_base", "home_games")
            .sort("team_id", "season"))


def main():
    games = load_regular_games()
    used = games["stadium_id"].unique().to_list()
    stadiums = add_timezone(load_stadium_coords().filter(pl.col("stadium_id").is_in(used)))
    teams = pl.read_csv(f"{RAW_DIR}/mls_teams.csv").select("team_id", "team_name")
    name = dict(zip(stadiums["stadium_id"], stadiums["stadium_name"]))
    coords = {r["stadium_id"]: (r["latitude"], r["longitude"])
              for r in stadiums.iter_rows(named=True)}
    zone = dict(zip(stadiums["stadium_id"], stadiums["timezone"]))
    team_name = dict(zip(teams["team_id"], teams["team_name"]))

    out = []
    say = out.append

    # 1. Time zones
    say(f"Stadium time zones ({stadiums.height} stadiums used in the study)")
    for row in stadiums["timezone"].value_counts(sort=True).iter_rows():
        say(f"  {row[0]:<22} {row[1]}")
    say(f"  NULL                   {stadiums['timezone'].null_count()}")

    say("\nSpot check")
    for stadium, expected in SPOT_CHECK.items():
        found = stadiums.filter(pl.col("stadium_name") == stadium)["timezone"].to_list()
        got = found[0] if found else "(stadium not found)"
        say(f"  {'ok  ' if got == expected else 'FAIL'} {stadium:<28} {got}")

    # 2. Home bases
    bases = home_bases(games)
    say(f"\nHome bases: {bases.height} team-seasons, "
        f"{bases['home_games'].sum()} home games in total")
    away_ts = games.select(pl.col("away_team_id").alias("team_id"),
                           pl.col("season_name").alias("season")).unique()
    missing = away_ts.join(bases, on=["team_id", "season"], how="anti").height
    say(f"  away team-seasons without a base: {missing}")
    ties = (games.group_by("home_team_id", "season_name", "stadium_id").len()
            .group_by("home_team_id", "season_name")
            .agg((pl.col("len") == pl.col("len").max()).sum().alias("n_top"))
            .filter(pl.col("n_top") > 1).height)
    say(f"  team-seasons with a tie for most-used stadium: {ties}")

    say("\nBase changes between consecutive seasons in the data")
    changes = (bases.with_columns(
                   pl.col("base_stadium_id").shift().over("team_id").alias("prev_base"),
                   pl.col("season").shift().over("team_id").alias("prev_season"))
               .filter(pl.col("prev_base").is_not_null(),
                       pl.col("prev_base") != pl.col("base_stadium_id")))
    for r in changes.iter_rows(named=True):
        say(f"  {team_name[r['team_id']]:<28} {r['prev_season']}->{r['season']}: "
            f"{name[r['prev_base']]} -> {name[r['base_stadium_id']]}")
    if changes.height == 0:
        say("  none")

    # 3. Games not at the home team's base
    off = (games.join(bases, left_on=["home_team_id", "season_name"],
                      right_on=["team_id", "season"])
           .filter(pl.col("stadium_id") != pl.col("base_stadium_id"))
           .group_by("home_team_id", "season_name", "stadium_id", "base_stadium_id")
           .agg(pl.len().alias("games"))
           .sort("home_team_id", "season_name", "stadium_id"))
    say(f"\nGames not at the home team's base: {off['games'].sum()} of {games.height}")
    say(f"  {'team':<28} {'season':>6} {'games':>5} {'km':>6}  stadium (base)")
    near = 0
    for r in off.iter_rows(named=True):
        km = haversine_km(*coords[r["stadium_id"]], *coords[r["base_stadium_id"]])
        near += r["games"] if km <= 50 else 0
        say(f"  {team_name[r['home_team_id']]:<28} {r['season_name']:>6} {r['games']:>5} "
            f"{km:>6.0f}  {name[r['stadium_id']]} ({name[r['base_stadium_id']]})")
    say(f"  within 50 km of the base: {near}; farther: {off['games'].sum() - near}")

    # 4. Local date vs UTC date
    kickoffs = games.select(
        "stadium_id",
        pl.col("date_time_utc").str.slice(0, 19)
          .str.to_datetime("%Y-%m-%d %H:%M:%S").alias("kickoff"))
    differ = sum(
        1 for sid, k in kickoffs.iter_rows()
        if k.replace(tzinfo=dt_timezone.utc).astimezone(ZoneInfo(zone[sid])).date()
        != k.date())
    say(f"\nGames whose local kickoff date differs from the UTC date: {differ}"
        f" of {games.height}")

    text = "\n".join(out) + "\n"
    with open(REPORT, "w", encoding="utf-8") as f:
        f.write(text)
    print(text)
    print(f"Written: {REPORT}")


if __name__ == "__main__":
    main()
