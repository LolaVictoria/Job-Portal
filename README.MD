# Job Space Portal — Saved Jobs & Description Snapshots (Backend)

This patch adds the backend foundation for durable saved-job snapshots and external URL extraction.

## Files

- `src/api/main.py` — complete updated FastAPI module; preserves `/api/health`, `/api/jobs`, and `/api/search` and adds saved-job endpoints.
- `src/storage/database.py` — complete updated database module; adds the `saved_jobs` table and snapshot CRUD functions without changing the existing jobs/outbox behaviour.
- `src/services/job_extractor.py` — new public job-page extraction service. It previews details and never saves automatically.
- `src/services/__init__.py` — new package marker.

## Apply

Copy these files into the matching locations in the backend repository, replacing the two existing files and adding the `src/services` directory. Keep your existing `.env`, Git repository, company CSVs, collector files, and workflow files unchanged.

No dependency change is required: `requests` and `beautifulsoup4` are already in the project's requirements.

The API initializes additive database schema on startup. Existing jobs and email-outbox records are not deleted or rewritten.

## New endpoints

- `POST /api/saved-jobs/extract` with `{"url":"https://..."}` returns an extraction preview only. It does not save.
- `POST /api/saved-jobs` saves the confirmed/manual details and the snapshot in one action.
- `GET /api/saved-jobs` lists saved jobs.
- `GET /api/saved-jobs/{id}` returns the full saved snapshot.
- `DELETE /api/saved-jobs/{id}` deletes the saved record.

If extraction fails, the client should show the returned error and ask the user to enter the job details manually. Do not call the save endpoint with only a URL.

## Important scope note

This is the backend saved-jobs phase only. It does not add authentication, multi-user isolation, preferences, per-user scheduling, or frontend screens. `user_id` is reserved as a nullable column for the later account migration; the current app remains single-user. The current backend archive uploaded in this conversation is older than the API patch files used as the base for this change, so apply this patch to the FastAPI backend version that already contains the manual-search and all-source patches, not to the old archive's `src/main.py`-only API layout.
