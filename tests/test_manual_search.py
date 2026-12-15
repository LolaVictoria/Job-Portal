from src.search import manual_search


def test_loads_only_enabled_supported_boards():
    workday = manual_search.load_search_boards(["workday"])
    greenhouse = manual_search.load_search_boards(["greenhouse"])
    lever = manual_search.load_search_boards(["lever"])

    assert len(workday) == 47
    assert len(greenhouse) == 19
    assert len(lever) == 1
    assert all(row["enabled"].lower() == "true" for row in workday)


def test_search_returns_results_without_persisting(monkeypatch):
    board = {
        "source_type": "greenhouse",
        "company_name": "Example Co",
        "board_token": "example",
    }
    monkeypatch.setattr(manual_search, "load_search_boards", lambda sources: [board])
    monkeypatch.setattr(
        manual_search,
        "_fetch_one",
        lambda board, query: [{
            "source": "greenhouse",
            "source_job_id": "123",
            "company": "Example Co",
            "title": "Junior Backend Engineer",
            "location": "Remote",
            "url": "https://example.test/job/123",
            "description": "Build backend services",
        }],
    )

    result = manual_search.search_jobs("backend engineer", sources=["greenhouse"])

    assert result["total"] == 1
    assert result["items"][0]["source_job_id"] == "123"
    assert result["stored"] is False
    assert result["errors"] == []


def test_search_filters_nonmatching_results(monkeypatch):
    board = {
        "source_type": "lever",
        "company_name": "Example Co",
        "board_token": "example",
    }
    monkeypatch.setattr(manual_search, "load_search_boards", lambda sources: [board])
    monkeypatch.setattr(
        manual_search,
        "_fetch_one",
        lambda board, query: [{
            "source": "lever",
            "source_job_id": "456",
            "company": "Example Co",
            "title": "Senior Product Designer",
            "location": "London",
            "url": "https://example.test/job/456",
            "description": "Design product experiences",
        }],
    )

    result = manual_search.search_jobs("backend engineer", sources=["lever"])
    assert result["total"] == 0



def test_exact_title_ranks_above_longer_title():
    exact = manual_search._score_job(
        {"title": "Software Engineer"},
        "software engineer",
    )

    longer = manual_search._score_job(
        {"title": "Backend Product Software Engineer"},
        "software engineer",
    )

    assert exact is not None
    assert longer is not None
    assert exact > longer


def test_query_phrase_at_start_ranks_higher():
    starts_with_query = manual_search._score_job(
        {"title": "Software Engineer, Developer Tooling"},
        "software engineer",
    )

    query_in_middle = manual_search._score_job(
        {"title": "Backend Product Software Engineer"},
        "software engineer",
    )

    assert starts_with_query is not None
    assert query_in_middle is not None
    assert starts_with_query > query_in_middle


def test_description_alone_cannot_qualify_job():
    score = manual_search._score_job(
        {
            "title": "Corporate Accounting Manager",
            "description": "We need a software engineer.",
        },
        "software engineer",
    )

    assert score is None


def test_software_developer_synonym_is_recognised():
    score = manual_search._score_job(
        {"title": "Backend Software Developer"},
        "software engineer",
    )

    assert score is not None
    assert score > 0


def test_software_development_engineer_synonym_is_recognised():
    score = manual_search._score_job(
        {"title": "Software Development Engineer"},
        "software engineer",
    )

    assert score is not None


def test_application_developer_synonym_is_recognised():
    score = manual_search._score_job(
        {"title": "Application Developer"},
        "software engineer",
    )

    assert score is not None


def test_direct_match_ranks_above_synonym():
    direct = manual_search._score_job(
        {"title": "Software Engineer"},
        "software engineer",
    )

    synonym = manual_search._score_job(
        {"title": "Software Developer"},
        "software engineer",
    )

    assert direct is not None
    assert synonym is not None
    assert direct > synonym


def test_deduplicates_same_company_title_and_location():
    jobs = [
        {
            "company": "Example Co",
            "title": "Software Engineer",
            "location": "Remote - USA",
            "source": "greenhouse",
            "source_job_id": "123",
            "description": "Build software.",
        },
        {
            "company": "Example Co",
            "title": "Software Engineer",
            "location": "Remote USA",
            "source": "lever",
            "source_job_id": "456",
            "description": "Build software applications and services.",
        },
    ]

    result = manual_search._deduplicate_jobs(jobs)

    assert len(result) == 1
    assert result[0]["source_job_id"] == "456"


def test_preserves_jobs_with_different_locations():
    jobs = [
        {
            "company": "Example Co",
            "title": "Software Engineer",
            "location": "London",
            "source": "greenhouse",
            "source_job_id": "123",
        },
        {
            "company": "Example Co",
            "title": "Software Engineer",
            "location": "New York",
            "source": "greenhouse",
            "source_job_id": "456",
        },
    ]

    result = manual_search._deduplicate_jobs(jobs)

    assert len(result) == 2


def test_search_returns_correct_page(monkeypatch):
    board = {
        "source_type": "greenhouse",
        "company_name": "Example Co",
        "board_token": "example",
    }

    jobs = [
        {
            "source": "greenhouse",
            "source_job_id": str(i),
            "company": "Example Co",
            "title": "Software Engineer",
            "location": f"Location {i}",
            "url": f"https://example.test/job/{i}",
            "description": "Build software services.",
        }
        for i in range(1, 6)
    ]

    monkeypatch.setattr(manual_search, "load_search_boards", lambda sources: [board])
    monkeypatch.setattr(manual_search, "_fetch_one", lambda board, query: jobs)

    result = manual_search.search_jobs(
        "software engineer",
        sources=["greenhouse"],
        limit=2,
        offset=2,
    )

    assert result["total"] == 5
    assert len(result["items"]) == 2
    assert [job["source_job_id"] for job in result["items"]] == ["3", "4"]
    assert result["has_more"] is True
    assert result["next_offset"] == 4


def test_search_returns_no_next_page_when_results_are_exhausted(monkeypatch):
    board = {
        "source_type": "greenhouse",
        "company_name": "Example Co",
        "board_token": "example",
    }

    jobs = [
        {
            "source": "greenhouse",
            "source_job_id": "1",
            "company": "Example Co",
            "title": "Software Engineer",
            "location": "Remote",
            "url": "https://example.test/job/1",
            "description": "Build software services.",
        }
    ]

    monkeypatch.setattr(manual_search, "load_search_boards", lambda sources: [board])
    monkeypatch.setattr(manual_search, "_fetch_one", lambda board, query: jobs)

    result = manual_search.search_jobs(
        "software engineer",
        sources=["greenhouse"],
        limit=2,
        offset=0,
    )

    assert len(result["items"]) == 1
    assert result["has_more"] is False
    assert result["next_offset"] is None
