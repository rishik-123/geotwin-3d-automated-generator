"""Unit and API tests for GeoTwin 3D /admin authentication."""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.services.auth_service import AuthError, issue_token, verify_credentials, verify_token


def test_verify_credentials_accepts_configured_admin() -> None:
    settings = get_settings()
    assert verify_credentials(settings.admin_username, settings.admin_password) is True
    assert verify_credentials(settings.admin_username, "wrong-password") is False
    assert verify_credentials("not-admin", settings.admin_password) is False


def test_issue_and_verify_token_roundtrip() -> None:
    token, ttl = issue_token("admin")
    assert ttl >= 300
    payload = verify_token(token)
    assert payload["sub"] == "admin"
    assert payload["role"] == "admin"
    assert payload["exp"] > int(time.time())


def test_verify_token_rejects_tampered_or_malformed_tokens() -> None:
    token, _ = issue_token("admin")
    tampered = token[:-4] + "aaaa"
    with pytest.raises(AuthError):
        verify_token(tampered)
    with pytest.raises(AuthError):
        verify_token("not.a.valid-jwt-token")


def test_auth_login_me_and_logout_endpoints() -> None:
    settings = get_settings()
    client = TestClient(app)

    bad = client.post(
        "/api/v1/auth/login",
        json={"username": settings.admin_username, "password": "incorrect"},
    )
    assert bad.status_code == 401

    ok = client.post(
        "/api/v1/auth/login",
        json={"username": settings.admin_username, "password": settings.admin_password},
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["username"] == settings.admin_username

    me_no_auth = client.get("/api/v1/auth/me")
    assert me_no_auth.status_code == 401

    me_ok = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {body['access_token']}"},
    )
    assert me_ok.status_code == 200
    assert me_ok.json()["authenticated"] is True
    assert me_ok.json()["username"] == settings.admin_username

    logout_res = client.post("/api/v1/auth/logout")
    assert logout_res.status_code == 200
    assert logout_res.json() == {"ok": True}


def test_verify_token_rejects_expired_token(monkeypatch: pytest.MonkeyPatch) -> None:
    token, ttl = issue_token("admin")
    future = time.time() + ttl + 60
    monkeypatch.setattr("app.services.auth_service.time.time", lambda: future)
    with pytest.raises(AuthError, match="expired"):
        verify_token(token)


def test_login_trims_username_whitespace() -> None:
    settings = get_settings()
    client = TestClient(app)
    res = client.post(
        "/api/v1/auth/login",
        json={"username": f"  {settings.admin_username}  ", "password": settings.admin_password},
    )
    assert res.status_code == 200
    assert res.json()["user"]["username"] == settings.admin_username


def test_login_rejects_empty_fields_with_422() -> None:
    client = TestClient(app)
    res = client.post("/api/v1/auth/login", json={"username": "", "password": ""})
    assert res.status_code == 422


def test_me_rejects_non_bearer_authorization_header() -> None:
    client = TestClient(app)
    res = client.get("/api/v1/auth/me", headers={"Authorization": "Basic abcdef"})
    assert res.status_code == 401


def test_me_rejects_invalid_token_signature() -> None:
    client = TestClient(app)
    res = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer a.b.!!!"})
    assert res.status_code == 401
