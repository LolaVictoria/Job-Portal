"""Normalize Workable jobs into the shared job format."""


def normalize_job(job: dict, company_name: str) -> dict:
    """Convert a Workable posting into our standard job model."""
    locations = []
    for item in job.get("locations") or []:
        if isinstance(item, dict):
            parts = (item.get("city"), item.get("region"), item.get("country"))
            location = ", ".join(str(part).strip() for part in parts if part)
        else:
            location = str(item).strip()
        if location and location not in locations:
            locations.append(location)

    if not locations:
        parts = (job.get("city"), job.get("state"), job.get("country"))
        location = ", ".join(str(part).strip() for part in parts if part)
        if location:
            locations.append(location)

    remote_value = job.get("telecommuting") is True
    location = " | ".join(locations) or "Location unspecified"
    url = job.get("application_url") or job.get("url") or ""
    return {
        "source": "workable",
        "source_job_id": str(job.get("shortcode") or job.get("id") or url),
        "company": company_name,
        "title": job.get("title") or "",
        "location": location,
        "url": url,
        "apply_url": url,
        "description": job.get("description") or job.get("description_plain") or "",
        "department": job.get("department") or "",
        "employment_type": job.get("employment_type") or "",
        "published_at": job.get("published_on") or job.get("created_at"),
        "is_remote": remote_value,
        "workplace_type": "remote" if remote_value else "unknown",
        "location_eligibility": "UNVERIFIED" if remote_value else "CHECK_LISTING",
    }
