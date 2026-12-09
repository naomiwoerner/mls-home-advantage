"""
style.py - Colors, chart theme and shared chart/table helpers for the app.

One palette, each color with one meaning only:
    ACCENT / HOME  deep green   home team, the app's accent (sliders, tabs)
    AWAY           warm coral   away team
    NEUTRAL        mid grey     comparison groups, groups with few games
    REFERENCE      dark grey    reference line (dashed) and chart text
    HIGHLIGHT      amber        selected team / Colorado and Real Salt Lake
The same values are set in .streamlit/config.toml for the Streamlit widgets.
Contrast on BACKGROUND: TEXT 14.7:1, ACCENT 5.9:1, REFERENCE 7.9:1 (all fine
for text). AWAY, NEUTRAL and HIGHLIGHT are 2.3-3.1:1, so they are used for
marks only, never for text.
"""
import math

import altair as alt
import pandas as pd
import streamlit as st

from insights import (BADGES, MIN_GAMES, band_label, card_markdown, enough_games, num,
                      season_list)

ACCENT = HOME = "#1F6F4A"
AWAY = "#D9734E"
NEUTRAL = "#8A9099"
REFERENCE = "#4A4F57"
HIGHLIGHT = "#D99A00"
TEXT = "#22252A"
BACKGROUND = "#FAFAF7"
BACKGROUND_2 = "#F0F1EC"
GRID = "#E2E4DE"
BANNER_BG = "#E6F0EA"   # light accent tint behind the host-team banner (text 13:1)

# Away-team travel direction: shape, never the home/away colors.
DIRECTIONS = ["eastward", "westward", "none"]
DIRECTION_SHAPES = alt.Scale(domain=DIRECTIONS, range=["circle", "triangle-up", "square"])

FONT = "'Source Sans', 'Source Sans Pro', -apple-system, 'Segoe UI', sans-serif"  # Streamlit's font"
ROW_HEIGHT = 40          # px per group row in dot-interval charts
CHART_HEIGHT = 330       # px for line charts

HOW_TO_READ = ("Each dot is the home team's points per game for one group, and the line "
               "through it is an approximate 95% interval. The dashed line is the average of all "
               "shown games. Groups whose line crosses the dashed line are not clearly different "
               f"from it. Hollow grey dots have fewer than {MIN_GAMES} games and are not "
               "compared. With many groups compared, one may stand out by chance.")


def chart_heading(title, how=None, subtitle=None):
    """Chart title as a Streamlit heading, with a small "How to read" popover right
    next to it (how: markdown text). The Altair chart below is drawn without a title."""
    left, right = st.columns([5, 1], vertical_alignment="bottom")
    left.markdown(f"**{title}**" + (f"  \n:gray[{subtitle}]" if subtitle else ""))
    if how:
        with right.popover("ⓘ How to read"):
            st.markdown(how)


def badge(status):
    """Small status badge (st.badge) for a finding; status is a key of BADGES or a
    (text, colour) pair."""
    text, color = BADGES[status] if isinstance(status, str) else status
    st.badge(text, color=color)


def selection_banner(text, filtered, on_reset=None):
    """All teams: one slim grey pill under the subtitle. One host team: a bordered
    banner with a light accent background and a "Show all teams" button."""
    if not filtered:
        st.badge(text, color="gray")
        return
    st.html(f"<style>.st-key-selection_banner {{background: {BANNER_BG}; "
            f"border-color: {ACCENT} !important;}}</style>")
    with st.container(border=True, key="selection_banner"):
        left, right = st.columns([5, 1], vertical_alignment="center")
        left.markdown(f"**{text}**")
        right.button("Show all teams", on_click=on_reset, key="banner_reset", width="stretch")


def _titled(chart, title, **props):
    """Set the Altair title only if one is given (the app draws headings itself)."""
    if title:
        props["title"] = title
    return chart.properties(**props)


@alt.theme.register("mls_home_advantage", enable=True)
def _theme():
    label = {"labelFont": FONT, "labelFontSize": 12, "labelColor": REFERENCE,
             "titleFont": FONT, "titleFontSize": 12, "titleColor": REFERENCE,
             "titleFontWeight": "normal"}
    return alt.theme.ThemeConfig({"config": {
        "background": "transparent",
        "font": FONT,
        "view": {"stroke": None},
        "title": {"font": FONT, "fontSize": 15, "fontWeight": 600, "color": TEXT,
                  "anchor": "start", "subtitleFont": FONT, "subtitleFontSize": 12,
                  "subtitleColor": REFERENCE, "offset": 14},
        "axis": {**label, "gridColor": GRID, "domain": False, "tickColor": GRID,
                 "titlePadding": 10, "labelPadding": 6},
        "axisY": {"titleAngle": -90},
        "legend": {**label, "orient": "top", "symbolSize": 110},
        "text": {"font": FONT, "fontSize": 12, "color": REFERENCE},
    }})


def show_chart(chart, **kwargs):
    """st.altair_chart with the app theme (not Streamlit's, which would override it)."""
    return st.altair_chart(chart, width="stretch", theme=None, **kwargs)


