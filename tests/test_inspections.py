"""Exact Decimal classification, inspection reading, bucket transfer, and quarantine tests."""

from __future__ import annotations

import json
import sqlite3
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.classification import PartSpec, classify_measurement
from app.main import create_app


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = tmp_path / "inspections_test.db"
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
    part_number: str,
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
    measured_value: object,
    quantity: int = 1,
    is_suspicious: bool = False,
    notes: str | None = None,
):
    payload: dict[str, object] = {
        "measured_value": measured_value,
        "quantity": quantity,
        "is_suspicious": is_suspicious,
    }
    if notes is not None:
        payload["notes"] = notes
    return client.post(f"/api/lots/{lot_id}/readings", json=payload)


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


def _spec_from_db(db_path, part_number: str) -> PartSpec:
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    try:
        row = connection.execute(
            "SELECT * FROM part_specs WHERE part_number = ?", (part_number,)
        ).fetchone()
        assert row is not None
        return PartSpec.from_row(row)
    finally:
        connection.close()


@pytest.mark.parametrize(
    ("part_number", "value", "expected_class", "expected_reason"),
    [
        # PN-20417: Nominal 25.000 +/- 0.015 (plausible 12.500..50.000)
        ("PN-20417", "24.985", "PASS", None),
        ("PN-20417", "25.000", "PASS", None),
        ("PN-20417", "25.015", "PASS", None),
        ("PN-20417", "24.960", "REWORK", None),
        ("PN-20417", "24.984", "REWORK", None),
        ("PN-20417", "24.959", "SCRAP", None),
        ("PN-20417", "25.016", "SCRAP", None),
        ("PN-20417", "12.500", "SCRAP", None),
        ("PN-20417", "50.000", "SCRAP", None),
        ("PN-20417", "24.9845", "REVIEW_REQUIRED", "UNSPECIFIED_REGION"),
        ("PN-20417", "24.984999999999999", "REVIEW_REQUIRED", "UNSPECIFIED_REGION"),
        ("PN-20417", "12.499", "REVIEW_REQUIRED", "SUSPICIOUS"),
        ("PN-20417", "50.001", "REVIEW_REQUIRED", "SUSPICIOUS"),
        ("PN-20417", "250.04", "REVIEW_REQUIRED", "SUSPICIOUS"),
        # PN-20533: Nominal 42.000 +/- 0.020 (plausible 21.000..84.000)
        ("PN-20533", "41.980", "PASS", None),
        ("PN-20533", "42.000", "PASS", None),
        ("PN-20533", "42.020", "PASS", None),
        ("PN-20533", "42.021", "REWORK", None),
        ("PN-20533", "42.080", "REWORK", None),
        ("PN-20533", "41.979", "SCRAP", None),
        ("PN-20533", "21.000", "SCRAP", None),
        ("PN-20533", "42.0205", "REVIEW_REQUIRED", "UNSPECIFIED_REGION"),
        ("PN-20533", "42.081", "REVIEW_REQUIRED", "UNSPECIFIED_REGION"),
        ("PN-20533", "84.000", "REVIEW_REQUIRED", "UNSPECIFIED_REGION"),
        ("PN-20533", "20.999", "REVIEW_REQUIRED", "SUSPICIOUS"),
        ("PN-20533", "84.001", "REVIEW_REQUIRED", "SUSPICIOUS"),
        # PN-20901: No stated nominal
        ("PN-20901", "0.000", "PASS", None),
        ("PN-20901", "0.030", "PASS", None),
        ("PN-20901", "0.031", "REWORK", None),
        ("PN-20901", "0.060", "REWORK", None),
        ("PN-20901", "0.061", "SCRAP", None),
        ("PN-20901", "0.0305", "REVIEW_REQUIRED", "UNSPECIFIED_REGION"),
        ("PN-20901", "-0.001", "REVIEW_REQUIRED", "UNSPECIFIED_REGION"),
    ],
)
def test_exact_decimal_classification_boundaries(
    client, db_path, part_number, value, expected_class, expected_reason
):
    spec = _spec_from_db(db_path, part_number)
    outcome = classify_measurement(value, spec)
    assert outcome.classification == expected_class
    assert outcome.review_reason == expected_reason
    assert outcome.parsed_value == Decimal(value)


