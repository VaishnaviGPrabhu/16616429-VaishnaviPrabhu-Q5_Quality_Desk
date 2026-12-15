"""Lot creation, validation, listing, filtering, permissions, and conservation tests."""

from __future__ import annotations

import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = tmp_path / "lots_test.db"
    monkeypatch.setenv("QUALITY_DESK_DB", str(path))
    return path


@pytest.fixture
def app(db_path):
    return create_app()


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        yield test_client


def login(client: TestClient, name: str, pin: str) -> None:
    response = client.post("/auth/login", json={"name": name, "pin": pin})
    assert response.status_code == 200


def create_lot(
    client: TestClient,
    *,
    lot_code: str = "L-100",
    part_number: str = "PN-20417",
    total_qty: int = 100,
):
    return client.post(
        "/api/lots",
        json={
            "lot_code": lot_code,
            "part_number": part_number,
            "total_qty": total_qty,
        },
    )


def test_create_lot_initializes_buckets_genealogy_and_audit(client, db_path):
    login(client, "Deepa", "1111")

    response = create_lot(client, lot_code=" L-100 ", part_number="PN-20417", total_qty=100)
    assert response.status_code == 201
    lot = response.json()

    assert lot["lot_code"] == "L-100"
    assert lot["part_number"] == "PN-20417"
    assert lot["lot_type"] == "INCOMING"
    assert lot["rework_cycle"] == 0
    assert lot["quality_status"] == "OPEN"
    assert lot["parent_lot_id"] is None
    assert lot["root_lot_id"] == lot["id"]
    assert lot["quarantine_reason"] is None
    assert lot["total_qty"] == 100
    assert lot["uninspected_qty"] == 100
    assert lot["available_pass_qty"] == 0
    assert lot["packed_good_qty"] == 0
    assert lot["released_good_qty"] == 0
    assert lot["rework_qty"] == 0
    assert lot["scrap_qty"] == 0
    assert sum(
        lot[key]
        for key in (
            "uninspected_qty",
            "available_pass_qty",
            "packed_good_qty",
            "released_good_qty",
            "rework_qty",
            "scrap_qty",
        )
    ) == lot["total_qty"]

    detail = client.get(f"/api/lots/{lot['id']}")
    assert detail.status_code == 200
    assert detail.json() == lot

    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    try:
        stored = connection.execute(
            "SELECT * FROM lots WHERE id = ?", (lot["id"],)
        ).fetchone()
        assert stored["total_qty"] == 100
        assert stored["uninspected_qty"] == 100
        event = connection.execute(
            "SELECT * FROM lot_events WHERE lot_id = ? AND event_type = 'CREATED'",
            (lot["id"],),
        ).fetchone()
        assert event is not None
        assert event["actor_user_id"] is not None
        assert json.loads(event["details_json"])["lot_code"] == "L-100"
    finally:
        connection.close()


def test_sanjay_can_create_lot(client):
    login(client, "Sanjay", "2222")
    response = create_lot(client, lot_code="L-SANJAY", part_number="PN-20533", total_qty=25)
    assert response.status_code == 201
    assert response.json()["lot_code"] == "L-SANJAY"
    assert response.json()["uninspected_qty"] == 25


def test_invalid_lot_inputs_are_rejected(client):
    login(client, "Deepa", "1111")

    assert create_lot(client, part_number="PN-99999").status_code == 400
    assert create_lot(client, total_qty=0).status_code == 422
    assert create_lot(client, total_qty=-5).status_code == 422
    assert create_lot(client, total_qty=1.5).status_code == 422
    assert create_lot(client, lot_code="   ").status_code == 422
    assert client.post(
        "/api/lots",
        json={"lot_code": "L-MISSING-QTY", "part_number": "PN-20417"},
    ).status_code == 422
    assert client.post(
        "/api/lots",
        json={"lot_code": "L-EXTRA", "part_number": "PN-20417", "total_qty": 1, "extra": True},
    ).status_code == 422

    listing = client.get("/api/lots")
    assert listing.status_code == 200
    assert listing.json() == []


def test_duplicate_lot_code_is_rejected(client):
    login(client, "Deepa", "1111")
    assert create_lot(client, lot_code="L-DUP").status_code == 201

    duplicate = create_lot(client, lot_code="L-DUP", total_qty=5)
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"] == "Lot code already exists"

    whitespace_duplicate = create_lot(client, lot_code=" L-DUP ", total_qty=5)
    assert whitespace_duplicate.status_code == 409

    listing = client.get("/api/lots")
    assert len(listing.json()) == 1


