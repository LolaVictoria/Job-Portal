
"""Extract a best-effort job snapshot from a public job-posting URL."""

import ipaddress
import json
import socket
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

USER_AGENT = "JobSpacePortal/1.0 (+job-posting snapshot; contact: support)"
TIMEOUT = 15
MAX_REDIRECTS = 5
MAX_RESPONSE_BYTES = 5 * 1024 * 1024
CHUNK_SIZE = 64 * 1024


def _validate_public_url(url: str) -> str:
    """Reject malformed URLs and destinations resolving to non-public IPs."""
    parsed = urlparse(url)

    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Enter a valid public http or https job URL.")

    if parsed.username or parsed.password:
        raise ValueError("URLs containing login credentials are not allowed.")

    host = parsed.hostname.rstrip(".").lower()

    if (
        host in {"localhost", "localhost.localdomain"}
        or host.endswith((".localhost", ".local", ".internal"))
    ):
        raise ValueError("This URL does not point to a public website.")

    try:
        addresses = {
            item[4][0]
            for item in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
        }
    except socket.gaierror as exc:
        raise ValueError("The job website could not be reached.") from exc

    if not addresses:
        raise ValueError("The job website could not be reached.")

    for address in addresses:
        try:
            ip = ipaddress.ip_address(address)
        except ValueError as exc:
            raise ValueError("The job website returned an invalid IP address.") from exc

        if not ip.is_global:
            raise ValueError("This URL does not point to a public website.")

    return url


def _fetch_public_page(url: str) -> tuple[str, str]:
    """Fetch HTML while validating each redirect and limiting response size."""
    current = url

    with requests.Session() as session:
        session.trust_env = False

        for _ in range(MAX_REDIRECTS + 1):
            _validate_public_url(current)

            with session.get(
                current,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": "text/html,application/xhtml+xml",
                },
                timeout=TIMEOUT,
                allow_redirects=False,
                stream=True,
            ) as response:
                if response.is_redirect or response.is_permanent_redirect:
                    location = response.headers.get("Location")

                    if not location:
                        raise ValueError(
                            "The job website returned an invalid redirect."
                        )

                    current = urljoin(current, location)
                    continue

                response.raise_for_status()

                content_type = response.headers.get("Content-Type", "").lower()

                if "html" not in content_type:
                    raise ValueError(
                        "The URL did not return an HTML job posting."
                    )

                content_length = response.headers.get("Content-Length")

                if content_length:
                    try:
                        if int(content_length) > MAX_RESPONSE_BYTES:
                            raise ValueError(
                                "The job posting is too large to process."
                            )
                    except ValueError as exc:
                        if str(exc) == "The job posting is too large to process.":
                            raise
                        raise ValueError(
                            "The job website returned an invalid response size."
                        ) from exc

                chunks = []
                total_size = 0

                for chunk in response.iter_content(chunk_size=CHUNK_SIZE):
                    if not chunk:
                        continue

                    total_size += len(chunk)

                    if total_size > MAX_RESPONSE_BYTES:
                        raise ValueError(
                            "The job posting is too large to process."
                        )

                    chunks.append(chunk)

                encoding = response.encoding or "utf-8"
                html = b"".join(chunks).decode(encoding, errors="replace")

                return html, response.url

    raise ValueError("The job website redirected too many times.")


def _job_posting_jsonld(soup: BeautifulSoup) -> dict:
    """Find a JobPosting object inside JSON-LD, including nested graphs."""

    def walk(value):
        if isinstance(value, dict):
            kind = value.get("@type", [])
            kinds = kind if isinstance(kind, list) else [kind]

            if any(str(item).lower() == "jobposting" for item in kinds):
                return value

            for child in value.values():
                found = walk(child)

                if found:
                    return found

        elif isinstance(value, list):
            for child in value:
                found = walk(child)

                if found:
                    return found

        return None

    for script in soup.select('script[type="application/ld+json"]'):
        try:
            found = walk(json.loads(script.string or script.get_text()))

            if found:
                return found

        except (json.JSONDecodeError, TypeError):
            continue

    return {}


def _text(value) -> str:
    """Convert common JSON-LD values into readable text."""
    if isinstance(value, dict):
        return BeautifulSoup(
            str(value.get("text", "")),
            "html.parser",
        ).get_text(" ", strip=True)

    if isinstance(value, list):
        return ", ".join(
            filter(None, (_text(item) for item in value))
        )

    if value is None:
        return ""

    return str(value).strip()


def _get_company(data: dict, soup: BeautifulSoup) -> str:
    organization = data.get("hiringOrganization")

    if isinstance(organization, dict):
        company = _text(organization.get("name"))

        if company:
            return company

    site_name = soup.select_one('meta[property="og:site_name"]')

    return _text(site_name.get("content")) if site_name else ""


def _get_location(data: dict) -> str:
    locations = data.get("jobLocation") or []

    if isinstance(locations, dict):
        locations = [locations]

    if not isinstance(locations, list):
        return ""

    for item in locations:
        if not isinstance(item, dict):
            continue

        address = item.get("address", {})

        if isinstance(address, str):
            return _text(address)

        if not isinstance(address, dict):
            continue

        country = address.get("addressCountry")

        if isinstance(country, dict):
            country = country.get("name")

        parts = [
            _text(address.get("addressLocality")),
            _text(address.get("addressRegion")),
            _text(country),
        ]

        location = ", ".join(part for part in parts if part)

        if location:
            return location

    return ""


def extract_job_from_url(url: str) -> dict:
    """Return extracted fields and completeness metadata; never save anything."""
    html, final_url = _fetch_public_page(url)

    soup = BeautifulSoup(html, "html.parser")
    data = _job_posting_jsonld(soup)

    title = _text(data.get("title"))

    if not title:
        heading = soup.select_one("h1")
        title = heading.get_text(" ", strip=True) if heading else ""

    company = _get_company(data, soup)
    location = _get_location(data)

    description = _text(data.get("description"))

    if not description:
        node = soup.select_one(
            "[itemprop='description'], .job-description, "
            "#job-description, article"
        )
        description = node.get_text("\n", strip=True) if node else ""

    job_location_type = _text(data.get("jobLocationType")).upper()
    work_mode = "REMOTE" if "TELECOMMUTE" in job_location_type else ""

    fields = {
        "title": title,
        "company": company,
        "location": location,
        "description": description,
        "responsibilities": _text(data.get("responsibilities")),
        "qualifications": _text(data.get("qualifications")),
        "skills": _text(data.get("skills")),
        "experience_requirements": _text(data.get("experienceRequirements")),
        "education_requirements": _text(data.get("educationRequirements")),
        "employment_type": _text(data.get("employmentType")),
        "work_arrangement": work_mode,
        "salary": _text(data.get("baseSalary")),
        "application_url": _text(data.get("url")) or final_url,
        "source": urlparse(final_url).hostname or "external",
        "original_url": url,
        "final_url": final_url,
    }

    missing = [
        key
        for key in ("title", "company", "description")
        if not fields[key]
    ]

    return {
        "job": fields,
        "extraction_succeeded": not missing,
        "missing_fields": missing,
    }
