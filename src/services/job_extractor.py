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


def _validate_public_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Enter a valid public http or https job URL.")
    host = parsed.hostname.rstrip(".").lower()
    if host in {"localhost", "localhost.localdomain"} or host.endswith((".localhost", ".local", ".internal")):
        raise ValueError("This URL does not point to a public website.")
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(host, None)}
    except socket.gaierror as exc:
        raise ValueError("The job website could not be reached.") from exc
    for address in addresses:
        ip = ipaddress.ip_address(address)
        if not ip.is_global:
            raise ValueError("This URL does not point to a public website.")
    return url


def _fetch_public_page(url: str) -> tuple[str, str]:
    current = url
    for _ in range(MAX_REDIRECTS + 1):
        _validate_public_url(current)
        response = requests.get(
            current,
            headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"},
            timeout=TIMEOUT,
            allow_redirects=False,
        )
        if response.is_redirect or response.is_permanent_redirect:
            location = response.headers.get("Location")
            if not location:
                raise ValueError("The job website returned an invalid redirect.")
            current = urljoin(current, location)
            continue
        response.raise_for_status()
        content_type = response.headers.get("Content-Type", "").lower()
        if "html" not in content_type:
            raise ValueError("The URL did not return an HTML job posting.")
        return response.text, response.url
    raise ValueError("The job website redirected too many times.")


def _job_posting_jsonld(soup: BeautifulSoup) -> dict:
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
    if isinstance(value, dict):
        return BeautifulSoup(value.get("text", ""), "html.parser").get_text(" ", strip=True)
    if isinstance(value, list):
        return ", ".join(filter(None, (_text(item) for item in value)))
    return str(value).strip() if value is not None else ""


def extract_job_from_url(url: str) -> dict:
    """Return extracted fields and completeness metadata; never save anything."""
    html, final_url = _fetch_public_page(url)
    soup = BeautifulSoup(html, "html.parser")
    data = _job_posting_jsonld(soup)

    title = _text(data.get("title")) or _text(soup.select_one("h1").get_text(" ", strip=True) if soup.select_one("h1") else "")
    company = _text((data.get("hiringOrganization") or {}).get("name")) if isinstance(data.get("hiringOrganization"), dict) else ""
    if not company:
        company = _text(soup.select_one('meta[property="og:site_name"]') and soup.select_one('meta[property="og:site_name"]').get("content"))
    location = ""
    locations = data.get("jobLocation") or []
    if isinstance(locations, dict):
        locations = [locations]
    if locations:
        address = locations[0].get("address", {}) if isinstance(locations[0], dict) else {}
        if isinstance(address, dict):
            location = ", ".join(filter(None, [address.get("addressLocality"), address.get("addressRegion"), address.get("addressCountry") if isinstance(address.get("addressCountry"), str) else (address.get("addressCountry") or {}).get("name")]))
    description = _text(data.get("description"))
    if not description:
        node = soup.select_one("[itemprop='description'], .job-description, #job-description, article")
        description = node.get_text("\n", strip=True) if node else ""

    employment = _text(data.get("employmentType"))
    salary = _text(data.get("baseSalary"))
    responsibilities = _text(data.get("responsibilities"))
    qualifications = _text(data.get("qualifications"))
    skills = _text(data.get("skills"))
    experience = _text(data.get("experienceRequirements"))
    education = _text(data.get("educationRequirements"))
    work_mode = "REMOTE" if "TELECOMMUTE" in str(data.get("jobLocationType", "")).upper() else ""

    fields = {
        "title": title,
        "company": company,
        "location": location,
        "description": description,
        "responsibilities": responsibilities,
        "qualifications": qualifications,
        "skills": skills,
        "experience_requirements": experience,
        "education_requirements": education,
        "employment_type": employment,
        "work_arrangement": work_mode,
        "salary": salary,
        "application_url": _text(data.get("url")) or final_url,
        "source": urlparse(final_url).hostname or "external",
        "original_url": url,
        "final_url": final_url,
    }
    missing = [key for key in ("title", "company", "description") if not fields[key]]
    return {"job": fields, "extraction_succeeded": not missing, "missing_fields": missing}
