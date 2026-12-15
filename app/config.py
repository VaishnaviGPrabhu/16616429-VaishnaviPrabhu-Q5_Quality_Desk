"""Application configuration loaded from the local environment."""

from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATABASE_PATH = PROJECT_ROOT / "data" / "quality_desk.db"
APP_PORT = 8080
SESSION_COOKIE_NAME = "quality_desk_session"
SESSION_TTL_SECONDS = 8 * 60 * 60


def get_database_path() -> Path:
    """Return the local SQLite path; override with QUALITY_DESK_DB if needed."""
    configured = os.environ.get("QUALITY_DESK_DB")
    path = Path(configured) if configured else DEFAULT_DATABASE_PATH
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path.resolve()


def get_cookie_secure() -> bool:
    """Use Secure cookies when served over HTTPS (off for local HTTP)."""
    return os.environ.get("QUALITY_DESK_COOKIE_SECURE", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
