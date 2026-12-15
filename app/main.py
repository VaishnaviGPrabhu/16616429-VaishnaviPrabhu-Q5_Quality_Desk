"""FastAPI entry point for the Quality Inspection & Scrap Containment Desk."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI, HTTPException

from app.auth import router as auth_router
from app.db import check_database, initialize_database

APP_TITLE = "Quality Inspection & Scrap Containment Desk"
APP_VERSION = "0.1.0"


def create_app() -> FastAPI:
    """Build the FastAPI application with routes and lifespan startup."""

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        initialize_database()
        yield

    application = FastAPI(title=APP_TITLE, version=APP_VERSION, lifespan=lifespan)
    application.include_router(auth_router)

    @application.get("/health")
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

    return application


app = create_app()
