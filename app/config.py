"""Application configuration loaded from the local environment."""

from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATABASE_PATH = PROJECT_ROOT / "data" / "quality_desk.db"
APP_PORT = 8080


def get_database_path() -> Path:
    """Return the local SQLite path; override with QUALITY_DESK_DB if needed."""
    configured = os.environ.get("QUALITY_DESK_DB")
    path = Path(configured) if configured else DEFAULT_DATABASE_PATH
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path.resolve()
