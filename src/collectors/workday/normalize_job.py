
"""Normalize Workday postings into the shared job format."""


def normalize_job(
    job: dict,
    company_name="NVIDIA",
    tenant="nvidia",
    site="NVIDIAExternalCareerSite",
    domain="wd5.myworkdayjobs.com",
) -> dict:
    """Convert a Workday listing and its detail response into a common job."""
    posting_info = job.get("jobPostingInfo") or {}

    if not isinstance(posting_info, dict):
        posting_info = {}

    job_ids = job.get("bulletFields") or []
    external_path = job.get("externalPath", "")

    url = (
        f"https://{tenant}.{domain}/en-US/{site}{external_path}"
        if external_path
        else ""
    )

    def first_value(*values):
        for value in values:
            if value is not None and str(value).strip():
                return value
        return ""

    description = first_value(
        posting_info.get("jobDescription"),
        job.get("jobDescription"),
        job.get("description"),
    )

    title = first_value(
        posting_info.get("title"),
        job.get("title"),
    )

    location = first_value(
        posting_info.get("location"),
        job.get("locationsText"),
    )

    return {
        "source": "workday",
        "source_job_id": str(
            job_ids[0] if job_ids else external_path
        ),
        "company": company_name,
        "title": title,
        "location": location,
        "url": first_value(
            posting_info.get("externalUrl"),
            url,
        ),
        "description": description,
        "employment_type": first_value(
            posting_info.get("timeType"),
            job.get("timeType"),
        ),
        "published_at": first_value(
            posting_info.get("startDate"),
            job.get("postedOn"),
        ),
    }
