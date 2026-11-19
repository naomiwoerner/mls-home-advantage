"""
05_load.py - Create the tables and load data/processed/*.csv into the database.

Rerunnable: rows are matched on their primary key and updated, so running it
twice does not create duplicates. Everything runs in one transaction, so a
failed run leaves the database unchanged.

A normal run does not delete rows. After rows are removed from the processed
files, or after a column change in schema.sql, rebuild with --reset, which drops
the four project tables (team, stadium, game, game_weather) first. CASCADE also
drops the views that depend on them; they are recreated from sql/views.sql at
the end of every run.

The connection string comes from DATABASE_URL in the .env file.

Run from the Final Project folder (after 04_transform.py):
    python3 scripts/05_load.py
    python3 scripts/05_load.py --reset
"""
import argparse
import csv
import os

import psycopg
from dotenv import load_dotenv

PROCESSED_DIR = "data/processed"

# Parent tables come first so that foreign keys can be satisfied.
# (database table, csv file, {csv column: database column} where names differ)
TABLES = [
    ("team", "teams.csv", {}),
    ("stadium", "stadiums.csv", {}),
    ("game", "games.csv", {"kickoff": "kickoff_utc"}),
    ("game_weather", "game_weather.csv", {}),
]


def read_rows(filename):
    """Return the csv's columns and rows; empty cells become NULL."""
    with open(f"{PROCESSED_DIR}/{filename}", newline="", encoding="utf-8") as f:
        reader = csv.reader(f)
        columns = next(reader)
        rows = [[value if value != "" else None for value in row] for row in reader]
    return columns, rows


def upsert(cur, table, filename, renames):
    columns, rows = read_rows(filename)
    columns = [renames.get(c, c) for c in columns]
    key = columns[0]  # the first column of each csv is the primary key
    updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in columns[1:])
    placeholders = ", ".join(["%s"] * len(columns))
    sql = (f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders}) "
           f"ON CONFLICT ({key}) DO UPDATE SET {updates}")
    if table == "game":
        # The csv holds UTC times without an offset; say so explicitly.
        at = columns.index("kickoff_utc")
        rows = [row[:at] + [row[at] + "+00"] + row[at + 1:] for row in rows]
    cur.executemany(sql, rows)
    return len(rows)


def main():
    parser = argparse.ArgumentParser(description="Load processed CSVs into the database.")
    parser.add_argument("--reset", action="store_true",
                        help="drop the four project tables before loading")
    args = parser.parse_args()

    load_dotenv()
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise SystemExit("DATABASE_URL not found. Copy .env.example to .env and fill it in.")

    with psycopg.connect(url) as conn, conn.cursor() as cur:
        if args.reset:
            cur.execute("DROP TABLE IF EXISTS game_weather, game, stadium, team CASCADE")
            print("Dropped the existing project tables and their views.")

        with open("sql/schema.sql", encoding="utf-8") as f:
            cur.execute(f.read())
        print("Schema ready.\n")

        for table, filename, renames in TABLES:
            sent = upsert(cur, table, filename, renames)
            cur.execute(f"SELECT count(*) FROM {table}")
            print(f"{table}: {sent} rows sent, {cur.fetchone()[0]} rows in table")

        # Views read the loaded tables, so they are (re)created last.
        with open("sql/views.sql", encoding="utf-8") as f:
            cur.execute(f.read())
        print("\nViews ready (sql/views.sql).")


if __name__ == "__main__":
    main()
