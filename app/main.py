"""FastAPI entry point for the Quality Inspection & Scrap Containment Desk."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI, HTTPException

from app.db import check_database, initialize_database

APP_TITLE = "Quality Inspection & Scrap Containment Desk"
APP_VERSION = "0.1.0"


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    initialize_database()
    yield


app = FastAPI(title=APP_TITLE, version=APP_VERSION, lifespan=lifespan)


@app.get("/health")
def health() -> dict[str, str]:
    """Basic liveness check that also verifies SQLite connectivity."""
    try:
        check_database()
    except Exception as exc:  # fail closed: database unavailable means unhealthy
        raise HTTPException(
            status_code=503,
            detail={"status": "error", "database": "unavailable"},
        ) from exc
    return {"status": "ok", "database": "ok"}
