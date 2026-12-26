
import csv
from pathlib import Path

from src.storage.database import initialize_database, save_jobs
from src.storage.preferences import (
    initialize_job_preferences_schema,
    save_job_metadata,
)

from src.collectors.greenhouse.fetch_jobs import (
    fetch_jobs as fetch_greenhouse_jobs,
)
from src.collectors.greenhouse.normalize_job import (
    normalize_job as normalize_greenhouse_job,
)

from src.collectors.lever.fetch_jobs import (
    fetch_jobs as fetch_lever_jobs,
)
from src.collectors.lever.normalize_job import (
    normalize_job as normalize_lever_job,
)

from src.collectors.hiretik.fetch_jobs import (
    fetch_jobs as fetch_hiretik_jobs,
    normalize_job as normalize_hiretik_job,
)

from src.collectors.workday.fetch_jobs import (
    fetch_jobs as fetch_workday_jobs,
)
from src.collectors.workday.normalize_job import (
    normalize_job as normalize_workday_job,
)

from src.collectors.ashby.fetch_jobs import (
    fetch_jobs as fetch_ashby_jobs,
)
from src.collectors.ashby.normalize_job import (
    normalize_job as normalize_ashby_job,
)

from src.collectors.workable.fetch_jobs import (
    fetch_jobs as fetch_workable_jobs,
)
from src.collectors.workable.normalize_job import (
    normalize_job as normalize_workable_job,
)

from src.collectors.recruitee.fetch_jobs import (
    fetch_jobs as fetch_recruitee_jobs,
)
from src.collectors.recruitee.normalize_jobs import (
    normalize_job as normalize_recruitee_job,
)

from src.collectors.personio.fetch_jobs import (
    fetch_jobs as fetch_personio_jobs,
)
from src.collectors.personio.normalize_jobs import (
    normalize_job as normalize_personio_job,
)

from src.collectors.rippling.fetch_jobs import (
    fetch_jobs as fetch_rippling_jobs,
)
from src.collectors.rippling.normalize_jobs import (
    normalize_job as normalize_rippling_job,
)


COMPANIES_FILE = Path(__file__).resolve().parents[1] / "data" / "companies.csv"


def load_companies():
    """Load enabled companies from the platform-managed registry."""
    with COMPANIES_FILE.open(encoding="utf-8-sig", newline="") as file:
        companies = list(csv.DictReader(file))

    return [
        company
        for company in companies
        if (company.get("enabled") or "").strip().lower() == "true"
    ]


def record_failure(failures: list[str], name: str, error) -> None:
    """Record a collection failure without stopping other companies."""
    message = f"{name}: {error}"
    failures.append(message)
    print(f"FAILED - {message}")


def process_jobs(
    jobs,
    source_label: str,
    failures: list[str],
    successful_collections: list[int],
) -> None:
    """
    Save normalized jobs globally.

    User-specific preferences are applied later in Discover and Personal
    Alerts, never during global collection.
    """
    successful_collections[0] += 1

    if not jobs:
        print("Jobs fetched: 0")
        print("New jobs saved: 0")
        return

    valid_jobs = [
        job for job in jobs
        if job
        and job.get("source")
        and job.get("source_job_id")
    ]

    if not valid_jobs:
        record_failure(
            failures,
            source_label,
            "Fetched jobs produced no valid normalized records.",
        )
        successful_collections[0] -= 1
        return

    new_count = save_jobs(valid_jobs)
    save_job_metadata(valid_jobs)

    print(f"Normalized jobs: {len(valid_jobs)}")
    print(f"New jobs saved: {new_count}")
    print(f"Previously saved or updated: {len(valid_jobs) - new_count}")


