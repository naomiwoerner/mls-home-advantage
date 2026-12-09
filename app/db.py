"""
db.py - Database connection for the Streamlit app.

The app only ever uses the read-only login (mls_readonly, sql/readonly_access.sql).
The connection string comes from READONLY_DATABASE_URL, looked up in this order:
  1. Streamlit secrets (.streamlit/secrets.toml, or the settings of a hosted app)
  2. the environment / the project's .env file
The owner login (DATABASE_URL) is never used here, so the app cannot change data.

Every query is sent live to PostgreSQL with parameters (never pasted into the
SQL text). Results are cached for a few minutes so that moving a filter back
and forth does not repeat identical queries.
"""
import os
from decimal import Decimal
from pathlib import Path

import pandas as pd
import psycopg
import streamlit as st
from dotenv import load_dotenv

PROJECT_DIR = Path(__file__).resolve().parent.parent
CACHE_SECONDS = 600


def _connection_string():
    try:
        if "READONLY_DATABASE_URL" in st.secrets:
            return st.secrets["READONLY_DATABASE_URL"]
    except Exception:          # no secrets file: fine, use .env
        pass
    load_dotenv(PROJECT_DIR / ".env")
    url = os.environ.get("READONLY_DATABASE_URL")
    if not url:
        st.error("READONLY_DATABASE_URL is not set. Add it to the .env file in the "
                 "project folder (see notes/step7_changes.md), then reload this page.")
        st.stop()
    return url


@st.cache_resource(show_spinner=False)
def _connect():
    # autocommit: each query is its own short read-only transaction, so an idle
    # app never holds a transaction open on the database.
    return psycopg.connect(_connection_string(), autocommit=True,
                           application_name="mls_home_advantage_app")


def _connection():
    con = _connect()
    if con.closed or con.broken:
        _connect.clear()
        con = _connect()
    return con


@st.cache_data(ttl=CACHE_SECONDS, show_spinner="Querying the database...")
def run_query(sql, params=None):
    """Run one SELECT and return a DataFrame. Retries once on a dropped connection
    (Supabase's pooler closes connections that are idle for a while)."""
    params = params or {}
    for attempt in (1, 2):
        try:
            with _connection().cursor() as cur:
                cur.execute(sql, params)
                columns = [c.name for c in cur.description]
                df = pd.DataFrame(cur.fetchall(), columns=columns)
            # PostgreSQL NUMERIC arrives as Python Decimal; charts need floats.
            for col in df.columns:
                if df[col].dtype == object and df[col].map(lambda v: isinstance(v, Decimal)).any():
                    df[col] = df[col].astype(float)
            return df
        except psycopg.OperationalError:
            _connect.clear()
            if attempt == 2:
                raise
