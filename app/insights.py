"""
insights.py - Rules that turn query results into the short answer-card text.

No database access here: every function takes a DataFrame that a query in
app/queries.py returned for the current filters, so the text always matches the
numbers on the page. Tested by tests/test_insights.py (plain asserts).

Wording rules: plain and short; no causal wording; findings only (possible
explanations are written separately and labelled as such).
"""
MIN_GAMES = 30   # groups with fewer games are drawn hollow and not compared
JUST_MARGIN = 0.05  # interval clears the average by less than this: "only just"

CAVEAT = "This is an association in the data, not proof of cause."
TOO_FEW = "Too few games in this selection for a reliable comparison."


def band_label(text):
    """'2: 500-1,500 km' -> '500-1,500 km' (the number only keeps the sort order)."""
    return text.split(": ", 1)[1] if ": " in str(text) else str(text)


def _interval(row):
    """Unrounded interval if the query has it, else the rounded columns."""
    ppg = row["ppg_exact"] if "ppg_exact" in row else row["home_ppg"]
    ci = row["ci_exact"] if "ci_exact" in row else row["ppg_ci95"]
    return float(ppg) - float(ci), float(ppg) + float(ci)


def _games(n):
    return f"{int(n):,} game" + ("" if int(n) == 1 else "s")


def _describe(row, label_col, margin, side):
    """'rain, 1.97 points per game in 104 games' plus '(only just above the average)'
    when the interval clears the average by less than JUST_MARGIN points."""
    text = (f"{band_label(row[label_col])}, {float(row['home_ppg']):.2f} points per game "
            f"in {_games(row['games'])}")
    if margin < JUST_MARGIN:
        text += f" (only just {side} the average)"
    return text


def compare_groups(df, label_col, reference):
    """Sentences for one group comparison.

    df        one row per group with games, home_ppg, ppg_ci95 (and ideally
              ppg_exact, ci_exact)
    label_col column holding the group name
    reference average home PPG of all shown games (unrounded if possible)
    Returns a list of sentences; the last one is always CAVEAT.
    """
    if df is None or df.empty:
        return [TOO_FEW, CAVEAT]
    big = df[df["games"] >= MIN_GAMES]
    n_small = len(df) - len(big)
    small_note = []
    if n_small:
        small_note = [f"{n_small} group{'s' if n_small > 1 else ''} with fewer than "
                      f"{MIN_GAMES} games {'are' if n_small > 1 else 'is'} not compared."]
    if len(big) < 2:
        return [TOO_FEW] + small_note + [CAVEAT]

    above, below = [], []
    for _, row in big.iterrows():
        low, high = _interval(row)
        if low > reference:
            above.append((row, low - reference))
        elif high < reference:
            below.append((row, reference - high))

    if not above and not below:
        biggest = max(abs(float(r["home_ppg"]) - reference) for _, r in big.iterrows())
        which = "both groups are" if len(big) == 2 else f"all {len(big)} groups are"
        lines = [f"No clear difference: {which} within {biggest:.2f} points "
                 f"of the average ({reference:.2f})."]
    else:
        lines = []
        if above:
            lines.append("Higher than average: "
                         + "; ".join(_describe(r, label_col, m, "above") for r, m in above) + ".")
        if below:
            lines.append("Lower than average: "
                         + "; ".join(_describe(r, label_col, m, "below") for r, m in below) + ".")
        rest = len(big) - len(above) - len(below)
        if rest:
            which = "The other group is" if rest == 1 else f"The other {rest} groups are"
            lines.append(f"{which} not clearly different from the average ({reference:.2f}).")
    return lines + small_note + [CAVEAT]


def card_markdown(lines):
    """Answer-card body: the finding lines, then the caveat in a smaller grey line."""
    if lines and lines[-1] == CAVEAT:
        body, caveat = lines[:-1], lines[-1]
    else:
        body, caveat = lines, None
    text = " ".join(body)
    if caveat:
        text += f"\n\n:gray[{caveat}]"
    return text


# ------------------------------------------------------------------ status of one group
def status(row, reference):
    """'few', 'above', 'below' or 'none' (interval overlaps the reference), plus the
    margin by which the interval clears the reference (0 for 'few'/'none')."""
    if int(row["games"]) < MIN_GAMES:
        return "few", 0.0
    low, high = _interval(row)
    if low > reference:
        return "above", low - reference
    if high < reference:
        return "below", reference - high
    return "none", 0.0


