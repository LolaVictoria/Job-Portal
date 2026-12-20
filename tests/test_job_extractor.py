
import json
from unittest.mock import MagicMock

import pytest

from src.services import job_extractor


def test_rejects_non_http_url():
    with pytest.raises(ValueError, match="valid public"):
        job_extractor._validate_public_url("file:///etc/passwd")


def test_rejects_localhost():
    with pytest.raises(ValueError, match="public website"):
        job_extractor._validate_public_url("http://localhost/jobs")


def test_rejects_private_ip(monkeypatch):
    monkeypatch.setattr(
        job_extractor.socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (None, None, None, None, ("127.0.0.1", 0))
        ],
    )

    with pytest.raises(ValueError, match="public website"):
        job_extractor._validate_public_url("https://example.com/jobs")


def test_accepts_public_ip(monkeypatch):
    monkeypatch.setattr(
        job_extractor.socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (None, None, None, None, ("93.184.216.34", 0))
        ],
    )

    result = job_extractor._validate_public_url(
        "https://example.com/jobs"
    )

    assert result == "https://example.com/jobs"


def test_rejects_url_credentials():
    with pytest.raises(ValueError, match="credentials"):
        job_extractor._validate_public_url(
            "https://user:password@example.com/jobs"
        )


def test_extracts_job_from_jsonld(monkeypatch):
    html = """
    <html>
      <head>
        <script type="application/ld+json">
        {
          "@context": "https://schema.org",
          "@type": "JobPosting",
          "title": "Backend Engineer",
          "description": "<p>Build backend services.</p>",
          "hiringOrganization": {
            "@type": "Organization",
            "name": "Example Company"
          },
          "jobLocation": {
            "address": {
              "addressLocality": "Berlin",
              "addressCountry": {
                "name": "Germany"
              }
            }
          },
          "employmentType": "FULL_TIME",
          "url": "https://example.com/apply"
        }
        </script>
      </head>
    </html>
    """

    monkeypatch.setattr(
        job_extractor,
        "_fetch_public_page",
        lambda url: (html, "https://example.com/jobs/123"),
    )

    result = job_extractor.extract_job_from_url(
        "https://example.com/jobs/123"
    )

    job = result["job"]

    assert result["extraction_succeeded"] is True
    assert result["missing_fields"] == []
    assert job["title"] == "Backend Engineer"
    assert job["company"] == "Example Company"
    assert job["location"] == "Berlin, Germany"
    assert job["employment_type"] == "FULL_TIME"
    assert job["application_url"] == "https://example.com/apply"


def test_extracts_fallback_html_fields(monkeypatch):
    html = """
    <html>
      <head>
        <meta property="og:site_name" content="Example Company">
      </head>
      <body>
        <h1>Software Engineer</h1>
        <div class="job-description">
          Build and maintain software.
        </div>
      </body>
    </html>
    """

    monkeypatch.setattr(
        job_extractor,
        "_fetch_public_page",
        lambda url: (html, url),
    )

    result = job_extractor.extract_job_from_url(
        "https://example.com/jobs/123"
    )

    assert result["job"]["title"] == "Software Engineer"
    assert result["job"]["company"] == "Example Company"
    assert "Build and maintain software." in result["job"]["description"]
    assert result["extraction_succeeded"] is True


def test_reports_missing_required_fields(monkeypatch):
    monkeypatch.setattr(
        job_extractor,
        "_fetch_public_page",
        lambda url: ("<html><body></body></html>", url),
    )

    result = job_extractor.extract_job_from_url(
        "https://example.com/jobs/123"
    )

    assert result["extraction_succeeded"] is False
    assert set(result["missing_fields"]) == {
        "title",
        "company",
        "description",
    }


def test_handles_malformed_jsonld(monkeypatch):
    html = """
    <html>
      <head>
        <script type="application/ld+json">
        {invalid json}
        </script>
      </head>
      <body>
        <h1>Product Designer</h1>
      </body>
    </html>
    """

    monkeypatch.setattr(
        job_extractor,
        "_fetch_public_page",
        lambda url: (html, url),
    )

    result = job_extractor.extract_job_from_url(
        "https://example.com/jobs/123"
    )

    assert result["job"]["title"] == "Product Designer"
    assert result["extraction_succeeded"] is False


def test_rejects_oversized_content_length(monkeypatch):
    class FakeResponse:
        headers = {
            "Content-Type": "text/html",
            "Content-Length": str(
                job_extractor.MAX_RESPONSE_BYTES + 1
            ),
        }
        url = "https://example.com/jobs/123"
        is_redirect = False
        is_permanent_redirect = False

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def raise_for_status(self):
            pass

    class FakeSession:
        trust_env = True

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def get(self, *args, **kwargs):
            return FakeResponse()

    monkeypatch.setattr(
        job_extractor.requests,
        "Session",
        FakeSession,
    )
    monkeypatch.setattr(
        job_extractor,
        "_validate_public_url",
        lambda url: url,
    )

    with pytest.raises(ValueError, match="too large"):
        job_extractor._fetch_public_page(
            "https://example.com/jobs/123"
        )


def test_rejects_non_html_response(monkeypatch):
    class FakeResponse:
        headers = {"Content-Type": "application/pdf"}
        url = "https://example.com/jobs/123"
        is_redirect = False
        is_permanent_redirect = False

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def raise_for_status(self):
            pass

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def get(self, *args, **kwargs):
            return FakeResponse()

    monkeypatch.setattr(
        job_extractor.requests,
        "Session",
        FakeSession,
    )
    monkeypatch.setattr(
        job_extractor,
        "_validate_public_url",
        lambda url: url,
    )

    with pytest.raises(ValueError, match="HTML"):
        job_extractor._fetch_public_page(
            "https://example.com/jobs/123"
        )
