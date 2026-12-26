
"""Search enabled public job boards without saving manual search results."""

import csv
import html
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from src.collectors.greenhouse.fetch_jobs import fetch_jobs as fetch_greenhouse_jobs
from src.collectors.greenhouse.normalize_job import normalize_job as normalize_greenhouse_job
from src.collectors.lever.fetch_jobs import fetch_jobs as fetch_lever_jobs
from src.collectors.lever.normalize_job import normalize_job as normalize_lever_job
from src.collectors.workday.fetch_jobs import fetch_jobs as fetch_workday_jobs
from src.collectors.workday.normalize_job import normalize_job as normalize_workday_job
from src.collectors.ashby.fetch_jobs import fetch_jobs as fetch_ashby_jobs
from src.collectors.ashby.normalize_job import normalize_job as normalize_ashby_job
from src.collectors.workable.fetch_jobs import fetch_jobs as fetch_workable_jobs
from src.collectors.workable.normalize_job import normalize_job as normalize_workable_job
from src.collectors.recruitee.fetch_jobs import fetch_jobs as fetch_recruitee_jobs
from src.collectors.recruitee.normalize_job import normalize_job as normalize_recruitee_job
from src.collectors.personio.fetch_jobs import fetch_jobs as fetch_personio_jobs
from src.collectors.personio.normalize_job import normalize_job as normalize_personio_job
from src.collectors.rippling.fetch_jobs import fetch_jobs as fetch_rippling_jobs
from src.collectors.rippling.normalize_job import normalize_job as normalize_rippling_job
from src.collectors.hiretik.fetch_jobs import fetch_jobs as fetch_hiretik_jobs
from src.collectors.hiretik.normalize_job import normalize_job as normalize_hiretik_job

PROJECT_ROOT = Path(__file__).resolve().parents[2]
COMPANIES_FILE = PROJECT_ROOT / "data" / "companies.csv"

BOARD_SOURCES = {
    "workday",
    "greenhouse",
    "lever",
    "ashby",
    "workable",
    "recruitee",
    "personio",
    "rippling",
}
SUPPORTED_SOURCES = BOARD_SOURCES | {"hiretik"}
DEFAULT_SOURCES = sorted(SUPPORTED_SOURCES)
MAX_BOARDS_PER_SEARCH = 80
MAX_RESULTS_PER_BOARD = 150
MAX_WORKERS = 8
MAX_JOB_TITLES = 5
MAX_KEYWORDS = 20

TITLE_SYNONYMS = {
    ("software", "engineer"): [
        ("software", "developer"),
        ("software", "development", "engineer"),
        ("application", "developer"),
    ],
}

ALLOWED_SENIORITY = {
    "all",
    "internship",
    "entry",
    "junior",
    "mid",
    "senior",
    "lead",
    "manager",
    "director",
}

SENIORITY_PATTERNS = {
    "internship": r"\b(intern|internship|trainee)\b",
    "entry": r"\b(entry(?:[- ]level)?|graduate|new grad)\b",
    "junior": r"\b(junior|jr)\b",
    "mid": r"\b(mid(?:[- ]level)?|intermediate)\b",
    "senior": r"\b(senior|sr)\b",
    "lead": r"\b(lead|principal|staff)\b",
    "manager": r"\b(manager|management)\b",
    "director": r"\b(director|head of)\b",
}


def clean_job_titles(job_titles: list[str] | None) -> list[str]:
    """Clean and deduplicate selected job-title tags."""
    if isinstance(job_titles, str):
        job_titles = [job_titles]

    cleaned = []
    seen = set()

    for value in job_titles or []:
        title = " ".join(str(value or "").split())
        normalized = title.casefold()

        if title and normalized not in seen:
            cleaned.append(title)
            seen.add(normalized)

    if len(cleaned) > MAX_JOB_TITLES:
        raise ValueError(
            f"Select no more than {MAX_JOB_TITLES} job titles."
        )

    return cleaned


