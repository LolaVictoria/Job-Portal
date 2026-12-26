
"""Fetch public Workday jobs, including full posting descriptions."""

import warnings

import requests


def fetch_jobs(
    tenant="nvidia",
    site="NVIDIAExternalCareerSite",
    domain="wd5.myworkdayjobs.com",
    limit=20,
    max_jobs=500,
    search_text="",
):
    """Fetch job listings and enrich them with available posting details."""
    base_url = f"https://{tenant}.{domain}"
    jobs_url = f"{base_url}/wday/cxs/{tenant}/{site}/jobs"

    jobs = []
    offset = 0
    total = None

    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "User-Agent": "PersonalJobAlerts/1.0",
    }

    with requests.Session() as session:
        while offset < max_jobs:
            page_size = min(limit, max_jobs - offset)

            response = session.post(
                jobs_url,
                json={
                    "appliedFacets": {},
                    "limit": page_size,
                    "offset": offset,
                    "searchText": search_text,
                },
                headers=headers,
                timeout=30,
            )
            response.raise_for_status()

            data = response.json()
            batch = data.get("jobPostings", [])

            if not batch:
                break

            if total is None:
                total = data.get("total")

            jobs.extend(batch)
            offset += len(batch)

            if total is not None and offset >= total:
                break

            if len(batch) < page_size:
                break

        # Workday's listing endpoint provides summaries. Fetch each
        # posting's detail endpoint to obtain its full description.
        for job in jobs:
            external_path = job.get("externalPath")

            if not external_path:
                continue

            detail_url = (
                f"{base_url}/wday/cxs/{tenant}/{site}{external_path}"
            )

            try:
                detail_response = session.get(
                    detail_url,
                    headers=headers,
                    timeout=30,
                )
                detail_response.raise_for_status()

                detail_data = detail_response.json()
                posting_info = detail_data.get("jobPostingInfo") or {}

                if isinstance(posting_info, dict):
                    job["jobPostingInfo"] = posting_info

                    description = posting_info.get("jobDescription")
                    if description:
                        job["jobDescription"] = description

                    # Preserve other useful detail fields without
                    # overwriting the original listing identifiers.
                    for key, value in posting_info.items():
                        if value not in (None, ""):
                            job.setdefault(key, value)

            except (requests.RequestException, ValueError) as exc:
                warnings.warn(
                    f"Could not fetch Workday details for "
                    f"{external_path}: {exc}",
                    RuntimeWarning,
                )

    return jobs
