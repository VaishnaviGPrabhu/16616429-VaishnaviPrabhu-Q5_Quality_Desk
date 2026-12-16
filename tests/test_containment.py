"""Phase 3 tests: final inspections, quarantine propagation, and hold management."""

from __future__ import annotations

import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import containment
from app.main import create_app


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = tmp_path / "containment_test.db"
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


def test_final_inspection_pass_fail_validation_and_duplicates(client):
    login(client, "Deepa", "1111")
    lot_pass = create_lot(client, lot_code="L-FI-PASS", total_qty=10)
    record_reading(client, lot_pass["id"], measured_value="25.000", quantity=10)

    # PASS succeeds and keeps lot OPEN.
    pass_resp = client.post(
        f"/api/lots/{lot_pass['id']}/final-inspections",
        json={"result": "PASS", "reason": "Visual and dimensional OK"},
    )
    assert pass_resp.status_code == 201
    pass_body = pass_resp.json()
    assert pass_body["final_inspection"]["result"] == "PASS"
    assert pass_body["final_inspection"]["performed_by_name"] == "Deepa"
    assert pass_body["lot"]["quality_status"] == "OPEN"
    assert pass_body["quarantine_triggered"] is False
    assert_lot_conserved(pass_body["lot"])

    # Duplicate final inspection in same cycle is rejected (409).
    dup_pass = client.post(
        f"/api/lots/{lot_pass['id']}/final-inspections",
        json={"result": "PASS"},
    )
    assert dup_pass.status_code == 409

    # FAIL without reason or blank reason is rejected (422).
    lot_fail = create_lot(client, lot_code="L-FI-FAIL", total_qty=10)
    assert (
        client.post(
            f"/api/lots/{lot_fail['id']}/final-inspections",
            json={"result": "FAIL"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/api/lots/{lot_fail['id']}/final-inspections",
            json={"result": "FAIL", "reason": "   "},
        ).status_code
        == 422
    )

    # FAIL with reason quarantines the lot and records FINAL_INSPECTION_FAILED.
    fail_resp = client.post(
        f"/api/lots/{lot_fail['id']}/final-inspections",
        json={"result": "FAIL", "reason": "Surface burr on final sample"},
    )
    assert fail_resp.status_code == 201
    fail_body = fail_resp.json()
    assert fail_body["final_inspection"]["result"] == "FAIL"
    assert fail_body["lot"]["quality_status"] == "QUARANTINED"
    assert fail_body["lot"]["quarantine_reason"] == "FINAL_INSPECTION_FAILED"
    assert fail_body["quarantine_triggered"] is True
    assert_lot_conserved(fail_body["lot"])

    # Duplicate FAIL or PASS after FAIL before clearance is rejected (409).
    assert (
        client.post(
            f"/api/lots/{lot_fail['id']}/final-inspections",
            json={"result": "FAIL", "reason": "Again"},
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"/api/lots/{lot_fail['id']}/final-inspections",
            json={"result": "PASS"},
        ).status_code
        == 409
    )

    events = client.get(f"/api/lots/{lot_fail['id']}/events").json()
    assert [e["event_type"] for e in events] == ["CREATED", "FINAL_INSPECTION_FAILED"]
    assert events[-1]["details"]["reason"] == "Surface burr on final sample"

    history = client.get(f"/api/lots/{lot_fail['id']}/final-inspections")
    assert history.status_code == 200
    assert len(history.json()) == 1
    assert history.json()[0]["result"] == "FAIL"


def test_final_inspection_pass_does_not_clear_quarantine_review_or_hold(client):
    login(client, "Deepa", "1111")

    # 1) Unresolved REVIEW_REQUIRED -> ON_HOLD stays ON_HOLD after final PASS.
    lot_rev = create_lot(client, lot_code="L-FI-REV", total_qty=5)
    record_reading(client, lot_rev["id"], measured_value="250.04", quantity=1)
    assert (
        client.post(
            f"/api/lots/{lot_rev['id']}/final-inspections",
            json={"result": "PASS"},
        ).json()["lot"]["quality_status"]
        == "ON_HOLD"
    )

    # 2) Two consecutive SCRAP -> QUARANTINED stays QUARANTINED after final PASS.
    lot_quar = create_lot(client, lot_code="L-FI-QUAR", total_qty=5)
    record_reading(client, lot_quar["id"], measured_value="24.900", quantity=1)
    record_reading(client, lot_quar["id"], measured_value="24.900", quantity=1)
    assert (
        client.post(
            f"/api/lots/{lot_quar['id']}/final-inspections",
            json={"result": "PASS"},
        ).json()["lot"]["quality_status"]
        == "QUARANTINED"
    )

    # 3) Manual ON_HOLD -> stays ON_HOLD after final PASS.
    lot_hold = create_lot(client, lot_code="L-FI-HOLD", total_qty=5)
    assert client.post("/auth/logout").status_code == 200
    login(client, "Vikram", "3333")
    assert (
        client.post(
            f"/api/lots/{lot_hold['id']}/hold",
            json={"reason": "Gauge calibration check"},
        ).status_code
        == 201
    )
    pass_on_hold = client.post(
        f"/api/lots/{lot_hold['id']}/final-inspections",
        json={"result": "PASS"},
    )
    assert pass_on_hold.status_code == 201
    assert pass_on_hold.json()["lot"]["quality_status"] == "ON_HOLD"


def test_phase3_role_authorization_missing_and_validation(client):
    assert (
        client.post("/api/lots/1/final-inspections", json={"result": "PASS"}).status_code
        == 401
    )
    assert client.get("/api/lots/1/final-inspections").status_code == 401
    assert client.post("/api/lots/1/hold", json={"reason": "Hold"}).status_code == 401
    assert (
        client.post("/api/lots/1/release-hold", json={"reason": "Release"}).status_code
        == 401
    )
    assert (
        client.post("/api/lots/1/quarantine", json={"reason": "Quar"}).status_code
        == 401
    )
    assert client.get("/api/lots/1/holds").status_code == 401

    login(client, "Deepa", "1111")
    lot = create_lot(client, lot_code="L-P3-AUTH", total_qty=5)

    # Deepa cannot place holds, release holds, or place manual quarantine.
    assert (
        client.post(f"/api/lots/{lot['id']}/hold", json={"reason": "Check"}).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/lots/{lot['id']}/release-hold", json={"reason": "Clear"}
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/lots/{lot['id']}/quarantine", json={"reason": "Quar"}
        ).status_code
        == 403
    )
    assert client.post("/auth/logout").status_code == 200

    # Sanjay cannot record final inspection or manage holds/quarantine.
    login(client, "Sanjay", "2222")
    assert (
        client.post(
            f"/api/lots/{lot['id']}/final-inspections", json={"result": "PASS"}
        ).status_code
        == 403
    )
    assert (
        client.post(f"/api/lots/{lot['id']}/hold", json={"reason": "Check"}).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/lots/{lot['id']}/release-hold", json={"reason": "Clear"}
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/lots/{lot['id']}/quarantine", json={"reason": "Quar"}
        ).status_code
        == 403
    )
    assert client.get(f"/api/lots/{lot['id']}/final-inspections").status_code == 200
    assert client.get(f"/api/lots/{lot['id']}/holds").status_code == 200
    assert client.post("/auth/logout").status_code == 200

    # Vikram: missing lots -> 404; missing/blank reasons -> 422.
    login(client, "Vikram", "3333")
    assert (
        client.post(
            "/api/lots/999999/final-inspections", json={"result": "PASS"}
        ).status_code
        == 404
    )
    assert client.get("/api/lots/999999/final-inspections").status_code == 404
    assert (
        client.post("/api/lots/999999/hold", json={"reason": "Hold"}).status_code == 404
    )
    assert (
        client.post(
            "/api/lots/999999/release-hold", json={"reason": "Release"}
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/lots/999999/quarantine", json={"reason": "Quar"}
        ).status_code
        == 404
    )
    assert client.get("/api/lots/999999/holds").status_code == 404

    assert client.post(f"/api/lots/{lot['id']}/hold", json={"reason": "  "}).status_code == 422
    assert client.post(f"/api/lots/{lot['id']}/hold", json={}).status_code == 422
    assert (
        client.post(
            f"/api/lots/{lot['id']}/release-hold", json={"reason": ""}
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/api/lots/{lot['id']}/quarantine", json={"reason": "   "}
        ).status_code
        == 422
    )


