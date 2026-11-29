"""
Unit checks for the answer-card rules in app/insights.py. No database needed.

Run from the project folder:
    python3 tests/test_insights.py
Prints PASS, or stops at the first failing check.
"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import insights as ins  # noqa: E402


def groups(*rows):
    """rows: (label, games, home_ppg, ppg_ci95)"""
    return pd.DataFrame(rows, columns=["band", "games", "home_ppg", "ppg_ci95"])


def test_too_few_groups():
    lines = ins.compare_groups(groups(("1: a", 100, 1.7, 0.1), ("2: b", 12, 2.5, 0.8)), "band", 1.7)
    assert lines[0] == ins.TOO_FEW, lines
    assert lines == [ins.TOO_FEW, "1 group with fewer than 30 games is not compared."], lines


def test_empty():
    assert ins.compare_groups(groups(), "band", 1.7) == [ins.TOO_FEW]


def test_no_clear_difference():
    df = groups(("1: <500 km", 355, 1.70, 0.14), ("2: 500-1,500 km", 1318, 1.71, 0.07),
                ("3: 1,500-3,000 km", 1086, 1.73, 0.08), ("4: >3,000 km", 386, 1.72, 0.13))
    lines = ins.compare_groups(df, "band", 1.72)
    assert lines[0] == "No clear difference: all 4 groups are within 0.02 points of the average (1.72).", lines
    assert lines == [lines[0]]          # the caveat is shown once per page, not per card


def test_higher_and_lower_named():
    df = groups(("1: dry", 2498, 1.71, 0.05), ("2: light", 310, 1.70, 0.15),
                ("3: rain (1 mm/h and more)", 104, 1.97, 0.20), ("4: snow", 200, 1.40, 0.15))
    lines = ins.compare_groups(df, "band", 1.72)
    assert lines[0] == ("Higher than average: rain (1 mm/h and more), 1.97 points per game "
                        "in 104 games."), lines
    assert lines[1] == "Lower than average: snow, 1.40 points per game in 200 games.", lines
    assert lines[2] == "The other 2 groups are not clearly different from the average (1.72).", lines
    assert len(lines) == 3, lines


def test_only_just_below_and_clear_above():
    # below: high = 1.60 + 0.08 = 1.68, clears 1.72 by 0.04 -> "only just"
    # above: low = 2.00 - 0.10 = 1.90, clears 1.72 by 0.18 -> no note
    df = groups(("1: a", 500, 1.60, 0.08), ("2: b", 400, 2.00, 0.10), ("3: c", 900, 1.72, 0.05))
    lines = ins.compare_groups(df, "band", 1.72)
    assert lines[0] == "Higher than average: b, 2.00 points per game in 400 games.", lines
    assert lines[1] == ("Lower than average: a, 1.60 points per game in 500 games "
                        "(only just below the average)."), lines


def test_small_groups_not_compared_even_if_extreme():
    df = groups(("1: a", 500, 1.70, 0.08), ("2: b", 400, 1.74, 0.09),
                ("3: c", 5, 2.60, 0.78), ("4: d", 2, 0.50, 1.96))
    lines = ins.compare_groups(df, "band", 1.72)
    assert lines[0].startswith("No clear difference: both groups"), lines
    assert "2 groups with fewer than 30 games are not compared." in lines
    assert not any("2.60" in line for line in lines)


def test_unrounded_values_decide_borderline():
    # Rounded: 1.97 - 0.25 = 1.72, not above 1.72. Unrounded: 1.7221 > 1.7174.
    df = groups(("1: dry", 2498, 1.71, 0.05), ("3: rain", 104, 1.97, 0.25))
    df["ppg_exact"] = [1.7105, 1.9712]
    df["ci_exact"] = [0.0499, 0.2490]
    lines = ins.compare_groups(df, "band", 1.7174)
    assert lines[0] == ("Higher than average: rain, 1.97 points per game in 104 games "
                        "(only just above the average)."), lines
    rounded = ins.compare_groups(df.drop(columns=["ppg_exact", "ci_exact"]), "band", 1.72)
    assert rounded[0].startswith("No clear difference"), rounded


def test_exactly_min_games_is_compared():
    df = groups(("1: a", ins.MIN_GAMES, 1.7, 0.3), ("2: b", ins.MIN_GAMES - 1, 1.7, 0.3),
                ("3: c", 100, 1.7, 0.1))
    lines = ins.compare_groups(df, "band", 1.7)
    assert lines[0].startswith("No clear difference: both groups"), lines


def test_no_causal_wording():
    df = groups(("1: a", 500, 2.2, 0.1), ("2: b", 500, 1.2, 0.1))
    text = " ".join(ins.compare_groups(df, "band", 1.7)).lower()
    for word in ("cause ", "causes", "because", "effect", "leads to", "best", "worst"):
        assert word not in text, word


def test_one_other_group():
    df = groups(("1: a", 500, 2.2, 0.1), ("2: b", 500, 1.72, 0.1))
    lines = ins.compare_groups(df, "band", 1.7)
    assert lines[1] == "The other group is not clearly different from the average (1.70).", lines


def test_card_markdown():
    assert ins.card_markdown(["No clear difference: x.", "Second."]) == \
        "No clear difference: x. Second."


def test_minus_sign():
    assert ins.num(-0.18) == "\u22120.18" and ins.num(0.5) == "0.50"
    assert ins.signed(0.172) == "+0.17" and ins.signed(-0.02) == "\u22120.02"
    assert ins.num(-3.04, ".1f") == "\u22123.0"


def test_group_status():
    df = groups(("1: <500 km", 355, 1.70, 0.14), ("2: 500-1,500 km", 1318, 1.71, 0.07))
    assert ins.group_status(df, 1.72) == "none"
    assert ins.group_status(groups(("1: a", 500, 2.2, 0.1), ("2: b", 500, 1.72, 0.1)), 1.7) == "above"
    assert ins.group_status(groups(("1: a", 500, 1.2, 0.1), ("2: b", 500, 1.72, 0.1)), 1.7) == "below"
    assert ins.group_status(groups(("1: a", 500, 2.2, 0.1), ("2: b", 500, 1.2, 0.1)), 1.7) == "mixed"
    # interval 1.60 + 0.08 = 1.68 clears 1.72 by 0.04 < JUST_MARGIN
    assert ins.group_status(groups(("1: a", 500, 1.60, 0.08), ("2: b", 900, 1.72, 0.05)), 1.72) == "just"
    assert ins.group_status(groups(("1: a", 500, 1.7, 0.1), ("2: b", 12, 2.5, 0.8)), 1.7) == "few"
    assert ins.group_status(groups(), 1.7) == "few"
    for key in ("none", "above", "below", "just", "few", "mixed"):
        assert key in ins.BADGES
    assert ins.BADGES["just"] == ("only just", "orange") and ins.BADGES["below"][1] == "red"


def test_trend_direction():
    df = pd.DataFrame({"season": [2017, 2025], "home_road_gap": [1.06, 0.38]})
    assert ins.trend_direction(df) == "lower"
    assert ins.trend_direction(df.assign(home_road_gap=[0.38, 1.06])) == "higher"
    assert ins.trend_direction(df.assign(home_road_gap=[0.40, 0.42])) == "about the same"
    assert ins.trend_direction(df.iloc[[0]]) == "one season"


def test_trend_sentences():
    df = pd.DataFrame({"season": [2017, 2018, 2025], "home_ppg": [1.91, 1.83, 1.56],
                       "away_ppg": [0.85, 0.96, 1.18], "home_road_gap": [1.06, 0.87, 0.38]})
    lines = ins.trend_sentences(df)
    assert lines[0] == "Home teams earned 1.91 points per game in 2017 and 1.56 in 2025 (0.35 lower).", lines
    # Overview: after results_sentence() the season sentence says "they" / "it"
    assert ins.trend_sentences(df, after_results=True)[0] == (
        "In 2017 they earned 1.91 points per game at home, in 2025 1.56 (0.35 lower).")
    assert ins.trend_sentences(df, host="Atlanta United FC", after_results=True)[0] == (
        "In 2017 it earned 1.91 points per game at home, in 2025 1.56 (0.35 lower).")
    assert lines[1] == ("The home-road gap (home minus away points per game) went from 1.06 to "
                        "0.38."), lines
    assert lines[2] == "Seasons 2020 and 2021 are not in the data."
    one = ins.trend_sentences(df.iloc[[2]], host="Seattle Sounders FC")
    assert one == ["In 2025, Seattle Sounders FC earned 1.56 points per game at home and its "
                   "visitors 1.18 (home minus visitors 0.38)."], one
    host = ins.trend_sentences(df, host="Colorado Rapids")
    assert host[0].startswith("Colorado Rapids earned 1.91 points per game at home in 2017"), host
    assert host[1] == ("Home minus visitors (points per game in the same games) went from 1.06 "
                       "to 0.38."), host
    assert "home-road gap" not in " ".join(host)
    assert ins.trend_sentences(df.iloc[0:0]) is None
    neg = ins.trend_sentences(df.assign(home_road_gap=[0.30, 0.10, -0.18]), host="Atlanta United FC")
    assert neg[1].endswith("went from 0.30 to \u22120.18 (visitors earned more points than "
                           "Atlanta United FC in those games)."), neg
    allneg = ins.trend_sentences(df.assign(home_road_gap=[0.30, 0.10, -0.18]))
    assert allneg[1].endswith("(away teams earned more points than home teams in those games)."), allneg
    assert "earned more points than" not in " ".join(ins.trend_sentences(df))


REPORT = """== Model A1 home points, all games (n = 3145, R-squared 0.049) ==
             variable   coef  ci95_low  ci95_high  p_value
