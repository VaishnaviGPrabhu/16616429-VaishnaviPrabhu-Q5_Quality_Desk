"""Phase 2 tests: rework splitting, cycle-3 rejection, packing, release, genealogy."""

from __future__ import annotations

import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = tmp_path / "lot_ops_test.db"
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


def test_sample_100_split_pack_release_and_conservation(client):
    login(client, "Deepa", "1111")
    root = create_lot(client, lot_code="L-100", part_number="PN-20417", total_qty=100)

    record_reading(client, root["id"], measured_value="25.000", quantity=97)
    record_reading(client, root["id"], measured_value="24.970", quantity=3)

    split_resp = client.post(
        f"/api/lots/{root['id']}/split-rework",
        json={"lot_code": "L-100-RW1", "quantity": 3},
    )
    assert split_resp.status_code == 201
    split_data = split_resp.json()
    parent_after_split = split_data["parent"]
    rw1 = split_data["child"]

    assert parent_after_split["total_qty"] == 97
    assert parent_after_split["available_pass_qty"] == 97
    assert parent_after_split["rework_qty"] == 0
    assert parent_after_split["quality_status"] == "OPEN"
    assert_lot_conserved(parent_after_split)

    assert rw1["lot_code"] == "L-100-RW1"
    assert rw1["lot_type"] == "REWORK"
    assert rw1["rework_cycle"] == 1
    assert rw1["parent_lot_id"] == root["id"]
    assert rw1["root_lot_id"] == root["id"]
    assert rw1["part_number"] == "PN-20417"
    assert rw1["total_qty"] == 3
    assert rw1["rework_qty"] == 3
    assert_lot_conserved(rw1)

    assert client.post("/auth/logout").status_code == 200
    login(client, "Sanjay", "2222")

    pack_resp = client.post(
        f"/api/lots/{root['id']}/pack",
        json={"lot_code": "L-100-G1", "quantity": 97},
    )
    assert pack_resp.status_code == 201
    pack_data = pack_resp.json()
    parent_after_pack = pack_data["parent"]
    g1 = pack_data["child"]

    assert parent_after_pack["total_qty"] == 0
    assert parent_after_pack["available_pass_qty"] == 0
    assert parent_after_pack["quality_status"] == "CLOSED"
    assert_lot_conserved(parent_after_pack)

    assert g1["lot_code"] == "L-100-G1"
    assert g1["lot_type"] == "GOOD_PACKED"
    assert g1["rework_cycle"] == 0
    assert g1["parent_lot_id"] == root["id"]
    assert g1["root_lot_id"] == root["id"]
    assert g1["total_qty"] == 97
    assert g1["packed_good_qty"] == 97
    assert g1["released_good_qty"] == 0
    assert_lot_conserved(g1)

    # Partial then remaining external release by Sanjay.
    rel_partial = client.post(
        f"/api/lots/{g1['id']}/release",
        json={"quantity": 40, "reference": "SHIP-001", "notes": "First truck"},
    )
    assert rel_partial.status_code == 200
    assert rel_partial.json()["released_qty"] == 40
    assert rel_partial.json()["lot"]["packed_good_qty"] == 57
    assert rel_partial.json()["lot"]["released_good_qty"] == 40
    assert_lot_conserved(rel_partial.json()["lot"])

    rel_rest = client.post(f"/api/lots/{g1['id']}/release", json={})
    assert rel_rest.status_code == 200
    assert rel_rest.json()["released_qty"] == 57
    assert rel_rest.json()["lot"]["packed_good_qty"] == 0
    assert rel_rest.json()["lot"]["released_good_qty"] == 97
    assert_lot_conserved(rel_rest.json()["lot"])

    # Genealogy & family conservation check (97 + 3 + 0 = 100).
    genealogy = client.get(f"/api/lots/{g1['id']}/genealogy")
    assert genealogy.status_code == 200
    gen_data = genealogy.json()
    assert gen_data["root"]["id"] == root["id"]
    assert gen_data["parent"]["id"] == root["id"]
    assert [a["id"] for a in gen_data["ancestors"]] == [root["id"]]
    assert gen_data["children"] == []
    assert gen_data["family_total_qty"] == 100
    assert sum(item["total_qty"] for item in gen_data["family"]) == 100

    root_events = client.get(f"/api/lots/{root['id']}/events").json()
    assert [e["event_type"] for e in root_events] == [
        "CREATED",
        "INSPECTED",
        "INSPECTED",
        "SPLIT",
        "PACKED",
    ]
    g1_events = client.get(f"/api/lots/{g1['id']}/events").json()
    assert [e["event_type"] for e in g1_events] == [
        "CREATED",
        "RELEASE_RECORDED",
        "RELEASE_RECORDED",
    ]