def test_quarantine_propagation_preserves_packed_good_and_released_across_tree(client):
    # 40-part stakeholder scenario + multi-level rework tree + released child + scrap-only child.
    login(client, "Deepa", "1111")
    root = create_lot(client, lot_code="L-TREE-ROOT", part_number="PN-20417", total_qty=100)

    # 40 PASS (packed & stays shippable), 10 PASS (released), 15 REWORK (split across levels), 35 uninspected on root.
    record_reading(client, root["id"], measured_value="25.000", quantity=50)
    record_reading(client, root["id"], measured_value="24.970", quantity=15)

    rw1 = client.post(
        f"/api/lots/{root['id']}/split-rework",
        json={"lot_code": "L-TREE-RW1", "quantity": 15},
    ).json()["child"]
    # Cycle-1 rework: 5 PASS (available_pass_qty=5), 10 REWORK -> split 6 into cycle-2, 4 stay rework_qty.
    record_reading(client, rw1["id"], measured_value="25.000", quantity=5)
    rw2 = client.post(
        f"/api/lots/{rw1['id']}/split-rework",
        json={"lot_code": "L-TREE-RW2", "quantity": 6},
    ).json()["child"]
    # Cycle-2 rework: scrap 2, leave 4 in rework_qty; also create a scrap-only child simulation? No, keep rw2 with rework_qty=4.
    record_reading(client, rw2["id"], measured_value="24.900", quantity=2)

    assert client.post("/auth/logout").status_code == 200
    login(client, "Sanjay", "2222")
    packed_open = client.post(
        f"/api/lots/{root['id']}/pack",
        json={"lot_code": "L-TREE-G40", "quantity": 40},
    ).json()["child"]
    packed_released = client.post(
        f"/api/lots/{root['id']}/pack",
        json={"lot_code": "L-TREE-G10-REL", "quantity": 10},
    ).json()["child"]
    assert (
        client.post(f"/api/lots/{packed_released['id']}/release", json={}).status_code
        == 200
    )
    assert client.post("/auth/logout").status_code == 200

    # Trigger TWO_CONSECUTIVE_SCRAP on root (remaining 35 uninspected_qty).
    login(client, "Deepa", "1111")
    record_reading(client, root["id"], measured_value="24.900", quantity=1)
    q_trigger = record_reading(client, root["id"], measured_value="24.900", quantity=1)
    assert q_trigger["quarantine_triggered"] is True
    assert set(q_trigger["propagated_lot_ids"]) == {rw1["id"], rw2["id"]}
    assert q_trigger["lot"]["quality_status"] == "QUARANTINED"

    # Affected descendants (rw1: available_pass+rework; rw2: rework) are QUARANTINED.
    rw1_after = client.get(f"/api/lots/{rw1['id']}").json()
    rw2_after = client.get(f"/api/lots/{rw2['id']}").json()
    assert rw1_after["quality_status"] == "QUARANTINED"
    assert rw1_after["quarantine_reason"] == "PROPAGATED_FROM_PARENT:L-TREE-ROOT"
    assert rw2_after["quality_status"] == "QUARANTINED"
    assert rw2_after["quarantine_reason"] == "PROPAGATED_FROM_PARENT:L-TREE-ROOT"

    # GOOD_PACKED (40 parts) and released lot (10 parts) are NOT quarantined.
    packed_after = client.get(f"/api/lots/{packed_open['id']}").json()
    released_after = client.get(f"/api/lots/{packed_released['id']}").json()
    assert packed_after["quality_status"] == "OPEN"
    assert packed_after["quarantine_reason"] is None
    assert released_after["quality_status"] == "OPEN"
    assert released_after["released_good_qty"] == 10

    # Conservation across entire 100-unit tree.
    family = client.get(f"/api/lots/{root['id']}/genealogy").json()["family"]
    for member in family:
        assert_lot_conserved(member)
    assert sum(member["total_qty"] for member in family) == 100

    # Audit events written on propagated descendants.
    rw2_events = client.get(f"/api/lots/{rw2['id']}/events").json()
    assert rw2_events[-1]["event_type"] == "QUARANTINE_PROPAGATED"


