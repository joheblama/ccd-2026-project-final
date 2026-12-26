# API Reference — OfficeHours & LabSlot Tracker

Interactive OpenAPI documentation is served at `/api/docs`.

| Method | Path | Auth / Role | CSRF (cookie mode) | Purpose |
| --- | --- | --- | --- | --- |
| `GET` | `/health` | Public | No | Probes S3 reachability (`200` ok / `503` degraded) and returns UTC server time |
| `POST` | `/api/auth/login` | Public | No | Authenticates via PBKDF2-SHA256 and sets `oh_session` (`HttpOnly`) + `oh_csrf` cookies |
| `POST` | `/api/auth/token` | Public | No | Issues signed Bearer token for `curl` / Swagger API demos |
| `POST` | `/api/auth/logout` | Any | No | Clears session and CSRF cookies |
| `GET` | `/api/auth/me` | Authenticated | No | Returns active user profile, CSRF token, and expiry |
| `GET` | `/api/users` | `admin` | No | Lists all user accounts (no password hashes) |
| `POST` | `/api/users` | `admin` | Yes | Creates user + PBKDF2 credential record in S3 |
| `PATCH` | `/api/users/{user_id}/status` | `admin` | Yes | Activates or deactivates a user account |
| `GET` | `/api/slots` | Authenticated | No | Lists slots with remaining seats and cutoff window status |
| `POST` | `/api/slots` | `tutor`, `admin` | Yes | Publishes a new office-hour or lab slot |
| `PATCH` | `/api/slots/{slot_id}/status` | Owner `tutor`, `admin` | Yes | Opens or closes a slot |
| `GET` | `/api/bookings` | Role-scoped | No | Lists bookings (own for student, own slots for tutor, all for admin) |
| `GET` | `/api/bookings/{booking_id}` | Role-scoped | No | Reads a single booking (`403` on cross-student access) |
| `POST` | `/api/bookings` | `student` | Yes | Books seat enforcing capacity, overlap, duplicate, and server-clock cutoff (`409`) |
| `POST` | `/api/bookings/{booking_id}/cancel` | Owner / tutor / admin | Yes | Cancels `BOOKED` reservation (enforces server-clock cancel cutoff for students) |
| `POST` | `/api/bookings/{booking_id}/attendance` | Owner `tutor`, `admin` | Yes | Transitions status to `CHECKED_IN`, `NO_SHOW`, or `COMPLETED` |
| `GET` | `/api/history` | Role-scoped | No | Reads chronological append-only booking history ledger (`booking_id` / `slot_id` filters) |
