"""API for the personal job-search dashboard."""

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from psycopg import Error as PsycopgError
import requests

from src.search.manual_search import search_jobs
from src.storage.database import get_connection

app = FastAPI(
    title="Personal Job Alerts API",
    version="0.2.0",
    description="Backend API for the personal job-search dashboard.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "https://job-portal-wip.vercel.app",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.on_event("startup")
def ensure_database_schema():
    """Apply additive table/index creation when the API starts."""
    from src.storage.database import initialize_database

    initialize_database()


class ManualSearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=100)
    locations: list[str] = Field(default_factory=list, max_length=10)
    sources: list[str] = Field(
        default_factory=lambda: [
            "workday", "greenhouse", "lever", "ashby", "workable",
            "recruitee", "personio", "rippling", "hiretik",
        ],
        min_length=1,
        max_length=9,
    )
    limit: int = Field(default=100, ge=1, le=200)
    offset: int = Field(default=0, ge=0)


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
    """List jobs already collected by the existing six-hour scheduler."""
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


@app.post("/api/search")
def manual_job_search(request: ManualSearchRequest):
    """Search enabled public job boards and HireTik's public feed.

    Manual search results are not written to Neon and this endpoint does not
    call recruiter/contact enrichment providers.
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


class SavedJobCreate(BaseModel):
    title: str = Field(min_length=1, max_length=500)
    company: str = Field(min_length=1, max_length=500)
    location: str = Field(default="", max_length=500)
    description: str = ""
    responsibilities: str = ""
    qualifications: str = ""
    skills: str = ""
    experience_requirements: str = ""
    education_requirements: str = ""
    employment_type: str = ""
    work_arrangement: str = ""
    salary: str = ""
    original_url: str = ""
    application_url: str = ""
    url: str = ""
    source: str = "manual"
    missing_fields: list[str] = Field(default_factory=list)
    source_job_id: int | None = None


class ExtractJobRequest(BaseModel):
    url: str = Field(min_length=8, max_length=2048)


@app.post("/api/saved-jobs/extract")
def extract_external_job(request: ExtractJobRequest):
    """Preview extracted details. This endpoint never saves a job."""
    from src.services.job_extractor import extract_job_from_url

    try:
        return extract_job_from_url(request.url)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except requests.RequestException as exc:
        raise HTTPException(
            status_code=422,
            detail="We could not extract this job posting. Enter the job details manually.",
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=422,
            detail="We could not extract this job posting. Enter the job details manually.",
        ) from exc


@app.post("/api/saved-jobs", status_code=201)
def save_user_job(request: SavedJobCreate):
    """Save a job and its current description as a durable snapshot."""
    from src.storage.database import create_saved_job

    try:
        return create_saved_job(request.model_dump(), source_job_id=request.source_job_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except PsycopgError as exc:
        raise HTTPException(status_code=503, detail="The saved jobs database is unavailable.") from exc


@app.get("/api/saved-jobs")
def list_user_saved_jobs():
    from src.storage.database import list_user_saved_jobs as fetch_saved_jobs

    try:
        return {"items": fetch_saved_jobs()}
    except PsycopgError as exc:
        raise HTTPException(status_code=503, detail="The saved jobs database is unavailable.") from exc


@app.get("/api/saved-jobs/{saved_job_id}")
def get_user_saved_job(saved_job_id: int):
    from src.storage.database import get_user_saved_job as fetch_saved_job

    try:
        job = fetch_saved_job(saved_job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Saved job not found.")
        return job
    except PsycopgError as exc:
        raise HTTPException(status_code=503, detail="The saved jobs database is unavailable.") from exc


@app.delete("/api/saved-jobs/{saved_job_id}", status_code=204)
def delete_user_saved_job(saved_job_id: int):
    from src.storage.database import delete_user_saved_job as remove_saved_job

    try:
        if not remove_saved_job(saved_job_id):
            raise HTTPException(status_code=404, detail="Saved job not found.")
        return None
    except PsycopgError as exc:
        raise HTTPException(status_code=503, detail="The saved jobs database is unavailable.") from exc
