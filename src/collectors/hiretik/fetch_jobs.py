
"""Fetch and normalize jobs from HireTik's public API."""

import requests

BASE_URL = "https://hiretik.com/api/v1/jobs"
PER_PAGE = 100
MAX_PAGES = 5


def fetch_jobs(max_pages: int = MAX_PAGES) -> list[dict]:
    """Fetch up to 500 jobs, using pagination."""
    jobs = []

    for page in range(1, max_pages + 1):
        response = requests.get(
            BASE_URL,
            params={"page": page, "per_page": PER_PAGE},
            timeout=30,
        )
        response.raise_for_status()

        data = response.json()

        if not isinstance(data, dict):
            raise ValueError("Unexpected HireTik response format")

        page_jobs = data.get("jobs", [])

        if not isinstance(page_jobs, list):
            raise ValueError("Unexpected HireTik jobs response format")

        if not page_jobs:
            break

        jobs.extend(page_jobs)

        if len(page_jobs) < PER_PAGE:
            break

    return jobs


def normalize_job(job: dict) -> dict:
    """Convert a HireTik listing into our standard job format."""
    offices = job.get("offices") or []

    if not isinstance(offices, list):
        offices = [offices]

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

    description_snippet = (
        job.get("description_snippet") or ""
    ).strip()

    return {
        "source": "hiretik",
        "source_job_id": str(job.get("id") or ""),
        "company": job.get("company_name") or "Unknown",
        "title": job.get("title") or "",
        "location": location or "Location unspecified",
        "url": job.get("apply_url") or "",
        "description": description_snippet,
        "description_type": (
            "snippet" if description_snippet else "missing"
        ),
        "seniority": job.get("seniority") or "",
        "geo_restriction": job.get("geo_restriction") or "",
        "visa_sponsorship": job.get("visa_sponsorship"),
        "employment_type": job.get("employment_type") or "",
        "salary": (
            f'{job.get("salary_currency") or ""} '
            f'{job.get("salary_min") or ""}'
            f' - {job.get("salary_max") or ""}'
        ).strip(),
    }


if __name__ == "__main__":
    raw_jobs = fetch_jobs()
    normalized_jobs = [normalize_job(job) for job in raw_jobs]

    print(f"Jobs fetched: {len(normalized_jobs)}")
    print("Sample:", normalized_jobs[0] if normalized_jobs else "No jobs found")
