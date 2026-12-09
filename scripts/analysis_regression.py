"""
analysis_regression.py - Step 4 (optional): do the travel, altitude and weather
patterns hold once team strength is taken into account? (read-only)

A plain group comparison (sql/analysis_queries.sql) can mislead: for example,
games where Colorado is the away team look good for the home side partly
because Colorado was a weak away team in these seasons. This script fits a
linear regression (OLS) of the home result on the conditions, controlling for
  - home team strength: the home team's points per game that season,
  - away team strength: the away team's points per game that season,
  - season (one dummy per season, because home advantage fell over time).
Team strength is "leave-one-out": the game being explained is not counted in
its own team's season PPG, so the control does not contain the result itself.

Two outcomes: home points (0/1/3) and home goal difference.
Model A uses all 3,145 games (travel, time zones, altitude).
Model B uses the 2,912 outdoor games and adds the weather bands.
Standard errors are heteroskedasticity-robust (HC1).

Reads the view game_analysis from the database (DATABASE_URL in .env).
Writes notes/regression_report.txt. Does not change any data.

Run from the project folder:  python3 scripts/analysis_regression.py
Needs: statsmodels (add to requirements.txt), pandas, psycopg2 or psycopg.
"""
import os

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf

REPORT = "notes/regression_report.txt"


# ---------------------------------------------------------------- database
def database_url():
    if os.environ.get("DATABASE_URL"):
        return os.environ["DATABASE_URL"]
    with open(".env") as f:
        for line in f:
            if line.strip().startswith("DATABASE_URL"):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    raise SystemExit("DATABASE_URL not found in the environment or .env")


def read_games():
    sql = """SELECT game_id, season, home_team_id, away_team_id, home_points,
                    goal_diff, travel_km::float8 AS travel_km, time_zones_crossed,
                    travel_direction, altitude_diff_m, outdoor, home_at_base,
                    temperature_c, precipitation_mm, wind_kmh,
                    EXTRACT(MONTH FROM kickoff_local)::int AS month
             FROM game_analysis"""
    try:
        import psycopg2 as driver
    except ImportError:
        import psycopg as driver
    with driver.connect(database_url()) as con:
        cur = con.cursor()
        cur.execute(sql)
        cols = [d[0] for d in cur.description]
        return pd.DataFrame(cur.fetchall(), columns=cols)


# ---------------------------------------------------------------- variables
df = read_games()
df["away_points"] = df["home_points"].map({3: 0, 1: 1, 0: 3})

# Leave-one-out season PPG for every team (all its home and away games)
long = pd.concat([
    df[["game_id", "season", "home_team_id", "home_points"]]
      .set_axis(["game_id", "season", "team_id", "points"], axis=1),
    df[["game_id", "season", "away_team_id", "away_points"]]
      .set_axis(["game_id", "season", "team_id", "points"], axis=1)])
tot = long.groupby(["team_id", "season"])["points"].agg(["sum", "count"]).reset_index()
df = (df.merge(tot.rename(columns={"team_id": "home_team_id", "sum": "h_sum", "count": "h_n"}),
               on=["home_team_id", "season"])
        .merge(tot.rename(columns={"team_id": "away_team_id", "sum": "a_sum", "count": "a_n"}),
               on=["away_team_id", "season"]))
df["home_strength"] = (df["h_sum"] - df["home_points"]) / (df["h_n"] - 1)
df["away_strength"] = (df["a_sum"] - df["away_points"]) / (df["a_n"] - 1)

df["travel_1000km"] = df["travel_km"] / 1000
df["eastward"] = (df["travel_direction"] == "eastward").astype(int)
df["altitude_up_km"] = df["altitude_diff_m"].clip(lower=0) / 1000     # away team plays higher
df["altitude_down_km"] = (-df["altitude_diff_m"]).clip(lower=0) / 1000  # away team plays lower
df["cold_below_10c"] = (df["temperature_c"] < 10).astype(int)
df["hot_30c_plus"] = (df["temperature_c"] >= 30).astype(int)
df["rain_1mm_plus"] = (df["precipitation_mm"] >= 1).astype(int)
df["wind_25kmh_plus"] = (df["wind_kmh"] >= 25).astype(int)