def test_scrap_only_descendant_excluded_and_repeated_quarantine_no_duplicates(
    client, db_path
):
    login(client, "Deepa", "1111")
    root = create_lot(client, lot_code="L-REP-ROOT", total_qty=20)
    record_reading(client, root["id"], measured_value="24.970", quantity=10)

    c_affected = client.post(
        f"/api/lots/{root['id']}/split-rework",
        json={"lot_code": "L-REP-AFF", "quantity": 5},
    ).json()["child"]
    c_direct = client.post(
        f"/api/lots/{root['id']}/split-rework",
        json={"lot_code": "L-REP-DIR", "quantity": 3},
    ).json()["child"]
    c_scrap_only = client.post(
        f"/api/lots/{root['id']}/split-rework",
        json={"lot_code": "L-REP-SCRAP", "quantity": 2},
    ).json()["child"]

    # Scrap all 2 units of c_scrap_only (single qty=2 SCRAP reading -> still OPEN, scrap_qty=2).
    record_reading(client, c_scrap_only["id"], measured_value="24.900", quantity=2)

    assert client.post("/auth/logout").status_code == 200
    login(client, "Vikram", "3333")

    # Directly quarantine c_direct before parent quarantine.
    direct_q = client.post(
        f"/api/lots/{c_direct['id']}/quarantine",
        json={"reason": "Direct crack detected"},
    )
    assert direct_q.status_code == 200
    assert direct_q.json()["quarantine_applied"] is True

    # Now quarantine root; only c_affected should propagate.
    q1 = client.post(
        f"/api/lots/{root['id']}/quarantine",
        json={"reason": "Supplier containment"},
    )
    assert q1.status_code == 200
    assert q1.json()["quarantine_applied"] is True
    assert q1.json()["propagated_lot_ids"] == [c_affected["id"]]

    # c_direct keeps its direct reason and gets NO QUARANTINE_PROPAGATED event.
    c_direct_after = client.get(f"/api/lots/{c_direct['id']}").json()
    assert c_direct_after["quarantine_reason"] == "Direct crack detected"
    c_direct_events = client.get(f"/api/lots/{c_direct['id']}/events").json()
    assert [e["event_type"] for e in c_direct_events].count("QUARANTINE_PROPAGATED") == 0

    # c_scrap_only stays OPEN (only scrap_qty, no unverified/unreleased non-scrap qty).
    c_scrap_after = client.get(f"/api/lots/{c_scrap_only['id']}").json()
    assert c_scrap_after["quality_status"] == "OPEN"

    # Repeating manual quarantine on root produces no duplicate events.
    q2 = client.post(
        f"/api/lots/{root['id']}/quarantine",
        json={"reason": "Supplier containment"},
    )
    assert q2.status_code == 200
    assert q2.json()["quarantine_applied"] is False
    assert q2.json()["propagated_lot_ids"] == []

    root_events = client.get(f"/api/lots/{root['id']}/events").json()
    assert [e["event_type"] for e in root_events].count("QUARANTINED") == 1
    aff_events = client.get(f"/api/lots/{c_affected['id']}/events").json()
    assert [e["event_type"] for e in aff_events].count("QUARANTINE_PROPAGATED") == 1