# ------------------------------------------------------------------ dot-and-interval chart
def x_domain(data, reference):
    """Home PPG axis zoomed to the data: lowest to highest interval end of the groups
    with at least MIN_GAMES games (all groups if none qualify), padded by 0.1, always
    including the reference and every dot. Kept within 0-3 points."""
    big = data[~data["few"]]
    if big.empty:
        big = data
    lo = min(big["low"].min(), data["home_ppg"].min(), reference) - 0.1
    hi = max(big["high"].max(), data["home_ppg"].max(), reference) + 0.1
    return max(0.0, float(lo)), min(3.0, float(hi))


def dot_interval_chart(df, group_col, title=None, reference=None, y_title=None, shape_col=None,
                       labels=None, reference_label="Average", dot_color=ACCENT):
    """Home PPG per group as a dot with its approximate 95% interval.

    df         query result: one row per group (games, home_ppg, ppg_ci95, the win/draw/
               loss % and goal_diff), already in band order
    group_col  column with the group names ('1: <500 km' style labels are shortened)
    reference  home PPG of all shown games: dashed line, labelled with its value
    shape_col  optional column (travel_direction) shown by marker shape
    labels     optional Series with the y-axis labels (default: band_label(group_col))
    """
    data = df.copy().reset_index(drop=True)
    data["group"] = labels.values if labels is not None else data[group_col].map(band_label)
    data["low"] = data["home_ppg"] - data["ppg_ci95"]
    data["high"] = data["home_ppg"] + data["ppg_ci95"]
    data["few"] = data["games"] < MIN_GAMES
    data["n_label"] = data.apply(lambda r: f"{int(r['games']):,} games"
                                 + (" · few games" if r["few"] else ""), axis=1)
    lo, hi = x_domain(data, reference)
    data["low_c"] = data["low"].clip(lo, hi)
    data["high_c"] = data["high"].clip(lo, hi)
    order = list(data["group"])

    y = alt.Y("group:N", sort=order, title=y_title,
              axis=alt.Axis(labelLimit=260, grid=False, ticks=False))
    scale = alt.Scale(domain=[lo, hi], nice=False, zero=False)
    axis = alt.Axis(format=".1f", tickCount=6)
    x = alt.X("home_ppg:Q", title="Home points per game", scale=scale, axis=axis)
    tooltip = [alt.Tooltip("group:N", title="Group"),
               alt.Tooltip("games:Q", title="Games", format=","),
               alt.Tooltip("home_win_pct:Q", title="Home win %", format=".1f"),
               alt.Tooltip("draw_pct:Q", title="Draw %", format=".1f"),
               alt.Tooltip("away_win_pct:Q", title="Away win %", format=".1f"),
               alt.Tooltip("home_ppg:Q", title="Home PPG", format=".2f"),
               alt.Tooltip("low:Q", title="Interval from", format=".2f"),
               alt.Tooltip("high:Q", title="Interval to", format=".2f"),
               alt.Tooltip("goal_diff:Q", title="Goal diff.", format="+.2f")]
    shape = {}
    if shape_col:
        shape = {"shape": alt.Shape(f"{shape_col}:N", scale=DIRECTION_SHAPES,
                                    legend=alt.Legend(title="Away team travelled", labelExpr=
                                        "datum.label == 'none' ? 'same zone' : datum.label"))}
    base = alt.Chart(data).encode(y=y)
    rules = base.mark_rule(strokeWidth=2.5).encode(
        x=alt.X("low_c:Q", title="Home points per game", scale=scale, axis=axis),
        x2="high_c:Q",
        color=alt.condition("datum.few", alt.value(NEUTRAL), alt.value(dot_color)),
        tooltip=tooltip)
    dots = base.transform_filter("!datum.few").mark_point(
        filled=True, size=150, color=dot_color, opacity=1).encode(x=x, tooltip=tooltip, **shape)
    hollow = base.transform_filter("datum.few").mark_point(
        filled=False, fill=BACKGROUND, size=130, strokeWidth=2, color=NEUTRAL, opacity=1
    ).encode(x=x, tooltip=tooltip, **shape)
    counts = base.mark_text(align="left", dx=12).encode(
        x=alt.datum(hi), text="n_label:N")

    ref = pd.DataFrame({"home_ppg": [reference],
                        "label": [f"{reference_label} {reference:.2f}"]})
    ref_rule = alt.Chart(ref).mark_rule(color=REFERENCE, strokeDash=[5, 4],
                                        strokeWidth=1.5).encode(x="home_ppg:Q")
    ref_text = alt.Chart(ref).mark_text(align="center", baseline="bottom", dy=-6,
                                        fontWeight=600, color=REFERENCE).encode(
        x="home_ppg:Q", y=alt.value(0), text="label:N")

    return _titled(alt.layer(rules, ref_rule, dots, hollow, counts, ref_text),
                   alt.TitleParams(title, offset=26) if title else None,
                   height=alt.Step(ROW_HEIGHT),   # fixed row height; legend and axes add to it
                   # top: room for the reference label above the plot
                   padding={"left": 5, "top": 5 if title else 26, "right": 160, "bottom": 5})


# ------------------------------------------------------------------ tables
# Display names -> number format. Columns not listed are shown as they are.
COUNT_COLUMNS = {"Games", "Home games", "Away games", "Outdoor games", "Rank", "Time zones",
                 "Zones", "Visitor's zones", "Trips", "Away rank"}


