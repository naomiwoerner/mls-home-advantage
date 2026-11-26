"""
check_readonly.py - Step 7: test the read-only login (mls_readonly).

Logs in with READONLY_DATABASE_URL from .env and checks:
  1. the session really is mls_readonly and is read-only by default
  2. every table and view the app uses returns all its rows (if Row Level
     Security policies were missing, these counts would be 0)
  3. every kind of write is refused. Each write runs in its own transaction
     that first switches to READ WRITE, so the test shows that the missing
     privileges block it, not only the read-only session setting. One extra
     test leaves the session read-only. Everything is rolled back.

Writes notes/readonly_check.txt. Changes nothing in the database.
If READONLY_DATABASE_URL is not set yet, prints SKIP and exits without error
(so run_pipeline.py --checks still works before the login has a password).

Run from the project folder:  python3 scripts/check_readonly.py
"""
import os
import sys

import psycopg
from dotenv import load_dotenv

REPORT = "notes/readonly_check.txt"

EXPECTED_ROWS = {
    "team": 30,
    "stadium": 47,
    "game": 3145,
    "game_weather": 3145,
    "team_home_base": 185,
    "game_conditions": 3145,
    "game_analysis": 3145,
}

# Each must fail. Inside a transaction that is rolled back either way.
WRITES = {
    "INSERT into team":        "INSERT INTO team (team_id, team_name) VALUES ('test_x', 'Test')",
    "UPDATE game":             "UPDATE game SET home_score = home_score WHERE false",
    "DELETE from game_weather": "DELETE FROM game_weather WHERE false",
    "TRUNCATE stadium":        "TRUNCATE stadium",
    "CREATE TABLE":            "CREATE TABLE readonly_test (x int)",
    "DROP VIEW game_analysis": "DROP VIEW game_analysis",
    "ALTER TABLE game":        "ALTER TABLE game ADD COLUMN readonly_test int",
}


def main():
    load_dotenv()
    url = os.environ.get("READONLY_DATABASE_URL")
    if not url:
        print("SKIP: READONLY_DATABASE_URL is not set in .env (see notes/step7_changes.md)")
        return 0

    lines, ok = [], True

    def out(text=""):
        lines.append(text)
        print(text)

    out("Step 7: read-only login check (check_readonly.py)")
    with psycopg.connect(url) as con:
        cur = con.cursor()
        cur.execute("SELECT current_user, current_setting('default_transaction_read_only'), "
                    "current_setting('statement_timeout')")
        user, read_only, timeout = cur.fetchone()
        out(f"Logged in as: {user}; default_transaction_read_only = {read_only}; "
            f"statement_timeout = {timeout}")
        if user != "mls_readonly":
            out("FAIL: READONLY_DATABASE_URL does not log in as mls_readonly")
            ok = False
        if read_only != "on":
            out("FAIL: session is not read-only by default")
            ok = False
        con.rollback()

        out("\nReads (rows expected):")
        for rel, expected in EXPECTED_ROWS.items():
            try:
                cur.execute(f"SELECT COUNT(*) FROM {rel}")
                n = cur.fetchone()[0]
            except psycopg.Error as e:
                n = f"error: {e.diag.message_primary}"
            con.rollback()
            good = n == expected
            ok &= good
            out(f"  {'OK  ' if good else 'FAIL'}  {rel:<16} {n!s:>6}   expected {expected}")

        out("\nWrites (each must be refused; READ WRITE transaction, rolled back):")
        for name, sql in WRITES.items():
            try:
                cur.execute("SET TRANSACTION READ WRITE")
                cur.execute(sql)
                result, good = "NOT BLOCKED", False
            except psycopg.Error as e:
                result, good = f"refused: {e.diag.message_primary}", True
            con.rollback()
            ok &= good
            out(f"  {'OK  ' if good else 'FAIL'}  {name:<25} {result}")

        try:
            cur.execute("UPDATE game SET home_score = home_score WHERE false")
            result, good = "NOT BLOCKED", False
        except psycopg.Error as e:
            result, good = f"refused: {e.diag.message_primary}", True
        con.rollback()
        ok &= good
        out(f"  {'OK  ' if good else 'FAIL'}  {'UPDATE, default session':<25} {result}")

    out("\nPASS: read-only login reads everything and cannot write" if ok
        else "\nFAIL: see FAIL lines above")
    os.makedirs("notes", exist_ok=True)
    with open(REPORT, "w") as f:
        f.write("\n".join(lines) + "\n")
    print(f"Saved {REPORT}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
