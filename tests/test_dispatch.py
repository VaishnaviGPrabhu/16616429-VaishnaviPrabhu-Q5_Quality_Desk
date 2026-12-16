"""Phase 5 tests: Dispatch Scanner API-key auth, provisioning/revocation, and fail-closed dispatch check."""

from __future__ import annotations

import sqlite3
import time

import pytest
from fastapi.testclient import TestClient

from app import dispatch
from app.db import initialize_database
from app.main import create_app
from app.security import hash_api_key


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = tmp_path / "dispatch_test.db"
    monkeypatch.setenv("QUALITY_DESK_DB", str(path))
    return path


@pytest.fixture
def client(db_path):
    application = create_app()
    with TestClient(application) as test_client:
        yield test_client


def login(client: TestClient, name: str, pin: str) -> None:
    response = client.post("/auth/login", json={"name": name, "pin": pin})
    assert response.status_code == 200


def create_lot(
    client: TestClient,
    *,
    lot_code: str,
    part_number: str = "PN-20417",
    total_qty: int = 100,
) -> dict:
    response = client.post(
        "/api/lots",
        json={
            "lot_code": lot_code,
            "part_number": part_number,
            "total_qty": total_qty,
        },
    )
    assert response.status_code == 201
    return response.json()


def record_reading(
    client: TestClient,
    lot_id: int,
    *,
    measured_value: str,
    quantity: int = 1,
) -> dict:
    response = client.post(
        f"/api/lots/{lot_id}/readings",
        json={"measured_value": measured_value, "quantity": quantity},
    )
    assert response.status_code == 201
    return response.json()


def provision_scanner(
    client: TestClient, *, name: str = "Scanner-1", scope: str = "dispatch:check"
) -> tuple[dict, str]:
    resp = client.post("/api/api-clients", json={"name": name, "scope": scope})
    assert resp.status_code == 201
    body = resp.json()
    return body["client"], body["api_key"]


def _db_snapshot(db_path) -> dict[str, list[tuple]]:
    conn = sqlite3.connect(db_path)
    try:
        tables = (
            "lots",
            "lot_events",
            "inspection_readings",
            "final_inspections",
            "containment_sorts",
            "api_clients",
            "api_client_events",
        )
        return {
            table: [
                tuple(row)
                for row in conn.execute(f"SELECT * FROM {table} ORDER BY id ASC").fetchall()
            ]
            for table in tables
        }
    finally:
        conn.close()


