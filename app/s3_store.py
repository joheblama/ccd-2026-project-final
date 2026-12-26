"""Private Amazon S3 JSON document store for OfficeHours & LabSlot Tracker.

Object layout inside the private S3 bucket:
    data/users.json          - User profiles (no password hashes)
    data/slots.json          - Office-hour and lab-slot definitions
    data/bookings.json       - Current booking state per reservation
    data/history.json        - Append-only immutable booking event ledger
    auth/credentials.json    - Salted PBKDF2-SHA256 credential records
"""

from __future__ import annotations

import json
import threading
from typing import Any, Callable, TypeVar

import boto3
from botocore.exceptions import ClientError

from app.models import (
    BookingRecord,
    CredentialRecord,
    HistoryEvent,
    SlotRecord,
    UserRecord,
)

T = TypeVar("T")


class S3JsonStore:
    """Thread-safe (single-process) JSON collection store backed by private S3.

    Honest scaling limit: RLock serializes read-modify-write cycles inside one
    process (one Elastic Beanstalk instance, one Uvicorn worker). Scaling out
    to multiple instances would require an atomic database or distributed lock.
    """

    def __init__(
        self,
        bucket_name: str,
        *,
        region_name: str = "ap-southeast-2",
        prefix: str = "",
        s3_client: Any = None,
    ) -> None:
        if not bucket_name:
            raise ValueError("bucket_name must not be empty.")
        self.bucket_name = bucket_name
        self.prefix = prefix.strip("/")
        self._s3 = s3_client or boto3.client("s3", region_name=region_name)
        self._lock = threading.RLock()

    def key(self, relative_path: str) -> str:
        rel = relative_path.lstrip("/")
        return f"{self.prefix}/{rel}" if self.prefix else rel

    @property
    def users_key(self) -> str:
        return self.key("data/users.json")

    @property
    def slots_key(self) -> str:
        return self.key("data/slots.json")

    @property
    def bookings_key(self) -> str:
        return self.key("data/bookings.json")

    @property
    def history_key(self) -> str:
        return self.key("data/history.json")

    @property
    def credentials_key(self) -> str:
        return self.key("auth/credentials.json")

    def _read_list(self, s3_key: str) -> list[dict[str, Any]]:
        try:
            resp = self._s3.get_object(Bucket=self.bucket_name, Key=s3_key)
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code in {"NoSuchKey", "404", "NotFound"}:
                return []
            raise
        raw = resp["Body"].read().decode("utf-8")
        if not raw.strip():
            return []
        data = json.loads(raw)
        if not isinstance(data, list):
            raise ValueError(f"Expected JSON list at s3://{self.bucket_name}/{s3_key}")
        return data

    def _write_list(self, s3_key: str, records: list[dict[str, Any]]) -> None:
        body = json.dumps(records, indent=2, default=str).encode("utf-8")
        self._s3.put_object(
            Bucket=self.bucket_name,
            Key=s3_key,
            Body=body,
            ContentType="application/json",
            ServerSideEncryption="AES256",
        )

    def run_locked(self, fn: Callable[[], T]) -> T:
        with self._lock:
            return fn()

    def check_bucket_access(self) -> bool:
        """Lightweight connectivity probe used by /health."""
        self._s3.head_bucket(Bucket=self.bucket_name)
        return True

    def list_users(self) -> list[UserRecord]:
        with self._lock:
            return [UserRecord.model_validate(item) for item in self._read_list(self.users_key)]

    def save_users(self, users: list[UserRecord]) -> None:
        with self._lock:
            self._write_list(
                self.users_key, [u.model_dump(mode="json") for u in users]
            )

    def list_credentials(self) -> list[CredentialRecord]:
        with self._lock:
            return [
                CredentialRecord.model_validate(item)
                for item in self._read_list(self.credentials_key)
            ]

    def save_credentials(self, creds: list[CredentialRecord]) -> None:
        with self._lock:
            self._write_list(
                self.credentials_key, [c.model_dump(mode="json") for c in creds]
            )

    def list_slots(self) -> list[SlotRecord]:
        with self._lock:
            return [SlotRecord.model_validate(item) for item in self._read_list(self.slots_key)]

    def save_slots(self, slots: list[SlotRecord]) -> None:
        with self._lock:
            self._write_list(
                self.slots_key, [s.model_dump(mode="json") for s in slots]
            )

    def list_bookings(self) -> list[BookingRecord]:
        with self._lock:
            return [
                BookingRecord.model_validate(item)
                for item in self._read_list(self.bookings_key)
            ]

    def save_bookings(self, bookings: list[BookingRecord]) -> None:
        with self._lock:
            self._write_list(
                self.bookings_key, [b.model_dump(mode="json") for b in bookings]
            )

    def list_history(self) -> list[HistoryEvent]:
        with self._lock:
            return [
                HistoryEvent.model_validate(item)
                for item in self._read_list(self.history_key)
            ]

    def append_history(self, event: HistoryEvent) -> None:
        """Append-only write: never overwrites or removes existing audit events."""
        with self._lock:
            existing = self._read_list(self.history_key)
            existing.append(event.model_dump(mode="json"))
            self._write_list(self.history_key, existing)
