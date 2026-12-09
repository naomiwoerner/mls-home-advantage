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
LEVEL_MARGIN = 0.05  # team PPG within this of the league value: "about equal to"

CAVEAT = "This is an association in the data, not proof of cause."   # Findings tab + footer
TOO_FEW = "Too few games in this selection for a reliable comparison."
MINUS = "\u2212"   # real minus sign for negative numbers in generated text


def num(value, fmt=".2f"):
    """Number as text with a real minus sign: num(-0.18) -> '−0.18'."""
    return format(float(value), fmt).replace("-", MINUS)


def signed(value, fmt=".2f"):
    """Number with its sign: '+0.17' or '−0.02'."""
    return num(value, "+" + fmt)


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
    Returns a list of sentences (the caveat is shown once per page, not per card).
    """
    if df is None or df.empty:
        return [TOO_FEW]
    big = df[df["games"] >= MIN_GAMES]
    n_small = len(df) - len(big)
    small_note = []
    if n_small:
        small_note = [f"{n_small} group{'s' if n_small > 1 else ''} with fewer than "
                      f"{MIN_GAMES} games {'are' if n_small > 1 else 'is'} not compared."]
    if len(big) < 2:
        return [TOO_FEW] + small_note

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
    return lines + small_note


def card_markdown(lines):
    """Answer-card body: the finding lines as one paragraph."""
    return " ".join(lines)


# ------------------------------------------------------------------ status badges
# status -> (badge text, st.badge colour). Streamlit only has named badge colours:
# coral -> "red", amber -> "orange".
BADGES = {"none": ("no clear difference", "gray"), "above": ("higher than average", "green"),
          "below": ("lower than average", "red"), "just": ("only just", "orange"),
          "few": ("too few games", "gray"), "mixed": ("higher and lower groups", "gray")}


def _status_of(states):
    """One badge status from a list of (status, margin) of the compared groups."""
    if not states:
        return "few"
    above = [m for s, m in states if s == "above"]
    below = [m for s, m in states if s == "below"]
    if above and below:
        return "mixed"
    if not above and not below:
        return "few" if all(s == "few" for s, _ in states) else "none"
    margins = above or below
    if all(m < JUST_MARGIN for m in margins):
        return "just"
    return "above" if above else "below"


def group_status(df, reference):
    """Badge status for a group comparison with the same rules as compare_groups():
    'none', 'above', 'below', 'just' (every clear group clears the average by less than
    JUST_MARGIN), 'mixed' (groups above and below) or 'few' (fewer than 2 groups with
    MIN_GAMES games)."""
    if df is None or df.empty:
        return "few"
    big = df[df["games"] >= MIN_GAMES]
    if len(big) < 2:
        return "few"
    return _status_of([status(r, reference) for _, r in big.iterrows()])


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
def trend_sentences(by_season, host=None, after_results=False):
    """Overview card: first vs last season of the selection (home PPG and gap).
    by_season: OVERVIEW_BY_SEASON result (season, home_ppg, away_ppg, home_road_gap).
    host: team name when the selection is one host team's games, else None.
    after_results: the card already starts with results_sentence() (Overview), so the
    season sentence says "they" / "it" instead of naming the teams again."""
    who = "home teams" if host is None else host
    at_home = "" if host is None else " at home"
    visitors = "away teams" if host is None else "its visitors"
    # With one host team the difference is the host's home PPG minus its visitors' PPG
    # in the same games, not the team's home-road gap (home PPG minus its own away PPG).
    gap_name = "the home-road gap" if host is None else "home minus visitors"
    if by_season is None or by_season.empty:
        return None
    first, last = by_season.iloc[0], by_season.iloc[-1]
    # a negative last value: say plainly who earned more
    neg = "" if float(last["home_road_gap"]) >= 0 else (
        " (away teams earned more points than home teams in those games)" if host is None
        else f" (visitors earned more points than {host} in those games)")
    if len(by_season) == 1:
        return [f"In {int(first['season'])}, {who} earned {first['home_ppg']:.2f} points "
                f"per game{at_home} and {visitors} {first['away_ppg']:.2f} "
                f"({gap_name} {num(first['home_road_gap'])}){neg}."]
    f_s, l_s = int(first["season"]), int(last["season"])
    change = float(last["home_ppg"]) - float(first["home_ppg"])
    direction = ("lower" if change < 0 else "higher") if abs(change) >= 0.005 else "the same"
    tail = "." if direction == "the same" else f" ({abs(change):.2f} {direction})."
    if after_results:
        # starts with the seasons, so it does not repeat the opening of results_sentence()
        lines = [f"In {f_s} {'they' if host is None else 'it'} earned {first['home_ppg']:.2f} "
                 f"points per game at home, in {l_s} {last['home_ppg']:.2f}" + tail]
    else:
        lines = [f"{who[0].upper() + who[1:]} earned {first['home_ppg']:.2f} points per game"
                 f"{at_home} in {f_s} and {last['home_ppg']:.2f} in {l_s}" + tail]
    if host is None:
        lines.append(f"The home-road gap (home minus away points per game) went from "
                     f"{num(first['home_road_gap'])} to {num(last['home_road_gap'])}{neg}.")
    else:
        lines.append(f"Home minus visitors (points per game in the same games) went from "
                     f"{num(first['home_road_gap'])} to {num(last['home_road_gap'])}{neg}.")
    if f_s < 2020 < l_s:
        lines.append("Seasons 2020 and 2021 are not in the data.")
    return lines


def pct(value):
    """A percentage with one decimal: 49.0%."""
    return num(value, ".1f") + "%"


def results_sentence(totals, host=None):
    """Overview, under the metrics: home PPG translated into wins, draws and losses.
    totals: OVERVIEW_TOTALS row (home_ppg, home_win_pct, draw_pct, away_win_pct)."""
    if totals is None or not totals["games"]:
        return None
    won, drew, lost = (pct(totals[c]) for c in ("home_win_pct", "draw_pct", "away_win_pct"))
    if host is None:
        return (f"Home teams earned {totals['home_ppg']:.2f} points per game: they won {won}, "
                f"drew {drew} and lost {lost} of their games.")
    return (f"{host} earned {totals['home_ppg']:.2f} points per game at home: won {won}, "
            f"drew {drew} and lost {lost} of its home games.")


def win_share_sentence(by_season):
    """Findings card 'Home edge over time': home win % in the first and last season."""
    if by_season is None or by_season.empty:
        return None
    first, last = by_season.iloc[0], by_season.iloc[-1]
    if len(by_season) == 1:
        return (f"Home teams won {pct(first['home_win_pct'])} of their games in "
                f"{int(first['season'])}.")
    return (f"Home teams won {pct(first['home_win_pct'])} of their games in "
            f"{int(first['season'])} and {pct(last['home_win_pct'])} in {int(last['season'])}.")


def scale_sentence(games, team_seasons):
    """'How to read' line on scale: home games per team and season in the selection
    (games / team-seasons, rounded), and what 0.1 points per game adds up to."""
    if not games or not team_seasons:
        return None
    per = round(float(games) / float(team_seasons))
    return (f"A team plays about {per} home games per season, so 0.1 points per game is about "
            f"{0.1 * per:.1f} points over a season's home games.")


def trend_direction(by_season):
    """Badge text for the trend: the home-road gap of the last season vs the first."""
    if by_season is None or len(by_season) < 2:
        return "one season"
    change = float(by_season.iloc[-1]["home_road_gap"]) - float(by_season.iloc[0]["home_road_gap"])
    return "about the same" if abs(change) < 0.05 else ("lower" if change < 0 else "higher")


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
               home_road_gap, all_ppg, optional ranked)
    visits     ALTITUDE_VISITS result (side, altitude_team, measures)
    league     OVERVIEW_TOTALS row for all teams (home_ppg, ppg_exact, team_ppg)
    regression parse_regression() result or None
    Returns a dict, or None if Colorado or Real Salt Lake has no games in the range:
      headline     one bold sentence chosen by rule (see below)
      bullets      at most three short lines with the numbers
      finding      the full finding sentences (used for the Findings tab)
      status       badge status of the home results at the two altitude teams
      facts        rank, n_teams, away_rank, home_side for the Findings headline
      check        the regression result (a test, not an explanation)
      explanations possible explanations (not tested by these numbers)
      caveat       interval note
    Headline rule: Colorado in the top 3 of the gap ranking and its home PPG not above
    the league home average by LEVEL_MARGIN or more -> "...does not come with stronger home results."; top 3 and
    above -> "...comes with home results above the league average."; otherwise the
    neutral "Colorado's home-road gap is X, rank R of N."
    """
    col_name, rsl_name = "Colorado Rapids", "Real Salt Lake"
    teams = gaps.set_index("team_name")
    if col_name not in teams.index or rsl_name not in teams.index or visits.empty:
        return None
    col = teams.loc[col_name]
    # ranks count only the ranked teams (enough home games, see TEAM_GAPS)
    n_teams = int(teams["ranked"].sum()) if "ranked" in teams else len(teams)
    ref = float(league["ppg_exact"])
    finding, bullets = [], []

    rank = None if pd_isna(col["gap_rank"]) else int(col["gap_rank"])
    gap = num(col["home_road_gap"])
    rank_text = f"rank {rank} of {n_teams}" if rank else "not ranked, few home games"
    if rank == 1:
        finding.append(f"Colorado has the largest home-road gap ({gap}, rank 1 of {n_teams}).")
    else:
        finding.append(f"Colorado's home-road gap is {gap} ({rank_text}).")
    # within LEVEL_MARGIN of the league average counts as "about equal to"
    home_diff = float(col["home_ppg"]) - float(league["home_ppg"])
    home_side = ("about equal to" if abs(home_diff) < LEVEL_MARGIN else
                 "below" if home_diff < 0 else "above")
    away_rank = None if pd_isna(col["away_rank"]) else int(col["away_rank"])
    away_text = ("the lowest of all teams" if away_rank == n_teams
                 else f"rank {away_rank} of {n_teams}" if away_rank else "not ranked")
    finding.append(f"Its home PPG ({col['home_ppg']:.2f}) is {home_side} the league home average "
                   f"({league['home_ppg']:.2f}), and its away PPG ({col['away_ppg']:.2f}) is "
                   f"{away_text}.")
    bullets.append(f"Colorado: home-road gap {gap} ({rank_text}); home PPG "
                   f"{col['home_ppg']:.2f}, {home_side} the league home average "
                   f"({league['home_ppg']:.2f}); away PPG {col['away_ppg']:.2f}, {away_text}.")

    if rank and rank <= 3:
        headline = ("Colorado's large home-road gap does not come with stronger home results."
                    if home_side != "above" else
                    "Colorado's large home-road gap comes with home results above the league "
                    "average.")
    else:
        headline = f"Colorado's home-road gap is {gap}, {rank_text}."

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
        bullets.append("Against visitors from low altitude, home results at "
                       + " and ".join(f"{n} ({float(r['home_ppg']):.2f})" for n, r in at)
                       + f" are not clearly different from the average ({ref:.2f}; {g_text}).")
    elif at:
        parts = [f"at {n} {_ppg_games(r)} ({_status_words(*s)})" for (n, r), s in zip(at, states)]
        finding.append("Home results against visitors from low altitude: " + "; ".join(parts) + ".")
        bullets.append("Against visitors from low altitude: " + "; ".join(parts) + ".")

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
        sentence = (f"Sea-level teams hosting Colorado or Real Salt Lake {verb} "
                    f"({ppg:.2f} in {_games(games)})")
        finding.append(sentence + ".")
        bullet = sentence
        per = {t: row("sea-level host", t) for t in (col_name, rsl_name)}
        per_state = {t: status(r, ref)[0] for t, r in per.items() if r is not None}
        if st_all in ("above", "below") and len(per_state) == 2 \
                and sorted(per_state.values()).count(st_all) == 1:
            main = next(t for t, s in per_state.items() if s == st_all)
            other = next(t for t in per_state if t != main)
            short = {col_name: "Colorado", rsl_name: "Real Salt Lake"}
            other_text = (f"against {short[other]} {float(per[other]['home_ppg']):.2f}, "
                          f"{_status_words(*status(per[other], ref))}")
            finding.append(f"This comes mainly from games against {short[main]} "
                           f"({_ppg_games(per[main])}; {other_text}).")
            bullet += (f", mainly against {short[main]} ({_ppg_games(per[main])}; "
                       f"{other_text})")
        elif len(per_state) == 2:
            bullet += ("; against Colorado " + "{:.2f}".format(float(per[col_name]["home_ppg"]))
                       + ", against Real Salt Lake "
                       + "{:.2f}".format(float(per[rsl_name]["home_ppg"])))
        bullets.append(bullet + ".")

    diff = float(col["all_ppg"]) - float(league["team_ppg"])
    level = ("about equal to" if abs(diff) < LEVEL_MARGIN else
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
            f"home points are {signed(down[0])} per 1,000 m the visitor "
            f"comes down (95% interval {num(down[1])} to {num(down[2])}"
            + (f"; outdoor games {signed(down_b[0])}" if down_b else "") + "), while playing at "
            f"altitude shows no clear association ({signed(up[0])}, {num(up[1])} to "
            f"{num(up[2])}). Both terms only vary in games with Colorado or Real Salt Lake, so "
            "they cannot separate altitude from other traits of these two teams.")

    sizes = [int(r["games"]) for _, r in at]
    cis = [float(r["ppg_ci95"]) for _, r in at]
    caveat = []
    if sizes:
        caveat.append(f"The groups at Colorado and Real Salt Lake have about "
                      f"{round(sum(sizes) / len(sizes)):,} games each, so their intervals are "
                      f"wide (about ±{max(cis):.2f}).")
    return {"headline": headline, "bullets": bullets[:3], "finding": finding,
            "status": _status_of(states),
            "facts": {"rank": rank, "n_teams": n_teams, "away_rank": away_rank,
                      "home_side": home_side, "gap": gap},
            "check": check, "explanations": explanations, "caveat": caveat}


