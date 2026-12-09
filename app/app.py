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
from pathlib import Path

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
ALL_TEAMS = "All teams"
NO_TEAM = "Choose a team"      # Team explorer default (it has no "All teams" option)


# The sidebar host team ("host_team") and the Team explorer team ("explorer_team") are
# two widgets, so they cannot share a key; these callbacks keep them in sync. Callbacks
# run before the script, so they may set the other widget's state. "All teams" in the
# sidebar <-> the explorer's default "Choose a team".
def sync_from_host():
    """Sidebar changed: the explorer shows the same team (or its default)."""
    host = st.session_state["host_team"]
    st.session_state["explorer_team"] = NO_TEAM if host == ALL_TEAMS else host


def sync_from_explorer():
    """Explorer changed: the sidebar filters to the same team (or all teams)."""
    team = st.session_state["explorer_team"]
    st.session_state["host_team"] = ALL_TEAMS if team == NO_TEAM else team


def sync_from_scatter():
    """Click on a dot in the explorer scatter: pick that team in both widgets."""
    try:
        picked = st.session_state["team_scatter"]["selection"]["pick"][0]["team_name"]
    except (KeyError, IndexError, TypeError):
        return
    if picked in team_ids:
        st.session_state["explorer_team"] = picked
        st.session_state["host_team"] = picked


def show_all_teams():
    """Banner button callback: reset the host team (runs before the sidebar is drawn)."""
    st.session_state["host_team"] = ALL_TEAMS
    sync_from_host()


with st.sidebar:
    st.header("Filters")
    season_from, season_to = st.select_slider(
        "Seasons", options=seasons, value=(seasons[0], seasons[-1]),
        help="2020 and 2021 (COVID seasons) are not part of the data.")
    team_choice = st.selectbox(
        "Host team", [ALL_TEAMS] + team_names, key="host_team", on_change=sync_from_host,
        help="Limits the Overview, Travel, Time zones, Altitude and Weather tabs to the games "
             "this team hosted.")
    st.divider()
    st.caption("MLS regular season 2017–2025 (no 2020–21). Data: American Soccer Analysis; "
               "weather: Open-Meteo (ERA5, CC BY 4.0). Live queries, read-only login.")

team_id = None if team_choice == ALL_TEAMS else team_ids[team_choice]
params = {"season_from": season_from, "season_to": season_to, "team": team_id}
params_all = {**params, "team": None}          # same seasons, all teams


def seasons_text(first, last):
    return f"{first}–{last}" if first != last else f"{first}"


season_text = seasons_text(season_from, season_to)
# With a host team: the seasons in which it actually has home games in the range
# (Austin FC with 2017-2025 selected: 2022-2025).
host_games = 0
host_season_text = season_text
if team_id is not None:
    hs = run_query(q.HOST_SEASONS, params).iloc[0]
    host_games = int(hs["home_games"])
    if host_games:
        host_season_text = seasons_text(int(hs["first_season"]), int(hs["last_season"]))


def scope(outdoor=False, extra=None):
    """Small grey line under each tab heading: what the numbers cover."""
    parts = [f"Showing {season_text if team_id is None else host_season_text}",
             "all games" if team_id is None else f"games hosted by {team_choice}"]
    if outdoor:
        parts.append("outdoor stadiums only")
    if extra:
        parts.append(extra)
    return " · ".join(parts)


@st.cache_data(show_spinner=False)
def regression_results():
    """Fixed results of scripts/analysis_regression.py (all seasons), not a live query."""
    path = Path(__file__).resolve().parent.parent / "notes" / "regression_report.txt"
    return ins.parse_regression(path.read_text()) if path.exists() else {}


def chart_title(all_teams, host):
    """Chart title: the all-teams wording, or with a host team the host wording with
    {team} filled in."""
    return all_teams if team_id is None else host.format(team=team_choice)


st.title("MLS Home Advantage")
st.markdown("How much of the home team's edge goes with the conditions the **away team** faces: "
            "travel distance, time zones, altitude and weather at kickoff?")