CONTROLS = "home_strength + away_strength + C(season)"
TRAVEL = "travel_1000km + time_zones_crossed + eastward + altitude_up_km + altitude_down_km"
WEATHER = "cold_below_10c + hot_30c_plus + rain_1mm_plus + wind_25kmh_plus"
SHOW = ["travel_1000km", "time_zones_crossed", "eastward", "altitude_up_km",
        "altitude_down_km", "cold_below_10c", "hot_30c_plus", "rain_1mm_plus",
        "wind_25kmh_plus", "home_strength", "away_strength"]


def fit(outcome, rhs, data):
    return smf.ols(f"{outcome} ~ {rhs}", data=data).fit(cov_type="HC1")


def table(res):
    rows = []
    for name in SHOW:
        if name in res.params:
            lo, hi = res.conf_int().loc[name]
            rows.append({"variable": name, "coef": res.params[name], "ci95_low": lo,
                         "ci95_high": hi, "p_value": res.pvalues[name]})
    return pd.DataFrame(rows).round({"coef": 3, "ci95_low": 3, "ci95_high": 3, "p_value": 3})


out = []
def section(title, obj=""):
    out.append(f"\n== {title} ==\n{obj}\n")

pd.set_option("display.width", 200)
pd.set_option("display.max_columns", 20)

section("Sample", f"all games {len(df)}, outdoor games {int(df['outdoor'].sum())}\n"
        f"correlation travel_km vs time_zones_crossed: "
        f"{np.corrcoef(df['travel_km'], df['time_zones_crossed'])[0, 1]:.2f} "
        f"(high, so their separate coefficients are imprecise)")

outdoor = df[df["outdoor"]]
models = {
    "A1 home points, all games": fit("home_points", f"{TRAVEL} + {CONTROLS}", df),
    "A2 goal difference, all games": fit("goal_diff", f"{TRAVEL} + {CONTROLS}", df),
    "B1 home points, outdoor games": fit("home_points", f"{TRAVEL} + {WEATHER} + {CONTROLS}", outdoor),
    "B2 goal difference, outdoor games": fit("goal_diff", f"{TRAVEL} + {WEATHER} + {CONTROLS}", outdoor),
}
for name, res in models.items():
    section(f"Model {name} (n = {int(res.nobs)}, R-squared {res.rsquared:.3f})", table(res))

# Robustness: Model A1 without the 66 games not at the home team's base
res = fit("home_points", f"{TRAVEL} + {CONTROLS}", df[df["home_at_base"]])
section(f"Robustness: A1 without games away from the home base (n = {int(res.nobs)})", table(res))

# Robustness: Model B1 with month dummies (cold games cluster in March and
# October, so the cold coefficient could be a time-of-season effect)
res = fit("home_points", f"{TRAVEL} + {WEATHER} + {CONTROLS} + C(month)", outdoor)
section(f"Robustness: B1 with month of kickoff added (n = {int(res.nobs)})", table(res))

section("How to read", "\n".join([
    "coef: change in the outcome for one unit of the variable, other variables held equal.",
    "  travel_1000km: per 1,000 km of away travel. time_zones_crossed: per zone.",
    "  eastward: eastward trip vs westward/none. altitude_up_km / _down_km: per 1,000 m.",
    "  Weather dummies: compared with all other outdoor games.",
    "ci95_low/high: 95% confidence interval. If it contains 0, the data cannot tell the",
    "  effect apart from no effect. p_value below 0.05 is the usual (arbitrary) cut-off.",
    "Season dummies are in the models but not shown.",
    "About 9 condition variables are tested per model, so one p_value below 0.05 can",
    "  appear by chance alone. Treat single weather results as tentative.",
    "altitude_up_km and altitude_down_km only vary in games with Colorado or Real Salt",
    "  Lake, so they cannot separate altitude from anything else special about those",
    "  two teams (for example a team that is much weaker away than its season PPG).",
    "This is still correlation, not causation: other differences between games",
    "(rest days, schedule, roster rotation) are not controlled for."]))

text = "Regression report (analysis_regression.py)\n" + "".join(out)
os.makedirs("notes", exist_ok=True)
with open(REPORT, "w") as f:
    f.write(text)
print(text)
print(f"Saved {REPORT}")
