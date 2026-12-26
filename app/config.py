"""Runtime configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    app_name: str = "OfficeHours & LabSlot Tracker"
    app_env: str = "development"
    aws_region: str = "ap-southeast-2"
    s3_bucket_name: str = ""
    session_secret: str = ""
    session_ttl_seconds: int = 3600
    cookie_secure: bool = False
    pbkdf2_iterations: int = 200_000
    s3_prefix: str = ""

    @classmethod
    def from_env(cls) -> "Settings":
        app_env = os.getenv("APP_ENV", "development").strip().lower()
        session_secret = os.getenv("SESSION_SECRET", "").strip()
        if not session_secret:
            if app_env == "production":
                raise RuntimeError("SESSION_SECRET must be set in production.")
            session_secret = "dev-only-insecure-session-secret-change-me"
        s3_bucket_name = os.getenv("S3_BUCKET_NAME", "").strip()
        if not s3_bucket_name and app_env == "production":
            raise RuntimeError("S3_BUCKET_NAME must be set in production.")
        ttl = int(os.getenv("SESSION_TTL_SECONDS", "3600"))
        iterations = int(os.getenv("PBKDF2_ITERATIONS", "200000"))
        return cls(
            app_env=app_env,
            aws_region=os.getenv("AWS_REGION", "ap-southeast-2").strip(),
            s3_bucket_name=s3_bucket_name,
            session_secret=session_secret,
            session_ttl_seconds=max(300, ttl),
            cookie_secure=_parse_bool(
                os.getenv("COOKIE_SECURE"), default=(app_env == "production")
            ),
            pbkdf2_iterations=max(100_000, iterations),
            s3_prefix=os.getenv("S3_PREFIX", "").strip().strip("/"),
        )
