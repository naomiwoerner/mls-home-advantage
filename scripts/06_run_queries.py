"""
06_run_queries.py - Print table row counts and the results of sql/queries.sql.

Use the output to check the load and to fill in the Milestone 1 update.

Run from the Final Project folder (after 05_load.py):
    python3 scripts/06_run_queries.py
"""
import os
import re

import psycopg
from dotenv import load_dotenv


def print_rows(cur):
    columns = [c.name for c in cur.description]
    rows = [[str(v) for v in row] for row in cur.fetchall()]
    widths = [max(len(c), *(len(r[i]) for r in rows)) if rows else len(c)
              for i, c in enumerate(columns)]
    print("  ".join(c.ljust(w) for c, w in zip(columns, widths)))
    for row in rows:
        print("  ".join(v.ljust(w) for v, w in zip(row, widths)))


def split_queries(text):
    """Split the file on semicolons into (comment header, query) pairs.

    Only a semicolon at the end of a line ends a query, so a semicolon inside
    a comment does not split it. A block with a "-- name:" line uses that
    name as its heading; otherwise the first comment line is the heading."""
    pairs = []
    for block in re.split(r";\s*$", text, flags=re.M):
        lines = [line for line in block.strip().splitlines() if line.strip()]
        titles = [line[3:] for line in lines if line.startswith("-- ")]
        names = [t[5:].strip() for t in titles if t.startswith("name:")]
        if names:
            titles = names
        body = [line for line in lines if not line.startswith("--")]
        if body:
            pairs.append((titles[0] if titles else "", "\n".join(body)))
    return pairs


def main():
    load_dotenv()
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise SystemExit("DATABASE_URL not found. Copy .env.example to .env and fill it in.")

    with psycopg.connect(url) as conn, conn.cursor() as cur:
        print("Row counts")
        for table in ["team", "stadium", "game", "game_weather"]:
            cur.execute(f"SELECT count(*) FROM {table}")
            print(f"  {table}: {cur.fetchone()[0]}")

        with open("sql/queries.sql", encoding="utf-8") as f:
            queries = split_queries(f.read())
        for title, query in queries:
            print(f"\n{title}")
            cur.execute(query)
            print_rows(cur)


if __name__ == "__main__":
    main()
