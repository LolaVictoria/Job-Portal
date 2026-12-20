
from src.search.manual_search import search_jobs
from src.storage.database import (
    get_due_user_alerts,
    save_alert_matches,
    get_pending_alert_email_matches,
    mark_alert_matches_emailed,
    record_alert_email_failure,
    complete_user_alert_run,
)
from src.notifications.send_email import send_email


def build_personal_alert_email(
    alert: dict,
    matches: list[dict],
) -> tuple[str, str]:
    """Build an email containing new matches for one personal alert."""
    alert_name = alert.get("name") or "Your job alert"
    subject = f"{alert_name}: {len(matches)} new matching jobs"

    lines = [
        f"Here are the latest jobs matching your alert: {alert_name}",
        "",
    ]

    for job in matches:
        lines.extend([
            f"Role: {job.get('title') or 'Untitled role'}",
            f"Company: {job.get('company') or 'Not specified'}",
            f"Location: {job.get('location') or 'Not specified'}",
            f"Apply: {job.get('url') or 'Link unavailable'}",
            "",
        ])

    lines.append(
        "You can view and manage your personal job alerts in Job Space Portal."
    )

    return subject, "\n".join(lines)


def process_scheduled_alerts():
    """Run due personal alerts using their own filters and email new matches."""
    alerts = get_due_user_alerts()

    if not alerts:
        print("No personal job alerts are due.")
        return

    print(f"Processing {len(alerts)} personal job alert(s).")

    for alert in alerts:
        alert_id = alert["id"]
        run_error = None
        pending_match_ids = []

        try:
            print(f"Running alert: {alert.get('name', alert_id)}")

            results = search_jobs(
                alert["query"],
                locations=alert.get("locations") or [],
                job_titles=alert.get("job_titles") or [],
                seniority=alert.get("seniority") or "all",
                include_keywords=alert.get("include_keywords") or [],
                exclude_keywords=alert.get("exclude_keywords") or [],
                sources=alert.get("sources") or [],
                limit=100,
                offset=0,
            )

            matching_jobs = results.get("items", [])

            new_matches = save_alert_matches(
                alert_id,
                matching_jobs,
            )

            print(
                f"Alert {alert_id}: "
                f"{len(matching_jobs)} job(s) matched its filters, "
                f"{new_matches} new match(es) saved."
            )

            # Include previously saved matches whose email delivery failed.
            pending_matches = get_pending_alert_email_matches(alert_id)
            pending_match_ids = [
                match["id"] for match in pending_matches
            ]

            if pending_matches:
                subject, body = build_personal_alert_email(
                    alert,
                    pending_matches,
                )

                try:
                    send_email(
                        subject,
                        body,
                        recipient=alert["user_email"],
                    )

                    mark_alert_matches_emailed(pending_match_ids)

                    print(
                        f"Sent {len(pending_matches)} match(es) "
                        f"to {alert['user_email']}."
                    )

                except Exception as email_error:
                    record_alert_email_failure(
                        pending_match_ids,
                        str(email_error),
                    )
                    raise

            search_errors = results.get("errors")
            if search_errors:
                run_error = str(search_errors)[:2000]

        except Exception as error:
            run_error = str(error)[:2000]
            print(f"Alert {alert_id} failed: {run_error}")

        finally:
            complete_user_alert_run(
                alert_id,
                error=run_error,
            )

    print("Personal job alert processing finished.")


if __name__ == "__main__":
    process_scheduled_alerts()