def column_config(table):
    config = {}
    for col in table.columns:
        if col == "Season":
            config[col] = st.column_config.NumberColumn(format="%d")
        elif col in COUNT_COLUMNS or "km" in col or col.endswith((" m", "(m)")):
            config[col] = st.column_config.NumberColumn(format="%,d")
        elif any(k in col for k in ("PPG", "Goal diff", "± 95", "gap", "Gap", "change", "minus",
                                    "Interval")):   # before "%": "± 95%" is a PPG value
            config[col] = st.column_config.NumberColumn(format="%.2f")
        elif col.endswith("%"):
            config[col] = st.column_config.NumberColumn(format="%.1f")
    return config


def show_table(table, config=None, **kwargs):
    """st.dataframe with number formats chosen by column name, no index. config:
    extra column settings (e.g. width, help) that replace the default for a column."""
    st.dataframe(table, hide_index=True, width="stretch",
                 column_config={**column_config(table), **(config or {})}, **kwargs)


GROUP_COLUMNS = {"games": "Games", "home_win_pct": "Home win %", "draw_pct": "Draw %",
                 "away_win_pct": "Away win %", "home_ppg": "Home PPG", "ppg_ci95": "± 95%",
                 "goal_diff": "Goal diff.", "avg_travel_km": "Avg. km"}


def group_table(df, category, name):
    """Readable table of the group measures (unrounded helper columns left out)."""
    table = df.drop(columns=["ppg_exact", "ci_exact"], errors="ignore").copy()
    table[category] = table[category].map(band_label)
    return table.rename(columns={category: name, **GROUP_COLUMNS})


def details(table=None, sql=(), label="Details: table and SQL"):
    """One expander under a chart: the formatted table, then each query with its
    parameters. `sql` is a list of (query, params)."""
    with st.expander(label):
        if table is not None:
            show_table(table)
        for query, params in sql:
            st.code(query.strip(), language="sql")
            st.caption(f"Parameters: {params}")


def answer_card(question, lines, scope):
    """Question heading (###), small grey scope line, bordered card with the answer.
    lines=None (no games in the selection): heading and scope only; the tab then
    shows the "No games match" box instead of a card."""
    st.markdown(f"### {question}")
    st.caption(scope)
    if lines:
        with st.container(border=True):
            st.markdown(card_markdown(lines))


# ------------------------------------------------------------------ season chart
def _band_points(data):
    """Home/away points per season with the crossing points added (linear
    interpolation), so the band can be split exactly where the lines cross."""
    rows = []
    for period, part in data.sort_values("season").groupby("period", sort=False):
        pts = part[["season", "home_ppg", "away_ppg"]].astype(float).values.tolist()
        for i, (x, h, a) in enumerate(pts):
            rows.append({"season": x, "home": h, "away": a, "period": period})
            if i + 1 < len(pts):
                x2, h2, a2 = pts[i + 1]
                d1, d2 = h - a, h2 - a2
                if d1 * d2 < 0:                       # the lines cross between x and x2
                    t = d1 / (d1 - d2)
                    y = h + (h2 - h) * t
                    rows.append({"season": x + (x2 - x) * t, "home": y, "away": y,
                                 "period": period})
    band = pd.DataFrame(rows)
    band["top"] = band[["home", "away"]].max(axis=1)
    return band


def season_y_domain(data):
    """y-axis from 0.5, or lower if a point would be cut off (lowest value - 0.2)."""
    lo = min(0.5, float(data[["home_ppg", "away_ppg"]].min().min()) - 0.2)
    hi = max(2.5, float(data[["home_ppg", "away_ppg"]].max().max()) + 0.2)
    return round(max(0.0, lo), 1), round(hi, 1)