# Selection banner, visible on every tab: a slim pill for all teams, a bordered
# banner that stands out when one host team is selected
if team_id is None:
    sty.selection_banner(f"All teams · {season_text}", filtered=False)
else:
    sty.selection_banner(f"Host team: {team_choice} · {host_season_text} · "
                         f"{host_games:,} home games" if host_games else
                         f"Host team: {team_choice} · no home games in {season_text}",
                         filtered=True, on_reset=show_all_teams)

totals = run_query(q.OVERVIEW_TOTALS, params).iloc[0]
has_games = bool(totals["games"])
selection_ppg = float(totals["ppg_exact"]) if has_games else None
# "How to read" line on scale (home games per team and season in the selection)
scale_note = ins.scale_sentence(totals["games"], totals["team_seasons"]) if has_games else None
scale_how = f"\n\n{scale_note}" if scale_note else ""

def tz_groups(tz):
    """Time-zone rows in display order with an axis label ('2 · westward') and a
    sentence label ('2 time zones westward') for the answer card."""
    if tz.empty:
        return tz
    tz = tz.copy()
    tz["dir_order"] = tz["travel_direction"].map({d: i for i, d in enumerate(sty.DIRECTIONS)})
    tz = tz.sort_values(["time_zones_crossed", "dir_order"]).reset_index(drop=True)
    tz["group"] = tz.apply(
        lambda r: "0 · same zone" if r["time_zones_crossed"] == 0 else
        f"{int(r['time_zones_crossed'])} · {r['travel_direction']}", axis=1)
    tz["sentence"] = tz.apply(
        lambda r: "same time zone" if r["time_zones_crossed"] == 0 else
        f"{int(r['time_zones_crossed'])} time zone{'s' if r['time_zones_crossed'] > 1 else ''} "
        f"{r['travel_direction']}", axis=1)
    return tz


# ------------------------------------------------------------------ explorer team
# The team shown in the Team explorer. Kept in sync with the sidebar host team by
# the callbacks above; on the first run it starts from the sidebar's value.
if "explorer_team" not in st.session_state:
    st.session_state["explorer_team"] = team_choice if team_id is not None else NO_TEAM
explorer_name = st.session_state.get("explorer_team", NO_TEAM)
explorer_id = team_ids.get(explorer_name)

# ------------------------------------------------------------------ tabs
TABS = ["Findings", "Overview", "Travel", "Time zones", "Altitude", "Weather (outdoor)", "Map",
        "Team explorer"]


def open_tab(label):
    """Button callback: switch to another tab (runs before the tabs are drawn)."""
    st.session_state["main_tab"] = label


(tab_findings, tab_overview, tab_travel, tab_tz, tab_altitude, tab_weather, tab_map,
 tab_team) = st.tabs(TABS, key="main_tab", on_change="rerun")

