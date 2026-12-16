"""SQLite connection handling, schema initialization, and reference seed data."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from app.config import get_database_path
from app.security import hash_api_key, hash_pin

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


def _migrate_containment_sorts_zero_qty(connection: sqlite3.Connection) -> None:
    """Allow zero-affected-qty containment sorts on existing databases without data loss."""
    row = connection.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'containment_sorts'"
    ).fetchone()
    if row is None or "affected_qty > 0" not in (row["sql"] or ""):
        return

    connection.execute("PRAGMA foreign_keys = OFF")
    connection.isolation_level = None
    connection.execute("BEGIN IMMEDIATE")
    try:
        connection.execute(
            """
            CREATE TABLE containment_sorts_migrated (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                lot_id INTEGER NOT NULL REFERENCES lots(id),
                quarantine_event_id INTEGER NOT NULL REFERENCES lot_events(id),
                affected_qty INTEGER NOT NULL CHECK (affected_qty >= 0),
                inspected_qty INTEGER NOT NULL DEFAULT 0
                    CHECK (inspected_qty >= 0 AND inspected_qty <= affected_qty),
                outcome TEXT,
                performed_by_user_id INTEGER NOT NULL REFERENCES users(id),
                performed_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                status TEXT NOT NULL DEFAULT 'IN_PROGRESS' CHECK (
                    status IN ('IN_PROGRESS', 'COMPLETED_PENDING_APPROVAL', 'APPROVED', 'REJECTED')
                ),
                approved_by_user_id INTEGER REFERENCES users(id),
                approved_at TEXT,
                approval_reason TEXT,
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                CHECK (
                    (status IN ('IN_PROGRESS', 'COMPLETED_PENDING_APPROVAL')
                        AND approved_by_user_id IS NULL
                        AND approved_at IS NULL
                        AND approval_reason IS NULL)
                    OR
                    (status IN ('APPROVED', 'REJECTED')
                        AND approved_by_user_id IS NOT NULL
                        AND approved_at IS NOT NULL
                        AND approval_reason IS NOT NULL
                        AND length(trim(approval_reason)) > 0)
                ),
                CHECK (
                    status = 'IN_PROGRESS'
                    OR (inspected_qty = affected_qty
                        AND outcome IS NOT NULL
                        AND length(trim(outcome)) > 0)
                )
            )
            """
        )
        connection.execute(
            """
            INSERT INTO containment_sorts_migrated (
                id, lot_id, quarantine_event_id, affected_qty, inspected_qty,
                outcome, performed_by_user_id, performed_at, status,
                approved_by_user_id, approved_at, approval_reason, created_at
            )
            SELECT
                id, lot_id, quarantine_event_id, affected_qty, inspected_qty,
                outcome, performed_by_user_id, performed_at, status,
                approved_by_user_id, approved_at, approval_reason, created_at
            FROM containment_sorts
            """
        )
        connection.execute("DROP TABLE containment_sorts")
        connection.execute(
            "ALTER TABLE containment_sorts_migrated RENAME TO containment_sorts"
        )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_containment_sorts_lot_created
                ON containment_sorts(lot_id, created_at)
            """
        )
        connection.execute("COMMIT")
    except Exception:
        connection.execute("ROLLBACK")
        raise
    finally:
        connection.isolation_level = ""
        connection.execute("PRAGMA foreign_keys = ON")


def _migrate_api_clients_table(connection: sqlite3.Connection) -> None:
    """Backward-compatibly add revocation/audit columns and flexible scope check."""
    row = connection.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'api_clients'"
    ).fetchone()
    if row is None:
        return
    ddl = row["sql"] or ""
    if "revoked_at" in ddl and "scope = 'dispatch:check'" not in ddl:
        return

    connection.execute("PRAGMA foreign_keys = OFF")
    connection.isolation_level = None
    connection.execute("BEGIN IMMEDIATE")
    try:
        connection.execute(
            """
            CREATE TABLE api_clients_migrated (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                key_hash TEXT NOT NULL UNIQUE,
                scope TEXT NOT NULL CHECK (length(trim(scope)) > 0),
                active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
                created_by_user_id INTEGER REFERENCES users(id),
                revoked_by_user_id INTEGER REFERENCES users(id),
                revoked_at TEXT,
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
            )
            """
        )
        existing_cols = {
            r["name"]
            for r in connection.execute("PRAGMA table_info(api_clients)").fetchall()
        }
        created_by_expr = (
            "created_by_user_id" if "created_by_user_id" in existing_cols else "NULL"
        )
        revoked_by_expr = (
            "revoked_by_user_id" if "revoked_by_user_id" in existing_cols else "NULL"
        )
        revoked_at_expr = "revoked_at" if "revoked_at" in existing_cols else "NULL"
        connection.execute(
            f"""
            INSERT INTO api_clients_migrated (
                id, name, key_hash, scope, active,
                created_by_user_id, revoked_by_user_id, revoked_at, created_at
            )
            SELECT
                id, name, key_hash, scope, active,
                {created_by_expr}, {revoked_by_expr}, {revoked_at_expr}, created_at
            FROM api_clients
            """
        )
        connection.execute("DROP TABLE api_clients")
        connection.execute("ALTER TABLE api_clients_migrated RENAME TO api_clients")
        connection.execute("COMMIT")
    except Exception:
        connection.execute("ROLLBACK")
        raise
    finally:
        connection.isolation_level = ""
        connection.execute("PRAGMA foreign_keys = ON")


def _seed_env_scanner_client(connection: sqlite3.Connection) -> None:
    """Optionally seed a hashed scanner key from QUALITY_DESK_SCANNER_KEY."""
    configured_key = os.environ.get("QUALITY_DESK_SCANNER_KEY", "").strip()
    if not configured_key:
        return
    key_hash = hash_api_key(configured_key)
    existing = connection.execute(
        "SELECT id FROM api_clients WHERE name = ?", ("env-dispatch-scanner",)
    ).fetchone()
    if existing is None:
        connection.execute(
            """
            INSERT INTO api_clients (name, key_hash, scope, active)
            VALUES (?, ?, 'dispatch:check', 1)
            """,
            ("env-dispatch-scanner", key_hash),
        )
    else:
        connection.execute(
            """
            UPDATE api_clients
            SET key_hash = ?, scope = 'dispatch:check', active = 1, revoked_at = NULL
            WHERE id = ?
            """,
            (key_hash, existing["id"]),
        )


def initialize_database(db_path: Path | None = None) -> Path:
    """Create the SQLite schema and idempotently seed reference data."""
    path = db_path or get_database_path()
    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
    connection = get_connection(path)
    try:
        connection.execute("PRAGMA journal_mode = WAL")
        connection.executescript(schema_sql)
        _migrate_containment_sorts_zero_qty(connection)
        _migrate_api_clients_table(connection)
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
            _seed_env_scanner_client(connection)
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