def test_malformed_non_finite_and_operator_flagged_readings_require_review(client, db_path):
    spec_20901 = _spec_from_db(db_path, "PN-20901")
    for bad_text in ("NaN", "Infinity", "-Infinity", "abc", "0.01_5", "1e2"):
        outcome = classify_measurement(bad_text, spec_20901)
        assert outcome.classification == "REVIEW_REQUIRED"
        assert outcome.review_reason == "SUSPICIOUS"
        assert outcome.is_suspicious is True

    flagged = classify_measurement(
        "0.015", spec_20901, operator_flagged_suspicious=True
    )
    assert flagged.classification == "REVIEW_REQUIRED"
    assert flagged.review_reason == "SUSPICIOUS"
    assert flagged.is_suspicious is True

    with pytest.raises(ValueError):
        classify_measurement("   ", spec_20901)


def test_suspicious_250_04_moves_no_quantity_sets_on_hold_and_blocks_next_reading(
    client, db_path
):
    login(client, "Deepa", "1111")
    lot = create_lot(client, lot_code="L-SUSP-1", part_number="PN-20417", total_qty=10)

    first = record_reading(
        client, lot["id"], measured_value="24.950", quantity=1, notes="First scrap"
    )
    assert first.status_code == 201
    assert first.json()["reading"]["classification"] == "SCRAP"
    assert first.json()["lot"]["uninspected_qty"] == 9
    assert first.json()["lot"]["scrap_qty"] == 1
    assert first.json()["quarantine_triggered"] is False

    suspicious = record_reading(
        client, lot["id"], measured_value="250.04", quantity=1, notes="Typo check"
    )
    assert suspicious.status_code == 201
    body = suspicious.json()
    assert body["reading"]["measured_value"] == "250.04"
    assert body["reading"]["classification"] == "REVIEW_REQUIRED"
    assert body["reading"]["review_reason"] == "SUSPICIOUS"
    assert body["reading"]["is_suspicious"] is True
    assert body["reading"]["is_valid"] is True
    assert body["quarantine_triggered"] is False

    updated_lot = body["lot"]
    assert updated_lot["quality_status"] == "ON_HOLD"
    assert updated_lot["quarantine_reason"] is None
    assert updated_lot["uninspected_qty"] == 9
    assert updated_lot["scrap_qty"] == 1
    assert_lot_conserved(updated_lot)

    blocked = record_reading(client, lot["id"], measured_value="25.000", quantity=1)
    assert blocked.status_code == 409

    events = client.get(f"/api/lots/{lot['id']}/events").json()
    assert [e["event_type"] for e in events] == [
        "CREATED",
        "INSPECTED",
        "REVIEW_REQUIRED",
    ]
    assert events[-1]["details"]["review_reason"] == "SUSPICIOUS"


