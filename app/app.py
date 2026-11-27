"""
app.py - MLS Home Advantage: Streamlit app (Steps 7-8).

Start from the project folder:
    python3 -m streamlit run app/app.py

Every number on the page comes from a live query against the PostgreSQL
database on Supabase, sent with the read-only login (mls_readonly). The SQL is
in app/queries.py; under each chart a "Details: table and SQL" box holds the
table and the exact query and parameters it ran. Colors and chart helpers are in
app/style.py, the answer-card rules in app/insights.py.
"""
import altair as alt
import pandas as pd
import streamlit as st

import insights as ins
import queries as q
import style as sty
from db import run_query

st.set_page_config(page_title="MLS Home Advantage", page_icon="⚽", layout="wide")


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
season_text = f"{season_from}–{season_to}" if season_from != season_to else f"{season_from}"


def scope(outdoor=False):
    """Small grey line under each tab heading: what the numbers cover."""
    parts = [f"Showing {season_text}",
             "all games" if team_id is None else f"games hosted by {team_choice}"]
    if outdoor:
        parts.append("outdoor stadiums only")
    return " · ".join(parts)


st.title("MLS Home Advantage")
st.markdown("How much of the home team's edge goes with the conditions the **away team** faces: "
            "travel distance, time zones, altitude and weather at kickoff?")

totals = run_query(q.OVERVIEW_TOTALS, params).iloc[0]
has_games = bool(totals["games"])
selection_ppg = float(totals["ppg_exact"]) if has_games else None

(tab_overview, tab_travel, tab_tz, tab_altitude, tab_weather, tab_team) = st.tabs(
    ["Overview", "Travel", "Time zones", "Altitude", "Weather (outdoor)", "Team explorer"])

# ------------------------------------------------------------------ overview
with tab_overview:
    st.caption(scope())
    if not has_games:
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
        lines = alt.Chart(long).mark_line(strokeWidth=2.5, point=alt.OverlayMarkDef(size=70)).encode(
            x=x,
            y=alt.Y("ppg:Q", title="Points per game", scale=alt.Scale(domain=[0, 2.5])),
            color=alt.Color("side:N", title=None, scale=alt.Scale(domain=["Home team", "Away team"],
                                                                  range=[sty.HOME, sty.AWAY])),
            tooltip=[alt.Tooltip("season_label:O", title="Season"), alt.Tooltip("side:N", title=""),
                     alt.Tooltip("ppg:Q", title="PPG", format=".2f"),
                     alt.Tooltip("games:Q", title="Games", format=",")])
        left, right = st.columns([3, 2])
        with left:
            sty.show_chart(lines.properties(title="Home and away points per game by season",
                                            height=sty.CHART_HEIGHT))
        with right:
            win = alt.Chart(by_season).mark_bar(color=sty.HOME, size=28, cornerRadiusTopLeft=3,
                                                cornerRadiusTopRight=3).encode(
                x=x, y=alt.Y("home_win_pct:Q", title="Home win %", scale=alt.Scale(domain=[0, 100])),
                tooltip=[alt.Tooltip("season_label:O", title="Season"),
                         alt.Tooltip("home_win_pct:Q", title="Home win %", format=".1f"),
                         alt.Tooltip("games:Q", title="Games", format=",")])
            sty.show_chart(win.properties(title="Home win % by season", height=sty.CHART_HEIGHT))
        st.caption("Seasons 2020 and 2021 are left out, so 2019 is followed directly by 2022.")
        table = by_season[["season", "games", "home_win_pct", "draw_pct", "away_win_pct", "home_ppg",
                           "away_ppg", "home_road_gap", "goal_diff", "home_ppg_change"]].rename(
            columns={"season": "Season", "games": "Games", "home_win_pct": "Home win %",
                     "draw_pct": "Draw %", "away_win_pct": "Away win %", "home_ppg": "Home PPG",
                     "away_ppg": "Away PPG", "home_road_gap": "Home-road gap",
                     "goal_diff": "Goal diff.", "home_ppg_change": "Home PPG change"})
        sty.details(table, [(q.OVERVIEW_TOTALS, params), (q.OVERVIEW_BY_SEASON, params)])

