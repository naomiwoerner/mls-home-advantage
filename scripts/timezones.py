"""
timezones.py - Time zone of each stadium, derived from its coordinates.

The IANA name (e.g. America/New_York) is looked up offline with timezonefinder.
An IANA zone includes the daylight saving rules, so PostgreSQL can convert a
UTC kickoff to local time with AT TIME ZONE for any date.

Used by 04_transform.py when the stadium table is built.
"""
import polars as pl
from timezonefinder import TimezoneFinder

# The six zones the 47 study stadiums fall in (checked 2026-11-18).
EXPECTED_ZONES = {
    "America/New_York", "America/Chicago", "America/Denver",
    "America/Los_Angeles", "America/Toronto", "America/Vancouver",
}


def add_timezone(stadium_df):
    """Fill the timezone column from latitude and longitude."""
    tf = TimezoneFinder()
    zones = [tf.timezone_at(lat=lat, lng=lon)
             for lat, lon in zip(stadium_df["latitude"], stadium_df["longitude"])]
    return stadium_df.with_columns(pl.Series("timezone", zones, dtype=pl.String))


def check_timezones(stadium_df):
    """Stop if a stadium has no time zone or one outside the expected six."""
    missing = stadium_df.filter(pl.col("timezone").is_null())
    if missing.height:
        raise SystemExit(f"CHECK FAILED: no time zone for {missing['name'].to_list()}")
    unexpected = set(stadium_df["timezone"].to_list()) - EXPECTED_ZONES
    if unexpected:
        raise SystemExit(f"CHECK FAILED: unexpected time zones {sorted(unexpected)}")
    print(f"  ok: every stadium has a time zone "
          f"({stadium_df['timezone'].n_unique()} zones, all expected)")