def test_api_key_provisioning_revocation_hashing_and_auth_failures(client, db_path):
    # Unauthenticated, Deepa, and Sanjay cannot provision/list/revoke API clients.
    assert client.post("/api/api-clients", json={"name": "S1"}).status_code == 401
    assert client.get("/api/api-clients").status_code == 401
    assert client.post("/api/api-clients/1/revoke", json={}).status_code == 401

    login(client, "Deepa", "1111")
    assert client.post("/api/api-clients", json={"name": "S1"}).status_code == 403
    assert client.get("/api/api-clients").status_code == 403
    assert client.post("/auth/logout").status_code == 200

    login(client, "Sanjay", "2222")
    assert client.post("/api/api-clients", json={"name": "S1"}).status_code == 403
    assert client.get("/api/api-clients").status_code == 403
    assert client.post("/auth/logout").status_code == 200

    # Vikram provisions a dispatch:check scanner and a wrong-scope scanner.
    login(client, "Vikram", "3333")
    scan_client, scan_key = provision_scanner(client, name="Dock-Scanner-A")
    assert scan_key.startswith("qd_scan_")
    assert scan_client["scope"] == "dispatch:check"
    assert scan_client["active"] is True
    assert "key_hash" not in scan_client

    # Duplicate client name rejected (409).
    assert client.post("/api/api-clients", json={"name": "Dock-Scanner-A"}).status_code == 409

    wrong_client, wrong_key = provision_scanner(
        client, name="ReadOnly-Other", scope="read:only"
    )
    disabled_client, disabled_key = provision_scanner(client, name="Dock-Disabled")

    # Listing and detail never expose plaintext keys or key_hash.
    listing = client.get("/api/api-clients")
    assert listing.status_code == 200
    assert scan_key not in listing.text
    assert wrong_key not in listing.text
    assert "key_hash" not in listing.text

    # Plaintext key is NOT stored in SQLite; only SHA-256 hash is stored.
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        stored = conn.execute(
            "SELECT * FROM api_clients WHERE id = ?", (scan_client["id"],)
        ).fetchone()
        assert stored is not None
        assert stored["key_hash"] != scan_key
        assert stored["key_hash"] == hash_api_key(scan_key)
        conn.execute(
            "UPDATE api_clients SET active = 0 WHERE id = ?", (disabled_client["id"],)
        )
        conn.commit()
    finally:
        conn.close()

    # Human session alone without X-API-Key cannot call /dispatch/check -> 401.
    assert client.get("/dispatch/check/1").status_code == 401

    # Scanner key cannot call human endpoints -> 401.
    assert client.post("/auth/logout").status_code == 200
    assert (
        client.get("/api/lots", headers={"X-API-Key": scan_key}).status_code == 401
    )

    # Missing, invalid, disabled, and wrong-scope keys are rejected properly.
    assert client.get("/dispatch/check/1").status_code == 401
    assert (
        client.get("/dispatch/check/1", headers={"X-API-Key": "invalid-key"}).status_code
        == 401
    )
    assert (
        client.get("/dispatch/check/1", headers={"X-API-Key": disabled_key}).status_code
        == 401
    )
    assert (
        client.get("/dispatch/check/1", headers={"X-API-Key": wrong_key}).status_code
        == 403
    )

    # Valid key authenticates (denies missing lot 1 as normal JSON denial).
    valid_check = client.get("/dispatch/check/1", headers={"X-API-Key": scan_key})
    assert valid_check.status_code == 200
    assert valid_check.json()["allowed"] is False
    assert "LOT_NOT_FOUND" in valid_check.json()["blocking_conditions"]

    # Revoke the key -> subsequent check returns 401; duplicate revoke -> 409; audit events recorded.
    login(client, "Vikram", "3333")
    revoke_resp = client.post(
        f"/api/api-clients/{scan_client['id']}/revoke",
        json={"reason": "Lost handheld unit"},
    )
    assert revoke_resp.status_code == 200
    assert revoke_resp.json()["active"] is False
    assert revoke_resp.json()["revoked_at"] is not None
    assert "key_hash" not in revoke_resp.text
    assert scan_key not in revoke_resp.text

    assert (
        client.post(
            f"/api/api-clients/{scan_client['id']}/revoke", json={}
        ).status_code
        == 409
    )
    assert (
        client.post("/api/api-clients/999999/revoke", json={}).status_code == 404
    )

    events = client.get(f"/api/api-clients/{scan_client['id']}/events").json()
    assert [e["event_type"] for e in events] == ["PROVISIONED", "REVOKED"]
    assert events[1]["details"]["reason"] == "Lost handheld unit"

    assert (
        client.get("/dispatch/check/1", headers={"X-API-Key": scan_key}).status_code
        == 401
    )


