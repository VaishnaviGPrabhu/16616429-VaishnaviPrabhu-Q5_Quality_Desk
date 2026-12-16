"""Inspection reading capture, classification, bucket transfer, and history API."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr

from app.auth import AuthenticatedUser, require_permission
from app.classification import PartSpec, classify_measurement
from app.containment import _recalculate_quality_status, propagate_quarantine
from app.db import get_connection
from app.lots import LotPublic, _assert_conservation, _lot_public, _rollback_quietly
from app.permissions import can_void_reading

router = APIRouter(prefix="/api/lots", tags=["inspections"])
readings_router = APIRouter(prefix="/api/readings", tags=["inspections"])


class InspectionReadingCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    measured_value: StrictStr = Field(min_length=1, max_length=64)
    quantity: StrictInt = Field(default=1, gt=0)
    is_suspicious: StrictBool = False
    notes: StrictStr | None = Field(default=None, max_length=500)


class ReadingVoidRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    reason: StrictStr = Field(min_length=1, max_length=500)


class ReadingVoidPublic(BaseModel):
    id: int
    reading_id: int
    voided_by_user_id: int
    voided_by_name: str
    reason: str
    original_measured_value: str
    original_classification: str
    original_review_reason: str | None
    original_quantity: int
    created_at: str


class InspectionReadingPublic(BaseModel):
    id: int
    lot_id: int
    inspector_user_id: int
    inspector_name: str
    sequence_no: int
    measured_value: str
    classification: str
    review_reason: str | None
    is_terminal_scrap: bool
    terminal_scrap_reason: str | None
    is_valid: bool
    is_suspicious: bool
    quantity: int
    notes: str | None
    created_at: str
    void: ReadingVoidPublic | None = None


class InspectionRecordResponse(BaseModel):
    reading: InspectionReadingPublic
    lot: LotPublic
    quarantine_triggered: bool
    propagated_lot_ids: list[int] = Field(default_factory=list)


class ReadingVoidResponse(BaseModel):
    reading: InspectionReadingPublic
    void: ReadingVoidPublic
    lot: LotPublic
    valid_sequence_count: int
    recomputed_two_consecutive_scrap: bool


class LotEventPublic(BaseModel):
    id: int
    lot_id: int
    event_type: str
    actor_user_id: int | None
    actor_name: str | None
    details: dict[str, Any]
    created_at: str


def _utc_timestamp() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def _void_public(row: sqlite3.Row) -> ReadingVoidPublic:
    return ReadingVoidPublic(
        id=row["void_id"],
        reading_id=row["id"],
        voided_by_user_id=row["voided_by_user_id"],
        voided_by_name=row["voided_by_name"],
        reason=row["void_reason"],
        original_measured_value=row["original_measured_value"],
        original_classification=row["original_classification"],
        original_review_reason=row["original_review_reason"],
        original_quantity=row["original_quantity"],
        created_at=row["void_created_at"],
    )


def _reading_public(row: sqlite3.Row) -> InspectionReadingPublic:
    void_info: ReadingVoidPublic | None = None
    if "void_id" in row.keys() and row["void_id"] is not None:
        void_info = _void_public(row)
    return InspectionReadingPublic(
        id=row["id"],
        lot_id=row["lot_id"],
        inspector_user_id=row["inspector_user_id"],
        inspector_name=row["inspector_name"],
        sequence_no=row["sequence_no"],
        measured_value=row["measured_value"],
        classification=row["classification"],
        review_reason=row["review_reason"],
        is_terminal_scrap=bool(row["is_terminal_scrap"]),
        terminal_scrap_reason=row["terminal_scrap_reason"],
        is_valid=bool(row["is_valid"]),
        is_suspicious=bool(row["is_suspicious"]),
        quantity=row["quantity"],
        notes=row["notes"],
        created_at=row["created_at"],
        void=void_info,
    )


def _event_public(row: sqlite3.Row) -> LotEventPublic:
    return LotEventPublic(
        id=row["id"],
        lot_id=row["lot_id"],
        event_type=row["event_type"],
        actor_user_id=row["actor_user_id"],
        actor_name=row["actor_name"],
        details=json.loads(row["details_json"]),
        created_at=row["created_at"],
    )


def _destination_bucket(classification: str, source_field: str) -> str | None:
    if classification == "PASS":
        return "available_pass_qty"
    if classification == "REWORK":
        return "rework_qty"
    if classification == "SCRAP":
        return "scrap_qty"
    if classification == "REVIEW_REQUIRED":
        return None
    raise ValueError(f"Unsupported classification: {classification}")


def _apply_reading_update(
    connection: sqlite3.Connection,
    *,
    lot: sqlite3.Row,
    source_field: str,
    classification: str,
    quantity: int,
    now: str,
) -> tuple[str | None, str]:
    """Update lot buckets or ON_HOLD status using a guarded atomic SQL statement."""
    lot_id = lot["id"]
    if classification == "REVIEW_REQUIRED":
        cursor = connection.execute(
            """
            UPDATE lots
            SET quality_status = 'ON_HOLD',
                updated_at = ?
            WHERE id = ? AND quality_status = 'OPEN'
            """,
            (now, lot_id),
        )
        if cursor.rowcount != 1:
            raise HTTPException(status_code=409, detail="Concurrent lot modification")
        return None, "REVIEW_REQUIRED"

    dest_field = _destination_bucket(classification, source_field)
    if dest_field is None:
        raise RuntimeError("Missing destination bucket")

    if dest_field == source_field:
        cursor = connection.execute(
            f"""
            UPDATE lots
            SET updated_at = ?
            WHERE id = ? AND quality_status = 'OPEN' AND {source_field} >= ?
            """,
            (now, lot_id, quantity),
        )
    else:
        cursor = connection.execute(
            f"""
            UPDATE lots
            SET {source_field} = {source_field} - ?,
                {dest_field} = {dest_field} + ?,
                updated_at = ?
            WHERE id = ? AND quality_status = 'OPEN' AND {source_field} >= ?
            """,
            (quantity, quantity, now, lot_id, quantity),
        )
    if cursor.rowcount != 1:
        raise HTTPException(
            status_code=409,
            detail="Lot state changed or insufficient inspectable quantity",
        )
    return dest_field, "INSPECTED"


@router.post(
    "/{lot_id}/readings",
    response_model=InspectionRecordResponse,
    status_code=201,
)
def record_inspection_reading(
    lot_id: int,
    payload: InspectionReadingCreate,
    user: AuthenticatedUser = Depends(require_permission("record_reading")),
) -> InspectionRecordResponse:
    """Record and classify an inspection reading atomically inside BEGIN IMMEDIATE."""
    notes = payload.notes if payload.notes else None
    connection = get_connection()
    try:
        connection.isolation_level = None
        try:
            connection.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            raise HTTPException(
                status_code=409,
                detail="Database busy; concurrent modification detected",
            ) from exc

        try:
            lot = connection.execute(
                "SELECT * FROM lots WHERE id = ?", (lot_id,)
            ).fetchone()
            if lot is None:
                raise HTTPException(status_code=404, detail="Lot not found")

            if lot["quality_status"] != "OPEN":
                raise HTTPException(
                    status_code=409,
                    detail=f"Lot is not OPEN for inspection (status: {lot['quality_status']})",
                )

            if lot["lot_type"] == "INCOMING":
                source_field = "uninspected_qty"
            elif lot["lot_type"] == "REWORK":
                source_field = "rework_qty"
            else:
                raise HTTPException(
                    status_code=409,
                    detail=f"Lots of type {lot['lot_type']} cannot accept inspection readings",
                )

            if payload.quantity > lot[source_field]:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Insufficient {source_field} remaining "
                        f"({lot[source_field]} available, {payload.quantity} requested)"
                    ),
                )

            spec_row = connection.execute(
                "SELECT * FROM part_specs WHERE part_number = ?",
                (lot["part_number"],),
            ).fetchone()
            if spec_row is None:
                raise HTTPException(
                    status_code=409, detail="Part specification missing for lot"
                )
            spec = PartSpec.from_row(spec_row)

            outcome = classify_measurement(
                payload.measured_value,
                spec,
                rework_cycle=lot["rework_cycle"],
                operator_flagged_suspicious=payload.is_suspicious,
            )

            next_seq = connection.execute(
                "SELECT COALESCE(MAX(sequence_no), 0) + 1 FROM inspection_readings WHERE lot_id = ?",
                (lot_id,),
            ).fetchone()[0]

            now = _utc_timestamp()
            cursor = connection.execute(
                """
                INSERT INTO inspection_readings (
                    lot_id, inspector_user_id, sequence_no, measured_value,
                    classification, review_reason, is_terminal_scrap,
                    terminal_scrap_reason, is_valid, is_suspicious,
                    quantity, notes, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?)
                """,
                (
                    lot_id,
                    user.id,
                    next_seq,
                    payload.measured_value,
                    outcome.classification,
                    outcome.review_reason,
                    1 if outcome.is_terminal_scrap else 0,
                    outcome.terminal_scrap_reason,
                    1 if outcome.is_suspicious else 0,
                    payload.quantity,
                    notes,
                    now,
                ),
            )
            reading_id = cursor.lastrowid

            dest_field, base_event_type = _apply_reading_update(
                connection,
                lot=lot,
                source_field=source_field,
                classification=outcome.classification,
                quantity=payload.quantity,
                now=now,
            )
            event_type = (
                "TERMINAL_SCRAP" if outcome.is_terminal_scrap else base_event_type
            )

            updated_lot = connection.execute(
                "SELECT * FROM lots WHERE id = ?", (lot_id,)
            ).fetchone()
            _assert_conservation(updated_lot)

            reading_details = json.dumps(
                {
                    "reading_id": reading_id,
                    "sequence_no": next_seq,
                    "measured_value": payload.measured_value,
                    "classification": outcome.classification,
                    "review_reason": outcome.review_reason,
                    "is_terminal_scrap": outcome.is_terminal_scrap,
                    "terminal_scrap_reason": outcome.terminal_scrap_reason,
                    "is_suspicious": outcome.is_suspicious,
                    "quantity": payload.quantity,
                    "source_bucket": source_field if dest_field else None,
                    "destination_bucket": dest_field,
                    "resulting_status": updated_lot["quality_status"],
                    "notes": notes,
                },
                separators=(",", ":"),
            )
            connection.execute(
                """
                INSERT INTO lot_events (
                    lot_id, event_type, actor_user_id, details_json, created_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (lot_id, event_type, user.id, reading_details, now),
            )

            quarantine_triggered = False
            propagated_lot_ids: list[int] = []
            if outcome.classification != "REVIEW_REQUIRED":
                recent_valid = connection.execute(
                    """
                    SELECT id, sequence_no, classification
                    FROM inspection_readings
                    WHERE lot_id = ?
                      AND is_valid = 1
                      AND classification <> 'REVIEW_REQUIRED'
                    ORDER BY sequence_no DESC
                    LIMIT 2
                    """,
                    (lot_id,),
                ).fetchall()
                if (
                    len(recent_valid) == 2
                    and recent_valid[0]["classification"] == "SCRAP"
                    and recent_valid[1]["classification"] == "SCRAP"
                ):
                    quarantine_triggered = True
                    connection.execute(
                        """
                        UPDATE lots
                        SET quality_status = 'QUARANTINED',
                            quarantine_reason = 'TWO_CONSECUTIVE_SCRAP',
                            updated_at = ?
                        WHERE id = ?
                        """,
                        (now, lot_id),
                    )
                    quarantine_details = json.dumps(
                        {
                            "trigger": "TWO_CONSECUTIVE_SCRAP",
                            "reading_ids": [recent_valid[1]["id"], recent_valid[0]["id"]],
                            "sequence_numbers": [
                                recent_valid[1]["sequence_no"],
                                recent_valid[0]["sequence_no"],
                            ],
                        },
                        separators=(",", ":"),
                    )
                    connection.execute(
                        """
                        INSERT INTO lot_events (
                            lot_id, event_type, actor_user_id, details_json, created_at
                        ) VALUES (?, 'QUARANTINED', ?, ?, ?)
                        """,
                        (lot_id, user.id, quarantine_details, now),
                    )
                    updated_lot = connection.execute(
                        "SELECT * FROM lots WHERE id = ?", (lot_id,)
                    ).fetchone()
                    _assert_conservation(updated_lot)
                    propagated_lot_ids = propagate_quarantine(
                        connection,
                        source_lot_id=lot_id,
                        actor_user_id=user.id,
                        now=now,
                    )

            reading_row = connection.execute(
                """
                SELECT r.*, u.name AS inspector_name
                FROM inspection_readings AS r
                JOIN users AS u ON u.id = r.inspector_user_id
                WHERE r.id = ?
                """,
                (reading_id,),
            ).fetchone()

            connection.execute("COMMIT")
            return InspectionRecordResponse(
                reading=_reading_public(reading_row),
                lot=_lot_public(updated_lot),
                quarantine_triggered=quarantine_triggered,
                propagated_lot_ids=propagated_lot_ids,
            )
        except HTTPException:
            _rollback_quietly(connection)
            raise
        except (sqlite3.IntegrityError, sqlite3.OperationalError) as exc:
            _rollback_quietly(connection)
            raise HTTPException(
                status_code=409,
                detail="Concurrent modification or constraint conflict",
            ) from exc
        except Exception:
            _rollback_quietly(connection)
            raise
    finally:
        connection.close()


