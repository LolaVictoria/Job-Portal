
"""API for the personal job-search dashboard."""

from datetime import datetime, timedelta, timezone, date
import hmac
import re
import secrets

import requests
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator
from psycopg import Error as PsycopgError
from psycopg.errors import UniqueViolation

from src.search.manual_search import search_jobs
from src.storage.database import (
    get_connection,
    create_user,
    get_user_by_email,
    create_user_session,
    get_user_by_session,
    revoke_user_session,
)
from src.auth_security import (
    hash_password,
    verify_password,
    new_session_token,
    hash_session_token,
)

app = FastAPI(
    title="Personal Job Alerts API",
    version="0.3.0",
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

SESSION_COOKIE_NAME = "job_space_session"
CSRF_COOKIE_NAME = "job_space_csrf"
CSRF_HEADER_NAME = "X-CSRF-Token"
SESSION_DURATION = timedelta(days=30)

TRUSTED_ORIGINS = {
    "http://localhost:5173",
    "https://job-portal-wip.vercel.app",
}

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

ALLOWED_SOURCES = {
    "workday",
    "greenhouse",
    "lever",
    "ashby",
    "workable",
    "recruitee",
    "personio",
    "rippling",
    "hiretik",
}

ALLOWED_SENIORITY = {
    "all",
    "internship",
    "entry",
    "junior",
    "mid",
    "senior",
    "lead",
    "manager",
    "director",
}

MAX_KEYWORDS = 20


def clean_keyword_values(values: list[str] | None) -> list[str]:
    """Trim keywords and remove case-insensitive duplicates."""
    result = []
    seen = set()

    for value in values or []:
        keyword = " ".join(str(value or "").split())
        normalized = keyword.casefold()

        if keyword and normalized not in seen:
            result.append(keyword)
            seen.add(normalized)

    if len(result) > MAX_KEYWORDS:
        raise ValueError(
            f"Select no more than {MAX_KEYWORDS} keywords in each keyword field."
        )

    return result


def set_csrf_cookie(response: Response, token: str) -> None:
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

        if (
            not cookie_token
            or not header_token
            or not hmac.compare_digest(cookie_token, header_token)
        ):
            return Response(
                "CSRF validation failed. Refresh the security token and try again.",
                status_code=403,
            )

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
        key=SESSION_COOKIE_NAME,
        path="/",
        secure=True,
        httponly=True,
        samesite="none",
    )


def get_current_user(request: Request) -> dict:
    token = request.cookies.get(SESSION_COOKIE_NAME)

    if not token:
        raise HTTPException(
            status_code=401,
            detail="Authentication required.",
        )

    try:
        user = get_user_by_session(hash_session_token(token))
    except PsycopgError as exc:
        raise HTTPException(
            status_code=503,
            detail="Authentication service unavailable.",
        ) from exc

    if not user:
        raise HTTPException(
            status_code=401,
            detail="Your session has expired. Please log in again.",
        )

    return user


@app.on_event("startup")
def ensure_database_schema():
    """Apply additive table/index creation when the API starts."""
    from src.storage.database import initialize_database
    from src.storage.preferences import initialize_job_preferences_schema

    initialize_database()
    initialize_job_preferences_schema()


# ---------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------


class ManualSearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=100)
    locations: list[str] = Field(default_factory=list, max_length=10)
    job_titles: list[str] = Field(default_factory=list, max_length=5)
    seniority: str = Field(default="all", max_length=30)
    include_keywords: list[str] = Field(default_factory=list, max_length=20)
    exclude_keywords: list[str] = Field(default_factory=list, max_length=20)
    sources: list[str] = Field(
        default_factory=lambda: sorted(ALLOWED_SOURCES),
        min_length=1,
        max_length=9,
    )
    limit: int = Field(default=100, ge=1, le=200)
    offset: int = Field(default=0, ge=0)

    @field_validator("seniority")
    @classmethod
    def validate_seniority(cls, value: str) -> str:
        value = value.strip().lower()

        if value not in ALLOWED_SENIORITY:
            raise ValueError("Select a valid seniority level.")

        return value

    @field_validator("locations", "job_titles")
    @classmethod
    def clean_search_tags(cls, values: list[str]) -> list[str]:
        cleaned = []
        seen = set()

        for value in values:
            item = " ".join(value.split())
            normalized = item.casefold()

            if item and normalized not in seen:
                cleaned.append(item)
                seen.add(normalized)

        return cleaned

    @field_validator("include_keywords", "exclude_keywords")
    @classmethod
    def clean_search_keywords(cls, values: list[str]) -> list[str]:
        return clean_keyword_values(values)

    @field_validator("sources")
    @classmethod
    def validate_sources(cls, values: list[str]) -> list[str]:
        cleaned = list(
            dict.fromkeys(
                source.strip().lower()
                for source in values
                if source.strip()
            )
        )

        invalid = set(cleaned) - ALLOWED_SOURCES

        if invalid:
            raise ValueError(
                f"Unsupported job sources: {', '.join(sorted(invalid))}"
            )

        if not cleaned:
            raise ValueError("Select at least one job source.")

        return cleaned
    
    
    
class PreferenceUpdateRequest(BaseModel):
    include_keywords: list[str] = Field(default_factory=list)
    exclude_keywords: list[str] = Field(default_factory=list)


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


class AlertCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    query: str = Field(min_length=2, max_length=100)
    locations: list[str] = Field(default_factory=list, max_length=10)
    job_titles: list[str] = Field(default_factory=list, max_length=5)
    seniority: str = Field(default="all", max_length=30)
    include_keywords: list[str] = Field(default_factory=list, max_length=20)
    exclude_keywords: list[str] = Field(default_factory=list, max_length=20)
    sources: list[str] = Field(min_length=1, max_length=9)
    frequency: str = Field(default="daily")

    @field_validator("name", "query")
    @classmethod
    def clean_text(cls, value: str) -> str:
        value = " ".join(value.split())

        if not value:
            raise ValueError("This field cannot be empty.")

        return value

    @field_validator("frequency")
    @classmethod
    def validate_frequency(cls, value: str) -> str:
        value = value.strip().lower()

        if value not in {"every_4_hours", "daily", "weekly"}:
            raise ValueError("Frequency must be every 4 hours, daily, or weekly.")

        return value

    @field_validator("seniority")
    @classmethod
    def validate_seniority(cls, value: str) -> str:
        value = value.strip().lower()

        if value not in ALLOWED_SENIORITY:
            raise ValueError("Select a valid seniority level.")

        return value

    @field_validator("include_keywords", "exclude_keywords")
    @classmethod
    def clean_keywords(cls, value: list[str]) -> list[str]:
        return clean_keyword_values(value)

    @field_validator("sources")
    @classmethod
    def validate_sources(cls, value: list[str]) -> list[str]:
        cleaned = list(
            dict.fromkeys(source.strip().lower() for source in value if source.strip())
        )

        invalid = set(cleaned) - ALLOWED_SOURCES

        if invalid:
            raise ValueError(f"Unsupported job sources: {', '.join(sorted(invalid))}")

        if not cleaned:
            raise ValueError("Select at least one job source.")

        return cleaned


class AlertUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=100)
    query: str | None = Field(default=None, min_length=2, max_length=100)
    locations: list[str] | None = Field(default=None, max_length=10)
    job_titles: list[str] | None = Field(default=None, max_length=5)
    seniority: str | None = Field(default=None, max_length=30)
    include_keywords: list[str] | None = Field(default=None, max_length=20)
    exclude_keywords: list[str] | None = Field(default=None, max_length=20)
    sources: list[str] | None = Field(default=None, min_length=1, max_length=9)
    frequency: str | None = None
    is_active: bool | None = None

    @field_validator("name", "query")
    @classmethod
    def clean_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return value

        value = " ".join(value.split())

        if not value:
            raise ValueError("This field cannot be empty.")

        return value

    @field_validator("seniority")
    @classmethod
    def validate_optional_seniority(cls, value: str | None) -> str | None:
        if value is None:
            return value

        value = value.strip().lower()

        if value not in ALLOWED_SENIORITY:
            raise ValueError("Select a valid seniority level.")

        return value

    @field_validator("include_keywords", "exclude_keywords")
    @classmethod
    def clean_optional_keywords(
        cls,
        value: list[str] | None,
    ) -> list[str] | None:
        if value is None:
            return value

        return clean_keyword_values(value)

    @field_validator("frequency")
    @classmethod
    def validate_optional_frequency(cls, value: str | None) -> str | None:
        if value is None:
            return value

        value = value.strip().lower()

        if value not in {"every_4_hours", "daily", "weekly"}:
            raise ValueError("Frequency must be every 4 hours, daily, or weekly.")

        return value

    @field_validator("sources")
    @classmethod
    def validate_optional_sources(
        cls,
        value: list[str] | None,
    ) -> list[str] | None:
        if value is None:
            return value

        cleaned = list(
            dict.fromkeys(source.strip().lower() for source in value if source.strip())
        )

        invalid = set(cleaned) - ALLOWED_SOURCES

        if invalid:
            raise ValueError(f"Unsupported job sources: {', '.join(sorted(invalid))}")

        if not cleaned:
            raise ValueError("Select at least one job source.")

        return cleaned


# ---------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------


@app.post("/api/auth/register", status_code=201)
def register(request: RegisterRequest, response: Response):
    try:
        user = create_user(
            request.email,
            request.full_name,
            hash_password(request.password),
        )

        token = new_session_token()

        create_user_session(
            user["id"],
            hash_session_token(token),
            datetime.now(timezone.utc) + SESSION_DURATION,
        )

        set_session_cookie(response, token)

        return {"user": user}

    except UniqueViolation as exc:
        raise HTTPException(
            status_code=409,
            detail="An account with this email already exists.",
        ) from exc

    except PsycopgError as exc:
        raise HTTPException(
            status_code=503,
            detail="Could not create your account right now.",
        ) from exc


@app.post("/api/auth/login")
def login(request: LoginRequest, response: Response):
    try:
        user_record = get_user_by_email(request.email)

        if not user_record or not verify_password(
            request.password,
            user_record["password_hash"],
        ):
            raise HTTPException(
                status_code=401,
                detail="Email or password is incorrect.",
            )

        token = new_session_token()

        create_user_session(
            user_record["id"],
            hash_session_token(token),
            datetime.now(timezone.utc) + SESSION_DURATION,
        )

        set_session_cookie(response, token)

        return {
            "user": {
                "id": user_record["id"],
                "email": user_record["email"],
                "full_name": user_record["full_name"],
            }
        }

    except HTTPException:
        raise

    except PsycopgError as exc:
        raise HTTPException(
            status_code=503,
            detail="Could not log in right now.",
        ) from exc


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
            raise HTTPException(
                status_code=503,
                detail="Could not end your session right now.",
            ) from exc

    clear_session_cookie(response)

    return {"message": "Logged out successfully."}


@app.get("/api/auth/csrf")
def csrf_token(response: Response):
    token = secrets.token_urlsafe(32)
    set_csrf_cookie(response, token)

    return {"csrf_token": token}


@app.get("/api/health")
def health():
    return {"status": "ok"}


# ---------------------------------------------------------------------
# Global collected jobs
# ---------------------------------------------------------------------



