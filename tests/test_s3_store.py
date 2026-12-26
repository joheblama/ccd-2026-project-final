"""Unit tests for private S3 JSON store round-trip and encryption flags."""

from __future__ import annotations

from datetime import datetime, timezone

from app.models import BookingStatus, HistoryEvent, Role
from app.s3_store import S3JsonStore


def test_missing_keys_return_empty_lists(s3_env):
    store: S3JsonStore = s3_env["store"]
    assert store.list_users() == []
    assert store.list_credentials() == []
    assert store.list_slots() == []
    assert store.list_bookings() == []
    assert store.list_history() == []
    assert store.check_bucket_access() is True


def test_append_history_preserves_prior_events_and_uses_aes256(s3_env):
    store: S3JsonStore = s3_env["store"]
    s3 = s3_env["s3"]
    t0 = datetime(2026, 12, 27, 9, 0, 0, tzinfo=timezone.utc)
    t1 = datetime(2026, 12, 27, 10, 0, 0, tzinfo=timezone.utc)

    store.append_history(
        HistoryEvent(
            event_id="evt_1",
            booking_id="bkg_1",
            slot_id="slt_1",
            slot_title="Office Hours",
            student_id="usr_s1",
            student_name="Maya Gurung",
            actor_id="usr_s1",
            actor_name="Maya Gurung",
            actor_role=Role.STUDENT,
            from_status=None,
            to_status=BookingStatus.BOOKED,
            note="Initial reservation",
            occurred_at=t0,
        )
    )
    store.append_history(
        HistoryEvent(
            event_id="evt_2",
            booking_id="bkg_1",
            slot_id="slt_1",
            slot_title="Office Hours",
            student_id="usr_s1",
            student_name="Maya Gurung",
            actor_id="usr_t1",
            actor_name="Dr. Samira Rai",
            actor_role=Role.TUTOR,
            from_status=BookingStatus.BOOKED,
            to_status=BookingStatus.CHECKED_IN,
            note="Arrived on time",
            occurred_at=t1,
        )
    )
    events = store.list_history()
    assert [e.event_id for e in events] == ["evt_1", "evt_2"]
    assert events[0].to_status == BookingStatus.BOOKED
    assert events[1].from_status == BookingStatus.BOOKED
    assert events[1].to_status == BookingStatus.CHECKED_IN

    head = s3.head_object(Bucket=store.bucket_name, Key=store.history_key)
    assert head["ServerSideEncryption"] == "AES256"
