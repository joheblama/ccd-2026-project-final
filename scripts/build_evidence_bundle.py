"""Build report_evidence_bundle.docx and evidence/EVIDENCE-INDEX.md."""

from __future__ import annotations

import re
import struct
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt, RGBColor

_INVALID_XML_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _read_text_auto(path: Path) -> str:
    raw = path.read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = raw.decode("utf-16", errors="replace")
    elif raw.startswith(b"\xef\xbb\xbf"):
        text = raw.decode("utf-8-sig", errors="replace")
    else:
        text = raw.decode("utf-8", errors="replace")
    return _INVALID_XML_RE.sub("", text)

ROOT = Path(__file__).resolve().parent.parent
EVIDENCE = ROOT / "evidence"
OUT_DOCX = ROOT / "report_evidence_bundle.docx"
OUT_INDEX = EVIDENCE / "EVIDENCE-INDEX.md"


def _add_code_block(doc: Document, text: str, font_size: float = 8.0) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(3)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.left_indent = Inches(0.18)
    run = p.add_run(text.rstrip())
    run.font.name = "Consolas"
    run.font.size = Pt(font_size)
    run.font.color.rgb = RGBColor(0x1E, 0x29, 0x3B)


def _add_caption(doc: Document, text: str) -> None:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(2)
    p.paragraph_format.space_after = Pt(10)
    run = p.add_run(text)
    run.italic = True
    run.font.size = Pt(9)
    run.font.color.rgb = RGBColor(0x47, 0x55, 0x69)


def _add_placeholder(doc: Document, filename: str, page: str, instructions: str) -> None:
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.style = "Table Grid"
    cell = tbl.cell(0, 0)
    p = cell.paragraphs[0]
    r1 = p.add_run(f"[MANUAL SCREENSHOT PLACEHOLDER — save as evidence/{filename}]\n")
    r1.bold = True
    r1.font.size = Pt(9.5)
    r1.font.color.rgb = RGBColor(0xB4, 0x53, 0x09)
    r2 = p.add_run(f"Page to capture: {page}\nDetails: {instructions}")
    r2.font.size = Pt(9)
    r2.font.color.rgb = RGBColor(0x33, 0x41, 0x55)
    doc.add_paragraph().paragraph_format.space_after = Pt(4)