@app.get("/api/jobs")
def list_jobs(
    q: str | None = Query(default=None, min_length=1, max_length=120),
    location: str | None = Query(default=None, min_length=1, max_length=120),
    source: str | None = Query(default=None, min_length=1, max_length=60),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    seniority: str = Query(
        default="all",
        pattern="^(all|internship|entry|junior|mid|senior|lead|manager|director)$",
    ),
    exclude_keywords: list[str] | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: dict = Depends(get_current_user),
):
    """List collected jobs using the requested feed filters."""
    if date_from and date_to and date_from > date_to:
        raise HTTPException(
            status_code=422,
            detail="date_from cannot be later than date_to.",
        )

    from src.storage.preferences import list_user_jobs

    try:
        return list_user_jobs(
            user_id=user["id"],
            q=q,
            location=location,
            source=source,
            date_from=date_from,
            date_to=date_to,
            seniority=seniority,
            exclude_keywords=exclude_keywords,
            limit=limit,
            offset=offset,
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    except PsycopgError as exc:
        raise HTTPException(
            status_code=503,
            detail="The job database is currently unavailable.",
        ) from exc


@app.get("/api/preferences")
def get_preferences(user: dict = Depends(get_current_user)):
    """Return the signed-in user's shared job preferences."""
    from src.storage.preferences import get_user_preferences

    try:
        return get_user_preferences(user["id"])
    except PsycopgError as exc:
        raise HTTPException(
            status_code=503,
            detail="Could not retrieve your preferences right now.",
        ) from exc


@app.put("/api/preferences")
def save_preferences(
    request: PreferenceUpdateRequest,
    user: dict = Depends(get_current_user),
):
    """Replace the signed-in user's shared include/exclude keywords."""
    from src.storage.preferences import update_user_preferences

    try:
        return update_user_preferences(
            user_id=user["id"],
            include_keywords=request.include_keywords,
            exclude_keywords=request.exclude_keywords,
        )
    except PsycopgError as exc:
        raise HTTPException(
            status_code=503,
            detail="Could not save your preferences right now.",
        ) from exc


# ---------------------------------------------------------------------
# Manual search
# ---------------------------------------------------------------------


@app.post("/api/search")
def manual_job_search(request: ManualSearchRequest):
    """Search public job boards without persisting manual search results."""
    try:
        return search_jobs(
            request.query,
            locations=request.locations,
            job_titles=request.job_titles,
            seniority=request.seniority,
            include_keywords=request.include_keywords,
            exclude_keywords=request.exclude_keywords,
            sources=request.sources,
            limit=request.limit,
            offset=request.offset,
        )

    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ---------------------------------------------------------------------
# Saved jobs
# ---------------------------------------------------------------------


@app.post("/api/saved-jobs/extract")
def extract_external_job(
    request: ExtractJobRequest,
    user: dict = Depends(get_current_user),
):
    """Preview extracted details for an authenticated user. Never saves a job."""
    from src.services.job_extractor import extract_job_from_url

    try:
        return extract_job_from_url(request.url)

    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    except requests.RequestException as exc:
        raise HTTPException(
            status_code=422,
            detail=(
                "We could not extract this job posting. "
                "Enter the job details manually."
            ),
        ) from exc

    except Exception as exc:
        raise HTTPException(
            status_code=422,
            detail=(
                "We could not extract this job posting. "
                "Enter the job details manually."
            ),
        ) from exc
        
@app.post("/api/saved-jobs", status_code=201)
def save_user_job(
    request: SavedJobCreate,
    user: dict = Depends(get_current_user),
):
    from src.storage.database import create_saved_job

    try:
        return create_saved_job(
            request.model_dump(),
            source_job_id=request.source_job_id,
            user_id=user["id"],
        )

    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    except PsycopgError as exc:
        raise HTTPException(
            status_code=503,
            detail="The saved jobs database is unavailable.",
        ) from exc


@app.get("/api/saved-jobs")
def list_user_saved_jobs(user: dict = Depends(get_current_user)):
    from src.storage.database import (
        list_user_saved_jobs as fetch_saved_jobs,
    )

    try:
        return {"items": fetch_saved_jobs(user["id"])}

    except PsycopgError as exc:
        raise HTTPException(
            status_code=503,
            detail="The saved jobs database is unavailable.",
        ) from exc


@app.get("/api/saved-jobs/{saved_job_id}")
def get_user_saved_job(
    saved_job_id: int,
    user: dict = Depends(get_current_user),
):
    from src.storage.database import (
        get_user_saved_job as fetch_saved_job,
    )

    try:
        job = fetch_saved_job(saved_job_id, user["id"])

        if not job:
            raise HTTPException(
                status_code=404,
                detail="Saved job not found.",
            )

        return job

    except PsycopgError as exc:
        raise HTTPException(
            status_code=503,
            detail="The saved jobs database is unavailable.",
        ) from exc


@app.delete("/api/saved-jobs/{saved_job_id}", status_code=204)
def delete_user_saved_job(
    saved_job_id: int,
    user: dict = Depends(get_current_user),
):
    from src.storage.database import (
        delete_user_saved_job as remove_saved_job,
    )

    try:
        if not remove_saved_job(saved_job_id, user["id"]):
            raise HTTPException(
                status_code=404,
                detail="Saved job not found.",
            )

        return None

    except PsycopgError as exc:
        raise HTTPException(
            status_code=503,
            detail="The saved jobs database is unavailable.",
        ) from exc


# ---------------------------------------------------------------------
# Personal scheduled alerts
# ---------------------------------------------------------------------


@app.post("/api/alerts", status_code=201)
def create_alert(
    request: AlertCreateRequest,
    user: dict = Depends(get_current_user),
):
    """Create a personal recurring job alert."""
    from src.storage.preferences import create_user_alert_with_titles

    try:
        alert = create_user_alert_with_titles(
            user_id=user["id"],
            name=request.name,
            query=request.query,
            locations=request.locations,
            job_titles=request.job_titles,
            sources=request.sources,
            frequency=request.frequency,
            seniority=request.seniority,
            include_keywords=request.include_keywords,
            exclude_keywords=request.exclude_keywords,
        )

        return alert

    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    except PsycopgError as exc:
        raise HTTPException(
            status_code=503,
            detail="Could not create your alert right now.",
        ) from exc


@app.get("/api/alerts")
def list_alerts(user: dict = Depends(get_current_user)):
    """List the authenticated user's personal alerts."""
    from src.storage.database import list_user_alerts

    try:
        return {"items": list_user_alerts(user["id"])}

    except PsycopgError as exc:
        raise HTTPException(
            status_code=503,
            detail="Could not retrieve your alerts.",
        ) from exc


@app.patch("/api/alerts/{alert_id}")
def update_alert(
    alert_id: int,
    request: AlertUpdateRequest,
    user: dict = Depends(get_current_user),
):
    """Update an alert or pause/resume it."""
    from src.storage.preferences import update_user_alert_with_titles

    try:
        updates = request.model_dump(exclude_unset=True)

        alert = update_user_alert_with_titles(
            alert_id=alert_id,
            user_id=user["id"],
            **updates,
        )

        if not alert:
            raise HTTPException(
                status_code=404,
                detail="Alert not found.",
            )

        return alert

    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    except PsycopgError as exc:
        raise HTTPException(
            status_code=503,
            detail="Could not update your alert.",
        ) from exc


@app.delete("/api/alerts/{alert_id}", status_code=204)
def delete_alert(
    alert_id: int,
    user: dict = Depends(get_current_user),
):
    """Permanently delete an alert and its associated results."""
    from src.storage.database import delete_user_alert

    try:
        deleted = delete_user_alert(alert_id, user["id"])

        if not deleted:
            raise HTTPException(
                status_code=404,
                detail="Alert not found.",
            )

        return None

    except PsycopgError as exc:
        raise HTTPException(
            status_code=503,
            detail="Could not delete your alert.",
        ) from exc


@app.get("/api/alerts/{alert_id}/matches")
def get_alert_matches(
    alert_id: int,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: dict = Depends(get_current_user),
):
    """Get paginated job matches for one of the user's alerts."""
    from src.storage.database import list_user_alert_matches

    try:
        result = list_user_alert_matches(
            alert_id=alert_id,
            user_id=user["id"],
            limit=limit,
            offset=offset,
        )

        if result is None:
            raise HTTPException(
                status_code=404,
                detail="Alert not found.",
            )

        return result

    except PsycopgError as exc:
        raise HTTPException(
            status_code=503,
            detail="Could not retrieve alert results.",
        ) from exc