def season_chart(df, title=None, home_label="Home team", away_label="Away team", band=True,
                 height=CHART_HEIGHT, gap_label="Home-road gap"):
    """Home and away PPG by season on a numeric year axis. The periods before and
    after 2020-21 are separate line segments (no line from 2019 to 2022), the gap
    between them is a light grey band. The area between home and away is green
    where home is above away and coral where away is above home. The y-axis does
    not start at 0 (see season_y_domain). df: season, home_ppg, away_ppg, games,
    optional home_road_gap."""
    data = df.copy()
    data["period"] = data["season"].map(lambda s: "before" if s < 2020 else "after")
    if "home_road_gap" not in data:
        data["home_road_gap"] = data["home_ppg"] - data["away_ppg"]
    seasons = [int(s) for s in data["season"]]
    lo, hi = min(seasons), max(seasons)
    x_scale = alt.Scale(domain=[lo - 0.4, hi + 0.4], nice=False, zero=False)
    x = alt.X("season:Q", title="Season", scale=x_scale,
              axis=alt.Axis(values=seasons, format="d", labelAngle=0, grid=False))
    y_lo, y_hi = season_y_domain(data)
    y_scale = alt.Scale(domain=[y_lo, y_hi], nice=False, zero=False)
    y_title = "Points per game"
    long = data.melt(id_vars=["season", "period", "games", "home_road_gap"],
                     value_vars=["home_ppg", "away_ppg"], var_name="side", value_name="ppg")
    long["side"] = long["side"].map({"home_ppg": home_label, "away_ppg": away_label})
    color = alt.Color("side:N", title=None, scale=alt.Scale(domain=[home_label, away_label],
                                                            range=[HOME, AWAY]))
    tooltip = [alt.Tooltip("season:Q", title="Season", format="d"),
               alt.Tooltip("side:N", title=""), alt.Tooltip("ppg:Q", title="PPG", format=".2f"),
               alt.Tooltip("home_road_gap:Q", title=gap_label, format=".2f"),
               alt.Tooltip("games:Q", title="Games", format=",")]
    layers = []
    if lo < 2020 < hi:
        gap = pd.DataFrame({"x1": [2019.3], "x2": [2021.7], "season": [2020.5],
                            "label": ["2020–21 not included"]})
        layers.append(alt.Chart(gap).mark_rect(color=GRID, opacity=0.6).encode(
            x=alt.X("x1:Q", scale=x_scale), x2="x2:Q"))
        layers.append(alt.Chart(gap).mark_text(baseline="top", dy=6, fontSize=11,
                                               color=REFERENCE).encode(
            x=alt.X("season:Q", scale=x_scale), y=alt.value(0), text="label:N"))
    if band:
        pts = _band_points(data)
        # green: from away up to the higher line (zero height where away is above home);
        # coral: from home up to the higher line (zero height where home is above away)
        layers.append(alt.Chart(pts).mark_area(color=ACCENT, opacity=0.13).encode(
            x=x, y=alt.Y("away:Q", scale=y_scale, title=y_title), y2="top:Q", detail="period:N"))
        if (pts["away"] > pts["home"] + 1e-9).any():
            layers.append(alt.Chart(pts).mark_area(color=AWAY, opacity=0.22).encode(
                x=x, y=alt.Y("home:Q", scale=y_scale, title=y_title), y2="top:Q",
                detail="period:N"))
    layers.append(alt.Chart(long).mark_line(strokeWidth=2.5).encode(
        x=x, y=alt.Y("ppg:Q", scale=y_scale, title=y_title,
                     axis=alt.Axis(format=".1f", tickCount=6)), color=color,
        detail="period:N"))
    layers.append(alt.Chart(long).mark_point(filled=True, size=70, opacity=1).encode(
        x=x, y="ppg:Q", color=color, tooltip=tooltip))
    return _titled(alt.layer(*layers), title, height=height)


# ------------------------------------------------------------------ home vs away per team
ALTITUDE_TEAMS = ("Colorado Rapids", "Real Salt Lake")


def _ranked(data):
    """Boolean Series: team has enough home games to be ranked (TEAM_GAPS.ranked)."""
    return data["ranked"].astype(bool) if "ranked" in data else pd.Series(True, index=data.index)


def scatter_labels(gaps, selected=None):
    """Teams labelled in the scatter: the two outliers by rule (highest away PPG and
    highest home PPG among ranked teams), Colorado, Real Salt Lake and the selected team."""
    big = gaps[_ranked(gaps)]
    names = set(ALTITUDE_TEAMS)
    if not big.empty:
        names.add(big.loc[big["away_ppg"].idxmax(), "team_name"])
        names.add(big.loc[big["home_ppg"].idxmax(), "team_name"])
    if selected:
        names.add(selected)
    return names


