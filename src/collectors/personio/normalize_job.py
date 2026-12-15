"""Normalize Personio XML positions into the shared job format."""


def _value(job: dict, *keys: str) -> str:
    for key in keys:
        value = job.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    return ""


def normalize_job(job: dict, company_name: str) -> dict:
    """Convert a Personio XML position dictionary into our standard model."""
    location = ", ".join(
        value for value in (
            _value(job, "office", "office_name"),
            _value(job, "city"),
            _value(job, "country"),
        ) if value
    )
    url = _value(job, "jobUrl", "url", "apply_url", "id")
    description = " ".join(
        _value(job, key)
        for key in ("jobDescriptions", "jobDescription", "description", "仕事内容")
        if _value(job, key)
    )
    remote_text = " ".join(
        _value(job, key) for key in ("office", "name", "jobDescriptions", "jobDescription")
    ).lower()
    remote = any(term in remote_text for term in ("remote", "home office", "work from home"))

    return {
        "source": "personio",
        "source_job_id": _value(job, "id", "jobId", "job_id") or url,
        "company": company_name,
        "title": _value(job, "name", "title"),
        "location": location or "Location unspecified",
        "url": url,
        "apply_url": url,
        "description": description,
        "department": _value(job, "department", "departmentName"),
        "employment_type": _value(job, "employmentType", "employment_type"),
        "published_at": _value(job, "createdAt", "created_at", "publishedAt"),
        "is_remote": remote,
        "workplace_type": "remote" if remote else "unknown",
        "location_eligibility": "UNVERIFIED" if remote else "CHECK_LISTING",
    }
