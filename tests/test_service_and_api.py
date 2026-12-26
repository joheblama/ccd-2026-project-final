"""End-to-end API, RBAC, cutoff, conflict, capacity, and append-only history tests."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.main import SESSION_COOKIE_NAME


def _login_cookie(client: TestClient, email: str, password: str) -> str:
    resp = client.post(
        "/api/auth/login", json={"email": email, "password": password}
    )
    assert resp.status_code == 200, resp.text
    assert SESSION_COOKIE_NAME in resp.cookies
    return resp.json()["csrf_token"]


def _get_bearer(client: TestClient, email: str, password: str) -> dict[str, str]:
    resp = client.post(
        "/api/auth/token", json={"email": email, "password": password}
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _create_slot(client: TestClient, headers: dict[str, str], **overrides):
    payload = {
        "title": "Cloud Architecture Office Hours",
        "slot_type": "office_hours",
        "location": "Room B-204",
        "start_at": "2026-12-28T10:00:00Z",
        "end_at": "2026-12-28T11:00:00Z",
        "booking_cutoff_at": "2026-12-28T09:00:00Z",
        "cancel_cutoff_at": "2026-12-28T08:00:00Z",
        "capacity": 1,
        "notes": "Bring UML draft.",
    }
    payload.update(overrides)
    return client.post("/api/slots", json=payload, headers=headers)


def test_health_and_ui_pages(client: TestClient):
    health = client.get("/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "ok"
    assert body["s3_reachable"] is True

    root = client.get("/", follow_redirects=False)
    assert root.status_code == 303
    assert root.headers["location"] == "/login"

    login_html = client.get("/login")
    assert login_html.status_code == 200
    assert "OfficeHours &amp; LabSlot Tracker" in login_html.text

    # Unauthenticated dashboard redirects to /login
    dash = client.get("/dashboard", follow_redirects=False)
    assert dash.status_code == 303
    assert dash.headers["location"] == "/login"

    # Authenticated dashboard renders
    _login_cookie(client, "student1@campus.example", "StudentTestPassword!1")
    dash_ok = client.get("/dashboard")
    assert dash_ok.status_code == 200
    assert "Maya Gurung" in dash_ok.text


def test_swagger_docs_available(client: TestClient):
    docs = client.get("/api/docs")
    assert docs.status_code == 200
    schema = client.get("/api/openapi.json")
    assert schema.status_code == 200
    assert schema.json()["info"]["title"] == "OfficeHours & LabSlot Tracker"


def test_csrf_required_for_cookie_mutations(client: TestClient):
    csrf = _login_cookie(client, "tutor1@campus.example", "TutorTestPassword!1")
    # Missing CSRF token -> 403
    resp_missing = _create_slot(client, {})
    assert resp_missing.status_code == 403

    # Wrong CSRF token -> 403
    resp_bad = _create_slot(client, {"X-CSRF-Token": "wrong-token"})
    assert resp_bad.status_code == 403

    # Valid CSRF token -> 201
    resp_ok = _create_slot(client, {"X-CSRF-Token": csrf})
    assert resp_ok.status_code == 201


def test_capacity_duplicate_and_overlap_conflicts(client: TestClient):
    tutor_h = _get_bearer(client, "tutor1@campus.example", "TutorTestPassword!1")
    s1_h = _get_bearer(client, "student1@campus.example", "StudentTestPassword!1")
    s2_h = _get_bearer(client, "student2@campus.example", "StudentTestPassword!2")

    slot_a = _create_slot(client, tutor_h, title="Slot A", capacity=1).json()
    slot_overlap = _create_slot(
        client,
        tutor_h,
        title="Overlapping Lab",
        start_at="2026-12-28T10:30:00Z",
        end_at="2026-12-28T11:30:00Z",
        booking_cutoff_at="2026-12-28T09:30:00Z",
        cancel_cutoff_at="2026-12-28T08:30:00Z",
        capacity=2,
    ).json()
    slot_adjacent = _create_slot(
        client,
        tutor_h,
        title="Adjacent Slot",
        start_at="2026-12-28T11:00:00Z",
        end_at="2026-12-28T12:00:00Z",
        booking_cutoff_at="2026-12-28T10:00:00Z",
        cancel_cutoff_at="2026-12-28T09:00:00Z",
        capacity=2,
    ).json()

    # Student 1 books Slot A -> 201
    r1 = client.post(
        "/api/bookings", json={"slot_id": slot_a["slot_id"], "topic": "IAM help"}, headers=s1_h
    )
    assert r1.status_code == 201

    # Duplicate booking by same student -> 409
    r_dup = client.post(
        "/api/bookings", json={"slot_id": slot_a["slot_id"]}, headers=s1_h
    )
    assert r_dup.status_code == 409
    assert "already hold" in r_dup.json()["detail"].lower()

    # Full capacity for student 2 -> 409
    r_full = client.post(
        "/api/bookings", json={"slot_id": slot_a["slot_id"]}, headers=s2_h
    )
    assert r_full.status_code == 409
    assert "capacity is full" in r_full.json()["detail"].lower()

    # Overlapping slot for student 1 -> 409
    r_ov = client.post(
        "/api/bookings", json={"slot_id": slot_overlap["slot_id"]}, headers=s1_h
    )
    assert r_ov.status_code == 409
    assert "conflict" in r_ov.json()["detail"].lower()

    # Adjacent slot (end_a == start_b) does NOT overlap -> 201
    r_adj = client.post(
        "/api/bookings", json={"slot_id": slot_adjacent["slot_id"]}, headers=s1_h
    )
    assert r_adj.status_code == 201


def test_server_clock_cutoff_exact_equality_closes_window(client: TestClient, s3_env):
    clock = s3_env["clock"]
    tutor_h = _get_bearer(client, "tutor1@campus.example", "TutorTestPassword!1")
    slot = _create_slot(client, tutor_h, capacity=3).json()

    # Before cutoff -> allowed (issue token at current fake clock time)
    clock.set(datetime(2026, 12, 28, 7, 59, 59, tzinfo=timezone.utc))
    s1_h = _get_bearer(client, "student1@campus.example", "StudentTestPassword!1")
    r_book = client.post(
        "/api/bookings", json={"slot_id": slot["slot_id"]}, headers=s1_h
    )
    assert r_book.status_code == 201
    bkg_id = r_book.json()["booking_id"]

    # Exact cancel cutoff equality -> rejected (409)
    clock.set(datetime(2026, 12, 28, 8, 0, 0, tzinfo=timezone.utc))
    r_cancel_late = client.post(
        f"/api/bookings/{bkg_id}/cancel",
        json={"reason": "Too late"},
        headers=s1_h,
    )
    assert r_cancel_late.status_code == 409
    assert "cancellation cutoff" in r_cancel_late.json()["detail"].lower()

    # Exact booking cutoff equality -> rejected (409)
    clock.set(datetime(2026, 12, 28, 9, 0, 0, tzinfo=timezone.utc))
    s2_h = _get_bearer(client, "student2@campus.example", "StudentTestPassword!2")
    r_book_late = client.post(
        "/api/bookings", json={"slot_id": slot["slot_id"]}, headers=s2_h
    )
    assert r_book_late.status_code == 409
    assert "booking cutoff" in r_book_late.json()["detail"].lower()


def test_cancellation_releases_seat_and_appends_history(client: TestClient, s3_env):
    clock = s3_env["clock"]
    tutor_h = _get_bearer(client, "tutor1@campus.example", "TutorTestPassword!1")
    s1_h = _get_bearer(client, "student1@campus.example", "StudentTestPassword!1")
    s2_h = _get_bearer(client, "student2@campus.example", "StudentTestPassword!2")
    admin_h = _get_bearer(client, "admin@campus.example", "AdminTestPassword!1")

    slot = _create_slot(client, tutor_h, capacity=1).json()
    b1 = client.post(
        "/api/bookings", json={"slot_id": slot["slot_id"], "topic": "First"}, headers=s1_h
    ).json()

    # Student 1 cancels before cancel cutoff -> releases seat.
    clock.set(datetime(2026, 12, 27, 9, 10, 0, tzinfo=timezone.utc))
    c1 = client.post(
        f"/api/bookings/{b1['booking_id']}/cancel",
        json={"reason": "Resolved issue"},
        headers=s1_h,
    )
    assert c1.status_code == 200
    assert c1.json()["status"] == "CANCELLED"

    # Student 2 can now book the freed seat.
    clock.set(datetime(2026, 12, 27, 9, 20, 0, tzinfo=timezone.utc))
    b2 = client.post(
        "/api/bookings", json={"slot_id": slot["slot_id"], "topic": "Second"}, headers=s2_h
    )
    assert b2.status_code == 201
    b2_id = b2.json()["booking_id"]

    # Tutor marks CHECKED_IN -> COMPLETED.
    clock.set(datetime(2026, 12, 27, 9, 30, 0, tzinfo=timezone.utc))
    att1 = client.post(
        f"/api/bookings/{b2_id}/attendance",
        json={"status": "CHECKED_IN", "note": "Joined lab"},
        headers=tutor_h,
    )
    assert att1.status_code == 200
    clock.set(datetime(2026, 12, 27, 9, 40, 0, tzinfo=timezone.utc))
    att2 = client.post(
        f"/api/bookings/{b2_id}/attendance",
        json={"status": "COMPLETED", "note": "Done"},
        headers=tutor_h,
    )
    assert att2.status_code == 200

    # Admin sees full append-only ledger (5 immutable events in chronological order).
    hist = client.get("/api/history", headers=admin_h).json()
    assert len(hist) == 5
    assert [(h["from_status"], h["to_status"]) for h in hist] == [
        (None, "BOOKED"),
        ("BOOKED", "CANCELLED"),
        (None, "BOOKED"),
        ("BOOKED", "CHECKED_IN"),
        ("CHECKED_IN", "COMPLETED"),
    ]


def test_rbac_enforcement_and_cross_student_denial(client: TestClient):
    tutor1_h = _get_bearer(client, "tutor1@campus.example", "TutorTestPassword!1")
    tutor2_h = _get_bearer(client, "tutor2@campus.example", "TutorTestPassword!2")
    s1_h = _get_bearer(client, "student1@campus.example", "StudentTestPassword!1")
    s2_h = _get_bearer(client, "student2@campus.example", "StudentTestPassword!2")
    admin_h = _get_bearer(client, "admin@campus.example", "AdminTestPassword!1")

    # Student cannot create slot or list users.
    assert _create_slot(client, s1_h).status_code == 403
    assert client.get("/api/users", headers=s1_h).status_code == 403
    assert client.get("/api/users", headers=tutor1_h).status_code == 403
    assert client.get("/api/users", headers=admin_h).status_code == 200

    slot = _create_slot(client, tutor1_h, capacity=2).json()
    # Tutor cannot book student slot.
    assert (
        client.post("/api/bookings", json={"slot_id": slot["slot_id"]}, headers=tutor1_h).status_code
        == 403
    )

    b1 = client.post(
        "/api/bookings", json={"slot_id": slot["slot_id"]}, headers=s1_h
    ).json()

    # Cross-student access strictly denied.
    assert client.get(f"/api/bookings/{b1['booking_id']}", headers=s2_h).status_code == 403
    assert (
        client.get(f"/api/history?booking_id={b1['booking_id']}", headers=s2_h).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/bookings/{b1['booking_id']}/cancel", json={}, headers=s2_h
        ).status_code
        == 403
    )
    # Student cannot mark attendance.
    assert (
        client.post(
            f"/api/bookings/{b1['booking_id']}/attendance",
            json={"status": "CHECKED_IN"},
            headers=s1_h,
        ).status_code
        == 403
    )
    # Another tutor cannot mark attendance or close tutor1's slot.
    assert (
        client.post(
            f"/api/bookings/{b1['booking_id']}/attendance",
            json={"status": "CHECKED_IN"},
            headers=tutor2_h,
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/slots/{slot['slot_id']}/status",
            json={"is_open": False},
            headers=tutor2_h,
        ).status_code
        == 403
    )


def test_admin_can_create_and_deactivate_user(client: TestClient):
    admin_h = _get_bearer(client, "admin@campus.example", "AdminTestPassword!1")
    created = client.post(
        "/api/users",
        json={
            "email": "student3@campus.example",
            "full_name": "Sita Shrestha",
            "role": "student",
            "password": "Student3Password!1",
        },
        headers=admin_h,
    )
    assert created.status_code == 201
    uid = created.json()["user_id"]

    # Login works before deactivation.
    tok = client.post(
        "/api/auth/token",
        json={"email": "student3@campus.example", "password": "Student3Password!1"},
    )
    assert tok.status_code == 200

    # Deactivate user -> login blocked with 403.
    deact = client.patch(
        f"/api/users/{uid}/status", json={"active": False}, headers=admin_h
    )
    assert deact.status_code == 200
    assert (
        client.post(
            "/api/auth/token",
            json={"email": "student3@campus.example", "password": "Student3Password!1"},
        ).status_code
        == 403
    )


def test_health_degraded_when_s3_bucket_missing(s3_env):
    s3_env["s3"].delete_bucket(Bucket=s3_env["store"].bucket_name)
    client = TestClient(s3_env["app"])
    resp = client.get("/health")
    assert resp.status_code == 503
    assert resp.json()["s3_reachable"] is False


def test_validation_rejects_bad_slot_times(client: TestClient):
    tutor_h = _get_bearer(client, "tutor1@campus.example", "TutorTestPassword!1")
    resp = _create_slot(
        client,
        tutor_h,
        start_at="2026-12-28T11:00:00Z",
        end_at="2026-12-28T10:00:00Z",
    )
    assert resp.status_code == 422
    resp2 = _create_slot(
        client,
        tutor_h,
        booking_cutoff_at="2026-12-28T11:00:00Z",
    )
    assert resp2.status_code == 422