def test_unspecified_upper_pn20533_and_negative_pn20901_require_review_via_api(client):
    login(client, "Deepa", "1111")

    lot_20533 = create_lot(client, lot_code="L-20533", part_number="PN-20533", total_qty=5)
    upper = record_reading(client, lot_20533["id"], measured_value="42.081", quantity=1)
    assert upper.status_code == 201
    assert upper.json()["reading"]["classification"] == "REVIEW_REQUIRED"
    assert upper.json()["reading"]["review_reason"] == "UNSPECIFIED_REGION"
    assert upper.json()["reading"]["is_suspicious"] is False
    assert upper.json()["lot"]["quality_status"] == "ON_HOLD"
    assert upper.json()["lot"]["uninspected_qty"] == 5
    assert_lot_conserved(upper.json()["lot"])

    lot_20901 = create_lot(client, lot_code="L-20901", part_number="PN-20901", total_qty=5)
    neg = record_reading(client, lot_20901["id"], measured_value="-0.001", quantity=1)
    assert neg.status_code == 201
    assert neg.json()["reading"]["classification"] == "REVIEW_REQUIRED"
    assert neg.json()["reading"]["review_reason"] == "UNSPECIFIED_REGION"
    assert neg.json()["lot"]["quality_status"] == "ON_HOLD"
    assert neg.json()["lot"]["uninspected_qty"] == 5
    assert_lot_conserved(neg.json()["lot"])


def test_bucket_transfers_history_and_conservation_across_100_units(client):
    login(client, "Deepa", "1111")
    lot = create_lot(client, lot_code="L-100", part_number="PN-20417", total_qty=100)

    r1 = record_reading(client, lot["id"], measured_value="25.000", quantity=97)
    assert r1.status_code == 201
    assert r1.json()["reading"]["classification"] == "PASS"
    assert r1.json()["lot"]["uninspected_qty"] == 3
    assert r1.json()["lot"]["available_pass_qty"] == 97
    assert_lot_conserved(r1.json()["lot"])

    r2 = record_reading(client, lot["id"], measured_value="24.970", quantity=3)
    assert r2.status_code == 201
    assert r2.json()["reading"]["classification"] == "REWORK"
    assert r2.json()["lot"]["uninspected_qty"] == 0
    assert r2.json()["lot"]["available_pass_qty"] == 97
    assert r2.json()["lot"]["rework_qty"] == 3
    assert_lot_conserved(r2.json()["lot"])

    over = record_reading(client, lot["id"], measured_value="25.000", quantity=1)
    assert over.status_code == 409

    history = client.get(f"/api/lots/{lot['id']}/readings")
    assert history.status_code == 200
    items = history.json()
    assert [item["sequence_no"] for item in items] == [1, 2]
    assert [item["inspector_name"] for item in items] == ["Deepa", "Deepa"]


