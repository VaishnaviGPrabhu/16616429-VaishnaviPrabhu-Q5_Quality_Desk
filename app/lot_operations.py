"""Lot splitting (rework cycles 1-2), GOOD_PACKED packing, external release, and genealogy."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr

from app.auth import AuthenticatedUser, require_permission
from app.db import get_connection
from app.lots import LotPublic, _assert_conservation, _lot_public, _rollback_quietly

router = APIRouter(prefix="/api/lots", tags=["lot-operations"])

MAX_REWORK_CYCLES = 2


class SplitReworkRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    lot_code: StrictStr = Field(min_length=1, max_length=100)
    quantity: StrictInt = Field(gt=0)


class PackGoodRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    lot_code: StrictStr = Field(min_length=1, max_length=100)
    quantity: StrictInt = Field(gt=0)


class ExternalReleaseRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    quantity: StrictInt | None = Field(default=None, gt=0)
    reference: StrictStr | None = Field(default=None, max_length=200)
    notes: StrictStr | None = Field(default=None, max_length=500)


class LotTransferResponse(BaseModel):
    parent: LotPublic
    child: LotPublic


class ExternalReleaseResponse(BaseModel):
    lot: LotPublic
    released_qty: int


class LotGenealogyResponse(BaseModel):
    lot: LotPublic
    parent: LotPublic | None
    root: LotPublic
    ancestors: list[LotPublic]
    children: list[LotPublic]
    family: list[LotPublic]
    family_total_qty: int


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


def _create_child_lot(
    connection: sqlite3.Connection,
    *,
    parent_lot_id: int,
    child_lot_code: str,
    quantity: int,
    source_field: str,
    child_lot_type: str,
    child_bucket_field: str,
    increment_rework_cycle: bool,
    parent_event_type: str,
    actor_user_id: int,
) -> LotTransferResponse:
    """Atomically transfer quantity from an OPEN parent lot to a new child lot."""
    now = _utc_timestamp()
    parent = connection.execute(
        "SELECT * FROM lots WHERE id = ?", (parent_lot_id,)
    ).fetchone()
    if parent is None:
        raise HTTPException(status_code=404, detail="Lot not found")

    if parent["quality_status"] != "OPEN":
        raise HTTPException(
            status_code=409,
            detail=f"Lot is not OPEN for transfer (status: {parent['quality_status']})",
        )

    if parent["lot_type"] not in ("INCOMING", "REWORK"):
        raise HTTPException(
            status_code=409,
            detail=f"Lots of type {parent['lot_type']} cannot be split or packed",
        )

    child_rework_cycle = parent["rework_cycle"]
    if increment_rework_cycle:
        if parent["rework_cycle"] >= MAX_REWORK_CYCLES:
            raise HTTPException(
                status_code=409,
                detail="Maximum two rework cycles permitted; cycle-3 lot cannot be created",
            )
        child_rework_cycle = parent["rework_cycle"] + 1

    available = parent[source_field]
    if quantity > available:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Insufficient {source_field} remaining "
                f"({available} available, {quantity} requested)"
            ),
        )

    duplicate = connection.execute(
        "SELECT 1 FROM lots WHERE lot_code = ?", (child_lot_code,)
    ).fetchone()
    if duplicate is not None:
        raise HTTPException(status_code=409, detail="Lot code already exists")

    remaining_total = parent["total_qty"] - quantity
    new_parent_status = "CLOSED" if remaining_total == 0 else "OPEN"

    cursor = connection.execute(
        f"""
        UPDATE lots
        SET total_qty = total_qty - ?,
            {source_field} = {source_field} - ?,
            quality_status = ?,
            updated_at = ?
        WHERE id = ? AND quality_status = 'OPEN' AND {source_field} >= ? AND total_qty >= ?
        """,
        (
            quantity,
            quantity,
            new_parent_status,
            now,
            parent_lot_id,
            quantity,
            quantity,
        ),
    )
    if cursor.rowcount != 1:
        raise HTTPException(
            status_code=409,
            detail="Concurrent modification or insufficient source quantity",
        )

    root_lot_id = parent["root_lot_id"] if parent["root_lot_id"] is not None else parent["id"]
    child_cursor = connection.execute(
        f"""
        INSERT INTO lots (
            lot_code, part_number, parent_lot_id, root_lot_id,
            lot_type, rework_cycle, quality_status,
            total_qty, {child_bucket_field}, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, 'OPEN', ?, ?, ?, ?)
        """,
        (
            child_lot_code,
            parent["part_number"],
            parent["id"],
            root_lot_id,
            child_lot_type,
            child_rework_cycle,
            quantity,
            quantity,
            now,
            now,
        ),
    )
    child_id = child_cursor.lastrowid

    updated_parent = connection.execute(
        "SELECT * FROM lots WHERE id = ?", (parent_lot_id,)
    ).fetchone()
    child_row = connection.execute(
        "SELECT * FROM lots WHERE id = ?", (child_id,)
    ).fetchone()
    _assert_conservation(updated_parent)
    _assert_conservation(child_row)

    parent_details = json.dumps(
        {
            "child_lot_id": child_id,
            "child_lot_code": child_row["lot_code"],
            "child_lot_type": child_lot_type,
            "rework_cycle": child_rework_cycle,
            "quantity": quantity,
            "source_bucket": source_field,
            "resulting_parent_status": updated_parent["quality_status"],
        },
        separators=(",", ":"),
    )
    connection.execute(
        """
        INSERT INTO lot_events (lot_id, event_type, actor_user_id, details_json, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (parent_lot_id, parent_event_type, actor_user_id, parent_details, now),
    )

    child_details = json.dumps(
        {
            "source_operation": parent_event_type,
            "parent_lot_id": parent["id"],
            "parent_lot_code": parent["lot_code"],
            "root_lot_id": root_lot_id,
            "lot_type": child_lot_type,
            "rework_cycle": child_rework_cycle,
            "quantity": quantity,
        },
        separators=(",", ":"),
    )
    connection.execute(
        """
        INSERT INTO lot_events (lot_id, event_type, actor_user_id, details_json, created_at)
        VALUES (?, 'CREATED', ?, ?, ?)
        """,
        (child_id, actor_user_id, child_details, now),
    )

    return LotTransferResponse(
        parent=_lot_public(updated_parent),
        child=_lot_public(child_row),
    )


