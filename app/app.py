"""
app.py - MLS Home Advantage: Streamlit app (Step 7).

Start from the project folder:
    python3 -m streamlit run app/app.py

Every number on the page comes from a live query against the PostgreSQL
database on Supabase, sent with the read-only login (mls_readonly). The SQL is
in app/queries.py; each section has a "Show SQL" box with the exact query and
parameters it ran.
"""
import altair as alt
import pandas as pd
import streamlit as st

import queries as q
from db import run_query

st.set_page_config(page_title="MLS Home Advantage", page_icon="⚽", layout="wide")

HOME, AWAY, GRAY = "#257de0", "#f47230", "#8c8c8c"
DIRECTION_COLORS = alt.Scale(domain=["eastward", "westward", "none"], range=[HOME, AWAY, GRAY])


# ------------------------------------------------------------------ helpers
def show_sql(*queries_and_params):
    """Expander with the SQL and parameters a section ran."""
    with st.expander("Show SQL"):
        for sql, params in queries_and_params:
            st.code(sql.strip(), language="sql")
            st.caption(f"Parameters: {params}")


def band_label(text):
    """'2: 500-1,500 km' -> '500-1,500 km' (the number only keeps the sort order)."""
    return text.split(": ", 1)[1] if ": " in str(text) else str(text)


def ppg_bar_chart(df, category, title, reference=None, x_title=None):
    """Home PPG per group: bar from zero, 95% interval as a thin rule, game count
    above each bar, optional dashed line at the reference PPG."""
    data = df.copy()
    data["group"] = data[category].map(band_label)
    data["low"] = data["home_ppg"] - data["ppg_ci95"]
    data["high"] = data["home_ppg"] + data["ppg_ci95"]
    data["n_label"] = data["games"].map(lambda n: f"{n:,} games")
    order = list(data["group"])
    x = alt.X("group:N", sort=order, title=x_title, axis=alt.Axis(labelAngle=0, labelLimit=180))
    y_max = max(3.0, float(data["high"].max()) + 0.25) if len(data) else 3.0
    y_scale = alt.Scale(domain=[0, y_max])
    tooltip = [alt.Tooltip("group:N", title="Group"),
               alt.Tooltip("games:Q", title="Games", format=","),
               alt.Tooltip("home_ppg:Q", title="Home PPG", format=".2f"),
               alt.Tooltip("ppg_ci95:Q", title="± 95% interval", format=".2f"),
               alt.Tooltip("home_win_pct:Q", title="Home win %", format=".1f"),
               alt.Tooltip("goal_diff:Q", title="Goal difference", format="+.2f")]
    bars = alt.Chart(data).mark_bar(color=HOME, cornerRadiusTopLeft=4, cornerRadiusTopRight=4,
                                    size=46).encode(
        x=x, y=alt.Y("home_ppg:Q", scale=y_scale, title="Home points per game"), tooltip=tooltip)
    rules = alt.Chart(data).mark_rule(color="#191919", strokeWidth=2).encode(
        x=x, y="low:Q", y2="high:Q", tooltip=tooltip)
    counts = alt.Chart(data).mark_text(dy=-10, color="#666666", fontSize=11).encode(
        x=x, y="high:Q", text="n_label:N")
    layers = [bars, rules, counts]
    subtitle = "Black line: approximate 95% interval."
    if reference is not None:
        ref = pd.DataFrame({"ppg": [reference]})
        layers.append(alt.Chart(ref).mark_rule(color=GRAY, strokeDash=[5, 4], strokeWidth=1.5)
                      .encode(y="ppg:Q"))
        subtitle = f"Dashed line: all selected games ({reference:.2f}). " + subtitle
    chart = alt.layer(*layers).properties(
        title=alt.TitleParams(title, subtitle=subtitle, subtitleColor="#666666", anchor="start"),
        height=330)
    st.altair_chart(chart, width="stretch")


def show_table(table, **kwargs):
    """st.dataframe with number formats chosen by column name."""
    config = {}
    for col in table.columns:
        if col.endswith("%") and col != "± 95%":
            config[col] = st.column_config.NumberColumn(format="%.1f")
        elif any(k in col for k in ("PPG", "Goal diff", "± 95%", "gap")):
            config[col] = st.column_config.NumberColumn(format="%.2f")
        elif col in ("Games", "Home games", "Season", "Rank", "Time zones"):
            config[col] = st.column_config.NumberColumn(format="%d")
        elif "km" in col or col.endswith(" m"):
            config[col] = st.column_config.NumberColumn(format="%.0f")
    st.dataframe(table, hide_index=True, width="stretch", column_config=config, **kwargs)