def test_rework_lot_reinspection_and_cycle_2_terminal_scrap(client, db_path):
    login(client, "Deepa", "1111")
    parent = create_lot(client, lot_code="L-PARENT", part_number="PN-20417", total_qty=10)

    connection = sqlite3.connect(db_path)
    try:
        # Simulate a cycle-1 rework child and a cycle-2 rework child (splitting is Phase 2).
        connection.execute(
            """
            INSERT INTO lots (
                lot_code, part_number, parent_lot_id, root_lot_id,
                lot_type, rework_cycle, quality_status, total_qty, rework_qty
            ) VALUES ('L-RW1', 'PN-20417', ?, ?, 'REWORK', 1, 'OPEN', 4, 4)
            """,
            (parent["id"], parent["id"]),
        )
        rw1_id = connection.execute(
            "SELECT id FROM lots WHERE lot_code = 'L-RW1'"
        ).fetchone()[0]
        connection.execute(
            """
            INSERT INTO lots (
                lot_code, part_number, parent_lot_id, root_lot_id,
                lot_type, rework_cycle, quality_status, total_qty, rework_qty
            ) VALUES ('L-RW2', 'PN-20417', ?, ?, 'REWORK', 2, 'OPEN', 4, 4)
            """,
            (rw1_id, parent["id"]),
        )
        rw2_id = connection.execute(
            "SELECT id FROM lots WHERE lot_code = 'L-RW2'"
        ).fetchone()[0]
        connection.commit()
    finally:
        connection.close()

    # Cycle-1 REWORK-band reading remains REWORK in rework_qty.
    c1_rework = record_reading(client, rw1_id, measured_value="24.960", quantity=1)
    assert c1_rework.status_code == 201
    assert c1_rework.json()["reading"]["classification"] == "REWORK"
    assert c1_rework.json()["reading"]["is_terminal_scrap"] is False
    assert c1_rework.json()["lot"]["rework_qty"] == 4
    assert c1_rework.json()["lot"]["scrap_qty"] == 0
    assert_lot_conserved(c1_rework.json()["lot"])

    # Cycle-1 PASS reading moves rework_qty -> available_pass_qty.
    c1_pass = record_reading(client, rw1_id, measured_value="25.000", quantity=2)
    assert c1_pass.status_code == 201
    assert c1_pass.json()["lot"]["rework_qty"] == 2
    assert c1_pass.json()["lot"]["available_pass_qty"] == 2
    assert_lot_conserved(c1_pass.json()["lot"])

    # Cycle-2 REWORK-band reading becomes mandatory terminal SCRAP.
    c2_first = record_reading(client, rw2_id, measured_value="24.984", quantity=1)
    assert c2_first.status_code == 201
    body1 = c2_first.json()
    assert body1["reading"]["classification"] == "SCRAP"
    assert body1["reading"]["is_terminal_scrap"] is True
    assert body1["reading"]["terminal_scrap_reason"] == "MAX_REWORK_CYCLES_EXCEEDED"
    assert body1["lot"]["rework_qty"] == 3
    assert body1["lot"]["scrap_qty"] == 1
    assert body1["quarantine_triggered"] is False
    assert_lot_conserved(body1["lot"])

    # Second terminal SCRAP counts toward the two-consecutive-SCRAP quarantine trigger.
    c2_second = record_reading(client, rw2_id, measured_value="24.960", quantity=1)
    assert c2_second.status_code == 201
    body2 = c2_second.json()
    assert body2["reading"]["classification"] == "SCRAP"
    assert body2["reading"]["is_terminal_scrap"] is True
    assert body2["quarantine_triggered"] is True
    assert body2["lot"]["quality_status"] == "QUARANTINED"
    assert body2["lot"]["quarantine_reason"] == "TWO_CONSECUTIVE_SCRAP"
    assert body2["lot"]["rework_qty"] == 2
    assert body2["lot"]["scrap_qty"] == 2
    assert_lot_conserved(body2["lot"])

    events = client.get(f"/api/lots/{rw2_id}/events").json()
    assert [e["event_type"] for e in events] == [
        "TERMINAL_SCRAP",
        "TERMINAL_SCRAP",
        "QUARANTINED",
    ]


def test_consecutive_scrap_quarantine_and_streak_breaking(client):
    login(client, "Deepa", "1111")
    lot_a = create_lot(client, lot_code="L-STREAK-A", part_number="PN-20417", total_qty=10)
    lot_b = create_lot(client, lot_code="L-STREAK-B", part_number="PN-20417", total_qty=10)

    # Lot A: SCRAP -> PASS (breaks) -> SCRAP -> REWORK (breaks) -> SCRAP (still OPEN)
    assert record_reading(client, lot_a["id"], measured_value="24.959").json()["quarantine_triggered"] is False
    assert record_reading(client, lot_a["id"], measured_value="25.000").json()["quarantine_triggered"] is False
    assert record_reading(client, lot_a["id"], measured_value="25.016").json()["quarantine_triggered"] is False
    assert record_reading(client, lot_a["id"], measured_value="24.970").json()["quarantine_triggered"] is False
    fifth = record_reading(client, lot_a["id"], measured_value="24.900").json()
    assert fifth["quarantine_triggered"] is False
    assert fifth["lot"]["quality_status"] == "OPEN"

    # Lot B has its own independent streak; one SCRAP on B does not combine with Lot A.
    b1 = record_reading(client, lot_b["id"], measured_value="24.900").json()
    assert b1["quarantine_triggered"] is False
    assert b1["lot"]["quality_status"] == "OPEN"

    # Second consecutive SCRAP on Lot A triggers QUARANTINED and blocks further readings.
    sixth = record_reading(client, lot_a["id"], measured_value="25.020")
    assert sixth.status_code == 201
    assert sixth.json()["quarantine_triggered"] is True
    assert sixth.json()["lot"]["quality_status"] == "QUARANTINED"
    assert sixth.json()["lot"]["quarantine_reason"] == "TWO_CONSECUTIVE_SCRAP"
    assert sixth.json()["lot"]["scrap_qty"] == 4
    assert sixth.json()["lot"]["available_pass_qty"] == 1
    assert sixth.json()["lot"]["rework_qty"] == 1
    assert sixth.json()["lot"]["uninspected_qty"] == 4
    assert_lot_conserved(sixth.json()["lot"])

    blocked = record_reading(client, lot_a["id"], measured_value="25.000")
    assert blocked.status_code == 409

    # Lot B remains OPEN.
    assert client.get(f"/api/lots/{lot_b['id']}").json()["quality_status"] == "OPEN"