@router.post("/{lot_id}/split-rework", response_model=LotTransferResponse, status_code=201)
def split_rework_lot(
    lot_id: int,
    payload: SplitReworkRequest,
    user: AuthenticatedUser = Depends(require_permission("split_lot")),
) -> LotTransferResponse:
    """Split REWORK quantity from an OPEN lot into a cycle-1 or cycle-2 REWORK child."""
    connection = get_connection()
    try:
        _begin_immediate(connection)
        try:
            result = _create_child_lot(
                connection,
                parent_lot_id=lot_id,
                child_lot_code=payload.lot_code,
                quantity=payload.quantity,
                source_field="rework_qty",
                child_lot_type="REWORK",
                child_bucket_field="rework_qty",
                increment_rework_cycle=True,
                parent_event_type="SPLIT",
                actor_user_id=user.id,
            )
            connection.execute("COMMIT")
            return result
        except HTTPException:
            _rollback_quietly(connection)
            raise
        except sqlite3.IntegrityError as exc:
            _rollback_quietly(connection)
            raise HTTPException(
                status_code=409,
                detail="Lot code already exists or constraint conflict",
            ) from exc
        except sqlite3.OperationalError as exc:
            _rollback_quietly(connection)
            raise HTTPException(
                status_code=409,
                detail="Concurrent modification detected",
            ) from exc
        except Exception:
            _rollback_quietly(connection)
            raise
    finally:
        connection.close()


@router.post("/{lot_id}/pack", response_model=LotTransferResponse, status_code=201)
def pack_good_sub_lot(
    lot_id: int,
    payload: PackGoodRequest,
    user: AuthenticatedUser = Depends(require_permission("pack_good_sub_lot")),
) -> LotTransferResponse:
    """Pack available PASS quantity from an OPEN lot into a GOOD_PACKED child lot."""
    connection = get_connection()
    try:
        _begin_immediate(connection)
        try:
            result = _create_child_lot(
                connection,
                parent_lot_id=lot_id,
                child_lot_code=payload.lot_code,
                quantity=payload.quantity,
                source_field="available_pass_qty",
                child_lot_type="GOOD_PACKED",
                child_bucket_field="packed_good_qty",
                increment_rework_cycle=False,
                parent_event_type="PACKED",
                actor_user_id=user.id,
            )
            connection.execute("COMMIT")
            return result
        except HTTPException:
            _rollback_quietly(connection)
            raise
        except sqlite3.IntegrityError as exc:
            _rollback_quietly(connection)
            raise HTTPException(
                status_code=409,
                detail="Lot code already exists or constraint conflict",
            ) from exc
        except sqlite3.OperationalError as exc:
            _rollback_quietly(connection)
            raise HTTPException(
                status_code=409,
                detail="Concurrent modification detected",
            ) from exc
        except Exception:
            _rollback_quietly(connection)
            raise
    finally:
        connection.close()