def team_scatter(gaps, selected=None, gap_lines=(0.4, 0.6, 0.8, 1.0)):
    """One dot per team: x away PPG, y home PPG. Light diagonal guides for equal
    home-road gaps, labelled at their right end inside the plot. Colorado and Real
    Salt Lake in the highlight color, others grey; teams with too few home games
    (not ranked) as hollow grey dots; the selected team outlined. Click selection
    'pick' (field team_name)."""
    data = gaps.copy()
    data["few"] = ~_ranked(data)
    data["group"] = data.apply(
        lambda r: "Few games (not ranked)" if r["few"] else
        "Colorado and Real Salt Lake" if r["team_name"] in ALTITUDE_TEAMS else "Other teams",
        axis=1)
    data["note"] = data["few"].map(lambda f: "few games, not ranked" if f else "")
    data["rank_text"] = data["gap_rank"].map(lambda v: "–" if pd.isna(v) else f"{int(v)}")
    labels = scatter_labels(data, selected)
    data["label"] = data["team_name"].where(data["team_name"].isin(labels), "")
    # unranked teams are labelled too, so a far-out hollow dot is not read as a result
    data.loc[data["few"], "label"] = data.loc[data["few"], "team_name"] + " (few games)"
    x_lo, x_hi = float(data["away_ppg"].min()) - 0.1, float(data["away_ppg"].max()) + 0.1
    y_lo, y_hi = float(data["home_ppg"].min()) - 0.1, float(data["home_ppg"].max()) + 0.12
    xs = alt.Scale(domain=[x_lo, x_hi], nice=False, zero=False)
    ys = alt.Scale(domain=[y_lo, y_hi], nice=False, zero=False)

    # Boxes (in data units) taken by dots and team labels, so the guide labels can be
    # placed where they do not overlap them. Chart about 750 x 330 px.
    px_x, px_y = (x_hi - x_lo) / 750, (y_hi - y_lo) / 330
    taken = [(r["away_ppg"] - 8 * px_x, r["home_ppg"] - 8 * px_y,
              r["away_ppg"] + (9 + 6.5 * len(r["label"])) * px_x if r["label"] else
              r["away_ppg"] + 8 * px_x, r["home_ppg"] + 8 * px_y) for _, r in data.iterrows()]

    def free(x, y):
        # label box: right-aligned at x, from 6 px below y, about 45 x 13 px
        box = (x - 47 * px_x, y - 20 * px_y, x - 2 * px_x, y - 6 * px_y)
        return all(box[2] < t[0] or box[0] > t[2] or box[3] < t[1] or box[1] > t[3]
                   for t in taken) and box[1] > y_lo

    guides, guide_labels = [], []
    for g in gap_lines:
        # segment of y = x + g inside the plot area
        a, b = max(x_lo, y_lo - g), min(x_hi, y_hi - g)
        if a >= b:
            continue
        guides += [{"g": g, "away_ppg": a, "home_ppg": a + g},
                   {"g": g, "away_ppg": b, "home_ppg": b + g}]
        # label at the right end of the line, inside the plot; moved down the line
        # until it does not overlap a dot or a team label
        start = min(b, x_hi - 0.03)
        steps = [start - i * (start - a) / 40 for i in range(36)]
        spot = next((x for x in steps if free(x, x + g)), None)
        if spot is not None:
            guide_labels.append({"g": g, "away_ppg": spot, "home_ppg": spot + g,
                                 "label": f"gap {g:.1f}"})
    layers = []
    if guides:
        layers.append(alt.Chart(pd.DataFrame(guides)).mark_line(
            color=GRID, strokeWidth=1.5, strokeDash=[4, 3]).encode(
            x=alt.X("away_ppg:Q", scale=xs, title="Away points per game",
                    axis=alt.Axis(format=".1f", tickCount=8)),
            y=alt.Y("home_ppg:Q", scale=ys, title="Home points per game",
                    axis=alt.Axis(format=".1f", tickCount=6)), detail="g:N"))
        layers.append(alt.Chart(pd.DataFrame(guide_labels)).mark_text(
            align="right", baseline="top", dx=-2, dy=6, fontSize=11, color=NEUTRAL).encode(
            x="away_ppg:Q", y="home_ppg:Q", text="label:N"))
    pick = alt.selection_point(name="pick", fields=["team_name"], on="click")
    tooltip = [alt.Tooltip("team_name:N", title="Team"),
               alt.Tooltip("games:Q", title="Games", format=","),
               alt.Tooltip("home_games:Q", title="Home games", format=","),
               alt.Tooltip("home_ppg:Q", title="Home PPG", format=".2f"),
               alt.Tooltip("away_ppg:Q", title="Away PPG", format=".2f"),
               alt.Tooltip("home_road_gap:Q", title="Gap", format=".2f"),
               alt.Tooltip("rank_text:N", title="Gap rank"),
               alt.Tooltip("note:N", title="")]
    # fill and stroke on the same field share one legend, so the "few games" symbol is
    # hollow there too (background fill, grey outline)
    domain = ["Colorado and Real Salt Lake", "Other teams", "Few games (not ranked)"]
    legend = alt.Legend(symbolStrokeWidth=2, symbolOpacity=1)
    fill = alt.Fill("group:N", title=None, legend=legend, scale=alt.Scale(
        domain=domain, range=[HIGHLIGHT, NEUTRAL, BACKGROUND]))
    stroke = alt.Stroke("group:N", title=None, legend=legend, scale=alt.Scale(
        domain=domain, range=[HIGHLIGHT, NEUTRAL, NEUTRAL]))
    enc = dict(x=alt.X("away_ppg:Q", scale=xs, title="Away points per game"),
               y=alt.Y("home_ppg:Q", scale=ys, title="Home points per game"),
               fill=fill, stroke=stroke, tooltip=tooltip)
    filled = alt.Chart(data).transform_filter("!datum.few").mark_point(
        filled=True, size=130, opacity=0.95, strokeWidth=1).encode(**enc)
    hollow = alt.Chart(data).transform_filter("datum.few").mark_point(
        filled=True, size=120, strokeWidth=2, opacity=1).encode(**enc)
    layers += [filled.add_params(pick), hollow]
    if selected is not None and selected in set(data["team_name"]):
        layers.append(alt.Chart(data[data["team_name"] == selected]).mark_point(
            filled=False, size=420, strokeWidth=2.5, color=TEXT).encode(
            x="away_ppg:Q", y="home_ppg:Q"))
    layers.append(alt.Chart(data[data["label"] != ""]).mark_text(
        align="left", dx=9, fontSize=12, color=TEXT).encode(
        x="away_ppg:Q", y="home_ppg:Q", text="label:N"))
    return alt.layer(*layers).properties(height=420)


