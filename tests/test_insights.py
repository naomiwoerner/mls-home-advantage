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
    assert lines[1] == "1 group with fewer than 30 games is not compared.", lines
    assert lines[-1] == ins.CAVEAT


def test_empty():
    assert ins.compare_groups(groups(), "band", 1.7) == [ins.TOO_FEW, ins.CAVEAT]


def test_no_clear_difference():
    df = groups(("1: <500 km", 355, 1.70, 0.14), ("2: 500-1,500 km", 1318, 1.71, 0.07),
                ("3: 1,500-3,000 km", 1086, 1.73, 0.08), ("4: >3,000 km", 386, 1.72, 0.13))
    lines = ins.compare_groups(df, "band", 1.72)
    assert lines[0] == "No clear difference: all 4 groups are within 0.02 points of the average (1.72).", lines
    assert lines == [lines[0], ins.CAVEAT]


def test_higher_and_lower_named():
    df = groups(("1: dry", 2498, 1.71, 0.05), ("2: light", 310, 1.70, 0.15),
                ("3: rain (1 mm/h and more)", 104, 1.97, 0.20), ("4: snow", 200, 1.40, 0.15))
    lines = ins.compare_groups(df, "band", 1.72)
    assert lines[0] == ("Higher than average: rain (1 mm/h and more), 1.97 points per game "
                        "in 104 games."), lines
    assert lines[1] == "Lower than average: snow, 1.40 points per game in 200 games.", lines
    assert lines[2] == "The other 2 groups are not clearly different from the average (1.72).", lines
    assert lines[-1] == ins.CAVEAT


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
    md = ins.card_markdown(["No clear difference: x.", ins.CAVEAT])
    assert md == f"No clear difference: x.\n\n:gray[{ins.CAVEAT}]"


def test_trend_sentences():
    df = pd.DataFrame({"season": [2017, 2018, 2025], "home_ppg": [1.91, 1.83, 1.56],
                       "away_ppg": [0.85, 0.96, 1.18], "home_road_gap": [1.06, 0.87, 0.38]})
    lines = ins.trend_sentences(df)
    assert lines[0] == "Home teams earned 1.91 points per game in 2017 and 1.56 in 2025 (0.35 lower).", lines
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
    assert card["caveat"][-1] == ins.CAVEAT
    md = ins.altitude_markdown(card)
    assert md.index("Sea-level teams") < md.index("**Check with team strength controlled**") \
        < md.index("**Possible explanations**"), md


def test_altitude_card_other_rank_strength_and_few_games():
    card = ins.altitude_card(*altitude_inputs(col_all_ppg=1.47, col_rank=2, at_games=16))
    f = " ".join(card["finding"])
    assert f.startswith("Colorado's home-road gap is 0.97 (rank 2 of 3)."), f
    assert "at Colorado 1.65 in 16 games (too few games to compare)" in f, f
    assert "were above the league level (1.47" in card["explanations"][0], card
    assert len(card["explanations"]) == 2 and card["check"] == []   # no regression report
    assert "**Check" not in ins.altitude_markdown(card)


def test_map_sentences():
    df = groups(("1: <500 km", 355, 1.70, 0.14), ("2: 500-1,500 km", 1318, 1.71, 0.07))
    df = df.rename(columns={"band": "distance_band"})
    lines = ins.map_sentences(df, 1.72)
    assert lines[0] == ("Travel distance shows no clear association with home results: both "
                        "groups are within 0.02 points of the average (1.72)."), lines
    assert lines[-2].startswith("The map is for orientation") and lines[-1] == ins.CAVEAT
    other = ins.map_sentences(groups(("1: a", 500, 2.2, 0.1), ("2: b", 500, 1.72, 0.1)).rename(
        columns={"band": "distance_band"}), 1.7)
    assert other[0].startswith("Travel distance: higher than average: a, 2.20"), other


def test_rain_finding():
    df = groups(("1: dry (0 mm/h)", 2498, 1.71, 0.05), ("3: rain (1 mm/h and more)", 104, 1.97, 0.25))
    df["ppg_exact"], df["ci_exact"] = [1.7105, 1.9712], [0.0499, 0.2490]
    assert ins.rain_finding(df, 1.7174) == (
        "Outdoor games with rain of 1 mm/h and more: 1.97 home points per game in 104 games, "
        "higher than the outdoor average (1.72), but only just.")
    assert ins.rain_finding(df.iloc[[0]], 1.72) is None


def test_altitude_finding():
    card = ins.altitude_card(*altitude_inputs())
    text = ins.altitude_finding(card)
    assert text == ("Colorado has the largest home-road gap (0.97, rank 1 of 3); home results at "
                    "Colorado and at Real Salt Lake against visitors from low altitude are not "
                    "clearly different from the average (1.65 and 1.85, 110 games each)."), text
    assert ". " not in text and text.endswith("."), text    # one sentence
    assert ins.altitude_finding(None) is None


if __name__ == "__main__":
    checks = [f for name, f in sorted(globals().items()) if name.startswith("test_")]
    for check in checks:
        check()
    print(f"PASS: {len(checks)} insight checks")