# ------------------------------------------------------------------ travel
with tab_travel:
    distance = run_query(q.TRAVEL_DISTANCE, params)
    sty.answer_card("Do home teams do better when the away team has travelled far?",
                    ins.compare_groups(distance, "distance_band", selection_ppg)
                    if not distance.empty else None, scope())
    if distance.empty:
        no_games()
    else:
        sty.show_chart(sty.dot_interval_chart(
            distance, "distance_band", "Home points per game by away travel distance",
            reference=selection_ppg, y_title="Away team travel"))
        st.caption(sty.HOW_TO_READ + " Travel is the great-circle distance from the away team's "
                   "home stadium that season to the game stadium.")
        sty.details(sty.group_table(distance, "distance_band", "Distance"),
                    [(q.TRAVEL_DISTANCE, params)])

# ------------------------------------------------------------------ time zones
with tab_tz:
    tz = run_query(q.TIME_ZONES, params)
    if not tz.empty:
        tz["dir_order"] = tz["travel_direction"].map({d: i for i, d in enumerate(sty.DIRECTIONS)})
        tz = tz.sort_values(["time_zones_crossed", "dir_order"]).reset_index(drop=True)
        tz["group"] = tz.apply(
            lambda r: "0 · same zone" if r["time_zones_crossed"] == 0 else
            f"{int(r['time_zones_crossed'])} · {r['travel_direction']}", axis=1)
        # For the card sentences: "2 time zones westward"
        tz["sentence"] = tz.apply(
            lambda r: "same time zone" if r["time_zones_crossed"] == 0 else
            f"{int(r['time_zones_crossed'])} time zone{'s' if r['time_zones_crossed'] > 1 else ''} "
            f"{r['travel_direction']}", axis=1)
    sty.answer_card("Are home results different when the away team crossed time zones, "
                    "and does the direction matter?",
                    ins.compare_groups(tz, "sentence", selection_ppg) if not tz.empty
                    else None, scope())
    if tz.empty:
        no_games()
    else:
        sty.show_chart(sty.dot_interval_chart(
            tz, "group", "Home points per game by time zones crossed and direction",
            reference=selection_ppg, y_title="Zones crossed · direction",
            labels=tz["group"], shape_col="travel_direction", dot_color=sty.REFERENCE))
        st.caption(sty.HOW_TO_READ + " Marker shape shows the direction: circle eastward (the "
                   "local clock is ahead of the away team's body clock), triangle westward, "
                   "square same zone. Direction comes from the UTC offsets at kickoff, so "
                   "daylight saving time is applied.")
        tz_table = tz[["time_zones_crossed", "travel_direction", "games", "home_win_pct",
                       "draw_pct", "away_win_pct", "home_ppg", "ppg_ci95", "goal_diff"]].rename(
            columns={"time_zones_crossed": "Time zones", "travel_direction": "Direction",
                     **sty.GROUP_COLUMNS})
        sty.details(tz_table, [(q.TIME_ZONES, params)])