def gap_ranking(gaps, selected=None):
    """Home-road gap per ranked team, largest first, with value labels. Teams with too
    few home games (not ranked) are listed at the bottom with their value as text
    only ("few games"), outside the axis range."""
    data = gaps.copy()
    data["few"] = ~_ranked(data)
    data["group"] = data["team_name"].map(
        lambda t: "Colorado and Real Salt Lake" if t in ALTITUDE_TEAMS else "Other teams")
    data["value"] = data.apply(lambda r: num_text(r["home_road_gap"])
                               + (" · few games, not ranked" if r["few"] else ""), axis=1)
    big = data[~data["few"]]
    lo = min(0.0, float(big["home_road_gap"].min())) if not big.empty else 0.0
    hi = float(big["home_road_gap"].max()) if not big.empty else 1.0
    # rounded to tenths so the ticks fall on 0.1 steps
    domain = [math.floor((lo - (0.05 if lo < 0 else 0.0)) * 10) / 10,
              math.ceil((hi + 0.05) * 10) / 10]
    order = list(data["team_name"])
    y = alt.Y("team_name:N", sort=order, title=None,
              axis=alt.Axis(labelOverlap=False, labelLimit=220, ticks=False))
    x = alt.X("home_road_gap:Q", title="Home PPG − away PPG",
              scale=alt.Scale(domain=domain, nice=False))
    tooltip = [alt.Tooltip("gap_rank:Q", title="Rank"), alt.Tooltip("team_name:N", title="Team"),
               alt.Tooltip("home_games:Q", title="Home games", format=","),
               alt.Tooltip("home_ppg:Q", title="Home PPG", format=".2f"),
               alt.Tooltip("away_ppg:Q", title="Away PPG", format=".2f"),
               alt.Tooltip("home_road_gap:Q", title="Gap", format=".2f")]
    ranked = alt.Chart(data).transform_filter("!datum.few")
    bars = ranked.mark_bar(cornerRadiusTopRight=2, cornerRadiusBottomRight=2).encode(
        y=y, x=x,
        color=alt.Color("group:N", title=None,
                        scale=alt.Scale(domain=["Colorado and Real Salt Lake", "Other teams"],
                                        range=[HIGHLIGHT, NEUTRAL])),
        stroke=alt.condition(alt.datum.team_name == (selected or ""), alt.value(TEXT),
                             alt.value(None)),
        strokeWidth=alt.value(2), tooltip=tooltip)
    # value labels outside the bar end: right of positive bars, left of negative ones
    pos = ranked.transform_filter("datum.home_road_gap >= 0").mark_text(
        fontSize=11, align="left", dx=4).encode(y=y, x=x, text="value:N")
    neg = ranked.transform_filter("datum.home_road_gap < 0").mark_text(
        fontSize=11, align="right", dx=-4).encode(y=y, x=x, text="value:N")
    # unranked teams: no bar, the value as grey text from the zero line
    few = alt.Chart(data).transform_filter("datum.few").mark_text(
        fontSize=11, align="left", dx=4, color=NEUTRAL, fontStyle="italic").encode(
        y=y, x=alt.datum(0), text="value:N", tooltip=tooltip)
    return alt.layer(bars, pos, neg, few).properties(height=alt.Step(22))


def num_text(value):
    """Gap value as chart text with a real minus sign."""
    return format(float(value), ".2f").replace("-", "−")


def home_away_dumbbell(rows, title=None):
    """Home and away PPG for a few rows (teams, league average), joined by a line;
    the gap as a label at the right. rows: name, home_ppg, away_ppg, games, gap (the
    gap from the query, not recomputed from the rounded PPG values)."""
    data = rows.copy()
    data["gap_label"] = data["gap"].map(lambda v: f"gap {v:.2f}")
    order = list(data["name"])
    long = data.melt(id_vars=["name", "games", "gap"], value_vars=["home_ppg", "away_ppg"],
                     var_name="side", value_name="ppg")
    long["side"] = long["side"].map({"home_ppg": "Home", "away_ppg": "Away"})
    x_hi = max(2.5, float(data["home_ppg"].max()) + 0.1)
    xs = alt.Scale(domain=[0, x_hi], nice=False)
    y = alt.Y("name:N", sort=order, title=None, axis=alt.Axis(labelLimit=220, ticks=False))
    rule = alt.Chart(data).mark_rule(color=NEUTRAL, strokeWidth=2).encode(
        y=y, x=alt.X("away_ppg:Q", scale=xs, title="Points per game",
                     axis=alt.Axis(format=".1f", tickCount=6)), x2="home_ppg:Q")
    dots = alt.Chart(long).mark_point(filled=True, size=150, opacity=1).encode(
        y=y, x=alt.X("ppg:Q", scale=xs),
        color=alt.Color("side:N", title=None, scale=alt.Scale(domain=["Home", "Away"],
                                                              range=[HOME, AWAY])),
        tooltip=[alt.Tooltip("name:N", title=""), alt.Tooltip("side:N", title=""),
                 alt.Tooltip("ppg:Q", title="PPG", format=".2f"),
                 alt.Tooltip("games:Q", title="Games", format=","),
                 alt.Tooltip("gap:Q", title="Gap", format=".2f")])
    labels = alt.Chart(data).mark_text(align="left", dx=12).encode(
        y=y, x=alt.datum(x_hi), text="gap_label:N")
    return _titled(alt.layer(rule, dots, labels), title, height=alt.Step(ROW_HEIGHT),
        padding={"left": 5, "top": 5, "right": 90, "bottom": 5})


# ------------------------------------------------------------------ map (pydeck)
def _rgb(hex_color, alpha=255):
    h = hex_color.lstrip("#")
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)] + [alpha]


# Four green steps for the gap at a stadium (quartiles), light to dark. The lightest
# step is 1.5:1 against the light basemap, so every circle also has a dark outline.
GAP_STEPS = ["#B4D8C0", "#76B48C", "#3A8A5A", "#174F34"]


def gap_edges(gaps):
    """Five edges of the four colour steps: min, quartiles, max of the gaps."""
    g = pd.Series(gaps, dtype=float).dropna()
    if g.empty:
        return [0.0, 0.25, 0.5, 0.75, 1.0]
    return [float(g.min())] + [float(g.quantile(q)) for q in (0.25, 0.5, 0.75)] + [float(g.max())]


def gap_step(gap, edges):
    """Index 0-3 of the colour step for a gap (upper edges inclusive)."""
    for i, upper in enumerate(edges[1:4]):
        if gap <= upper:
            return i
    return 3


