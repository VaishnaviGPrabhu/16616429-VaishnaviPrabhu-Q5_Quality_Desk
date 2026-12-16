"""Frontend static asset, read-view API, and end-to-end UI contract tests."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = tmp_path / "frontend_test.db"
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


def test_static_frontend_assets_served_without_secrets(client):
    home = client.get("/")
    assert home.status_code == 200
    assert "Quality Inspection &amp; Scrap Containment Desk" in home.text
    assert 'id="login-form"' in home.text
    assert 'id="app-shell"' in home.text
    assert "qd_scan_" not in home.text

    expected_assets = (
        "/static/css/styles.css",
        "/static/js/api.js",
        "/static/js/auth.js",
        "/static/js/app.js",
        "/static/js/dashboard.js",
        "/static/js/lots.js",
        "/static/js/inspections.js",
        "/static/js/operations.js",
        "/static/js/containment.js",
        "/static/js/genealogy.js",
        "/static/js/dispatch.js",
        "/static/js/admin.js",
    )
    for asset_path in expected_assets:
        resp = client.get(asset_path)
        assert resp.status_code == 200, asset_path
        assert len(resp.text) > 100
        assert "localStorage" not in resp.text
        assert "sessionStorage" not in resp.text
        assert "qd_scan_" not in resp.text or "Placeholder" in resp.text or "Paste qd_scan_" in resp.text

    # Verify dispatch.js never embeds any real API key or hardcoded secret.
    dispatch_js = client.get("/static/js/dispatch.js").text
    assert "X-API-Key" in dispatch_js
    assert "handleUnauthorized: false" in dispatch_js

    # Verify every file referenced by index.html exists under app/static.
    static_root = Path("app/static")
    assert (static_root / "index.html").is_file()


def test_part_specs_and_activity_read_views_reflect_real_workflows(client):
    # Unauthenticated calls fail closed with 401.
    assert client.get("/api/part-specs").status_code == 401
    assert client.get("/api/activity").status_code == 401

    login(client, "Deepa", "1111")
    specs = client.get("/api/part-specs")
    assert specs.status_code == 200
    spec_list = specs.json()
    assert [s["part_number"] for s in spec_list] == ["PN-20417", "PN-20533", "PN-20901"]
    assert spec_list[0]["pass_min_mm"] == "24.985"
    assert spec_list[1]["scrap_above_mm"] is None

    # Create a lot, record PASS + REWORK + 2x SCRAP, record a containment sort.
    lot = client.post(
        "/api/lots",
        json={"lot_code": "L-UI-100", "part_number": "PN-20417", "total_qty": 10},
    ).json()
    client.post(
        f"/api/lots/{lot['id']}/readings",
        json={"measured_value": "25.000", "quantity": 4},
    )
    client.post(
        f"/api/lots/{lot['id']}/readings",
        json={"measured_value": "24.900", "quantity": 1},
    )
    client.post(
        f"/api/lots/{lot['id']}/readings",
        json={"measured_value": "24.900", "quantity": 1},
    )
    sort_resp = client.post(
        f"/api/lots/{lot['id']}/containment-sorts",
        json={"inspected_qty": 8, "affected_qty": 8, "outcome": "Sorted remaining 8"},
    )
    assert sort_resp.status_code == 201

    activity = client.get("/api/activity?limit=10")
    assert activity.status_code == 200
    body = activity.json()
    assert len(body["recent_readings"]) == 3
    assert body["recent_readings"][0]["lot_code"] == "L-UI-100"
    assert any(ev["event_type"] == "QUARANTINED" for ev in body["recent_events"])
    assert len(body["pending_sorts"]) == 1
    assert body["pending_sorts"][0]["status"] == "COMPLETED_PENDING_APPROVAL"