# ------------------------------------------------------------------ findings
with tab_findings:
    st.markdown("### Main findings")
    st.caption(f"Showing {season_text} · all teams (the host team filter does not apply here)")
    f_season = run_query(q.OVERVIEW_BY_SEASON, params_all)
    if f_season.empty:
        no_games()
    else:
        f_totals = run_query(q.OVERVIEW_TOTALS, params_all).iloc[0]
        f_ref = float(f_totals["ppg_exact"])
        f_distance = run_query(q.TRAVEL_DISTANCE, params_all)
        f_tz = tz_groups(run_query(q.TIME_ZONES, params_all))
        f_card = ins.altitude_card(run_query(q.TEAM_GAPS, params_all),
                                   run_query(q.ALTITUDE_VISITS, params_all), f_totals,
                                   regression_results())
        f_wtot = run_query(q.WEATHER_TOTALS, params_all).iloc[0]
        f_out = float(f_wtot["outdoor_ppg_exact"]) if f_wtot["outdoor_games"] else None
        f_weather = {m: run_query(q.weather_query(m), params_all) if f_out is not None
                     else pd.DataFrame() for m in q.WEATHER_BANDS}
        f_rain = f_weather["Rain"]
        reg = regression_results()

        # Answer to the research question first, from the same rules as the cards below
        headline = ins.findings_headline(
            f_season,
            [("Travel distance", "Travel distance", f_distance, "distance_band", f_ref),
             ("time zones", "Time zones", f_tz, "sentence", f_ref)]
            + [("weather", m, f_weather[m], "band", f_out) for m in q.WEATHER_BANDS],
            f_card, reg, all_seasons=(season_from, season_to) == (seasons[0], seasons[-1]))
        with st.container(border=True, key="findings_headline"):
            st.markdown("**In short:** " + " ".join(headline))

        trend = ins.trend_direction(f_season)
        findings = [
            ("Home edge over time", " ".join(ins.trend_sentences(f_season)[:2]
                                             + [ins.win_share_sentence(f_season)]), "Overview",
             (f"home-road gap {trend}", "gray")),
            ("Travel distance",
             ins.first_sentence(ins.compare_groups(f_distance, "distance_band", f_ref)), "Travel",
             ins.group_status(f_distance, f_ref)),
            ("Time zones", ins.first_sentence(ins.compare_groups(f_tz, "sentence", f_ref)),
             "Time zones", ins.group_status(f_tz, f_ref)),
            ("Altitude", ins.altitude_finding(f_card), "Altitude",
             f_card["status"] if f_card else "few"),
            ("Rain", ins.rain_finding(f_rain, f_out) if f_out is not None else None,
             "Weather (outdoor)", ins.rain_status(f_rain, f_out) if f_out is not None else "few"),
        ]
        for i, (title, text, target, status) in enumerate(findings):
            if not text:
                continue
            with st.container(border=True):
                left, right = st.columns([5, 1], vertical_alignment="center")
                with left:
                    sty.badge(status)
                    st.markdown(f"**{title}.** {text}")
                if target:
                    right.button(f"Open {target.split(' (')[0]}", key=f"go_{i}",
                                 on_click=open_tab, args=(target,), type="secondary")
        st.caption(ins.CAVEAT + " Each finding uses the same rules as the answer card in its tab.")

        # Regression: fixed results of analysis_regression.py (all seasons), not a live query
        models = [m for m in ins.REGRESSION_MODELS if reg.get(m)]
        if models:
            st.markdown("#### With team strength held equal")
            names = {ins.REGRESSION_MODELS[m]: m for m in models}
            choice = st.segmented_control("Model", list(names), default=list(names)[0],
                                          key="reg_model", required=True)
            model = names.get(choice, models[0])
            with st.container(border=True, key="regression_card"):
                sty.badge(("fixed value, all seasons", "gray"))
                st.markdown("**How much the conditions tell us.** "
                            + ins.regression_sentence(reg, model) + " " + ins.REGRESSION_VS_GROUPS)
            sty.chart_heading(
                f"Regression coefficients: {ins.REGRESSION_MODELS[model].lower()}",
                how="Each dot is the change in home points per game that goes with one unit of "
                    "the condition, with team strength (season points per game of both teams) "
                    "and season held equal; the line is the 95% interval. Green: the interval "
                    "excludes 0. Weather terms compare with all other outdoor games.\n\n"
                    "Not shown: home and away team strength and the season dummies (other "
                    "units).\n\nCaveats from the report: about 9 condition variables are "
                    "tested per model, so one can pass p < 0.05 by chance alone. The altitude "
                    "terms only vary in games with Colorado or Real Salt Lake, so they cannot "
                    "separate altitude from other traits of these two teams. This is "
                    "correlation, not causation: rest days, schedule and roster rotation are "
                    "not controlled for. Fixed values for all seasons 2017–2025 from "
                    "scripts/analysis_regression.py; the season filter does not change them.")
            rows = ins.regression_rows(reg, model)
            sty.show_chart(sty.coefficient_chart(rows), key="regression_chart")
            with st.expander("Details: regression table (from notes/regression_report.txt)"):
                sty.show_table(rows.drop(columns=["variable"]).rename(columns={
                    "label": "Condition", "coef": "Change in home PPG", "low": "Interval from",
                    "high": "Interval to", "p": "p-value", "clear": "Excludes 0"}),
                    config={c: st.column_config.NumberColumn(format="%.3f") for c in
                            ("Change in home PPG", "Interval from", "Interval to", "p-value")})
                st.caption(f"Model {model}: {reg[model]['n']:,} games, R-squared "
                           f"{reg[model]['r2']:.3f}. Source: scripts/analysis_regression.py "
                           "(statsmodels, robust HC1 errors), not a live query.")