def test_inspection_authorization_and_invalid_inputs(client, db_path):
    # Unauthenticated requests fail with 401.
    assert record_reading(client, 1, measured_value="25.000").status_code == 401
    assert client.get("/api/lots/1/readings").status_code == 401
    assert client.get("/api/lots/1/events").status_code == 401

    login(client, "Deepa", "1111")
    lot = create_lot(client, lot_code="L-AUTH", part_number="PN-20901", total_qty=5)

    # Invalid inputs fail cleanly with 422 (no floats, empty strings, bad quantities, extra fields).
    assert record_reading(client, lot["id"], measured_value=0.015).status_code == 422
    assert record_reading(client, lot["id"], measured_value="   ").status_code == 422
    assert record_reading(client, lot["id"], measured_value="0.015", quantity=0).status_code == 422
    assert record_reading(client, lot["id"], measured_value="0.015", quantity=-2).status_code == 422
    assert (
        client.post(
            f"/api/lots/{lot['id']}/readings",
            json={"measured_value": "0.015", "extra": 1},
        ).status_code
        == 422
    )
    assert record_reading(client, 999999, measured_value="0.015").status_code == 404
    assert client.get("/api/lots/999999/readings").status_code == 404
    assert client.post("/auth/logout").status_code == 200

    # Sanjay (Production Lead) cannot record readings, but can view history/events.
    login(client, "Sanjay", "2222")
    assert record_reading(client, lot["id"], measured_value="0.015").status_code == 403
    assert client.get(f"/api/lots/{lot['id']}/readings").status_code == 200
    assert client.get(f"/api/lots/{lot['id']}/events").status_code == 200
    assert client.post("/auth/logout").status_code == 200

    # Vikram (Quality Head) can record readings.
    login(client, "Vikram", "3333")
    vikram_reading = record_reading(client, lot["id"], measured_value="0.030", quantity=2)
    assert vikram_reading.status_code == 201
    assert vikram_reading.json()["reading"]["inspector_name"] == "Vikram"
    assert vikram_reading.json()["lot"]["available_pass_qty"] == 2

    # GOOD_PACKED lots cannot accept inspection readings.
    connection = sqlite3.connect(db_path)
    try:
        connection.execute(
            """
            INSERT INTO lots (
                lot_code, part_number, parent_lot_id, root_lot_id,
                lot_type, rework_cycle, quality_status, total_qty, packed_good_qty
            ) VALUES ('L-PACKED', 'PN-20901', ?, ?, 'GOOD_PACKED', 0, 'OPEN', 2, 2)
            """,
            (lot["id"], lot["id"]),
        )
        packed_id = connection.execute(
            "SELECT id FROM lots WHERE lot_code = 'L-PACKED'"
        ).fetchone()[0]
        connection.commit()
    finally:
        connection.close()

    assert record_reading(client, packed_id, measured_value="0.010").status_code == 409
