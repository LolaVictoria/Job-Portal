
"""Storage helpers for user-specific job preferences and search filters."""

from src.storage.database import get_connection, _require_user_id
import re
from difflib import SequenceMatcher



MAX_KEYWORDS = 20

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


JOB_METADATA_COLUMNS = {
    "apply_url": "TEXT NOT NULL DEFAULT ''",
    "description": "TEXT NOT NULL DEFAULT ''",
    "department": "TEXT NOT NULL DEFAULT ''",
    "employment_type": "TEXT NOT NULL DEFAULT ''",
    "workplace_type": "TEXT NOT NULL DEFAULT 'unknown'",
    "is_remote": "BOOLEAN NOT NULL DEFAULT FALSE",
    "published_at": "TEXT NOT NULL DEFAULT ''",
    "seniority": "TEXT NOT NULL DEFAULT ''",
    "geo_restriction": "TEXT NOT NULL DEFAULT ''",
    "visa_sponsorship": "TEXT NOT NULL DEFAULT ''",
    "commitment": "TEXT NOT NULL DEFAULT ''",
    "location_eligibility": "TEXT NOT NULL DEFAULT 'CHECK_LISTING'",
}


def initialize_job_preferences_schema() -> None:
    """Apply additive schema changes without altering existing user data."""
    with get_connection() as connection:
        for column, definition in JOB_METADATA_COLUMNS.items():
            connection.execute(
                f"ALTER TABLE jobs ADD COLUMN IF NOT EXISTS {column} {definition}"
            )

        connection.execute("""
            CREATE TABLE IF NOT EXISTS user_preferences (
                user_id BIGINT PRIMARY KEY
                    REFERENCES users(id) ON DELETE CASCADE,
                include_keywords TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
                exclude_keywords TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
                created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)

        connection.execute("""
            ALTER TABLE scheduled_alerts
            ADD COLUMN IF NOT EXISTS job_titles TEXT[]
            NOT NULL DEFAULT ARRAY[]::TEXT[]
        """)

        connection.execute("""
            ALTER TABLE scheduled_alerts
            ADD COLUMN IF NOT EXISTS seniority TEXT
            NOT NULL DEFAULT 'all'
        """)

        connection.execute("""
            ALTER TABLE scheduled_alerts
            ADD COLUMN IF NOT EXISTS include_keywords TEXT[]
            NOT NULL DEFAULT ARRAY[]::TEXT[]
        """)

        connection.execute("""
            ALTER TABLE scheduled_alerts
            ADD COLUMN IF NOT EXISTS exclude_keywords TEXT[]
            NOT NULL DEFAULT ARRAY[]::TEXT[]
        """)


def clean_tags(values: list[str] | None) -> list[str]:
    """Trim tags and remove case-insensitive duplicates while preserving order."""
    if isinstance(values, str):
        values = [values]

    result = []
    seen = set()

    for value in values or []:
        tag = " ".join(str(value or "").split())
        normalized = tag.casefold()

        if tag and normalized not in seen:
            result.append(tag)
            seen.add(normalized)

    return result


def clean_keywords(values: list[str] | None) -> list[str]:
    """Clean keywords and enforce the maximum keyword count."""
    keywords = clean_tags(values)

    if len(keywords) > MAX_KEYWORDS:
        raise ValueError(
            f"Select no more than {MAX_KEYWORDS} keywords in each keyword field."
        )

    return keywords


def clean_seniority(value: str | None) -> str:
    """Normalize and validate a seniority filter."""
    seniority = str(value or "all").strip().lower()

    if seniority not in ALLOWED_SENIORITY:
        raise ValueError(
            "Unsupported seniority. Choose all, internship, entry, junior, "
            "mid, senior, lead, manager, or director."
        )

    return seniority


def get_user_preferences(user_id: int) -> dict:
    """Get legacy shared include/exclude keyword preferences."""
    user_id = _require_user_id(user_id)

    with get_connection() as connection:
        row = connection.execute("""
            SELECT include_keywords, exclude_keywords
            FROM user_preferences
            WHERE user_id = %s
        """, (user_id,)).fetchone()

    if not row:
        return {
            "include_keywords": [],
            "exclude_keywords": [],
        }

    return {
        "include_keywords": row["include_keywords"] or [],
        "exclude_keywords": row["exclude_keywords"] or [],
    }


def update_user_preferences(
    user_id: int,
    include_keywords: list[str],
    exclude_keywords: list[str],
) -> dict:
    """Replace legacy shared include/exclude keyword preferences."""
    user_id = _require_user_id(user_id)

    include_values = clean_keywords(include_keywords)
    exclude_values = clean_keywords(exclude_keywords)

    with get_connection() as connection:
        row = connection.execute("""
            INSERT INTO user_preferences (
                user_id, include_keywords, exclude_keywords
            )
            VALUES (%s, %s, %s)
            ON CONFLICT (user_id) DO UPDATE SET
                include_keywords = EXCLUDED.include_keywords,
                exclude_keywords = EXCLUDED.exclude_keywords,
                updated_at = CURRENT_TIMESTAMP
            RETURNING include_keywords, exclude_keywords
        """, (
            user_id,
            include_values,
            exclude_values,
        )).fetchone()

    return {
        "include_keywords": row["include_keywords"] or [],
        "exclude_keywords": row["exclude_keywords"] or [],
    }


def matches_user_preferences(
    job: dict,
    include_keywords: list[str] | None = None,
    exclude_keywords: list[str] | None = None,
) -> bool:
    """Apply legacy shared keyword preferences; exclusions take priority."""
    include_values = clean_tags(include_keywords)
    exclude_values = clean_tags(exclude_keywords)

    searchable_text = " ".join(
        str(job.get(field) or "")
        for field in (
            "title",
            "company",
            "location",
            "description",
            "department",
        )
    ).casefold()

    if any(
        keyword.casefold() in searchable_text
        for keyword in exclude_values
    ):
        return False

    if include_values and not any(
        keyword.casefold() in searchable_text
        for keyword in include_values
    ):
        return False

    return True



def list_user_jobs(
    user_id: int,
    *,
    q: str | None = None,
    location: str | None = None,
    source: str | None = None,
    date_from=None,
    date_to=None,
    seniority: str = "all",
    exclude_keywords: list[str] | None = None,
    limit: int = 25,
    offset: int = 0,
) -> dict:
    """Return paginated jobs after applying the requested feed filters."""
    user_id = _require_user_id(user_id)

    allowed_seniority = {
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

    seniority = (seniority or "all").strip().lower()

    if seniority not in allowed_seniority:
        raise ValueError("Invalid seniority filter.")

    cleaned_exclusions = []
    seen_keywords = set()

    for keyword in exclude_keywords or []:
        cleaned = str(keyword).strip()
        normalized = cleaned.casefold()

        if cleaned and normalized not in seen_keywords:
            seen_keywords.add(normalized)
            cleaned_exclusions.append(cleaned)

        if len(cleaned_exclusions) >= 20:
            break

    conditions = []
    params = []

    if q:
        conditions.append("(title ILIKE %s OR company ILIKE %s)")
        pattern = f"%{q}%"
        params.extend([pattern, pattern])

    if location:
        conditions.append("location ILIKE %s")
        params.append(f"%{location}%")

    if source:
        conditions.append("source = %s")
        params.append(source.strip().lower())

    if date_from:
        conditions.append("created_at >= %s")
        params.append(date_from)

    if date_to:
        conditions.append("created_at < (%s::date + INTERVAL '1 day')")
        params.append(date_to)

    searchable = """
        LOWER(CONCAT_WS(
            ' ',
            title,
            company,
            location,
            description,
            department,
            employment_type,
            workplace_type,
            seniority
        ))
    """

    if cleaned_exclusions:
        conditions.append(
            f"""
            NOT EXISTS (
                SELECT 1
                FROM UNNEST(%s::TEXT[]) AS keyword(value)
                WHERE POSITION(
                    LOWER(keyword.value) IN {searchable}
                ) > 0
            )
            """
        )
        params.append(cleaned_exclusions)

    seniority_title_patterns = {
        "internship": ["%intern%", "%trainee%"],
        "entry": ["%entry%", "%graduate%", "%new grad%"],
        "junior": ["%junior%", "%jr.%"],
        "mid": ["%mid-level%", "%mid level%", "%intermediate%"],
        "senior": ["%senior%", "%sr.%"],
        "lead": ["%lead%", "%principal%", "%staff%"],
        "manager": ["%manager%", "%management%"],
        "director": ["%director%", "%head of%"],
    }

    if seniority != "all":
        title_patterns = seniority_title_patterns[seniority]
        pattern_conditions = " OR ".join(
            ["title ILIKE %s"] * len(title_patterns)
        )

        conditions.append(
            f"""
            (
                LOWER(TRIM(COALESCE(seniority, ''))) = %s
                OR (
                    (seniority IS NULL OR TRIM(seniority) = '')
                    AND ({pattern_conditions})
                )
            )
            """
        )
        params.append(seniority)
        params.extend(title_patterns)

    where_clause = (
        f"WHERE {' AND '.join(conditions)}"
        if conditions
        else ""
    )

    safe_limit = max(1, min(int(limit), 100))
    safe_offset = max(0, int(offset))

    with get_connection() as connection:
        total_row = connection.execute(
            f"SELECT COUNT(*) AS total FROM jobs {where_clause}",
            params,
        ).fetchone()

        rows = connection.execute(
            f"""
            SELECT
                id,
                source,
                source_job_id,
                company,
                title,
                location,
                url,
                latest_url,
                created_at,
                notification_status,
                apply_url,
                description,
                department,
                employment_type,
                workplace_type,
                is_remote,
                published_at,
                seniority,
                geo_restriction,
                visa_sponsorship,
                commitment,
                location_eligibility
            FROM jobs
            {where_clause}
            ORDER BY created_at DESC
            LIMIT %s OFFSET %s
            """,
            [
                *params,
                safe_limit,
                safe_offset,
            ],
        ).fetchall()

    return {
        "items": [dict(row) for row in rows],
        "total": total_row["total"],
        "limit": safe_limit,
        "offset": safe_offset,
    }

def save_job_metadata(jobs: list[dict]) -> None:
    """Update available metadata without erasing existing useful values."""
    unique = {}

    for job in jobs or []:
        source = str(job.get("source") or "").strip().lower()
        source_job_id = str(job.get("source_job_id") or "").strip()

        if not source or not source_job_id:
            continue

        workplace_value = job.get("workplace_type")
        workplace_type = (
            str(workplace_value).strip().lower()
            if workplace_value
            else None
        )

        is_remote = job.get("is_remote")
        if is_remote is None and workplace_type:
            is_remote = workplace_type == "remote"

        location_eligibility = job.get("location_eligibility")

        unique[(source, source_job_id)] = {
            "source": source,
            "source_job_id": source_job_id,
            "apply_url": str(
                job.get("apply_url") or job.get("url") or ""
            ).strip() or None,
            "description": str(job.get("description") or "").strip() or None,
            "department": str(job.get("department") or "").strip() or None,
            "employment_type": str(
                job.get("employment_type") or ""
            ).strip() or None,
            "workplace_type": (
                workplace_type
                if workplace_type and workplace_type != "unknown"
                else None
            ),
            "is_remote": (
                bool(is_remote) if is_remote is not None else None
            ),
            "published_at": str(
                job.get("published_at")
                or job.get("posted_on")
                or job.get("updated_at")
                or ""
            ).strip() or None,
            "seniority": str(job.get("seniority") or "").strip() or None,
            "geo_restriction": str(
                job.get("geo_restriction") or ""
            ).strip() or None,
            "visa_sponsorship": str(
                job.get("visa_sponsorship") or ""
            ).strip() or None,
            "commitment": str(job.get("commitment") or "").strip() or None,
            "location_eligibility": (
                str(location_eligibility).strip().upper()
                if location_eligibility
                else None
            ),
        }

    if not unique:
        return

    rows = list(unique.values())
    columns = list(rows[0].keys())

    arrays = [
        [row[column] for row in rows]
        for column in columns
    ]

    types = ["TEXT[]"] * len(columns)
    types[7] = "BOOLEAN[]"

    unnest = ", ".join(f"%s::{item}" for item in types)
    aliases = ", ".join(columns)

    metadata_columns = [
        "apply_url",
        "description",
        "department",
        "employment_type",
        "workplace_type",
        "is_remote",
        "published_at",
        "seniority",
        "geo_restriction",
        "visa_sponsorship",
        "commitment",
        "location_eligibility",
    ]

    assignments = ", ".join(
        f"{column} = COALESCE(incoming.{column}, existing.{column})"
        for column in metadata_columns
    )

    with get_connection() as connection:
        connection.execute(f"""
            UPDATE jobs AS existing
            SET {assignments}
            FROM UNNEST({unnest}) AS incoming({aliases})
            WHERE existing.source = incoming.source
              AND existing.source_job_id = incoming.source_job_id
        """, tuple(arrays))


def create_user_alert_with_titles(
    user_id: int,
    name: str,
    query: str,
    locations: list[str],
    job_titles: list[str],
    sources: list[str],
    frequency: str = "daily",
    seniority: str = "all",
    include_keywords: list[str] | None = None,
    exclude_keywords: list[str] | None = None,
) -> dict:
    """Create a personal alert with its own search filters."""
    user_id = _require_user_id(user_id)

    clean_name = " ".join(str(name or "").split())
    clean_query = " ".join(str(query or "").split())
    clean_locations = clean_tags(locations)
    clean_titles = clean_tags(job_titles)
    clean_sources = [
        item.lower()
        for item in clean_tags(sources)
    ]
    clean_frequency = str(frequency or "daily").strip().lower()
    clean_level = clean_seniority(seniority)
    clean_includes = clean_keywords(include_keywords)
    clean_excludes = clean_keywords(exclude_keywords)

    if not clean_name or not clean_query:
        raise ValueError("An alert name and search query are required.")

    if len(clean_locations) > 10:
        raise ValueError("Select no more than 10 job locations.")

    if len(clean_titles) > 5:
        raise ValueError("Select no more than 5 job titles.")

    if not clean_sources:
        raise ValueError("Select at least one job source.")

    if clean_frequency not in {"daily", "weekly"}:
        raise ValueError("Frequency must be daily or weekly.")

    with get_connection() as connection:
        row = connection.execute("""
            INSERT INTO scheduled_alerts (
                user_id,
                name,
                query,
                locations,
                job_titles,
                sources,
                frequency,
                seniority,
                include_keywords,
                exclude_keywords,
                next_run_at
            )
            VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                CURRENT_TIMESTAMP
            )
            RETURNING *
        """, (
            user_id,
            clean_name,
            clean_query,
            clean_locations,
            clean_titles,
            clean_sources,
            clean_frequency,
            clean_level,
            clean_includes,
            clean_excludes,
        )).fetchone()

    return dict(row)


def update_user_alert_with_titles(
    alert_id: int,
    user_id: int,
    *,
    name: str | None = None,
    query: str | None = None,
    locations: list[str] | None = None,
    job_titles: list[str] | None = None,
    sources: list[str] | None = None,
    frequency: str | None = None,
    is_active: bool | None = None,
    seniority: str | None = None,
    include_keywords: list[str] | None = None,
    exclude_keywords: list[str] | None = None,
) -> dict | None:
    """Update an alert while preserving filters that were not supplied."""
    user_id = _require_user_id(user_id)

    with get_connection() as connection:
        current = connection.execute("""
            SELECT *
            FROM scheduled_alerts
            WHERE id = %s AND user_id = %s
        """, (
            alert_id,
            user_id,
        )).fetchone()

        if not current:
            return None

        new_name = " ".join(
            str(name if name is not None else current["name"]).split()
        )
        new_query = " ".join(
            str(query if query is not None else current["query"]).split()
        )
        new_locations = clean_tags(
            locations if locations is not None else current["locations"]
        )
        new_titles = clean_tags(
            job_titles if job_titles is not None else current["job_titles"]
        )
        new_sources = [
            item.lower()
            for item in clean_tags(
                sources if sources is not None else current["sources"]
            )
        ]
        new_frequency = str(
            frequency if frequency is not None else current["frequency"]
        ).strip().lower()
        new_active = (
            current["is_active"]
            if is_active is None
            else bool(is_active)
        )
        new_seniority = clean_seniority(
            seniority if seniority is not None else current["seniority"]
        )
        new_includes = clean_keywords(
            include_keywords
            if include_keywords is not None
            else current["include_keywords"]
        )
        new_excludes = clean_keywords(
            exclude_keywords
            if exclude_keywords is not None
            else current["exclude_keywords"]
        )

        if not new_name or not new_query:
            raise ValueError("An alert name and search query are required.")

        if len(new_locations) > 10:
            raise ValueError("Select no more than 10 job locations.")

        if len(new_titles) > 5:
            raise ValueError("Select no more than 5 job titles.")

        if not new_sources:
            raise ValueError("Select at least one job source.")

        if new_frequency not in {"daily", "weekly"}:
            raise ValueError("Frequency must be daily or weekly.")

        row = connection.execute("""
            UPDATE scheduled_alerts
            SET
                name = %s,
                query = %s,
                locations = %s,
                job_titles = %s,
                sources = %s,
                frequency = %s,
                is_active = %s,
                seniority = %s,
                include_keywords = %s,
                exclude_keywords = %s,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = %s AND user_id = %s
            RETURNING *
        """, (
            new_name,
            new_query,
            new_locations,
            new_titles,
            new_sources,
            new_frequency,
            new_active,
            new_seniority,
            new_includes,
            new_excludes,
            alert_id,
            user_id,
        )).fetchone()

    return dict(row) if row else None




def find_jobs_for_personal_alert(alert: dict) -> list[dict]:
    """Find relevant jobs in Neon using occupation-aware title matching."""

    import re
    from difflib import SequenceMatcher

    query = " ".join(str(alert.get("query") or "").casefold().split())

    if not query:
        return []

    locations = [
        item.casefold()
        for item in clean_tags(alert.get("locations"))
    ]
    job_titles = [
        item.casefold()
        for item in clean_tags(alert.get("job_titles"))
    ]
    sources = [
        item.casefold()
        for item in clean_tags(alert.get("sources"))
    ]
    include_keywords = [
        item.casefold()
        for item in clean_keywords(alert.get("include_keywords"))
    ]
    exclude_keywords = [
        item.casefold()
        for item in clean_keywords(alert.get("exclude_keywords"))
    ]

    seniority = clean_seniority(alert.get("seniority"))

    # Equivalent occupational terms used across different industries.
    phrase_aliases = [
        (r"\bhuman\s+resources\b", "hr"),
        (r"\bback[- ]end\b", "backend"),
        (r"\bserver[- ]side\b", "backend"),
        (r"\bfront[- ]end\b", "frontend"),
        (r"\bclient[- ]side\b", "frontend"),
        (r"\bbusiness\s+development\b", "sales"),
        (r"\bproduct\s+owner\b", "product manager"),
        (r"\bcustomer\s+service\b", "customer support"),
        (r"\btalent\s+acquisition\b", "recruitment"),
        (r"\bpeople\s+operations\b", "hr"),
        (r"\bpeople\s+and\s+culture\b", "hr"),
        (r"\bfinancial\s+accountant\b", "accountant"),
        (r"\baccounting\s+professional\b", "accountant"),
    ]

    # Shared terms for common occupational variations.
    word_aliases = {
        "developer": {"developer", "engineer", "programmer"},
        "engineer": {"developer", "engineer", "programmer"},
        "programmer": {"developer", "engineer", "programmer"},
        "accountant": {"accountant", "accounting"},
        "accounting": {"accountant", "accounting"},
        "hr": {"hr", "human"},
        "sales": {"sales", "selling"},
        "recruiter": {"recruiter", "recruitment"},
        "recruitment": {"recruiter", "recruitment"},
        "designer": {"designer", "design"},
        "analyst": {"analyst", "analysis"},
        "administrator": {"administrator", "admin"},
        "admin": {"administrator", "admin"},
    }

    ignored_words = {
        "a", "an", "and", "or", "the", "of", "for",
        "to", "in", "on", "with", "at", "by",
    }

    def normalize_text(value: str) -> str:
        text = str(value or "").casefold()

        for pattern, replacement in phrase_aliases:
            text = re.sub(pattern, replacement, text)

        return " ".join(re.findall(r"[a-z0-9]+", text))

    def normalize_word(word: str) -> str:
        if len(word) > 5 and word.endswith("ies"):
            return word[:-3] + "y"

        if len(word) > 5 and word.endswith("ing"):
            return word[:-3]

        if len(word) > 4 and word.endswith("ed"):
            return word[:-2]

        if len(word) > 4 and word.endswith("es"):
            return word[:-2]

        if len(word) > 3 and word.endswith("s"):
            return word[:-1]

        return word

    def equivalent_words(word: str) -> set[str]:
        word = normalize_word(word)
        aliases = word_aliases.get(word, {word})

        return {
            normalize_word(alias)
            for alias in aliases
        }

    def words_match(query_word: str, title_words: set[str]) -> bool:
        accepted_words = equivalent_words(query_word)

        for title_word in title_words:
            normalized_title_word = normalize_word(title_word)

            if normalized_title_word in accepted_words:
                return True

            if len(query_word) >= 6 and len(title_word) >= 6:
                if SequenceMatcher(
                    None,
                    query_word,
                    title_word,
                ).ratio() >= 0.90:
                    return True

        return False

    query_words = [
        word
        for word in normalize_text(query).split()
        if word not in ignored_words
    ]

    if not query_words:
        return []

    def calculate_relevance(job: dict) -> int:
        title_words = set(
            normalize_text(job.get("title")).split()
        )

        if not title_words:
            return 0

        matched_words = sum(
            words_match(word, title_words)
            for word in query_words
        )

        total_words = len(query_words)
        title_ratio = matched_words / total_words

        # The job title must provide evidence for the search.
        if total_words == 1 and matched_words == 0:
            return 0

        if total_words > 1 and title_ratio < 1:
            return 0

        normalized_title = normalize_text(job.get("title"))
        normalized_query = normalize_text(query)

        score = 80

        if normalized_query in normalized_title:
            score = 100
        elif normalized_title.startswith(normalized_query):
            score = 95

        return score

    seniority_patterns = {
        "internship": r"\b(intern|internship|trainee)\b",
        "entry": r"\b(entry|entry level|graduate|new grad)\b",
        "junior": r"\b(junior|jr)\b",
        "mid": r"\b(mid|mid level|intermediate)\b",
        "senior": r"\b(senior|sr)\b",
        "lead": r"\b(lead|principal|staff)\b",
        "manager": r"\b(manager|management)\b",
        "director": r"\b(director|head of)\b",
    }

    with get_connection() as connection:
        rows = connection.execute("""
            SELECT
                source,
                source_job_id,
                company,
                title,
                location,
                url,
                latest_url,
                apply_url,
                description,
                department,
                employment_type,
                workplace_type,
                seniority,
                is_remote,
                published_at,
                geo_restriction,
                visa_sponsorship,
                commitment,
                location_eligibility
            FROM jobs
            ORDER BY created_at DESC
        """).fetchall()

    matching_jobs = []
    seen = set()

    for row in rows:
        job = dict(row)

        source = str(job.get("source") or "").casefold()
        title = str(job.get("title") or "").casefold()
        location = str(job.get("location") or "").casefold()

        searchable_text = " ".join(
            str(job.get(field) or "")
            for field in (
                "title",
                "company",
                "location",
                "description",
                "department",
                "employment_type",
                "workplace_type",
                "seniority",
            )
        ).casefold()

        if sources and source not in sources:
            continue

        if job_titles:
            title_words = set(re.findall(r"[a-z0-9]+", title))

            title_aliases = {
                "developer": {"developer", "engineer", "programmer"},
                "engineer": {"developer", "engineer", "programmer"},
                "programmer": {"developer", "engineer", "programmer"},
            }

            def matches_selected_title(selected):
                selected_words = re.findall(r"[a-z0-9]+", selected)

                return bool(selected_words) and all(
                    title_aliases.get(word, {word}) & title_words
                    for word in selected_words
                )

            if not any(matches_selected_title(selected) for selected in job_titles):
                continue

        if locations and not any(
            selected in location
            for selected in locations
        ):
            continue

        if any(
            keyword in searchable_text
            for keyword in exclude_keywords
        ):
            continue

        if include_keywords and not any(
            keyword in searchable_text
            for keyword in include_keywords
        ):
            continue

        if seniority != "all":
            metadata_seniority = str(
                job.get("seniority") or ""
            ).strip().casefold()

            if metadata_seniority:
                if metadata_seniority != seniority:
                    continue
            else:
                pattern = seniority_patterns.get(seniority)

                if pattern and not re.search(pattern, title):
                    continue

        score = calculate_relevance(job)

        if score == 0:
            continue

        unique_key = (
            source,
            str(job.get("source_job_id") or ""),
        )

        if unique_key in seen:
            continue

        seen.add(unique_key)

        job["url"] = (
            job.get("apply_url")
            or job.get("latest_url")
            or job.get("url")
            or ""
        )

        job["relevance_score"] = score
        matching_jobs.append(job)

    matching_jobs.sort(
        key=lambda job: (
            -job["relevance_score"],
            str(job.get("title") or "").casefold(),
        )
    )

    return matching_jobs
