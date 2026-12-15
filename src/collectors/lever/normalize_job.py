def normalize_job(job: dict, company_name: str) -> dict:
    """Convert a Lever posting into our standard job format."""
    categories = job.get("categories") or {}

    return {
        "source": "lever",
        "source_job_id": str(job.get("id") or job.get("hostedUrl") or ""),
        "company": company_name,
        "title": job.get("text") or "",
        "location": categories.get("location") or "Not specified",
        "url": job.get("hostedUrl") or "",
        "description": job.get("descriptionPlain") or job.get("description") or "",
        "workplace_type": (job.get("workplaceType") or "unknown").lower(),
        "commitment": categories.get("commitment") or "",
    }