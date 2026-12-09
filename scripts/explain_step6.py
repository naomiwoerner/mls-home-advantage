"""
explain_step6.py - Step 6: measure query plans and run times with EXPLAIN ANALYZE.

Three test queries:
  app_team_season  what the app's team explorer will run: one team's games in
                   one season (Seattle Sounders FC, 2024), read from game_analysis
  q1_distance      a Step 4 analysis query: groups all 3,145 games
  s6_rest_days     the Step 6 window-function query (rest days)

Three situations, each query run several times (first run discarded as warm-up,
median reported):
  A  without the Step 6 indexes   - inside a transaction that drops them and is
                                    rolled back, so the database is not changed
  B  with the Step 6 indexes      - runs sql/indexes.sql (CREATE INDEX IF NOT
                                    EXISTS) and keeps the indexes
  C  materialized view            - game_analysis stored as a table
                                    (game_analysis_mat) inside a transaction that
                                    is rolled back; also times the REFRESH, which
                                    is the cost of storing the values

Writes notes/explain_report.txt with a summary table and the full plans of
app_team_season in A and B (for the write-up).

Run from the project folder:  python3 scripts/explain_step6.py [--runs 7]
Needs DATABASE_URL in .env (same as 05_load.py). Only change it makes: the
indexes in sql/indexes.sql.
"""
import argparse
import json
import os
import re
import statistics
import time

REPORT = "notes/explain_report.txt"
QUERIES = "sql/queries.sql"
INDEXES = "sql/indexes.sql"
TEAM, SEASON = "Seattle Sounders FC", 2024


def database_url():
    if os.environ.get("DATABASE_URL"):
        return os.environ["DATABASE_URL"]
    with open(".env") as f:
        for line in f:
            if line.strip().startswith("DATABASE_URL"):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    raise SystemExit("DATABASE_URL not found in the environment or .env")


def named_queries(path):
    text = open(path).read()
    parts = re.split(r"^-- name:\s*(\S+)\s*$", text, flags=re.M)
    return {parts[i]: parts[i + 1].strip().rstrip(";") for i in range(1, len(parts), 2)}


def plan_nodes(node, found):
    """Collect 'Seq Scan on game', 'Index Scan using game_season_idx', ..."""
    kind = node.get("Node Type", "")
    # A Bitmap Index Scan has an Index Name but no Relation Name, so check both
    if "Scan" in kind and (node.get("Relation Name") or node.get("Index Name")):
        if node.get("Index Name"):
            label = f"{kind} using {node['Index Name']}"
        else:
            label = f"{kind} on {node['Relation Name']}"
        found[label] = found.get(label, 0) + node.get("Actual Loops", 1)
    for child in node.get("Plans", []):
        plan_nodes(child, found)
    return found


def measure(cur, sql, runs):
    exec_ms, plan_ms, hits = [], [], []
    nodes = {}
    for i in range(runs + 1):
        cur.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql)
        result = cur.fetchone()[0]
        result = json.loads(result) if isinstance(result, str) else result
        top = result[0]
        if i == 0:
            continue                                    # warm-up run
        exec_ms.append(top["Execution Time"])
        plan_ms.append(top["Planning Time"])
        hits.append(top["Plan"].get("Shared Hit Blocks", 0) + top["Plan"].get("Shared Read Blocks", 0))
        nodes = plan_nodes(top["Plan"], {})
    return {"exec": statistics.median(exec_ms), "plan": statistics.median(plan_ms),
            "blocks": int(statistics.median(hits)), "nodes": nodes}


