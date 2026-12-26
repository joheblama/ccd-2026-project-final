# Architecture — OfficeHours & LabSlot Tracker

## Overview
- **Service:** Python 3.12, FastAPI, Pydantic v2, Uvicorn (single worker)
- **Client:** Same-origin Jinja2 HTML templates + vanilla JS `fetch` client (`X-CSRF-Token`) + Swagger UI (`/api/docs`)
- **Hosting (PaaS):** AWS Elastic Beanstalk (`SingleInstance`, Amazon Linux 2023, Python 3.12, `ap-southeast-2`)
- **HTTPS Edge:** Amazon CloudFront redirecting HTTP → HTTPS (so `Secure` cookies work behind single-instance EB)
- **Persistence & Auth:** Single private Amazon S3 bucket (`Block Public Access`, versioning enabled, `AES256` SSE) accessed via an IAM instance profile (no static AWS keys)

## Private S3 Object Layout
| Key | Purpose |
| --- | --- |
| `data/users.json` | User profiles (no password hashes) |
| `data/slots.json` | Office-hour and lab-slot definitions |
| `data/bookings.json` | Current booking states |
| `data/history.json` | Append-only immutable booking audit events |
| `auth/credentials.json` | Salted PBKDF2-SHA256 hashes (200,000 iterations) |

## Honest Design Limits (for Section 2.5 & 3.3)
1. **Single instance & single worker:** `threading.RLock()` serializes S3 read-modify-write mutations inside one process; horizontal scaling requires an atomic database or distributed lock.
2. **Stateless session tokens:** HMAC-SHA256 signed 1-hour tokens cannot be revoked individually before expiry without a server-side revocation list.
3. **One JSON document per collection:** Appropriate for a single module/department, but unsuitable for high-concurrency multi-tenant workloads due to full-collection write amplification.
4. **No Supabase, no PostgreSQL, no RDS, no Lambda-only scope.**
