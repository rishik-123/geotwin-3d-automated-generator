"""Stateless HMAC-SHA256 authentication service for the GeoTwin 3D /admin console."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any

from app.core.config import get_settings


class AuthError(ValueError):
    """Raised when an authentication token is missing, malformed, or expired."""


def _b64url_encode(raw: bytes) -> str:
    """Encode bytes as unpadded URL-safe base64."""
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    """Decode unpadded URL-safe base64 string into raw bytes."""
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def verify_credentials(username: str, password: str) -> bool:
    """Verify admin username and password using constant-time comparison."""
    settings = get_settings()
    user_ok = hmac.compare_digest(username.strip(), settings.admin_username)
    pass_ok = hmac.compare_digest(password, settings.admin_password)
    return user_ok and pass_ok


def issue_token(
    username: str,
    *,
    role: str = "admin",
    email: str | None = None,
    auth_provider: str = "password",
) -> tuple[str, int]:
    """Issue a signed bearer token and return (token, ttl_seconds)."""
    settings = get_settings()
    now = int(time.time())
    ttl_seconds = max(300, settings.auth_token_ttl_hours * 3600)

    header = {"alg": "HS256", "typ": "JWT"}
    payload: dict[str, Any] = {
        "sub": username.strip(),
        "role": role,
        "auth_provider": auth_provider,
        "iat": now,
        "exp": now + ttl_seconds,
    }
    if email:
        payload["email"] = email

    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")

    sig = hmac.new(
        settings.auth_secret_key.encode("utf-8"),
        signing_input,
        hashlib.sha256,
    ).digest()
    token = f"{header_b64}.{payload_b64}.{_b64url_encode(sig)}"
    return token, ttl_seconds


def verify_token(token: str) -> dict[str, Any]:
    """Verify a signed bearer token and return its decoded payload."""
    if not token or token.count(".") != 2:
        raise AuthError("Malformed authentication token")

    header_b64, payload_b64, sig_b64 = token.split(".", 2)
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")

    settings = get_settings()
    expected_sig = hmac.new(
        settings.auth_secret_key.encode("utf-8"),
        signing_input,
        hashlib.sha256,
    ).digest()

    try:
        provided_sig = _b64url_decode(sig_b64)
    except Exception as exc:
        raise AuthError("Invalid token signature encoding") from exc

    if not hmac.compare_digest(provided_sig, expected_sig):
        raise AuthError("Invalid token signature")

    try:
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception as exc:
        raise AuthError("Invalid token payload") from exc

    exp = payload.get("exp")
    if not isinstance(exp, (int, float)) or int(time.time()) >= int(exp):
        raise AuthError("Authentication token has expired")

    return payload
