"""Authentication API routes for the GeoTwin 3D /admin console."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, Field

from app.services.auth_service import AuthError, issue_token, verify_credentials, verify_token

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


class LoginRequest(BaseModel):
    """Admin login payload."""

    username: str = Field(..., min_length=1, max_length=120)
    password: str = Field(..., min_length=1, max_length=256)


class AuthUser(BaseModel):
    """Authenticated admin user summary."""

    username: str
    role: str = "admin"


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

    return AuthUser(
        username=str(payload.get("sub", "admin")),
        role=str(payload.get("role", "admin")),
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
        user=AuthUser(username=payload.username.strip(), role="admin"),
    )


@router.get("/me", response_model=SessionStatusResponse)
def get_me(user: AuthUser = Depends(require_admin)) -> SessionStatusResponse:
    """Verify the active admin bearer token and return user info."""
    return SessionStatusResponse(
        authenticated=True,
        username=user.username,
        role=user.role,
    )


@router.post("/logout")
def logout() -> dict[str, bool]:
    """Acknowledge client-side session sign-out."""
    return {"ok": True}