@router.get("/{lot_id}/readings", response_model=list[InspectionReadingPublic])
def list_lot_readings(
    lot_id: int,
    _: AuthenticatedUser = Depends(require_permission("view_all")),
) -> list[InspectionReadingPublic]:
    """Return all recorded inspection readings for a lot in sequence order."""
    connection = get_connection()
    try:
        lot_exists = connection.execute(
            "SELECT 1 FROM lots WHERE id = ?", (lot_id,)
        ).fetchone()
        if lot_exists is None:
            raise HTTPException(status_code=404, detail="Lot not found")

        rows = connection.execute(
            """
            SELECT r.*, u.name AS inspector_name,
                   rv.id AS void_id,
                   rv.voided_by_user_id,
                   vu.name AS voided_by_name,
                   rv.reason AS void_reason,
                   rv.original_measured_value,
                   rv.original_classification,
                   rv.original_review_reason,
                   rv.original_quantity,
                   rv.created_at AS void_created_at
            FROM inspection_readings AS r
            JOIN users AS u ON u.id = r.inspector_user_id
            LEFT JOIN reading_voids AS rv ON rv.reading_id = r.id
            LEFT JOIN users AS vu ON vu.id = rv.voided_by_user_id
            WHERE r.lot_id = ?
            ORDER BY r.sequence_no ASC
            """,
            (lot_id,),
        ).fetchall()
        return [_reading_public(row) for row in rows]
    finally:
        connection.close()


