import pytest
from fastapi.testclient import TestClient

from src.auth_security import (
    hash_password,
    verify_password,
    new_session_token,
    hash_session_token,
)
from src.api.main import app
from src.storage.database import _require_user_id


def test_password_hash_is_salted_and_verifiable():
    first = hash_password("a-long-test-password")
    second = hash_password("a-long-test-password")
    assert first != second
    assert verify_password("a-long-test-password", first)
    assert not verify_password("wrong-password", first)


def test_password_verifier_rejects_malformed_hashes():
    assert not verify_password("anything", "not-a-valid-hash")
    assert not verify_password("anything", "pbkdf2_sha256$1$00$00")


def test_session_tokens_are_random_and_only_digest_is_stored():
    token = new_session_token()
    another = new_session_token()
    assert token != another
    assert len(hash_session_token(token)) == 64
    assert token not in hash_session_token(token)


def test_saved_job_queries_require_an_authenticated_user_id():
    with pytest.raises(ValueError, match="authenticated user ID"):
        _require_user_id(None)
    assert _require_user_id(42) == 42


def test_csrf_token_endpoint_sets_readable_cookie():
    client = TestClient(app)
    response = client.get("/api/auth/csrf")
    assert response.status_code == 200
    token = response.json()["csrf_token"]
    assert token
    cookie = response.cookies.get("job_space_csrf")
    assert cookie == token
    set_cookie = response.headers["set-cookie"].lower()
    assert "secure" in set_cookie
    assert "samesite=none" in set_cookie
    assert "httponly" not in set_cookie


def test_state_changing_requests_reject_missing_csrf_and_untrusted_origin():
    client = TestClient(app)
    missing = client.post(
        "/api/search",
        json={"query": "backend"},
        headers={"Origin": "https://job-portal-wip.vercel.app"},
    )
    assert missing.status_code == 403

    untrusted = client.post(
        "/api/search",
        json={"query": "backend"},
        headers={
            "Origin": "https://attacker.example",
            "Cookie": "job_space_csrf=abc",
            "X-CSRF-Token": "abc",
        },
    )
    assert untrusted.status_code == 403


def test_state_changing_requests_reject_mismatched_csrf_tokens():
    client = TestClient(app)
    response = client.post(
        "/api/search",
        json={"query": "backend"},
        headers={
            "Origin": "https://job-portal-wip.vercel.app",
            "Cookie": "job_space_csrf=token-one",
            "X-CSRF-Token": "token-two",
        },
    )
    assert response.status_code == 403