def test_dispatch_eligibility_and_ancestor_quarantine_exception(client, db_path):
    # Provision scanner as Vikram.
    login(client, "Vikram", "3333")
    _, scan_key = provision_scanner(client, name="Gate-Scanner")
    assert client.post("/auth/logout").status_code == 200

    # Create 100-unit lot: pack 40 GOOD_PACKED (L-100-G40), split 10 REWORK (L-100-RW1),
    # pack 10 GOOD_PACKED and release all 10 (L-100-REL), then quarantine parent via 2x SCRAP!
    login(client, "Deepa", "1111")
    root = create_lot(client, lot_code="L-100", part_number="PN-20417", total_qty=100)
    record_reading(client, root["id"], measured_value="25.000", quantity=50)
    record_reading(client, root["id"], measured_value="24.970", quantity=10)
    rw1 = client.post(
        f"/api/lots/{root['id']}/split-rework",
        json={"lot_code": "L-100-RW1", "quantity": 10},
    ).json()["child"]
    assert client.post("/auth/logout").status_code == 200

    login(client, "Sanjay", "2222")
    g40 = client.post(
        f"/api/lots/{root['id']}/pack",
        json={"lot_code": "L-100-G40", "quantity": 40},
    ).json()["child"]
    g_rel = client.post(
        f"/api/lots/{root['id']}/pack",
        json={"lot_code": "L-100-REL", "quantity": 10},
    ).json()["child"]
    assert client.post(f"/api/lots/{g_rel['id']}/release", json={}).status_code == 200
    assert client.post("/auth/logout").status_code == 200

    # Quarantine root via two consecutive SCRAP readings (propagates to rw1, NOT g40/g_rel).
    login(client, "Deepa", "1111")
    record_reading(client, root["id"], measured_value="24.900", quantity=1)
    record_reading(client, root["id"], measured_value="24.900", quantity=1)
    assert client.post("/auth/logout").status_code == 200

    # Snapshot DB before running read-only dispatch checks.
    before = _db_snapshot(db_path)

    # 1) g40 (GOOD_PACKED, OPEN, packed_good_qty=40) MUST BE ALLOWED despite quarantined parent!
    t0 = time.perf_counter()
    allow_resp = client.get(
        f"/dispatch/check/{g40['id']}", headers={"X-API-Key": scan_key}
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert allow_resp.status_code == 200
    allow_body = allow_resp.json()
    assert allow_body["allowed"] is True
    assert allow_body["lot_id"] == g40["id"]
    assert allow_body["lot_code"] == "L-100-G40"
    assert allow_body["dispatchable_qty"] == 40
    assert allow_body["released_good_qty"] == 0
    assert allow_body["blocking_conditions"] == []
    assert elapsed_ms < 250.0  # fast local check

    # Also check lookup by lot_code works.
    by_code = client.get(
        "/dispatch/check/L-100-G40", headers={"X-API-Key": scan_key}
    )
    assert by_code.status_code == 200
    assert by_code.json()["allowed"] is True

    # 2) INCOMING quarantined root lot -> denied.
    root_chk = client.get(
        f"/dispatch/check/{root['id']}", headers={"X-API-Key": scan_key}
    ).json()
    assert root_chk["allowed"] is False
    assert "INVALID_LOT_TYPE" in root_chk["blocking_conditions"]
    assert "STATUS_QUARANTINED" in root_chk["blocking_conditions"]

    # 3) REWORK quarantined child -> denied.
    rw_chk = client.get(
        f"/dispatch/check/{rw1['id']}", headers={"X-API-Key": scan_key}
    ).json()
    assert rw_chk["allowed"] is False
    assert "INVALID_LOT_TYPE" in rw_chk["blocking_conditions"]
    assert "STATUS_QUARANTINED" in rw_chk["blocking_conditions"]

    # 4) Released-only lot (packed_good_qty == 0, released_good_qty == 10) -> denied.
    rel_chk = client.get(
        f"/dispatch/check/{g_rel['id']}", headers={"X-API-Key": scan_key}
    ).json()
    assert rel_chk["allowed"] is False
    assert "NO_PACKED_GOOD_QTY" in rel_chk["blocking_conditions"]
    assert rel_chk["released_good_qty"] == 10

    # 5) Unknown lot ID -> denied.
    miss_chk = client.get(
        "/dispatch/check/999999", headers={"X-API-Key": scan_key}
    ).json()
    assert miss_chk["allowed"] is False
    assert "LOT_NOT_FOUND" in miss_chk["blocking_conditions"]

    # Verify dispatch checks performed ZERO database writes.
    assert _db_snapshot(db_path) == before


def test_dispatch_denies_all_blocking_conditions_and_fails_closed(
    client, db_path, monkeypatch
):
    login(client, "Vikram", "3333")
    _, scan_key = provision_scanner(client, name="Gate-Scanner-2")
    assert client.post("/auth/logout").status_code == 200

    # Create packed lot g_hold (ON_HOLD) and g_quar (direct QUARANTINED) and g_partial_rel.
    login(client, "Deepa", "1111")
    src = create_lot(client, lot_code="L-BLK-SRC", part_number="PN-20901", total_qty=30)
    record_reading(client, src["id"], measured_value="0.010", quantity=30)
    assert client.post("/auth/logout").status_code == 200

    login(client, "Sanjay", "2222")
    g_hold = client.post(
        f"/api/lots/{src['id']}/pack", json={"lot_code": "L-BLK-HOLD", "quantity": 10}
    ).json()["child"]
    g_quar = client.post(
        f"/api/lots/{src['id']}/pack", json={"lot_code": "L-BLK-QUAR", "quantity": 10}
    ).json()["child"]
    g_open = client.post(
        f"/api/lots/{src['id']}/pack", json={"lot_code": "L-BLK-OPEN", "quantity": 10}
    ).json()["child"]
    # Partial release of 4 out of 10 on g_open -> remaining 6 still dispatchable!
    assert (
        client.post(f"/api/lots/{g_open['id']}/release", json={"quantity": 4}).status_code
        == 200
    )
    partial_chk = client.get(
        f"/dispatch/check/{g_open['id']}", headers={"X-API-Key": scan_key}
    ).json()
    assert partial_chk["allowed"] is True
    assert partial_chk["dispatchable_qty"] == 6
    assert partial_chk["released_good_qty"] == 4
    assert client.post("/auth/logout").status_code == 200

    # Place manual hold on g_hold and direct final-inspection FAIL on g_quar.
    login(client, "Vikram", "3333")
    client.post(f"/api/lots/{g_hold['id']}/hold", json={"reason": "Check label"})
    client.post(
        f"/api/lots/{g_quar['id']}/final-inspections",
        json={"result": "FAIL", "reason": "Direct defect on packed box"},
    )

    hold_chk = client.get(
        f"/dispatch/check/{g_hold['id']}", headers={"X-API-Key": scan_key}
    ).json()
    assert hold_chk["allowed"] is False
    assert "STATUS_ON_HOLD" in hold_chk["blocking_conditions"]
    assert "ACTIVE_MANUAL_HOLD" in hold_chk["blocking_conditions"]

    quar_chk = client.get(
        f"/dispatch/check/{g_quar['id']}", headers={"X-API-Key": scan_key}
    ).json()
    assert quar_chk["allowed"] is False
    assert "STATUS_QUARANTINED" in quar_chk["blocking_conditions"]
    assert "DIRECT_QUARANTINE" in quar_chk["blocking_conditions"]
    assert "DIRECT_QUALITY_ISSUE" in quar_chk["blocking_conditions"]

    # Simulate DB inconsistencies on g_open to ensure every single guard denies:
    # 1) Non-zero scrap_qty & unresolved REVIEW_REQUIRED & broken lineage:
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "UPDATE lots SET scrap_qty = 1, total_qty = total_qty + 1 WHERE id = ?",
            (g_open["id"],),
        )
        conn.execute(
            """
            INSERT INTO inspection_readings (
                lot_id, inspector_user_id, sequence_no, measured_value,
                classification, review_reason, is_valid, is_suspicious, quantity
            ) VALUES (?, 1, 1, '250.04', 'REVIEW_REQUIRED', 'SUSPICIOUS', 1, 1, 1)
            """,
            (g_open["id"],),
        )
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.execute(
            "UPDATE lots SET root_lot_id = NULL WHERE id = ?", (g_open["id"],)
        )
        conn.commit()
    finally:
        conn.close()

    inconsistent = client.get(
        f"/dispatch/check/{g_open['id']}", headers={"X-API-Key": scan_key}
    ).json()
    assert inconsistent["allowed"] is False
    assert "NON_PACKED_BUCKETS_NONZERO" in inconsistent["blocking_conditions"]
    assert "UNRESOLVED_REVIEW" in inconsistent["blocking_conditions"]
    assert "INVALID_LINEAGE" in inconsistent["blocking_conditions"]

    # Simulate conservation failure inside real _evaluate_dispatch_eligibility via proxy connection:
    real_get_ro = dispatch._get_readonly_connection

    class ConservationTamperConn:
        def __init__(self, inner):
            self._inner = inner

        def execute(self, sql, params=()):
            cursor = self._inner.execute(sql, params)
            if sql.strip().startswith("SELECT * FROM lots WHERE"):
                rows = [dict(r) for r in cursor.fetchall()]
                for r in rows:
                    r["total_qty"] = r["total_qty"] + 1
                class _FakeCursor:
                    def fetchall(self_c):
                        return rows
                    def fetchone(self_c):
                        return rows[0] if rows else None
                return _FakeCursor()
            return cursor

        def close(self):
            self._inner.close()

    monkeypatch.setattr(
        dispatch, "_get_readonly_connection", lambda: ConservationTamperConn(real_get_ro())
    )
    cons_resp = client.get(
        f"/dispatch/check/{g_open['id']}", headers={"X-API-Key": scan_key}
    )
    assert cons_resp.status_code == 200
    assert cons_resp.json()["allowed"] is False
    assert "CONSERVATION_VIOLATION" in cons_resp.json()["blocking_conditions"]

    # Simulate verification error after authentication -> 503 with allowed=False.
    monkeypatch.setattr(dispatch, "_get_readonly_connection", real_get_ro)

    def broken_eval(*args, **kwargs):
        raise sqlite3.OperationalError("Simulated DB failure during evaluation")

    monkeypatch.setattr(dispatch, "_evaluate_dispatch_eligibility", broken_eval)
    err_resp = client.get(
        f"/dispatch/check/{g_open['id']}", headers={"X-API-Key": scan_key}
    )
    assert err_resp.status_code == 503
    assert err_resp.json()["allowed"] is False
    assert "VERIFICATION_ERROR" in err_resp.json()["blocking_conditions"]

    # Simulate DB unavailable during auth -> fail closed (503).
    def broken_db():
        raise sqlite3.OperationalError("Simulated DB unavailable")

    monkeypatch.setattr(dispatch, "_get_readonly_connection", broken_db)
    auth_err = client.get(
        f"/dispatch/check/{g_open['id']}", headers={"X-API-Key": scan_key}
    )
    assert auth_err.status_code == 503


