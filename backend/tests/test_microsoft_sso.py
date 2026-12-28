"""Unit and API tests for Microsoft Entra ID (OIDC v2.0 + PKCE) SSO."""

from __future__ import annotations

import time
from typing import Any
from urllib.parse import parse_qs, urlparse

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.services.microsoft_sso_service import clear_sso_caches

_TEST_TENANT_ID = "11111111-2222-3333-4444-555555555555"
_OTHER_TENANT_ID = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
_TEST_CLIENT_ID = "ms-client-id-123"
_TEST_CLIENT_SECRET = "ms-client-secret-xyz"
_TEST_REDIRECT_URI = "http://localhost:8000/api/v1/auth/sso/microsoft/callback"
_TEST_FRONTEND_URL = "http://localhost:5173"


class _FakeResponse:
    def __init__(self, status_code: int, payload: dict[str, Any]) -> None:
        self.status_code = status_code
        self._payload = payload

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self) -> dict[str, Any]:
        return self._payload


class _FakeSigningKey:
    def __init__(self, key: Any) -> None:
        self.key = key


@pytest.fixture()
def rsa_keys() -> tuple[Any, Any]:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return private_key, private_key.public_key()


@pytest.fixture(autouse=True)
def reset_sso_env(monkeypatch: pytest.MonkeyPatch):
    clear_sso_caches()
    get_settings.cache_clear()
    yield
    clear_sso_caches()
    get_settings.cache_clear()


def _configure_ms_sso(
    monkeypatch: pytest.MonkeyPatch,
    *,
    enabled: bool = True,
    tenant_id: str = _TEST_TENANT_ID,
    allowed_emails: str = "admin@contoso.com",
    allowed_domains: str = "",
    allow_all_tenant_users: bool = False,
) -> None:
    monkeypatch.setenv("MICROSOFT_SSO_ENABLED", "true" if enabled else "false")
    monkeypatch.setenv("MICROSOFT_TENANT_ID", tenant_id)
    monkeypatch.setenv("MICROSOFT_CLIENT_ID", _TEST_CLIENT_ID)
    monkeypatch.setenv("MICROSOFT_CLIENT_SECRET", _TEST_CLIENT_SECRET)
    monkeypatch.setenv("MICROSOFT_REDIRECT_URI", _TEST_REDIRECT_URI)
    monkeypatch.setenv("MICROSOFT_SSO_ALLOWED_EMAILS", allowed_emails)
    monkeypatch.setenv("MICROSOFT_SSO_ALLOWED_DOMAINS", allowed_domains)
    monkeypatch.setenv(
        "MICROSOFT_SSO_ALLOW_ALL_TENANT_USERS",
        "true" if allow_all_tenant_users else "false",
    )
    monkeypatch.setenv("FRONTEND_BASE_URL", _TEST_FRONTEND_URL)
    get_settings.cache_clear()