def test_manual_holds_multi_hold_recalculation_and_quarantine_precedence(client):
    login(client, "Deepa", "1111")
    lot = create_lot(client, lot_code="L-HOLDS", total_qty=10)
    assert client.post("/auth/logout").status_code == 200

    login(client, "Vikram", "3333")
    # Place Hold 1 and Hold 2.
    h1 = client.post(
        f"/api/lots/{lot['id']}/hold",
        json={"reason": "Dimension drift check"},
    )
    assert h1.status_code == 201
    assert h1.json()["lot"]["quality_status"] == "ON_HOLD"
    h1_id = h1.json()["event_id"]

    h2 = client.post(
        f"/api/lots/{lot['id']}/hold",
        json={"reason": "Packaging label check"},
    )
    assert h2.status_code == 201
    assert h2.json()["lot"]["quality_status"] == "ON_HOLD"
    assert len(h2.json()["active_holds"]) == 2
    h2_id = h2.json()["event_id"]

    # Release Hold 1 -> Hold 2 still active -> remains ON_HOLD.
    rel1 = client.post(
        f"/api/lots/{lot['id']}/release-hold",
        json={"reason": "Gauge verified", "hold_event_id": h1_id},
    )
    assert rel1.status_code == 200
    assert rel1.json()["lot"]["quality_status"] == "ON_HOLD"
    assert [h["event_id"] for h in rel1.json()["active_holds"]] == [h2_id]

    # Releasing an already released hold_event_id fails (409).
    assert (
        client.post(
            f"/api/lots/{lot['id']}/release-hold",
            json={"reason": "Duplicate", "hold_event_id": h1_id},
        ).status_code
        == 409
    )

    # Release Hold 2 -> no holds, no review, no quarantine -> OPEN.
    rel2 = client.post(
        f"/api/lots/{lot['id']}/release-hold",
        json={"reason": "Label verified"},
    )
    assert rel2.status_code == 200
    assert rel2.json()["lot"]["quality_status"] == "OPEN"
    assert rel2.json()["active_holds"] == []

    # Direct quarantine cannot be released via normal hold-release endpoint (409).
    q_only = create_lot_as_deepa_and_quarantine(client, "L-Q-ONLY")
    quar_rel = client.post(
        f"/api/lots/{q_only['id']}/release-hold",
        json={"reason": "Attempt bypass"},
    )
    assert quar_rel.status_code == 409
    assert client.get(f"/api/lots/{q_only['id']}").json()["quality_status"] == "QUARANTINED"

    # Lot with BOTH manual hold and direct quarantine: releasing hold keeps QUARANTINED.
    h_both = client.post(
        f"/api/lots/{q_only['id']}/hold",
        json={"reason": "Secondary hold"},
    )
    assert h_both.status_code == 201
    assert h_both.json()["lot"]["quality_status"] == "QUARANTINED"

    rel_both = client.post(
        f"/api/lots/{q_only['id']}/release-hold",
        json={"reason": "Secondary check done"},
    )
    assert rel_both.status_code == 200
    assert rel_both.json()["lot"]["quality_status"] == "QUARANTINED"
    assert rel_both.json()["active_holds"] == []

    # Unresolved REVIEW_REQUIRED + manual hold: releasing manual hold keeps ON_HOLD.
    assert client.post("/auth/logout").status_code == 200
    login(client, "Deepa", "1111")
    rev_lot = create_lot(client, lot_code="L-REV-HOLD", total_qty=5)
    record_reading(client, rev_lot["id"], measured_value="250.04", quantity=1)
    assert client.post("/auth/logout").status_code == 200

    login(client, "Vikram", "3333")
    # Review-only lot with no manual hold rejects release-hold (409).
    assert (
        client.post(
            f"/api/lots/{rev_lot['id']}/release-hold",
            json={"reason": "No manual hold"},
        ).status_code
        == 409
    )
    # Add manual hold, then release it -> unresolved review still keeps ON_HOLD.
    assert (
        client.post(
            f"/api/lots/{rev_lot['id']}/hold",
            json={"reason": "Extra manual hold"},
        ).status_code
        == 201
    )
    rel_rev = client.post(
        f"/api/lots/{rev_lot['id']}/release-hold",
        json={"reason": "Manual hold done"},
    )
    assert rel_rev.status_code == 200
    assert rel_rev.json()["lot"]["quality_status"] == "ON_HOLD"
    assert rel_rev.json()["unresolved_review_count"] == 1


