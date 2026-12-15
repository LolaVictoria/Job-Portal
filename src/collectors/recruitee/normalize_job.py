"""Normalize Recruitee offers into the shared job format."""


def _first(*values):
    for value in values:
        if value is not None and str(value).strip():
            return value
    return ""


def normalize_job(job: dict, company_name: str) -> dict:
    """Convert a Recruitee offer into the shared job model."""
    location = job.get("location") or {}
    if isinstance(location, dict):
        location_text = ", ".join(
            str(value).strip()
            for value in (
                location.get("city"),
                location.get("country"),
                location.get("name"),
            )
            if value and str(value).strip()
        )
    else:
        location_text = str(location).strip()

    locations = job.get("locations") or []
    if isinstance(locations, list):
        extras = []
        for item in locations:
            if isinstance(item, dict):
                value = ", ".join(
                    str(v).strip()
                    for v in (item.get("city"), item.get("country"), item.get("name"))
                    if v and str(v).strip()
                )
            else:
                value = str(item).strip()
            if value and value not in extras and value != location_text:
                extras.append(value)
        if extras:
            location_text = " | ".join([location_text, *extras]) if location_text else " | ".join(extras)

    return {
        "source": "recruitee",
        "source_job_id": str(_first(job.get("id"), job.get("slug"), job.get("careers_url"))),
        "company": company_name,
        "title": _first(job.get("title"), job.get("name")),
        "location": location_text or "Location unspecified",
        "url": _first(job.get("careers_url"), job.get("careersUrl"), job.get("url")),
        "apply_url": _first(job.get("careers_url"), job.get("careersUrl"), job.get("url")),
        "description": _first(job.get("description"), job.get("description_html"), job.get("requirements")),
        "department": _first(job.get("department"), job.get("department_name")),
        "employment_type": _first(job.get("employment_type"), job.get("employmentType")),
        "published_at": _first(job.get("published_at"), job.get("created_at")),
        "is_remote": bool(job.get("remote") or job.get("remote_work")),
        "workplace_type": "remote" if (job.get("remote") or job.get("remote_work")) else "unknown",
        "location_eligibility": "UNVERIFIED" if (job.get("remote") or job.get("remote_work")) else "CHECK_LISTING",
    }