def pd_isna(value):
    return value is None or value != value


def altitude_markdown(card):
    """Card body: bold headline, then the bullets."""
    return f"**{card['headline']}**\n\n" + "\n".join(f"- {b}" for b in card["bullets"])


def altitude_detail_markdown(card):
    """Text of the 'More detail' expander: regression check, labelled possible
    explanations, interval caveat in grey."""
    text = ""
    if card.get("check"):
        text += ("**Check with team strength controlled** (all seasons, "
                 "analysis_regression.py): " + " ".join(card["check"]) + "\n\n")
    text += "**Possible explanations** (not tested by these numbers):\n"
    text += "".join(f"\n- {e}" for e in card["explanations"])
    if card["caveat"]:
        text += "\n\n:gray[" + " ".join(card["caveat"]) + "]"
    return text


# ------------------------------------------------------------------ map and findings
def enough_games(games):
    """Boolean Series: at least MIN_GAMES games; if no row reaches MIN_GAMES (a
    one-season selection, where every team has about 17 home games), at least half the
    games of the row with the most. Same rule as the gap ranking (TEAM_GAPS.ranked)."""
    games = games.astype(int)
    if games.empty:
        return games >= 0
    top = int(games.max())
    return games >= (MIN_GAMES if top >= MIN_GAMES else top / 2)