def clean_keywords(keywords: list[str] | None) -> list[str]:
    """Clean and deduplicate keyword filters."""
    if isinstance(keywords, str):
        keywords = [keywords]

    cleaned = []
    seen = set()

    for value in keywords or []:
        keyword = " ".join(str(value or "").split())
        normalized = keyword.casefold()

        if keyword and normalized not in seen:
            cleaned.append(keyword)
            seen.add(normalized)

    if len(cleaned) > MAX_KEYWORDS:
        raise ValueError(
            f"Select no more than {MAX_KEYWORDS} keywords."
        )

    return cleaned


def _matches_job_titles(
    job: dict[str, Any],
    job_titles: list[str],
) -> bool:
    """Match at least one selected tag against the job title."""
    if not job_titles:
        return True

    title = str(job.get("title") or "").casefold()

    return any(
        selected.casefold() in title
        for selected in job_titles
    )


def load_search_boards(sources: list[str]) -> list[dict[str, str]]:
    """Load enabled configured company boards for selected board-based sources."""
    selected = {source.strip().lower() for source in sources}
    unsupported = selected - SUPPORTED_SOURCES

    if unsupported:
        raise ValueError(
            "Unsupported sources: " + ", ".join(sorted(unsupported))
        )

    selected_boards = selected & BOARD_SOURCES

    if not selected_boards:
        return []

    with COMPANIES_FILE.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))

    boards = []

    for row in rows:
        source = (row.get("source_type") or "").strip().lower()

        if source not in selected_boards:
            continue

        if (row.get("enabled") or "").strip().lower() != "true":
            continue

        if source in {
            "greenhouse",
            "lever",
            "ashby",
            "workable",
            "recruitee",
            "personio",
            "rippling",
        } and not (row.get("board_token") or "").strip():
            continue

        if source == "workday" and not all(
            (row.get(field) or "").strip()
            for field in ("tenant", "site", "domain")
        ):
            continue

        boards.append({
            key: (value or "").strip()
            for key, value in row.items()
        })

    if len(boards) > MAX_BOARDS_PER_SEARCH:
        raise ValueError(
            f"This search includes {len(boards)} boards; the current safety "
            f"limit is {MAX_BOARDS_PER_SEARCH}. Narrow the selected sources "
            "or board list."
        )

    return boards


def _fetch_one(
    board: dict[str, str],
    query: str,
) -> list[dict[str, Any]]:
    """Fetch and normalize jobs from one company's board."""
    source = board["source_type"].lower()
    company = board["company_name"]
    token = board.get("board_token", "")

    if source == "workday":
        raw = fetch_workday_jobs(
            tenant=board["tenant"],
            site=board["site"],
            domain=board["domain"],
            limit=20,
            max_jobs=MAX_RESULTS_PER_BOARD,
            search_text=query,
            fetch_details=False,
        )

        return [
            normalize_workday_job(
                job,
                company_name=company,
                tenant=board["tenant"],
                site=board["site"],
                domain=board["domain"],
            )
            for job in raw
        ]

    if source == "greenhouse":
        jobs = [
            normalize_greenhouse_job(job)
            for job in fetch_greenhouse_jobs(token)
        ]

        for job in jobs:
            job["company"] = company

        return jobs

    if source == "lever":
        return [
            normalize_lever_job(job, company)
            for job in fetch_lever_jobs(token)
        ]

    if source == "ashby":
        return [
            normalize_ashby_job(job, company_name=company)
            for job in fetch_ashby_jobs(token)
        ]

    if source == "workable":
        return [
            normalize_workable_job(job, company_name=company)
            for job in fetch_workable_jobs(token)
        ]

    if source == "recruitee":
        return [
            normalize_recruitee_job(job, company_name=company)
            for job in fetch_recruitee_jobs(token)
        ]

    if source == "personio":
        return [
            normalize_personio_job(job, company_name=company)
            for job in fetch_personio_jobs(token)
        ]

    if source == "rippling":
        return [
            normalize_rippling_job(job, company_name=company)
            for job in fetch_rippling_jobs(token)
        ]

    return []


