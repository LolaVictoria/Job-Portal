"""API for the personal job-search dashboard."""

from datetime import datetime, timedelta, timezone
import re
import secrets
import hmac

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator
from psycopg import Error as PsycopgError
from psycopg.errors import UniqueViolation
import requests
from datetime import date
from src.search.manual_search import search_jobs
from src.storage.database import get_connection
from src.auth_security import hash_password, verify_password, new_session_token, hash_session_token
from src.storage.database import (
    create_user, get_user_by_email, create_user_session,
    get_user_by_session, revoke_user_session,
)

app = FastAPI(
    title="Personal Job Alerts API",
    version="0.2.0",
    description="Backend API for the personal job-search dashboard.",
)

# The frontend is hosted separately, so credentialed requests must explicitly
# allow each trusted origin (wildcards are not valid with cookies).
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

SESSION_COOKIE_NAME = "job_space_session"
CSRF_COOKIE_NAME = "job_space_csrf"
CSRF_HEADER_NAME = "X-CSRF-Token"
SESSION_DURATION = timedelta(days=30)
TRUSTED_ORIGINS = {
    "http://localhost:5173",
    "https://job-portal-wip.vercel.app",
}
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def set_csrf_cookie(response: Response, token: str) -> None:
    # This cookie is intentionally readable by the frontend so it can echo the
    # value in X-CSRF-Token. The session cookie remains HttpOnly.
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=token,
        max_age=int(SESSION_DURATION.total_seconds()),
        httponly=False,
        secure=True,
        samesite="none",
        path="/",
    )


@app.middleware("http")
async def enforce_csrf(request: Request, call_next):
    if request.method.upper() not in SAFE_METHODS:
        origin = request.headers.get("origin")
        cookie_token = request.cookies.get(CSRF_COOKIE_NAME, "")
        header_token = request.headers.get(CSRF_HEADER_NAME, "")
        if origin not in TRUSTED_ORIGINS:
            return Response("Untrusted request origin.", status_code=403)
        if not cookie_token or not header_token or not hmac.compare_digest(cookie_token, header_token):
            return Response("CSRF validation failed. Refresh the security token and try again.", status_code=403)
    return await call_next(request)


def set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=int(SESSION_DURATION.total_seconds()),
        httponly=True,
        secure=True,
        samesite="none",
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(
        key=SESSION_COOKIE_NAME, path="/", secure=True, httponly=True, samesite="none"
    )


def get_current_user(request: Request) -> dict:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        raise HTTPException(status_code=401, detail="Authentication required.")
    try:
        user = get_user_by_session(hash_session_token(token))
    except PsycopgError as exc:
        raise HTTPException(status_code=503, detail="Authentication service unavailable.") from exc
    if not user:
        raise HTTPException(status_code=401, detail="Your session has expired. Please log in again.")
    return user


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


class RegisterRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    full_name: str = Field(min_length=2, max_length=100)
    password: str = Field(min_length=10, max_length=128)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        value = value.strip().lower()
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise ValueError("Enter a valid email address.")
        return value

    @field_validator("full_name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = " ".join(value.split())
        if len(value) < 2:
            raise ValueError("Enter your name.")
        return value


class LoginRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=1, max_length=128)


@app.post("/api/auth/register", status_code=201)
def register(request: RegisterRequest, response: Response):
    try:
        user = create_user(request.email, request.full_name, hash_password(request.password))
        token = new_session_token()
        create_user_session(
            user["id"], hash_session_token(token),
            datetime.now(timezone.utc) + SESSION_DURATION,
        )
        set_session_cookie(response, token)
        return {"user": user}
    except UniqueViolation as exc:
        raise HTTPException(status_code=409, detail="An account with this email already exists.") from exc
    except PsycopgError as exc:
        raise HTTPException(status_code=503, detail="Could not create your account right now.") from exc


