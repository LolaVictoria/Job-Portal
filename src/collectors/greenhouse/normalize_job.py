
"""normalize public job listings from a Greenhouse job board into a consistent job model."""

BASE_URL = "https://boards-api.greenhouse.io/v1/boards"


###################################
# Normalization and validation
####################################
def normalize_job(job: dict) -> dict:
    """Convert a raw Greenhouse job into our standard job format."""
    return {
        "source": "greenhouse",
        "source_job_id": str(job.get("id") or job.get("absolute_url") or ""),
        "company": job.get("company_name") or "Unknown",
        "title": job.get("title") or "",
        "location": (job.get("location") or {}).get("name") or "Location unspecified",
        "url": job.get("absolute_url") or "",
        "description": job.get("content") or "",
        "updated_at": job.get("updated_at"),
    }