3      altitude_up_km  0.082    -0.058      0.222    0.251
4    altitude_down_km  0.172     0.043      0.301    0.009

== Robustness: A1 without games away from the home base (n = 3079) ==
4    altitude_down_km  0.179     0.050      0.309    0.006
"""


def test_parse_regression():
    r = ins.parse_regression(REPORT)
    assert list(r) == ["A1"], r
    assert r["A1"]["r2"] == 0.049 and r["A1"]["n"] == 3145
    assert r["A1"]["altitude_down_km"] == (0.172, 0.043, 0.301, 0.009)
    assert r["A1"]["altitude_up_km"] == (0.082, -0.058, 0.222, 0.251)


def altitude_inputs(col_all_ppg=1.12, col_rank=1, at_games=110):
    gaps = pd.DataFrame({
        "team_name": ["Colorado Rapids", "Real Salt Lake", "Team C"],
        "gap_rank": [col_rank, 2, 3 if col_rank == 1 else 1], "away_rank": [3, 2, 1],
        "home_ppg": [1.61, 1.87, 1.70], "away_ppg": [0.64, 1.02, 1.30],
        "home_road_gap": [0.97, 0.85, 0.40], "all_ppg": [col_all_ppg, 1.45, 1.50]})
    visits = groups(("Colorado Rapids", at_games, 1.65, 0.25), ("Real Salt Lake", at_games, 1.85, 0.25),
                    ("Colorado Rapids", 110, 2.15, 0.22), ("Real Salt Lake", 110, 1.77, 0.24))
    visits = visits.rename(columns={"band": "altitude_team"})
    visits.insert(0, "side", ["at altitude"] * 2 + ["sea-level host"] * 2)
    visits["ppg_exact"], visits["ci_exact"] = visits["home_ppg"], visits["ppg_ci95"]
    league = {"home_ppg": 1.72, "away_ppg": 1.03, "ppg_exact": 1.7180, "team_ppg": 1.38}
    return gaps, visits, league


def test_altitude_card_all_seasons_shape():
    card = ins.altitude_card(*altitude_inputs(), regression=ins.parse_regression(REPORT))
    f = " ".join(card["finding"])
    assert f.startswith("Colorado has the largest home-road gap (0.97, rank 1 of 3)."), f
    assert "its away PPG (0.64) is the lowest of all teams" in f, f
    assert "not clearly different from the average (1.65 and 1.85, 110 games each)" in f, f
    assert "Sea-level teams hosting Colorado or Real Salt Lake earn more points than average (1.96 in 220 games)" in f, f
    assert "This comes mainly from games against Colorado (2.15 in 110 games;" in f, f
    assert "mostly" not in f and "because" not in f.lower()
    assert card["explanations"][0].startswith("Team strength: Colorado's overall results in these "
                                              "seasons were below the league level (1.12"), card
    assert len(card["explanations"]) == 2, card       # regression is a check, not an explanation
    assert card["check"][0].startswith("home points are +0.17 per 1,000 m"), card
    assert "(+0.08, \u22120.06 to 0.22)" in card["check"][0], card      # real minus sign
    assert ins.CAVEAT not in " ".join(card["caveat"])
    # card: bold headline + at most three bullets; check and explanations only in the detail
    assert card["headline"] == ("Colorado's large home-road gap does not come with stronger "
                                "home results."), card["headline"]
    assert len(card["bullets"]) == 3, card["bullets"]
    assert card["bullets"][0] == ("Colorado: home-road gap 0.97 (rank 1 of 3); home PPG 1.61, "
                                  "below the league home average (1.72); away PPG 0.64, the "
                                  "lowest of all teams."), card["bullets"][0]
    assert card["bullets"][1].startswith("Against visitors from low altitude, home results at "
                                         "Colorado (1.65) and Real Salt Lake (1.85) are not "
                                         "clearly different"), card["bullets"][1]
    assert card["bullets"][2].startswith("Sea-level teams hosting Colorado or Real Salt Lake earn "
                                         "more points than average (1.96 in 220 games), mainly "
                                         "against Colorado (2.15 in 110 games;"), card["bullets"][2]
    md = ins.altitude_markdown(card)
    assert md.startswith("**Colorado's large") and md.count("\n- ") == 3, md
    assert "**Check" not in md and "Possible explanations" not in md, md
    detail = ins.altitude_detail_markdown(card)
    assert detail.index("**Check with team strength controlled**") \
        < detail.index("**Possible explanations**") < detail.index(":gray["), detail
    assert card["status"] == "none" and card["facts"]["away_rank"] == 3


def test_altitude_ranks_count_ranked_teams_only():
    gaps, visits, league = altitude_inputs()
    extra = gaps.iloc[[2]].assign(team_name="San Diego FC", gap_rank=None, away_rank=None,
                                  home_road_gap=-0.65)
    g = pd.concat([gaps.assign(ranked=True), extra.assign(ranked=False)], ignore_index=True)
    card = ins.altitude_card(g, visits, league)
    assert card["bullets"][0].startswith("Colorado: home-road gap 0.97 (rank 1 of 3);"), card
    assert card["facts"]["n_teams"] == 3


def test_altitude_headline_rules():
    gaps, visits, league = altitude_inputs()
    # home PPG above the league average by 0.05 or more -> "comes with" headline
    up = ins.altitude_card(gaps.assign(home_ppg=[1.80, 1.87, 1.70]), visits, league)
    assert up["headline"] == ("Colorado's large home-road gap comes with home results above the "
                              "league average."), up["headline"]
    # within 0.05 of the league average counts as "about equal": not "stronger home results"
    near = ins.altitude_card(gaps.assign(home_ppg=[1.74, 1.87, 1.70]), visits, league)
    assert near["headline"].endswith("does not come with stronger home results."), near
    assert "about equal to the league home average" in near["bullets"][0], near
    # rank 4 or lower -> neutral headline
    g = pd.concat([gaps, gaps.iloc[[2]].assign(team_name="Team D")], ignore_index=True)
    g["gap_rank"] = [4, 1, 2, 3]
    low = ins.altitude_card(g, visits, league)
    assert low["headline"] == "Colorado's home-road gap is 0.97, rank 4 of 4.", low["headline"]


def test_altitude_card_other_rank_strength_and_few_games():
    card = ins.altitude_card(*altitude_inputs(col_all_ppg=1.47, col_rank=2, at_games=16))
    f = " ".join(card["finding"])
    assert f.startswith("Colorado's home-road gap is 0.97 (rank 2 of 3)."), f
    assert "at Colorado 1.65 in 16 games (too few games to compare)" in f, f
    assert "were above the league level (1.47" in card["explanations"][0], card
    assert len(card["explanations"]) == 2 and card["check"] == []   # no regression report
    assert "**Check" not in ins.altitude_detail_markdown(card)
    assert card["status"] == "few"


def stadium_rows(*rows):
    """rows: (stadium, home_team, games, gap)"""
    return pd.DataFrame(rows, columns=["stadium", "home_team", "games", "gap"])


def test_enough_games():
    assert list(ins.enough_games(pd.Series([119, 30, 17]))) == [True, True, False]
    # one season: nobody reaches MIN_GAMES, so the bar is half of the most (8.5)
    assert list(ins.enough_games(pd.Series([17, 17, 15, 1]))) == [True, True, True, False]
    assert list(ins.enough_games(pd.Series([34, 17]))) == [True, False]   # 2024-2025


def test_map_sentences():
    df = stadium_rows(("A Park", "Team A", 119, 1.10), ("B Field", "Team B", 100, 0.95),
                      ("C Stadium", "Team C", 90, 0.70), ("D Arena", "Team D", 80, 0.50),
                      ("E Park", "Team E", 70, 0.40), ("F Field", "Team F", 60, -0.05),
                      ("G Bowl", "Team G", 120, 0.60), ("Tiny Park", "Team H", 12, 2.50))
    lines = ins.map_sentences(df)
    assert lines[0] == ("Largest home-road gap at a stadium: A Park (Team A) 1.10; B Field "
                        "(Team B) 0.95; C Stadium (Team C) 0.70."), lines
    assert lines[1] == ("Smallest: F Field (Team F) \u22120.05; E Park (Team E) 0.40; D Arena "
                        "(Team D) 0.50."), lines
    assert lines[2] == "1 stadium with too few games is grey and not compared.", lines
    assert lines[-1] == "Travel distance itself is compared in the Travel tab.", lines
    assert not any("Tiny" in line for line in lines)
    # few stadiums: at most half on each side, so no stadium is in both lists
    two = ins.map_sentences(df.iloc[[0, 1, 7]])
    assert two[0].endswith("A Park (Team A) 1.10.") and two[1] == "Smallest: B Field (Team B) 0.95."
    assert ins.map_sentences(df.iloc[[7]])[0] == ins.TOO_FEW
    assert ins.map_sentences(df.iloc[0:0]) is None


REG_FULL = """== Model A1 home points, all games (n = 3145, R-squared 0.049) ==
             variable   coef  ci95_low  ci95_high  p_value
