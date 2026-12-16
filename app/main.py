"""FastAPI entry point for the Quality Inspection & Scrap Containment Desk."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.auth import router as auth_router
from app.containment import router as containment_router
from app.containment import sorts_router
from app.db import check_database, initialize_database
from app.dispatch import api_clients_router, dispatch_router
from app.inspections import readings_router
from app.inspections import router as inspections_router
from app.lot_operations import router as lot_operations_router
from app.lots import router as lots_router
from app.read_views import router as read_views_router

APP_TITLE = "Quality Inspection & Scrap Containment Desk"
APP_VERSION = "0.1.0"
STATIC_DIR = Path(__file__).resolve().parent / "static"


def create_app() -> FastAPI:
    """Build the FastAPI application with routes and lifespan startup."""

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        initialize_database()
        yield

    application = FastAPI(title=APP_TITLE, version=APP_VERSION, lifespan=lifespan)
    application.include_router(auth_router)
    application.include_router(lots_router)
    application.include_router(inspections_router)
    application.include_router(lot_operations_router)
    application.include_router(containment_router)
    application.include_router(sorts_router)
    application.include_router(readings_router)
    application.include_router(api_clients_router)
    application.include_router(dispatch_router)
    application.include_router(read_views_router)

    STATIC_DIR.mkdir(parents=True, exist_ok=True)
    application.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @application.get("/", include_in_schema=False)
    def index() -> FileResponse:
        """Serve the Quality Inspection & Scrap Containment Desk single-page UI."""
        return FileResponse(STATIC_DIR / "index.html")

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
