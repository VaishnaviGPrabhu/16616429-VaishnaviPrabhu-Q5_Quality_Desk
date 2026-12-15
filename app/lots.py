"""Lot creation, listing, filtering, and detail endpoints."""

from __future__ import annotations

import json
import sqlite3
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, StrictInt

from app.auth import AuthenticatedUser, require_permission
from app.db import get_connection

router = APIRouter(prefix="/api/lots", tags=["lots"])

LotStatus = Literal["OPEN", "ON_HOLD", "QUARANTINED", "CLOSED"]

LOT_BUCKET_FIELDS = (
    "uninspected_qty",
    "available_pass_qty",
    "packed_good_qty",
    "released_good_qty",
    "rework_qty",
    "scrap_qty",
)


class LotCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    lot_code: str = Field(min_length=1, max_length=100)
    part_number: str = Field(min_length=1, max_length=50)
    total_qty: StrictInt = Field(gt=0)


class LotPublic(BaseModel):
    id: int
    lot_code: str
    part_number: str
    parent_lot_id: int | None
    root_lot_id: int | None
    lot_type: str
    rework_cycle: int
    quality_status: str
    total_qty: int
    uninspected_qty: int
    available_pass_qty: int
    packed_good_qty: int
    released_good_qty: int
    rework_qty: int
    scrap_qty: int
    quarantine_reason: str | None
    created_at: str
    updated_at: str


def _lot_public(row: sqlite3.Row) -> LotPublic:
    return LotPublic(
        id=row["id"],
        lot_code=row["lot_code"],
        part_number=row["part_number"],
        parent_lot_id=row["parent_lot_id"],
        root_lot_id=row["root_lot_id"],
        lot_type=row["lot_type"],
        rework_cycle=row["rework_cycle"],
        quality_status=row["quality_status"],
        total_qty=row["total_qty"],
        uninspected_qty=row["uninspected_qty"],
        available_pass_qty=row["available_pass_qty"],
        packed_good_qty=row["packed_good_qty"],
        released_good_qty=row["released_good_qty"],
        rework_qty=row["rework_qty"],
        scrap_qty=row["scrap_qty"],
        quarantine_reason=row["quarantine_reason"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _assert_conservation(row: sqlite3.Row) -> None:
    bucket_values = [row[field] for field in LOT_BUCKET_FIELDS]
    if any(value < 0 for value in bucket_values):
        raise RuntimeError("Lot quantity conservation violation: negative bucket")
    if row["total_qty"] != sum(bucket_values):
        raise RuntimeError("Lot quantity conservation violation")


def _rollback_quietly(connection: sqlite3.Connection) -> None:
    try:
        connection.execute("ROLLBACK")
    except sqlite3.Error:
        pass


@router.post("", response_model=LotPublic, status_code=201)
def create_lot(
    payload: LotCreate,
    user: AuthenticatedUser = Depends(require_permission("create_lot")),
) -> LotPublic:
    """Create an INCOMING production lot with all quantity in uninspected_qty."""
    connection = get_connection()
    try:
        # Explicit transaction: the lot row, self-root genealogy link, audit event,
        # and conservation check commit or roll back together.
        connection.isolation_level = None
        connection.execute("BEGIN IMMEDIATE")
        try:
            part_exists = connection.execute(
                "SELECT 1 FROM part_specs WHERE part_number = ?",
                (payload.part_number,),
            ).fetchone()
            if part_exists is None:
                raise HTTPException(status_code=400, detail="Unknown part number")

            duplicate = connection.execute(
                "SELECT 1 FROM lots WHERE lot_code = ?",
                (payload.lot_code,),
            ).fetchone()
            if duplicate is not None:
                raise HTTPException(status_code=409, detail="Lot code already exists")

            cursor = connection.execute(
                """
                INSERT INTO lots (
                    lot_code, part_number, lot_type, rework_cycle, quality_status,
                    total_qty, uninspected_qty
                ) VALUES (?, ?, 'INCOMING', 0, 'OPEN', ?, ?)
                """,
                (payload.lot_code, payload.part_number, payload.total_qty, payload.total_qty),
            )
            lot_id = cursor.lastrowid
            connection.execute(
                "UPDATE lots SET root_lot_id = ? WHERE id = ?",
                (lot_id, lot_id),
            )

            row = connection.execute(
                "SELECT * FROM lots WHERE id = ?", (lot_id,)
            ).fetchone()
            _assert_conservation(row)

            details = json.dumps(
                {
                    "lot_code": row["lot_code"],
                    "part_number": row["part_number"],
                    "total_qty": row["total_qty"],
                },
                separators=(",", ":"),
            )
            connection.execute(
                """
                INSERT INTO lot_events (lot_id, event_type, actor_user_id, details_json)
                VALUES (?, 'CREATED', ?, ?)
                """,
                (lot_id, user.id, details),
            )
            connection.execute("COMMIT")
            return _lot_public(row)
        except HTTPException:
            _rollback_quietly(connection)
            raise
        except sqlite3.IntegrityError as exc:
            _rollback_quietly(connection)
            raise HTTPException(status_code=409, detail="Lot code already exists") from exc
        except Exception:
            _rollback_quietly(connection)
            raise
    finally:
        connection.close()


@router.get("", response_model=list[LotPublic])
def list_lots(
    lot_id: int | None = Query(default=None, gt=0),
    lot_code: str | None = Query(default=None, max_length=100),
    part_number: str | None = Query(default=None, max_length=50),
    status: LotStatus | None = Query(default=None),
    _: AuthenticatedUser = Depends(require_permission("view_all")),
) -> list[LotPublic]:
    """List lots with optional ID, code substring, part number, and status filters."""
    clauses: list[str] = []
    params: list[object] = []

    if lot_id is not None:
        clauses.append("id = ?")
        params.append(lot_id)

    if lot_code:
        escaped = (
            lot_code.strip()
            .replace("\\", "\\\\")
            .replace("%", "\\%")
            .replace("_", "\\_")
        )
        if escaped:
            clauses.append("LOWER(lot_code) LIKE LOWER(?) ESCAPE '\\'")
            params.append(f"%{escaped}%")

    if part_number:
        trimmed_part = part_number.strip()
        if trimmed_part:
            clauses.append("part_number = ?")
            params.append(trimmed_part)

    if status is not None:
        clauses.append("quality_status = ?")
        params.append(status)

    sql = "SELECT * FROM lots"
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY id ASC"

    connection = get_connection()
    try:
        rows = connection.execute(sql, params).fetchall()
        return [_lot_public(row) for row in rows]
    finally:
        connection.close()


@router.get("/{lot_id}", response_model=LotPublic)
def get_lot(
    lot_id: int,
    _: AuthenticatedUser = Depends(require_permission("view_all")),
) -> LotPublic:
    """Return a single lot's details by numeric database id."""
    connection = get_connection()
    try:
        row = connection.execute(
            "SELECT * FROM lots WHERE id = ?", (lot_id,)
        ).fetchone()
    finally:
        connection.close()

    if row is None:
        raise HTTPException(status_code=404, detail="Lot not found")
    return _lot_public(row)