# ------------------------------------------------------------------ altitude
with tab_altitude:
    altitude = run_query(q.ALTITUDE, params)
    sty.answer_card("Is the home edge larger when the game is played at high altitude?",
                    ins.compare_groups(altitude, "altitude_group", selection_ppg)
                    if not altitude.empty else None, scope())
    if altitude.empty:
        no_games()
    else:
        sty.show_chart(sty.dot_interval_chart(
            altitude, "altitude_group", "Home points per game by altitude difference",
            reference=selection_ppg, y_title="Altitude difference"))
        st.caption(sty.HOW_TO_READ + " Only Colorado (about 1,590 m) and Real Salt Lake (about "
                   "1,350 m) play high above sea level. Altitude difference = game stadium minus "
                   "the away team's home stadium.")
        sty.details(sty.group_table(altitude, "altitude_group", "Altitude group"),
                    [(q.ALTITUDE, params)])

    st.markdown("**Home-road gap per team.** Comparing each team's home PPG with its own away PPG "
                "takes most of team strength out. (Season filter applies; team filter does not.)")
    gaps = run_query(q.TEAM_GAPS, params)
    if not gaps.empty:
        gaps["group"] = gaps["team_name"].map(
            lambda t: "Colorado and Real Salt Lake" if t in ("Colorado Rapids", "Real Salt Lake")
            else "Other teams")
        bars = alt.Chart(gaps).mark_bar(cornerRadiusTopRight=3, cornerRadiusBottomRight=3).encode(
            y=alt.Y("team_name:N", sort=list(gaps["team_name"]), title=None,
                    axis=alt.Axis(labelOverlap=False, labelLimit=220)),
            x=alt.X("home_road_gap:Q", title="Home PPG − away PPG"),
            color=alt.Color("group:N", title=None,
                            scale=alt.Scale(domain=["Colorado and Real Salt Lake", "Other teams"],
                                            range=[sty.HIGHLIGHT, sty.NEUTRAL])),
            tooltip=[alt.Tooltip("gap_rank:Q", title="Rank"), alt.Tooltip("team_name:N", title="Team"),
                     alt.Tooltip("games:Q", title="Games", format=","),
                     alt.Tooltip("home_ppg:Q", title="Home PPG", format=".2f"),
                     alt.Tooltip("away_ppg:Q", title="Away PPG", format=".2f"),
                     alt.Tooltip("home_road_gap:Q", title="Gap", format=".2f"),
                     alt.Tooltip("home_elevation_m:Q", title="Home elevation (m)", format=",.0f")])
        layers = [bars]
        if team_id is not None and team_choice in set(gaps["team_name"]):
            sel = gaps[gaps["team_name"] == team_choice]
            layers.append(alt.Chart(sel).mark_bar(fill=None, stroke=sty.TEXT, strokeWidth=2).encode(
                y=alt.Y("team_name:N", sort=list(gaps["team_name"])), x="home_road_gap:Q"))
        sty.show_chart(alt.layer(*layers).properties(
            title="Home-road gap by team (largest first)", height=26 * len(gaps) + 40))
        st.caption("Teams that joined recently (for example San Diego FC) have few games, so their "
                   "gap is less reliable." + ("" if team_id is None else
                                             f" Outlined: {team_choice}."))
        sty.details(gaps[["gap_rank", "team_name", "games", "home_games", "home_ppg", "away_ppg",
                          "home_road_gap", "home_elevation_m"]].rename(columns={
            "gap_rank": "Rank", "team_name": "Team", "games": "Games", "home_games": "Home games",
            "home_ppg": "Home PPG", "away_ppg": "Away PPG", "home_road_gap": "Home-road gap",
            "home_elevation_m": "Elevation m"}), [(q.TEAM_GAPS, params)])

