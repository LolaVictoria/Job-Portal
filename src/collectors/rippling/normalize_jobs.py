"""Normalize Rippling jobs into the shared job format."""


def _first(*values):
    """Return the first non-empty value."""
    for value in values:
        if value is not None and str(value).strip():
            return value
    return ""


def _description(value):
    """Extract usable description content from Rippling responses."""
    if isinstance(value, str):
        return value.strip()

    if isinstance(value, list):
        return "\n\n".join(
            text
            for item in value
            if (text := _description(item))
        )

    if isinstance(value, dict):
        preferred_keys = (
            "role",
            "company",
            "description",
            "content",
            "html",
            "text",
            "value",
        )

        parts = [
            _description(value[key])
            for key in preferred_keys
            if key in value
        ]

        return "\n\n".join(part for part in parts if part)

    return ""


def _location(job: dict) -> str:
    work_location = (
        job.get("workLocation")
        or job.get("location")
        or job.get("locations")
        or ""
    )

    if isinstance(work_location, dict):
        location = (
            work_location.get("label")
            or work_location.get("name")
            or ", ".join(
                str(part).strip()
                for part in (
                    work_location.get("city"),
                    work_location.get("state"),
                    work_location.get("country"),
                )
                if part and str(part).strip()
            )
        )
    elif isinstance(work_location, list):
        location = " | ".join(
            str(
                item.get("label")
                or item.get("name")
                or item.get("location")
                or ""
            ).strip()
            if isinstance(item, dict)
            else str(item).strip()
            for item in work_location
            if item
        )
    else:
        location = str(work_location).strip()

    return location or "Location unspecified"


def normalize_job(job: dict, company_name: str) -> dict:
    """Convert a Rippling posting into the common job format."""
    location = _location(job)

    remote_value = (
        job.get("is_remote")
        if job.get("is_remote") is not None
        else job.get("remote")
    )

    is_remote = (
        remote_value is True
        or str(remote_value).strip().lower() in {"true", "yes", "remote"}
        or "remote" in location.lower()
    )

    raw_description = next(
        (
            job.get(key)
            for key in ("description", "description_html", "content")
            if job.get(key) not in (None, "")
        ),
        "",
    )
    description = _description(raw_description)

    url = _first(
        job.get("job_url"),
        job.get("url"),
        job.get("apply_url"),
        job.get("application_url"),
    )

    return {
        "source": "rippling",
        "source_job_id": str(job.get("uuid") or job.get("id") or url),
        "company": company_name,
        "title": _first(job.get("name"), job.get("title")),
        "location": location,
        "url": url,
        "apply_url": url,
        "description": description,
        "department": _first(job.get("department"), job.get("team")),
        "employment_type": _first(
            job.get("employment_type"),
            job.get("employmentType"),
        ),
        "published_at": _first(
            job.get("published_at"),
            job.get("created_at"),
            job.get("updated_at"),
        ),
        "salary": _first(job.get("salary"), job.get("compensation")),
        "is_remote": is_remote,
        "workplace_type": "remote" if is_remote else "unknown",
        "location_eligibility": (
            "UNVERIFIED" if is_remote else "CHECK_LISTING"
        ),
    }