def _fetch_hiretik(query: str) -> list[dict[str, Any]]:
    """Fetch the global HireTik feed; it has no company board in companies.csv."""
    del query
    raw_jobs = fetch_hiretik_jobs()

    return [
        normalize_hiretik_job(job)
        for job in raw_jobs[:MAX_RESULTS_PER_BOARD * 5]
    ]


def _clean_text(value: Any) -> str:
    text = html.unescape(str(value or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip().lower()


def _tokenize(value: Any) -> list[str]:
    return re.findall(
        r"[a-z0-9]+(?:[+#.][a-z0-9+#.]*)?",
        _clean_text(value),
    )


def _score_job(job: dict[str, Any], query: str) -> int | None:
    query_terms = _tokenize(query)
    title_tokens = _tokenize(job.get("title"))
    title_terms = set(title_tokens)

    if not query_terms or not title_tokens:
        return None

    matched_terms = query_terms
    is_synonym = False

    if not all(term in title_terms for term in query_terms):
        alias = next(
            (
                candidate
                for candidate in TITLE_SYNONYMS.get(tuple(query_terms), [])
                if all(term in title_terms for term in candidate)
            ),
            None,
        )

        if alias is None:
            return None

        matched_terms = list(alias)
        is_synonym = True

    normalized_title = " ".join(title_tokens)
    normalized_match = " ".join(matched_terms)

    score = 80 if is_synonym else 100

    if normalized_title.startswith(normalized_match):
        score += 20
    elif normalized_match in normalized_title:
        score += 10

    score += max(
        0,
        15 - max(0, len(title_tokens) - len(matched_terms)) * 3,
    )

    description_terms = set(_tokenize(job.get("description")))
    score += min(
        sum(term in description_terms for term in set(matched_terms)) * 2,
        10,
    )

    return min(score, 145)


def _matches_query(job: dict[str, Any], query: str) -> bool:
    return _score_job(job, query) is not None


def _relevance_reason(job: dict[str, Any], query: str) -> str:
    query_terms = _tokenize(query)
    title_terms = set(_tokenize(job.get("title")))

    if all(term in title_terms for term in query_terms):
        description_terms = set(_tokenize(job.get("description")))

        if all(term in description_terms for term in query_terms):
            return "All search terms match the job title and description."

        return "All search terms match the job title."

    return "Job title matches a recognised synonym for your search."


def _matches_location(
    job: dict[str, Any],
    locations: list[str],
) -> bool:
    if not locations:
        return True

    job_location = _clean_text(job.get("location"))

    return any(
        location in job_location
        for location in locations
    )


def _searchable_job_text(job: dict[str, Any]) -> str:
    """Combine relevant job fields for keyword filtering."""
    fields = (
        "title",
        "company",
        "location",
        "description",
        "department",
        "employment_type",
        "workplace_type",
        "seniority",
    )

    return _clean_text(" ".join(
        str(job.get(field) or "")
        for field in fields
    ))


def _matches_keywords(
    job: dict[str, Any],
    include_keywords: list[str],
    exclude_keywords: list[str],
) -> bool:
    """Apply exclusions first, then require any included keyword."""
    searchable_text = _searchable_job_text(job)

    if any(
        keyword.casefold() in searchable_text
        for keyword in exclude_keywords
    ):
        return False

    if include_keywords and not any(
        keyword.casefold() in searchable_text
        for keyword in include_keywords
    ):
        return False

    return True


def _normalize_seniority(value: Any) -> str | None:
    """Convert common seniority labels into supported levels."""
    text = _clean_text(value)

    if not text:
        return None

    for level, pattern in SENIORITY_PATTERNS.items():
        if re.search(pattern, text):
            return level

    return None


def _matches_seniority(
    job: dict[str, Any],
    selected_seniority: str,
) -> bool:
    """Match seniority metadata, falling back to the job title."""
    if selected_seniority == "all":
        return True

    metadata_level = _normalize_seniority(job.get("seniority"))

    if metadata_level:
        return metadata_level == selected_seniority

    return (
        _normalize_seniority(job.get("title"))
        == selected_seniority
    )


def _fingerprint_text(value: Any) -> str:
    return re.sub(
        r"[^a-z0-9]+",
        " ",
        _clean_text(value),
    ).strip()


def _deduplication_key(job: dict[str, Any]) -> tuple[str, ...]:
    company = _fingerprint_text(job.get("company"))
    title = _fingerprint_text(job.get("title"))
    location = _fingerprint_text(job.get("location"))

    if company and title and location:
        return ("job", company, title, location)

    source = str(job.get("source") or "").lower()
    identifier = str(
        job.get("source_job_id") or job.get("url") or ""
    ).strip().lower()

    if source and identifier:
        return ("provider", source, identifier)

    return ("unidentified", str(id(job)))


def _deduplicate_jobs(
    jobs: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    unique = {}

    for job in jobs:
        key = _deduplication_key(job)
        existing = unique.get(key)

        if (
            existing is None
            or len(str(job.get("description") or ""))
            > len(str(existing.get("description") or ""))
        ):
            unique[key] = job

    return list(unique.values())


def search_jobs(
    query: str,
    *,
    locations: list[str] | None = None,
    job_titles: list[str] | None = None,
    seniority: str = "all",
    include_keywords: list[str] | None = None,
    exclude_keywords: list[str] | None = None,
    sources: list[str] | None = None,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, Any]:
    """Search selected sources; manual results are never persisted."""
    query = query.strip()

    if not query:
        raise ValueError("A search query is required.")

    selected_sources = [
        source.strip().lower()
        for source in (sources or DEFAULT_SOURCES)
    ]

    boards = load_search_boards(selected_sources)

    locations = [
        item.strip().lower()
        for item in (locations or [])
        if item.strip()
    ]

    selected_titles = clean_job_titles(job_titles)

    seniority = (seniority or "all").strip().lower()

    if seniority not in ALLOWED_SENIORITY:
        raise ValueError("Unsupported seniority level.")

    selected_include_keywords = clean_keywords(include_keywords)
    selected_exclude_keywords = clean_keywords(exclude_keywords)

    jobs: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    completed = 0

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = {
            executor.submit(_fetch_one, board, query): board
            for board in boards
        }

        if "hiretik" in selected_sources:
            futures[executor.submit(_fetch_hiretik, query)] = {
                "source_type": "hiretik",
                "company_name": "HireTik",
            }

        for future in as_completed(futures):
            board = futures[future]
            source = board["source_type"].lower()
            completed += 1

            try:
                board_jobs = future.result()

                for job in board_jobs:
                    score = _score_job(job, query)

                    if score is None:
                        continue

                    if not _matches_location(job, locations):
                        continue

                    if not _matches_job_titles(job, selected_titles):
                        continue

                    if not _matches_seniority(job, seniority):
                        continue

                    if not _matches_keywords(
                        job,
                        selected_include_keywords,
                        selected_exclude_keywords,
                    ):
                        continue

                    job["source"] = source
                    job["company"] = (
                        job.get("company") or board["company_name"]
                    )
                    job["relevance_score"] = score
                    job["relevance_reason"] = _relevance_reason(
                        job,
                        query,
                    )

                    jobs.append(job)

            except Exception as exc:
                errors.append({
                    "source": source,
                    "company": board["company_name"],
                    "message": str(exc)[:300],
                })

    ordered = sorted(
        _deduplicate_jobs(jobs),
        key=lambda item: (
            -item["relevance_score"],
            (item.get("title") or "").lower(),
        ),
    )

    total = len(ordered)
    items = ordered[offset:offset + limit]
    has_more = offset + limit < total

    return {
        "query": query,
        "locations": locations,
        "job_titles": selected_titles,
        "seniority": seniority,
        "include_keywords": selected_include_keywords,
        "exclude_keywords": selected_exclude_keywords,
        "sources": selected_sources,
        "boards_checked": completed,
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": items,
        "has_more": has_more,
        "next_offset": offset + limit if has_more else None,
        "truncated": has_more,
        "errors": errors,
        "stored": False,
        "note": "Manual search results are not saved to the jobs table.",
    }