def test_rework_cycles_1_and_2_and_reject_cycle_3_plus_packing_reworked_pass(client):
    login(client, "Deepa", "1111")
    root = create_lot(client, lot_code="L-RW-ROOT", part_number="PN-20533", total_qty=10)
    record_reading(client, root["id"], measured_value="42.050", quantity=10)

    # Cycle 0 -> Cycle 1
    rw1 = client.post(
        f"/api/lots/{root['id']}/split-rework",
        json={"lot_code": "L-RW-C1", "quantity": 6},
    ).json()["child"]
    assert rw1["rework_cycle"] == 1

    # Re-inspect Cycle 1: 2 PASS, 4 REWORK
    record_reading(client, rw1["id"], measured_value="42.000", quantity=2)
    record_reading(client, rw1["id"], measured_value="42.050", quantity=4)

    # Cycle 1 -> Cycle 2
    rw2_resp = client.post(
        f"/api/lots/{rw1['id']}/split-rework",
        json={"lot_code": "L-RW-C2", "quantity": 4},
    )
    assert rw2_resp.status_code == 201
    rw2 = rw2_resp.json()["child"]
    assert rw2["rework_cycle"] == 2
    assert rw2["parent_lot_id"] == rw1["id"]
    assert rw2["root_lot_id"] == root["id"]

    # Attempt to split Cycle 2 into Cycle 3 must be rejected (409).
    rw3_resp = client.post(
        f"/api/lots/{rw2['id']}/split-rework",
        json={"lot_code": "L-RW-C3", "quantity": 1},
    )
    assert rw3_resp.status_code == 409
    assert "cycle-3" in rw3_resp.json()["detail"].lower()

    # Cycle-2 inspection: 2 PASS (packable), 1 REWORK-band -> terminal SCRAP.
    record_reading(client, rw2["id"], measured_value="42.000", quantity=2)
    term = record_reading(client, rw2["id"], measured_value="42.030", quantity=1)
    assert term["reading"]["is_terminal_scrap"] is True
    assert term["lot"]["scrap_qty"] == 1

    # Deepa cannot pack PASS from rework; Vikram can, and packed lot inherits cycle 2.
    assert (
        client.post(
            f"/api/lots/{rw2['id']}/pack",
            json={"lot_code": "L-RW-C2-G", "quantity": 2},
        ).status_code
        == 403
    )
    assert client.post("/auth/logout").status_code == 200

    login(client, "Vikram", "3333")
    packed_rw2 = client.post(
        f"/api/lots/{rw2['id']}/pack",
        json={"lot_code": "L-RW-C2-G", "quantity": 2},
    )
    assert packed_rw2.status_code == 201
    packed_child = packed_rw2.json()["child"]
    assert packed_child["lot_type"] == "GOOD_PACKED"
    assert packed_child["rework_cycle"] == 2
    assert packed_child["packed_good_qty"] == 2

    # Verify multi-generation genealogy and full-family conservation.
    gen = client.get(f"/api/lots/{packed_child['id']}/genealogy").json()
    assert [a["lot_code"] for a in gen["ancestors"]] == [
        "L-RW-ROOT",
        "L-RW-C1",
        "L-RW-C2",
    ]
    assert gen["root"]["lot_code"] == "L-RW-ROOT"
    assert gen["parent"]["lot_code"] == "L-RW-C2"
    assert gen["family_total_qty"] == 10

    rw1_gen = client.get(f"/api/lots/{rw1['id']}/genealogy").json()
    assert [c["lot_code"] for c in rw1_gen["children"]] == ["L-RW-C2"]