def map_sentences(stadiums, n=3):
    """Map card: the stadium-team points with the largest and the smallest home-road
    gap (at least MIN_GAMES games, see enough_games), then a pointer to the Travel tab.
    stadiums: MAP_STADIUMS result (stadium, home_team, games, gap)."""
    if stadiums is None or stadiums.empty:
        return None
    ok = stadiums[enough_games(stadiums["games"]) & stadiums["gap"].notna()]
    ok = ok.sort_values(["gap", "games"], ascending=[False, False])
    if len(ok) < 2:
        return [TOO_FEW, "Travel distance itself is compared in the Travel tab."]
    k = min(n, len(ok) // 2)

    def item(r):
        return f"{r['stadium']} ({r['home_team']}) {num(r['gap'])}"
    lines = [f"Largest home-road gap at a stadium: " + "; ".join(item(r) for _, r in
                                                                ok.head(k).iterrows()) + ".",
             f"Smallest: " + "; ".join(item(r) for _, r in ok.tail(k).iloc[::-1].iterrows()) + "."]
    left_out = len(stadiums) - len(ok)
    if left_out:
        lines.append(f"{left_out} stadium{'s' if left_out > 1 else ''} with too few games "
                     f"{'are' if left_out > 1 else 'is'} grey and not compared.")
    return lines + ["Travel distance itself is compared in the Travel tab."]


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


def rain_status(rain, reference):
    """Badge status of the heaviest rain band (label starting '3:')."""
    hit = rain[rain["band"].astype(str).str.startswith("3:")]
    if hit.empty:
        return "few"
    return _status_of([status(hit.iloc[0], reference)])


# ------------------------------------------------------------------ findings headline
def _join(items):
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


# How a group appears in the headline sentence: "home results {label} are ..."
def _rain_label(g):
    kind, _, rest = g.partition(" (")
    rest = rest.rstrip(")")
    return {"dry": "in dry weather", "light": f"in light rain ({rest})",
            "rain": f"in rain of {rest}"}.get(kind, f"in {g}")


HEADLINE_LABELS = {
    "Travel distance": lambda g: f"against visitors who travelled {g}",
    "Time zones": lambda g: "against visitors from the same time zone" if g == "same time zone"
    else f"against visitors who crossed {g}",
    "Temperature": lambda g: f"at a kickoff temperature of {g}",
    "Rain": _rain_label,
    "Wind": lambda g: f"in wind of {g}",
}


def findings_headline(by_season, conditions, card, regression=None, all_seasons=True):
    """Two or three sentences that answer the research question, from the same rules
    as the finding cards.

    by_season  OVERVIEW_BY_SEASON result (all teams)
    conditions list of (topic, measure, df, label_col, reference); topic is the name in
               the sentence ('Travel distance', 'time zones', 'weather'), several rows
               may share a topic (temperature, rain and wind -> 'weather'); measure is a
               key of HEADLINE_LABELS
    card       altitude_card() result or None
    regression parse_regression() result or None: adds regression_weather_clause()
               after the conditions, so the headline does not contradict the regression
               chart below it
    all_seasons False when the selection is not 2017-2025 (the regression is fixed for
               all seasons, which the clause then says)
    """
    lines = []
    if by_season is not None and not by_season.empty:
        first, last = by_season.iloc[0], by_season.iloc[-1]
        f_s, l_s = int(first["season"]), int(last["season"])
        g1, g2 = num(first["home_road_gap"]), num(last["home_road_gap"])
        direction = trend_direction(by_season)
        wins = "home_win_pct" in by_season.columns
        w1 = pct(first["home_win_pct"]) if wins else None
        w2 = pct(last["home_win_pct"]) if wins else None
        win_text = (f"; home teams won {w1} of their games in {f_s} and {w2} in {l_s}"
                    if wins else "")
        if len(by_season) == 1:
            lines.append(f"In {f_s}, the home-road gap was {g1}"
                         + (f" and home teams won {w1} of their games." if wins else "."))
        elif direction == "about the same":
            lines.append(f"The home-road gap stayed about the same: {g1} in {f_s} and {g2} "
                         f"in {l_s}{win_text}.")
        else:
            verb = "fell" if direction == "lower" else "rose"
            lines.append(f"Home advantage {verb} from a home-road gap of {g1} in {f_s} to {g2} "
                         f"in {l_s}{win_text}.")

    topics, order = {}, []
    for topic, measure, df, col, ref in conditions:
        if topic not in topics:
            topics[topic] = {"clear": [], "just": [], "compared": False}
            order.append(topic)
        if df is None or df.empty or ref is None:
            continue
        big = df[df["games"] >= MIN_GAMES]
        if len(big) < 2:
            continue
        topics[topic]["compared"] = True
        for _, r in big.iterrows():
            st, margin = status(r, ref)
            if st in ("above", "below"):
                label = HEADLINE_LABELS[measure](band_label(r[col]))
                key = "just" if margin < JUST_MARGIN else "clear"
                topics[topic][key].append((label, st))
    quiet = [t for t in order if topics[t]["compared"] and not topics[t]["clear"]]
    loud = [t for t in order if topics[t]["clear"]]
    clauses = []
    if quiet:
        names = _join([t if i == 0 else t[0].lower() + t[1:] for i, t in enumerate(quiet)])
        clauses.append(f"{names} {'shows' if len(quiet) == 1 else 'show'} no clear association "
                       "with home results")
    just = [(label, st) for t in order for label, st in topics[t]["just"]]
    clauses += [f"home results {label} are only just {'above' if st == 'above' else 'below'} "
                "the average" for label, st in just]
    if clauses:
        text = "; ".join(clauses)
        lines.append(text[0].upper() + text[1:] + ".")
    if loud:
        parts = [f"home results {label} are {'higher' if st == 'above' else 'lower'} than "
                 "average" for t in loud for label, st in topics[t]["clear"]]
        text = "; ".join(parts)
        lines.append(text[0].upper() + text[1:] + ".")

    clause = regression_weather_clause(regression, all_seasons) if regression else None
    if clause:
        lines.append(clause)

    if card:
        f = card["facts"]
        if f["away_rank"] and f["away_rank"] >= f["n_teams"] - 2 and f["home_side"] != "above":
            lines.append("For altitude, Colorado stands out through weak away results rather "
                         "than stronger home results.")
        else:
            lines.append(card["headline"])
    return lines


# ------------------------------------------------------------------ regression chart
# Condition variables of the regression report, in chart order, with a plain label
# (unit included) and a short form for the sentence. home_strength, away_strength and
# the season dummies are left out (different units).
REGRESSION_LABELS = {
    "travel_1000km": ("Away travel (per 1,000 km)", "away travel", "per 1,000 km"),
    "time_zones_crossed": ("Time zones crossed (per zone)", "time zones crossed", "per zone"),
    "eastward": ("Eastward trip (vs westward or none)", "an eastward trip", None),
    "altitude_up_km": ("Visitor went up to altitude (per 1,000 m)",
                       "visitor went up to altitude", "per 1,000 m"),
    "altitude_down_km": ("Visitor came down from altitude (per 1,000 m)",
                         "visitor came down from altitude", "per 1,000 m"),
    "cold_below_10c": ("Cold: below 10 °C (vs other outdoor games)", "cold below 10 °C", None),
    "hot_30c_plus": ("Heat: 30 °C and above (vs other outdoor games)", "heat of 30 °C and above",
                     None),
    "rain_1mm_plus": ("Rain: 1 mm/h and more (vs other outdoor games)",
                      "rain of 1 mm/h and more", None),
    "wind_25kmh_plus": ("Wind: 25 km/h and above (vs other outdoor games)",
                        "wind of 25 km/h and above", None),
}
# Why the regression and the group comparisons on the other tabs can differ
REGRESSION_VS_GROUPS = ("The group comparisons above and in the other tabs do not hold team "
                        "strength equal, which is why the two can differ.")
REGRESSION_MODELS = {"A1": "Home points, all games",
                     "B1": "Home points, outdoor games with weather"}


def regression_rows(regression, model):
    """One row per condition variable of a model (in REGRESSION_LABELS order):
    variable, label, coef, low, high, p, clear (95% interval excludes 0)."""
    import pandas as pd
    rows = []
    for var, (label, _, _) in REGRESSION_LABELS.items():
        if var in regression.get(model, {}):
            coef, low, high, p = regression[model][var]
            rows.append({"variable": var, "label": label, "coef": coef, "low": low,
                         "high": high, "p": p, "clear": low > 0 or high < 0})
    return pd.DataFrame(rows, columns=["variable", "label", "coef", "low", "high", "p", "clear"])


def regression_sentence(regression, model):
    """Sentence above the coefficient chart: which conditions have an interval that
    excludes 0, and how much the model as a whole explains (R-squared)."""
    rows = regression_rows(regression, model)
    if rows.empty:
        return None
    clear = rows[rows["clear"]]
    n_clear, n_all = len(clear), len(rows)
    if n_clear:
        items = []
        for _, r in clear.iterrows():
            _, short, unit = REGRESSION_LABELS[r["variable"]]
            items.append(f"{short} ({signed(r['coef'])} home points"
                         + (f" {unit}" if unit else " per game") + ")")
        text = (f"With team strength and season held equal, {n_clear} of {n_all} conditions "
                f"{'has' if n_clear == 1 else 'have'} a 95% interval that excludes 0: "
                + _join(items) + ".")
    else:
        text = (f"With team strength and season held equal, none of the {n_all} conditions "
                "has a 95% interval that excludes 0.")
    r2 = regression[model]["r2"]
    text += (f" The model as a whole (conditions, team strength and season) explains about "
             f"{r2 * 100:.0f}% of the variation in home points (R-squared {r2:.3f}, "
             f"{regression[model]['n']:,} games).")
    return text


# Weather terms of the outdoor model (B1) and how the headline names them
REGRESSION_WEATHER = {"cold_below_10c": "cold kickoffs below 10 °C",
                      "hot_30c_plus": "hot kickoffs of 30 °C and above",
                      "rain_1mm_plus": "rain of 1 mm/h and more",
                      "wind_25kmh_plus": "wind of 25 km/h and above"}
SLIGHT = 0.5   # coefficients below this (home points per game) are "slightly"


def regression_weather_clause(regression, all_seasons=True, model="B1"):
    """Sentence for the Findings headline when weather terms of the outdoor model have a
    95% interval that excludes 0, or None. The group comparisons do not hold team strength
    equal, so they can say 'no clear association' while the regression finds one; this
    sentence names those terms and says that some may be chance (many terms tested)."""
    rows = regression_rows(regression, model)
    if rows.empty:
        return None
    clear = rows[rows["clear"] & rows["variable"].isin(REGRESSION_WEATHER)]
    if clear.empty:
        return None
    parts = []
    for sign, word in ((1, "more"), (-1, "fewer")):
        hit = clear[(clear["coef"] > 0) == (sign > 0)]
        if hit.empty:
            continue
        names = _join([REGRESSION_WEATHER[v] for v in hit["variable"]])
        slight = "slightly " if hit["coef"].abs().max() < SLIGHT else ""
        verb = "goes" if len(hit) == 1 else "go"
        parts.append((names, verb, f"{slight}{word}"))
    if len(parts) == 1:
        names, verb, how = parts[0]
        body = f"{names} {verb} with {how} home points"
    else:
        (n1, v1, h1), (n2, _, h2) = parts
        body = f"{n1} {v1} with {h1} home points and {n2} with {h2}"
    scope = "outdoor games" if all_seasons else "outdoor games, all seasons 2017–2025"
    chance = "one of these" if len(clear) > 1 else "this"
    return (f"With team strength held equal, {body} ({scope}), but with {len(rows)} "
            f"conditions tested {chance} may be chance.")


def season_list(seasons):
    """'2017, 2019' or '2017–2019, 2022' (runs of three or more seasons as a range)."""
    seasons = sorted({int(s) for s in seasons})
    out, i = [], 0
    while i < len(seasons):
        j = i
        while j + 1 < len(seasons) and seasons[j + 1] == seasons[j] + 1:
            j += 1
        if j - i >= 2:
            out.append(f"{seasons[i]}–{seasons[j]}")
        else:
            out += [str(x) for x in seasons[i:j + 1]]
        i = j + 1
    return ", ".join(out)
