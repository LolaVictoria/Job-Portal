import json

import pytest

from src.storage import database


class FakeCursor:
    def __init__(self, row):
        self.row = row

    def fetchone(self):
        return self.row


class FakeConnection:
    def __init__(self):
        self.params = None
        self.query = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def execute(self, query, params=None):
        self.query = query
        self.params = params

        return FakeCursor({
            "description": params[6],
            "snapshot": params[18],
            "snapshot_complete": params[19],
            "missing_fields": params[20],
        })


@pytest.fixture
def mock_saved_job_database(monkeypatch):
    connection = FakeConnection()

    monkeypatch.setattr(
        database,
        "get_connection",
        lambda: connection,
    )

    monkeypatch.setattr(
        database,
        "_require_user_id",
        lambda user_id: user_id,
    )

    return connection


def create_test_job(description, source="greenhouse", **extra):
    job = {
        "title": "Software Engineer",
        "company": "Example Company",
        "location": "Remote",
        "description": description,
        "source": source,
        "url": "https://example.com/jobs/123",
    }

    job.update(extra)
    return job


def test_full_description_creates_complete_snapshot(
    mock_saved_job_database,
):
    job = create_test_job(
        "A complete job description with responsibilities and requirements."
    )

    result = database.create_saved_job(
        job,
        user_id=1,
    )

    snapshot = json.loads(result["snapshot"])

    assert snapshot["description_type"] == "full"
    assert snapshot["description"] == job["description"]
    assert result["snapshot_complete"] is True
    assert result["missing_fields"] == []


def test_hiretik_snippet_is_preserved_but_snapshot_is_incomplete(
    mock_saved_job_database,
):
    snippet = "A short preview of the job description."

    job = create_test_job(
        snippet,
        source="hiretik",
        description_type="snippet",
    )

    result = database.create_saved_job(
        job,
        user_id=1,
    )

    snapshot = json.loads(result["snapshot"])

    assert snapshot["description"] == snippet
    assert snapshot["description_type"] == "snippet"
    assert result["snapshot_complete"] is False
    assert "description" in result["missing_fields"]


def test_missing_description_creates_incomplete_snapshot(
    mock_saved_job_database,
):
    job = create_test_job("")

    result = database.create_saved_job(
        job,
        user_id=1,
    )

    snapshot = json.loads(result["snapshot"])

    assert snapshot["description"] == ""
    assert snapshot["description_type"] == "missing"
    assert result["snapshot_complete"] is False
    assert "description" in result["missing_fields"]
