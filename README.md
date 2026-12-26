# OfficeHours & LabSlot Tracker (COMP637)

Original cloud web service and browser client built for the COMP637 *Cloud Computing Development* practical experience report.

- **Deadline:** 30 December 2026 *(exact cutoff time and timezone unconfirmed — verify in MyBeckett)*
- **Stack:** Python 3.12 · FastAPI · Pydantic v2 · Uvicorn · Jinja2 + vanilla JS · AWS Elastic Beanstalk (PaaS, `ap-southeast-2`) · CloudFront HTTPS · Private Amazon S3 JSON/auth store
- **Explicit Exclusions:** No Supabase, no PostgreSQL, no RDS, no Lambda-only scope.

## Core Rules
1. **Capacity & overlap enforcement** (duplicate, full slot, or overlapping booking returns HTTP `409 Conflict`).
2. **Server-clock cutoff enforcement** (UTC; exact equality closes booking/cancellation with HTTP `409`).
3. **Append-only booking history** (every transition appends an immutable timestamped event to `data/history.json`).

## Local Verification
```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -v
```

## Key Directories
- `app/` — FastAPI service, PBKDF2-SHA256 + HMAC auth, S3 store, Jinja2 UI, static assets
- `tests/` — `pytest` suite with `moto`-simulated private S3
- `scripts/` — PowerShell AWS CLI scripts (`package_eb.ps1`, `deploy_aws.ps1`, `seed_remote.ps1`, `smoke_test.ps1`, `teardown_aws.ps1`)
- `docs/` — Architecture, API table, deployment guide, and PlantUML diagrams (`docs/diagrams/*.puml`)