def text_plan(cur, sql):
    cur.execute("EXPLAIN (ANALYZE, BUFFERS) " + sql)
    return "\n".join(r[0] for r in cur.fetchall())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=7)
    args = parser.parse_args()

    try:
        import psycopg2 as driver
    except ImportError:
        import psycopg as driver
    con = driver.connect(database_url())
    cur = con.cursor()

    cur.execute("SELECT team_id FROM team WHERE team_name = %s", (TEAM,))
    team_id = cur.fetchone()[0]
    named = named_queries(QUERIES)
    tests = {
        "app_team_season": (
            "SELECT game_id, kickoff_local, home_team_id, away_team_id, travel_km,\n"
            "       time_zones_crossed, home_points\n"
            "FROM game_analysis\n"
            f"WHERE season = {SEASON} AND (home_team_id = '{team_id}' OR away_team_id = '{team_id}')\n"
            "ORDER BY kickoff_utc"),
        "q1_distance": named["q1_distance"],
        "s6_rest_days": named["s6_rest_days"],
    }
    index_sql = open(INDEXES).read()
    index_names = re.findall(r"CREATE INDEX IF NOT EXISTS (\w+)", index_sql)
    results = {}

    # A: without the Step 6 indexes (dropped inside a transaction, then rolled back)
    for name in index_names:
        cur.execute(f"DROP INDEX IF EXISTS {name}")
    cur.execute("ANALYZE game")
    results["A"] = {q: measure(cur, sql, args.runs) for q, sql in tests.items()}
    plan_a = text_plan(cur, tests["app_team_season"])
    con.rollback()

    # B: with the Step 6 indexes (kept)
    cur.execute(index_sql)
    con.commit()
    results["B"] = {q: measure(cur, sql, args.runs) for q, sql in tests.items()}
    plan_b = text_plan(cur, tests["app_team_season"])
    con.rollback()

    # C: materialized view (inside a transaction, rolled back)
    t0 = time.perf_counter()
    cur.execute("CREATE MATERIALIZED VIEW game_analysis_mat AS SELECT * FROM game_analysis")
    create_ms = (time.perf_counter() - t0) * 1000
    cur.execute("CREATE INDEX ON game_analysis_mat (season)")
    cur.execute("ANALYZE game_analysis_mat")
    refresh = []
    for _ in range(3):
        t0 = time.perf_counter()
        cur.execute("REFRESH MATERIALIZED VIEW game_analysis_mat")
        refresh.append((time.perf_counter() - t0) * 1000)
    cur.execute("ANALYZE game_analysis_mat")
    results["C"] = {q: measure(cur, re.sub(r"\bgame_analysis\b", "game_analysis_mat", sql), args.runs)
                    for q, sql in tests.items()}
    con.rollback()
    con.close()

    # ------------------------------------------------------------ report
    lines = ["Step 6: EXPLAIN ANALYZE before and after (explain_step6.py)", "",
             f"Median of {args.runs} runs after one warm-up run. Times are measured inside",
             "the database (EXPLAIN ANALYZE), so network time to Supabase is not included.",
             "Blocks = 8 kB pages read (from memory or disk) by the whole plan.",
             f"Step 6 indexes: {', '.join(index_names)}", "",
             "A = without Step 6 indexes, B = with Step 6 indexes,",
             "C = game_analysis stored as a materialized view (test only, rolled back)", "",
             f"{'query':<17}{'case':<6}{'exec ms':>9}{'plan ms':>9}{'blocks':>8}   scans (count = loops)",
             "-" * 100]
    for q in tests:
        for case in "ABC":
            r = results[case][q]
            scans = ", ".join(f"{k} x{v}" for k, v in sorted(r["nodes"].items()))
            lines.append(f"{q:<17}{case:<6}{r['exec']:>9.2f}{r['plan']:>9.2f}{r['blocks']:>8}   {scans}")
        lines.append("")
    lines += [f"Materialized view: CREATE {create_ms:.0f} ms, REFRESH median "
              f"{statistics.median(refresh):.0f} ms (client-side timing, includes network).",
              "", "=" * 100, f"Full plan, app_team_season, A (without Step 6 indexes):", "=" * 100,
              tests["app_team_season"], "", plan_a, "",
              "=" * 100, "Full plan, app_team_season, B (with Step 6 indexes):", "=" * 100, plan_b, ""]
    text = "\n".join(lines)
    os.makedirs("notes", exist_ok=True)
    with open(REPORT, "w") as f:
        f.write(text)
    print("\n".join(lines[:lines.index("=" * 100)]))
    print(f"\nSaved {REPORT} (includes the full plans)")


if __name__ == "__main__":
    main()