# ------------------------------------------------------------------ overview
with tab_overview:
    by_season = run_query(q.OVERVIEW_BY_SEASON, params)
    st.markdown("### How large is the home edge, and how has it changed?")
    st.caption(scope())
    if not has_games:
        no_games()
    else:
        with st.container(border=True):
            host = None if team_id is None else team_choice
            # won/drew/lost first (PPG translated), then the trend
            st.markdown(" ".join([ins.results_sentence(totals, host)]
                                 + ins.trend_sentences(by_season, host, after_results=True)))
        first, last = by_season.iloc[0], by_season.iloc[-1]
        gap_change = float(last["home_road_gap"]) - float(first["home_road_gap"])
        # All teams: home-road gap. One host team: its home PPG minus its visitors' PPG in
        # the same games (not the team's own home-road gap, see the Team explorer).
        gap_name = "Home-road gap" if team_id is None else "Home minus visitors"
        c = st.columns(4)
        c[0].metric("Games", f"{int(totals['games']):,}")
        c[1].metric("Home PPG", f"{totals['home_ppg']:.2f}")
        c[2].metric("Away PPG" if team_id is None else "Visitors' PPG",
                    f"{totals['away_ppg']:.2f}")
        c[3].metric(gap_name, ins.num(totals["home_road_gap"]),
                    delta=(f"from {ins.num(first['home_road_gap'])} in {int(first['season'])}"
                           if len(by_season) > 1 else None),
                    delta_color="off",
                    delta_arrow=("off" if abs(gap_change) < 0.005 else
                                 "down" if gap_change < 0 else "up"),
                    help=("Home PPG minus away PPG." if team_id is None else
                          f"{team_choice}'s home PPG minus its visitors' PPG in the same games. "
                          "Its home-road gap (home PPG minus its own away PPG) is in the Team "
                          "explorer.") + " The small line shows the value in the first season of "
                         "the selection.")
        sty.chart_heading(
            chart_title("Home and away points per game by season",
                        "{team}: home and visitors' points per game by season"),
            subtitle="The axis does not start at 0.",
            how="PPG = points per game (3 win, 1 draw, 0 loss). "
                + ("Away PPG: the visiting teams' points in the same games. " if team_id is None
                   else f"Visitors' PPG: the points of the teams visiting {team_choice} in the "
                        "same games. ")
                + "The shaded band between the lines is "
                + ("the home-road gap" if team_id is None else "home minus visitors")
                + ": green where home is higher, coral where "
                + ("away teams" if team_id is None else "visitors") + " earned more."
                + " Seasons 2020 and 2021 (COVID) are not in the data." + scale_how)
        sty.show_chart(sty.season_chart(
            by_season, home_label="Home team" if team_id is None else team_choice,
            away_label="Away team" if team_id is None else "Visitors", gap_label=gap_name))
        table = by_season[["season", "games", "home_win_pct", "draw_pct", "away_win_pct", "home_ppg",
                           "away_ppg", "home_road_gap", "goal_diff", "home_ppg_change"]].rename(
            columns={"season": "Season", "games": "Games", "home_win_pct": "Home win %",
                     "draw_pct": "Draw %", "away_win_pct": "Away win %", "home_ppg": "Home PPG",
                     "away_ppg": "Away PPG" if team_id is None else "Visitors' PPG",
                     "home_road_gap": gap_name, "goal_diff": "Goal diff.",
                     "home_ppg_change": "PPG change"})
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
        sty.chart_heading(
            chart_title("Home points per game by away travel distance",
                        "{team}: home points per game by the visitors' travel distance"),
            how=sty.HOW_TO_READ + "\n\nTravel is the great-circle distance from the away "
                "team's home stadium that season to the game stadium." + scale_how)
        sty.show_chart(sty.dot_interval_chart(
            distance, "distance_band", reference=selection_ppg, y_title="Away team travel"))
        sty.details(sty.group_table(distance, "distance_band", "Distance"),
                    [(q.TRAVEL_DISTANCE, params)])