def group_table(df, category, name):
    """Readable table of the group measures under a chart."""
    table = df.copy()
    table[category] = table[category].map(band_label)
    table = table.rename(columns={category: name, "games": "Games", "home_win_pct": "Home win %",
                                  "draw_pct": "Draw %", "away_win_pct": "Away win %",
                                  "home_ppg": "Home PPG", "ppg_ci95": "± 95%",
                                  "goal_diff": "Goal diff.", "avg_travel_km": "Avg. km"})
    show_table(table)


def no_games():
    st.info("No games match the current filters. Widen the season range or choose another team.")


# ------------------------------------------------------------------ sidebar filters
seasons = run_query(q.SEASONS)["season"].tolist()
teams = run_query(q.TEAMS)
team_names = teams["team_name"].tolist()
team_ids = dict(zip(teams["team_name"], teams["team_id"]))

with st.sidebar:
    st.header("Filters")
    season_from, season_to = st.select_slider(
        "Seasons", options=seasons, value=(seasons[0], seasons[-1]),
        help="2020 and 2021 (COVID seasons) are not part of the data.")
    team_choice = st.selectbox("Team", ["All teams"] + team_names)
    st.caption("Team filter: the overview, travel, altitude and weather sections show the "
               "games this team **hosted**. The team explorer shows its home and away games.")
    st.divider()
    st.caption("MLS regular season 2017–2025 without 2020–21. Data: American Soccer Analysis; "
               "weather: Open-Meteo (ERA5, CC BY 4.0). Live queries with a read-only "
               "database login.")

team_id = None if team_choice == "All teams" else team_ids[team_choice]
params = {"season_from": season_from, "season_to": season_to, "team": team_id}
scope = (f"{season_from}–{season_to}" if season_from != season_to else f"{season_from}") + \
        ("" if team_id is None else f", games hosted by {team_choice}")

st.title("MLS Home Advantage")
st.markdown("How much of the home team's edge goes with the conditions the **away team** faces: "
            "travel distance, time zones, altitude and weather at kickoff? "
            f"Showing: **{scope}**.")

totals = run_query(q.OVERVIEW_TOTALS, params).iloc[0]
selection_ppg = float(totals["home_ppg"]) if totals["games"] else None

tab_overview, tab_travel, tab_altitude, tab_weather, tab_team = st.tabs(
    ["Overview", "Travel and time zones", "Altitude", "Weather (outdoor)", "Team explorer"])

# ------------------------------------------------------------------ overview
with tab_overview:
    if not totals["games"]:
        no_games()
    else:
        c = st.columns(7)
        c[0].metric("Games", f"{int(totals['games']):,}")
        c[1].metric("Home win", f"{totals['home_win_pct']:.1f}%")
        c[2].metric("Draw", f"{totals['draw_pct']:.1f}%")
        c[3].metric("Away win", f"{totals['away_win_pct']:.1f}%")
        c[4].metric("Home PPG", f"{totals['home_ppg']:.2f}")
        c[5].metric("Away PPG", f"{totals['away_ppg']:.2f}")
        c[6].metric("Home goal diff.", f"{totals['goal_diff']:+.2f}")
        st.caption(f"Home-road gap (home PPG − away PPG): **{totals['home_road_gap']:.2f}** points "
                   "per game. PPG = points per game (3 win, 1 draw, 0 loss).")

        by_season = run_query(q.OVERVIEW_BY_SEASON, params)
        by_season["season_label"] = by_season["season"].astype(str)
        long = by_season.melt(id_vars=["season_label", "games"], value_vars=["home_ppg", "away_ppg"],
                              var_name="side", value_name="ppg")
        long["side"] = long["side"].map({"home_ppg": "Home team", "away_ppg": "Away team"})
        x = alt.X("season_label:O", title="Season", axis=alt.Axis(labelAngle=0))
        lines = alt.Chart(long).mark_line(strokeWidth=2, point=alt.OverlayMarkDef(size=70)).encode(
            x=x,
            y=alt.Y("ppg:Q", title="Points per game", scale=alt.Scale(domain=[0, 2.5])),
            color=alt.Color("side:N", title=None, scale=alt.Scale(domain=["Home team", "Away team"],
                                                                  range=[HOME, AWAY]),
                            legend=alt.Legend(orient="top")),
            tooltip=[alt.Tooltip("season_label:O", title="Season"), alt.Tooltip("side:N", title=""),
                     alt.Tooltip("ppg:Q", title="PPG", format=".2f"),
                     alt.Tooltip("games:Q", title="Games", format=",")])
        left, right = st.columns([3, 2])
        with left:
            st.altair_chart(lines.properties(title="Home and away points per game by season",
                                             height=330), width="stretch")
        with right:
            win = alt.Chart(by_season).mark_bar(color=HOME, size=28, cornerRadiusTopLeft=4,
                                                cornerRadiusTopRight=4).encode(
                x=x, y=alt.Y("home_win_pct:Q", title="Home win %", scale=alt.Scale(domain=[0, 100])),
                tooltip=[alt.Tooltip("season_label:O", title="Season"),
                         alt.Tooltip("home_win_pct:Q", title="Home win %", format=".1f"),
                         alt.Tooltip("games:Q", title="Games", format=",")])
            st.altair_chart(win.properties(title="Home win % by season", height=330),
                            width="stretch")
        st.caption("Seasons 2020 and 2021 are left out, so 2019 is followed directly by 2022.")
        table = by_season[["season", "games", "home_win_pct", "draw_pct", "away_win_pct", "home_ppg",
                           "away_ppg", "goal_diff", "home_ppg_change"]].rename(columns={
            "season": "Season", "games": "Games", "home_win_pct": "Home win %", "draw_pct": "Draw %",
            "away_win_pct": "Away win %", "home_ppg": "Home PPG", "away_ppg": "Away PPG",
            "goal_diff": "Goal diff.", "home_ppg_change": "Home PPG change"})
        table["Home PPG change"] = table["Home PPG change"].map(
            lambda v: "–" if pd.isna(v) else f"{v:+.2f}")
        show_table(table)
        show_sql((q.OVERVIEW_TOTALS, params), (q.OVERVIEW_BY_SEASON, params))

