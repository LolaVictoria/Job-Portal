
"""Fetch public Rippling jobs, including individual posting details."""

import warnings

import requests


BASE_URL = "https://api.rippling.com/platform/api/ats/v1/board"


def fetch_jobs(board_token: str) -> list[dict]:
    """Return published jobs enriched with available posting details."""
    board_url = f"{BASE_URL}/{board_token}/jobs"

    headers = {
        "User-Agent": "PersonalJobAlerts/1.0",
        "Accept": "application/json",
    }

    with requests.Session() as session:
        response = session.get(
            board_url,
            headers=headers,
            timeout=30,
        )
        response.raise_for_status()

        jobs = response.json()

        if not isinstance(jobs, list):
            raise ValueError("Unexpected Rippling jobs response format")

        # Cache details by UUID so duplicate location listings do not
        # cause repeated requests for the same posting.
        details_cache = {}

        for job in jobs:
            if not isinstance(job, dict):
                continue

            job_uuid = job.get("uuid")

            if not job_uuid:
                continue

            if job_uuid not in details_cache:
                detail_url = f"{board_url}/{job_uuid}"

                try:
                    detail_response = session.get(
                        detail_url,
                        headers=headers,
                        timeout=30,
                    )
                    detail_response.raise_for_status()

                    detail_data = detail_response.json()

                    if not isinstance(detail_data, dict):
                        raise ValueError(
                            "Unexpected Rippling job detail format"
                        )

                    # Some responses wrap the posting in a job or data key.
                    detail_record = detail_data.get("job")
                    if not isinstance(detail_record, dict):
                        detail_record = detail_data.get("data")

                    if not isinstance(detail_record, dict):
                        detail_record = detail_data

                    details_cache[job_uuid] = {
                        **detail_data,
                        **detail_record,
                    }

                except (requests.RequestException, ValueError) as exc:
                    warnings.warn(
                        f"Could not fetch Rippling details for "
                        f"{job_uuid}: {exc}",
                        RuntimeWarning,
                    )
                    details_cache[job_uuid] = {}

            # Preserve the listing fields and enrich them with details.
            job.update(details_cache[job_uuid])

        return jobs