def _mock_oidc_network(
    monkeypatch: pytest.MonkeyPatch,
    *,
    public_key: Any,
    discovery_issuer: str,
    id_token_factory: Any,
    access_token: str = "ms-access-token",
    userinfo_payload: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    token_requests: list[dict[str, Any]] = []

    discovery_doc = {
        "issuer": discovery_issuer,
        "authorization_endpoint": "https://login.microsoftonline.com/test/oauth2/v2.0/authorize",
        "token_endpoint": "https://login.microsoftonline.com/test/oauth2/v2.0/token",
        "jwks_uri": "https://login.microsoftonline.com/test/discovery/v2.0/keys",
        "userinfo_endpoint": "https://graph.microsoft.com/oidc/userinfo",
    }

    class _FakeHttpClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def __enter__(self) -> "_FakeHttpClient":
            return self

        def __exit__(self, *args: Any) -> None:
            pass

        def get(self, url: str, headers: dict[str, str] | None = None) -> _FakeResponse:
            if ".well-known/openid-configuration" in url:
                return _FakeResponse(200, discovery_doc)
            if "userinfo" in url and userinfo_payload is not None:
                return _FakeResponse(200, userinfo_payload)
            return _FakeResponse(404, {"error": "not_found"})

        def post(self, url: str, data: dict[str, Any] | None = None) -> _FakeResponse:
            token_requests.append({"url": url, "data": dict(data or {})})
            return _FakeResponse(
                200,
                {
                    "id_token": id_token_factory(data or {}),
                    "access_token": access_token,
                },
            )

    class _FakePyJWKClient:
        def __init__(self, uri: str) -> None:
            self.uri = uri

        def get_signing_key_from_jwt(self, token: str) -> _FakeSigningKey:
            return _FakeSigningKey(public_key)

    monkeypatch.setattr("app.services.microsoft_sso_service.httpx.Client", _FakeHttpClient)
    monkeypatch.setattr("app.services.microsoft_sso_service.jwt.PyJWKClient", _FakePyJWKClient)
    return token_requests


def _sign_id_token(
    private_key: Any,
    *,
    nonce: str,
    tid: str = _TEST_TENANT_ID,
    iss: str | None = None,
    aud: str = _TEST_CLIENT_ID,
    email: str | None = "admin@contoso.com",
    preferred_username: str | None = None,
    name: str = "Ada Lovelace",
    extra_claims: dict[str, Any] | None = None,
) -> str:
    now = int(time.time())
    claims: dict[str, Any] = {
        "sub": "ms-user-subject-1",
        "tid": tid,
        "iss": iss or f"https://login.microsoftonline.com/{tid}/v2.0",
        "aud": aud,
        "iat": now,
        "exp": now + 600,
        "nonce": nonce,
        "name": name,
    }
    if email is not None:
        claims["email"] = email
    if preferred_username is not None:
        claims["preferred_username"] = preferred_username
    if extra_claims:
        claims.update(extra_claims)
    return jwt.encode(claims, private_key, algorithm="RS256", headers={"kid": "test-kid"})


def _start_login(client: TestClient) -> dict[str, list[str]]:
    res = client.get("/api/v1/auth/sso/microsoft/login", follow_redirects=False)
    assert res.status_code == 302
    parsed = urlparse(res.headers["location"])
    return parse_qs(parsed.query)


def test_providers_endpoint_disabled_and_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    client = TestClient(app)

    _configure_ms_sso(monkeypatch, enabled=False)
    res_off = client.get("/api/v1/auth/providers")
    assert res_off.status_code == 200
    assert res_off.json() == {
        "password_enabled": True,
        "microsoft_sso_enabled": False,
        "microsoft_login_url": None,
    }

    disabled_login = client.get("/api/v1/auth/sso/microsoft/login", follow_redirects=False)
    assert disabled_login.status_code == 404

    _configure_ms_sso(monkeypatch, enabled=True)
    res_on = client.get("/api/v1/auth/providers")
    assert res_on.status_code == 200
    assert res_on.json() == {
        "password_enabled": True,
        "microsoft_sso_enabled": True,
        "microsoft_login_url": "/api/v1/auth/sso/microsoft/login",
    }


def test_microsoft_login_redirect_includes_pkce_state_and_nonce(
    monkeypatch: pytest.MonkeyPatch,
    rsa_keys: tuple[Any, Any],
) -> None:
    _, pub = rsa_keys
    _configure_ms_sso(monkeypatch, enabled=True)
    _mock_oidc_network(
        monkeypatch,
        public_key=pub,
        discovery_issuer=f"https://login.microsoftonline.com/{_TEST_TENANT_ID}/v2.0",
        id_token_factory=lambda _: "",
    )

    client = TestClient(app)
    qs = _start_login(client)
    assert qs["client_id"] == [_TEST_CLIENT_ID]
    assert qs["response_type"] == ["code"]
    assert qs["redirect_uri"] == [_TEST_REDIRECT_URI]
    assert qs["code_challenge_method"] == ["S256"]
    assert qs["code_challenge"][0]
    assert qs["state"][0]
    assert qs["nonce"][0]


def test_full_microsoft_sso_roundtrip_pinned_tenant_and_replay_protection(
    monkeypatch: pytest.MonkeyPatch,
    rsa_keys: tuple[Any, Any],
) -> None:
    priv, pub = rsa_keys
    _configure_ms_sso(
        monkeypatch,
        enabled=True,
        tenant_id=_TEST_TENANT_ID,
        allowed_emails="admin@contoso.com",
    )

    captured_nonce: dict[str, str] = {}
    token_reqs = _mock_oidc_network(
        monkeypatch,
        public_key=pub,
        discovery_issuer=f"https://login.microsoftonline.com/{_TEST_TENANT_ID}/v2.0",
        id_token_factory=lambda _: _sign_id_token(priv, nonce=captured_nonce["value"]),
    )

    client = TestClient(app)
    qs = _start_login(client)
    state = qs["state"][0]
    captured_nonce["value"] = qs["nonce"][0]

    cb = client.get(
        f"/api/v1/auth/sso/microsoft/callback?code=auth-code-1&state={state}",
        follow_redirects=False,
    )
    assert cb.status_code == 302
    assert token_reqs[0]["data"]["code_verifier"]
    cb_url = urlparse(cb.headers["location"])
    assert cb_url.path == "/admin/auth/callback"
    handoff_code = parse_qs(cb_url.query)["code"][0]

    # Replaying state must fail
    cb_replay = client.get(
        f"/api/v1/auth/sso/microsoft/callback?code=auth-code-1&state={state}",
        follow_redirects=False,
    )
    assert cb_replay.status_code == 302
    assert parse_qs(urlparse(cb_replay.headers["location"]).query)["error"] == ["sso_failed"]

    # Exchange one-time handoff code for GeoTwin Bearer token
    ex = client.post("/api/v1/auth/sso/exchange", json={"code": handoff_code})
    assert ex.status_code == 200
    body = ex.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["email"] == "admin@contoso.com"
    assert body["user"]["auth_provider"] == "microsoft"

    # Replaying handoff code must fail
    ex_replay = client.post("/api/v1/auth/sso/exchange", json={"code": handoff_code})
    assert ex_replay.status_code == 401

    # /me accepts the issued SSO JWT
    me = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {body['access_token']}"},
    )
    assert me.status_code == 200
    assert me.json()["authenticated"] is True
    assert me.json()["email"] == "admin@contoso.com"
    assert me.json()["auth_provider"] == "microsoft"