# ------------------------------------------------------------------ time zones
with tab_tz:
    tz = tz_groups(run_query(q.TIME_ZONES, params))
    sty.answer_card("Does crossing time zones matter?",
                    ins.compare_groups(tz, "sentence", selection_ppg) if not tz.empty
                    else None, scope())
    if tz.empty:
        no_games()
    else:
        sty.chart_heading(
            chart_title("Home points per game by time zones crossed and direction",
                        "{team}: home points per game by time zones the visitors crossed"),
            how=sty.HOW_TO_READ + "\n\nMarker shape shows the direction the away team "
                "travelled: circle eastward (the local clock is ahead of the away team's body "
                "clock), triangle westward, square same zone. Direction comes from the UTC "
                "offsets at kickoff, so daylight saving time is applied." + scale_how)
        sty.show_chart(sty.dot_interval_chart(
            tz, "group", reference=selection_ppg, y_title="Zones crossed · direction",
            labels=tz["group"], shape_col="travel_direction", dot_color=sty.REFERENCE))
        tz_table = tz[["time_zones_crossed", "travel_direction", "games", "home_win_pct",
                       "draw_pct", "away_win_pct", "home_ppg", "ppg_ci95", "goal_diff"]].rename(
            columns={"time_zones_crossed": "Time zones", "travel_direction": "Direction",
                     **sty.GROUP_COLUMNS})
        sty.details(tz_table, [(q.TIME_ZONES, params)])

