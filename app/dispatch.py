"""Dispatch Scanner API-key provisioning/revocation and fail-closed dispatch gate."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictStr

from app.auth import AuthenticatedUser, require_permission
from app.config import get_database_path
from app.containment import (
    _active_manual_holds,
    _has_active_quarantine,
    _last_quarantine_cleared_event_id,
    _unresolved_review_count,
)
from app.db import get_connection
from app.lots import LOT_BUCKET_FIELDS, _rollback_quietly
from app.security import generate_api_key, hash_api_key, verify_api_key

dispatch_router = APIRouter(prefix="/dispatch", tags=["dispatch"])
api_clients_router = APIRouter(prefix="/api/api-clients", tags=["api-clients"])


@dataclass(frozen=True)
class AuthenticatedApiClient:
    id: int
    name: str
    scope: str


class ApiClientCreateRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: StrictStr = Field(min_length=1, max_length=100)
    scope: StrictStr = Field(default="dispatch:check", min_length=1, max_length=64)


class ApiClientRevokeRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    reason: StrictStr | None = Field(default=None, max_length=500)


class ApiClientPublic(BaseModel):
    id: int
    name: str
    scope: str
    active: bool
    created_by_user_id: int | None
    revoked_by_user_id: int | None
    revoked_at: str | None
    created_at: str


class ApiClientProvisionResponse(BaseModel):
    client: ApiClientPublic
    api_key: str


class ApiClientEventPublic(BaseModel):
    id: int
    api_client_id: int
    event_type: str
    actor_user_id: int | None
    actor_name: str | None
    details: dict[str, Any]
    created_at: str


class DispatchCheckResponse(BaseModel):
    allowed: bool
    lot_id: int | str | None
    lot_code: str | None
    part_number: str | None
    dispatchable_qty: int
    released_good_qty: int
    reason: str
    blocking_conditions: list[str]
    checked_at: str


def _utc_timestamp() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def _get_readonly_connection() -> sqlite3.Connection:
    path = get_database_path()
    if not path.exists():
        raise sqlite3.OperationalError("Database file does not exist")
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=1.0)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout = 1000")
    return connection


def _api_client_public(row: sqlite3.Row) -> ApiClientPublic:
    return ApiClientPublic(
        id=row["id"],
        name=row["name"],
        scope=row["scope"],
        active=bool(row["active"]),
        created_by_user_id=row["created_by_user_id"],
        revoked_by_user_id=row["revoked_by_user_id"],
        revoked_at=row["revoked_at"],
        created_at=row["created_at"],
    )


def require_scanner_client(request: Request) -> AuthenticatedApiClient:
    """Authenticate external scanner via X-API-Key and enforce dispatch:check scope."""
    api_key = request.headers.get("X-API-Key")
    if not api_key or not api_key.strip():
        raise HTTPException(status_code=401, detail="Missing X-API-Key header")
    candidate = api_key.strip()
    candidate_hash = hash_api_key(candidate)

    try:
        connection = _get_readonly_connection()
    except sqlite3.Error as exc:
        raise HTTPException(
            status_code=503, detail="Authentication unavailable"
        ) from exc

    try:
        row = connection.execute(
            """
            SELECT id, name, key_hash, scope, active, revoked_at
            FROM api_clients
            WHERE key_hash = ?
            """,
            (candidate_hash,),
        ).fetchone()
    except sqlite3.Error as exc:
        raise HTTPException(
            status_code=503, detail="Authentication unavailable"
        ) from exc
    finally:
        connection.close()

    if row is None or not verify_api_key(candidate, row["key_hash"]):
        raise HTTPException(status_code=401, detail="Invalid API key")

    if not row["active"] or row["revoked_at"] is not None:
        raise HTTPException(status_code=401, detail="API key is disabled or revoked")

    if row["scope"] != "dispatch:check":
        raise HTTPException(status_code=403, detail="Insufficient API key scope")

    return AuthenticatedApiClient(id=row["id"], name=row["name"], scope=row["scope"])


@api_clients_router.post("", response_model=ApiClientProvisionResponse, status_code=201)
def provision_api_client(
    payload: ApiClientCreateRequest,
    user: AuthenticatedUser = Depends(require_permission("manage_api_clients")),
) -> ApiClientProvisionResponse:
    """Create a scanner API client, storing only a SHA-256 hash and returning key once."""
    now = _utc_timestamp()
    plaintext_key = generate_api_key()
    key_hash = hash_api_key(plaintext_key)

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
            duplicate = connection.execute(
                "SELECT 1 FROM api_clients WHERE name = ?", (payload.name,)
            ).fetchone()
            if duplicate is not None:
                raise HTTPException(
                    status_code=409, detail="API client name already exists"
                )

            cursor = connection.execute(
                """
                INSERT INTO api_clients (
                    name, key_hash, scope, active, created_by_user_id, created_at
                ) VALUES (?, ?, ?, 1, ?, ?)
                """,
                (payload.name, key_hash, payload.scope, user.id, now),
            )
            client_id = cursor.lastrowid

            details = json.dumps(
                {
                    "name": payload.name,
                    "scope": payload.scope,
                },
                separators=(",", ":"),
            )
            connection.execute(
                """
                INSERT INTO api_client_events (
                    api_client_id, event_type, actor_user_id, details_json, created_at
                ) VALUES (?, 'PROVISIONED', ?, ?, ?)
                """,
                (client_id, user.id, details, now),
            )

            row = connection.execute(
                "SELECT * FROM api_clients WHERE id = ?", (client_id,)
            ).fetchone()
            assert row is not None
            connection.execute("COMMIT")
            return ApiClientProvisionResponse(
                client=_api_client_public(row),
                api_key=plaintext_key,
            )
        except HTTPException:
            _rollback_quietly(connection)
            raise
        except sqlite3.IntegrityError as exc:
            _rollback_quietly(connection)
            raise HTTPException(
                status_code=409, detail="API client already exists"
            ) from exc
        except Exception:
            _rollback_quietly(connection)
            raise
    finally:
        connection.close()


@api_clients_router.get("", response_model=list[ApiClientPublic])
def list_api_clients(
    _: AuthenticatedUser = Depends(require_permission("manage_api_clients")),
) -> list[ApiClientPublic]:
    """List registered API clients without exposing hashes or plaintext keys."""
    connection = get_connection()
    try:
        rows = connection.execute(
            "SELECT * FROM api_clients ORDER BY id ASC"
        ).fetchall()
        return [_api_client_public(row) for row in rows]
    finally:
        connection.close()


@api_clients_router.post("/{client_id}/revoke", response_model=ApiClientPublic)
def revoke_api_client(
    client_id: int,
    payload: ApiClientRevokeRequest | None = None,
    user: AuthenticatedUser = Depends(require_permission("manage_api_clients")),
) -> ApiClientPublic:
    """Disable and revoke an API client key with an audit event."""
    reason = payload.reason if payload and payload.reason else None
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
            row = connection.execute(
                "SELECT * FROM api_clients WHERE id = ?", (client_id,)
            ).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="API client not found")

            if not row["active"] or row["revoked_at"] is not None:
                raise HTTPException(
                    status_code=409, detail="API client is already revoked or disabled"
                )

            cursor = connection.execute(
                """
                UPDATE api_clients
                SET active = 0,
                    revoked_by_user_id = ?,
                    revoked_at = ?
                WHERE id = ? AND active = 1 AND revoked_at IS NULL
                """,
                (user.id, now, client_id),
            )
            if cursor.rowcount != 1:
                raise HTTPException(
                    status_code=409, detail="Concurrent API client modification"
                )

            details = json.dumps(
                {"name": row["name"], "reason": reason},
                separators=(",", ":"),
            )
            connection.execute(
                """
                INSERT INTO api_client_events (
                    api_client_id, event_type, actor_user_id, details_json, created_at
                ) VALUES (?, 'REVOKED', ?, ?, ?)
                """,
                (client_id, user.id, details, now),
            )

            updated = connection.execute(
                "SELECT * FROM api_clients WHERE id = ?", (client_id,)
            ).fetchone()
            assert updated is not None
            connection.execute("COMMIT")
            return _api_client_public(updated)
        except HTTPException:
            _rollback_quietly(connection)
            raise
        except Exception:
            _rollback_quietly(connection)
            raise
    finally:
        connection.close()


@api_clients_router.get("/{client_id}/events", response_model=list[ApiClientEventPublic])
def list_api_client_events(
    client_id: int,
    _: AuthenticatedUser = Depends(require_permission("manage_api_clients")),
) -> list[ApiClientEventPublic]:
    """Return provisioning and revocation audit history for an API client."""
    connection = get_connection()
    try:
        exists = connection.execute(
            "SELECT 1 FROM api_clients WHERE id = ?", (client_id,)
        ).fetchone()
        if exists is None:
            raise HTTPException(status_code=404, detail="API client not found")

        rows = connection.execute(
            """
            SELECT e.*, u.name AS actor_name
            FROM api_client_events AS e
            LEFT JOIN users AS u ON u.id = e.actor_user_id
            WHERE e.api_client_id = ?
            ORDER BY e.id ASC
            """,
            (client_id,),
        ).fetchall()
        return [
            ApiClientEventPublic(
                id=row["id"],
                api_client_id=row["api_client_id"],
                event_type=row["event_type"],
                actor_user_id=row["actor_user_id"],
                actor_name=row["actor_name"],
                details=json.loads(row["details_json"]),
                created_at=row["created_at"],
            )
            for row in rows
        ]
    finally:
        connection.close()


def _verify_lineage(connection: sqlite3.Connection, lot: sqlite3.Row) -> bool:
    """Verify root/parent pointers exist without cycles (ancestor status does NOT block)."""
    root_id = lot["root_lot_id"]
    if root_id is None:
        return False
    root_row = connection.execute(
        "SELECT id FROM lots WHERE id = ?", (root_id,)
    ).fetchone()
    if root_row is None:
        return False

    seen: set[int] = {lot["id"]}
    parent_id = lot["parent_lot_id"]
    while parent_id is not None:
        if parent_id in seen:
            return False
        seen.add(parent_id)
        parent_row = connection.execute(
            "SELECT id, parent_lot_id FROM lots WHERE id = ?", (parent_id,)
        ).fetchone()
        if parent_row is None:
            return False
        if parent_row["id"] == root_id:
            return True
        parent_id = parent_row["parent_lot_id"]
    return lot["id"] == root_id


def _has_direct_quality_issue(
    connection: sqlite3.Connection, lot: sqlite3.Row
) -> bool:
    lot_id = lot["id"]
    last_cleared_id = _last_quarantine_cleared_event_id(connection, lot_id)

    direct_fail = connection.execute(
        """
        SELECT 1
        FROM lot_events
        WHERE lot_id = ?
          AND id > ?
          AND event_type = 'FINAL_INSPECTION_FAILED'
        LIMIT 1
        """,
        (lot_id, last_cleared_id),
    ).fetchone()
    if direct_fail is not None:
        return True

    pending_sort = connection.execute(
        """
        SELECT 1
        FROM containment_sorts
        WHERE lot_id = ?
          AND quarantine_event_id > ?
          AND status IN ('IN_PROGRESS', 'COMPLETED_PENDING_APPROVAL', 'REJECTED')
        LIMIT 1
        """,
        (lot_id, last_cleared_id),
    ).fetchone()
    if pending_sort is not None:
        return True

    recent_valid = connection.execute(
        """
        SELECT classification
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
        return True

    return False


