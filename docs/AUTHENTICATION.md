# GeoTwin 3D — Access & `/admin` Authentication

## Route Separation

| Route | Purpose | Auth Required |
| --- | --- | --- |
| `/` (and all non-`/admin` routes) | Public Landing & Read-Only 3D Showcase | No |
| `/admin` | Full Admin Studio (Create Twin, Uploads, Logs, Quality, 3D Viewer) | Yes (Bearer JWT) |
| `/?view=fp&...` | Standalone First-Person 3D Walkthrough | Inherited from Studio |

## Backend Endpoints

- `POST /api/v1/auth/login`: Validates `username` and `password` against configured admin credentials using constant-time `hmac.compare_digest` and issues an HMAC-SHA256 signed bearer token.
- `GET /api/v1/auth/me`: Validates `Authorization: Bearer <token>` and returns `{ authenticated, username, role }`.
- `POST /api/v1/auth/logout`: Acknowledges client sign-out.

## Environment Variables

Set these in `.env` (or Coolify Environment Variables):

```dotenv
ADMIN_USERNAME=admin
ADMIN_PASSWORD=replace-with-strong-password
AUTH_SECRET_KEY=replace-with-64-char-random-secret
AUTH_TOKEN_TTL_HOURS=24
```

## Coolify & Nginx Notes

- The production `frontend` container uses `nginx` with `try_files $uri $uri/ /index.html;`, so direct navigation or page refresh on `/admin` resolves cleanly to the React app.
- Set `ADMIN_USERNAME`, `ADMIN_PASSWORD`, and `AUTH_SECRET_KEY` as Runtime variables on the `backend` service in Coolify before deploying.
- For local development without overrides, default credentials are `admin` / `geotwin-admin-2026` (override via `.env`).
