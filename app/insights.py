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
