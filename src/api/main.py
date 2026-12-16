
"""API for the personal job-search dashboard."""

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from psycopg import Error as PsycopgError

from src.search.manual_search import search_jobs
from src.storage.database import (
    delete_user_saved_job,
    get_connection,
    list_user_saved_jobs,
    save_user_job,
)

app = FastAPI(
    title="Personal Job Alerts API",
    version="0.2.0",
    description="Backend API for the personal job-search dashboard.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
    ],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

class ManualSearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=100)
    locations: list[str] = Field(default_factory=list, max_length=10)
    sources: list[str] = Field(
        default_factory=lambda: [
            "workday",
            "greenhouse",
            "lever",
            "ashby",
            "workable",
            "recruitee",
            "personio",
            "rippling",
            "hiretik",
        ],
        min_length=1,
        max_length=9,
    )
    limit: int = Field(default=100, ge=1, le=200)
    offset: int = Field(default=0, ge=0)


class SaveJobRequest(BaseModel):
    source: str = Field(min_length=1, max_length=60)
    source_job_id: str = Field(min_length=1, max_length=255)
    company: str = Field(min_length=1, max_length=255)
    title: str = Field(min_length=1, max_length=255)
    location: str = Field(default="", max_length=255)
    url: str = Field(min_length=1, max_length=2048)


@app.get("/api/health")
def health():
    """Check whether the API is running."""
    return {"status": "ok"}


@app.get("/api/jobs")
def list_jobs(
    q: str | None = Query(default=None, min_length=1, max_length=120),
    location: str | None = Query(default=None, min_length=1, max_length=120),
    source: str | None = Query(default=None, min_length=1, max_length=60),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    """List jobs collected by the existing six-hour scheduler."""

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
                f"SELECT COUNT(*) AS total FROM jobs {where_clause}",
                params,
            ).fetchone()["total"]

            rows = connection.execute(
                f"""
                SELECT id, source, source_job_id, company, title, location,
                       url, latest_url, created_at, notification_status
                FROM jobs
                {where_clause}
                ORDER BY created_at DESC
                LIMIT %s OFFSET %s
                """,
                [*params, limit, offset],
            ).fetchall()

        return {
            "items": [dict(row) for row in rows],
            "total": total,
            "limit": limit,
            "offset": offset,
        }

    except (PsycopgError, RuntimeError) as exc:
        raise HTTPException(
            status_code=503,
            detail="The job database is currently unavailable.",
        ) from exc


@app.post("/api/search")
def manual_job_search(request: ManualSearchRequest):
    """Search public job boards and HireTik's public feed.

    Manual search results are not saved to the database automatically.
    This endpoint does not call recruiter/contact enrichment providers.
    """

    try:
        return search_jobs(
            request.query,
            locations=request.locations,
            sources=request.sources,
            limit=request.limit,
            offset=request.offset,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/saved-jobs")
def save_job_endpoint(request: SaveJobRequest):
    """Save a job explicitly selected by the user."""

    try:
        return save_user_job(request.model_dump())
    except (PsycopgError, RuntimeError) as exc:
        raise HTTPException(
            status_code=503,
            detail="Saved jobs are currently unavailable.",
        ) from exc


@app.get("/api/saved-jobs")
def get_saved_jobs_endpoint():
    """List jobs explicitly saved by the user."""

    try:
        return {"items": list_user_saved_jobs()}
    except (PsycopgError, RuntimeError) as exc:
        raise HTTPException(
            status_code=503,
            detail="Saved jobs are currently unavailable.",
        ) from exc


@app.delete("/api/saved-jobs/{job_id}")
def delete_saved_job_endpoint(job_id: int):
    """Remove a saved job."""

    try:
        deleted = delete_user_saved_job(job_id)

        if not deleted:
            raise HTTPException(
                status_code=404,
                detail="Saved job not found.",
            )

        return {"deleted": True}

    except (PsycopgError, RuntimeError) as exc:
        raise HTTPException(
            status_code=503,
            detail="Saved jobs are currently unavailable.",
        ) from exc
