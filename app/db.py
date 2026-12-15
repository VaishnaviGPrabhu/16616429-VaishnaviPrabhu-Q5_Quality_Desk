"""SQLite connection handling, schema initialization, and reference seed data."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from app.config import get_database_path
from app.security import hash_pin

SCHEMA_PATH = Path(__file__).with_name("schema.sql")

# Exact documented part specifications (mm) stored as decimal strings.
PART_SPEC_ROWS = (
    (
        "PN-20417",
        "25.000",
        "0.015",
        "24.985",
        "25.015",
        "24.960",
        "24.984",
        "24.960",
        "25.015",
        "Unmatched/invalid/implausible readings require review; plausibility guard applies.",
    ),
    (
        "PN-20533",
        "42.000",
        "0.020",
        "41.980",
        "42.020",
        "42.021",
        "42.080",
        "41.980",
        None,
        "Above 42.080 and unlisted values require review; no upper disposition is invented.",
    ),
    (
        "PN-20901",
        None,
        None,
        "0.000",
        "0.030",
        "0.031",
        "0.060",
        None,
        "0.060",
        "Below 0.000, unmatched, or flagged suspicious values require review.",
    ),
)

# Local assessment demo accounts. PINs are hashed before storage.
DEMO_USERS = (
    ("Deepa", "INSPECTOR", "1111"),
    ("Sanjay", "PRODUCTION_LEAD", "2222"),
    ("Vikram", "QUALITY_HEAD", "3333"),
)


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    """Open a connection with documented SQLite pragmas and row access by name."""
    path = db_path or get_database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=5.0)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 5000")
    return connection


def initialize_database(db_path: Path | None = None) -> Path:
    """Create the SQLite schema and idempotently seed reference data."""
    path = db_path or get_database_path()
    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
    connection = get_connection(path)
    try:
        connection.execute("PRAGMA journal_mode = WAL")
        connection.executescript(schema_sql)
        with connection:
            connection.executemany(
                """
                INSERT INTO part_specs (
                    part_number, nominal_mm, nominal_tolerance_mm,
                    pass_min_mm, pass_max_mm, rework_min_mm, rework_max_mm,
                    scrap_below_mm, scrap_above_mm, review_policy
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(part_number) DO UPDATE SET
                    nominal_mm = excluded.nominal_mm,
                    nominal_tolerance_mm = excluded.nominal_tolerance_mm,
                    pass_min_mm = excluded.pass_min_mm,
                    pass_max_mm = excluded.pass_max_mm,
                    rework_min_mm = excluded.rework_min_mm,
                    rework_max_mm = excluded.rework_max_mm,
                    scrap_below_mm = excluded.scrap_below_mm,
                    scrap_above_mm = excluded.scrap_above_mm,
                    review_policy = excluded.review_policy
                """,
                PART_SPEC_ROWS,
            )
            for name, role, pin in DEMO_USERS:
                existing = connection.execute(
                    "SELECT id FROM users WHERE name = ?", (name,)
                ).fetchone()
                if existing is None:
                    connection.execute(
                        "INSERT INTO users (name, role, pin_hash) VALUES (?, ?, ?)",
                        (name, role, hash_pin(pin)),
                    )
        connection.commit()
    finally:
        connection.close()
    return path


def check_database(db_path: Path | None = None) -> bool:
    """Verify the local SQLite database is reachable."""
    connection = get_connection(db_path)
    try:
        connection.execute("SELECT 1").fetchone()
        return True
    finally:
        connection.close()
