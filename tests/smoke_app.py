"""
Scripted smoke test of the Streamlit app with streamlit.testing.v1.AppTest.
Needs READONLY_DATABASE_URL in .env (runs the real queries over the read-only
login). Run from the project folder:
    python3 tests/smoke_app.py           # summary per filter combination
    python3 tests/smoke_app.py --verbose # also print every answer card and metric

For each combination it checks that the app runs without an exception and
prints the metrics and answer-card text, so they can be compared with
notes/step8_changes.md.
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
]
WEATHER = ["Temperature", "Rain", "Wind"]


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


def texts(at):
    cards = [m.value for m in at.markdown
             if any(k in m.value for k in ("average", "Too few", "Home teams earned", "In 20"))]
    metrics = {m.label: m.value for m in at.metric}
    infos = [i.value for i in at.info]
    return cards, metrics, infos


def main(verbose):
    failures = 0
    for name, seasons, team in COMBINATIONS:
        for measure in WEATHER:
            at = run(seasons, team, measure)
            if at.exception:
                failures += 1
                print(f"FAIL  {name} / {measure}: {at.exception[0].message}")
                continue
            cards, metrics, infos = texts(at)
            if measure == "Temperature" or verbose:
                print(f"OK    {name} / {measure}: {len(cards)} cards, {len(at.metric)} metrics, "
                      f"{len(infos)} info boxes")
            if verbose:
                for label, value in metrics.items():
                    print(f"        metric {label}: {value}")
                for card in cards:
                    print(f"        card   {card.splitlines()[0]}")
                for info in infos:
                    print(f"        info   {info}")
    # Team explorer: pick a team in the tab's own selectbox (host team stays "All teams")
    at = run((2017, 2025), "All teams")
    at.selectbox(key="explorer_team").set_value("Colorado Rapids").run()
    if at.exception:
        failures += 1
        print(f"FAIL  explorer Colorado Rapids: {at.exception[0].message}")
    else:
        metrics = {m.label: m.value for m in at.metric}
        print(f"OK    explorer Colorado Rapids: games {metrics.get('Games')}, home "
              f"{metrics.get('Home PPG')}, away {metrics.get('Away PPG')}, gap "
              f"{metrics.get('Home-road gap')}, rank {metrics.get('Gap rank')}")
    print("PASS" if not failures else f"FAIL: {failures} runs raised an exception")
    return failures


if __name__ == "__main__":
    sys.exit(1 if main("--verbose" in sys.argv) else 0)
