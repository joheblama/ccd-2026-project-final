"""Password hashing (PBKDF2-SHA256) and HMAC-SHA256 signed session tokens."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from app.models import CredentialRecord, Role, ensure_utc, utc_now


def hash_password(
    password: str,
    *,
    user_id: str,
    email: str,
    iterations: int = 200_000,
) -> CredentialRecord:
    """Create a salted PBKDF2-SHA256 credential record using Python stdlib."""
    salt = secrets.token_bytes(16)
    derived = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, iterations
    )
    return CredentialRecord(
        user_id=user_id,
        email=email.strip().lower(),
        algorithm="pbkdf2_sha256",
        iterations=iterations,
        salt_hex=salt.hex(),
        hash_hex=derived.hex(),
        updated_at=utc_now(),
    )


def verify_password(password: str, cred: CredentialRecord) -> bool:
    """Constant-time verification of a plaintext password against a CredentialRecord."""
    if cred.algorithm != "pbkdf2_sha256":
        return False
    salt = bytes.fromhex(cred.salt_hex)
    expected = bytes.fromhex(cred.hash_hex)
    derived = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, cred.iterations
    )
    return hmac.compare_digest(derived, expected)


@dataclass(frozen=True)
class SessionClaims:
    user_id: str
    email: str
    role: Role
    csrf_token: str
    issued_at: int
    expires_at: int

    @property
    def expires_dt(self) -> datetime:
        return datetime.fromtimestamp(self.expires_at, tz=timezone.utc)


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode((data + padding).encode("ascii"))


def _sign(payload_b64: str, secret: str) -> str:
    digest = hmac.new(
        secret.encode("utf-8"),
        payload_b64.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return _b64url_encode(digest)


def create_session_token(
    *,
    user_id: str,
    email: str,
    role: Role,
    secret: str,
    ttl_seconds: int = 3600,
    now: datetime | None = None,
) -> tuple[str, SessionClaims]:
    current = ensure_utc(now or utc_now())
    exp = current + timedelta(seconds=ttl_seconds)
    claims = SessionClaims(
        user_id=user_id,
        email=email,
        role=role,
        csrf_token=secrets.token_urlsafe(24),
        issued_at=int(current.timestamp()),
        expires_at=int(exp.timestamp()),
    )
    payload = {
        "sub": claims.user_id,
        "email": claims.email,
        "role": claims.role.value,
        "csrf": claims.csrf_token,
        "iat": claims.issued_at,
        "exp": claims.expires_at,
    }
    payload_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode(
        "utf-8"
    )
    payload_b64 = _b64url_encode(payload_bytes)
    sig_b64 = _sign(payload_b64, secret)
    return f"{payload_b64}.{sig_b64}", claims


def verify_session_token(
    token: str,
    *,
    secret: str,
    now: datetime | None = None,
) -> SessionClaims | None:
    """Verify HMAC signature and expiry; returns None on any invalidity."""
    if not token or token.count(".") != 1:
        return None
    payload_b64, sig_b64 = token.split(".", 1)
    expected_sig = _sign(payload_b64, secret)
    if not hmac.compare_digest(sig_b64, expected_sig):
        return None
    try:
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        claims = SessionClaims(
            user_id=str(payload["sub"]),
            email=str(payload["email"]),
            role=Role(str(payload["role"])),
            csrf_token=str(payload["csrf"]),
            issued_at=int(payload["iat"]),
            expires_at=int(payload["exp"]),
        )
    except Exception:
        return None

    current_ts = int(ensure_utc(now or utc_now()).timestamp())
    if current_ts >= claims.expires_at:
        return None
    return claims


def verify_csrf(expected: str, provided: str | None) -> bool:
    if not provided:
        return False
    return hmac.compare_digest(expected, provided)