def _ppg_games(row):
    return f"{float(row['home_ppg']):.2f} in {_games(row['games'])}"


def _status_words(st, margin):
    words = {"above": "higher than average", "below": "lower than average",
             "none": "not clearly different from the average",
             "few": "too few games to compare"}[st]
    if st in ("above", "below") and margin < JUST_MARGIN:
        words += f" (only just {'above' if st == 'above' else 'below'} the average)"
    return words


# ------------------------------------------------------------------ overview trend
def trend_sentences(by_season, host=None):
    """Overview card: first vs last season of the selection (home PPG and gap).
    by_season: OVERVIEW_BY_SEASON result (season, home_ppg, away_ppg, home_road_gap).
    host: team name when the selection is one host team's games, else None."""
    who = "home teams" if host is None else host
    at_home = "" if host is None else " at home"
    visitors = "away teams" if host is None else "its visitors"
    # With one host team the difference is the host's home PPG minus its visitors' PPG
    # in the same games, not the team's home-road gap (home PPG minus its own away PPG).
    gap_name = "the home-road gap" if host is None else "home minus visitors"
    if by_season is None or by_season.empty:
        return None
    first, last = by_season.iloc[0], by_season.iloc[-1]
    if len(by_season) == 1:
        return [f"In {int(first['season'])}, {who} earned {first['home_ppg']:.2f} points "
                f"per game{at_home} and {visitors} {first['away_ppg']:.2f} "
                f"({gap_name} {first['home_road_gap']:.2f})."]
    f_s, l_s = int(first["season"]), int(last["season"])
    change = float(last["home_ppg"]) - float(first["home_ppg"])
    direction = ("lower" if change < 0 else "higher") if abs(change) >= 0.005 else "the same"
    lines = [f"{who[0].upper() + who[1:]} earned {first['home_ppg']:.2f} points per game{at_home} in {f_s} and "
             f"{last['home_ppg']:.2f} in {l_s}"
             + ("." if direction == "the same" else f" ({abs(change):.2f} {direction}).")]
    if host is None:
        lines.append(f"The home-road gap (home minus away points per game) went from "
                     f"{first['home_road_gap']:.2f} to {last['home_road_gap']:.2f}.")
    else:
        lines.append(f"Home minus visitors (points per game in the same games) went from "
                     f"{first['home_road_gap']:.2f} to {last['home_road_gap']:.2f}.")
    if f_s < 2020 < l_s:
        lines.append("Seasons 2020 and 2021 are not in the data.")
    return lines


# ------------------------------------------------------------------ regression report
def parse_regression(text):
    """Read notes/regression_report.txt (written by analysis_regression.py).
    Returns {model: {"r2": float, "n": int, variable: (coef, low, high, p)}} for the
    models A1, A2, B1, B2 (robustness sections are skipped)."""
    import re
    models, current = {}, None
    for line in text.splitlines():
        head = re.match(r"== Model (\w+) .*\(n = (\d+), R-squared ([\d.]+)\) ==", line)
        if head:
            current = head.group(1)
            models[current] = {"n": int(head.group(2)), "r2": float(head.group(3))}
            continue
        if line.startswith("=="):
            current = None
            continue
        row = re.match(r"\s*\d+\s+(\w+)\s+(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)\s+([\d.]+)\s*$", line)
        if current and row:
            models[current][row.group(1)] = tuple(float(row.group(i)) for i in range(2, 6))
    return models