# ------------------------------------------------------------------ travel and time zones
with tab_travel:
    st.markdown("**Q1.** Do home teams do better when the away team has travelled farther or "
                "crossed more time zones? Travel is measured from the away team's home stadium "
                "that season to the game stadium (great-circle distance).")
    distance = run_query(q.TRAVEL_DISTANCE, params)
    if distance.empty:
        no_games()
    else:
        ppg_bar_chart(distance, "distance_band", "Home points per game by away travel distance",
                      reference=selection_ppg, x_title="Away team travel distance")
        group_table(distance, "distance_band", "Distance")

        tz = run_query(q.TIME_ZONES, params)
        tz["low"] = tz["home_ppg"] - tz["ppg_ci95"]
        tz["high"] = tz["home_ppg"] + tz["ppg_ci95"]
        tz["zones"] = tz["time_zones_crossed"].astype(str)
        enc_x = alt.X("zones:N", title="Time zones crossed by the away team",
                      axis=alt.Axis(labelAngle=0))
        tip = [alt.Tooltip("zones:N", title="Time zones"),
               alt.Tooltip("travel_direction:N", title="Direction"),
               alt.Tooltip("games:Q", title="Games", format=","),
               alt.Tooltip("home_ppg:Q", title="Home PPG", format=".2f"),
               alt.Tooltip("ppg_ci95:Q", title="± 95% interval", format=".2f"),
               alt.Tooltip("home_win_pct:Q", title="Home win %", format=".1f")]
        bars = alt.Chart(tz).mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4).encode(
            x=enc_x, xOffset=alt.XOffset("travel_direction:N", sort=["eastward", "westward", "none"]),
            y=alt.Y("home_ppg:Q", title="Home points per game",
                    scale=alt.Scale(domain=[0, max(3.0, float(tz["high"].max()) + 0.2)])),
            color=alt.Color("travel_direction:N", scale=DIRECTION_COLORS, title="Away team travelled",
                            legend=alt.Legend(orient="top")),
            tooltip=tip)
        rules = alt.Chart(tz).mark_rule(color="#191919", strokeWidth=2).encode(
            x=enc_x, xOffset=alt.XOffset("travel_direction:N", sort=["eastward", "westward", "none"]),
            y="low:Q", y2="high:Q", tooltip=tip)
        st.altair_chart(alt.layer(bars, rules).properties(
            title="Home points per game by time zones crossed and direction", height=330),
            width="stretch")
        st.caption("Eastward: the local clock is ahead of the away team's body clock. Direction "
                   "comes from the UTC offset difference at kickoff, so daylight saving time is "
                   "applied. Black lines: approximate 95% interval; groups whose lines overlap a "
                   "lot are not clearly different.")
        tz_table = tz[["time_zones_crossed", "travel_direction", "games", "home_win_pct", "home_ppg",
                       "ppg_ci95", "goal_diff"]].rename(columns={
            "time_zones_crossed": "Time zones", "travel_direction": "Direction", "games": "Games",
            "home_win_pct": "Home win %", "home_ppg": "Home PPG", "ppg_ci95": "± 95%",
            "goal_diff": "Goal diff."})
        show_table(tz_table)
        show_sql((q.TRAVEL_DISTANCE, params), (q.TIME_ZONES, params))

