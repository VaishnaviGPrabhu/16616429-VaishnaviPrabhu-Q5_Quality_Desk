"""Final inspections, quarantine propagation, and manual hold/quarantine management."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr, model_validator

from app.auth import AuthenticatedUser, require_permission
from app.db import get_connection
from app.lots import LotPublic, _assert_conservation, _lot_public, _rollback_quietly

router = APIRouter(prefix="/api/lots", tags=["containment"])
sorts_router = APIRouter(prefix="/api/containment-sorts", tags=["containment"])


class FinalInspectionCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    result: Literal["PASS", "FAIL"]
    reason: StrictStr | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_reason_on_fail(self) -> FinalInspectionCreate:
        if self.result == "FAIL" and (self.reason is None or not self.reason):
            raise ValueError("Reason is required when final inspection result is FAIL")
        return self


class FinalInspectionPublic(BaseModel):
    id: int
    lot_id: int
    result: str
    performed_by_user_id: int
    performed_by_name: str
    reason: str | None
    created_at: str


class FinalInspectionResponse(BaseModel):
    final_inspection: FinalInspectionPublic
    lot: LotPublic
    quarantine_triggered: bool
    propagated_lot_ids: list[int]


class ReasonRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    reason: StrictStr = Field(min_length=1, max_length=500)


class ReleaseHoldRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    reason: StrictStr = Field(min_length=1, max_length=500)
    hold_event_id: StrictInt | None = Field(default=None, gt=0)


class HoldRecordPublic(BaseModel):
    event_id: int
    lot_id: int
    reason: str
    actor_user_id: int | None
    actor_name: str | None
    created_at: str


class HoldActionResponse(BaseModel):
    lot: LotPublic
    event_id: int
    active_holds: list[HoldRecordPublic]
    unresolved_review_count: int


class QuarantineActionResponse(BaseModel):
    lot: LotPublic
    quarantine_applied: bool
    propagated_lot_ids: list[int]


class LotHoldSummaryResponse(BaseModel):
    lot: LotPublic
    active_holds: list[HoldRecordPublic]
    unresolved_review_count: int
    has_active_quarantine: bool


class ContainmentSortCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    inspected_qty: StrictInt = Field(ge=0)
    affected_qty: StrictInt | None = Field(default=None, ge=0)
    outcome: StrictStr | None = Field(default=None, max_length=1000)
    complete: StrictBool | None = None


class ContainmentSortCompleteRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    inspected_qty: StrictInt = Field(ge=0)
    outcome: StrictStr = Field(min_length=1, max_length=1000)


class SortDecisionRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    reason: StrictStr = Field(min_length=1, max_length=500)


class ContainmentSortPublic(BaseModel):
    id: int
    lot_id: int
    quarantine_event_id: int
    affected_qty: int
    inspected_qty: int
    outcome: str | None
    performed_by_user_id: int
    performed_by_name: str
    performed_at: str
    status: str
    approved_by_user_id: int | None
    approved_by_name: str | None
    approved_at: str | None
    approval_reason: str | None
    created_at: str


class ContainmentSortActionResponse(BaseModel):
    containment_sort: ContainmentSortPublic
    lot: LotPublic
    quarantine_cleared: bool


def _utc_timestamp() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def _begin_immediate(connection: sqlite3.Connection) -> None:
    connection.isolation_level = None
    try:
        connection.execute("BEGIN IMMEDIATE")
    except sqlite3.OperationalError as exc:
        raise HTTPException(
            status_code=409,
            detail="Database busy; concurrent modification detected",
        ) from exc


def _last_quarantine_cleared_event_id(
    connection: sqlite3.Connection, lot_id: int
) -> int:
    row = connection.execute(
        """
        SELECT COALESCE(MAX(id), 0) AS max_id
        FROM lot_events
        WHERE lot_id = ? AND event_type = 'QUARANTINE_CLEARED'
        """,
        (lot_id,),
    ).fetchone()
    return int(row["max_id"]) if row is not None else 0


def _has_active_quarantine(connection: sqlite3.Connection, lot: sqlite3.Row) -> bool:
    if lot["quality_status"] == "QUARANTINED":
        return True
    last_cleared_id = _last_quarantine_cleared_event_id(connection, lot["id"])
    row = connection.execute(
        """
        SELECT 1
        FROM lot_events
        WHERE lot_id = ?
          AND id > ?
          AND event_type IN ('QUARANTINED', 'QUARANTINE_PROPAGATED', 'FINAL_INSPECTION_FAILED')
        LIMIT 1
        """,
        (lot["id"], last_cleared_id),
    ).fetchone()
    return row is not None


def _has_direct_quarantine(connection: sqlite3.Connection, lot: sqlite3.Row) -> bool:
    last_cleared_id = _last_quarantine_cleared_event_id(connection, lot["id"])
    row = connection.execute(
        """
        SELECT 1
        FROM lot_events
        WHERE lot_id = ?
          AND id > ?
          AND event_type IN ('QUARANTINED', 'FINAL_INSPECTION_FAILED')
        LIMIT 1
        """,
        (lot["id"], last_cleared_id),
    ).fetchone()
    if row is not None:
        return True
    reason = lot["quarantine_reason"] or ""
    return lot["quality_status"] == "QUARANTINED" and not reason.startswith(
        "PROPAGATED_FROM_PARENT:"
    )


def _active_manual_holds(
    connection: sqlite3.Connection, lot_id: int
) -> list[HoldRecordPublic]:
    held_rows = connection.execute(
        """
        SELECT e.id, e.lot_id, e.actor_user_id, u.name AS actor_name,
               e.details_json, e.created_at
        FROM lot_events AS e
        LEFT JOIN users AS u ON u.id = e.actor_user_id
        WHERE e.lot_id = ? AND e.event_type = 'HELD'
        ORDER BY e.id ASC
        """,
        (lot_id,),
    ).fetchall()

    released_rows = connection.execute(
        """
        SELECT details_json
        FROM lot_events
        WHERE lot_id = ? AND event_type = 'HOLD_RELEASED'
        ORDER BY id ASC
        """,
        (lot_id,),
    ).fetchall()

    released_ids: set[int] = set()
    for rel in released_rows:
        details = json.loads(rel["details_json"])
        released_id = details.get("released_hold_event_id")
        if isinstance(released_id, int):
            released_ids.add(released_id)

    active: list[HoldRecordPublic] = []
    for row in held_rows:
        if row["id"] in released_ids:
            continue
        details = json.loads(row["details_json"])
        active.append(
            HoldRecordPublic(
                event_id=row["id"],
                lot_id=row["lot_id"],
                reason=str(details.get("reason", "")),
                actor_user_id=row["actor_user_id"],
                actor_name=row["actor_name"],
                created_at=row["created_at"],
            )
        )
    return active


def _unresolved_review_count(connection: sqlite3.Connection, lot_id: int) -> int:
    row = connection.execute(
        """
        SELECT COUNT(*) AS cnt
        FROM inspection_readings
        WHERE lot_id = ?
          AND is_valid = 1
          AND classification = 'REVIEW_REQUIRED'
        """,
        (lot_id,),
    ).fetchone()
    return int(row["cnt"]) if row is not None else 0


def _recalculate_quality_status(
    connection: sqlite3.Connection, lot: sqlite3.Row
) -> str:
    if lot["quality_status"] == "CLOSED":
        return "CLOSED"
    if _has_active_quarantine(connection, lot):
        return "QUARANTINED"
    if _active_manual_holds(connection, lot["id"]) or _unresolved_review_count(
        connection, lot["id"]
    ) > 0:
        return "ON_HOLD"
    return "OPEN"


def _is_affected_for_propagation(lot: sqlite3.Row) -> bool:
    """Only non-GOOD_PACKED descendants holding unverified/unreleased quantity propagate."""
    if lot["lot_type"] == "GOOD_PACKED":
        return False
    return (
        lot["uninspected_qty"] > 0
        or lot["available_pass_qty"] > 0
        or lot["rework_qty"] > 0
    )


def _collect_descendants(
    connection: sqlite3.Connection, source_lot: sqlite3.Row
) -> list[sqlite3.Row]:
    root_id = (
        source_lot["root_lot_id"]
        if source_lot["root_lot_id"] is not None
        else source_lot["id"]
    )
    family_rows = connection.execute(
        "SELECT * FROM lots WHERE root_lot_id = ? OR id = ? ORDER BY id ASC",
        (root_id, root_id),
    ).fetchall()

    children_by_parent: dict[int, list[sqlite3.Row]] = {}
    for row in family_rows:
        parent_id = row["parent_lot_id"]
        if parent_id is not None:
            children_by_parent.setdefault(parent_id, []).append(row)

    descendants: list[sqlite3.Row] = []
    queue: list[int] = [source_lot["id"]]
    visited: set[int] = {source_lot["id"]}
    while queue:
        current_id = queue.pop(0)
        for child in children_by_parent.get(current_id, []):
            child_id = child["id"]
            if child_id in visited:
                continue
            visited.add(child_id)
            descendants.append(child)
            queue.append(child_id)
    return descendants


def propagate_quarantine(
    connection: sqlite3.Connection,
    *,
    source_lot_id: int,
    actor_user_id: int,
    now: str,
) -> list[int]:
    """Propagate quarantine downward to affected non-GOOD_PACKED descendants."""
    source_lot = connection.execute(
        "SELECT * FROM lots WHERE id = ?", (source_lot_id,)
    ).fetchone()
    if source_lot is None:
        return []

    propagation_reason = f"PROPAGATED_FROM_PARENT:{source_lot['lot_code']}"
    propagated_ids: list[int] = []

    for descendant in _collect_descendants(connection, source_lot):
        _assert_conservation(descendant)
        if not _is_affected_for_propagation(descendant):
            continue
        if descendant["quality_status"] == "QUARANTINED":
            # Preserve direct quarantine or prior propagation without duplicate events.
            continue

        cursor = connection.execute(
            """
            UPDATE lots
            SET quality_status = 'QUARANTINED',
                quarantine_reason = ?,
                updated_at = ?
            WHERE id = ? AND quality_status <> 'QUARANTINED'
            """,
            (propagation_reason, now, descendant["id"]),
        )
        if cursor.rowcount != 1:
            raise HTTPException(
                status_code=409, detail="Concurrent descendant lot modification"
            )

        updated_desc = connection.execute(
            "SELECT * FROM lots WHERE id = ?", (descendant["id"],)
        ).fetchone()
        _assert_conservation(updated_desc)

        details = json.dumps(
            {
                "source_lot_id": source_lot["id"],
                "source_lot_code": source_lot["lot_code"],
                "reason": propagation_reason,
                "previous_status": descendant["quality_status"],
                "affected_uninspected_qty": descendant["uninspected_qty"],
                "affected_available_pass_qty": descendant["available_pass_qty"],
                "affected_rework_qty": descendant["rework_qty"],
            },
            separators=(",", ":"),
        )
        connection.execute(
            """
            INSERT INTO lot_events (
                lot_id, event_type, actor_user_id, details_json, created_at
            ) VALUES (?, 'QUARANTINE_PROPAGATED', ?, ?, ?)
            """,
            (descendant["id"], actor_user_id, details, now),
        )
        propagated_ids.append(descendant["id"])

    return propagated_ids


def _final_inspection_public(row: sqlite3.Row) -> FinalInspectionPublic:
    return FinalInspectionPublic(
        id=row["id"],
        lot_id=row["lot_id"],
        result=row["result"],
        performed_by_user_id=row["performed_by_user_id"],
        performed_by_name=row["performed_by_name"],
        reason=row["reason"],
        created_at=row["created_at"],
    )


@router.post(
    "/{lot_id}/final-inspections",
    response_model=FinalInspectionResponse,
    status_code=201,
)
def record_final_inspection(
    lot_id: int,
    payload: FinalInspectionCreate,
    user: AuthenticatedUser = Depends(require_permission("record_final_inspection")),
) -> FinalInspectionResponse:
    """Record explicit final-inspection PASS or FAIL (FAIL auto-quarantines & propagates)."""
    reason = payload.reason if payload.reason else None
    now = _utc_timestamp()

    connection = get_connection()
    try:
        _begin_immediate(connection)
        try:
            lot = connection.execute(
                "SELECT * FROM lots WHERE id = ?", (lot_id,)
            ).fetchone()
            if lot is None:
                raise HTTPException(status_code=404, detail="Lot not found")

            if lot["quality_status"] == "CLOSED" or lot["total_qty"] == 0:
                raise HTTPException(
                    status_code=409,
                    detail="Closed or empty lots cannot undergo final inspection",
                )

            last_cleared_id = _last_quarantine_cleared_event_id(connection, lot_id)
            duplicate_event = connection.execute(
                """
                SELECT event_type
                FROM lot_events
                WHERE lot_id = ?
                  AND id > ?
                  AND event_type IN ('FINAL_INSPECTION_PASSED', 'FINAL_INSPECTION_FAILED')
                ORDER BY id DESC
                LIMIT 1
                """,
                (lot_id, last_cleared_id),
            ).fetchone()
            if duplicate_event is not None:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "Final inspection already recorded for this lot in the "
                        "current inspection cycle"
                    ),
                )

            cursor = connection.execute(
                """
                INSERT INTO final_inspections (
                    lot_id, result, performed_by_user_id, reason, created_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (lot_id, payload.result, user.id, reason, now),
            )
            final_id = cursor.lastrowid

            quarantine_triggered = False
            propagated_ids: list[int] = []

            if payload.result == "PASS":
                updated_lot = lot
                _assert_conservation(updated_lot)
                details = json.dumps(
                    {
                        "final_inspection_id": final_id,
                        "result": "PASS",
                        "reason": reason,
                        "resulting_status": updated_lot["quality_status"],
                    },
                    separators=(",", ":"),
                )
                connection.execute(
                    """
                    INSERT INTO lot_events (
                        lot_id, event_type, actor_user_id, details_json, created_at
                    ) VALUES (?, 'FINAL_INSPECTION_PASSED', ?, ?, ?)
                    """,
                    (lot_id, user.id, details, now),
                )
            else:
                quarantine_triggered = True
                existing_reason = lot["quarantine_reason"] or ""
                if (
                    lot["quality_status"] != "QUARANTINED"
                    or existing_reason.startswith("PROPAGATED_FROM_PARENT:")
                ):
                    new_quarantine_reason = "FINAL_INSPECTION_FAILED"
                else:
                    new_quarantine_reason = existing_reason

                update_cursor = connection.execute(
                    """
                    UPDATE lots
                    SET quality_status = 'QUARANTINED',
                        quarantine_reason = ?,
                        updated_at = ?
                    WHERE id = ? AND quality_status <> 'CLOSED'
                    """,
                    (new_quarantine_reason, now, lot_id),
                )
                if update_cursor.rowcount != 1:
                    raise HTTPException(
                        status_code=409, detail="Concurrent lot modification"
                    )

                updated_lot = connection.execute(
                    "SELECT * FROM lots WHERE id = ?", (lot_id,)
                ).fetchone()
                _assert_conservation(updated_lot)

                details = json.dumps(
                    {
                        "final_inspection_id": final_id,
                        "result": "FAIL",
                        "reason": reason,
                        "trigger": "FINAL_INSPECTION_FAILED",
                    },
                    separators=(",", ":"),
                )
                connection.execute(
                    """
                    INSERT INTO lot_events (
                        lot_id, event_type, actor_user_id, details_json, created_at
                    ) VALUES (?, 'FINAL_INSPECTION_FAILED', ?, ?, ?)
                    """,
                    (lot_id, user.id, details, now),
                )

                propagated_ids = propagate_quarantine(
                    connection,
                    source_lot_id=lot_id,
                    actor_user_id=user.id,
                    now=now,
                )

            final_row = connection.execute(
                """
                SELECT f.*, u.name AS performed_by_name
                FROM final_inspections AS f
                JOIN users AS u ON u.id = f.performed_by_user_id
                WHERE f.id = ?
                """,
                (final_id,),
            ).fetchone()

            connection.execute("COMMIT")
            return FinalInspectionResponse(
                final_inspection=_final_inspection_public(final_row),
                lot=_lot_public(updated_lot),
                quarantine_triggered=quarantine_triggered,
                propagated_lot_ids=propagated_ids,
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


@router.get("/{lot_id}/final-inspections", response_model=list[FinalInspectionPublic])
def list_final_inspections(
    lot_id: int,
    _: AuthenticatedUser = Depends(require_permission("view_all")),
) -> list[FinalInspectionPublic]:
    """List final inspections recorded for a lot."""
    connection = get_connection()
    try:
        lot_exists = connection.execute(
            "SELECT 1 FROM lots WHERE id = ?", (lot_id,)
        ).fetchone()
        if lot_exists is None:
            raise HTTPException(status_code=404, detail="Lot not found")

        rows = connection.execute(
            """
            SELECT f.*, u.name AS performed_by_name
            FROM final_inspections AS f
            JOIN users AS u ON u.id = f.performed_by_user_id
            WHERE f.lot_id = ?
            ORDER BY f.id ASC
            """,
            (lot_id,),
        ).fetchall()
        return [_final_inspection_public(row) for row in rows]
    finally:
        connection.close()


@router.post("/{lot_id}/hold", response_model=HoldActionResponse, status_code=201)
def place_manual_hold(
    lot_id: int,
    payload: ReasonRequest,
    user: AuthenticatedUser = Depends(require_permission("place_manual_hold")),
) -> HoldActionResponse:
    """Place a manual ON_HOLD (or add a manual hold while preserving QUARANTINED)."""
    now = _utc_timestamp()
    connection = get_connection()
    try:
        _begin_immediate(connection)
        try:
            lot = connection.execute(
                "SELECT * FROM lots WHERE id = ?", (lot_id,)
            ).fetchone()
            if lot is None:
                raise HTTPException(status_code=404, detail="Lot not found")

            if lot["quality_status"] == "CLOSED":
                raise HTTPException(
                    status_code=409, detail="Closed lots cannot be placed on hold"
                )

            details = json.dumps(
                {
                    "hold_kind": "MANUAL_HOLD",
                    "reason": payload.reason,
                    "previous_status": lot["quality_status"],
                },
                separators=(",", ":"),
            )
            cursor = connection.execute(
                """
                INSERT INTO lot_events (
                    lot_id, event_type, actor_user_id, details_json, created_at
                ) VALUES (?, 'HELD', ?, ?, ?)
                """,
                (lot_id, user.id, details, now),
            )
            event_id = cursor.lastrowid

            new_status = _recalculate_quality_status(connection, lot)
            update_cursor = connection.execute(
                """
                UPDATE lots
                SET quality_status = ?,
                    updated_at = ?
                WHERE id = ? AND quality_status <> 'CLOSED'
                """,
                (new_status, now, lot_id),
            )
            if update_cursor.rowcount != 1:
                raise HTTPException(
                    status_code=409, detail="Concurrent lot modification"
                )

            updated_lot = connection.execute(
                "SELECT * FROM lots WHERE id = ?", (lot_id,)
            ).fetchone()
            _assert_conservation(updated_lot)
            active_holds = _active_manual_holds(connection, lot_id)
            review_count = _unresolved_review_count(connection, lot_id)

            connection.execute("COMMIT")
            return HoldActionResponse(
                lot=_lot_public(updated_lot),
                event_id=event_id,
                active_holds=active_holds,
                unresolved_review_count=review_count,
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


@router.post("/{lot_id}/release-hold", response_model=HoldActionResponse)
def release_manual_hold(
    lot_id: int,
    payload: ReleaseHoldRequest,
    user: AuthenticatedUser = Depends(require_permission("release_on_hold")),
) -> HoldActionResponse:
    """Release a non-quarantine manual hold and recalculate lot status safely."""
    now = _utc_timestamp()
    connection = get_connection()
    try:
        _begin_immediate(connection)
        try:
            lot = connection.execute(
                "SELECT * FROM lots WHERE id = ?", (lot_id,)
            ).fetchone()
            if lot is None:
                raise HTTPException(status_code=404, detail="Lot not found")

            active_holds = _active_manual_holds(connection, lot_id)
            has_quarantine = _has_active_quarantine(connection, lot)
            review_count = _unresolved_review_count(connection, lot_id)

            if not active_holds:
                if has_quarantine:
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            "Quarantine cannot be cleared by hold release; "
                            "an approved 100% containment sort is required"
                        ),
                    )
                if review_count > 0:
                    raise HTTPException(
                        status_code=409,
                        detail="Unresolved review-required readings remain on this lot",
                    )
                raise HTTPException(
                    status_code=409, detail="Lot has no active manual hold to release"
                )

            if payload.hold_event_id is not None:
                target = next(
                    (h for h in active_holds if h.event_id == payload.hold_event_id),
                    None,
                )
                if target is None:
                    raise HTTPException(
                        status_code=409,
                        detail="Specified hold_event_id is not an active manual hold on this lot",
                    )
            else:
                target = active_holds[0]

            details = json.dumps(
                {
                    "released_hold_event_id": target.event_id,
                    "hold_reason": target.reason,
                    "release_reason": payload.reason,
                },
                separators=(",", ":"),
            )
            cursor = connection.execute(
                """
                INSERT INTO lot_events (
                    lot_id, event_type, actor_user_id, details_json, created_at
                ) VALUES (?, 'HOLD_RELEASED', ?, ?, ?)
                """,
                (lot_id, user.id, details, now),
            )
            release_event_id = cursor.lastrowid

            new_status = _recalculate_quality_status(connection, lot)
            update_cursor = connection.execute(
                """
                UPDATE lots
                SET quality_status = ?,
                    updated_at = ?
                WHERE id = ? AND quality_status <> 'CLOSED'
                """,
                (new_status, now, lot_id),
            )
            if update_cursor.rowcount != 1:
                raise HTTPException(
                    status_code=409, detail="Concurrent lot modification"
                )

            updated_lot = connection.execute(
                "SELECT * FROM lots WHERE id = ?", (lot_id,)
            ).fetchone()
            _assert_conservation(updated_lot)
            remaining_holds = _active_manual_holds(connection, lot_id)

            connection.execute("COMMIT")
            return HoldActionResponse(
                lot=_lot_public(updated_lot),
                event_id=release_event_id,
                active_holds=remaining_holds,
                unresolved_review_count=review_count,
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


@router.post("/{lot_id}/quarantine", response_model=QuarantineActionResponse)
def place_manual_quarantine(
    lot_id: int,
    payload: ReasonRequest,
    user: AuthenticatedUser = Depends(require_permission("place_manual_quarantine")),
) -> QuarantineActionResponse:
    """Place a lot into QUARANTINED status with mandatory reason and propagate."""
    now = _utc_timestamp()
    connection = get_connection()
    try:
        _begin_immediate(connection)
        try:
            lot = connection.execute(
                "SELECT * FROM lots WHERE id = ?", (lot_id,)
            ).fetchone()
            if lot is None:
                raise HTTPException(status_code=404, detail="Lot not found")

            if lot["quality_status"] == "CLOSED":
                raise HTTPException(
                    status_code=409, detail="Closed lots cannot be quarantined"
                )

            already_direct = _has_direct_quarantine(connection, lot)
            quarantine_applied = False
            if not already_direct:
                quarantine_applied = True
                cursor = connection.execute(
                    """
                    UPDATE lots
                    SET quality_status = 'QUARANTINED',
                        quarantine_reason = ?,
                        updated_at = ?
                    WHERE id = ? AND quality_status <> 'CLOSED'
                    """,
                    (payload.reason, now, lot_id),
                )
                if cursor.rowcount != 1:
                    raise HTTPException(
                        status_code=409, detail="Concurrent lot modification"
                    )

                details = json.dumps(
                    {
                        "trigger": "MANUAL_QUARANTINE",
                        "reason": payload.reason,
                        "previous_status": lot["quality_status"],
                    },
                    separators=(",", ":"),
                )
                connection.execute(
                    """
                    INSERT INTO lot_events (
                        lot_id, event_type, actor_user_id, details_json, created_at
                    ) VALUES (?, 'QUARANTINED', ?, ?, ?)
                    """,
                    (lot_id, user.id, details, now),
                )

            updated_lot = connection.execute(
                "SELECT * FROM lots WHERE id = ?", (lot_id,)
            ).fetchone()
            _assert_conservation(updated_lot)

            propagated_ids = propagate_quarantine(
                connection,
                source_lot_id=lot_id,
                actor_user_id=user.id,
                now=now,
            )

            connection.execute("COMMIT")
            return QuarantineActionResponse(
                lot=_lot_public(updated_lot),
                quarantine_applied=quarantine_applied,
                propagated_lot_ids=propagated_ids,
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


@router.get("/{lot_id}/holds", response_model=LotHoldSummaryResponse)
def get_lot_holds(
    lot_id: int,
    _: AuthenticatedUser = Depends(require_permission("view_all")),
) -> LotHoldSummaryResponse:
    """Return active manual holds, unresolved review count, and quarantine state."""
    connection = get_connection()
    try:
        lot = connection.execute(
            "SELECT * FROM lots WHERE id = ?", (lot_id,)
        ).fetchone()
        if lot is None:
            raise HTTPException(status_code=404, detail="Lot not found")

        return LotHoldSummaryResponse(
            lot=_lot_public(lot),
            active_holds=_active_manual_holds(connection, lot_id),
            unresolved_review_count=_unresolved_review_count(connection, lot_id),
            has_active_quarantine=_has_active_quarantine(connection, lot),
        )
    finally:
        connection.close()


def _blocked_on_hand_qty(lot: sqlite3.Row) -> int:
    """Blocked on-hand quantity subject to 100% containment sort (excludes scrap/released)."""
    return int(
        lot["uninspected_qty"]
        + lot["available_pass_qty"]
        + lot["packed_good_qty"]
        + lot["rework_qty"]
    )


def _active_quarantine_event_id(
    connection: sqlite3.Connection, lot_id: int
) -> int | None:
    last_cleared_id = _last_quarantine_cleared_event_id(connection, lot_id)
    row = connection.execute(
        """
        SELECT id
        FROM lot_events
        WHERE lot_id = ?
          AND id > ?
          AND event_type IN ('QUARANTINED', 'FINAL_INSPECTION_FAILED', 'QUARANTINE_PROPAGATED')
        ORDER BY id DESC
        LIMIT 1
        """,
        (lot_id, last_cleared_id),
    ).fetchone()
    return int(row["id"]) if row is not None else None


def _containment_sort_public(row: sqlite3.Row) -> ContainmentSortPublic:
    return ContainmentSortPublic(
        id=row["id"],
        lot_id=row["lot_id"],
        quarantine_event_id=row["quarantine_event_id"],
        affected_qty=row["affected_qty"],
        inspected_qty=row["inspected_qty"],
        outcome=row["outcome"],
        performed_by_user_id=row["performed_by_user_id"],
        performed_by_name=row["performed_by_name"],
        performed_at=row["performed_at"],
        status=row["status"],
        approved_by_user_id=row["approved_by_user_id"],
        approved_by_name=row["approved_by_name"],
        approved_at=row["approved_at"],
        approval_reason=row["approval_reason"],
        created_at=row["created_at"],
    )


def _fetch_sort_with_names(
    connection: sqlite3.Connection, sort_id: int
) -> sqlite3.Row | None:
    return connection.execute(
        """
        SELECT cs.*,
               pu.name AS performed_by_name,
               au.name AS approved_by_name
        FROM containment_sorts AS cs
        JOIN users AS pu ON pu.id = cs.performed_by_user_id
        LEFT JOIN users AS au ON au.id = cs.approved_by_user_id
        WHERE cs.id = ?
        """,
        (sort_id,),
    ).fetchone()


def _latest_sort_recorded_event_id(
    connection: sqlite3.Connection, lot_id: int, sort_id: int
) -> int:
    rows = connection.execute(
        """
        SELECT id, details_json
        FROM lot_events
        WHERE lot_id = ? AND event_type = 'CONTAINMENT_SORT_RECORDED'
        ORDER BY id DESC
        """,
        (lot_id,),
    ).fetchall()
    for row in rows:
        details = json.loads(row["details_json"])
        if details.get("sort_id") == sort_id:
            return int(row["id"])
    return 0


@router.post(
    "/{lot_id}/containment-sorts",
    response_model=ContainmentSortActionResponse,
    status_code=201,
)
def record_containment_sort(
    lot_id: int,
    payload: ContainmentSortCreate,
    user: AuthenticatedUser = Depends(require_permission("record_containment_sort")),
) -> ContainmentSortActionResponse:
    """Record or complete a 100% containment sort on a QUARANTINED lot."""
    outcome = payload.outcome if payload.outcome else None
    now = _utc_timestamp()

    connection = get_connection()
    try:
        _begin_immediate(connection)
        try:
            lot = connection.execute(
                "SELECT * FROM lots WHERE id = ?", (lot_id,)
            ).fetchone()
            if lot is None:
                raise HTTPException(status_code=404, detail="Lot not found")

            if lot["quality_status"] != "QUARANTINED":
                raise HTTPException(
                    status_code=409,
                    detail=f"Lot is not QUARANTINED (status: {lot['quality_status']})",
                )
            _assert_conservation(lot)

            quarantine_event_id = _active_quarantine_event_id(connection, lot_id)
            if quarantine_event_id is None:
                raise HTTPException(
                    status_code=409,
                    detail="No active quarantine audit event found for lot",
                )

            current_affected_qty = _blocked_on_hand_qty(lot)
            if (
                payload.affected_qty is not None
                and payload.affected_qty != current_affected_qty
            ):
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Affected quantity mismatch: expected {current_affected_qty}, "
                        f"got {payload.affected_qty}"
                    ),
                )

            if payload.inspected_qty > current_affected_qty:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"inspected_qty ({payload.inspected_qty}) cannot exceed "
                        f"current blocked quantity ({current_affected_qty})"
                    ),
                )

            if payload.complete is True and payload.inspected_qty < current_affected_qty:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Partial sort cannot be marked completed: inspected "
                        f"{payload.inspected_qty} of {current_affected_qty}"
                    ),
                )

            if payload.complete is False:
                sort_status = "IN_PROGRESS"
            elif payload.inspected_qty == current_affected_qty:
                if outcome is None:
                    raise HTTPException(
                        status_code=422,
                        detail="Outcome is required when completing a 100% containment sort",
                    )
                sort_status = "COMPLETED_PENDING_APPROVAL"
            else:
                sort_status = "IN_PROGRESS"

            cursor = connection.execute(
                """
                INSERT INTO containment_sorts (
                    lot_id, quarantine_event_id, affected_qty, inspected_qty,
                    outcome, performed_by_user_id, performed_at, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    lot_id,
                    quarantine_event_id,
                    current_affected_qty,
                    payload.inspected_qty,
                    outcome,
                    user.id,
                    now,
                    sort_status,
                    now,
                ),
            )
            sort_id = cursor.lastrowid

            details = json.dumps(
                {
                    "sort_id": sort_id,
                    "quarantine_event_id": quarantine_event_id,
                    "affected_qty": current_affected_qty,
                    "inspected_qty": payload.inspected_qty,
                    "status": sort_status,
                    "outcome": outcome,
                    "zero_quantity_sort": current_affected_qty == 0,
                },
                separators=(",", ":"),
            )
            connection.execute(
                """
                INSERT INTO lot_events (
                    lot_id, event_type, actor_user_id, details_json, created_at
                ) VALUES (?, 'CONTAINMENT_SORT_RECORDED', ?, ?, ?)
                """,
                (lot_id, user.id, details, now),
            )

            sort_row = _fetch_sort_with_names(connection, sort_id)
            assert sort_row is not None
            connection.execute("COMMIT")
            return ContainmentSortActionResponse(
                containment_sort=_containment_sort_public(sort_row),
                lot=_lot_public(lot),
                quarantine_cleared=False,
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


@router.get("/{lot_id}/containment-sorts", response_model=list[ContainmentSortPublic])
def list_containment_sorts(
    lot_id: int,
    _: AuthenticatedUser = Depends(require_permission("view_all")),
) -> list[ContainmentSortPublic]:
    """List containment-sort records for a lot in chronological order."""
    connection = get_connection()
    try:
        lot_exists = connection.execute(
            "SELECT 1 FROM lots WHERE id = ?", (lot_id,)
        ).fetchone()
        if lot_exists is None:
            raise HTTPException(status_code=404, detail="Lot not found")

        rows = connection.execute(
            """
            SELECT cs.*,
                   pu.name AS performed_by_name,
                   au.name AS approved_by_name
            FROM containment_sorts AS cs
            JOIN users AS pu ON pu.id = cs.performed_by_user_id
            LEFT JOIN users AS au ON au.id = cs.approved_by_user_id
            WHERE cs.lot_id = ?
            ORDER BY cs.id ASC
            """,
            (lot_id,),
        ).fetchall()
        return [_containment_sort_public(row) for row in rows]
    finally:
        connection.close()


@sorts_router.post("/{sort_id}/complete", response_model=ContainmentSortActionResponse)
def complete_containment_sort(
    sort_id: int,
    payload: ContainmentSortCompleteRequest,
    user: AuthenticatedUser = Depends(require_permission("record_containment_sort")),
) -> ContainmentSortActionResponse:
    """Update an in-progress or stale pending sort to 100% current blocked coverage."""
    now = _utc_timestamp()
    connection = get_connection()
    try:
        _begin_immediate(connection)
        try:
            sort_row = connection.execute(
                "SELECT * FROM containment_sorts WHERE id = ?", (sort_id,)
            ).fetchone()
            if sort_row is None:
                raise HTTPException(status_code=404, detail="Containment sort not found")

            if sort_row["status"] in ("APPROVED", "REJECTED"):
                raise HTTPException(
                    status_code=409,
                    detail=f"Containment sort is already {sort_row['status']}",
                )

            lot = connection.execute(
                "SELECT * FROM lots WHERE id = ?", (sort_row["lot_id"],)
            ).fetchone()
            if lot is None or lot["quality_status"] != "QUARANTINED":
                raise HTTPException(
                    status_code=409, detail="Lot is not QUARANTINED"
                )
            _assert_conservation(lot)

            current_affected_qty = _blocked_on_hand_qty(lot)
            if payload.inspected_qty != current_affected_qty:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"100% coverage required: current blocked quantity is "
                        f"{current_affected_qty}, got inspected_qty={payload.inspected_qty}"
                    ),
                )

            cursor = connection.execute(
                """
                UPDATE containment_sorts
                SET affected_qty = ?,
                    inspected_qty = ?,
                    outcome = ?,
                    performed_by_user_id = ?,
                    performed_at = ?,
                    status = 'COMPLETED_PENDING_APPROVAL'
                WHERE id = ? AND status IN ('IN_PROGRESS', 'COMPLETED_PENDING_APPROVAL')
                """,
                (
                    current_affected_qty,
                    payload.inspected_qty,
                    payload.outcome,
                    user.id,
                    now,
                    sort_id,
                ),
            )
            if cursor.rowcount != 1:
                raise HTTPException(
                    status_code=409, detail="Concurrent containment-sort modification"
                )

            details = json.dumps(
                {
                    "sort_id": sort_id,
                    "affected_qty": current_affected_qty,
                    "inspected_qty": payload.inspected_qty,
                    "status": "COMPLETED_PENDING_APPROVAL",
                    "outcome": payload.outcome,
                },
                separators=(",", ":"),
            )
            connection.execute(
                """
                INSERT INTO lot_events (
                    lot_id, event_type, actor_user_id, details_json, created_at
                ) VALUES (?, 'CONTAINMENT_SORT_RECORDED', ?, ?, ?)
                """,
                (lot["id"], user.id, details, now),
            )

            updated_sort = _fetch_sort_with_names(connection, sort_id)
            assert updated_sort is not None
            connection.execute("COMMIT")
            return ContainmentSortActionResponse(
                containment_sort=_containment_sort_public(updated_sort),
                lot=_lot_public(lot),
                quarantine_cleared=False,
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


@sorts_router.post("/{sort_id}/approve", response_model=ContainmentSortActionResponse)
def approve_containment_sort(
    sort_id: int,
    payload: SortDecisionRequest,
    user: AuthenticatedUser = Depends(require_permission("approve_containment_sort")),
) -> ContainmentSortActionResponse:
    """Approve a completed 100% containment sort and clear the lot's quarantine."""
    now = _utc_timestamp()
    connection = get_connection()
    try:
        _begin_immediate(connection)
        try:
            sort_row = connection.execute(
                "SELECT * FROM containment_sorts WHERE id = ?", (sort_id,)
            ).fetchone()
            if sort_row is None:
                raise HTTPException(status_code=404, detail="Containment sort not found")

            if sort_row["status"] == "APPROVED":
                raise HTTPException(
                    status_code=409, detail="Containment sort has already been approved"
                )
            if sort_row["status"] == "REJECTED":
                raise HTTPException(
                    status_code=409, detail="Rejected containment sort cannot be approved"
                )
            if sort_row["status"] != "COMPLETED_PENDING_APPROVAL":
                raise HTTPException(
                    status_code=409,
                    detail="Incomplete containment sort cannot be approved; 100% coverage required",
                )

            lot = connection.execute(
                "SELECT * FROM lots WHERE id = ?", (sort_row["lot_id"],)
            ).fetchone()
            if lot is None or lot["quality_status"] != "QUARANTINED":
                raise HTTPException(
                    status_code=409, detail="Lot is not currently QUARANTINED"
                )
            _assert_conservation(lot)

            current_affected_qty = _blocked_on_hand_qty(lot)
            if (
                sort_row["affected_qty"] != current_affected_qty
                or sort_row["inspected_qty"] != current_affected_qty
            ):
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Stale containment sort: covered {sort_row['inspected_qty']}/"
                        f"{sort_row['affected_qty']} units, but current blocked quantity is "
                        f"{current_affected_qty}"
                    ),
                )

            recorded_event_id = _latest_sort_recorded_event_id(
                connection, lot["id"], sort_id
            )
            newer_quarantine = connection.execute(
                """
                SELECT 1
                FROM lot_events
                WHERE lot_id = ?
                  AND id > ?
                  AND event_type IN ('QUARANTINED', 'FINAL_INSPECTION_FAILED', 'QUARANTINE_PROPAGATED')
                LIMIT 1
                """,
                (lot["id"], recorded_event_id),
            ).fetchone()
            if newer_quarantine is not None:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "A newer quarantine event occurred after this sort was recorded; "
                        "a new 100% containment sort is required"
                    ),
                )

            sort_cursor = connection.execute(
                """
                UPDATE containment_sorts
                SET status = 'APPROVED',
                    approved_by_user_id = ?,
                    approved_at = ?,
                    approval_reason = ?
                WHERE id = ? AND status = 'COMPLETED_PENDING_APPROVAL'
                """,
                (user.id, now, payload.reason, sort_id),
            )
            if sort_cursor.rowcount != 1:
                raise HTTPException(
                    status_code=409, detail="Concurrent containment-sort modification"
                )

            has_other_holds = bool(_active_manual_holds(connection, lot["id"]))
            has_unresolved_reviews = _unresolved_review_count(connection, lot["id"]) > 0
            if has_other_holds or has_unresolved_reviews:
                new_status = "ON_HOLD"
            elif lot["total_qty"] == 0:
                new_status = "CLOSED"
            else:
                new_status = "OPEN"

            previous_quarantine_reason = lot["quarantine_reason"]
            lot_cursor = connection.execute(
                """
                UPDATE lots
                SET quality_status = ?,
                    quarantine_reason = NULL,
                    updated_at = ?
                WHERE id = ? AND quality_status = 'QUARANTINED'
                """,
                (new_status, now, lot["id"]),
            )
            if lot_cursor.rowcount != 1:
                raise HTTPException(
                    status_code=409, detail="Concurrent lot modification"
                )

            updated_lot = connection.execute(
                "SELECT * FROM lots WHERE id = ?", (lot["id"],)
            ).fetchone()
            _assert_conservation(updated_lot)

            approved_details = json.dumps(
                {
                    "sort_id": sort_id,
                    "affected_qty": sort_row["affected_qty"],
                    "inspected_qty": sort_row["inspected_qty"],
                    "outcome": sort_row["outcome"],
                    "performed_by_user_id": sort_row["performed_by_user_id"],
                    "approved_by_user_id": user.id,
                    "reason": payload.reason,
                },
                separators=(",", ":"),
            )
            connection.execute(
                """
                INSERT INTO lot_events (
                    lot_id, event_type, actor_user_id, details_json, created_at
                ) VALUES (?, 'CONTAINMENT_SORT_APPROVED', ?, ?, ?)
                """,
                (lot["id"], user.id, approved_details, now),
            )

            cleared_details = json.dumps(
                {
                    "sort_id": sort_id,
                    "quarantine_event_id": sort_row["quarantine_event_id"],
                    "cleared_from_reason": previous_quarantine_reason,
                    "resulting_status": new_status,
                    "reason": payload.reason,
                },
                separators=(",", ":"),
            )
            connection.execute(
                """
                INSERT INTO lot_events (
                    lot_id, event_type, actor_user_id, details_json, created_at
                ) VALUES (?, 'QUARANTINE_CLEARED', ?, ?, ?)
                """,
                (lot["id"], user.id, cleared_details, now),
            )

            updated_sort = _fetch_sort_with_names(connection, sort_id)
            assert updated_sort is not None
            connection.execute("COMMIT")
            return ContainmentSortActionResponse(
                containment_sort=_containment_sort_public(updated_sort),
                lot=_lot_public(updated_lot),
                quarantine_cleared=True,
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


@sorts_router.post("/{sort_id}/reject", response_model=ContainmentSortActionResponse)
def reject_containment_sort(
    sort_id: int,
    payload: SortDecisionRequest,
    user: AuthenticatedUser = Depends(require_permission("approve_containment_sort")),
) -> ContainmentSortActionResponse:
    """Reject a completed containment sort with mandatory reason; leave lot QUARANTINED."""
    now = _utc_timestamp()
    connection = get_connection()
    try:
        _begin_immediate(connection)
        try:
            sort_row = connection.execute(
                "SELECT * FROM containment_sorts WHERE id = ?", (sort_id,)
            ).fetchone()
            if sort_row is None:
                raise HTTPException(status_code=404, detail="Containment sort not found")

            if sort_row["status"] in ("APPROVED", "REJECTED"):
                raise HTTPException(
                    status_code=409,
                    detail=f"Containment sort is already {sort_row['status']}",
                )
            if sort_row["status"] != "COMPLETED_PENDING_APPROVAL":
                raise HTTPException(
                    status_code=409,
                    detail="Incomplete containment sort cannot be rejected",
                )

            lot = connection.execute(
                "SELECT * FROM lots WHERE id = ?", (sort_row["lot_id"],)
            ).fetchone()
            if lot is None:
                raise HTTPException(status_code=404, detail="Lot not found")
            _assert_conservation(lot)

            cursor = connection.execute(
                """
                UPDATE containment_sorts
                SET status = 'REJECTED',
                    approved_by_user_id = ?,
                    approved_at = ?,
                    approval_reason = ?
                WHERE id = ? AND status = 'COMPLETED_PENDING_APPROVAL'
                """,
                (user.id, now, payload.reason, sort_id),
            )
            if cursor.rowcount != 1:
                raise HTTPException(
                    status_code=409, detail="Concurrent containment-sort modification"
                )

            details = json.dumps(
                {
                    "sort_id": sort_id,
                    "affected_qty": sort_row["affected_qty"],
                    "inspected_qty": sort_row["inspected_qty"],
                    "outcome": sort_row["outcome"],
                    "rejected_by_user_id": user.id,
                    "reason": payload.reason,
                },
                separators=(",", ":"),
            )
            connection.execute(
                """
                INSERT INTO lot_events (
                    lot_id, event_type, actor_user_id, details_json, created_at
                ) VALUES (?, 'CONTAINMENT_SORT_REJECTED', ?, ?, ?)
                """,
                (lot["id"], user.id, details, now),
            )

            updated_sort = _fetch_sort_with_names(connection, sort_id)
            assert updated_sort is not None
            connection.execute("COMMIT")
            return ContainmentSortActionResponse(
                containment_sort=_containment_sort_public(updated_sort),
                lot=_lot_public(lot),
                quarantine_cleared=False,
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