# ------------------------------------------------------------------ altitude
with tab_altitude:
    st.markdown("### Is the home edge larger when the game is played at high altitude?")
    st.caption(f"Showing {season_text} · answer and team chart: all teams"
               + ("" if team_id is None else
                  f" · group chart: games hosted by {team_choice}"))
    if not has_games:
        no_games()
    else:
        gaps_all = run_query(q.TEAM_GAPS, params)
        visits = run_query(q.ALTITUDE_VISITS, params_all)
        league = run_query(q.OVERVIEW_TOTALS, params_all).iloc[0]
        card = ins.altitude_card(gaps_all, visits, league, regression_results())
        with st.container(border=True):
            st.markdown(ins.altitude_markdown(card) if card else
                        "Colorado or Real Salt Lake played no games in this season range.")
        if card:
            with st.expander("More detail: strength-adjusted check and possible explanations"):
                st.markdown(ins.altitude_detail_markdown(card))

        teams_rows = gaps_all[gaps_all["team_name"].isin(sty.ALTITUDE_TEAMS)][
            ["team_name", "home_ppg", "away_ppg", "games", "home_road_gap"]].rename(
            columns={"team_name": "name", "home_road_gap": "gap"})
        league_row = pd.DataFrame({"name": ["League average"], "home_ppg": [league["home_ppg"]],
                                   "away_ppg": [league["away_ppg"]],
                                   "games": [int(league["games"])],
                                   "gap": [league["home_road_gap"]]})
        sty.chart_heading(
            "Home and away points per game: altitude teams and league",
            how="Green: home points per game; coral: away points per game. The label on the "
                "right is the home-road gap (home minus away). Each team plays as many home as "
                "away games, so a team that is weaker overall has lower values on both sides.")
        sty.show_chart(sty.home_away_dumbbell(
            pd.concat([teams_rows, league_row], ignore_index=True)))
        sty.details(gaps_all[gaps_all["team_name"].isin(sty.ALTITUDE_TEAMS)][
            ["gap_rank", "team_name", "games", "home_ppg", "away_ppg", "home_road_gap", "all_ppg",
             "away_rank", "home_elevation_m"]].astype({"gap_rank": "Int64", "away_rank": "Int64"})
            .rename(columns={
                "gap_rank": "Rank", "team_name": "Team", "games": "Games", "home_ppg": "Home PPG",
                "away_ppg": "Away PPG", "home_road_gap": "Gap", "all_ppg": "All PPG",
                "away_rank": "Away rank", "home_elevation_m": "Elevation m"}),
            [(q.TEAM_GAPS, params), (q.ALTITUDE_VISITS, params_all),
             (q.OVERVIEW_TOTALS, params_all)], label="Details: altitude teams (table and SQL)")

        altitude = run_query(q.ALTITUDE, params)
        sty.chart_heading(
            chart_title("Home points per game by altitude difference",
                        "{team}: home points per game by the visitors' altitude difference"),
            how=sty.HOW_TO_READ + "\n\nOnly Colorado (about 1,590 m) and Real Salt Lake (about "
                "1,350 m) play high above sea level. Altitude difference = game stadium minus "
                "the away team's home stadium." + scale_how)
        sty.show_chart(sty.dot_interval_chart(
            altitude, "altitude_group", reference=selection_ppg, y_title="Altitude difference"))
        sty.details(sty.group_table(altitude, "altitude_group", "Altitude group"),
                    [(q.ALTITUDE, params)], label="Details: altitude groups (table and SQL)")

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
        st.caption(f"{int(w_totals['outdoor_games']):,} outdoor games "
                   f"({int(w_totals['roofed_games']):,} roofed games left out) · average kickoff "
                   f"temperature {ins.num(w_totals['avg_temp_c'], '.1f')} °C · "
                   f"{int(w_totals['wet_games']):,} games with rain")
        st.segmented_control("Weather measure", list(q.WEATHER_BANDS), default="Temperature",
                             key="weather_measure", required=True)
        sty.chart_heading(
            chart_title(f"Home points per game by {measure.lower()} at kickoff",
                        "{team}: home points per game by " + measure.lower() + " at kickoff"),
            how=sty.HOW_TO_READ + "\n\nHere the dashed line is the average of all outdoor "
                "games in the selection. Weather is the ERA5 grid estimate for the kickoff hour "
                "at the stadium's location, not a reading at the stadium." + scale_how)
        sty.show_chart(sty.dot_interval_chart(
            weather, "band", reference=outdoor_ppg, y_title=measure,
            reference_label="Outdoor average"))
        sty.details(sty.group_table(weather, "band", measure),
                    [(q.WEATHER_TOTALS, params), (weather_sql, params)])

# ------------------------------------------------------------------ map
with tab_map:
    stadiums = run_query(q.MAP_STADIUMS, params)
    sty.answer_card("At which stadiums is the home-road gap largest?",
                    ins.map_sentences(stadiums) if has_games else None, scope())
    if stadiums.empty:
        no_games()
    else:
        # arcs: away trips of the host team (the sidebar and the Team explorer stay in sync)
        trips = run_query(q.MAP_TRIPS, params) if team_id is not None else None
        show_trips = trips is not None and not trips.empty
        # Title line: what the circles cover and whose arcs are shown
        stadium_text = (f"all games {season_text}" if team_id is None else
                        f"games hosted by {team_choice} {host_season_text}")
        if show_trips:
            arc_text = f"away trips of {team_choice} (host team)"
        elif team_id is not None:
            arc_text = f"{team_choice} has no away games in {season_text}"
        else:
            arc_text = "choose a host team to see its away trips"
        st.markdown(f"**Stadiums:** {stadium_text} · **Arcs:** {arc_text}")
        deck, gap_legend = sty.stadium_map(stadiums, trips, team_choice)
        st.html(sty.map_legend_html(gap_legend, int(stadiums["games"].max()),
                                    team_choice if show_trips else None))
        st.pydeck_chart(deck, height=560)
        st.caption("Gap at the stadium: home PPG there minus the home team's away PPG in the "
                   "selected seasons. Colour steps: quarters of the stadiums with enough games "
                   "(with fewer than four, one colour per value). Arcs: away trips of the host team "
                   "(set in the sidebar, in the Team explorer or by clicking a dot in its chart), "
                   "one arc per stadium visited, drawn from the team's most recent home base; the "
                   "distance is the actual trip. Hover a circle or arc for details.")
        table = stadiums.drop(columns=["stadium_id", "latitude", "longitude"]).rename(columns={
            "stadium": "Stadium", "city": "City", "home_team": "Home team", "games": "Games",
            "home_ppg": "Home PPG", "team_away_ppg": "Team away PPG", "gap": "Gap"})
        queries = [(q.MAP_STADIUMS, params)]
        if trips is not None:
            queries.append((q.MAP_TRIPS, params))
        sty.details(table, queries)
        if show_trips:
            sty.details(trips.assign(seasons=trips["seasons"].map(ins.season_list))[
                ["destination", "destination_city", "trips", "seasons", "avg_km", "away_ppg",
                 "origin"]].rename(columns={
                "destination": "Destination", "destination_city": "City", "trips": "Trips",
                "seasons": "Seasons", "avg_km": "Avg. km", "away_ppg": "Away PPG",
                "origin": "Arc from"}),
                label=f"Details: away trips of {team_choice}")

