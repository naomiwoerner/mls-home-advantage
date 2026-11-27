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
import altair as alt
import pandas as pd
import streamlit as st

from insights import MIN_GAMES, band_label, card_markdown

ACCENT = HOME = "#1F6F4A"
AWAY = "#D9734E"
NEUTRAL = "#8A9099"
REFERENCE = "#4A4F57"
HIGHLIGHT = "#D99A00"
TEXT = "#22252A"
BACKGROUND = "#FAFAF7"
BACKGROUND_2 = "#F0F1EC"
GRID = "#E2E4DE"

# Away-team travel direction: shape, never the home/away colors.
DIRECTIONS = ["eastward", "westward", "none"]
DIRECTION_SHAPES = alt.Scale(domain=DIRECTIONS, range=["circle", "triangle-up", "square"])

FONT = "'Source Sans', 'Source Sans Pro', -apple-system, 'Segoe UI', sans-serif"  # Streamlit's font"
ROW_HEIGHT = 40          # px per group row in dot-interval charts
CHART_HEIGHT = 330       # px for line charts

HOW_TO_READ = ("**How to read this chart:** each dot is the home team's points per game for one "
               "group, and the line through it is an approximate 95% interval. The dashed line "
               "is the average of all shown games. Groups whose line crosses the dashed line are "
               f"not clearly different from it. Hollow grey dots have fewer than {MIN_GAMES} "
               "games and are not compared. With many groups compared, one may stand out by "
               "chance.")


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


def dot_interval_chart(df, group_col, title, reference, y_title=None, shape_col=None,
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

    return alt.layer(rules, ref_rule, dots, hollow, counts, ref_text).properties(
        title=alt.TitleParams(title, offset=26),
        height=alt.Step(ROW_HEIGHT),   # fixed row height; legend and axes add to it
        padding={"left": 5, "top": 5, "right": 160, "bottom": 5})


# ------------------------------------------------------------------ tables
# Display names -> number format. Columns not listed are shown as they are.
COUNT_COLUMNS = {"Games", "Home games", "Away games", "Outdoor games", "Rank", "Time zones",
                 "Trips"}


def column_config(table):
    config = {}
    for col in table.columns:
        if col == "Season":
            config[col] = st.column_config.NumberColumn(format="%d")
        elif col in COUNT_COLUMNS or "km" in col or col.endswith(" m"):
            config[col] = st.column_config.NumberColumn(format="%,d")
        elif any(k in col for k in ("PPG", "Goal diff", "± 95", "gap", "Gap", "change",
                                    "Interval")):   # before "%": "± 95%" is a PPG value
            config[col] = st.column_config.NumberColumn(format="%.2f")
        elif col.endswith("%"):
            config[col] = st.column_config.NumberColumn(format="%.1f")
    return config


def show_table(table, **kwargs):
    """st.dataframe with number formats chosen by column name, no index."""
    st.dataframe(table, hide_index=True, width="stretch", column_config=column_config(table),
                 **kwargs)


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
    """Question heading, small grey scope line, bordered card with the answer.
    lines=None (no games in the selection): heading and scope only; the tab then
    shows the "No games match" box instead of a card."""
    st.subheader(question)
    st.caption(scope)
    if lines:
        with st.container(border=True):
            st.markdown(card_markdown(lines))
