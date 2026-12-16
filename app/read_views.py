"""Read-only endpoints supporting dashboard activity, specs, and containment queues."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from app.auth import AuthenticatedUser, require_permission
from app.db import get_connection

router = APIRouter(prefix="/api", tags=["read-views"])


class PartSpecPublic(BaseModel):
    part_number: str
    nominal_mm: str | None
    nominal_tolerance_mm: str | None
    pass_min_mm: str
    pass_max_mm: str
    rework_min_mm: str | None
    rework_max_mm: str | None
    scrap_below_mm: str | None
    scrap_above_mm: str | None
    review_policy: str


class RecentReadingItem(BaseModel):
    id: int
    lot_id: int
    lot_code: str
    part_number: str
    sequence_no: int
    measured_value: str
    classification: str
    review_reason: str | None
    is_terminal_scrap: bool
    is_valid: bool
    is_suspicious: bool
    quantity: int
    inspector_name: str
    void_reason: str | None
    created_at: str


class RecentEventItem(BaseModel):
    id: int
    lot_id: int
    lot_code: str
    event_type: str
    actor_name: str | None
    details: dict[str, Any]
    created_at: str


class PendingSortItem(BaseModel):
    id: int
    lot_id: int
    lot_code: str
    part_number: str
    lot_quality_status: str
    affected_qty: int
    inspected_qty: int
    outcome: str | None
    status: str
    performed_by_name: str
    performed_at: str


class RecentFinalInspectionItem(BaseModel):
    id: int
    lot_id: int
    lot_code: str
    part_number: str
    lot_quality_status: str
    result: str
    reason: str | None
    performed_by_name: str
    created_at: str


class ActivitySummaryResponse(BaseModel):
    recent_readings: list[RecentReadingItem]
    recent_events: list[RecentEventItem]
    pending_sorts: list[PendingSortItem]
    recent_final_inspections: list[RecentFinalInspectionItem]


@router.get("/part-specs", response_model=list[PartSpecPublic])
def list_part_specs(
    _: AuthenticatedUser = Depends(require_permission("view_all")),
) -> list[PartSpecPublic]:
    """Return all seeded part specifications from SQLite."""
    connection = get_connection()
    try:
        rows = connection.execute(
            "SELECT * FROM part_specs ORDER BY part_number ASC"
        ).fetchall()
        return [
            PartSpecPublic(
                part_number=row["part_number"],
                nominal_mm=row["nominal_mm"],
                nominal_tolerance_mm=row["nominal_tolerance_mm"],
                pass_min_mm=row["pass_min_mm"],
                pass_max_mm=row["pass_max_mm"],
                rework_min_mm=row["rework_min_mm"],
                rework_max_mm=row["rework_max_mm"],
                scrap_below_mm=row["scrap_below_mm"],
                scrap_above_mm=row["scrap_above_mm"],
                review_policy=row["review_policy"],
            )
            for row in rows
        ]
    finally:
        connection.close()


@router.get("/activity", response_model=ActivitySummaryResponse)
def get_activity_summary(
    limit: int = Query(default=15, ge=1, le=50),
    _: AuthenticatedUser = Depends(require_permission("view_all")),
) -> ActivitySummaryResponse:
    """Return read-only recent readings, events, pending sorts, and final inspections."""
    connection = get_connection()
    try:
        reading_rows = connection.execute(
            """
            SELECT r.id, r.lot_id, l.lot_code, l.part_number, r.sequence_no,
                   r.measured_value, r.classification, r.review_reason,
                   r.is_terminal_scrap, r.is_valid, r.is_suspicious, r.quantity,
                   u.name AS inspector_name, rv.reason AS void_reason, r.created_at
            FROM inspection_readings AS r
            JOIN lots AS l ON l.id = r.lot_id
            JOIN users AS u ON u.id = r.inspector_user_id
            LEFT JOIN reading_voids AS rv ON rv.reading_id = r.id
            ORDER BY r.id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

        event_rows = connection.execute(
            """
            SELECT e.id, e.lot_id, l.lot_code, e.event_type,
                   u.name AS actor_name, e.details_json, e.created_at
            FROM lot_events AS e
            JOIN lots AS l ON l.id = e.lot_id
            LEFT JOIN users AS u ON u.id = e.actor_user_id
            ORDER BY e.id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

        sort_rows = connection.execute(
            """
            SELECT cs.id, cs.lot_id, l.lot_code, l.part_number,
                   l.quality_status AS lot_quality_status,
                   cs.affected_qty, cs.inspected_qty, cs.outcome, cs.status,
                   u.name AS performed_by_name, cs.performed_at
            FROM containment_sorts AS cs
            JOIN lots AS l ON l.id = cs.lot_id
            JOIN users AS u ON u.id = cs.performed_by_user_id
            WHERE cs.status IN ('IN_PROGRESS', 'COMPLETED_PENDING_APPROVAL')
            ORDER BY cs.id DESC
            """
        ).fetchall()

        final_rows = connection.execute(
            """
            SELECT f.id, f.lot_id, l.lot_code, l.part_number,
                   l.quality_status AS lot_quality_status,
                   f.result, f.reason, u.name AS performed_by_name, f.created_at
            FROM final_inspections AS f
            JOIN lots AS l ON l.id = f.lot_id
            JOIN users AS u ON u.id = f.performed_by_user_id
            ORDER BY f.id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

        return ActivitySummaryResponse(
            recent_readings=[
                RecentReadingItem(
                    id=r["id"],
                    lot_id=r["lot_id"],
                    lot_code=r["lot_code"],
                    part_number=r["part_number"],
                    sequence_no=r["sequence_no"],
                    measured_value=r["measured_value"],
                    classification=r["classification"],
                    review_reason=r["review_reason"],
                    is_terminal_scrap=bool(r["is_terminal_scrap"]),
                    is_valid=bool(r["is_valid"]),
                    is_suspicious=bool(r["is_suspicious"]),
                    quantity=r["quantity"],
                    inspector_name=r["inspector_name"],
                    void_reason=r["void_reason"],
                    created_at=r["created_at"],
                )
                for r in reading_rows
            ],
            recent_events=[
                RecentEventItem(
                    id=e["id"],
                    lot_id=e["lot_id"],
                    lot_code=e["lot_code"],
                    event_type=e["event_type"],
                    actor_name=e["actor_name"],
                    details=json.loads(e["details_json"]),
                    created_at=e["created_at"],
                )
                for e in event_rows
            ],
            pending_sorts=[
                PendingSortItem(
                    id=s["id"],
                    lot_id=s["lot_id"],
                    lot_code=s["lot_code"],
                    part_number=s["part_number"],
                    lot_quality_status=s["lot_quality_status"],
                    affected_qty=s["affected_qty"],
                    inspected_qty=s["inspected_qty"],
                    outcome=s["outcome"],
                    status=s["status"],
                    performed_by_name=s["performed_by_name"],
                    performed_at=s["performed_at"],
                )
                for s in sort_rows
            ],
            recent_final_inspections=[
                RecentFinalInspectionItem(
                    id=f["id"],
                    lot_id=f["lot_id"],
                    lot_code=f["lot_code"],
                    part_number=f["part_number"],
                    lot_quality_status=f["lot_quality_status"],
                    result=f["result"],
                    reason=f["reason"],
                    performed_by_name=f["performed_by_name"],
                    created_at=f["created_at"],
                )
                for f in final_rows
            ],
        )
    finally:
        connection.close()
