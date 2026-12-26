"""Unit tests for PBKDF2-SHA256 hashing, HMAC tokens, and CSRF checks."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.models import Role
from app.security import (
    create_session_token,
    hash_password,
    verify_csrf,
    verify_password,
    verify_session_token,
)


def test_pbkdf2_hash_and_verify():
    cred = hash_password(
        "StrongPassword!123",
        user_id="usr_1",
        email="Student@Campus.Example",
        iterations=100_000,
    )
    assert cred.algorithm == "pbkdf2_sha256"
    assert cred.email == "student@campus.example"
    assert cred.hash_hex != "StrongPassword!123"
    assert verify_password("StrongPassword!123", cred) is True
    assert verify_password("WrongPassword!123", cred) is False


def test_unique_salts_for_same_password():
    c1 = hash_password("SamePassword!123", user_id="u1", email="a@campus.example", iterations=100_000)
    c2 = hash_password("SamePassword!123", user_id="u2", email="b@campus.example", iterations=100_000)
    assert c1.salt_hex != c2.salt_hex
    assert c1.hash_hex != c2.hash_hex


def test_session_token_valid_tampered_and_expired():
    base = datetime(2026, 12, 27, 10, 0, 0, tzinfo=timezone.utc)
    token, claims = create_session_token(
        user_id="usr_abc",
        email="student1@campus.example",
        role=Role.STUDENT,
        secret="unit-test-secret",
        ttl_seconds=3600,
        now=base,
    )
    verified = verify_session_token(
        token, secret="unit-test-secret", now=base + timedelta(minutes=30)
    )
    assert verified is not None
    assert verified.user_id == claims.user_id
    assert verified.role == Role.STUDENT
    assert verified.csrf_token == claims.csrf_token

    # Expired at exact exp timestamp.
    assert (
        verify_session_token(
            token, secret="unit-test-secret", now=base + timedelta(seconds=3600)
        )
        is None
    )
    # Wrong secret.
    assert verify_session_token(token, secret="different-secret", now=base) is None
    # Tampered signature.
    tampered = token[:-2] + ("AA" if not token.endswith("AA") else "BB")
    assert verify_session_token(tampered, secret="unit-test-secret", now=base) is None


def test_verify_csrf():
    assert verify_csrf("abc123", "abc123") is True
    assert verify_csrf("abc123", "abc124") is False
    assert verify_csrf("abc123", None) is False
    assert verify_csrf("abc123", "") is False