# ------------------------------------------------------------------ team explorer
with tab_team:
    st.markdown("### How does one team do at home and away?")
    gaps = run_query(q.TEAM_GAPS, params)
    n_ranked = int(gaps["ranked"].sum()) if not gaps.empty else 0
    few_rule = (f"Teams with fewer than {ins.MIN_GAMES} home games in these seasons are shown "
                "grey and not ranked." if n_ranked < len(gaps) else
                f"All {len(gaps)} teams are ranked (teams with fewer than {ins.MIN_GAMES} home "
                "games are only left out when other teams have more).")
    st.caption(f"Showing {season_text} · home and away games of every team · {few_rule}")
    shown = explorer_name if explorer_id is not None else None

    if gaps.empty:
        no_games()
    else:
        # Overview of all teams first; clicking a dot picks the team below
        sty.chart_heading(
            "Home vs away points per game by team",
            subtitle="Click a dot to open that team below.",
            how="Each dot is one team in the selected seasons. Dots further up and to the left "
                "have a larger home-road gap; the dashed lines mark equal home-road gaps. "
                "Amber: Colorado and Real Salt Lake. Hollow grey dots: fewer than "
                f"{ins.MIN_GAMES} home games, not ranked (for example a team that joined "
                "recently). Labelled: Colorado, Real Salt Lake, the chosen team and the two "
                "teams with the highest away and the highest home points per game.")
        sty.show_chart(sty.team_scatter(gaps, selected=shown),
                       key="team_scatter", on_select=sync_from_scatter, selection_mode="pick")
        with st.expander("Ranking: home-road gap by team (largest first)"):
            sty.show_chart(sty.gap_ranking(gaps, selected=shown))
        sty.details(gaps[["gap_rank", "team_name", "games", "home_games", "home_ppg", "away_ppg",
                          "home_road_gap", "home_elevation_m"]].astype({"gap_rank": "Int64"})
                    .rename(columns={
            "gap_rank": "Rank", "team_name": "Team", "games": "Games", "home_games": "Home games",
            "home_ppg": "Home PPG", "away_ppg": "Away PPG", "home_road_gap": "Gap",
            "home_elevation_m": "Elevation m"}), [(q.TEAM_GAPS, params)],
                    label="Details: all teams (table and SQL)")

    picker, _ = st.columns([1, 2])
    explorer_team = picker.selectbox("Team", [NO_TEAM] + team_names, key="explorer_team",
                                     on_change=sync_from_explorer,
                                     help="Also sets the host team in the sidebar.")
    ex_id = team_ids.get(explorer_team)
    ex_params = {**params, "team": ex_id}

    if ex_id is not None:
        row = gaps[gaps["team_id"] == ex_id]
        per_season = run_query(q.TEAM_BY_SEASON, ex_params)
        if row.empty or per_season.empty:
            no_games()
        else:
            r = row.iloc[0]
            ranked = bool(r["ranked"])
            c = st.columns(5)
            c[0].metric("Games", f"{int(r['games']):,}")
            c[1].metric("Home PPG", f"{r['home_ppg']:.2f}")
            c[2].metric("Away PPG", f"{r['away_ppg']:.2f}")
            c[3].metric("Home-road gap", ins.num(r["home_road_gap"]))
            c[4].metric("Gap rank", f"{int(r['gap_rank'])} of {n_ranked}" if ranked else "–",
                        help=None if ranked else
                        f"Not ranked: {int(r['home_games'])} home games in these seasons, fewer "
                        f"than {ins.MIN_GAMES}.")
            if not ranked:
                st.caption(f"{explorer_team} has {int(r['home_games'])} home games in "
                           f"{season_text}, fewer than {ins.MIN_GAMES}, so it is not ranked; "
                           "its gap is less reliable.")
            wide = per_season.pivot_table(index="season", columns="venue", values="ppg").reset_index()
            wide["games"] = per_season.groupby("season")["games"].sum().values
            wide = wide.rename(columns={"home": "home_ppg", "away": "away_ppg"}).dropna()
            sty.chart_heading(f"{explorer_team}: points per game by season",
                              subtitle="The axis does not start at 0.",
                              how="Green line: points per game in home games; coral: in away "
                                  "games. The band between them is green where the team earned "
                                  "more at home and coral where it earned more away.")
            sty.show_chart(sty.season_chart(wide, home_label="Home games", away_label="Away games",
                                            height=300))
            sty.details(per_season[["season", "venue", "games", "ppg", "goal_diff"]].rename(columns={
                "season": "Season", "venue": "Venue", "games": "Games", "ppg": "PPG",
                "goal_diff": "Goal diff."}), [(q.TEAM_BY_SEASON, ex_params), (q.TEAM_GAPS, params)])

            games = run_query(q.TEAM_GAMES, ex_params)
            st.markdown(f"**All {len(games)} games of {explorer_team}, {season_text}** "
                        "(Vis. = the visiting team's trip; temperature only at outdoor "
                        "stadiums)")
            # Season left out (the date has it); "–" where there is no outdoor temperature
            table = games.drop(columns=["season"])
            table["temp_c_outdoor"] = table["temp_c_outdoor"].map(
                lambda v: "–" if v is None or v != v else f"{float(v):.1f}")
            # Short headers so the table fits without scrolling; the full name is in the
            # header tooltip
            short = {"away_travel_km": ("Vis. km", "Visitor's trip (km)", "%,d"),
                     "away_time_zones": ("Vis. zones", "Visitor's time zones crossed", "%d"),
                     "away_direction": ("Vis. dir.", "Visitor's direction of travel", None),
                     "away_altitude_diff_m": ("Vis. alt. (m)",
                                              "Visitor's altitude difference (m): game stadium "
                                              "minus the visitor's home stadium", "%,d")}
            config = {name: (st.column_config.NumberColumn(name, help=help_text, format=fmt,
                                                           width="small") if fmt else
                             st.column_config.TextColumn(name, help=help_text, width="small"))
                      for name, help_text, fmt in short.values()}
            config["°C"] = st.column_config.TextColumn(
                "°C", help="Kickoff temperature (outdoor stadiums); – at roofed stadiums")
            sty.show_table(table.rename(columns={
                "date_local": "Date", "venue": "Venue", "opponent": "Opponent",
                "stadium": "Stadium", "score": "Score", "result": "Res.",
                **{col: v[0] for col, v in short.items()},
                "temp_c_outdoor": "°C"}), config=config, height=420)
            sty.details(None, [(q.TEAM_GAMES, ex_params)], label="Details: SQL")


# ------------------------------------------------------------------ footer (all tabs)
st.divider()
st.caption(ins.CAVEAT + " Live queries over a read-only login; numbers follow the filters.")
