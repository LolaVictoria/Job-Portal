"""Read-only API foundation for the personal job-alert dashboard."""
from fastapi import FastAPI, HTTPException, Query
from psycopg import Error as PsycopgError

from src.storage.database import get_connection

app = FastAPI(
    title="Personal Job Alerts API",
    version="0.1.0",
    description="Backend API for the personal job-search dashboard.",
)


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/jobs")
def list_jobs(
    q: str | None = Query(default=None, min_length=1, max_length=120),
    location: str | None = Query(default=None, min_length=1, max_length=120),
    source: str | None = Query(default=None, min_length=1, max_length=60),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    """List jobs already collected by the existing scheduler.

    Manual live searches and their temporary result cache will be separate
    from scheduled job storage. This endpoint is intentionally read-only.
    """
    conditions = []
    params = []
    if q:
        conditions.append("(title ILIKE %s OR company ILIKE %s)")
        pattern = f"%{q}%"
        params.extend([pattern, pattern])
    if location:
        conditions.append("location ILIKE %s")
        params.append(f"%{location}%")
    if source:
        conditions.append("source = %s")
        params.append(source.strip().lower())

    where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    try:
        with get_connection() as connection:
            total = connection.execute(
                f"SELECT COUNT(*) AS total FROM jobs {where_clause}", params
            ).fetchone()["total"]
            rows = connection.execute(
                f"""
                SELECT id, source, source_job_id, company, title, location,
                       url, latest_url, created_at, notification_status
                FROM jobs {where_clause}
                ORDER BY created_at DESC
                LIMIT %s OFFSET %s
                """,
                [*params, limit, offset],
            ).fetchall()
        return {"items": [dict(row) for row in rows], "total": total,
                "limit": limit, "offset": offset}
    except PsycopgError as exc:
        raise HTTPException(
            status_code=503,
            detail="The job database is currently unavailable.",
        ) from exc