@router.post("/{lot_id}/release", response_model=ExternalReleaseResponse)
def record_external_release(
    lot_id: int,
    payload: ExternalReleaseRequest | None = None,
    user: AuthenticatedUser = Depends(require_permission("record_external_release")),
) -> ExternalReleaseResponse:
    """Record external release (packed_good_qty -> released_good_qty) by Sanjay only."""
    request_data = payload or ExternalReleaseRequest()
    reference = request_data.reference if request_data.reference else None
    notes = request_data.notes if request_data.notes else None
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

            if lot["lot_type"] != "GOOD_PACKED":
                raise HTTPException(
                    status_code=409,
                    detail=f"Only GOOD_PACKED lots can be released (lot_type: {lot['lot_type']})",
                )

            if lot["quality_status"] != "OPEN":
                raise HTTPException(
                    status_code=409,
                    detail=f"Lot is not OPEN for release (status: {lot['quality_status']})",
                )

            if any(
                lot[field] != 0
                for field in (
                    "uninspected_qty",
                    "available_pass_qty",
                    "rework_qty",
                    "scrap_qty",
                )
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Lot contains non-packed or unverified quantities and cannot be released",
                )

            unresolved_review = connection.execute(
                """
                SELECT 1 FROM inspection_readings
                WHERE lot_id = ? AND is_valid = 1 AND classification = 'REVIEW_REQUIRED'
                LIMIT 1
                """,
                (lot_id,),
            ).fetchone()
            if unresolved_review is not None:
                raise HTTPException(
                    status_code=409,
                    detail="Lot has unresolved review-required readings and cannot be released",
                )

            release_qty = (
                lot["packed_good_qty"]
                if request_data.quantity is None
                else request_data.quantity
            )
            if release_qty <= 0 or release_qty > lot["packed_good_qty"]:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Insufficient packed_good_qty for release "
                        f"({lot['packed_good_qty']} available, {release_qty} requested)"
                    ),
                )

            cursor = connection.execute(
                """
                UPDATE lots
                SET packed_good_qty = packed_good_qty - ?,
                    released_good_qty = released_good_qty + ?,
                    updated_at = ?
                WHERE id = ?
                  AND lot_type = 'GOOD_PACKED'
                  AND quality_status = 'OPEN'
                  AND packed_good_qty >= ?
                """,
                (release_qty, release_qty, now, lot_id, release_qty),
            )
            if cursor.rowcount != 1:
                raise HTTPException(
                    status_code=409,
                    detail="Concurrent modification or insufficient packed_good_qty",
                )

            updated_lot = connection.execute(
                "SELECT * FROM lots WHERE id = ?", (lot_id,)
            ).fetchone()
            _assert_conservation(updated_lot)

            details = json.dumps(
                {
                    "released_qty": release_qty,
                    "packed_good_qty": updated_lot["packed_good_qty"],
                    "released_good_qty": updated_lot["released_good_qty"],
                    "reference": reference,
                    "notes": notes,
                },
                separators=(",", ":"),
            )
            connection.execute(
                """
                INSERT INTO lot_events (lot_id, event_type, actor_user_id, details_json, created_at)
                VALUES (?, 'RELEASE_RECORDED', ?, ?, ?)
                """,
                (lot_id, user.id, details, now),
            )

            connection.execute("COMMIT")
            return ExternalReleaseResponse(
                lot=_lot_public(updated_lot),
                released_qty=release_qty,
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


@router.get("/{lot_id}/genealogy", response_model=LotGenealogyResponse)
def get_lot_genealogy(
    lot_id: int,
    _: AuthenticatedUser = Depends(require_permission("view_all")),
) -> LotGenealogyResponse:
    """Return parent, root, ancestors, direct children, and full lot family."""
    connection = get_connection()
    try:
        lot = connection.execute(
            "SELECT * FROM lots WHERE id = ?", (lot_id,)
        ).fetchone()
        if lot is None:
            raise HTTPException(status_code=404, detail="Lot not found")

        root_id = lot["root_lot_id"] if lot["root_lot_id"] is not None else lot["id"]
        family_rows = connection.execute(
            "SELECT * FROM lots WHERE root_lot_id = ? OR id = ? ORDER BY id ASC",
            (root_id, root_id),
        ).fetchall()
        by_id = {row["id"]: row for row in family_rows}

        parent_row = (
            by_id.get(lot["parent_lot_id"])
            if lot["parent_lot_id"] is not None
            else None
        )
        root_row = by_id.get(root_id, lot)

        ancestors_reversed: list[LotPublic] = []
        cursor_parent_id = lot["parent_lot_id"]
        seen: set[int] = {lot["id"]}
        while cursor_parent_id is not None and cursor_parent_id not in seen:
            seen.add(cursor_parent_id)
            anc = by_id.get(cursor_parent_id)
            if anc is None:
                anc = connection.execute(
                    "SELECT * FROM lots WHERE id = ?", (cursor_parent_id,)
                ).fetchone()
            if anc is None:
                break
            ancestors_reversed.append(_lot_public(anc))
            cursor_parent_id = anc["parent_lot_id"]

        children_rows = [
            row for row in family_rows if row["parent_lot_id"] == lot["id"]
        ]
        family_public = [_lot_public(row) for row in family_rows]

        return LotGenealogyResponse(
            lot=_lot_public(lot),
            parent=_lot_public(parent_row) if parent_row is not None else None,
            root=_lot_public(root_row),
            ancestors=list(reversed(ancestors_reversed)),
            children=[_lot_public(row) for row in children_rows],
            family=family_public,
            family_total_qty=sum(item.total_qty for item in family_public),
        )
    finally:
        connection.close()