def create_lot_as_deepa_and_quarantine(client: TestClient, code: str) -> dict:
    assert client.post("/auth/logout").status_code == 200
    login(client, "Deepa", "1111")
    lot = create_lot(client, lot_code=code, total_qty=5)
    assert client.post("/auth/logout").status_code == 200
    login(client, "Vikram", "3333")
    res = client.post(
        f"/api/lots/{lot['id']}/quarantine",
        json={"reason": "Direct quarantine"},
    )
    assert res.status_code == 200
    return res.json()["lot"]


def test_transaction_rollback_when_propagation_fails(client, db_path, monkeypatch):
    login(client, "Deepa", "1111")
    root = create_lot(client, lot_code="L-RB-ROOT", total_qty=20)
    record_reading(client, root["id"], measured_value="24.970", quantity=6)
    child = client.post(
        f"/api/lots/{root['id']}/split-rework",
        json={"lot_code": "L-RB-CHILD", "quantity": 6},
    ).json()["child"]

    def failing_propagate(*args, **kwargs):
        raise RuntimeError("Simulated propagation failure")

    monkeypatch.setattr(containment, "propagate_quarantine", failing_propagate)

    with pytest.raises(RuntimeError, match="Simulated propagation failure"):
        client.post(
            f"/api/lots/{root['id']}/final-inspections",
            json={"result": "FAIL", "reason": "Must roll back"},
        )

    # Confirm root status, child status, final_inspections, and lot_events rolled back cleanly.
    root_after = client.get(f"/api/lots/{root['id']}").json()
    child_after = client.get(f"/api/lots/{child['id']}").json()
    assert root_after["quality_status"] == "OPEN"
    assert root_after["quarantine_reason"] is None
    assert child_after["quality_status"] == "OPEN"
    assert client.get(f"/api/lots/{root['id']}/final-inspections").json() == []

    root_events = client.get(f"/api/lots/{root['id']}/events").json()
    assert [e["event_type"] for e in root_events] == ["CREATED", "INSPECTED", "SPLIT"]


