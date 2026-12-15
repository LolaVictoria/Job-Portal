"""Normalize Rippling ATS postings into the shared job format."""


def _first(*values):
    for value in values:
        if value is not None and str(value).strip():
            return value
    return ""


def _location(job: dict) -> str:
    value = job.get("location") or job.get("locations") or job.get("workplace")
    if isinstance(value, dict):
        value = ", ".join(
            str(part).strip()
            for part in (value.get("city"), value.get("state"), value.get("country"), value.get("name"))
            if part and str(part).strip()
        )
    elif isinstance(value, list):
        value = " | ".join(
            str(item.get("name") or item.get("location") or item) if isinstance(item, dict) else str(item)
            for item in value if item
        )
    return str(value).strip() if value else "Location unspecified"


def normalize_job(job: dict, company_name: str) -> dict:
    """Convert a Rippling posting into our standard job model."""
    url = _first(job.get("job_url"), job.get("url"), job.get("apply_url"), job.get("application_url"))
    remote_value = job.get("is_remote", job.get("remote", False))
    remote = remote_value is True or str(remote_value).lower() in {"true", "yes", "remote"}
    return {
        "source": "rippling",
        "source_job_id": str(_first(job.get("id"), job.get("job_id"), job.get("requisition_id"), url)),
        "company": company_name,
        "title": _first(job.get("title"), job.get("name")),
        "location": _location(job),
        "url": url,
        "apply_url": url,
        "description": _first(job.get("description"), job.get("description_html"), job.get("content")),
        "department": _first(job.get("department"), job.get("team")),
        "employment_type": _first(job.get("employment_type"), job.get("employmentType")),
        "published_at": _first(job.get("published_at"), job.get("created_at"), job.get("updated_at")),
        "is_remote": remote,
        "workplace_type": "remote" if remote else "unknown",
        "location_eligibility": "UNVERIFIED" if remote else "CHECK_LISTING",
    }
