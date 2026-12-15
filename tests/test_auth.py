"""Authentication, session, and backend role-authorization tests."""

from __future__ import annotations

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient

from app.auth import AuthenticatedUser, require_permission
from app.config import SESSION_COOKIE_NAME
from app.main import create_app


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("QUALITY_DESK_DB", str(tmp_path / "auth_test.db"))
    application = create_app()

    @application.get("/test/quality-head-only")
    def quality_head_only(
        user: AuthenticatedUser = Depends(require_permission("approve_containment_sort")),
    ) -> dict[str, str]:
        return {"allowed_for": user.name}

    @application.get("/test/release-only")
    def release_only(
        user: AuthenticatedUser = Depends(require_permission("record_external_release")),
    ) -> dict[str, str]:
        return {"allowed_for": user.name}

    return application


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        yield test_client


@pytest.mark.parametrize(
    ("name", "pin", "role"),
    [
        ("Deepa", "1111", "INSPECTOR"),
        ("Sanjay", "2222", "PRODUCTION_LEAD"),
        ("Vikram", "3333", "QUALITY_HEAD"),
    ],
)
def test_valid_login_sets_httponly_cookie_and_me(client, name, pin, role):
    response = client.post("/auth/login", json={"name": name, "pin": pin})
    assert response.status_code == 200
    body = response.json()
    assert body["name"] == name
    assert body["role"] == role
    assert isinstance(body["permissions"], list)
    assert "pin_hash" not in response.text
    assert "pbkdf2" not in response.text

    set_cookie = response.headers.get("set-cookie", "")
    assert f"{SESSION_COOKIE_NAME}=" in set_cookie
    assert "httponly" in set_cookie.lower()
    assert "samesite=lax" in set_cookie.lower()

    me = client.get("/auth/me")
    assert me.status_code == 200
    assert me.json()["name"] == name
    assert me.json()["role"] == role


def test_invalid_pin_and_unknown_user_are_rejected(client):
    bad_pin = client.post("/auth/login", json={"name": "Deepa", "pin": "9999"})
    assert bad_pin.status_code == 401
    assert bad_pin.json()["detail"] == "Invalid name or PIN"
    assert SESSION_COOKIE_NAME not in client.cookies
    assert client.get("/auth/me").status_code == 401

    unknown_user = client.post("/auth/login", json={"name": "Nobody", "pin": "1111"})
    assert unknown_user.status_code == 401
    assert unknown_user.json()["detail"] == "Invalid name or PIN"


def test_logout_revokes_server_side_session_and_clears_cookie(client):
    login = client.post("/auth/login", json={"name": "Deepa", "pin": "1111"})
    assert login.status_code == 200
    token = client.cookies.get(SESSION_COOKIE_NAME)
    assert token
    assert client.get("/auth/me").status_code == 200

    logout = client.post("/auth/logout")
    assert logout.status_code == 200
    assert logout.json() == {"status": "logged_out"}
    assert client.get("/auth/me").status_code == 401

    # Replaying the old cookie must fail because the server-side session was revoked.
    replay = client.get(
        "/auth/me",
        headers={"Cookie": f"{SESSION_COOKIE_NAME}={token}"},
    )
    assert replay.status_code == 401


def test_unauthorized_role_access_is_enforced_by_backend(client):
    assert client.get("/test/quality-head-only").status_code == 401

    # Deepa (Inspector) cannot approve containment sorts or record external release.
    assert client.post("/auth/login", json={"name": "Deepa", "pin": "1111"}).status_code == 200
    assert client.get("/test/quality-head-only").status_code == 403
    assert client.get("/test/release-only").status_code == 403
    assert client.post("/auth/logout").status_code == 200

    # Sanjay (Production Lead) can record release but cannot approve sorts.
    assert client.post("/auth/login", json={"name": "Sanjay", "pin": "2222"}).status_code == 200
    assert client.get("/test/release-only").status_code == 200
    assert client.get("/test/quality-head-only").status_code == 403
    assert client.post("/auth/logout").status_code == 200

    # Vikram (Quality Head) can approve sorts but cannot record external release.
    assert client.post("/auth/login", json={"name": "Vikram", "pin": "3333"}).status_code == 200
    assert client.get("/test/quality-head-only").status_code == 200
    assert client.get("/test/release-only").status_code == 403
