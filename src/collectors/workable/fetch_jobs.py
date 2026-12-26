
"""Fetch public jobs, including full posting details, from a Workable board."""

import requests

BASE_URL = "https://apply.workable.com/api/v1/widget/accounts"


def fetch_jobs(board_token: str) -> list[dict]:
    """Return published jobs with available descriptions and details."""
    url = f"{BASE_URL}/{board_token}"

    response = requests.get(
        url,
        params={"details": "true"},
        headers={"User-Agent": "PersonalJobAlerts/1.0"},
        timeout=30,
    )
    response.raise_for_status()

    data = response.json()

    if not isinstance(data, dict):
        raise ValueError("Unexpected Workable jobs response format")

    jobs = data.get("jobs", [])

    if not isinstance(jobs, list):
        raise ValueError("Unexpected Workable jobs list format")

    return jobs