def _reverse_reading_quantity(
    connection: sqlite3.Connection,
    *,
    lot: sqlite3.Row,
    classification: str,
    quantity: int,
    now: str,
) -> tuple[str | None, str | None]:
    """Safely reverse a reading's bucket movement, or reject 409 if moved onward."""
    if classification == "REVIEW_REQUIRED":
        return None, None

    if lot["lot_type"] == "INCOMING":
        source_field = "uninspected_qty"
    elif lot["lot_type"] == "REWORK":
        source_field = "rework_qty"
    else:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot void reading on lot of type {lot['lot_type']}",
        )

    if classification == "PASS":
        dest_field = "available_pass_qty"
    elif classification == "REWORK":
        dest_field = "rework_qty"
    elif classification == "SCRAP":
        dest_field = "scrap_qty"
    else:
        raise HTTPException(status_code=409, detail="Unsupported reading classification")

    if lot[dest_field] < quantity:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Cannot void reading: {quantity} units no longer remain in "
                f"{dest_field} ({lot[dest_field]} available; quantity moved downstream)"
            ),
        )

    if dest_field == source_field:
        cursor = connection.execute(
            f"""
            UPDATE lots
            SET updated_at = ?
            WHERE id = ? AND {dest_field} >= ?
            """,
            (now, lot["id"], quantity),
        )
    else:
        cursor = connection.execute(
            f"""
            UPDATE lots
            SET {dest_field} = {dest_field} - ?,
                {source_field} = {source_field} + ?,
                updated_at = ?
            WHERE id = ? AND {dest_field} >= ?
            """,
            (quantity, quantity, now, lot["id"], quantity),
        )
    if cursor.rowcount != 1:
        raise HTTPException(
            status_code=409,
            detail="Concurrent modification or quantity moved downstream",
        )
    return dest_field, source_field


