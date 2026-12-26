"""Core business rules for OfficeHours & LabSlot Tracker.

Assessed rules:
1. Capacity and time-overlap enforcement (HTTP 409 Conflict).
2. Server-clock cutoff enforcement for bookings and cancellations (exact equality = closed, HTTP 409).
3. Append-only immutable booking history ledger for every state transition.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Callable

from app.models import (
    ACTIVE_BOOKING_STATUSES,
    BookingRecord,
    BookingStatus,
    CancelBookingRequest,
    CreateBookingRequest,
    CreateSlotRequest,
    CreateUserRequest,
    HistoryEvent,
    MarkAttendanceRequest,
    Role,
    SlotPublic,
    SlotRecord,
    UserRecord,
    ensure_utc,
    utc_now,
)
from app.s3_store import S3JsonStore
from app.security import hash_password, verify_password


class ServiceError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _ranges_overlap(
    start_a: datetime, end_a: datetime, start_b: datetime, end_b: datetime
) -> bool:
    return ensure_utc(start_a) < ensure_utc(end_b) and ensure_utc(start_b) < ensure_utc(
        end_a
    )


class OfficeHoursService:
    def __init__(
        self,
        store: S3JsonStore,
        *,
        pbkdf2_iterations: int = 200_000,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self.store = store
        self.pbkdf2_iterations = pbkdf2_iterations
        self._clock = clock

    def now(self) -> datetime:
        return ensure_utc(self._clock())

    # ---------- Authentication & Users ----------

    def authenticate(self, email: str, password: str) -> UserRecord:
        normalized = email.strip().lower()
        creds = {c.email: c for c in self.store.list_credentials()}
        cred = creds.get(normalized)
        if cred is None or not verify_password(password, cred):
            raise ServiceError(401, "Invalid email or password.")
        user = self.get_user(cred.user_id)
        if not user.active:
            raise ServiceError(403, "User account is deactivated.")
        return user

    def get_user(self, user_id: str) -> UserRecord:
        for user in self.store.list_users():
            if user.user_id == user_id:
                return user
        raise ServiceError(404, "User not found.")

    def list_users(self, actor: UserRecord) -> list[UserRecord]:
        if actor.role != Role.ADMIN:
            raise ServiceError(403, "Admin role is required to list users.")
        return sorted(self.store.list_users(), key=lambda u: (u.role.value, u.email))

    def create_user(
        self,
        req: CreateUserRequest,
        *,
        actor: UserRecord | None = None,
        allow_bootstrap: bool = False,
    ) -> UserRecord:
        if not allow_bootstrap:
            if actor is None or actor.role != Role.ADMIN:
                raise ServiceError(403, "Admin role is required to create users.")

        def _tx() -> UserRecord:
            users = self.store.list_users()
            creds = self.store.list_credentials()
            if any(u.email == req.email for u in users):
                raise ServiceError(409, f"User with email '{req.email}' already exists.")
            user_id = f"usr_{uuid.uuid4().hex[:10]}"
            user = UserRecord(
                user_id=user_id,
                email=req.email,
                full_name=req.full_name,
                role=req.role,
                active=True,
                created_at=self.now(),
            )
            cred = hash_password(
                req.password,
                user_id=user_id,
                email=req.email,
                iterations=self.pbkdf2_iterations,
            )
            users.append(user)
            creds.append(cred)
            self.store.save_users(users)
            self.store.save_credentials(creds)
            return user

        return self.store.run_locked(_tx)

    def set_user_active(
        self, user_id: str, active: bool, actor: UserRecord
    ) -> UserRecord:
        if actor.role != Role.ADMIN:
            raise ServiceError(403, "Admin role is required to update users.")
        if user_id == actor.user_id and not active:
            raise ServiceError(409, "Admins cannot deactivate their own account.")

        def _tx() -> UserRecord:
            users = self.store.list_users()
            for idx, user in enumerate(users):
                if user.user_id == user_id:
                    updated = user.model_copy(update={"active": active})
                    users[idx] = updated
                    self.store.save_users(users)
                    return updated
            raise ServiceError(404, "User not found.")

        return self.store.run_locked(_tx)

    # ---------- Slots ----------

    def create_slot(self, req: CreateSlotRequest, actor: UserRecord) -> SlotRecord:
        if actor.role not in {Role.TUTOR, Role.ADMIN}:
            raise ServiceError(403, "Tutor or admin role is required to create slots.")

        def _tx() -> SlotRecord:
            slots = self.store.list_slots()
            slot = SlotRecord(
                slot_id=f"slt_{uuid.uuid4().hex[:10]}",
                title=req.title.strip(),
                slot_type=req.slot_type,
                location=req.location.strip(),
                tutor_id=actor.user_id,
                tutor_name=actor.full_name,
                start_at=req.start_at,
                end_at=req.end_at,
                booking_cutoff_at=req.booking_cutoff_at,
                cancel_cutoff_at=req.cancel_cutoff_at,
                capacity=req.capacity,
                is_open=True,
                notes=req.notes.strip(),
                created_at=self.now(),
            )
            slots.append(slot)
            self.store.save_slots(slots)
            return slot

        return self.store.run_locked(_tx)

    def list_slots(self, actor: UserRecord) -> list[SlotPublic]:
        current = self.now()
        slots = sorted(self.store.list_slots(), key=lambda s: s.start_at)
        bookings = self.store.list_bookings()
        result: list[SlotPublic] = []

        for slot in slots:
            slot_bookings = [
                b
                for b in bookings
                if b.slot_id == slot.slot_id and b.status in ACTIVE_BOOKING_STATUSES
            ]
            my_booking = next(
                (b for b in bookings if b.slot_id == slot.slot_id and b.student_id == actor.user_id and b.status != BookingStatus.CANCELLED),
                None,
            )
            if my_booking is None:
                # Show latest cancelled booking for context if no active one exists.
                cancelled = [
                    b
                    for b in bookings
                    if b.slot_id == slot.slot_id and b.student_id == actor.user_id
                ]
                my_booking = max(cancelled, key=lambda b: b.updated_at, default=None)

            active_count = len(slot_bookings)
            remaining = max(0, slot.capacity - active_count)
            booking_open = (
                slot.is_open
                and current < ensure_utc(slot.booking_cutoff_at)
                and remaining > 0
            )
            cancel_open = current < ensure_utc(slot.cancel_cutoff_at)
            result.append(
                SlotPublic(
                    **slot.model_dump(),
                    active_bookings=active_count,
                    seats_remaining=remaining,
                    booking_window_open=booking_open,
                    cancel_window_open=cancel_open,
                    my_booking_id=my_booking.booking_id if my_booking else None,
                    my_booking_status=my_booking.status if my_booking else None,
                )
            )
        return result

    def set_slot_open(
        self, slot_id: str, is_open: bool, actor: UserRecord
    ) -> SlotRecord:
        if actor.role not in {Role.TUTOR, Role.ADMIN}:
            raise ServiceError(403, "Tutor or admin role is required to update slots.")

        def _tx() -> SlotRecord:
            slots = self.store.list_slots()
            for idx, slot in enumerate(slots):
                if slot.slot_id == slot_id:
                    if actor.role == Role.TUTOR and slot.tutor_id != actor.user_id:
                        raise ServiceError(
                            403, "Tutors can only modify slots they created."
                        )
                    updated = slot.model_copy(update={"is_open": is_open})
                    slots[idx] = updated
                    self.store.save_slots(slots)
                    return updated
            raise ServiceError(404, "Slot not found.")

        return self.store.run_locked(_tx)

    # ---------- Bookings (3 core rules) ----------

    def book_slot(
        self, req: CreateBookingRequest, actor: UserRecord
    ) -> BookingRecord:
        if actor.role != Role.STUDENT:
            raise ServiceError(403, "Only student accounts can book slots.")

        def _tx() -> BookingRecord:
            current = self.now()
            slots = self.store.list_slots()
            slot_map = {s.slot_id: s for s in slots}
            slot = slot_map.get(req.slot_id)
            if slot is None:
                raise ServiceError(404, "Slot not found.")

            # Rule 2: server-clock cutoff (exact equality counts as closed).
            if not slot.is_open:
                raise ServiceError(409, "Slot is closed for new bookings.")
            if current >= ensure_utc(slot.booking_cutoff_at):
                raise ServiceError(
                    409,
                    "Booking cutoff has passed on the server clock.",
                )

            bookings = self.store.list_bookings()
            active_for_slot = [
                b
                for b in bookings
                if b.slot_id == slot.slot_id and b.status in ACTIVE_BOOKING_STATUSES
            ]

            # Rule 1a: duplicate active booking on same slot.
            if any(b.student_id == actor.user_id for b in active_for_slot):
                raise ServiceError(
                    409, "You already hold an active booking for this slot."
                )

            # Rule 1b: seat capacity limit.
            if len(active_for_slot) >= slot.capacity:
                raise ServiceError(
                    409, "Slot capacity is full. No seats remain."
                )

            # Rule 1c: overlapping active booking on another slot.
            for existing in bookings:
                if (
                    existing.student_id != actor.user_id
                    or existing.status not in ACTIVE_BOOKING_STATUSES
                ):
                    continue
                other_slot = slot_map.get(existing.slot_id)
                if other_slot and _ranges_overlap(
                    slot.start_at,
                    slot.end_at,
                    other_slot.start_at,
                    other_slot.end_at,
                ):
                    raise ServiceError(
                        409,
                        f"Time conflict with your existing booking for '{other_slot.title}'.",
                    )

            booking = BookingRecord(
                booking_id=f"bkg_{uuid.uuid4().hex[:10]}",
                slot_id=slot.slot_id,
                slot_title=slot.title,
                student_id=actor.user_id,
                student_name=actor.full_name,
                status=BookingStatus.BOOKED,
                topic=req.topic.strip(),
                created_at=current,
                updated_at=current,
            )
            bookings.append(booking)
            self.store.save_bookings(bookings)

            # Rule 3: append-only immutable history event.
            self.store.append_history(
                HistoryEvent(
                    event_id=f"evt_{uuid.uuid4().hex[:10]}",
                    booking_id=booking.booking_id,
                    slot_id=slot.slot_id,
                    slot_title=slot.title,
                    student_id=actor.user_id,
                    student_name=actor.full_name,
                    actor_id=actor.user_id,
                    actor_name=actor.full_name,
                    actor_role=actor.role,
                    from_status=None,
                    to_status=BookingStatus.BOOKED,
                    note=booking.topic or "Seat reserved.",
                    occurred_at=current,
                )
            )
            return booking

        return self.store.run_locked(_tx)

    def cancel_booking(
        self,
        booking_id: str,
        req: CancelBookingRequest,
        actor: UserRecord,
    ) -> BookingRecord:
        def _tx() -> BookingRecord:
            current = self.now()
            bookings = self.store.list_bookings()
            slots = {s.slot_id: s for s in self.store.list_slots()}

            idx = next(
                (i for i, b in enumerate(bookings) if b.booking_id == booking_id), None
            )
            if idx is None:
                raise ServiceError(404, "Booking not found.")
            booking = bookings[idx]

            if actor.role == Role.STUDENT and booking.student_id != actor.user_id:
                raise ServiceError(
                    403, "Students can only cancel their own bookings."
                )
            if actor.role == Role.TUTOR:
                slot = slots.get(booking.slot_id)
                if slot is None or slot.tutor_id != actor.user_id:
                    raise ServiceError(
                        403, "Tutors can only cancel bookings in their own slots."
                    )

            if booking.status != BookingStatus.BOOKED:
                raise ServiceError(
                    409,
                    f"Cannot cancel a booking in status '{booking.status.value}'.",
                )

            slot = slots.get(booking.slot_id)
            if actor.role == Role.STUDENT and slot is not None:
                # Rule 2: server-clock cancellation cutoff (equality = closed).
                if current >= ensure_utc(slot.cancel_cutoff_at):
                    raise ServiceError(
                        409,
                        "Cancellation cutoff has passed on the server clock.",
                    )

            updated = booking.model_copy(
                update={"status": BookingStatus.CANCELLED, "updated_at": current}
            )
            bookings[idx] = updated
            self.store.save_bookings(bookings)

            # Rule 3: append-only history event.
            self.store.append_history(
                HistoryEvent(
                    event_id=f"evt_{uuid.uuid4().hex[:10]}",
                    booking_id=updated.booking_id,
                    slot_id=updated.slot_id,
                    slot_title=updated.slot_title,
                    student_id=updated.student_id,
                    student_name=updated.student_name,
                    actor_id=actor.user_id,
                    actor_name=actor.full_name,
                    actor_role=actor.role,
                    from_status=booking.status,
                    to_status=BookingStatus.CANCELLED,
                    note=req.reason.strip() or "Booking cancelled.",
                    occurred_at=current,
                )
            )
            return updated

        return self.store.run_locked(_tx)

    def mark_attendance(
        self,
        booking_id: str,
        req: MarkAttendanceRequest,
        actor: UserRecord,
    ) -> BookingRecord:
        if actor.role not in {Role.TUTOR, Role.ADMIN}:
            raise ServiceError(
                403, "Tutor or admin role is required to record attendance."
            )

        def _tx() -> BookingRecord:
            current = self.now()
            bookings = self.store.list_bookings()
            slots = {s.slot_id: s for s in self.store.list_slots()}

            idx = next(
                (i for i, b in enumerate(bookings) if b.booking_id == booking_id), None
            )
            if idx is None:
                raise ServiceError(404, "Booking not found.")
            booking = bookings[idx]
            slot = slots.get(booking.slot_id)
            if actor.role == Role.TUTOR and (slot is None or slot.tutor_id != actor.user_id):
                raise ServiceError(
                    403, "Tutors can only record attendance for their own slots."
                )
            if booking.status == BookingStatus.CANCELLED:
                raise ServiceError(
                    409, "Cannot record attendance for a cancelled booking."
                )
            if booking.status == req.status:
                raise ServiceError(
                    409, f"Booking is already marked '{req.status.value}'."
                )

            updated = booking.model_copy(
                update={"status": req.status, "updated_at": current}
            )
            bookings[idx] = updated
            self.store.save_bookings(bookings)

            # Rule 3: append-only history event.
            self.store.append_history(
                HistoryEvent(
                    event_id=f"evt_{uuid.uuid4().hex[:10]}",
                    booking_id=updated.booking_id,
                    slot_id=updated.slot_id,
                    slot_title=updated.slot_title,
                    student_id=updated.student_id,
                    student_name=updated.student_name,
                    actor_id=actor.user_id,
                    actor_name=actor.full_name,
                    actor_role=actor.role,
                    from_status=booking.status,
                    to_status=req.status,
                    note=req.note.strip() or f"Marked {req.status.value}.",
                    occurred_at=current,
                )
            )
            return updated

        return self.store.run_locked(_tx)

    def list_bookings(
        self, actor: UserRecord, *, slot_id: str | None = None
    ) -> list[BookingRecord]:
        bookings = self.store.list_bookings()
        if actor.role == Role.STUDENT:
            bookings = [b for b in bookings if b.student_id == actor.user_id]
        elif actor.role == Role.TUTOR:
            tutor_slot_ids = {
                s.slot_id for s in self.store.list_slots() if s.tutor_id == actor.user_id
            }
            bookings = [b for b in bookings if b.slot_id in tutor_slot_ids]
        if slot_id:
            bookings = [b for b in bookings if b.slot_id == slot_id]
        return sorted(bookings, key=lambda b: b.created_at, reverse=True)

    def get_booking(self, booking_id: str, actor: UserRecord) -> BookingRecord:
        bookings = self.store.list_bookings()
        booking = next((b for b in bookings if b.booking_id == booking_id), None)
        if booking is None:
            raise ServiceError(404, "Booking not found.")
        if actor.role == Role.STUDENT and booking.student_id != actor.user_id:
            raise ServiceError(
                403, "Students can only view their own bookings."
            )
        if actor.role == Role.TUTOR:
            slots = {s.slot_id: s for s in self.store.list_slots()}
            slot = slots.get(booking.slot_id)
            if slot is None or slot.tutor_id != actor.user_id:
                raise ServiceError(
                    403, "Tutors can only view bookings for their own slots."
                )
        return booking

    def list_history(
        self,
        actor: UserRecord,
        *,
        booking_id: str | None = None,
        slot_id: str | None = None,
    ) -> list[HistoryEvent]:
        events = self.store.list_history()
        if booking_id:
            # Verify caller is allowed to see that booking.
            self.get_booking(booking_id, actor)
            events = [e for e in events if e.booking_id == booking_id]
        else:
            if actor.role == Role.STUDENT:
                events = [e for e in events if e.student_id == actor.user_id]
            elif actor.role == Role.TUTOR:
                tutor_slot_ids = {
                    s.slot_id
                    for s in self.store.list_slots()
                    if s.tutor_id == actor.user_id
                }
                events = [e for e in events if e.slot_id in tutor_slot_ids]
        if slot_id:
            events = [e for e in events if e.slot_id == slot_id]
        return sorted(events, key=lambda e: e.occurred_at)
