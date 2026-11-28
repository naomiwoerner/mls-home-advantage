"""
Scripted smoke test of the Streamlit app with streamlit.testing.v1.AppTest.
It runs the real queries against the live database (Supabase) with the
read-only login, so it needs READONLY_DATABASE_URL in .env. Run from the
project folder:
    python3 tests/smoke_app.py           # one line per filter combination
    python3 tests/smoke_app.py --verbose # also every metric (per tab) and card

For each combination it checks that the app runs without an exception and that
a few key numbers match the expected values (EXPECTED below, the values in
notes/step7_changes.md and notes/step8_changes.md).
"""
import sys
from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parent.parent / "app" / "app.py")
COMBINATIONS = [
    ("all seasons, all teams", (2017, 2025), "All teams"),
    ("2024 only", (2024, 2024), "All teams"),
    ("host Colorado Rapids", (2017, 2025), "Colorado Rapids"),
    ("host Seattle Sounders FC", (2017, 2025), "Seattle Sounders FC"),
    ("San Diego FC 2017-2019", (2017, 2019), "San Diego FC"),
    ("host Austin FC", (2017, 2025), "Austin FC"),
]
WEATHER = ["Temperature", "Rain", "Wind"]

# (combination, tab label, metric label) -> expected value as shown
EXPECTED = {
    ("all seasons, all teams", "Overview", "Games"): "3,145",
    ("all seasons, all teams", "Overview", "Home PPG"): "1.72",
    ("all seasons, all teams", "Overview", "Away PPG"): "1.03",
    ("all seasons, all teams", "Overview", "Home-road gap"): "0.68",
    ("all seasons, all teams", "Weather (outdoor)", "Outdoor games"): "2,912",
    ("2024 only", "Overview", "Games"): "493",
    ("2024 only", "Overview", "Home PPG"): "1.59",
    ("2024 only", "Weather (outdoor)", "Games with rain"): "69",
    ("host Colorado Rapids", "Overview", "Games"): "119",
    ("host Colorado Rapids", "Overview", "Home PPG"): "1.61",
    ("host Colorado Rapids", "Team explorer", "Games"): "238",
    ("host Colorado Rapids", "Team explorer", "Home PPG"): "1.61",
    ("host Colorado Rapids", "Team explorer", "Away PPG"): "0.64",
    ("host Colorado Rapids", "Team explorer", "Home-road gap"): "0.97",
    ("host Colorado Rapids", "Team explorer", "Gap rank"): "1 of 30",
}
# Selection banner under the title (markdown, bold)
BANNER = {
    "all seasons, all teams": "**All teams · 2017–2025**",
    "2024 only": "**All teams · 2024**",
    "host Colorado Rapids": "**Host team: Colorado Rapids · 2017–2025 · 119 home games**",
    "host Austin FC": "**Host team: Austin FC · 2022–2025 · 68 home games**",
    "San Diego FC 2017-2019": "**Host team: San Diego FC · no home games in 2017–2019**",
}
# With a host team the scope lines show the seasons in which it has home games
SCOPE_SEASONS = {"host Austin FC": "Showing 2022–2025 · games hosted by Austin FC"}
# San Diego FC 2017-2019 has no games: every tab except Findings (all teams) shows
# "No games match".
NO_GAMES_TABS = {"San Diego FC 2017-2019": 7}
# Labels that must (not) appear in the Overview metrics
OVERVIEW_GAP_LABEL = {"all seasons, all teams": "Home-road gap",
                      "host Colorado Rapids": "Home minus visitors"}


def run(seasons, team, measure=None):
    at = AppTest.from_file(APP, default_timeout=120)
    at.run()
    at.sidebar.select_slider[0].set_value(seasons)
    at.sidebar.selectbox[0].set_value(team)
    at.run()
    if measure:
        at.session_state["weather_measure"] = measure
        at.run()
    return at


def metrics_by_tab(at):
    """[(tab label, metric label, value), ...] in page order."""
    return [(tab.label, m.label, m.value) for tab in at.tabs for m in tab.metric]


def cards(at):
    keys = ("average", "Too few", "earned", "In 20")
    return [(tab.label, m.value) for tab in at.tabs for m in tab.markdown
            if any(k in m.value for k in keys)]


