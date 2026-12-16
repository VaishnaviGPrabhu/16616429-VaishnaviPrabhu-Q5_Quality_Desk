"""Phase 4 tests: 100% containment sorting, Quality Head approval, and audited reading voids."""

from __future__ import annotations

import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import containment, inspections
from app.db import initialize_database
from app.main import create_app


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = tmp_path / "phase4_test.db"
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
    total_qty: int = 10,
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


def assert_lot_conserved(lot: dict) -> None:
    buckets = (
        lot["uninspected_qty"],
        lot["available_pass_qty"],
        lot["packed_good_qty"],
        lot["released_good_qty"],
        lot["rework_qty"],
        lot["scrap_qty"],
    )
    assert all(qty >= 0 for qty in buckets)
    assert lot["total_qty"] == sum(buckets)


def test_100_percent_containment_sort_partial_rejection_and_approval_flow(client):
    login(client, "Deepa", "1111")
    lot = create_lot(client, lot_code="L-SORT-1", total_qty=10)
    record_reading(client, lot["id"], measured_value="25.000", quantity=4)
    record_reading(client, lot["id"], measured_value="24.900", quantity=1)
    record_reading(client, lot["id"], measured_value="24.900", quantity=1)
    # Blocked on-hand = 4 uninspected + 4 pass = 8 (2 scrap excluded).

    # Partial sort cannot be marked complete (409) and if recorded IN_PROGRESS cannot be approved.
    bad_complete = client.post(
        f"/api/lots/{lot['id']}/containment-sorts",
        json={"inspected_qty": 5, "outcome": "Partial", "complete": True},
    )
    assert bad_complete.status_code == 409

    partial = client.post(
        f"/api/lots/{lot['id']}/containment-sorts",
        json={"inspected_qty": 5, "outcome": "In progress 5/8"},
    )
    assert partial.status_code == 201
    partial_id = partial.json()["containment_sort"]["id"]
    assert partial.json()["containment_sort"]["status"] == "IN_PROGRESS"
    assert partial.json()["containment_sort"]["affected_qty"] == 8

    # Deepa cannot approve or reject sorts (403).
    assert (
        client.post(
            f"/api/containment-sorts/{partial_id}/approve",
            json={"reason": "Attempt approve"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/containment-sorts/{partial_id}/reject",
            json={"reason": "Attempt reject"},
        ).status_code
        == 403
    )
    assert client.post("/auth/logout").status_code == 200

    # Sanjay cannot record, complete, approve, or reject sorts (403).
    login(client, "Sanjay", "2222")
    assert (
        client.post(
            f"/api/lots/{lot['id']}/containment-sorts",
            json={"inspected_qty": 8, "outcome": "All OK"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/containment-sorts/{partial_id}/complete",
            json={"inspected_qty": 8, "outcome": "All OK"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/containment-sorts/{partial_id}/approve",
            json={"reason": "Approve"},
        ).status_code
        == 403
    )
    assert client.post("/auth/logout").status_code == 200

    # Vikram cannot approve the incomplete partial sort (409).
    login(client, "Vikram", "3333")
    assert (
        client.post(
            f"/api/containment-sorts/{partial_id}/approve",
            json={"reason": "Incomplete"},
        ).status_code
        == 409
    )
    assert client.get(f"/api/lots/{lot['id']}").json()["quality_status"] == "QUARANTINED"
    assert client.post("/auth/logout").status_code == 200

    # Deepa completes the sort to 100% (8/8).
    login(client, "Deepa", "1111")
    completed = client.post(
        f"/api/containment-sorts/{partial_id}/complete",
        json={"inspected_qty": 8, "outcome": "8/8 inspected, no more defects"},
    )
    assert completed.status_code == 200
    assert completed.json()["containment_sort"]["status"] == "COMPLETED_PENDING_APPROVAL"
    assert client.post("/auth/logout").status_code == 200

    # Vikram rejects with missing reason -> 422; valid rejection leaves QUARANTINED.
    login(client, "Vikram", "3333")
    assert (
        client.post(
            f"/api/containment-sorts/{partial_id}/reject",
            json={"reason": "   "},
        ).status_code
        == 422
    )
    rejected = client.post(
        f"/api/containment-sorts/{partial_id}/reject",
        json={"reason": "Re-verify fixture calibration"},
    )
    assert rejected.status_code == 200
    assert rejected.json()["containment_sort"]["status"] == "REJECTED"
    assert rejected.json()["quarantine_cleared"] is False
    assert rejected.json()["lot"]["quality_status"] == "QUARANTINED"

    # Vikram himself records a new 100% sort and approves it with mandatory reason.
    second = client.post(
        f"/api/lots/{lot['id']}/containment-sorts",
        json={"inspected_qty": 8, "outcome": "8/8 sorted on calibrated gauge"},
    )
    assert second.status_code == 201
    second_id = second.json()["containment_sort"]["id"]
    assert second.json()["containment_sort"]["performed_by_name"] == "Vikram"

    assert (
        client.post(
            f"/api/containment-sorts/{second_id}/approve",
            json={"reason": ""},
        ).status_code
        == 422
    )
    approved = client.post(
        f"/api/containment-sorts/{second_id}/approve",
        json={"reason": "100% containment sort verified"},
    )
    assert approved.status_code == 200
    assert approved.json()["quarantine_cleared"] is True
    assert approved.json()["lot"]["quality_status"] == "OPEN"
    assert approved.json()["lot"]["quarantine_reason"] is None
    assert_lot_conserved(approved.json()["lot"])

    # Duplicate approval rejected (409) with no duplicate QUARANTINE_CLEARED event.
    dup_app = client.post(
        f"/api/containment-sorts/{second_id}/approve",
        json={"reason": "Duplicate"},
    )
    assert dup_app.status_code == 409

    events = client.get(f"/api/lots/{lot['id']}/events").json()
    event_types = [e["event_type"] for e in events]
    assert event_types.count("CONTAINMENT_SORT_REJECTED") == 1
    assert event_types.count("CONTAINMENT_SORT_APPROVED") == 1
    assert event_types.count("QUARANTINE_CLEARED") == 1

    sorts = client.get(f"/api/lots/{lot['id']}/containment-sorts").json()
    assert [s["status"] for s in sorts] == ["REJECTED", "APPROVED"]


def test_sort_approval_preserves_independent_holds_reviews_and_descendant_quarantine(
    client,
):
    login(client, "Deepa", "1111")
    root = create_lot(client, lot_code="L-DESC-ROOT", total_qty=20)
    record_reading(client, root["id"], measured_value="24.970", quantity=6)
    child = client.post(
        f"/api/lots/{root['id']}/split-rework",
        json={"lot_code": "L-DESC-RW1", "quantity": 6},
    ).json()["child"]

    # Place root ON_HOLD via REVIEW_REQUIRED (250.04) first, then add manual hold + final FAIL.
    record_reading(client, root["id"], measured_value="250.04", quantity=1)
    assert client.post("/auth/logout").status_code == 200

    login(client, "Vikram", "3333")
    client.post(f"/api/lots/{root['id']}/hold", json={"reason": "Independent manual hold"})
    fail_resp = client.post(
        f"/api/lots/{root['id']}/final-inspections",
        json={"result": "FAIL", "reason": "Final inspection failed"},
    )
    assert fail_resp.status_code == 201
    assert fail_resp.json()["propagated_lot_ids"] == [child["id"]]

    # Approve 100% sort on root (blocked = 14 uninspected).
    root_sort = client.post(
        f"/api/lots/{root['id']}/containment-sorts",
        json={"inspected_qty": 14, "outcome": "14/14 sorted"},
    ).json()["containment_sort"]
    root_app = client.post(
        f"/api/containment-sorts/{root_sort['id']}/approve",
        json={"reason": "Sort cleared quarantine only"},
    )
    assert root_app.status_code == 200
    assert root_app.json()["quarantine_cleared"] is True
    # Independent manual hold + unresolved review keep root ON_HOLD (not OPEN).
    assert root_app.json()["lot"]["quality_status"] == "ON_HOLD"

    # Descendant child MUST remain QUARANTINED until its own sort is approved.
    child_mid = client.get(f"/api/lots/{child['id']}").json()
    assert child_mid["quality_status"] == "QUARANTINED"

    child_sort = client.post(
        f"/api/lots/{child['id']}/containment-sorts",
        json={"inspected_qty": 6, "outcome": "6/6 rework units sorted"},
    ).json()["containment_sort"]
    child_app = client.post(
        f"/api/containment-sorts/{child_sort['id']}/approve",
        json={"reason": "Descendant sort approved"},
    )
    assert child_app.status_code == 200
    assert child_app.json()["lot"]["quality_status"] == "OPEN"


def test_stale_sort_after_void_and_failed_approval_rollback(client, monkeypatch):
    login(client, "Deepa", "1111")
    lot = create_lot(client, lot_code="L-STALE", total_qty=5)
    record_reading(client, lot["id"], measured_value="24.900", quantity=1)
    r2 = record_reading(client, lot["id"], measured_value="24.900", quantity=1)
    r2_id = r2["reading"]["id"]
    # Blocked qty = 3 uninspected.

    sort_res = client.post(
        f"/api/lots/{lot['id']}/containment-sorts",
        json={"inspected_qty": 3, "outcome": "Sorted remaining 3"},
    )
    assert sort_res.status_code == 201
    sort_id = sort_res.json()["containment_sort"]["id"]

    # Voiding r2 reverses 1 unit from scrap_qty -> uninspected_qty (blocked qty becomes 4).
    # Quarantine MUST remain active, and the old sort (3) is now stale.
    void_res = client.post(
        f"/api/readings/{r2_id}/void",
        json={"reason": "Wrong caliper reading"},
    )
    assert void_res.status_code == 200
    assert void_res.json()["lot"]["quality_status"] == "QUARANTINED"
    assert void_res.json()["lot"]["uninspected_qty"] == 4
    assert void_res.json()["lot"]["scrap_qty"] == 1
    assert void_res.json()["recomputed_two_consecutive_scrap"] is False
    assert client.post("/auth/logout").status_code == 200

    login(client, "Vikram", "3333")
    stale_app = client.post(
        f"/api/containment-sorts/{sort_id}/approve",
        json={"reason": "Try stale approval"},
    )
    assert stale_app.status_code == 409
    assert client.get(f"/api/lots/{lot['id']}").json()["quality_status"] == "QUARANTINED"

    # Re-complete sort to cover all 4 blocked units.
    recomplete = client.post(
        f"/api/containment-sorts/{sort_id}/complete",
        json={"inspected_qty": 4, "outcome": "4/4 sorted after void"},
    )
    assert recomplete.status_code == 200

    # Simulate an exception during approval after DB updates -> must roll back completely.
    original_assert = containment._assert_conservation
    calls = {"n": 0}

    def fail_on_second_check(row):
        calls["n"] += 1
        if calls["n"] >= 2:
            raise RuntimeError("Simulated approval failure")
        return original_assert(row)

    monkeypatch.setattr(containment, "_assert_conservation", fail_on_second_check)
    with pytest.raises(RuntimeError, match="Simulated approval failure"):
        client.post(
            f"/api/containment-sorts/{sort_id}/approve",
            json={"reason": "Rollback test"},
        )

    monkeypatch.setattr(containment, "_assert_conservation", original_assert)
    lot_after_rb = client.get(f"/api/lots/{lot['id']}").json()
    assert lot_after_rb["quality_status"] == "QUARANTINED"
    sort_after_rb = client.get(f"/api/lots/{lot['id']}/containment-sorts").json()[0]
    assert sort_after_rb["status"] == "COMPLETED_PENDING_APPROVAL"
    events_after_rb = client.get(f"/api/lots/{lot['id']}/events").json()
    assert "QUARANTINE_CLEARED" not in [e["event_type"] for e in events_after_rb]


def test_zero_affected_qty_sort_and_legacy_db_migration(tmp_path, monkeypatch):
    # First verify migrating an existing DB with the legacy CHECK (affected_qty > 0).
    legacy_db = tmp_path / "legacy.db"
    conn = sqlite3.connect(legacy_db)
    conn.executescript(
        """
        CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE, role TEXT NOT NULL, pin_hash TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL DEFAULT '');
        CREATE TABLE part_specs (part_number TEXT PRIMARY KEY, nominal_mm TEXT, nominal_tolerance_mm TEXT, pass_min_mm TEXT NOT NULL, pass_max_mm TEXT NOT NULL, rework_min_mm TEXT, rework_max_mm TEXT, scrap_below_mm TEXT, scrap_above_mm TEXT, review_policy TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT '');
        CREATE TABLE lots (id INTEGER PRIMARY KEY AUTOINCREMENT, lot_code TEXT NOT NULL UNIQUE, part_number TEXT NOT NULL REFERENCES part_specs(part_number), parent_lot_id INTEGER, root_lot_id INTEGER, lot_type TEXT NOT NULL, rework_cycle INTEGER NOT NULL DEFAULT 0, quality_status TEXT NOT NULL DEFAULT 'OPEN', total_qty INTEGER NOT NULL DEFAULT 0, uninspected_qty INTEGER NOT NULL DEFAULT 0, available_pass_qty INTEGER NOT NULL DEFAULT 0, packed_good_qty INTEGER NOT NULL DEFAULT 0, released_good_qty INTEGER NOT NULL DEFAULT 0, rework_qty INTEGER NOT NULL DEFAULT 0, scrap_qty INTEGER NOT NULL DEFAULT 0, quarantine_reason TEXT, created_at TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL DEFAULT '');
        CREATE TABLE lot_events (id INTEGER PRIMARY KEY AUTOINCREMENT, lot_id INTEGER NOT NULL REFERENCES lots(id), event_type TEXT NOT NULL, actor_user_id INTEGER, details_json TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL DEFAULT '');
        CREATE TABLE containment_sorts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lot_id INTEGER NOT NULL REFERENCES lots(id),
            quarantine_event_id INTEGER NOT NULL REFERENCES lot_events(id),
            affected_qty INTEGER NOT NULL CHECK (affected_qty > 0),
            inspected_qty INTEGER NOT NULL DEFAULT 0 CHECK (inspected_qty >= 0 AND inspected_qty <= affected_qty),
            outcome TEXT,
            performed_by_user_id INTEGER NOT NULL REFERENCES users(id),
            performed_at TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'IN_PROGRESS',
            approved_by_user_id INTEGER REFERENCES users(id),
            approved_at TEXT,
            approval_reason TEXT,
            created_at TEXT NOT NULL DEFAULT ''
        );
        """
    )
    conn.commit()
    conn.close()

    monkeypatch.setenv("QUALITY_DESK_DB", str(legacy_db))
    initialize_database(legacy_db)

    conn = sqlite3.connect(legacy_db)
    ddl = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'containment_sorts'"
    ).fetchone()[0]
    conn.close()
    assert "affected_qty >= 0" in ddl

    with TestClient(create_app()) as c:
        login(c, "Deepa", "1111")
        lot = create_lot(c, lot_code="L-ZERO-Q", total_qty=2)
        record_reading(c, lot["id"], measured_value="24.900", quantity=1)
        q2 = record_reading(client=c, lot_id=lot["id"], measured_value="24.900", quantity=1)
        assert q2["quarantine_triggered"] is True
        assert q2["lot"]["scrap_qty"] == 2
        assert q2["lot"]["uninspected_qty"] == 0

        zero_sort = c.post(
            f"/api/lots/{lot['id']}/containment-sorts",
            json={"inspected_qty": 0, "outcome": "0 on-hand units remain; all 2 scrapped"},
        )
        assert zero_sort.status_code == 201
        sort_obj = zero_sort.json()["containment_sort"]
        assert sort_obj["affected_qty"] == 0
        assert sort_obj["inspected_qty"] == 0
        assert sort_obj["status"] == "COMPLETED_PENDING_APPROVAL"
        assert c.post("/auth/logout").status_code == 200

        login(c, "Vikram", "3333")
        approved = c.post(
            f"/api/containment-sorts/{sort_obj['id']}/approve",
            json={"reason": "Verified 0 blocked on-hand units"},
        )
        assert approved.status_code == 200
        assert approved.json()["quarantine_cleared"] is True
        assert approved.json()["lot"]["quality_status"] == "OPEN"
        assert_lot_conserved(approved.json()["lot"])


def test_void_permissions_ownership_audit_and_review_resolution(client):
    login(client, "Deepa", "1111")
    lot = create_lot(client, lot_code="L-VOID-PERM", total_qty=10)
    typo = record_reading(client, lot["id"], measured_value="250.04", quantity=1)
    typo_id = typo["reading"]["id"]
    assert typo["lot"]["quality_status"] == "ON_HOLD"

    # Missing/blank reason -> 422; missing reading -> 404.
    assert client.post(f"/api/readings/{typo_id}/void", json={"reason": "   "}).status_code == 422
    assert client.post("/api/readings/999999/void", json={"reason": "Missing"}).status_code == 404

    # Deepa voids her own 250.04 typo -> resolves review ON_HOLD to OPEN, keeps original reading.
    void_typo = client.post(
        f"/api/readings/{typo_id}/void",
        json={"reason": "Decimal point entry typo"},
    )
    assert void_typo.status_code == 200
    assert void_typo.json()["lot"]["quality_status"] == "OPEN"
    assert void_typo.json()["reading"]["is_valid"] is False
    assert void_typo.json()["reading"]["measured_value"] == "250.04"
    assert void_typo.json()["void"]["reason"] == "Decimal point entry typo"
    assert void_typo.json()["void"]["voided_by_name"] == "Deepa"

    # Duplicate void -> 409.
    assert (
        client.post(
            f"/api/readings/{typo_id}/void", json={"reason": "Again"}
        ).status_code
        == 409
    )
    assert client.post("/auth/logout").status_code == 200

    # Vikram records a reading; Sanjay cannot void; Deepa cannot void Vikram's reading (403);
    # Vikram CAN void Deepa's reading (200).
    login(client, "Vikram", "3333")
    vikram_r = record_reading(client, lot["id"], measured_value="25.000", quantity=2)
    vikram_r_id = vikram_r["reading"]["id"]
    assert client.post("/auth/logout").status_code == 200

    login(client, "Sanjay", "2222")
    assert (
        client.post(
            f"/api/readings/{vikram_r_id}/void", json={"reason": "No perm"}
        ).status_code
        == 403
    )
    assert client.post("/auth/logout").status_code == 200

    login(client, "Deepa", "1111")
    assert (
        client.post(
            f"/api/readings/{vikram_r_id}/void", json={"reason": "Not mine"}
        ).status_code
        == 403
    )
    deepa_pass = record_reading(client, lot["id"], measured_value="25.000", quantity=2)
    deepa_pass_id = deepa_pass["reading"]["id"]
    assert client.post("/auth/logout").status_code == 200

    login(client, "Vikram", "3333")
    vikram_voids_deepa = client.post(
        f"/api/readings/{deepa_pass_id}/void",
        json={"reason": "Quality Head audit correction"},
    )
    assert vikram_voids_deepa.status_code == 200
    assert vikram_voids_deepa.json()["lot"]["available_pass_qty"] == 2
    assert vikram_voids_deepa.json()["lot"]["uninspected_qty"] == 8
    assert_lot_conserved(vikram_voids_deepa.json()["lot"])

    history = client.get(f"/api/lots/{lot['id']}/readings").json()
    assert len(history) == 3
    assert history[0]["is_valid"] is False
    assert history[0]["void"]["reason"] == "Decimal point entry typo"
    assert history[1]["is_valid"] is True
    assert history[2]["is_valid"] is False
    assert history[2]["void"]["voided_by_name"] == "Vikram"


def test_void_reverses_buckets_breaks_scrap_streak_rejects_unsafe_and_preserves_holds(
    client, monkeypatch
):
    login(client, "Deepa", "1111")
    lot = create_lot(client, lot_code="L-VOID-SAFE", total_qty=10)

    # 1) Voided SCRAP reading no longer counts toward two-consecutive-SCRAP trigger.
    s1 = record_reading(client, lot["id"], measured_value="24.900", quantity=1)
    assert client.post(
        f"/api/readings/{s1['reading']['id']}/void", json={"reason": "False scrap"}
    ).status_code == 200
    s2 = record_reading(client, lot["id"], measured_value="24.900", quantity=1)
    assert s2["quarantine_triggered"] is False
    assert s2["lot"]["quality_status"] == "OPEN"
    assert s2["lot"]["scrap_qty"] == 1
    assert s2["lot"]["uninspected_qty"] == 9

    # 2) Safe reversal of REWORK reading before any split/downstream move.
    rw_safe = record_reading(client, lot["id"], measured_value="24.970", quantity=2)
    assert rw_safe["lot"]["rework_qty"] == 2
    assert rw_safe["lot"]["uninspected_qty"] == 7
    void_rw_safe = client.post(
        f"/api/readings/{rw_safe['reading']['id']}/void",
        json={"reason": "Rework entry corrected"},
    )
    assert void_rw_safe.status_code == 200
    assert void_rw_safe.json()["lot"]["rework_qty"] == 0
    assert void_rw_safe.json()["lot"]["uninspected_qty"] == 9
    assert_lot_conserved(void_rw_safe.json()["lot"])

    # 3) Unsafe void after downstream split/pack movement returns 409.
    rw = record_reading(client, lot["id"], measured_value="24.970", quantity=3)
    ps = record_reading(client, lot["id"], measured_value="25.000", quantity=4)
    assert ps["lot"]["uninspected_qty"] == 2

    # Move 2 of 4 PASS into GOOD_PACKED and 2 of 3 REWORK into REWORK child -> unsafe to void!
    split_res = client.post(
        f"/api/lots/{lot['id']}/split-rework",
        json={"lot_code": "L-VOID-RW1", "quantity": 2},
    )
    assert split_res.status_code == 201
    assert client.post("/auth/logout").status_code == 200

    login(client, "Sanjay", "2222")
    pack_res = client.post(
        f"/api/lots/{lot['id']}/pack",
        json={"lot_code": "L-VOID-G1", "quantity": 2},
    )
    assert pack_res.status_code == 201
    assert client.post("/auth/logout").status_code == 200

    # Deepa tries to void rw (3 needed, 1 left) and ps (4 needed, 2 left) -> both 409!
    login(client, "Deepa", "1111")
    assert (
        client.post(
            f"/api/readings/{rw['reading']['id']}/void", json={"reason": "Split already"}
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"/api/readings/{ps['reading']['id']}/void", json={"reason": "Packed already"}
        ).status_code
        == 409
    )
    assert client.post("/auth/logout").status_code == 200

    # 4) Voiding a review reading does NOT clear an independent manual hold.
    login(client, "Deepa", "1111")
    hold_lot = create_lot(client, lot_code="L-VOID-HOLD", total_qty=5)
    rev = record_reading(client, hold_lot["id"], measured_value="250.04", quantity=1)
    assert client.post("/auth/logout").status_code == 200

    login(client, "Vikram", "3333")
    client.post(f"/api/lots/{hold_lot['id']}/hold", json={"reason": "Keep held"})
    void_rev = client.post(
        f"/api/readings/{rev['reading']['id']}/void",
        json={"reason": "Typo voided while manual hold remains"},
    )
    assert void_rev.status_code == 200
    assert void_rev.json()["lot"]["quality_status"] == "ON_HOLD"

    # 5) Failed void rolls back completely.
    rb_lot = create_lot_as_vikram_via_deepa(client, "L-VOID-RB", total_qty=5)
    pass_r = record_reading(client, rb_lot["id"], measured_value="25.000", quantity=2)
    pass_r_id = pass_r["reading"]["id"]

    original_assert = inspections._assert_conservation

    def boom(row):
        raise RuntimeError("Simulated void rollback failure")

    monkeypatch.setattr(inspections, "_assert_conservation", boom)
    with pytest.raises(RuntimeError, match="Simulated void rollback failure"):
        client.post(
            f"/api/readings/{pass_r_id}/void", json={"reason": "Should roll back"}
        )

    monkeypatch.setattr(inspections, "_assert_conservation", original_assert)
    lot_after = client.get(f"/api/lots/{rb_lot['id']}").json()
    assert lot_after["available_pass_qty"] == 2
    assert lot_after["uninspected_qty"] == 3
    readings_after = client.get(f"/api/lots/{rb_lot['id']}/readings").json()
    target = next(r for r in readings_after if r["id"] == pass_r_id)
    assert target["is_valid"] is True
    assert target["void"] is None


def create_lot_as_vikram_via_deepa(
    client: TestClient, lot_code: str, *, total_qty: int = 5
) -> dict:
    assert client.post("/auth/logout").status_code == 200
    login(client, "Deepa", "1111")
    lot = create_lot(client, lot_code=lot_code, total_qty=total_qty)
    assert client.post("/auth/logout").status_code == 200
    login(client, "Vikram", "3333")
    return lot