# With fewer than four stadiums with enough games (e.g. one host team), each value gets
# its own legend item; these are the steps used for 1, 2 or 3 values (lowest first).
FEW_VALUE_STEPS = {1: [2], 2: [1, 3], 3: [1, 2, 3]}


def gap_legend(gaps):
    """Legend items for the gap colours: a list of (upper, text, hex), lowest first.
    Four or more distinct values (rounded to 2 decimals): the four quartile steps
    ('0.16 to 0.55'). Fewer: one item per value ('0.97'), so one stadium does not read
    as '0.97 to 0.97' four times. gap_legend_color() colours a circle by the same items."""
    g = pd.Series(gaps, dtype=float).dropna()
    values = sorted(set(g.round(2)))
    if len(values) >= 4:
        edges = gap_edges(g)
        return [(edges[i + 1], f"{num(edges[i])} to {num(edges[i + 1])}", GAP_STEPS[i])
                for i in range(4)]
    return [(v, num(v), GAP_STEPS[k]) for v, k in zip(values, FEW_VALUE_STEPS.get(len(values), []))]


def gap_legend_color(gap, items):
    """Hex colour of the first legend item whose upper bound the gap does not exceed."""
    for upper, _, color in items:
        if round(float(gap), 2) <= round(upper, 2):
            return color
    return items[-1][2]


TIP_FIELDS = ["title", "line1", "line2", "line3"]


def map_radius(games):
    """Circle radius in pixels for a stadium with this many games (map and legend).
    Kept small so neighbouring stadiums (New York/New Jersey, Los Angeles) separate."""
    return 2.5 + float(games) ** 0.5 * 0.85


def stadium_map(stadiums, trips=None, team=None):
    """pydeck map: stadiums sized by games and colored by the home team's gap at that
    stadium in four steps (quartiles of the stadiums with enough games; grey for fewer
    than MIN_GAMES games, see insights.enough_games); optional away-trip arcs of one team.
    Returns (deck, legend) with the legend items of gap_legend().
    Basemap: Carto 'light' tiles, which need no API key.
    Tooltips: Streamlit inserts field values as plain text, so the HTML is in the
    template and every layer has the same plain-text fields (TIP_FIELDS)."""
    import pydeck as pdk

    data = stadiums.copy()
    data["few"] = ~enough_games(data["games"]) | data["gap"].isna()
    legend = gap_legend(data.loc[~data["few"], "gap"])
    data["color"] = data.apply(lambda r: _rgb(NEUTRAL, 200) if r["few"]
                               else _rgb(gap_legend_color(r["gap"], legend), 235), axis=1)
    data["radius"] = data["games"].map(map_radius)
    data["title"] = data["stadium"] + ", " + data["city"]
    data["line1"] = "Home team: " + data["home_team"]
    data["line2"] = data.apply(lambda r: f"Games: {int(r['games']):,} · home PPG "
                                         f"{r['home_ppg']:.2f}", axis=1)
    data["line3"] = data.apply(lambda r: "Few games: gap not compared" if r["few"]
                               else f"Home-road gap at this stadium: {num(r['gap'])}", axis=1)
    layers = [pdk.Layer(
        "ScatterplotLayer", data=data[["longitude", "latitude", "radius", "color"] + TIP_FIELDS],
        get_position=["longitude", "latitude"], get_radius="radius", radius_units="'pixels'",
        get_fill_color="color", get_line_color=_rgb(TEXT, 160), line_width_min_pixels=1,
        stroked=True, pickable=True)]

    if trips is not None and not trips.empty:
        arcs = trips.copy()
        arcs["width"] = 1 + arcs["trips"].astype(float) * 0.7
        arcs["title"] = f"{team} at " + arcs["destination"]
        arcs["line1"] = arcs.apply(lambda r: f"{r['destination_city']} · {int(r['trips'])} "
                                             f"trip{'s' if r['trips'] != 1 else ''} "
                                             f"({season_list(r['seasons'])})", axis=1)
        arcs["line2"] = arcs["avg_km"].map(lambda v: f"Average distance: {v:,.0f} km")
        arcs["line3"] = arcs["away_ppg"].map(lambda v: f"Away PPG there: {v:.2f}")
        layers.append(pdk.Layer(
            "ArcLayer", data=arcs[["origin_lon", "origin_lat", "dest_lon", "dest_lat", "width"]
                                  + TIP_FIELDS],
            get_source_position=["origin_lon", "origin_lat"],
            get_target_position=["dest_lon", "dest_lat"],
            get_source_color=_rgb(AWAY, 220), get_target_color=_rgb(AWAY, 220),
            get_width="width", width_units="'pixels'", great_circle=False, pickable=True))
        bases = arcs.drop_duplicates(["origin_lon", "origin_lat"]).copy()
        bases["title"] = f"{team} home base"
        bases["line1"] = bases["origin"]
        bases["line2"] = "Arcs start here (most recent home base in the selection)"
        bases["line3"] = ""
        layers.append(pdk.Layer(
            "ScatterplotLayer", data=bases[["origin_lon", "origin_lat"] + TIP_FIELDS],
            get_position=["origin_lon", "origin_lat"], get_radius=9, radius_units="'pixels'",
            get_fill_color=_rgb(HIGHLIGHT), get_line_color=_rgb(TEXT), line_width_min_pixels=2,
            stroked=True, pickable=True))

    deck = pdk.Deck(
        layers=layers, map_provider="carto", map_style="light",
        # US and Canada: Vancouver to Montréal and Miami in view, most of Mexico out
        initial_view_state=pdk.ViewState(latitude=38.6, longitude=-97.0, zoom=3.4),
        tooltip={"html": "<b>{title}</b><br/>{line1}<br/>{line2}<br/>{line3}",
                 "style": {"backgroundColor": "white", "color": TEXT, "fontFamily": FONT,
                           "fontSize": "13px", "lineHeight": "1.4", "padding": "8px 10px",
                           "borderRadius": "6px", "maxWidth": "280px",
                           "boxShadow": "0 1px 4px rgba(0,0,0,0.18)"}})
    return deck, legend