@readings_router.post("/{reading_id}/void", response_model=ReadingVoidResponse)
def void_inspection_reading(
    reading_id: int,
    payload: ReadingVoidRequest,
    user: AuthenticatedUser = Depends(require_permission("void_reading")),
) -> ReadingVoidResponse:
    """Void an inspection reading with mandatory reason, safe reversal, and audit trail."""
    now = _utc_timestamp()
    connection = get_connection()
    try:
        connection.isolation_level = None
        try:
            connection.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            raise HTTPException(
                status_code=409,
                detail="Database busy; concurrent modification detected",
            ) from exc

        try:
            reading = connection.execute(
                """
                SELECT r.*, u.name AS inspector_name
                FROM inspection_readings AS r
                JOIN users AS u ON u.id = r.inspector_user_id
                WHERE r.id = ?
                """,
                (reading_id,),
            ).fetchone()
            if reading is None:
                raise HTTPException(status_code=404, detail="Reading not found")

            if not can_void_reading(
                actor_user_id=user.id,
                actor_role=user.role,
                reading_inspector_user_id=reading["inspector_user_id"],
            ):
                raise HTTPException(
                    status_code=403,
                    detail="Inspectors may only void their own recorded readings",
                )

            existing_void = connection.execute(
                "SELECT 1 FROM reading_voids WHERE reading_id = ?", (reading_id,)
            ).fetchone()
            if not reading["is_valid"] or existing_void is not None:
                raise HTTPException(
                    status_code=409, detail="Reading has already been voided"
                )

            lot = connection.execute(
                "SELECT * FROM lots WHERE id = ?", (reading["lot_id"],)
            ).fetchone()
            if lot is None:
                raise HTTPException(status_code=404, detail="Lot not found")
            if lot["quality_status"] == "CLOSED":
                raise HTTPException(
                    status_code=409,
                    detail="Cannot void reading on a CLOSED lot whose quantity moved downstream",
                )

            reversed_from, reversed_to = _reverse_reading_quantity(
                connection,
                lot=lot,
                classification=reading["classification"],
                quantity=reading["quantity"],
                now=now,
            )

            void_update = connection.execute(
                "UPDATE inspection_readings SET is_valid = 0 WHERE id = ? AND is_valid = 1",
                (reading_id,),
            )
            if void_update.rowcount != 1:
                raise HTTPException(
                    status_code=409, detail="Concurrent reading void detected"
                )

            connection.execute(
                """
                INSERT INTO reading_voids (
                    reading_id, voided_by_user_id, reason,
                    original_measured_value, original_classification,
                    original_review_reason, original_quantity, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    reading_id,
                    user.id,
                    payload.reason,
                    reading["measured_value"],
                    reading["classification"],
                    reading["review_reason"],
                    reading["quantity"],
                    now,
                ),
            )

            lot_after_reversal = connection.execute(
                "SELECT * FROM lots WHERE id = ?", (lot["id"],)
            ).fetchone()
            # Never clear QUARANTINED; only resolve review ON_HOLD if no other obligations remain.
            new_status = _recalculate_quality_status(connection, lot_after_reversal)
            if new_status != lot_after_reversal["quality_status"]:
                connection.execute(
                    "UPDATE lots SET quality_status = ?, updated_at = ? WHERE id = ?",
                    (new_status, now, lot["id"]),
                )

            updated_lot = connection.execute(
                "SELECT * FROM lots WHERE id = ?", (lot["id"],)
            ).fetchone()
            _assert_conservation(updated_lot)

            valid_rows = connection.execute(
                """
                SELECT classification
                FROM inspection_readings
                WHERE lot_id = ? AND is_valid = 1
                ORDER BY sequence_no ASC
                """,
                (lot["id"],),
            ).fetchall()
            valid_classified = [
                r["classification"]
                for r in valid_rows
                if r["classification"] != "REVIEW_REQUIRED"
            ]
            recomputed_two_scrap = (
                len(valid_classified) >= 2
                and valid_classified[-1] == "SCRAP"
                and valid_classified[-2] == "SCRAP"
            )

            void_details = json.dumps(
                {
                    "reading_id": reading_id,
                    "sequence_no": reading["sequence_no"],
                    "original_measured_value": reading["measured_value"],
                    "original_classification": reading["classification"],
                    "original_review_reason": reading["review_reason"],
                    "original_quantity": reading["quantity"],
                    "reversed_from_bucket": reversed_from,
                    "reversed_to_bucket": reversed_to,
                    "reason": payload.reason,
                    "valid_sequence_count": len(valid_rows),
                    "recomputed_two_consecutive_scrap": recomputed_two_scrap,
                    "resulting_status": updated_lot["quality_status"],
                },
                separators=(",", ":"),
            )
            connection.execute(
                """
                INSERT INTO lot_events (
                    lot_id, event_type, actor_user_id, details_json, created_at
                ) VALUES (?, 'VOIDED', ?, ?, ?)
                """,
                (lot["id"], user.id, void_details, now),
            )

            updated_reading = connection.execute(
                """
                SELECT r.*, u.name AS inspector_name,
                       rv.id AS void_id,
                       rv.voided_by_user_id,
                       vu.name AS voided_by_name,
                       rv.reason AS void_reason,
                       rv.original_measured_value,
                       rv.original_classification,
                       rv.original_review_reason,
                       rv.original_quantity,
                       rv.created_at AS void_created_at
                FROM inspection_readings AS r
                JOIN users AS u ON u.id = r.inspector_user_id
                JOIN reading_voids AS rv ON rv.reading_id = r.id
                JOIN users AS vu ON vu.id = rv.voided_by_user_id
                WHERE r.id = ?
                """,
                (reading_id,),
            ).fetchone()
            assert updated_reading is not None

            connection.execute("COMMIT")
            reading_public = _reading_public(updated_reading)
            assert reading_public.void is not None
            return ReadingVoidResponse(
                reading=reading_public,
                void=reading_public.void,
                lot=_lot_public(updated_lot),
                valid_sequence_count=len(valid_rows),
                recomputed_two_consecutive_scrap=recomputed_two_scrap,
            )
        except HTTPException:
            _rollback_quietly(connection)
            raise
        except (sqlite3.IntegrityError, sqlite3.OperationalError) as exc:
            _rollback_quietly(connection)
            raise HTTPException(
                status_code=409,
                detail="Concurrent modification or constraint conflict",
            ) from exc
        except Exception:
            _rollback_quietly(connection)
            raise
    finally:
        connection.close()


@router.get("/{lot_id}/events", response_model=list[LotEventPublic])
def list_lot_events(
    lot_id: int,
    _: AuthenticatedUser = Depends(require_permission("view_all")),
) -> list[LotEventPublic]:
    """Return the append-only audit event log for a lot."""
    connection = get_connection()
    try:
        lot_exists = connection.execute(
            "SELECT 1 FROM lots WHERE id = ?", (lot_id,)
        ).fetchone()
        if lot_exists is None:
            raise HTTPException(status_code=404, detail="Lot not found")

        rows = connection.execute(
            """
            SELECT e.*, u.name AS actor_name
            FROM lot_events AS e
            LEFT JOIN users AS u ON u.id = e.actor_user_id
            WHERE e.lot_id = ?
            ORDER BY e.id ASC
            """,
            (lot_id,),
        ).fetchall()
        return [_event_public(row) for row in rows]
    finally:
        connection.close()