def _evaluate_dispatch_eligibility(
    connection: sqlite3.Connection, raw_lot_id: str, now: str
) -> DispatchCheckResponse:
    identifier = raw_lot_id.strip()
    if not identifier:
        return DispatchCheckResponse(
            allowed=False,
            lot_id=raw_lot_id,
            lot_code=None,
            part_number=None,
            dispatchable_qty=0,
            released_good_qty=0,
            reason="Lot identifier is empty",
            blocking_conditions=["LOT_NOT_FOUND"],
            checked_at=now,
        )

    if identifier.isdigit():
        rows = connection.execute(
            "SELECT * FROM lots WHERE id = ? OR lot_code = ?",
            (int(identifier), identifier),
        ).fetchall()
    else:
        rows = connection.execute(
            "SELECT * FROM lots WHERE lot_code = ?",
            (identifier,),
        ).fetchall()

    if not rows:
        return DispatchCheckResponse(
            allowed=False,
            lot_id=int(identifier) if identifier.isdigit() else identifier,
            lot_code=None if identifier.isdigit() else identifier,
            part_number=None,
            dispatchable_qty=0,
            released_good_qty=0,
            reason="Lot not found",
            blocking_conditions=["LOT_NOT_FOUND"],
            checked_at=now,
        )

    if len(rows) > 1:
        return DispatchCheckResponse(
            allowed=False,
            lot_id=identifier,
            lot_code=None,
            part_number=None,
            dispatchable_qty=0,
            released_good_qty=0,
            reason="Ambiguous lot identifier",
            blocking_conditions=["AMBIGUOUS_LOT"],
            checked_at=now,
        )

    lot = rows[0]
    blocking: list[str] = []
    reasons: list[str] = []

    if lot["lot_type"] != "GOOD_PACKED":
        blocking.append("INVALID_LOT_TYPE")
        reasons.append(f"lot_type is {lot['lot_type']} (must be GOOD_PACKED)")

    if lot["quality_status"] != "OPEN":
        blocking.append(f"STATUS_{lot['quality_status']}")
        reasons.append(f"quality_status is {lot['quality_status']} (must be OPEN)")

    if lot["packed_good_qty"] <= 0:
        blocking.append("NO_PACKED_GOOD_QTY")
        reasons.append("packed_good_qty must be greater than 0")

    non_packed_buckets = (
        lot["uninspected_qty"],
        lot["available_pass_qty"],
        lot["rework_qty"],
        lot["scrap_qty"],
    )
    if any(qty != 0 for qty in non_packed_buckets):
        blocking.append("NON_PACKED_BUCKETS_NONZERO")
        reasons.append("non-packed buckets must all be zero")

    bucket_values = [lot[field] for field in LOT_BUCKET_FIELDS]
    if (
        lot["total_qty"] < 0
        or any(v < 0 for v in bucket_values)
        or lot["total_qty"] != sum(bucket_values)
    ):
        blocking.append("CONSERVATION_VIOLATION")
        reasons.append("lot quantity conservation check failed")

    spec_exists = connection.execute(
        "SELECT 1 FROM part_specs WHERE part_number = ?", (lot["part_number"],)
    ).fetchone()
    if spec_exists is None:
        blocking.append("MISSING_PART_SPEC")
        reasons.append("part specification missing")

    if not _verify_lineage(connection, lot):
        blocking.append("INVALID_LINEAGE")
        reasons.append("lot genealogy lineage could not be verified")

    if _unresolved_review_count(connection, lot["id"]) > 0:
        blocking.append("UNRESOLVED_REVIEW")
        reasons.append("unresolved review-required readings exist")

    if _has_active_quarantine(connection, lot) or lot["quarantine_reason"] is not None:
        blocking.append("DIRECT_QUARANTINE")
        reasons.append("lot has an active direct quarantine")

    if _active_manual_holds(connection, lot["id"]):
        blocking.append("ACTIVE_MANUAL_HOLD")
        reasons.append("lot has an active manual hold")

    if _has_direct_quality_issue(connection, lot):
        blocking.append("DIRECT_QUALITY_ISSUE")
        reasons.append("lot has an unresolved direct quality issue")

    if blocking:
        return DispatchCheckResponse(
            allowed=False,
            lot_id=lot["id"],
            lot_code=lot["lot_code"],
            part_number=lot["part_number"],
            dispatchable_qty=0,
            released_good_qty=lot["released_good_qty"],
            reason="; ".join(reasons),
            blocking_conditions=blocking,
            checked_at=now,
        )

    return DispatchCheckResponse(
        allowed=True,
        lot_id=lot["id"],
        lot_code=lot["lot_code"],
        part_number=lot["part_number"],
        dispatchable_qty=lot["packed_good_qty"],
        released_good_qty=lot["released_good_qty"],
        reason="Lot is eligible for dispatch",
        blocking_conditions=[],
        checked_at=now,
    )


@dispatch_router.get("/check/{lot_id}", response_model=DispatchCheckResponse)
def check_dispatch_eligibility(
    lot_id: str,
    _: AuthenticatedApiClient = Depends(require_scanner_client),
) -> DispatchCheckResponse | JSONResponse:
    """Strictly read-only, fail-closed dispatch gate for Dispatch Scanner clients."""
    now = _utc_timestamp()
    connection: sqlite3.Connection | None = None
    try:
        connection = _get_readonly_connection()
        return _evaluate_dispatch_eligibility(connection, lot_id, now)
    except Exception:
        # Fail closed on any database or verification error.
        return JSONResponse(
            status_code=503,
            content=DispatchCheckResponse(
                allowed=False,
                lot_id=int(lot_id) if lot_id.strip().isdigit() else lot_id,
                lot_code=None,
                part_number=None,
                dispatchable_qty=0,
                released_good_qty=0,
                reason="Dispatch verification failed due to database or system error",
                blocking_conditions=["VERIFICATION_ERROR"],
                checked_at=now,
            ).model_dump(),
        )
    finally:
        if connection is not None:
            connection.close()