def test_unauthorized_lot_access_is_enforced(client):
    assert client.get("/api/lots").status_code == 401
    assert create_lot(client).status_code == 401

    # Quality Head Vikram can view lots but is not granted create_lot.
    login(client, "Vikram", "3333")
    assert client.get("/api/lots").status_code == 200
    create_attempt = create_lot(client, lot_code="L-VIKRAM")
    assert create_attempt.status_code == 403
    assert client.post("/auth/logout").status_code == 200

    # Inspector and Production Lead can view and create.
    login(client, "Deepa", "1111")
    created = create_lot(client, lot_code="L-VIEW", total_qty=3)
    assert created.status_code == 201
    lot_id = created.json()["id"]
    assert client.get("/api/lots").status_code == 200
    assert client.get(f"/api/lots/{lot_id}").status_code == 200
    assert client.post("/auth/logout").status_code == 200

    login(client, "Sanjay", "2222")
    assert client.get("/api/lots").status_code == 200
    assert client.get(f"/api/lots/{lot_id}").status_code == 200


def test_quantity_conservation_constraint_is_preserved(client, db_path):
    login(client, "Deepa", "1111")
    response = create_lot(client, lot_code="L-CONSERVE", total_qty=100)
    assert response.status_code == 201
    lot = response.json()
    assert (
        lot["total_qty"]
        == lot["uninspected_qty"]
        + lot["available_pass_qty"]
        + lot["packed_good_qty"]
        + lot["released_good_qty"]
        + lot["rework_qty"]
        + lot["scrap_qty"]
    )

    connection = sqlite3.connect(db_path)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "UPDATE lots SET total_qty = total_qty + 1 WHERE id = ?", (lot["id"],)
            )
            connection.commit()
        connection.rollback()
        row = connection.execute(
            "SELECT total_qty, uninspected_qty FROM lots WHERE id = ?", (lot["id"],)
        ).fetchone()
        assert row == (100, 100)
    finally:
        connection.close()


def test_list_filtering_by_id_code_part_and_status(client, db_path):
    login(client, "Deepa", "1111")
    first = create_lot(client, lot_code="L-100", part_number="PN-20417", total_qty=10).json()
    second = create_lot(client, lot_code="L-200", part_number="PN-20533", total_qty=20).json()
    third = create_lot(client, lot_code="L-300", part_number="PN-20901", total_qty=30).json()

    connection = sqlite3.connect(db_path)
    try:
        connection.execute(
            "UPDATE lots SET quality_status = 'ON_HOLD' WHERE id = ?", (second["id"],)
        )
        connection.commit()
    finally:
        connection.close()

    assert len(client.get("/api/lots").json()) == 3
    assert [lot["lot_code"] for lot in client.get("/api/lots").json()] == [
        "L-100",
        "L-200",
        "L-300",
    ]

    by_id = client.get(f"/api/lots?lot_id={second['id']}")
    assert by_id.status_code == 200
    assert [lot["lot_code"] for lot in by_id.json()] == ["L-200"]

    by_code = client.get("/api/lots?lot_code=l-30")
    assert by_code.status_code == 200
    assert [lot["lot_code"] for lot in by_code.json()] == ["L-300"]

    by_part = client.get("/api/lots?part_number=PN-20417")
    assert [lot["lot_code"] for lot in by_part.json()] == ["L-100"]

    open_lots = client.get("/api/lots?status=OPEN")
    assert [lot["lot_code"] for lot in open_lots.json()] == ["L-100", "L-300"]

    held = client.get("/api/lots?status=ON_HOLD")
    assert [lot["lot_code"] for lot in held.json()] == ["L-200"]

    combined = client.get("/api/lots?part_number=PN-20417&status=OPEN")
    assert [lot["lot_code"] for lot in combined.json()] == ["L-100"]

    no_match = client.get("/api/lots?lot_code=DOES-NOT-EXIST")
    assert no_match.status_code == 200
    assert no_match.json() == []

    invalid_status = client.get("/api/lots?status=NOT_A_STATUS")
    assert invalid_status.status_code == 422

    missing_detail = client.get("/api/lots/999999")
    assert missing_detail.status_code == 404
    # Keep the third created lot referenced to confirm all three were persisted.
    assert third["lot_code"] == "L-300"
    assert first["lot_code"] == "L-100"