def map_legend_html(legend, max_games, team=None):
    """Compact legend above the map: the gap colours (gap_legend items), grey 'few
    games' dot, three circle sizes (same formula as the map) and, with arcs, the trip
    line and home base dot."""
    sizes = [g for g in (10, 50, 100, 150) if g <= max(max_games, 10)]
    sizes = sorted({sizes[0], sizes[len(sizes) // 2], sizes[-1]})
    circles = "".join(
        f'<span style="display:inline-flex;align-items:center;gap:4px;margin-right:8px">'
        f'<span style="display:inline-block;width:{2 * map_radius(g):.0f}px;'
        f'height:{2 * map_radius(g):.0f}px;border-radius:50%;background:{BACKGROUND_2};'
        f'border:1px solid {REFERENCE}"></span>{g} games</span>' for g in sizes)
    item = 'display:inline-flex;align-items:center;gap:6px;margin-right:18px'
    parts = [
        f'<span style="{item}">Gap at the stadium:</span>' + "".join(
            f'<span style="{item};margin-right:12px"><span style="display:inline-block;'
            f'width:12px;height:12px;border-radius:50%;background:{color};'
            f'border:1px solid {REFERENCE}"></span>{text}</span>'
            for _, text, color in legend),
        f'<span style="{item}"><span style="display:inline-block;width:12px;height:12px;'
        f'border-radius:50%;background:{NEUTRAL}"></span>too few games '
        '(gap not compared)</span>',
        f'<span style="{item}">{circles}</span>',
    ]
    if team:
        parts += [
            f'<span style="{item}"><span style="display:inline-block;width:26px;height:4px;'
            f'border-radius:2px;background:{AWAY}"></span>away trips of {team}</span>',
            f'<span style="{item}"><span style="display:inline-block;width:12px;height:12px;'
            f'border-radius:50%;background:{HIGHLIGHT};border:2px solid {TEXT}"></span>'
            f'{team} home base</span>',
        ]
    return (f'<div style="font-family:{FONT};font-size:13px;color:{TEXT};display:flex;'
            f'flex-wrap:wrap;align-items:center;row-gap:6px;margin:2px 0 6px 0">'
            + "".join(parts) + "</div>")


# ------------------------------------------------------------------ regression chart
def coefficient_chart(rows):
    """Regression coefficients (insights.regression_rows) in the dot-chart style: a dot
    for the coefficient, a rule for the 95% interval, a dashed line at 0. Accent where
    the interval excludes 0, grey otherwise."""
    data = rows.copy()
    data["value"] = data["coef"].map(lambda v: num(v, "+.2f"))
    lo = min(float(data["low"].min()), 0.0) - 0.05
    hi = max(float(data["high"].max()), 0.0) + 0.05
    scale = alt.Scale(domain=[lo, hi], nice=False, zero=False)
    ticks = [t / 10 for t in range(math.ceil(lo * 10), math.floor(hi * 10) + 1)]
    axis = alt.Axis(format="+.1f", values=ticks)
    y = alt.Y("label:N", sort=list(data["label"]), title=None,
              axis=alt.Axis(labelLimit=320, grid=False, ticks=False))
    color = alt.condition("datum.clear", alt.value(ACCENT), alt.value(NEUTRAL))
    tooltip = [alt.Tooltip("label:N", title="Condition"),
               alt.Tooltip("coef:Q", title="Change in home PPG", format="+.3f"),
               alt.Tooltip("low:Q", title="Interval from", format="+.3f"),
               alt.Tooltip("high:Q", title="Interval to", format="+.3f"),
               alt.Tooltip("p:Q", title="p-value", format=".3f")]
    base = alt.Chart(data).encode(y=y)
    rules = base.mark_rule(strokeWidth=2.5).encode(
        x=alt.X("low:Q", scale=scale, axis=axis,
                title="Change in home points per game (95% interval)"),
        x2="high:Q", color=color, tooltip=tooltip)
    dots = base.mark_point(filled=True, size=150, opacity=1).encode(
        x=alt.X("coef:Q", scale=scale), color=color, tooltip=tooltip)
    labels = base.mark_text(align="left", dx=12).encode(x=alt.datum(hi), text="value:N")
    zero = alt.Chart(pd.DataFrame({"x": [0.0]})).mark_rule(
        color=REFERENCE, strokeDash=[5, 4], strokeWidth=1.5).encode(x="x:Q")
    return alt.layer(rules, zero, dots, labels).properties(
        height=alt.Step(ROW_HEIGHT), padding={"left": 5, "top": 5, "right": 70, "bottom": 5})
