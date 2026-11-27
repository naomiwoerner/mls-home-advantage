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


if __name__ == "__main__":
    checks = [f for name, f in sorted(globals().items()) if name.startswith("test_")]
    for check in checks:
        check()
    print(f"PASS: {len(checks)} insight checks")