# ------------------------------------------------------------------ altitude card
def altitude_card(gaps, visits, league, regression=None):
    """Altitude answer card for the current season range, all teams.

    gaps       TEAM_GAPS result (team_name, gap_rank, away_rank, home_ppg, away_ppg,
               home_road_gap, all_ppg)
    visits     ALTITUDE_VISITS result (side, altitude_team, measures)
    league     OVERVIEW_TOTALS row for all teams (home_ppg, ppg_exact, team_ppg)
    regression parse_regression() result or None
    Returns {"finding": [...], "check": [...], "explanations": [...], "caveat": [...]}
    ("check": the regression result, a test and not an explanation), or None if
    Colorado or Real Salt Lake has no games in the range.
    """
    col_name, rsl_name = "Colorado Rapids", "Real Salt Lake"
    teams = gaps.set_index("team_name")
    if col_name not in teams.index or rsl_name not in teams.index or visits.empty:
        return None
    col, n_teams = teams.loc[col_name], len(teams)
    ref = float(league["ppg_exact"])
    finding = []

    rank = int(col["gap_rank"])
    if rank == 1:
        finding.append(f"Colorado has the largest home-road gap ({col['home_road_gap']:.2f}, "
                       f"rank 1 of {n_teams}).")
    else:
        finding.append(f"Colorado's home-road gap is {col['home_road_gap']:.2f} "
                       f"(rank {rank} of {n_teams}).")
    side = "below" if col["home_ppg"] < league["home_ppg"] else (
        "above" if col["home_ppg"] > league["home_ppg"] else "equal to")
    away_rank = int(col["away_rank"])
    away_text = ("the lowest of all teams" if away_rank == n_teams
                 else f"rank {away_rank} of {n_teams}")
    finding.append(f"Its home PPG ({col['home_ppg']:.2f}) is {side} the league home average "
                   f"({league['home_ppg']:.2f}), and its away PPG ({col['away_ppg']:.2f}) is "
                   f"{away_text}.")

    def row(side_name, team):
        hit = visits[(visits["side"] == side_name) & (visits["altitude_team"] == team)]
        return None if hit.empty else hit.iloc[0]

    # Home results at the two altitude teams against visitors from low altitude
    at = [(name, row("at altitude", team)) for name, team in
          (("Colorado", col_name), ("Real Salt Lake", rsl_name))]
    at = [(n, r) for n, r in at if r is not None]
    states = [status(r, ref) for _, r in at]
    if at and all(s == "none" for s, _ in states):
        games = [int(r["games"]) for _, r in at]
        g_text = (f"{games[0]:,} games each" if len(set(games)) == 1
                  else " and ".join(f"{g:,}" for g in games) + " games")
        ppgs = " and ".join("{:.2f}".format(float(r["home_ppg"])) for _, r in at)
        finding.append("Home results at " + " and at ".join(n for n, _ in at)
                       + " against visitors from low altitude are not clearly different from "
                       f"the average ({ppgs}, {g_text}).")
    elif at:
        parts = [f"at {n} {_ppg_games(r)} ({_status_words(*s)})" for (n, r), s in zip(at, states)]
        finding.append("Home results against visitors from low altitude: " + "; ".join(parts) + ".")

    # Sea-level teams hosting Colorado or Real Salt Lake: combined, then per visitor
    hosts = visits[visits["side"] == "sea-level host"]
    if not hosts.empty:
        games = int(hosts["games"].sum())
        pts = float((hosts["ppg_exact"] * hosts["games"]).sum())
        ppg = pts / games
        # interval of the combined group from the two groups' variances
        var = float((((hosts["ci_exact"] / 1.96) ** 2) * hosts["games"] ** 2).sum()) / games ** 2
        combined = {"games": games, "home_ppg": round(ppg, 2), "ppg_exact": ppg,
                    "ci_exact": 1.96 * var ** 0.5}
        st_all, m_all = status(combined, ref)
        verb = {"above": "earn more points than average",
                "below": "earn fewer points than average",
                "none": "are not clearly different from the average",
                "few": "have too few games to compare"}[st_all]
        if st_all in ("above", "below") and m_all < JUST_MARGIN:
            verb += f" (only just {'above' if st_all == 'above' else 'below'} the average)"
        finding.append(f"Sea-level teams hosting Colorado or Real Salt Lake {verb} "
                       f"({ppg:.2f} in {_games(games)}).")
        per = {t: row("sea-level host", t) for t in (col_name, rsl_name)}
        per_state = {t: status(r, ref)[0] for t, r in per.items() if r is not None}
        if st_all in ("above", "below") and len(per_state) == 2 \
                and sorted(per_state.values()).count(st_all) == 1:
            main = next(t for t, s in per_state.items() if s == st_all)
            other = next(t for t in per_state if t != main)
            short = {col_name: "Colorado", rsl_name: "Real Salt Lake"}
            finding.append(f"This comes mainly from games against {short[main]} "
                           f"({_ppg_games(per[main])}; against {short[other]} "
                           f"{float(per[other]['home_ppg']):.2f}, "
                           f"{_status_words(*status(per[other], ref))}).")

    diff = float(col["all_ppg"]) - float(league["team_ppg"])
    level = ("about equal to" if abs(diff) < 0.05 else
             "below" if diff < 0 else "above")
    explanations = [
        f"Team strength: Colorado's overall results in these seasons were {level} the league "
        f"level ({col['all_ppg']:.2f} points per game, league {league['team_ppg']:.2f}), and "
        "the gap alone cannot separate a home from an away side.",
        "A possible cost of travelling down from altitude for the away team.",
    ]
    check = []
    if regression and "A1" in regression and "altitude_down_km" in regression["A1"]:
        down, up = regression["A1"]["altitude_down_km"], regression["A1"]["altitude_up_km"]
        down_b = regression.get("B1", {}).get("altitude_down_km")
        check.append(
            f"home points are {down[0]:+.2f} per 1,000 m the visitor "
            f"comes down (95% interval {down[1]:.2f} to {down[2]:.2f}"
            + (f"; outdoor games {down_b[0]:+.2f}" if down_b else "") + "), while playing at "
            f"altitude shows no clear association ({up[0]:+.2f}, {up[1]:.2f} to {up[2]:.2f}). "
            "Both terms only vary in games with Colorado or Real Salt Lake, so they cannot "
            "separate altitude from other traits of these two teams.")

    sizes = [int(r["games"]) for _, r in at]
    cis = [float(r["ppg_ci95"]) for _, r in at]
    caveat = []
    if sizes:
        caveat.append(f"The groups at Colorado and Real Salt Lake have about "
                      f"{round(sum(sizes) / len(sizes)):,} games each, so their intervals are "
                      f"wide (about ±{max(cis):.2f}).")
    caveat.append(CAVEAT)
    return {"finding": finding, "check": check, "explanations": explanations, "caveat": caveat}


