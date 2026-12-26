"""Microsoft Entra ID (OIDC v2.0 + PKCE S256) SSO service for GeoTwin 3D /admin."""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import secrets
import time
from threading import Lock
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt

from app.core.config import Settings, get_settings
from app.services.cache_service import CacheService

logger = logging.getLogger(__name__)

_DISCOVERY_TTL_SECONDS = 3600
_REQUIRED_DISCOVERY_FIELDS = (
    "issuer",
    "authorization_endpoint",
    "token_endpoint",
    "jwks_uri",
)
_STATE_KEY_PREFIX = "auth:sso:ms:state:"
_HANDOFF_KEY_PREFIX = "auth:sso:ms:handoff:"
_DISCOVERY_KEY_PREFIX = "auth:sso:microsoft:discovery:"


class SSOError(RuntimeError):
    """Base error for SSO authentication failures."""


class SSOConfigError(SSOError):
    """Raised when Microsoft SSO is disabled or missing required configuration."""


class SSOAuthError(SSOError):
    """Raised when OIDC state, token exchange, ID token, or handoff code validation fails."""


class SSOAccessDeniedError(SSOError):
    """Raised when an authenticated Microsoft identity is not authorized for /admin."""


class _EphemeralStore:
    """Single-use TTL store backed by Redis with thread-safe in-memory fallback."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._memory: dict[str, tuple[float, dict[str, Any]]] = {}

    def _prune_expired_locked(self, now: float) -> None:
        expired = [k for k, (exp, _) in self._memory.items() if now >= exp]
        for k in expired:
            del self._memory[k]

    def set(self, cache: CacheService, key: str, value: dict[str, Any], ttl_seconds: int) -> None:
        if cache.set_json(key, value, ttl_seconds=ttl_seconds):
            return
        with self._lock:
            now = time.monotonic()
            self._prune_expired_locked(now)
            self._memory[key] = (now + max(1, ttl_seconds), dict(value))

    def pop(self, cache: CacheService, key: str) -> dict[str, Any] | None:
        redis_val = cache.pop_json(key)
        if isinstance(redis_val, dict):
            return redis_val
        with self._lock:
            now = time.monotonic()
            self._prune_expired_locked(now)
            entry = self._memory.pop(key, None)
            if entry is None:
                return None
            exp, value = entry
            if now >= exp:
                return None
            return value

    def clear(self) -> None:
        with self._lock:
            self._memory.clear()


_ephemeral_store = _EphemeralStore()
_cache_lock = Lock()
_cache_instances: dict[str, CacheService] = {}
_discovery_memory: dict[str, tuple[float, dict[str, Any]]] = {}
_jwks_clients: dict[str, jwt.PyJWKClient] = {}


def _get_cache_service(settings: Settings) -> CacheService:
    with _cache_lock:
        cache = _cache_instances.get(settings.redis_url)
        if cache is None:
            cache = CacheService(settings)
            _cache_instances[settings.redis_url] = cache
        return cache


def clear_sso_caches() -> None:
    """Clear in-memory SSO state, discovery metadata, and JWKS client caches (for tests)."""
    _ephemeral_store.clear()
    with _cache_lock:
        _cache_instances.clear()
        _discovery_memory.clear()
        _jwks_clients.clear()


def _b64url_no_pad(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _compute_pkce_challenge(code_verifier: str) -> str:
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    return _b64url_no_pad(digest)


def _ensure_configured(settings: Settings) -> None:
    if not settings.microsoft_sso_is_configured:
        raise SSOConfigError("Microsoft SSO is not configured")


def get_microsoft_oidc_metadata(settings: Settings) -> dict[str, Any]:
    """Fetch and cache Microsoft Entra ID v2.0 OIDC discovery metadata."""
    tenant = settings.microsoft_tenant_id.strip()
    cache_key = f"{_DISCOVERY_KEY_PREFIX}{tenant}"
    now = time.monotonic()

    with _cache_lock:
        mem_entry = _discovery_memory.get(tenant)
        if mem_entry is not None and now < mem_entry[0]:
            return mem_entry[1]

    cache = _get_cache_service(settings)
    cached = cache.get_json(cache_key)
    if isinstance(cached, dict) and all(cached.get(field) for field in _REQUIRED_DISCOVERY_FIELDS):
        with _cache_lock:
            _discovery_memory[tenant] = (now + _DISCOVERY_TTL_SECONDS, cached)
        return cached

    try:
        with httpx.Client(timeout=settings.provider_timeout_seconds) as client:
            resp = client.get(settings.microsoft_discovery_url)
            resp.raise_for_status()
            metadata = resp.json()
    except Exception as exc:
        raise SSOAuthError("Failed to fetch Microsoft OIDC discovery metadata") from exc

    if not isinstance(metadata, dict) or not all(
        isinstance(metadata.get(field), str) and metadata.get(field)
        for field in _REQUIRED_DISCOVERY_FIELDS
    ):
        raise SSOAuthError("Microsoft OIDC discovery metadata is incomplete")

    cache.set_json(cache_key, metadata, ttl_seconds=_DISCOVERY_TTL_SECONDS)
    with _cache_lock:
        _discovery_memory[tenant] = (now + _DISCOVERY_TTL_SECONDS, metadata)
    return metadata


def _get_jwks_client(jwks_uri: str) -> jwt.PyJWKClient:
    with _cache_lock:
        client = _jwks_clients.get(jwks_uri)
        if client is None:
            client = jwt.PyJWKClient(jwks_uri)
            _jwks_clients[jwks_uri] = client
        return client


def build_microsoft_authorization_url() -> str:
    """Create PKCE/state/nonce transaction and return the Microsoft Entra ID authorize URL."""
    settings = get_settings()
    _ensure_configured(settings)

    metadata = get_microsoft_oidc_metadata(settings)
    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    code_verifier = secrets.token_urlsafe(64)
    code_challenge = _compute_pkce_challenge(code_verifier)

    cache = _get_cache_service(settings)
    _ephemeral_store.set(
        cache,
        f"{_STATE_KEY_PREFIX}{state}",
        {"code_verifier": code_verifier, "nonce": nonce},
        ttl_seconds=settings.sso_state_ttl_seconds,
    )

    params = {
        "client_id": settings.microsoft_client_id,
        "response_type": "code",
        "redirect_uri": settings.microsoft_redirect_uri,
        "response_mode": "query",
        "scope": settings.microsoft_sso_scopes,
        "state": state,
        "nonce": nonce,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    return f"{metadata['authorization_endpoint']}?{urlencode(params)}"


def _exchange_authorization_code(
    code: str,
    *,
    code_verifier: str,
    metadata: dict[str, Any],
    settings: Settings,
) -> dict[str, Any]:
    form = {
        "grant_type": "authorization_code",
        "client_id": settings.microsoft_client_id,
        "client_secret": settings.microsoft_client_secret,
        "code": code,
        "redirect_uri": settings.microsoft_redirect_uri,
        "code_verifier": code_verifier,
    }
    try:
        with httpx.Client(timeout=settings.provider_timeout_seconds) as client:
            resp = client.post(metadata["token_endpoint"], data=form)
    except Exception as exc:
        raise SSOAuthError("Failed to contact Microsoft token endpoint") from exc

    if resp.status_code != 200:
        logger.warning("Microsoft token exchange returned HTTP %s", resp.status_code)
        raise SSOAuthError("Microsoft token exchange failed")

    try:
        token_data = resp.json()
    except Exception as exc:
        raise SSOAuthError("Invalid JSON from Microsoft token endpoint") from exc

    if not isinstance(token_data, dict) or not isinstance(token_data.get("id_token"), str):
        raise SSOAuthError("Microsoft token response did not include an id_token")

    return token_data


def _verify_id_token(
    id_token: str,
    *,
    metadata: dict[str, Any],
    settings: Settings,
    expected_nonce: str,
) -> dict[str, Any]:
    jwks_client = _get_jwks_client(metadata["jwks_uri"])
    try:
        signing_key = jwks_client.get_signing_key_from_jwt(id_token)
        claims = jwt.decode(
            id_token,
            signing_key.key,
            algorithms=["RS256"],
            audience=settings.microsoft_client_id,
            options={
                "verify_iss": False,
                "require": ["exp", "iat", "iss", "aud", "sub"],
            },
        )
    except jwt.PyJWTError as exc:
        raise SSOAuthError("Invalid Microsoft ID token") from exc

    tid = str(claims.get("tid") or "").strip()
    if not tid:
        raise SSOAuthError("Missing tenant id (tid) in ID token")

    if settings.microsoft_is_pinned_tenant and tid.lower() != settings.microsoft_tenant_id.strip().lower():
        raise SSOAuthError("ID token tenant mismatch")

    expected_iss = f"https://login.microsoftonline.com/{tid}/v2.0"
    actual_iss = str(claims.get("iss") or "")
    if actual_iss != expected_iss:
        raise SSOAuthError("ID token issuer mismatch")

    discovery_iss = str(metadata.get("issuer") or "")
    if "{tenantid}" not in discovery_iss and discovery_iss and actual_iss != discovery_iss:
        raise SSOAuthError("ID token issuer does not match discovery metadata")

    token_nonce = claims.get("nonce")
    if not isinstance(token_nonce, str) or not token_nonce or not hmac.compare_digest(
        token_nonce, expected_nonce
    ):
        raise SSOAuthError("ID token nonce mismatch")

    return claims


def _fetch_userinfo_email(
    access_token: str,
    *,
    metadata: dict[str, Any],
    settings: Settings,
) -> tuple[str | None, Any]:
    userinfo_endpoint = metadata.get("userinfo_endpoint")
    if not isinstance(userinfo_endpoint, str) or not userinfo_endpoint:
        return None, None
    try:
        with httpx.Client(timeout=settings.provider_timeout_seconds) as client:
            resp = client.get(
                userinfo_endpoint,
                headers={"Authorization": f"Bearer {access_token}"},
            )
            if resp.status_code != 200:
                return None, None
            info = resp.json()
    except Exception:
        return None, None

    if not isinstance(info, dict):
        return None, None
    return info.get("email") or info.get("preferred_username"), info.get("email_verified")


def _extract_and_authorize_user(
    claims: dict[str, Any],
    *,
    access_token: str | None,
    metadata: dict[str, Any],
    settings: Settings,
) -> dict[str, Any]:
    if claims.get("email_verified") is False or claims.get("xms_edov") in (0, False, "0"):
        raise SSOAccessDeniedError("Microsoft account email is not verified")

    raw_email = claims.get("email") or claims.get("preferred_username")
    if not raw_email and access_token:
        fetched_email, fetched_verified = _fetch_userinfo_email(
            access_token,
            metadata=metadata,
            settings=settings,
        )
        if fetched_verified is False:
            raise SSOAccessDeniedError("Microsoft account email is not verified")
        raw_email = fetched_email

    email = str(raw_email or "").strip().lower()
    if "@" not in email:
        raise SSOAccessDeniedError("No email address found on Microsoft account")

    domain = email.rsplit("@", 1)[1]
    allowed_emails = settings.microsoft_allowed_email_set
    allowed_domains = settings.microsoft_allowed_domain_set

    authorized = (
        email in allowed_emails
        or domain in allowed_domains
        or (settings.microsoft_sso_allow_all_tenant_users and settings.microsoft_is_pinned_tenant)
    )
    if not authorized:
        raise SSOAccessDeniedError("Account is not authorized for GeoTwin Admin")

    display_name = str(claims.get("name") or email).strip() or email
    return {
        "username": display_name,
        "email": email,
        "role": "admin",
        "auth_provider": "microsoft",
    }


def handle_microsoft_callback(code: str, state: str) -> str:
    """Validate callback, authorize Microsoft identity, and return a single-use handoff code."""
    settings = get_settings()
    _ensure_configured(settings)

    if not code or not state:
        raise SSOAuthError("Missing SSO authorization code or state")

    cache = _get_cache_service(settings)
    txn = _ephemeral_store.pop(cache, f"{_STATE_KEY_PREFIX}{state}")
    if not isinstance(txn, dict):
        raise SSOAuthError("Invalid or expired SSO state")

    code_verifier = txn.get("code_verifier")
    expected_nonce = txn.get("nonce")
    if not isinstance(code_verifier, str) or not isinstance(expected_nonce, str):
        raise SSOAuthError("Corrupted SSO state payload")

    metadata = get_microsoft_oidc_metadata(settings)
    token_data = _exchange_authorization_code(
        code,
        code_verifier=code_verifier,
        metadata=metadata,
        settings=settings,
    )
    claims = _verify_id_token(
        token_data["id_token"],
        metadata=metadata,
        settings=settings,
        expected_nonce=expected_nonce,
    )
    access_token = token_data.get("access_token")
    user_payload = _extract_and_authorize_user(
        claims,
        access_token=access_token if isinstance(access_token, str) else None,
        metadata=metadata,
        settings=settings,
    )

    handoff_code = secrets.token_urlsafe(32)
    _ephemeral_store.set(
        cache,
        f"{_HANDOFF_KEY_PREFIX}{handoff_code}",
        user_payload,
        ttl_seconds=settings.sso_handoff_ttl_seconds,
    )
    return handoff_code


def exchange_handoff_code(code: str) -> dict[str, Any]:
    """Atomically consume a single-use SSO handoff code and return verified user claims."""
    settings = get_settings()
    normalized = code.strip()
    if not normalized:
        raise SSOAuthError("Invalid or expired SSO handoff code")

    cache = _get_cache_service(settings)
    user_payload = _ephemeral_store.pop(cache, f"{_HANDOFF_KEY_PREFIX}{normalized}")
    if not isinstance(user_payload, dict) or not user_payload.get("username"):
        raise SSOAuthError("Invalid or expired SSO handoff code")
    return user_payload