0       travel_1000km  0.003    -0.090      0.095    0.956
1  time_zones_crossed -0.012    -0.111      0.086    0.808
2            eastward -0.020    -0.133      0.094    0.737
3      altitude_up_km  0.082    -0.058      0.222    0.251
4    altitude_down_km  0.172     0.043      0.301    0.009
5       home_strength  0.538     0.400      0.675    0.000
6       away_strength -0.562    -0.700     -0.423    0.000

== Model B1 home points, outdoor games (n = 2912, R-squared 0.051) ==
              variable   coef  ci95_low  ci95_high  p_value
0        travel_1000km  0.001    -0.095      0.097    0.981
1   time_zones_crossed -0.009    -0.112      0.094    0.862
2             eastward -0.049    -0.168      0.070    0.421
3       altitude_up_km  0.069    -0.073      0.210    0.342
4     altitude_down_km  0.172     0.039      0.306    0.012
5       cold_below_10c  0.175     0.023      0.327    0.024
6         hot_30c_plus  0.032    -0.139      0.204    0.710
7        rain_1mm_plus  0.292     0.038      0.545    0.024
8      wind_25kmh_plus  0.034    -0.196      0.264    0.771
9        home_strength  0.561     0.419      0.704    0.000
10       away_strength -0.540    -0.684     -0.395    0.000
"""


def test_regression_rows_and_labels():
    reg = ins.parse_regression(REG_FULL)
    a1, b1 = ins.regression_rows(reg, "A1"), ins.regression_rows(reg, "B1")
    assert len(a1) == 5 and len(b1) == 9, (len(a1), len(b1))
    assert "home_strength" not in set(b1["variable"]) and "away_strength" not in set(b1["variable"])
    assert list(a1["variable"]) == ["travel_1000km", "time_zones_crossed", "eastward",
                                    "altitude_up_km", "altitude_down_km"]
    assert a1.set_index("variable").loc["altitude_down_km", "label"] == \
        "Visitor came down from altitude (per 1,000 m)"
    assert list(b1[b1["clear"]]["variable"]) == ["altitude_down_km", "cold_below_10c",
                                                 "rain_1mm_plus"]
    assert set(ins.REGRESSION_LABELS) >= set(b1["variable"])
    for label, _, _ in ins.REGRESSION_LABELS.values():     # every label states a unit or base
        assert "per " in label or "vs " in label, label
    assert ins.regression_rows(reg, "B2").empty


def test_regression_sentence():
    reg = ins.parse_regression(REG_FULL)
    assert ins.regression_sentence(reg, "A1") == (
        "With team strength and season held equal, 1 of 5 conditions has a 95% interval that "
        "excludes 0: visitor came down from altitude (+0.17 home points per 1,000 m). The model "
        "as a whole (conditions, team strength and season) explains about 5% of the variation "
        "in home points (R-squared 0.049, 3,145 games).")
    b1 = ins.regression_sentence(reg, "B1")
    assert b1.startswith("With team strength and season held equal, 3 of 9 conditions have a "
                         "95% interval that excludes 0: visitor came down from altitude"), b1
    assert "and rain of 1 mm/h and more (+0.29 home points per game)." in b1, b1
    # nothing clear
    reg["A1"]["altitude_down_km"] = (0.10, -0.02, 0.22, 0.10)
    assert "none of the 5 conditions has a 95% interval that excludes 0." in \
        ins.regression_sentence(reg, "A1")
    for word in ("cause", "because", "effect", "leads to"):
        assert word not in b1.lower(), word
    assert ins.regression_sentence({}, "A1") is None


def test_rain_finding():
    df = groups(("1: dry (0 mm/h)", 2498, 1.71, 0.05), ("3: rain (1 mm/h and more)", 104, 1.97, 0.25))
    df["ppg_exact"], df["ci_exact"] = [1.7105, 1.9712], [0.0499, 0.2490]
    assert ins.rain_finding(df, 1.7174) == (
        "Outdoor games with rain of 1 mm/h and more: 1.97 home points per game in 104 games, "
        "higher than the outdoor average (1.72), but only just.")
    assert ins.rain_finding(df.iloc[[0]], 1.72) is None


def headline_conditions(rain_ppg=1.97, rain_ci=0.25):
    flat = groups(("1: <500 km", 355, 1.70, 0.14), ("2: 500-1,500 km", 1318, 1.71, 0.07))
    rain = groups(("1: dry (0 mm/h)", 2498, 1.71, 0.05), ("3: rain (1 mm/h and more)", 104,
                                                           rain_ppg, rain_ci))
    rain["ppg_exact"], rain["ci_exact"] = [1.7105, rain_ppg + 0.0012], [0.0499, rain_ci - 0.001]
    return [("Travel distance", "Travel distance", flat, "band", 1.72),
            ("time zones", "Time zones", flat, "band", 1.72),
            ("weather", "Temperature", flat, "band", 1.7174),
            ("weather", "Rain", rain, "band", 1.7174)]


def test_findings_headline():
    season = pd.DataFrame({"season": [2017, 2025], "home_ppg": [1.91, 1.56],
                           "away_ppg": [0.85, 1.18], "home_road_gap": [1.06, 0.38]})
    card = ins.altitude_card(*altitude_inputs())
    lines = ins.findings_headline(season, headline_conditions(), card)
    assert lines == [
        "Home advantage fell from a home-road gap of 1.06 in 2017 to 0.38 in 2025.",
        "Travel distance, time zones and weather show no clear association with home results; "
        "home results in rain of 1 mm/h and more are only just above the average.",
        "For altitude, Colorado stands out through weak away results rather than stronger "
        "home results."], lines
    # a clearly higher rain band leaves weather out of the "no clear association" list
    lines = ins.findings_headline(season.assign(home_road_gap=[0.38, 1.06]),
                                  headline_conditions(rain_ppg=2.30, rain_ci=0.20), None)
    assert lines[0] == "Home advantage rose from a home-road gap of 0.38 in 2017 to 1.06 in 2025."
    assert lines[1] == "Travel distance and time zones show no clear association with home results."
    assert lines[2] == "Home results in rain of 1 mm/h and more are higher than average.", lines
    assert len(lines) == 3
    one = ins.findings_headline(season.iloc[[1]], headline_conditions(), None)
    assert one[0] == "In 2025, the home-road gap was 0.38.", one


def test_altitude_finding():
    card = ins.altitude_card(*altitude_inputs())
    text = ins.altitude_finding(card)
    assert text == ("Colorado has the largest home-road gap (0.97, rank 1 of 3); home results at "
                    "Colorado and at Real Salt Lake against visitors from low altitude are not "
                    "clearly different from the average (1.65 and 1.85, 110 games each)."), text
    assert ". " not in text and text.endswith("."), text    # one sentence
    assert ins.altitude_finding(None) is None


def test_regression_weather_clause():
    reg = ins.parse_regression(REG_FULL)
    clause = ins.regression_weather_clause(reg)
    assert clause == (
        "With team strength held equal, cold kickoffs below 10 °C and rain of 1 mm/h and more "
        "go with slightly more home points (outdoor games), but with 9 conditions tested one "
        "of these may be chance."), clause
    assert "all seasons 2017–2025" in ins.regression_weather_clause(reg, all_seasons=False)
    # the headline carries the clause after the conditions, before altitude
    season = pd.DataFrame({"season": [2017, 2025], "home_ppg": [1.91, 1.56],
                           "away_ppg": [0.85, 1.18], "home_road_gap": [1.06, 0.38]})
    lines = ins.findings_headline(season, headline_conditions(),
                                  ins.altitude_card(*altitude_inputs()), reg)
    assert len(lines) == 4 and lines[2] == clause, lines
    # one clear term, negative: singular verb, "fewer", "this may be chance"
    reg["B1"]["cold_below_10c"] = (0.10, -0.02, 0.22, 0.10)
    reg["B1"]["rain_1mm_plus"] = (-0.30, -0.55, -0.05, 0.02)
    assert ins.regression_weather_clause(reg) == (
        "With team strength held equal, rain of 1 mm/h and more goes with slightly fewer home "
        "points (outdoor games), but with 9 conditions tested this may be chance.")
    # no weather term clear (altitude still is): no clause, headline unchanged
    reg["B1"]["rain_1mm_plus"] = (0.20, -0.05, 0.45, 0.10)
    assert ins.regression_weather_clause(reg) is None
    assert ins.regression_rows(reg, "B1")["clear"].any()
    assert len(ins.findings_headline(season, headline_conditions(), None, reg)) == 2
    assert ins.regression_weather_clause({}) is None
    for word in ("cause", "because", "effect", "leads to"):
        assert word not in clause.lower(), word


def test_season_list():
    assert ins.season_list([2019, 2017]) == "2017, 2019"
    assert ins.season_list([2017, 2018, 2019, 2022, 2023]) == "2017–2019, 2022, 2023"
    assert ins.season_list([2024]) == "2024"


def test_map_gap_legend():
    import style as sty
    # one stadium (one host team): one item with its value, not "0.97 to 0.97" four times
    one = sty.gap_legend([0.97])
    assert [t for _, t, _ in one] == ["0.97"], one
    assert sty.gap_legend_color(0.97, one) == one[0][2]
    two = sty.gap_legend([0.76, 0.40, 0.76])
    assert [t for _, t, _ in two] == ["0.40", "0.76"], two
    assert sty.gap_legend_color(0.40, two) != sty.gap_legend_color(0.76, two)
    four = sty.gap_legend([0.16, 0.5, 0.7, 0.9, 0.97])
    assert len(four) == 4 and four[0][1] == "0.16 to 0.50" and four[-1][1].endswith("0.97")
    assert sty.gap_legend_color(0.16, four) == sty.GAP_STEPS[0]
    assert sty.gap_legend_color(0.97, four) == sty.GAP_STEPS[3]
    assert sty.gap_legend([]) == []


def test_win_percentages():
    totals = pd.Series({"games": 3145, "home_ppg": 1.72, "home_win_pct": 49.0,
                        "draw_pct": 24.7, "away_win_pct": 26.3})
    assert ins.results_sentence(totals) == (
        "Home teams earned 1.72 points per game: they won 49.0%, drew 24.7% and lost 26.3% of "
        "their games.")
    host = totals.copy()
    host[["games", "home_ppg", "home_win_pct", "draw_pct", "away_win_pct"]] = [119, 1.82, 52.1,
                                                                                26.1, 21.8]
    assert ins.results_sentence(host, "Atlanta United FC") == (
        "Atlanta United FC earned 1.82 points per game at home: won 52.1%, drew 26.1% and lost "
        "21.8% of its home games.")
    assert ins.results_sentence(pd.Series({**totals, "games": 0})) is None
    # headline: win % of the first and last season after the gap
    season = pd.DataFrame({"season": [2017, 2025], "home_ppg": [1.91, 1.56],
                           "away_ppg": [0.85, 1.18], "home_road_gap": [1.06, 0.38],
                           "home_win_pct": [55.6, 43.7]})
    assert ins.findings_headline(season, [], None)[0] == (
        "Home advantage fell from a home-road gap of 1.06 in 2017 to 0.38 in 2025; home teams "
        "won 55.6% of their games in 2017 and 43.7% in 2025.")
    same = season.assign(home_road_gap=[0.40, 0.42])
    assert ins.findings_headline(same, [], None)[0] == (
        "The home-road gap stayed about the same: 0.40 in 2017 and 0.42 in 2025; home teams "
        "won 55.6% of their games in 2017 and 43.7% in 2025.")
    one = pd.DataFrame({"season": [2024], "home_ppg": [1.59], "away_ppg": [1.17],
                        "home_road_gap": [0.42], "home_win_pct": [44.8]})
    assert ins.findings_headline(one, [], None)[0] == (
        "In 2024, the home-road gap was 0.42 and home teams won 44.8% of their games.")
    # finding card "Home edge over time"
    assert ins.win_share_sentence(season) == (
        "Home teams won 55.6% of their games in 2017 and 43.7% in 2025.")
    assert ins.win_share_sentence(one) == "Home teams won 44.8% of their games in 2024."
    assert ins.win_share_sentence(season.iloc[0:0]) is None


def test_scale_sentence():
    # all teams, all seasons: 3,145 games / 185 team-seasons = 17
    assert ins.scale_sentence(3145, 185) == (
        "A team plays about 17 home games per season, so 0.1 points per game is about 1.7 "
        "points over a season's home games.")
    assert ins.scale_sentence(119, 7).startswith("A team plays about 17 home games")  # host team
    assert ins.scale_sentence(493, 29).startswith("A team plays about 17 home games")  # one season
    assert "about 2.0 points" in ins.scale_sentence(400, 20)    # from the data, not fixed
    assert ins.scale_sentence(0, 0) is None


if __name__ == "__main__":
    checks = [f for name, f in sorted(globals().items()) if name.startswith("test_")]
    for check in checks:
        check()
    print(f"PASS: {len(checks)} insight checks")