def main():
    initialize_database()
    initialize_job_preferences_schema()

    companies = load_companies()
    failures = []
    successful_collections = [0]

    print(f"Enabled companies in registry: {len(companies)}")

    # Greenhouse and Lever
    for company in companies:
        source_type = (company.get("source_type") or "").strip().lower()
        company_name = (company.get("company_name") or "").strip()
        board_token = (company.get("board_token") or "").strip()

        if source_type not in ("greenhouse", "lever"):
            continue

        if not board_token:
            record_failure(
                failures,
                company_name or source_type,
                "Missing board token.",
            )
            continue

        print(f"\nChecking {company_name} ({source_type})")

        try:
            if source_type == "greenhouse":
                raw_jobs = fetch_greenhouse_jobs(board_token)
                normalized_jobs = [
                    normalize_greenhouse_job(job) for job in raw_jobs
                ]
            else:
                raw_jobs = fetch_lever_jobs(board_token)
                normalized_jobs = [
                    normalize_lever_job(job, company_name)
                    for job in raw_jobs
                ]

            print(f"Jobs fetched: {len(raw_jobs)}")
            process_jobs(
                normalized_jobs,
                company_name,
                failures,
                successful_collections,
            )

        except Exception as error:
            record_failure(failures, company_name, error)

    # HireTik
    print("\nChecking HireTik")

    try:
        raw_jobs = fetch_hiretik_jobs()
        normalized_jobs = [
            normalize_hiretik_job(job) for job in raw_jobs
        ]

        print(f"Jobs fetched: {len(raw_jobs)}")
        process_jobs(
            normalized_jobs,
            "HireTik",
            failures,
            successful_collections,
        )

    except Exception as error:
        record_failure(failures, "HireTik", error)

    # Workday employers
    for company in companies:
        if (company.get("source_type") or "").strip().lower() != "workday":
            continue

        company_name = (company.get("company_name") or "").strip()
        tenant = (company.get("tenant") or "").strip()
        site = (company.get("site") or "").strip()
        domain = (company.get("domain") or "").strip()

        try:
            raw_jobs = fetch_workday_jobs(
                tenant=tenant,
                site=site,
                domain=domain,
            )

            normalized_jobs = [
                normalize_workday_job(
                    job,
                    company_name=company_name,
                    tenant=tenant,
                    site=site,
                    domain=domain,
                )
                for job in raw_jobs
            ]

            print(f"\nChecking {company_name} (workday)")
            print(f"Jobs fetched: {len(raw_jobs)}")
            process_jobs(
                normalized_jobs,
                company_name,
                failures,
                successful_collections,
            )

        except Exception as error:
            record_failure(failures, company_name, error)

    # Ashby employers
    for company in companies:
        if (company.get("source_type") or "").strip().lower() != "ashby":
            continue

        company_name = (company.get("company_name") or "").strip()
        board_token = (company.get("board_token") or "").strip()

        if not board_token:
            record_failure(
                failures,
                company_name or "Ashby",
                "Missing Ashby board token.",
            )
            continue

        print(f"\nChecking {company_name} (ashby)")

        try:
            raw_jobs = fetch_ashby_jobs(board_token)
            normalized_jobs = [
                normalize_ashby_job(job, company_name)
                for job in raw_jobs
            ]

            print(f"Jobs fetched: {len(raw_jobs)}")
            process_jobs(
                normalized_jobs,
                company_name,
                failures,
                successful_collections,
            )

        except Exception as error:
            record_failure(failures, company_name, error)

    # Workable employers
    for company in companies:
        if (company.get("source_type") or "").strip().lower() != "workable":
            continue

        company_name = (company.get("company_name") or "").strip()
        board_token = (company.get("board_token") or "").strip()

        if not board_token:
            record_failure(
                failures,
                company_name or "Workable",
                "Missing Workable board token.",
            )
            continue

        print(f"\nChecking {company_name} (workable)")

        try:
            raw_jobs = fetch_workable_jobs(board_token)
            normalized_jobs = [
                normalize_workable_job(job, company_name)
                for job in raw_jobs
            ]

            print(f"Jobs fetched: {len(raw_jobs)}")
            process_jobs(
                normalized_jobs,
                company_name,
                failures,
                successful_collections,
            )

        except Exception as error:
            record_failure(failures, company_name, error)

    # Recruitee employers
    for company in companies:
        if (company.get("source_type") or "").strip().lower() != "recruitee":
            continue

        company_name = (company.get("company_name") or "").strip()
        board_token = (company.get("board_token") or "").strip()

        if not board_token:
            record_failure(
                failures,
                company_name or "Recruitee",
                "Missing Recruitee board token.",
            )
            continue

        print(f"\nChecking {company_name} (recruitee)")

        try:
            raw_jobs = fetch_recruitee_jobs(board_token)
            normalized_jobs = [
                normalize_recruitee_job(job, company_name)
                for job in raw_jobs
            ]

            print(f"Jobs fetched: {len(raw_jobs)}")
            process_jobs(
                normalized_jobs,
                company_name,
                failures,
                successful_collections,
            )

        except Exception as error:
            record_failure(failures, company_name, error)

    # Personio employers
    for company in companies:
        if (company.get("source_type") or "").strip().lower() != "personio":
            continue

        company_name = (company.get("company_name") or "").strip()
        board_token = (company.get("board_token") or "").strip()
        careers_url = (company.get("careers_url") or "").strip()

        if not board_token:
            record_failure(
                failures,
                company_name or "Personio",
                "Missing Personio board token.",
            )
            continue

        print(f"\nChecking {company_name} (personio)")

        try:
            raw_jobs = fetch_personio_jobs(board_token)
            normalized_jobs = [
                normalize_personio_job(
                    job,
                    company_name=company_name,
                    careers_url=careers_url,
                )
                for job in raw_jobs
            ]

            print(f"Jobs fetched: {len(raw_jobs)}")
            process_jobs(
                normalized_jobs,
                company_name,
                failures,
                successful_collections,
            )

        except Exception as error:
            record_failure(failures, company_name, error)

    # Rippling employers
    for company in companies:
        if (company.get("source_type") or "").strip().lower() != "rippling":
            continue

        company_name = (company.get("company_name") or "").strip()
        board_token = (company.get("board_token") or "").strip()

        if not board_token:
            record_failure(
                failures,
                company_name or "Rippling",
                "Missing Rippling token.",
            )
            continue

        print(f"\nChecking {company_name} (rippling)")

        try:
            raw_jobs = fetch_rippling_jobs(board_token)
            normalized_jobs = [
                normalize_rippling_job(job, company_name)
                for job in raw_jobs
            ]

            print(f"Jobs fetched: {len(raw_jobs)}")
            process_jobs(
                normalized_jobs,
                company_name,
                failures,
                successful_collections,
            )

        except Exception as error:
            record_failure(failures, company_name, error)

    # Final collection report
    print("\n" + "=" * 50)
    print("JOB COLLECTION SUMMARY")
    print("=" * 50)

    print(f"Successful collections: {successful_collections[0]}")

    if failures:
        print(f"Collection failures: {len(failures)}")

        for failure in failures:
            print(f"- {failure}")

    if successful_collections[0] == 0:
        print("All collection tasks failed.")
        raise SystemExit(1)

    if failures:
        print("Collection completed with partial failures.")
    else:
        print("All collection tasks completed successfully.")


if __name__ == "__main__":
    main()