def test_role_authorization_for_split_pack_release_and_genealogy(client):
    assert client.post("/api/lots/1/split-rework", json={"lot_code": "X", "quantity": 1}).status_code == 401
    assert client.post("/api/lots/1/pack", json={"lot_code": "X", "quantity": 1}).status_code == 401
    assert client.post("/api/lots/1/release", json={}).status_code == 401
    assert client.get("/api/lots/1/genealogy").status_code == 401

    login(client, "Deepa", "1111")
    lot = create_lot(client, lot_code="L-ROLE", part_number="PN-20901", total_qty=10)
    record_reading(client, lot["id"], measured_value="0.010", quantity=5)
    record_reading(client, lot["id"], measured_value="0.040", quantity=5)

    # Deepa can split rework, cannot pack or release.
    assert (
        client.post(
            f"/api/lots/{lot['id']}/pack",
            json={"lot_code": "L-ROLE-G", "quantity": 2},
        ).status_code
        == 403
    )
    assert client.post(f"/api/lots/{lot['id']}/release", json={}).status_code == 403
    assert (
        client.post(
            f"/api/lots/{lot['id']}/split-rework",
            json={"lot_code": "L-ROLE-RW-D", "quantity": 2},
        ).status_code
        == 201
    )
    assert client.post("/auth/logout").status_code == 200

    # Vikram cannot split rework or record external release, but can pack & view genealogy.
    login(client, "Vikram", "3333")
    assert (
        client.post(
            f"/api/lots/{lot['id']}/split-rework",
            json={"lot_code": "L-ROLE-RW-V", "quantity": 1},
        ).status_code
        == 403
    )
    pack = client.post(
        f"/api/lots/{lot['id']}/pack",
        json={"lot_code": "L-ROLE-G", "quantity": 3},
    )
    assert pack.status_code == 201
    packed_id = pack.json()["child"]["id"]
    assert client.post(f"/api/lots/{packed_id}/release", json={}).status_code == 403
    assert client.get(f"/api/lots/{packed_id}/genealogy").status_code == 200
    assert client.post("/auth/logout").status_code == 200

    # Sanjay can split rework, pack, view genealogy, and record external release.
    login(client, "Sanjay", "2222")
    assert (
        client.post(
            f"/api/lots/{lot['id']}/split-rework",
            json={"lot_code": "L-ROLE-RW-S", "quantity": 2},
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"/api/lots/{lot['id']}/pack",
            json={"lot_code": "L-ROLE-G2", "quantity": 2},
        ).status_code
        == 201
    )
    assert client.get(f"/api/lots/{packed_id}/genealogy").status_code == 200
    assert client.post(f"/api/lots/{packed_id}/release", json={}).status_code == 200


