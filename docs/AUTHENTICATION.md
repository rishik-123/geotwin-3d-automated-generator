# GeoTwin 3D — Access & `/admin` Authentication

## Route Separation

| Route | Purpose | Auth Required |
| --- | --- | --- |
| `/` (and all non-`/admin` routes) | Public Landing & Read-Only 3D Showcase | No |
| `/admin` | Full Admin Studio (Create Twin, Uploads, Logs, Quality, 3D Viewer) | Yes (Bearer JWT) |
| `/?view=fp&...` | Standalone First-Person 3D Walkthrough | Inherited from Studio |

## Backend Endpoints

- `GET /api/v1/auth/providers`: Returns enabled auth methods (`password_enabled`, `microsoft_sso_enabled`, `microsoft_login_url`) without exposing secrets or allowlists.
- `POST /api/v1/auth/login`: Validates `username` and `password` against configured admin credentials using constant-time `hmac.compare_digest` and issues an HMAC-SHA256 signed bearer token.
- `GET /api/v1/auth/sso/microsoft/login`: Starts Microsoft Entra ID OIDC v2.0 Authorization Code + PKCE (`S256`) flow and redirects `302` to Microsoft.
- `GET /api/v1/auth/sso/microsoft/callback`: Exchanges the authorization code + PKCE verifier, cryptographically verifies the ID token (`RS256` JWKS, `aud`, `exp`, `tid`/`iss`, `nonce`), enforces fail-closed email verification and allowlist rules, and redirects `302` to `${FRONTEND_BASE_URL}/admin/auth/callback?code=<one-time-handoff-code>`.
- `POST /api/v1/auth/sso/exchange`: Atomically consumes the single-use 60-second handoff code and returns the standard GeoTwin HS256 bearer token (`auth_provider: "microsoft"`).
- `GET /api/v1/auth/me`: Validates `Authorization: Bearer <token>` and returns `{ authenticated, username, role, email, auth_provider }`.
- `POST /api/v1/auth/logout`: Acknowledges client sign-out.

## Environment Variables

Set these in `.env` (or Coolify Environment Variables):

```dotenv
# Existing Password Login (remains enabled alongside SSO)
ADMIN_USERNAME=admin
ADMIN_PASSWORD=replace-with-strong-password
AUTH_SECRET_KEY=replace-with-64-char-random-secret
AUTH_TOKEN_TTL_HOURS=24

# Microsoft Entra ID (OIDC v2.0) SSO (optional)
MICROSOFT_SSO_ENABLED=true
MICROSOFT_TENANT_ID=<your-tenant-guid>
MICROSOFT_CLIENT_ID=<your-application-client-id>
MICROSOFT_CLIENT_SECRET=<your-client-secret-value>
MICROSOFT_REDIRECT_URI=http://localhost:8000/api/v1/auth/sso/microsoft/callback
MICROSOFT_SSO_ALLOWED_EMAILS=admin@example.com
MICROSOFT_SSO_ALLOWED_DOMAINS=
MICROSOFT_SSO_ALLOW_ALL_TENANT_USERS=false
FRONTEND_BASE_URL=http://localhost:5173
```

## Microsoft Entra ID App Registration

1. In Azure Portal → **Microsoft Entra ID** → **App registrations** → **New registration**.
2. Choose **Single tenant** (recommended; set `MICROSOFT_TENANT_ID` to your Directory (tenant) ID) or **Multitenant** (`MICROSOFT_TENANT_ID=organizations`).
3. Add a **Web** Redirect URI pointing to your backend callback:
   - Local dev: `http://localhost:8000/api/v1/auth/sso/microsoft/callback`
   - Production: `https://<api-domain>/api/v1/auth/sso/microsoft/callback`
4. Under **Certificates & secrets**, create a Client secret and set its **Value** as `MICROSOFT_CLIENT_SECRET`.
5. Copy the **Application (client) ID** into `MICROSOFT_CLIENT_ID`.
6. Under **Token configuration**, ensure `email` (optional claim) or standard `openid profile email` scopes are enabled.
7. Configure fail-closed access control:
   - Set `MICROSOFT_SSO_ALLOWED_EMAILS` (comma-separated exact emails) and/or `MICROSOFT_SSO_ALLOWED_DOMAINS` (comma-separated domains, e.g. `company.com`).
   - Unverified emails (`email_verified: false` or `xms_edov: 0`) are always rejected.
   - `MICROSOFT_SSO_ALLOW_ALL_TENANT_USERS=true` is only honored when `MICROSOFT_TENANT_ID` is pinned to a specific tenant GUID (ignored for `common`/`organizations`/`consumers`).
   - Leaving both allowlists empty with `MICROSOFT_SSO_ALLOW_ALL_TENANT_USERS=false` denies all SSO logins.

## Coolify, Redis & Nginx Notes

- The production `frontend` container uses `nginx` with `try_files $uri $uri/ /index.html;`, so direct navigation or page refresh on `/admin` and `/admin/auth/callback` resolves cleanly to the React app.
- Set `ADMIN_USERNAME`, `ADMIN_PASSWORD`, `AUTH_SECRET_KEY`, and any `MICROSOFT_SSO_*` / `FRONTEND_BASE_URL` values as Runtime variables on the `backend` service in Coolify before deploying.
- Single-use OIDC `state` and handoff `code` entries are stored in **Redis** (`REDIS_URL`). In single-process local dev without Redis, an in-memory TTL fallback is used; multi-worker production deployments must have Redis reachable.
- For local development without overrides, default password credentials are `admin` / `geotwin-admin-2026` (override via `.env`).