def test_organizations_tenant_preferred_username_and_domain_allowlist(
    monkeypatch: pytest.MonkeyPatch,
    rsa_keys: tuple[Any, Any],
) -> None:
    priv, pub = rsa_keys
    _configure_ms_sso(
        monkeypatch,
        enabled=True,
        tenant_id="organizations",
        allowed_emails="",
        allowed_domains="@Contoso.com",
    )

    captured_nonce: dict[str, str] = {}
    _mock_oidc_network(
        monkeypatch,
        public_key=pub,
        discovery_issuer="https://login.microsoftonline.com/{tenantid}/v2.0",
        id_token_factory=lambda _: _sign_id_token(
            priv,
            nonce=captured_nonce["value"],
            tid=_OTHER_TENANT_ID,
            email=None,
            preferred_username="Engineer@Contoso.com",
        ),
    )

    client = TestClient(app)
    qs = _start_login(client)
    captured_nonce["value"] = qs["nonce"][0]

    cb = client.get(
        f"/api/v1/auth/sso/microsoft/callback?code=auth-code-2&state={qs['state'][0]}",
        follow_redirects=False,
    )
    handoff_code = parse_qs(urlparse(cb.headers["location"]).query)["code"][0]
    ex = client.post("/api/v1/auth/sso/exchange", json={"code": handoff_code})
    assert ex.status_code == 200
    assert ex.json()["user"]["email"] == "engineer@contoso.com"


