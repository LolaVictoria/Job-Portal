# Job Space backend authentication patch

This patch adds:

- Credentialed CORS for `http://localhost:5173` and `https://job-portal-wip.vercel.app`.
- Registration, login, current-user, and logout endpoints.
- PBKDF2-SHA256 password hashing (600,000 iterations).
- Opaque, random session cookies; only SHA-256 token digests are stored in PostgreSQL.
- 30-day server-side sessions with HttpOnly, Secure, SameSite=None cookies.
- User ownership enforcement for all saved-job create/read/delete endpoints.
- An additive, idempotent startup migration for `users`, `user_sessions`, and the saved-jobs user foreign key/index.
- Legacy saved jobs are assigned to the first account registered after the migration, preserving existing records.

## Apply

Copy the included files into the matching locations in the existing backend repository, replacing those files. No new Python packages are required.

The existing startup hook calls `initialize_database()`, so Render applies the additive schema changes when the service starts. Do not manually delete or recreate the Neon database.

## API

- `POST /api/auth/register` — `{ "email", "full_name", "password" }`; password minimum 10 characters.
- `POST /api/auth/login` — `{ "email", "password" }`.
- `GET /api/auth/me` — returns the signed-in user.
- `POST /api/auth/logout` — revokes the current session and clears its cookie.

Saved-job endpoints now require the session cookie. The frontend must send requests with `credentials: "include"` (or Axios `withCredentials: true`) so the browser sends and accepts the cookie.

Job discovery/search endpoints remain public for now. Account-specific preferences and scheduling are a subsequent stage.