# ------------------------------------------------------------------ altitude
with tab_altitude:
    st.markdown("**Q2a.** Only Colorado (about 1,590 m) and Real Salt Lake (about 1,350 m) play "
                "high above sea level. Altitude difference = game stadium minus the away team's "
                "home stadium.")
    altitude = run_query(q.ALTITUDE, params)
    if altitude.empty:
        no_games()
    else:
        ppg_bar_chart(altitude, "altitude_group", "Home points per game by altitude difference",
                      reference=selection_ppg, x_title="Altitude difference for the away team")
        group_table(altitude, "altitude_group", "Altitude group")

    st.markdown("**Home-road gap per team.** Comparing each team's home PPG with its own away PPG "
                "takes most of team strength out. If altitude helps, Colorado and Real Salt Lake "
                "should have large gaps. (Season filter applies; team filter does not.)")
    gaps = run_query(q.TEAM_GAPS, params)
    if not gaps.empty:
        gaps["group"] = gaps["team_name"].map(
            lambda t: "High-altitude home" if t in ("Colorado Rapids", "Real Salt Lake")
            else "Other teams")
        bars = alt.Chart(gaps).mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4).encode(
            y=alt.Y("team_name:N", sort=list(gaps["team_name"]), title=None,
                    axis=alt.Axis(labelOverlap=False, labelLimit=220)),
            x=alt.X("home_road_gap:Q", title="Home PPG − away PPG"),
            color=alt.Color("group:N", title=None,
                            scale=alt.Scale(domain=["High-altitude home", "Other teams"],
                                            range=[HOME, "#c4c4c4"]),
                            legend=alt.Legend(orient="top")),
            tooltip=[alt.Tooltip("gap_rank:Q", title="Rank"), alt.Tooltip("team_name:N", title="Team"),
                     alt.Tooltip("home_games:Q", title="Home games"),
                     alt.Tooltip("home_ppg:Q", title="Home PPG", format=".2f"),
                     alt.Tooltip("away_ppg:Q", title="Away PPG", format=".2f"),
                     alt.Tooltip("home_road_gap:Q", title="Gap", format=".2f"),
                     alt.Tooltip("home_elevation_m:Q", title="Home elevation (m)", format=",.0f")])
        layers = [bars]
        if team_id is not None and team_choice in set(gaps["team_name"]):
            sel = gaps[gaps["team_name"] == team_choice]
            layers.append(alt.Chart(sel).mark_bar(fill=None, stroke="#191919", strokeWidth=2).encode(
                y=alt.Y("team_name:N", sort=list(gaps["team_name"])), x="home_road_gap:Q"))
        st.altair_chart(alt.layer(*layers).properties(
            title="Home-road gap by team (largest first)", height=26 * len(gaps) + 40),
            width="stretch")
        st.caption("Teams that joined recently (for example San Diego FC) have few games, so their "
                   "gap is less reliable." + ("" if team_id is None else
                                             f" Outlined: {team_choice}."))
    show_sql((q.ALTITUDE, params), (q.TEAM_GAPS, params))

# ------------------------------------------------------------------ weather (outdoor)
with tab_weather:
    st.markdown("**Q2b.** Weather at the kickoff hour, **outdoor stadiums only** (roofed "
                "stadiums are left out of this section). Values are ERA5 grid estimates for the "
                "stadium's location, not readings at the stadium.")
    w_totals = run_query(q.WEATHER_TOTALS, params).iloc[0]
    if not w_totals["outdoor_games"]:
        no_games()
    else:
        c = st.columns(4)
        c[0].metric("Outdoor games", f"{int(w_totals['outdoor_games']):,}")
        c[1].metric("Roofed games left out", f"{int(w_totals['roofed_games']):,}")
        c[2].metric("Avg. kickoff temperature", f"{w_totals['avg_temp_c']:.1f} °C")
        c[3].metric("Games with rain", f"{int(w_totals['wet_games']):,}")
        measure = st.radio("Weather measure", list(q.WEATHER_BANDS), horizontal=True)
        weather_sql = q.weather_query(measure)
        weather = run_query(weather_sql, params)
        outdoor_ppg = float((weather["home_ppg"] * weather["games"]).sum() / weather["games"].sum())
        ppg_bar_chart(weather, "band", f"Home points per game by {measure.lower()} at kickoff",
                      reference=round(outdoor_ppg, 2), x_title=measure)
        st.caption("Dashed line here: home PPG of all outdoor games in the selection. Open-ended "
                   "outer bands hold the few extreme games, so they do not stand alone.")
        group_table(weather, "band", measure)
        show_sql((q.WEATHER_TOTALS, params), (weather_sql, params))

