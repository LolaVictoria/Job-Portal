"""Normalize HireTik listings into the shared job format."""


def normalize_job(job: dict) -> dict:
    """Convert a HireTik listing into our standard job model."""
    offices = job.get("offices") or []
    location_parts = [
        job.get("work_arrangement"),
        *offices,
        job.get("country"),
        job.get("geo_restriction"),
    ]
    location = ", ".join(
        dict.fromkeys(
            str(part).strip()
            for part in location_parts
            if part and str(part).strip()
        )
    )
    url = job.get("apply_url") or job.get("url") or ""
    return {
        "source": "hiretik",
        "source_job_id": str(job.get("id") or url),
        "company": job.get("company_name") or "Unknown",
        "title": job.get("title") or "",
        "location": location or "Location unspecified",
        "url": url,
        "apply_url": url,
        "description": (
            job.get("description")
            or job.get("description_plain")
            or job.get("description_snippet")
            or ""
        ),
        "seniority": job.get("seniority") or "",
        "geo_restriction": job.get("geo_restriction") or "",
        "visa_sponsorship": job.get("visa_sponsorship"),
        "is_remote": str(job.get("work_arrangement") or "").lower() == "remote",
        "workplace_type": job.get("work_arrangement") or "unknown",
        "location_eligibility": "UNVERIFIED" if job.get("geo_restriction") else "CHECK_LISTING",
    }
