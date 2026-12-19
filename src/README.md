# Job Space backend authentication hardening patch

Apply these files to the existing backend project, preserving all other project files and local data:

- `src/api/main.py`
- `src/storage/database.py`
- `requirements.txt`
- `tests/test_auth_security.py` (new)

## Behaviour added or corrected

- `GET /api/auth/csrf` issues a random double-submit CSRF token in a readable `job_space_csrf` cookie and response body.
- Every state-changing HTTP method requires an exact trusted `Origin` and matching `X-CSRF-Token` header/cookie. The frontend must first call `/api/auth/csrf` with credentials enabled, then send the returned token in `X-CSRF-Token` on POST/PUT/PATCH/DELETE requests. Refresh the token after a page reload if necessary.
- Session cookie remains HttpOnly, Secure, SameSite=None.
- Saved-job list/read/delete/create helpers reject a missing user ID and use strict `user_id = %s` ownership filters.
- Account registration no longer assigns historical unowned saved jobs to the first registrant. Existing unassigned rows remain in the database and are not exposed through account endpoints.

## Before deployment

1. Back up the Neon database.
2. Apply these files and run the test suite locally.
3. Update the frontend request helper to obtain/send the CSRF token before state-changing requests.
4. Test registration, login, `/api/auth/me`, logout, saved-job isolation with two accounts, and expired sessions against a staging database.
5. Deploy only after the database schema and frontend integration have both been verified.

The patch does not run a live Neon migration or prove cross-site cookie support in every browser. The frontend and production integration still require verification.