# ------------------------------------------------------------------ weather (outdoor)
with tab_weather:
    w_totals = run_query(q.WEATHER_TOTALS, params).iloc[0]
    measure = st.session_state.get("weather_measure") or "Temperature"
    weather_sql = q.weather_query(measure)
    weather = run_query(weather_sql, params) if w_totals["outdoor_games"] else pd.DataFrame()
    outdoor_ppg = float(w_totals["outdoor_ppg_exact"]) if w_totals["outdoor_games"] else None
    sty.answer_card("Is the home edge different in heat, cold, rain or wind?",
                    ins.compare_groups(weather, "band", outdoor_ppg) if not weather.empty
                    else None, scope(outdoor=True))
    if not w_totals["outdoor_games"]:
        no_games()
    else:
        c = st.columns(4)
        c[0].metric("Outdoor games", f"{int(w_totals['outdoor_games']):,}")
        c[1].metric("Roofed games left out", f"{int(w_totals['roofed_games']):,}")
        c[2].metric("Avg. kickoff temperature", f"{w_totals['avg_temp_c']:.1f} °C")
        c[3].metric("Games with rain", f"{int(w_totals['wet_games']):,}")
        st.segmented_control("Weather measure", list(q.WEATHER_BANDS), default="Temperature",
                             key="weather_measure", required=True)
        sty.show_chart(sty.dot_interval_chart(
            weather, "band", f"Home points per game by {measure.lower()} at kickoff",
            reference=outdoor_ppg, y_title=measure, reference_label="Outdoor average"))
        st.caption(sty.HOW_TO_READ + " Here the dashed line is the average of all outdoor games "
                   "in the selection. Weather is the ERA5 grid estimate for the kickoff hour at "
                   "the stadium's location, not a reading at the stadium.")
        sty.details(sty.group_table(weather, "band", measure),
                    [(q.WEATHER_TOTALS, params), (weather_sql, params)])

# ------------------------------------------------------------------ team explorer
with tab_team:
    st.caption(f"Showing {season_text} · home and away games")
    if team_id is None:
        st.info("Choose a team in the sidebar to see its home and away record and every game.")
        gaps = run_query(q.TEAM_GAPS, params)
        sty.show_table(gaps[["gap_rank", "team_name", "games", "home_games", "home_ppg", "away_ppg",
                             "home_road_gap"]].rename(columns={
            "gap_rank": "Rank", "team_name": "Team", "games": "Games", "home_games": "Home games",
            "home_ppg": "Home PPG", "away_ppg": "Away PPG", "home_road_gap": "Home-road gap"}))
        sty.details(None, [(q.TEAM_GAPS, params)], label="Details: SQL")
    else:
        per_season = run_query(q.TEAM_BY_SEASON, params)
        if per_season.empty:
            no_games()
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
            chart = alt.Chart(per_season).mark_line(strokeWidth=2.5,
                                                    point=alt.OverlayMarkDef(size=70)).encode(
                x=alt.X("season_label:O", title="Season", axis=alt.Axis(labelAngle=0)),
                y=alt.Y("ppg:Q", title="Points per game", scale=alt.Scale(domain=[0, 3])),
                color=alt.Color("side:N", title=None,
                                scale=alt.Scale(domain=["Home games", "Away games"],
                                                range=[sty.HOME, sty.AWAY])),
                tooltip=[alt.Tooltip("season_label:O", title="Season"), alt.Tooltip("side:N", title=""),
                         alt.Tooltip("games:Q", title="Games"),
                         alt.Tooltip("ppg:Q", title="PPG", format=".2f"),
                         alt.Tooltip("goal_diff:Q", title="Goal diff.", format="+.2f")])
            sty.show_chart(chart.properties(title=f"{team_choice}: points per game, home and away",
                                            height=300))
            sty.details(per_season[["season", "venue", "games", "ppg", "goal_diff"]].rename(columns={
                "season": "Season", "venue": "Venue", "games": "Games", "ppg": "PPG",
                "goal_diff": "Goal diff."}), [(q.TEAM_BY_SEASON, params), (q.TEAM_GAPS, params)])

            games = run_query(q.TEAM_GAMES, params)
            st.markdown(f"**All {len(games)} games of {team_choice}, {season_text}** "
                        "(travel, time zones and altitude are the away team's trip; temperature "
                        "only for outdoor stadiums)")
            sty.show_table(games.rename(columns={
                "date_local": "Date (local)", "season": "Season", "venue": "Venue",
                "opponent": "Opponent", "stadium": "Stadium", "score": "Score", "result": "Result",
                "away_travel_km": "Away km", "away_time_zones": "Time zones",
                "away_direction": "Direction", "away_altitude_diff_m": "Altitude diff. m",
                "temp_c_outdoor": "Temp. °C"}), height=420)
            sty.details(None, [(q.TEAM_GAMES, params)], label="Details: SQL")