def test_final_inspection_fail_propagates_to_affected_descendants_only(client):
    login(client, "Deepa", "1111")
    root = create_lot(client, lot_code="L-FI-PROP-ROOT", total_qty=50)
    record_reading(client, root["id"], measured_value="25.000", quantity=40)
    record_reading(client, root["id"], measured_value="24.970", quantity=10)
    rw_child = client.post(
        f"/api/lots/{root['id']}/split-rework",
        json={"lot_code": "L-FI-PROP-RW1", "quantity": 10},
    ).json()["child"]

    assert client.post("/auth/logout").status_code == 200
    login(client, "Sanjay", "2222")
    packed_child = client.post(
        f"/api/lots/{root['id']}/pack",
        json={"lot_code": "L-FI-PROP-G40", "quantity": 40},
    ).json()["child"]
    assert client.post("/auth/logout").status_code == 200

    # Recreate root scenario where root still holds uninspected material + children?
    # Even better: test a root with remaining uninspected + rw_child + packed_child.
    login(client, "Deepa", "1111")
    r2 = create_lot(client, lot_code="L-FI-PROP-R2", total_qty=60)
    record_reading(client, r2["id"], measured_value="25.000", quantity=30)
    record_reading(client, r2["id"], measured_value="24.970", quantity=10)
    rw2 = client.post(
        f"/api/lots/{r2['id']}/split-rework",
        json={"lot_code": "L-FI-PROP-R2-RW1", "quantity": 10},
    ).json()["child"]
    assert client.post("/auth/logout").status_code == 200
    login(client, "Sanjay", "2222")
    g2 = client.post(
        f"/api/lots/{r2['id']}/pack",
        json={"lot_code": "L-FI-PROP-R2-G30", "quantity": 30},
    ).json()["child"]
    assert client.post("/auth/logout").status_code == 200

    login(client, "Deepa", "1111")
    fail_resp = client.post(
        f"/api/lots/{r2['id']}/final-inspections",
        json={"result": "FAIL", "reason": "Final audit failure"},
    )
    assert fail_resp.status_code == 201
    assert fail_resp.json()["propagated_lot_ids"] == [rw2["id"]]
    assert client.get(f"/api/lots/{rw2['id']}").json()["quality_status"] == "QUARANTINED"
    assert client.get(f"/api/lots/{g2['id']}").json()["quality_status"] == "OPEN"
    assert client.get(f"/api/lots/{rw_child['id']}").json()["quality_status"] == "OPEN"
    assert client.get(f"/api/lots/{packed_child['id']}").json()["quality_status"] == "OPEN"