def _png_size(path: Path) -> tuple[int, int]:
    header = path.read_bytes()[:24]
    if len(header) >= 24 and header[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", header[16:24])
    return (1200, 800)


def _add_image_if_present(
    doc: Document,
    path: Path,
    caption: str,
    max_width_in: float = 6.2,
    placeholder_page: str = "",
    placeholder_details: str = "",
) -> bool:
    if path.exists():
        w, h = _png_size(path)
        width = min(max_width_in, 6.2)
        if h > 0 and (w / h) < 1.1:
            width = min(width, 5.0)
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.add_run().add_picture(str(path), width=Inches(width))
        _add_caption(doc, caption)
        return True
    _add_placeholder(doc, path.name, placeholder_page, placeholder_details)
    return False


def _add_text_file_section(doc: Document, path: Path, caption: str, max_chars: int = 8000) -> bool:
    if not path.exists():
        _add_placeholder(
            doc,
            path.name,
            f"Generate or copy {path.name}",
            "File was not found in evidence/ at build time.",
        )
        return False
    content = _read_text_auto(path).strip()
    if len(content) > max_chars:
        content = content[:max_chars] + "\n... [truncated for bundle readability]"
    _add_code_block(doc, content)
    _add_caption(doc, caption)
    return True


def _add_table(doc: Document, headers: list[str], rows: list[list[str]]) -> None:
    tbl = doc.add_table(rows=1 + len(rows), cols=len(headers))
    tbl.style = "Light Grid Accent 1"
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    for c_idx, h in enumerate(headers):
        cell = tbl.cell(0, c_idx)
        cell.text = ""
        run = cell.paragraphs[0].add_run(h)
        run.bold = True
        run.font.size = Pt(9)
    for r_idx, row in enumerate(rows, start=1):
        for c_idx, val in enumerate(row):
            cell = tbl.cell(r_idx, c_idx)
            cell.text = ""
            run = cell.paragraphs[0].add_run(val)
            run.font.size = Pt(8.5)
    doc.add_paragraph().paragraph_format.space_after = Pt(4)


def build_docx() -> None:
    doc = Document()

    # Base typography
    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10.5)

    # Title Block
    title = doc.add_heading("OfficeHours & LabSlot Tracker", level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sub = doc.add_paragraph()
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = sub.add_run(
        "COMP637 Cloud Computing Development — Compiled Evidence Bundle & Draft Technical Sections\n"
        "HTTP-Only Elastic Beanstalk Deployment (ap-southeast-2) · Updated 27 December 2026"
    )
    r.font.size = Pt(10.5)
    r.font.color.rgb = RGBColor(0x47, 0x55, 0x69)

    note = doc.add_paragraph()
    rn = note.add_run(
        "Submission Note: Target submission date is 30 December 2026 (exact Turnitin cutoff time "
        "and timezone remain UNCONFIRMED — verify in MyBeckett). Redact AWS Account ID and IAM "
        "User ID from all console screenshots prior to final turn-in."
    )
    rn.italic = True
    rn.font.size = Pt(9)
    rn.font.color.rgb = RGBColor(0xB4, 0x53, 0x09)

    # Section 1: Active AWS Architecture & Services
    doc.add_heading("1. Active AWS Services Summary", level=1)
    doc.add_paragraph(
        "The deployed OfficeHours & LabSlot Tracker environment in AWS region ap-southeast-2 "
        "(Sydney) runs on five active AWS services plus AWS Billing & Budgets for cost control. "
        "Managed relational databases (Amazon RDS / PostgreSQL), Supabase, and Lambda-only hosting "
        "are intentionally excluded. Amazon CloudFront is deferred as future work."
    )
    _add_table(
        doc,
        ["AWS Service", "Status", "Role in OfficeHours & LabSlot Tracker"],
        [
            [
                "AWS Elastic Beanstalk (PaaS)",
                "Active",
                "Hosts and manages officehours-tracker-prod (Python 3.12 on 64-bit Amazon Linux 2023), nginx reverse proxy, Procfile execution, health checks (/health), and rolling deployments.",
            ],
            [
                "Amazon EC2 (t3.micro)",
                "Active (EB-managed)",
                "Single compute instance running Uvicorn with 1 worker behind nginx so in-process threading.RLock serializes writes to Amazon S3.",
            ],
            [
                "Amazon S3 (Private Bucket)",
                "Active",
                "Private bucket (Block Public Access ON, Versioning Enabled, AES-256 SSE) storing data/{users,slots,bookings,history}.json, PBKDF2-SHA256 auth/credentials.json, and deploy/*.zip bundles.",
            ],
            [
                "AWS IAM",
                "Active",
                "Least-privilege EC2 instance profile (officehours-eb-ec2-role, scoped strictly to data/* and auth/*) plus EB service role. Zero static AWS access keys are stored on the instance or in Git.",
            ],
            [
                "Amazon CloudWatch Logs",
                "Active",
                "Streams application, nginx, and health logs from Elastic Beanstalk with 7-day retention for diagnostics and audit inspection.",
            ],
            [
                "AWS Billing & Budgets",
                "Active (Manual Governance)",
                "Tracks account spend across the single t3.micro instance, S3 storage, and log ingestion; budget alert configured to prevent unintended charges.",
            ],
        ],
    )

    # Section 2: UML Diagrams
    doc.add_heading("2. UML Diagrams (Rendered from docs/diagrams/*.puml)", level=1)
    _add_image_if_present(
        doc,
        EVIDENCE / "01_uml_use_case.png",
        "Figure 1: UML Use-Case diagram for Student, Tutor, and Admin interactions.",
    )
    _add_image_if_present(
        doc,
        EVIDENCE / "02_uml_component.png",
        "Figure 2: UML Component and deployment architecture matching the active HTTP-only Elastic Beanstalk stack (deferred CloudFront and RDS noted).",
    )
    _add_image_if_present(
        doc,
        EVIDENCE / "03_uml_sequence_booking.png",
        "Figure 3: UML Sequence diagram showing booking validation (server-clock cutoff, capacity/overlap HTTP 409) and append-only S3 history write.",
    )

    # Section 3: Source Control & Local Automated Testing
    doc.add_heading("3. Source Control & Local Verification Evidence", level=1)
    doc.add_paragraph("Repository commit snapshot (clean main branch, secrets gitignored):")
    _add_text_file_section(
        doc,
        EVIDENCE / "git_info.txt",
        "Listing 1: Git commit history snapshot (evidence/git_info.txt).",
    )
    doc.add_paragraph(
        "Automated pytest suite executed against moto-simulated private Amazon S3 covering "
        "PBKDF2-SHA256 hashing, HMAC token tampering/expiry, CSRF enforcement, S3 AES-256 writes, "
        "capacity/duplicate/overlap HTTP 409 conflicts, exact cutoff equality, RBAC denial, "
        "and the append-only booking history invariant:"
    )
    _add_text_file_section(
        doc,
        EVIDENCE / "pytest.txt",
        "Listing 2: Local automated pytest results — 16 passed, 0 failed (evidence/pytest.txt).",
    )

    # Section 4: Live HTTP-Only Deployment Evidence
    doc.add_heading("4. Live Elastic Beanstalk Deployment Evidence (HTTP-Only)", level=1)
    doc.add_paragraph(
        "Live probe output captured directly against "
        "http://officehours-tracker-prod.eba-jnecctdu.ap-southeast-2.elasticbeanstalk.com:"
    )
    _add_text_file_section(
        doc,
        EVIDENCE / "04_health_live.json",
        "Listing 3: Live GET /health response headers and JSON body showing s3_reachable=true (evidence/04_health_live.json).",
    )
    _add_text_file_section(
        doc,
        EVIDENCE / "05_aws_eb_env_status.json",
        "Listing 4: Live Elastic Beanstalk environment health, t3.micro instance, COOKIE_SECURE=false, and 7-day CloudWatch log retention (evidence/05_aws_eb_env_status.json).",
    )
    _add_text_file_section(
        doc,
        EVIDENCE / "06_aws_s3_security_and_objects.json",
        "Listing 5: Private S3 bucket public-access block, versioning, AES-256 encryption, and seeded object keys (evidence/06_aws_s3_security_and_objects.json).",
    )
    _add_text_file_section(
        doc,
        EVIDENCE / "07_aws_iam_roles_policy.json",
        "Listing 6: IAM EC2 instance-profile role and least-privilege inline S3 policy — Account ID redacted (evidence/07_aws_iam_roles_policy.json).",
    )
    _add_text_file_section(
        doc,
        EVIDENCE / "08_aws_cw_logs_tail.txt",
        "Listing 7: CloudWatch Logs group retention and recent stream verification (evidence/08_aws_cw_logs_tail.txt).",
    )
    _add_text_file_section(
        doc,
        EVIDENCE / "09_live_api_demo_transcript.txt",
        "Listing 8: Live HTTP-only API demo transcript verifying auth, S3 reads, /api/docs, and RBAC 401/403 enforcement (evidence/09_live_api_demo_transcript.txt).",
    )

    # Section 5: Manual AWS Console & Browser Screenshot Placeholders
    doc.add_heading("5. Manual Console & Browser Screenshot Slots", level=1)
    doc.add_paragraph(
        "The following authenticated AWS Console and interactive browser captures require manual "
        "login (do not share console passwords or MFA). Save each file into evidence/ with the "
        "listed filename, redacting AWS Account ID and any secret values before inserting."
    )
    _add_image_if_present(
        doc,
        EVIDENCE / "11_console_eb_health_ok.png",
        "Figure 4: AWS Elastic Beanstalk console showing officehours-tracker-prod Health = Ok (Green).",
        placeholder_page="AWS Console -> Elastic Beanstalk -> Environments -> officehours-tracker-prod",
        placeholder_details="Capture Environment overview showing Health: Ok, Platform: Python 3.12 on AL2023, and t3.micro. Redact Account ID in top-right menu.",
    )
    _add_image_if_present(
        doc,
        EVIDENCE / "12_console_s3_objects_and_encryption.png",
        "Figure 5: Amazon S3 private bucket showing data/*.json, auth/credentials.json, and Block Public Access enabled.",
        placeholder_page="AWS Console -> S3 -> officehours-tracker-***-ap-southeast-2 (Objects & Permissions/Properties)",
        placeholder_details="Show Block all public access = On, Versioning = Enabled, Default encryption = SSE-S3 (AES-256), and object prefixes data/ and auth/. Redact Account ID in bucket name/ARN.",
    )
    _add_image_if_present(
        doc,
        EVIDENCE / "13_console_iam_least_privilege.png",
        "Figure 6: IAM role officehours-eb-ec2-role showing OfficeHoursS3LeastPrivilege inline policy.",
        placeholder_page="AWS Console -> IAM -> Roles -> officehours-eb-ec2-role -> Permissions",
        placeholder_details="Expand OfficeHoursS3LeastPrivilege JSON showing s3:GetObject/PutObject limited to data/* and auth/*. Redact Account ID in ARNs.",
    )
    _add_image_if_present(
        doc,
        EVIDENCE / "14_console_cloudwatch_logs.png",
        "Figure 7: CloudWatch Logs showing 7-day retention and Elastic Beanstalk /health + API log lines.",
        placeholder_page="AWS Console -> CloudWatch -> Log groups -> /aws/elasticbeanstalk/officehours-tracker-prod/...",
        placeholder_details="Show Retention = 7 days and recent nginx/web log lines matching live test requests. Confirm zero tokens or passwords appear.",
    )
    _add_image_if_present(
        doc,
        EVIDENCE / "15_console_billing_budget.png",
        "Figure 8: AWS Billing & Budgets alert configuration protecting against unintended charges.",
        placeholder_page="AWS Console -> Billing and Cost Management -> Budgets",
        placeholder_details="Capture active budget name, threshold, and current month cost. Redact Account ID, invoice details, and payment method info.",
    )
    _add_image_if_present(
        doc,
        EVIDENCE / "16_ui_live_booking_and_history.png",
        "Figure 9: Live browser client on EB URL demonstrating booking, HTTP 409 conflict rejection, and append-only history ledger.",
        placeholder_page="Browser -> http://officehours-tracker-prod.eba-jnecctdu.ap-southeast-2.elasticbeanstalk.com/dashboard",
        placeholder_details="Ensure full deployed EB URL is visible in address bar. Show student booking, an overlap or capacity HTTP 409 banner, and append-only ledger rows.",
    )
    _add_image_if_present(
        doc,
        EVIDENCE / "17_prior_ccd3_reference.png",
        "Figure 10: Reference image(s) from ccd_3.docx (not present in C:\\Projects at bundle build time).",
        placeholder_page="Source document: ccd_3.docx (external to C:\\Projects\\ccd-2026-project-final)",
        placeholder_details="If any ccd_3.docx images are required for continuity/comparison, export and save them here or paste directly into the final report template.",
    )

    # Section 6: Draft Architectural Trade-offs, Limitations & Future Work
    doc.add_heading("6. Architectural Trade-offs, Limitations & Future Work (Draft)", level=1)
    doc.add_paragraph(
        "The active deployment reflects deliberate engineering trade-offs made to balance security, "
        "cost predictability, academic constraints, and delivery schedule for a single-module "
        "coursework deployment."
    )

    doc.add_heading("6.1 Deferral of Amazon CloudFront (HTTPS / COOKIE_SECURE=false)", level=2)
    doc.add_paragraph(
        "Single-instance Elastic Beanstalk terminates traffic over HTTP on port 80 at its nginx "
        "reverse proxy. Enabling TLS termination via Amazon CloudFront (with ViewerProtocolPolicy "
        "set to redirect-to-https) allows session cookies to carry the Secure flag so browsers "
        "transmit them exclusively over encrypted connections. In this coursework deployment, "
        "CloudFront was intentionally deferred to avoid multi-service provisioning complexity, "
        "edge-propagation delays (5–15 minutes per distribution update), and extra teardown steps "
        "inside a compressed submission window. Consequently, COOKIE_SECURE is configured as false "
        "on Elastic Beanstalk. Risk is bounded by restricting the deployment strictly to fictional "
        "seeded accounts and non-sensitive demo data, while retaining HttpOnly, SameSite=Lax, "
        "HMAC-SHA256 token signing, PBKDF2-SHA256 password hashing (200,000 iterations), and "
        "X-CSRF-Token verification on all cookie-authenticated state-changing requests. However, "
        "because HTTP does not encrypt transport payloads, credentials and session cookies remain "
        "exposed to passive network interception on untrusted networks; this configuration is "
        "strictly unsuitable for production personal data."
    )

    doc.add_heading("6.2 Deferral of Amazon RDS / PostgreSQL (Private S3 JSON Store)", level=2)
    doc.add_paragraph(
        "Using Amazon RDS (PostgreSQL) was explicitly excluded to avoid persistent relational "
        "database costs, VPC/subnet configuration overhead, and the module constraint prohibiting "
        "external Supabase PostgreSQL hosting. Instead, structured collections (users, slots, "
        "bookings, append-only history) and credential hashes reside as JSON objects inside a "
        "private, versioned, AES-256 encrypted Amazon S3 bucket accessed solely via an IAM "
        "instance profile. While Amazon S3 provides strong read-after-write consistency and high "
        "object durability, it lacks ACID transactions, row-level locking, secondary indexes, and "
        "atomic conditional appends across JSON arrays. Three concrete limitations follow:"
    )
    for bullet in [
        "Single-instance, single-worker constraint: threading.RLock serializes read-modify-write mutations only within one Uvicorn worker on one EC2 t3.micro instance. Horizontal scaling across multiple instances would introduce lost-update race conditions.",
        "Write amplification: Every booking or status update rewrites the entire bookings.json or history.json object, which performs acceptably for a single class cohort but degrades linearly with dataset size and write concurrency.",
        "Stateless session revocation: HMAC-SHA256 tokens remain valid until their 1-hour expiry unless a shared revocation list or database-backed session table is introduced (account deactivation is enforced immediately via user lookup on each request).",
    ]:
        p = doc.add_paragraph(bullet, style="List Bullet")
        p.paragraph_format.space_after = Pt(3)

    doc.add_heading("6.3 Clear Future-Work Recommendations", level=2)
    for rec in [
        "Enable HTTPS termination: Provision Amazon CloudFront (or an Application Load Balancer with an AWS Certificate Manager TLS certificate on a custom domain), enforce redirect-to-https, and switch COOKIE_SECURE=true with HSTS headers.",
        "Migrate persistence for multi-instance scale: Move structured booking and audit data to Amazon DynamoDB (with conditional writes/transactions) or Amazon RDS for PostgreSQL inside private subnets, retaining S3 strictly for immutable archives or binary exports.",
        "Add optimistic concurrency and token revocation: Introduce S3 conditional writes (If-Match ETag) as an intermediate safeguard, and store session IDs or revocation entries in a shared low-latency store (e.g., ElastiCache/DynamoDB) to support immediate forced logout.",
        "Expand observability and CI/CD: Attach CloudWatch alarms on HTTP 5xx rates and /health failures, and automate pytest execution and EB version deployment via GitHub Actions with OIDC-federated IAM roles (zero long-lived keys).",
    ]:
        p = doc.add_paragraph(rec, style="List Bullet")
        p.paragraph_format.space_after = Pt(3)

    doc.save(str(OUT_DOCX))
    print(f"Saved Word bundle: {OUT_DOCX}")


def build_index() -> None:
    rows = [
        ("git_info.txt", "Existing (text)", "Proves clean Git commit history (`937d42f`, `d529a39`) with secrets excluded."),
        ("pytest.txt", "Existing (text)", "Proves 16/16 local unit and integration tests pass against moto-simulated S3."),
        ("01_uml_use_case.png", "AGY (rendered)", "UML Use-Case diagram for Student, Tutor, and Admin roles."),
        ("02_uml_component.png", "AGY (rendered)", "UML Component/deployment diagram matching live HTTP-only EB stack + deferred CloudFront/RDS note."),
        ("03_uml_sequence_booking.png", "AGY (rendered)", "UML Sequence diagram for booking validation (HTTP 409 cutoff/capacity/overlap) and append-only history write."),
        ("04_health_live.json", "AGY (live CLI)", "Proves deployed EB `/health` returns HTTP 200, security headers, and `s3_reachable: true`."),
        ("05_aws_eb_env_status.json", "AGY (live CLI)", "Proves EB `officehours-tracker-prod` is Ready/Green, `t3.micro`, `COOKIE_SECURE=false`, 7-day CW Logs retention."),
        ("06_aws_s3_security_and_objects.json", "AGY (live CLI)", "Proves S3 Block Public Access ON, Versioning Enabled, AES-256 SSE, and seeded `data/*` + `auth/*` objects."),
        ("07_aws_iam_roles_policy.json", "AGY (live CLI, redacted)", "Proves least-privilege IAM policy scoped to `data/*` and `auth/*` with zero static keys."),
        ("08_aws_cw_logs_tail.txt", "AGY (live CLI, redacted)", "Proves CloudWatch Logs retention (7 days) and streamed Elastic Beanstalk log groups/streams."),
        ("09_live_api_demo_transcript.txt", "AGY (live HTTP)", "Proves live `/api/docs`, `/api/openapi.json`, PBKDF2 login token, S3-backed reads, and RBAC `401`/`403` denials (no passwords/tokens printed)."),
        ("11_console_eb_health_ok.png", "MANUAL placeholder", "AWS Console Elastic Beanstalk Health = Ok screenshot (redact Account ID)."),
        ("12_console_s3_objects_and_encryption.png", "MANUAL placeholder", "AWS Console S3 bucket permissions/encryption/objects screenshot (redact Account ID)."),
        ("13_console_iam_least_privilege.png", "MANUAL placeholder", "AWS Console IAM role + inline policy screenshot (redact Account ID)."),
        ("14_console_cloudwatch_logs.png", "MANUAL placeholder", "AWS Console CloudWatch Logs 7-day retention + live request lines."),
        ("15_console_billing_budget.png", "MANUAL placeholder", "AWS Console Billing & Budgets alert screenshot (redact Account ID/payment)."),
        ("16_ui_live_booking_and_history.png", "MANUAL placeholder", "Live browser screenshot showing deployed EB URL, booking, HTTP 409 rejection, and append-only ledger."),
        ("17_prior_ccd3_reference.png", "MANUAL placeholder", "Optional exported images from `ccd_3.docx` (not present inside `C:\\Projects`)."),
    ]
    lines = [
        "# Evidence Index — OfficeHours & LabSlot Tracker (COMP637)",
        "",
        "Updated: 27 December 2026 (Phase 3, HTTP-only Elastic Beanstalk deployment, `ap-southeast-2`).",
        "Account IDs and secrets are redacted from all CLI outputs. Submission cutoff time/timezone on 30 December 2026 remains **unconfirmed**.",
        "",
        "| File | Owner / Type | What It Proves | Status |",
        "| --- | --- | --- | --- |",
    ]
    for fname, owner, desc in rows:
        exists = (EVIDENCE / fname).exists()
        status = "Saved" if exists else "Pending manual capture"
        lines.append(f"| `{fname}` | {owner} | {desc} | {status} |")
    lines.append("")
    lines.append("Compiled Word bundle: `report_evidence_bundle.docx` (project root).")
    OUT_INDEX.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Saved evidence index: {OUT_INDEX}")


if __name__ == "__main__":
    build_docx()
    build_index()