def test_duplicate_invalid_and_blocked_transfers_and_releases(client, db_path):
    login(client, "Deepa", "1111")
    lot = create_lot(client, lot_code="L-EDGE", part_number="PN-20417", total_qty=10)
    record_reading(client, lot["id"], measured_value="25.000", quantity=4)
    record_reading(client, lot["id"], measured_value="24.970", quantity=3)

    # Missing lot -> 404; invalid payloads -> 422.
    assert (
        client.post(
            "/api/lots/999999/split-rework",
            json={"lot_code": "L-MISS", "quantity": 1},
        ).status_code
        == 404
    )
    assert client.get("/api/lots/999999/genealogy").status_code == 404
    assert (
        client.post(
            f"/api/lots/{lot['id']}/split-rework",
            json={"lot_code": "L-ZERO", "quantity": 0},
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/api/lots/{lot['id']}/split-rework",
            json={"lot_code": "   ", "quantity": 1},
        ).status_code
        == 422
    )

    # Split 3 rework, then repeat -> 409 (insufficient rework_qty) & duplicate code -> 409.
    assert (
        client.post(
            f"/api/lots/{lot['id']}/split-rework",
            json={"lot_code": "L-EDGE-RW", "quantity": 3},
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"/api/lots/{lot['id']}/split-rework",
            json={"lot_code": "L-EDGE-RW2", "quantity": 1},
        ).status_code
        == 409
    )

    assert client.post("/auth/logout").status_code == 200
    login(client, "Sanjay", "2222")

    # Duplicate lot_code rejected (409); over-packing rejected (409).
    assert (
        client.post(
            f"/api/lots/{lot['id']}/pack",
            json={"lot_code": "L-EDGE-RW", "quantity": 2},
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"/api/lots/{lot['id']}/pack",
            json={"lot_code": "L-EDGE-G1", "quantity": 5},
        ).status_code
        == 409
    )

    packed = client.post(
        f"/api/lots/{lot['id']}/pack",
        json={"lot_code": "L-EDGE-G1", "quantity": 4},
    )
    assert packed.status_code == 201
    packed_id = packed.json()["child"]["id"]

    # Cannot release non-GOOD_PACKED lot, and cannot over-release or double-release.
    assert client.post(f"/api/lots/{lot['id']}/release", json={}).status_code == 409
    assert (
        client.post(f"/api/lots/{packed_id}/release", json={"quantity": 5}).status_code
        == 409
    )
    assert client.post(f"/api/lots/{packed_id}/release", json={}).status_code == 200
    assert client.post(f"/api/lots/{packed_id}/release", json={}).status_code == 409

    # Held or quarantined lots cannot split, pack, or release.
    assert client.post("/auth/logout").status_code == 200
    login(client, "Deepa", "1111")
    held_lot = create_lot(client, lot_code="L-HELD", part_number="PN-20417", total_qty=5)
    record_reading(client, held_lot["id"], measured_value="25.000", quantity=2)
    record_reading(client, held_lot["id"], measured_value="24.970", quantity=1)
    record_reading(client, held_lot["id"], measured_value="250.04", quantity=1)

    assert (
        client.post(
            f"/api/lots/{held_lot['id']}/split-rework",
            json={"lot_code": "L-HELD-RW", "quantity": 1},
        ).status_code
        == 409
    )

    quar_lot = create_lot(client, lot_code="L-QUAR", part_number="PN-20417", total_qty=5)
    record_reading(client, quar_lot["id"], measured_value="25.000", quantity=2)
    record_reading(client, quar_lot["id"], measured_value="24.970", quantity=1)
    record_reading(client, quar_lot["id"], measured_value="24.900", quantity=1)
    record_reading(client, quar_lot["id"], measured_value="24.900", quantity=1)

    assert (
        client.post(
            f"/api/lots/{quar_lot['id']}/split-rework",
            json={"lot_code": "L-QUAR-RW", "quantity": 1},
        ).status_code
        == 409
    )

    assert client.post("/auth/logout").status_code == 200
    login(client, "Sanjay", "2222")
    assert (
        client.post(
            f"/api/lots/{held_lot['id']}/pack",
            json={"lot_code": "L-HELD-G", "quantity": 1},
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"/api/lots/{quar_lot['id']}/pack",
            json={"lot_code": "L-QUAR-G", "quantity": 1},
        ).status_code
        == 409
    )

    # Directly mark a GOOD_PACKED lot QUARANTINED and verify release is blocked (409).
    p2 = create_lot(client, lot_code="L-PACK-QUAR-SRC", part_number="PN-20901", total_qty=3)
    assert client.post("/auth/logout").status_code == 200
    login(client, "Deepa", "1111")
    record_reading(client, p2["id"], measured_value="0.010", quantity=3)
    assert client.post("/auth/logout").status_code == 200
    login(client, "Sanjay", "2222")
    g_quar = client.post(
        f"/api/lots/{p2['id']}/pack",
        json={"lot_code": "L-PACK-QUAR", "quantity": 3},
    ).json()["child"]

    connection = sqlite3.connect(db_path)
    try:
        connection.execute(
            "UPDATE lots SET quality_status = 'QUARANTINED' WHERE id = ?",
            (g_quar["id"],),
        )
        connection.commit()
    finally:
        connection.close()

    assert client.post(f"/api/lots/{g_quar['id']}/release", json={}).status_code == 409
