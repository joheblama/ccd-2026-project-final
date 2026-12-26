"""Pydantic v2 domain models for OfficeHours & LabSlot Tracker."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class Role(str, Enum):
    STUDENT = "student"
    TUTOR = "tutor"
    ADMIN = "admin"


class BookingStatus(str, Enum):
    BOOKED = "BOOKED"
    CANCELLED = "CANCELLED"
    CHECKED_IN = "CHECKED_IN"
    NO_SHOW = "NO_SHOW"
    COMPLETED = "COMPLETED"


ACTIVE_BOOKING_STATUSES = {
    BookingStatus.BOOKED,
    BookingStatus.CHECKED_IN,
    BookingStatus.NO_SHOW,
    BookingStatus.COMPLETED,
}

ATTENDANCE_TARGET_STATUSES = {
    BookingStatus.CHECKED_IN,
    BookingStatus.NO_SHOW,
    BookingStatus.COMPLETED,
}


class SlotType(str, Enum):
    OFFICE_HOURS = "office_hours"
    LAB_SLOT = "lab_slot"


class UserRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: str
    email: str
    full_name: str
    role: Role
    active: bool = True
    created_at: datetime


class CredentialRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: str
    email: str
    algorithm: str = "pbkdf2_sha256"
    iterations: int
    salt_hex: str
    hash_hex: str
    updated_at: datetime


class SlotRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slot_id: str
    title: str
    slot_type: SlotType
    location: str
    tutor_id: str
    tutor_name: str
    start_at: datetime
    end_at: datetime
    booking_cutoff_at: datetime
    cancel_cutoff_at: datetime
    capacity: int = Field(ge=1, le=200)
    is_open: bool = True
    notes: str = ""
    created_at: datetime


class SlotPublic(SlotRecord):
    active_bookings: int = 0
    seats_remaining: int = 0
    booking_window_open: bool = True
    cancel_window_open: bool = True
    my_booking_id: Optional[str] = None
    my_booking_status: Optional[BookingStatus] = None


class BookingRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    booking_id: str
    slot_id: str
    slot_title: str
    student_id: str
    student_name: str
    status: BookingStatus
    topic: str = ""
    created_at: datetime
    updated_at: datetime


class HistoryEvent(BaseModel):
    """Immutable append-only booking audit event."""

    model_config = ConfigDict(extra="forbid")

    event_id: str
    booking_id: str
    slot_id: str
    slot_title: str
    student_id: str
    student_name: str
    actor_id: str
    actor_name: str
    actor_role: Role
    from_status: Optional[BookingStatus] = None
    to_status: BookingStatus
    note: str = ""
    occurred_at: datetime


# ---------- Request / Response Schemas ----------


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: str) -> str:
        return v.strip().lower()


class CreateUserRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    full_name: str = Field(min_length=2, max_length=120)
    role: Role
    password: str = Field(min_length=10, max_length=256)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: str) -> str:
        value = v.strip().lower()
        if "@" not in value or "." not in value.split("@")[-1]:
            raise ValueError("A valid email address is required.")
        return value

    @field_validator("full_name")
    @classmethod
    def trim_name(cls, v: str) -> str:
        return v.strip()


class UpdateUserStatusRequest(BaseModel):
    active: bool


class CreateSlotRequest(BaseModel):
    title: str = Field(min_length=3, max_length=120)
    slot_type: SlotType = SlotType.OFFICE_HOURS
    location: str = Field(min_length=2, max_length=120)
    start_at: datetime
    end_at: datetime
    booking_cutoff_at: datetime
    cancel_cutoff_at: datetime
    capacity: int = Field(ge=1, le=200)
    notes: str = Field(default="", max_length=500)

    @model_validator(mode="after")
    def validate_times(self) -> "CreateSlotRequest":
        self.start_at = ensure_utc(self.start_at)
        self.end_at = ensure_utc(self.end_at)
        self.booking_cutoff_at = ensure_utc(self.booking_cutoff_at)
        self.cancel_cutoff_at = ensure_utc(self.cancel_cutoff_at)
        if self.end_at <= self.start_at:
            raise ValueError("end_at must be after start_at.")
        if self.booking_cutoff_at > self.start_at:
            raise ValueError("booking_cutoff_at must be on or before start_at.")
        if self.cancel_cutoff_at > self.start_at:
            raise ValueError("cancel_cutoff_at must be on or before start_at.")
        return self


class UpdateSlotStatusRequest(BaseModel):
    is_open: bool


class CreateBookingRequest(BaseModel):
    slot_id: str = Field(min_length=1, max_length=64)
    topic: str = Field(default="", max_length=300)


class CancelBookingRequest(BaseModel):
    reason: str = Field(default="", max_length=300)


class MarkAttendanceRequest(BaseModel):
    status: BookingStatus
    note: str = Field(default="", max_length=300)

    @field_validator("status")
    @classmethod
    def check_target_status(cls, v: BookingStatus) -> BookingStatus:
        if v not in ATTENDANCE_TARGET_STATUSES:
            allowed = ", ".join(sorted(s.value for s in ATTENDANCE_TARGET_STATUSES))
            raise ValueError(f"status must be one of: {allowed}")
        return v


class SessionInfo(BaseModel):
    user: UserRecord
    csrf_token: str
    expires_at: datetime
