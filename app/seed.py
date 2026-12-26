"""Idempotent seeding helper for the 4 fictional demo accounts and sample slots.

Usage:
    python -m app.seed

Passwords are read from environment variables and never hardcoded or printed:
    SEED_ADMIN_PASSWORD
    SEED_TUTOR_PASSWORD
    SEED_STUDENT1_PASSWORD
    SEED_STUDENT2_PASSWORD
"""

from __future__ import annotations

import os
import sys
from datetime import timedelta

from app.config import Settings
from app.models import CreateSlotRequest, CreateUserRequest, Role, SlotType, utc_now
from app.s3_store import S3JsonStore
from app.service import OfficeHoursService, ServiceError

DEMO_ACCOUNTS = [
    ("admin@campus.example", "Campus Admin", Role.ADMIN, "SEED_ADMIN_PASSWORD"),
    ("tutor@campus.example", "Dr. Samira Rai", Role.TUTOR, "SEED_TUTOR_PASSWORD"),
    ("student1@campus.example", "Maya Gurung", Role.STUDENT, "SEED_STUDENT1_PASSWORD"),
    ("student2@campus.example", "Aarav Thapa", Role.STUDENT, "SEED_STUDENT2_PASSWORD"),
]


def seed_store(
    service: OfficeHoursService,
    passwords: dict[str, str],
    *,
    include_sample_slots: bool = True,
) -> dict[str, int]:
    created_users = 0
    existing_emails = {u.email for u in service.store.list_users()}
    tutor_user = None

    for email, full_name, role, env_var in DEMO_ACCOUNTS:
        if email in existing_emails:
            if role == Role.TUTOR:
                tutor_user = next(
                    u for u in service.store.list_users() if u.email == email
                )
            continue
        pw = passwords.get(env_var, "").strip()
        if not pw:
            raise RuntimeError(f"Missing required environment variable: {env_var}")
        user = service.create_user(
            CreateUserRequest(
                email=email,
                full_name=full_name,
                role=role,
                password=pw,
            ),
            allow_bootstrap=True,
        )
        created_users += 1
        if role == Role.TUTOR:
            tutor_user = user

    created_slots = 0
    if include_sample_slots and tutor_user is not None and not service.store.list_slots():
        now = utc_now().replace(minute=0, second=0, microsecond=0)
        samples = [
            CreateSlotRequest(
                title="Cloud Architecture Office Hours",
                slot_type=SlotType.OFFICE_HOURS,
                location="Room B-204 / Teams",
                start_at=now + timedelta(days=2, hours=2),
                end_at=now + timedelta(days=2, hours=3),
                booking_cutoff_at=now + timedelta(days=2, hours=1),
                cancel_cutoff_at=now + timedelta(days=2, hours=0),
                capacity=2,
                notes="Q&A on PaaS deployment, IAM policies, and report structure.",
            ),
            CreateSlotRequest(
                title="FastAPI & S3 Lab Clinic",
                slot_type=SlotType.LAB_SLOT,
                location="Computing Lab 3",
                start_at=now + timedelta(days=2, hours=2, minutes=30),
                end_at=now + timedelta(days=2, hours=3, minutes=30),
                booking_cutoff_at=now + timedelta(days=2, hours=1, minutes=30),
                cancel_cutoff_at=now + timedelta(days=2, hours=0, minutes=30),
                capacity=1,
                notes="Overlaps the office hours window to demonstrate HTTP 409 conflict checks.",
            ),
            CreateSlotRequest(
                title="Pre-Submission Review Clinic",
                slot_type=SlotType.OFFICE_HOURS,
                location="Room B-201",
                start_at=now + timedelta(days=3, hours=4),
                end_at=now + timedelta(days=3, hours=5),
                booking_cutoff_at=now + timedelta(days=3, hours=3),
                cancel_cutoff_at=now + timedelta(days=3, hours=2),
                capacity=3,
                notes="Individual feedback on UML diagrams and test evidence.",
            ),
        ]
        for req in samples:
            try:
                service.create_slot(req, tutor_user)
                created_slots += 1
            except ServiceError:
                continue

    return {"created_users": created_users, "created_slots": created_slots}


def main() -> int:
    cfg = Settings.from_env()
    if not cfg.s3_bucket_name:
        print("ERROR: S3_BUCKET_NAME must be set.", file=sys.stderr)
        return 1
    passwords = {env_var: os.getenv(env_var, "") for _, _, _, env_var in DEMO_ACCOUNTS}
    store = S3JsonStore(
        cfg.s3_bucket_name,
        region_name=cfg.aws_region,
        prefix=cfg.s3_prefix,
    )
    service = OfficeHoursService(store, pbkdf2_iterations=cfg.pbkdf2_iterations)
    summary = seed_store(service, passwords, include_sample_slots=True)
    print(
        f"Seed complete: {summary['created_users']} user(s) created, "
        f"{summary['created_slots']} sample slot(s) created."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