# ------------------------------------------------------------------ team explorer
with tab_team:
    if team_id is None:
        st.info("Choose a team in the sidebar to see its home and away record and every game.")
        gaps = run_query(q.TEAM_GAPS, params)
        show_table(gaps[["gap_rank", "team_name", "home_games", "home_ppg", "away_ppg",
                         "home_road_gap"]].rename(columns={
            "gap_rank": "Rank", "team_name": "Team", "home_games": "Home games", "home_ppg": "Home PPG",
            "away_ppg": "Away PPG", "home_road_gap": "Home-road gap"}))
        show_sql((q.TEAM_GAPS, params))
    else:
        per_season = run_query(q.TEAM_BY_SEASON, params)
        if per_season.empty:
            st.info(f"{team_choice} played no games in {season_from}–{season_to}.")
        else:
            agg = per_season.assign(pts=per_season["ppg"] * per_season["games"]) \
                .groupby("venue")[["games", "pts"]].sum()
            home_ppg = agg.loc["home", "pts"] / agg.loc["home", "games"] if "home" in agg.index else None
            away_ppg = agg.loc["away", "pts"] / agg.loc["away", "games"] if "away" in agg.index else None
            gaps = run_query(q.TEAM_GAPS, params)
            rank_row = gaps[gaps["team_id"] == team_id]
            c = st.columns(4)
            c[0].metric("Home PPG", "–" if home_ppg is None else f"{home_ppg:.2f}")
            c[1].metric("Away PPG", "–" if away_ppg is None else f"{away_ppg:.2f}")
            c[2].metric("Home-road gap", "–" if home_ppg is None or away_ppg is None
                        else f"{home_ppg - away_ppg:.2f}")
            c[3].metric("Gap rank", "–" if rank_row.empty
                        else f"{int(rank_row['gap_rank'].iloc[0])} of {len(gaps)}")

            per_season["season_label"] = per_season["season"].astype(str)
            per_season["side"] = per_season["venue"].map({"home": "Home games", "away": "Away games"})
            chart = alt.Chart(per_season).mark_line(strokeWidth=2,
                                                    point=alt.OverlayMarkDef(size=70)).encode(
                x=alt.X("season_label:O", title="Season", axis=alt.Axis(labelAngle=0)),
                y=alt.Y("ppg:Q", title="Points per game", scale=alt.Scale(domain=[0, 3])),
                color=alt.Color("side:N", title=None,
                                scale=alt.Scale(domain=["Home games", "Away games"], range=[HOME, AWAY]),
                                legend=alt.Legend(orient="top")),
                tooltip=[alt.Tooltip("season_label:O", title="Season"), alt.Tooltip("side:N", title=""),
                         alt.Tooltip("games:Q", title="Games"),
                         alt.Tooltip("ppg:Q", title="PPG", format=".2f"),
                         alt.Tooltip("goal_diff:Q", title="Goal diff.", format="+.2f")])
            st.altair_chart(chart.properties(title=f"{team_choice}: points per game, home and away",
                                             height=300), width="stretch")

            games = run_query(q.TEAM_GAMES, params)
            st.markdown(f"**All {len(games)} games of {team_choice}, {season_from}–{season_to}** "
                        "(travel, time zones and altitude are the away team's trip; temperature "
                        "only for outdoor stadiums)")
            show_table(games.rename(columns={
                "date_local": "Date (local)", "season": "Season", "venue": "Venue",
                "opponent": "Opponent", "stadium": "Stadium", "score": "Score", "result": "Result",
                "away_travel_km": "Away travel km", "away_time_zones": "Time zones",
                "away_direction": "Direction", "away_altitude_diff_m": "Altitude diff. m",
                "temp_c_outdoor": "Temp. °C"}), height=420)
            show_sql((q.TEAM_BY_SEASON, params), (q.TEAM_GAMES, params), (q.TEAM_GAPS, params))
