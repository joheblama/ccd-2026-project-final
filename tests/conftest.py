"""Shared pytest fixtures using moto-simulated private Amazon S3."""

from __future__ import annotations

from datetime import datetime, timezone

import boto3
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws

from app.config import Settings
from app.main import create_app
from app.models import CreateUserRequest, Role
from app.s3_store import S3JsonStore
from app.service import OfficeHoursService

TEST_BUCKET = "officehours-test-private-bucket"
TEST_REGION = "ap-southeast-2"
TEST_SECRET = "test-secret-key-with-sufficient-entropy-for-hmac-sha256"


class FakeClock:
    def __init__(self, initial: datetime) -> None:
        self.current = initial

    def __call__(self) -> datetime:
        return self.current

    def set(self, dt: datetime) -> None:
        self.current = dt


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock(datetime(2026, 12, 27, 9, 0, 0, tzinfo=timezone.utc))


@pytest.fixture
def s3_env(clock: FakeClock):
    with mock_aws():
        s3 = boto3.client("s3", region_name=TEST_REGION)
        s3.create_bucket(
            Bucket=TEST_BUCKET,
            CreateBucketConfiguration={"LocationConstraint": TEST_REGION},
        )
        store = S3JsonStore(TEST_BUCKET, region_name=TEST_REGION, s3_client=s3)
        service = OfficeHoursService(
            store,
            pbkdf2_iterations=100_000,
            clock=clock,
        )
        settings = Settings(
            app_env="test",
            aws_region=TEST_REGION,
            s3_bucket_name=TEST_BUCKET,
            session_secret=TEST_SECRET,
            session_ttl_seconds=3600,
            cookie_secure=False,
            pbkdf2_iterations=100_000,
        )
        app = create_app(settings=settings, service=service, store=store)
        yield {"s3": s3, "store": store, "service": service, "app": app, "clock": clock}


@pytest.fixture
def seeded_users(s3_env):
    svc: OfficeHoursService = s3_env["service"]
    users = {
        "admin": svc.create_user(
            CreateUserRequest(
                email="admin@campus.example",
                full_name="Campus Admin",
                role=Role.ADMIN,
                password="AdminTestPassword!1",
            ),
            allow_bootstrap=True,
        ),
        "tutor1": svc.create_user(
            CreateUserRequest(
                email="tutor1@campus.example",
                full_name="Dr. Samira Rai",
                role=Role.TUTOR,
                password="TutorTestPassword!1",
            ),
            allow_bootstrap=True,
        ),
        "tutor2": svc.create_user(
            CreateUserRequest(
                email="tutor2@campus.example",
                full_name="Dr. Kiran KC",
                role=Role.TUTOR,
                password="TutorTestPassword!2",
            ),
            allow_bootstrap=True,
        ),
        "student1": svc.create_user(
            CreateUserRequest(
                email="student1@campus.example",
                full_name="Maya Gurung",
                role=Role.STUDENT,
                password="StudentTestPassword!1",
            ),
            allow_bootstrap=True,
        ),
        "student2": svc.create_user(
            CreateUserRequest(
                email="student2@campus.example",
                full_name="Aarav Thapa",
                role=Role.STUDENT,
                password="StudentTestPassword!2",
            ),
            allow_bootstrap=True,
        ),
    }
    return users


@pytest.fixture
def client(s3_env, seeded_users) -> TestClient:
    return TestClient(s3_env["app"])