@pytest.mark.parametrize(
    ("case_kwargs", "expected_error"),
    [
        ({"nonce_override": "wrong-nonce"}, "sso_failed"),
        ({"tid": _OTHER_TENANT_ID}, "sso_failed"),
        ({"wrong_key": True}, "sso_failed"),
        ({"extra_claims": {"xms_edov": 0}}, "access_denied"),
        ({"extra_claims": {"email_verified": False}}, "access_denied"),
        ({"email": "intruder@evil.com"}, "access_denied"),
    ],
)
def test_microsoft_sso_security_negatives(
    monkeypatch: pytest.MonkeyPatch,
    rsa_keys: tuple[Any, Any],
    case_kwargs: dict[str, Any],
    expected_error: str,
) -> None:
    priv, pub = rsa_keys
    other_priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    _configure_ms_sso(
        monkeypatch,
        enabled=True,
        tenant_id=_TEST_TENANT_ID,
        allowed_emails="admin@contoso.com",
    )

    captured_nonce: dict[str, str] = {}

    def make_token(_: dict[str, Any]) -> str:
        signer = other_priv if case_kwargs.get("wrong_key") else priv
        return _sign_id_token(
            signer,
            nonce=case_kwargs.get("nonce_override", captured_nonce["value"]),
            tid=case_kwargs.get("tid", _TEST_TENANT_ID),
            email=case_kwargs.get("email", "admin@contoso.com"),
            extra_claims=case_kwargs.get("extra_claims"),
        )

    _mock_oidc_network(
        monkeypatch,
        public_key=pub,
        discovery_issuer=f"https://login.microsoftonline.com/{_TEST_TENANT_ID}/v2.0",
        id_token_factory=make_token,
    )

    client = TestClient(app)
    qs = _start_login(client)
    captured_nonce["value"] = qs["nonce"][0]

    cb = client.get(
        f"/api/v1/auth/sso/microsoft/callback?code=auth-code-x&state={qs['state'][0]}",
        follow_redirects=False,
    )
    assert cb.status_code == 302
    assert parse_qs(urlparse(cb.headers["location"]).query)["error"] == [expected_error]


def test_empty_allowlist_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
    rsa_keys: tuple[Any, Any],
) -> None:
    priv, pub = rsa_keys
    _configure_ms_sso(
        monkeypatch,
        enabled=True,
        tenant_id=_TEST_TENANT_ID,
        allowed_emails="",
        allowed_domains="",
        allow_all_tenant_users=False,
    )
    captured_nonce: dict[str, str] = {}
    _mock_oidc_network(
        monkeypatch,
        public_key=pub,
        discovery_issuer=f"https://login.microsoftonline.com/{_TEST_TENANT_ID}/v2.0",
        id_token_factory=lambda _: _sign_id_token(priv, nonce=captured_nonce["value"]),
    )

    client = TestClient(app)
    qs = _start_login(client)
    captured_nonce["value"] = qs["nonce"][0]

    cb = client.get(
        f"/api/v1/auth/sso/microsoft/callback?code=auth-code-empty&state={qs['state'][0]}",
        follow_redirects=False,
    )
    assert cb.status_code == 302
    assert parse_qs(urlparse(cb.headers["location"]).query)["error"] == ["access_denied"]


def test_idp_access_denied_callback_redirects_cleanly(monkeypatch: pytest.MonkeyPatch) -> None:
    _configure_ms_sso(monkeypatch, enabled=True)
    client = TestClient(app)
    cb = client.get(
        "/api/v1/auth/sso/microsoft/callback?error=access_denied",
        follow_redirects=False,
    )
    assert cb.status_code == 302
    parsed = urlparse(cb.headers["location"])
    assert parsed.path == "/admin/auth/callback"
    assert parse_qs(parsed.query)["error"] == ["access_denied"]