def main(verbose):
    failures = 0

    def fail(msg):
        nonlocal failures
        failures += 1
        print(f"FAIL  {msg}")

    for name, seasons, team in COMBINATIONS:
        for measure in WEATHER:
            at = run(seasons, team, measure)
            if at.exception:
                fail(f"{name} / {measure}: {at.exception[0].message}")
                continue
            metrics = metrics_by_tab(at)
            found = {(tab, label): value for tab, label, value in metrics}
            if measure == "Temperature":
                for (combo, tab, label), want in EXPECTED.items():
                    if combo == name and found.get((tab, label)) != want:
                        fail(f"{name}: {tab} / {label} is {found.get((tab, label))}, expected {want}")
                if name in OVERVIEW_GAP_LABEL and (
                        "Overview", OVERVIEW_GAP_LABEL[name]) not in found:
                    fail(f"{name}: Overview has no metric '{OVERVIEW_GAP_LABEL[name]}'")
                markdown = [m.value for m in at.markdown]
                if name in BANNER and BANNER[name] not in markdown:
                    fail(f"{name}: banner {BANNER[name]!r} not found")
                if name in SCOPE_SEASONS:
                    captions = [c.value for c in at.caption]
                    n_scope = sum(c.startswith(SCOPE_SEASONS[name]) for c in captions)
                    wrong = [c for c in captions if c.startswith("Showing 2017–2025 · games hosted")]
                    if n_scope < 5 or wrong:
                        fail(f"{name}: {n_scope} scope lines with {SCOPE_SEASONS[name]!r}, "
                             f"{len(wrong)} with 2017–2025")
                infos = [i.value for i in at.info]
                if name in NO_GAMES_TABS and len(infos) != NO_GAMES_TABS[name]:
                    fail(f"{name}: {len(infos)} 'no games' boxes, expected {NO_GAMES_TABS[name]}")
                print(f"OK    {name}: {len(cards(at))} cards, {len(metrics)} metrics, "
                      f"{len(infos)} 'no games' boxes")
                if verbose:
                    for tab, label, value in metrics:
                        print(f"        metric [{tab}] {label}: {value}")
            if verbose:
                for tab, card in cards(at):
                    if tab != "Weather (outdoor)" and measure != "Temperature":
                        continue
                    print(f"        card   [{tab}{' / ' + measure if tab.startswith('Weather') else ''}] "
                          f"{card.splitlines()[0]}")

    # Team explorer: pick a team in the tab's own selectbox (host team stays "All teams")
    at = run((2017, 2025), "All teams")
    at.selectbox(key="explorer_team").set_value("Colorado Rapids").run()
    if at.exception:
        fail(f"explorer Colorado Rapids: {at.exception[0].message}")
    else:
        found = {label: value for tab, label, value in metrics_by_tab(at) if tab == "Team explorer"}
        want = {"Games": "238", "Home PPG": "1.61", "Away PPG": "0.64", "Home-road gap": "0.97",
                "Gap rank": "1 of 30"}
        if found != want:
            fail(f"explorer Colorado Rapids: {found}, expected {want}")
        else:
            print(f"OK    explorer Colorado Rapids (picked in the tab): {found}")
    # Banner button "Show all teams" resets the host team
    at = run((2017, 2025), "Austin FC")
    at.button(key="banner_reset").click().run()
    if at.exception or at.session_state["host_team"] != "All teams" or \
            "**All teams · 2017–2025**" not in [m.value for m in at.markdown]:
        fail(f"banner reset: host team is {at.session_state['host_team']}")
    else:
        print("OK    banner 'Show all teams' resets the host team")

    # Findings: a button switches the tab (sets the tabs' state before they are drawn)
    at = run((2017, 2025), "All teams")
    buttons = [b for b in at.button if b.key and b.key.startswith("go_")]
    travel = next((b for b in buttons if b.label == "Open Travel"), None)
    if travel is None:
        fail(f"findings: no 'Open Travel' button (buttons: {[b.label for b in buttons]})")
    else:
        travel.click().run()
        if at.exception or at.session_state["main_tab"] != "Travel":
            fail(f"findings: tab after click is {at.session_state['main_tab']}")
        else:
            findings = [m.value for m in at.tabs[0].markdown if m.value.startswith("**")]
            print(f"OK    findings: {len(findings)} findings, {len(buttons)} buttons, "
                  "'Open Travel' switches to Travel")
            if verbose:
                for text in findings:
                    print(f"        {text}")
    print("PASS" if not failures else f"FAIL: {failures} problems")
    return failures


if __name__ == "__main__":
    sys.exit(1 if main("--verbose" in sys.argv) else 0)
