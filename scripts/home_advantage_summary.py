"""
home_advantage_summary.py - How large is home advantage in MLS, 2017-2025?
Regular-season games only (rules from common.py). Prints a summary; writes nothing.

Run from the Final Project folder:
    python3 scripts/home_advantage_summary.py
"""
import polars as pl

from common import load_regular_games

games = load_regular_games().with_columns(
    result=pl.when(pl.col("home_score") > pl.col("away_score")).then(pl.lit("home win"))
           .when(pl.col("home_score") < pl.col("away_score")).then(pl.lit("away win"))
           .otherwise(pl.lit("draw")),
    home_points=pl.when(pl.col("home_score") > pl.col("away_score")).then(3)
                .when(pl.col("home_score") == pl.col("away_score")).then(1).otherwise(0),
    away_points=pl.when(pl.col("away_score") > pl.col("home_score")).then(3)
                .when(pl.col("away_score") == pl.col("home_score")).then(1).otherwise(0),
    goal_diff=pl.col("home_score") - pl.col("away_score"),
)

def summarize(df):
    return df.select(
        games=pl.len(),
        home_win_pct=(pl.col("result") == "home win").mean() * 100,
        draw_pct=(pl.col("result") == "draw").mean() * 100,
        away_win_pct=(pl.col("result") == "away win").mean() * 100,
        home_ppg=pl.col("home_points").mean(),
        away_ppg=pl.col("away_points").mean(),
        home_goal_diff=pl.col("goal_diff").mean(),
    ).with_columns(pl.exclude("games").round(2))

print("All regular-season games, 2017-2025:")
print(summarize(games))

print("\nBy season:")
print(games.group_by("season_name").map_groups(
    lambda g: summarize(g).with_columns(season=pl.lit(g["season_name"][0])))
    .select("season", pl.exclude("season")).sort("season"))

# Research notes

## Possible extension / future research
## - Why has home advantage in MLS declined since 2017, and do changes in
## travel, scheduling or venues explain it?
## - Evidence: home win rate 55.6% (2017) -> 43.7% (2025); home goal
## difference +0.78 -> +0.28 (scripts/home_advantage_summary.py, 2026-10-28)
## - Caution: 2020 includes the Orlando games, which count as "home" games
##  but were played on neutral ground