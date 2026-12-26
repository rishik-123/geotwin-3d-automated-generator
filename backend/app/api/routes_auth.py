"""Authentication API routes for the GeoTwin 3D /admin console."""

from __future__ import annotations

import logging
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Header, HTTPException, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.services.auth_service import AuthError, issue_token, verify_credentials, verify_token
from app.services.microsoft_sso_service import (
    SSOAccessDeniedError,
    SSOAuthError,
    SSOConfigError,
    build_microsoft_authorization_url,
    exchange_handoff_code,
    handle_microsoft_callback,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


class LoginRequest(BaseModel):
    """Admin login payload."""

    username: str = Field(..., min_length=1, max_length=120)
    password: str = Field(..., min_length=1, max_length=256)


class AuthUser(BaseModel):
    """Authenticated admin user summary."""

    username: str
    role: str = "admin"
    email: str | None = None
    auth_provider: str = "password"


class LoginResponse(BaseModel):
    """Bearer token response returned after successful admin login."""

    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: AuthUser


class SessionStatusResponse(BaseModel):
    """Current authenticated session response."""

    authenticated: bool
    username: str
    role: str
    email: str | None = None
    auth_provider: str = "password"


class AuthProvidersResponse(BaseModel):
    """Public authentication provider metadata for the /admin login screen."""

    password_enabled: bool = True
    microsoft_sso_enabled: bool = False
    microsoft_login_url: str | None = None


class SSOExchangeRequest(BaseModel):
    """Single-use SSO handoff code exchange payload."""

    code: str = Field(..., min_length=16, max_length=256)


def _frontend_callback_redirect(query: dict[str, str]) -> RedirectResponse:
    settings = get_settings()
    base = settings.frontend_base_url.rstrip("/")
    return RedirectResponse(
        url=f"{base}/admin/auth/callback?{urlencode(query)}",
        status_code=status.HTTP_302_FOUND,
    )


def require_admin(authorization: str | None = Header(default=None)) -> AuthUser:
    """FastAPI dependency that validates a Bearer admin token."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = authorization.split(" ", 1)[1].strip()
    try:
        payload = verify_token(token)
    except AuthError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    email_val = payload.get("email")
    return AuthUser(
        username=str(payload.get("sub", "admin")),
        role=str(payload.get("role", "admin")),
        email=str(email_val) if email_val else None,
        auth_provider=str(payload.get("auth_provider", "password")),
    )


@router.get("/providers", response_model=AuthProvidersResponse)
def get_auth_providers() -> AuthProvidersResponse:
    """Return enabled authentication methods without exposing sensitive SSO settings."""
    settings = get_settings()
    enabled = settings.microsoft_sso_is_configured
    return AuthProvidersResponse(
        password_enabled=True,
        microsoft_sso_enabled=enabled,
        microsoft_login_url="/api/v1/auth/sso/microsoft/login" if enabled else None,
    )


@router.post("/login", response_model=LoginResponse)
def login(payload: LoginRequest) -> LoginResponse:
    """Validate admin credentials and return a signed bearer token."""
    if not verify_credentials(payload.username, payload.password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )
    token, expires_in = issue_token(payload.username)
    return LoginResponse(
        access_token=token,
        expires_in=expires_in,
        user=AuthUser(username=payload.username.strip(), role="admin", auth_provider="password"),
    )


@router.get("/sso/microsoft/login")
def microsoft_sso_login() -> RedirectResponse:
    """Start Microsoft Entra ID OIDC Authorization Code + PKCE sign-in."""
    settings = get_settings()
    if not settings.microsoft_sso_enabled:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Microsoft SSO is not enabled",
        )
    if not settings.microsoft_sso_is_configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Microsoft SSO is not configured",
        )
    try:
        auth_url = build_microsoft_authorization_url()
    except SSOConfigError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except SSOAuthError as exc:
        logger.warning("Failed to initiate Microsoft SSO login: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Unable to reach Microsoft authentication service",
        ) from exc
    return RedirectResponse(url=auth_url, status_code=status.HTTP_302_FOUND)


@router.get("/sso/microsoft/callback")
def microsoft_sso_callback(
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    """Validate Microsoft Entra ID callback and redirect to frontend with a one-time code."""
    if error:
        mapped = "access_denied" if error == "access_denied" else "sso_failed"
        return _frontend_callback_redirect({"error": mapped})
    if not code or not state:
        return _frontend_callback_redirect({"error": "sso_failed"})

    try:
        handoff_code = handle_microsoft_callback(code, state)
    except SSOAccessDeniedError:
        return _frontend_callback_redirect({"error": "access_denied"})
    except (SSOConfigError, SSOAuthError) as exc:
        logger.warning("Microsoft SSO callback failed: %s", exc)
        return _frontend_callback_redirect({"error": "sso_failed"})
    except Exception:
        logger.exception("Unexpected error during Microsoft SSO callback")
        return _frontend_callback_redirect({"error": "sso_failed"})

    return _frontend_callback_redirect({"code": handoff_code})


@router.post("/sso/exchange", response_model=LoginResponse)
def sso_exchange(payload: SSOExchangeRequest) -> LoginResponse:
    """Exchange a single-use SSO handoff code for a GeoTwin Bearer token."""
    try:
        user_info = exchange_handoff_code(payload.code)
    except SSOAuthError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc

    token, expires_in = issue_token(
        str(user_info["username"]),
        role=str(user_info.get("role", "admin")),
        email=str(user_info["email"]) if user_info.get("email") else None,
        auth_provider=str(user_info.get("auth_provider", "microsoft")),
    )
    return LoginResponse(
        access_token=token,
        expires_in=expires_in,
        user=AuthUser(
            username=str(user_info["username"]),
            role=str(user_info.get("role", "admin")),
            email=str(user_info["email"]) if user_info.get("email") else None,
            auth_provider=str(user_info.get("auth_provider", "microsoft")),
        ),
    )


@router.get("/me", response_model=SessionStatusResponse)
def get_me(user: AuthUser = Depends(require_admin)) -> SessionStatusResponse:
    """Verify the active admin bearer token and return user info."""
    return SessionStatusResponse(
        authenticated=True,
        username=user.username,
        role=user.role,
        email=user.email,
        auth_provider=user.auth_provider,
    )


@router.post("/logout")
def logout() -> dict[str, bool]:
    """Acknowledge client-side session sign-out."""
    return {"ok": True}
