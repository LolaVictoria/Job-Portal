from src.search import manual_search


def test_all_nine_sources_are_supported():
    assert manual_search.SUPPORTED_SOURCES == {
        "workday", "greenhouse", "lever", "ashby", "workable",
        "recruitee", "personio", "rippling", "hiretik",
    }


def test_hiretik_is_not_loaded_as_a_company_board(monkeypatch):
    monkeypatch.setattr(manual_search, "COMPANIES_FILE", None)
    assert manual_search.load_search_boards(["hiretik"]) == []


def test_workable_normalizer_maps_standard_fields():
    from src.collectors.workable.normalize_job import normalize_job

    job = normalize_job({
        "shortcode": "abc123",
        "title": "Software Engineer",
        "locations": [{"city": "London", "country": "UK"}],
        "application_url": "https://example.test/apply",
        "description": "<p>Build services</p>",
        "telecommuting": True,
    }, "Example")

    assert job["source"] == "workable"
    assert job["source_job_id"] == "abc123"
    assert job["company"] == "Example"
    assert job["title"] == "Software Engineer"
    assert job["url"] == "https://example.test/apply"
    assert job["is_remote"] is True


def test_recruitee_normalizer_handles_location_object():
    from src.collectors.recruitee.normalize_job import normalize_job

    job = normalize_job({
        "id": 123,
        "title": "Backend Engineer",
        "location": {"city": "Amsterdam", "country": "Netherlands"},
        "careers_url": "https://example.test/jobs/123",
    }, "Example")

    assert job["location"] == "Amsterdam, Netherlands"
    assert job["source_job_id"] == "123"


def test_personio_normalizer_handles_xml_position():
    from src.collectors.personio.normalize_job import normalize_job

    job = normalize_job({
        "id": "p-1",
        "name": "Software Engineer",
        "office": "Berlin",
        "jobDescriptions": "Build APIs",
    }, "Example")

    assert job["title"] == "Software Engineer"
    assert job["location"] == "Berlin"
    assert job["description"] == "Build APIs"


def test_rippling_normalizer_handles_nested_location():
    from src.collectors.rippling.normalize_job import normalize_job

    job = normalize_job({
        "id": "r-1",
        "title": "Platform Engineer",
        "location": {"city": "Toronto", "country": "Canada"},
        "job_url": "https://example.test/r-1",
    }, "Example")

    assert job["location"] == "Toronto, Canada"
    assert job["source_job_id"] == "r-1"


def test_hiretik_normalizer_uses_company_from_listing():
    from src.collectors.hiretik.normalize_job import normalize_job

    job = normalize_job({
        "id": 77,
        "company_name": "Example",
        "title": "Software Engineer",
        "apply_url": "https://example.test/77",
        "work_arrangement": "Remote",
    })

    assert job["source"] == "hiretik"
    assert job["company"] == "Example"
    assert job["url"] == "https://example.test/77"