def altitude_markdown(card):
    """Finding, the regression check, labelled possible explanations, caveat in grey."""
    text = " ".join(card["finding"])
    if card.get("check"):
        text += ("\n\n**Check with team strength controlled** (all seasons, "
                 "analysis_regression.py): " + " ".join(card["check"]))
    text += "\n\n**Possible explanations** (not tested by these numbers):\n"
    text += "".join(f"\n- {e}" for e in card["explanations"])
    text += "\n\n:gray[" + " ".join(card["caveat"]) + "]"
    return text


# ------------------------------------------------------------------ map and findings
def map_sentences(distance, reference):
    """Map card: what the travel query says, then that the map is for orientation."""
    lines = compare_groups(distance, "distance_band", reference)
    body = [l for l in lines if l != CAVEAT]
    if body and body[0].startswith("No clear difference"):
        body[0] = ("Travel distance shows no clear association with home results: "
                   + body[0][len("No clear difference: "):])
    else:
        body[0] = "Travel distance: " + body[0][0].lower() + body[0][1:]
    return body + ["The map is for orientation; the comparison is in the Travel tab.", CAVEAT]


def first_sentence(lines):
    """First finding line of compare_groups(), with the extra notes left out."""
    return lines[0] if lines else TOO_FEW


def rain_finding(rain, reference):
    """One sentence on the heaviest rain band (label starting '3:'), or None."""
    hit = rain[rain["band"].astype(str).str.startswith("3:")]
    if hit.empty:
        return None
    row = hit.iloc[0]
    st, margin = status(row, reference)
    words = {"above": "higher than", "below": "lower than",
             "none": "not clearly different from", "few": None}[st]
    text = (f"Outdoor games with rain of 1 mm/h and more: {float(row['home_ppg']):.2f} home "
            f"points per game in {_games(row['games'])}")
    if words is None:
        return text + ", too few games to compare."
    text += f", {words} the outdoor average ({reference:.2f})"
    if st in ("above", "below") and margin < JUST_MARGIN:
        text += ", but only just"
    return text + "."


def altitude_finding(card):
    """For the Findings tab: the altitude card's first sentence (Colorado's gap) joined
    with its sentence on home results at Colorado and Real Salt Lake against visitors
    from low altitude."""
    if not card or not card["finding"]:
        return None
    first = card["finding"][0]
    at = next((f for f in card["finding"] if f.startswith("Home results")), None)
    if at is None:
        return first
    return first[:-1] + "; " + at[0].lower() + at[1:]