@app.post("/api/auth/login")
def login(request: LoginRequest, response: Response):
    try:
        user_record = get_user_by_email(request.email)
        if not user_record or not verify_password(request.password, user_record["password_hash"]):
            raise HTTPException(status_code=401, detail="Email or password is incorrect.")
        token = new_session_token()
        create_user_session(
            user_record["id"], hash_session_token(token),
            datetime.now(timezone.utc) + SESSION_DURATION,
        )
        set_session_cookie(response, token)
        return {"user": {"id": user_record["id"], "email": user_record["email"], "full_name": user_record["full_name"]}}
    except HTTPException:
        raise
    except PsycopgError as exc:
        raise HTTPException(status_code=503, detail="Could not log in right now.") from exc


@app.get("/api/auth/me")
def current_user(user: dict = Depends(get_current_user)):
    return {"user": user}


@app.post("/api/auth/logout")
def logout(request: Request, response: Response):
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if token:
        try:
            revoke_user_session(hash_session_token(token))
        except PsycopgError as exc:
            raise HTTPException(status_code=503, detail="Could not end your session right now.") from exc
    clear_session_cookie(response)
    return {"message": "Logged out successfully."}


@app.get("/api/auth/csrf")
def csrf_token(response: Response):
    """Issue a double-submit CSRF token before login or other state changes."""
    token = secrets.token_urlsafe(32)
    set_csrf_cookie(response, token)
    return {"csrf_token": token}


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/jobs")
def list_jobs(
    q: str | None = Query(default=None, min_length=1, max_length=120),
    location: str | None = Query(default=None, min_length=1, max_length=120),
    source: str | None = Query(default=None, min_length=1, max_length=60),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    """List collected jobs with optional filters and pagination."""
    if date_from and date_to and date_from > date_to:
        raise HTTPException(
            status_code=422,
            detail="date_from cannot be later than date_to.",
        )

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

    if date_from:
        conditions.append("created_at >= %s")
        params.append(date_from)

    if date_to:
        conditions.append("created_at < (%s::date + INTERVAL '1 day')")
        params.append(date_to)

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
def save_user_job(request: SavedJobCreate, user: dict = Depends(get_current_user)):
    """Save a job and its current description as a durable snapshot."""
    from src.storage.database import create_saved_job

    try:
        return create_saved_job(request.model_dump(), source_job_id=request.source_job_id, user_id=user["id"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except PsycopgError as exc:
        raise HTTPException(status_code=503, detail="The saved jobs database is unavailable.") from exc


@app.get("/api/saved-jobs")
def list_user_saved_jobs(user: dict = Depends(get_current_user)):
    from src.storage.database import list_user_saved_jobs as fetch_saved_jobs

    try:
        return {"items": fetch_saved_jobs(user["id"])}
    except PsycopgError as exc:
        raise HTTPException(status_code=503, detail="The saved jobs database is unavailable.") from exc


@app.get("/api/saved-jobs/{saved_job_id}")
def get_user_saved_job(saved_job_id: int, user: dict = Depends(get_current_user)):
    from src.storage.database import get_user_saved_job as fetch_saved_job

    try:
        job = fetch_saved_job(saved_job_id, user["id"])
        if not job:
            raise HTTPException(status_code=404, detail="Saved job not found.")
        return job
    except PsycopgError as exc:
        raise HTTPException(status_code=503, detail="The saved jobs database is unavailable.") from exc


@app.delete("/api/saved-jobs/{saved_job_id}", status_code=204)
def delete_user_saved_job(saved_job_id: int, user: dict = Depends(get_current_user)):
    from src.storage.database import delete_user_saved_job as remove_saved_job

    try:
        if not remove_saved_job(saved_job_id, user["id"]):
            raise HTTPException(status_code=404, detail="Saved job not found.")
        return None
    except PsycopgError as exc:
        raise HTTPException(status_code=503, detail="The saved jobs database is unavailable.") from exc