def test_legacy_api_clients_migration_and_env_scanner_bootstrap(tmp_path, monkeypatch):
    legacy_db = tmp_path / "legacy_clients.db"
    conn = sqlite3.connect(legacy_db)
    conn.executescript(
        """
        CREATE TABLE api_clients (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            key_hash TEXT NOT NULL,
            scope TEXT NOT NULL CHECK (scope = 'dispatch:check'),
            active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
            created_at TEXT NOT NULL DEFAULT ''
        );
        INSERT INTO api_clients (name, key_hash, scope, active)
        VALUES ('Existing-Scanner', 'abc123', 'dispatch:check', 1);
        """
    )
    conn.commit()
    conn.close()

    monkeypatch.setenv("QUALITY_DESK_DB", str(legacy_db))
    monkeypatch.setenv("QUALITY_DESK_SCANNER_KEY", "test-env-scanner-token")
    initialize_database(legacy_db)

    conn = sqlite3.connect(legacy_db)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute("SELECT * FROM api_clients ORDER BY id ASC").fetchall()
        assert len(rows) == 2
        assert rows[0]["name"] == "Existing-Scanner"
        assert rows[1]["name"] == "env-dispatch-scanner"
        assert rows[1]["key_hash"] == hash_api_key("test-env-scanner-token")
    finally:
        conn.close()

    with TestClient(create_app()) as c:
        resp = c.get(
            "/dispatch/check/999",
            headers={"X-API-Key": "test-env-scanner-token"},
        )
        assert resp.status_code == 200
        assert resp.json()["allowed"] is False
