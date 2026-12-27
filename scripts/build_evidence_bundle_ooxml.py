"""Zero-dependency OOXML (.docx) compiler for OfficeHours & LabSlot Tracker evidence bundle.

Generates a standards-compliant Word document (.docx) directly via stdlib zipfile +
OOXML markup when PyPI/lxml downloads are unavailable, and updates evidence/EVIDENCE-INDEX.md.
"""

from __future__ import annotations

import re
import struct
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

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

EMU_PER_INCH = 914400


def _png_size(path: Path) -> tuple[int, int]:
    header = path.read_bytes()[:24]
    if len(header) >= 24 and header[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", header[16:24])
    return (1200, 800)


class DocxBuilder:
    def __init__(self) -> None:
        self._body: list[str] = []
        self._images: list[tuple[str, str, Path]] = []  # (rId, media_name, src_path)
        self._next_rid = 2  # rId1 reserved for styles.xml
        self._next_docpr = 1

    def heading(self, text: str, level: int = 1) -> None:
        size = {0: 36, 1: 28, 2: 22}.get(level, 20)
        color = "0F172A" if level <= 1 else "1D4ED8"
        align = '<w:jc w:val="center"/>' if level == 0 else ""
        before = "240" if level == 1 else ("180" if level == 2 else "0")
        style = f'<w:pStyle w:val="Heading{level}"/>' if level in (1, 2) else ""
        self._body.append(
            f'<w:p><w:pPr>{style}{align}'
            f'<w:spacing w:before="{before}" w:after="100"/></w:pPr>'
            f'<w:r><w:rPr><w:b/><w:color w:val="{color}"/>'
            f'<w:sz w:val="{size}"/><w:szCs w:val="{size}"/></w:rPr>'
            f'<w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p>'
        )

    def paragraph(
        self,
        text: str,
        *,
        italic: bool = False,
        bold: bool = False,
        color: str = "1E293B",
        size_pt: float = 10.5,
        align: str = "left",
        space_after: int = 120,
    ) -> None:
        sz = int(size_pt * 2)
        b_tag = "<w:b/>" if bold else ""
        i_tag = "<w:i/>" if italic else ""
        jc = f'<w:jc w:val="{align}"/>' if align != "left" else ""
        runs = []
        for idx, line in enumerate(text.split("\n")):
            if idx > 0:
                runs.append("<w:br/>")
            runs.append(f'<w:t xml:space="preserve">{escape(line)}</w:t>')
        self._body.append(
            f'<w:p><w:pPr>{jc}<w:spacing w:after="{space_after}"/></w:pPr>'
            f'<w:r><w:rPr>{b_tag}{i_tag}<w:color w:val="{color}"/>'
            f'<w:sz w:val="{sz}"/><w:szCs w:val="{sz}"/></w:rPr>'
            f'{"".join(runs)}</w:r></w:p>'
        )

    def bullet(self, lead: str, text: str) -> None:
        self._body.append(
            '<w:p><w:pPr><w:ind w:left="420" w:hanging="220"/>'
            '<w:spacing w:after="70"/></w:pPr>'
            '<w:r><w:rPr><w:sz w:val="20"/><w:szCs w:val="20"/></w:rPr>'
            '<w:t xml:space="preserve">•  </w:t></w:r>'
            '<w:r><w:rPr><w:b/><w:color w:val="0F172A"/>'
            '<w:sz w:val="20"/><w:szCs w:val="20"/></w:rPr>'
            f'<w:t xml:space="preserve">{escape(lead)}</w:t></w:r>'
            '<w:r><w:rPr><w:color w:val="1E293B"/>'
            '<w:sz w:val="20"/><w:szCs w:val="20"/></w:rPr>'
            f'<w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p>'
        )

    def caption(self, text: str) -> None:
        self.paragraph(
            text,
            italic=True,
            color="475569",
            size_pt=9.0,
            align="center",
            space_after=180,
        )

    def code_block(self, text: str) -> None:
        lines = text.rstrip().replace("\r\n", "\n").split("\n")
        inner = []
        for idx, line in enumerate(lines):
            if idx > 0:
                inner.append("<w:br/>")
            inner.append(f'<w:t xml:space="preserve">{escape(line)}</w:t>')
        self._body.append(
            '<w:tbl><w:tblPr><w:tblW w:w="9360" w:type="dxa"/>'
            '<w:tblBorders>'
            '<w:top w:val="single" w:sz="4" w:color="CBD5E1"/>'
            '<w:left w:val="single" w:sz="16" w:color="1D4ED8"/>'
            '<w:bottom w:val="single" w:sz="4" w:color="CBD5E1"/>'
            '<w:right w:val="single" w:sz="4" w:color="CBD5E1"/>'
            '</w:tblBorders>'
            '<w:tblCellMar><w:top w:w="80" w:type="dxa"/>'
            '<w:left w:w="140" w:type="dxa"/><w:bottom w:w="80" w:type="dxa"/>'
            '<w:right w:w="120" w:type="dxa"/></w:tblCellMar></w:tblPr>'
            '<w:tblGrid><w:gridCol w:w="9360"/></w:tblGrid>'
            '<w:tr><w:tc><w:tcPr><w:tcW w:w="9360" w:type="dxa"/>'
            '<w:shd w:val="clear" w:color="auto" w:fill="F8FAFC"/></w:tcPr>'
            '<w:p><w:pPr><w:spacing w:before="0" w:after="0" w:line="220" w:lineRule="auto"/></w:pPr>'
            '<w:r><w:rPr><w:rFonts w:ascii="Consolas" w:hAnsi="Consolas"/>'
            '<w:color w:val="1E293B"/><w:sz w:val="15"/><w:szCs w:val="15"/></w:rPr>'
            f'{"".join(inner)}</w:r></w:p></w:tc></w:tr></w:tbl>'
        )

    def placeholder(self, filename: str, page: str, details: str) -> None:
        self._body.append(
            '<w:tbl><w:tblPr><w:tblW w:w="9360" w:type="dxa"/>'
            '<w:tblBorders>'
            '<w:top w:val="dashed" w:sz="6" w:color="D97706"/>'
            '<w:left w:val="dashed" w:sz="6" w:color="D97706"/>'
            '<w:bottom w:val="dashed" w:sz="6" w:color="D97706"/>'
            '<w:right w:val="dashed" w:sz="6" w:color="D97706"/>'
            '</w:tblBorders>'
            '<w:tblCellMar><w:top w:w="100" w:type="dxa"/>'
            '<w:left w:w="160" w:type="dxa"/><w:bottom w:w="100" w:type="dxa"/>'
            '<w:right w:w="160" w:type="dxa"/></w:tblCellMar></w:tblPr>'
            '<w:tblGrid><w:gridCol w:w="9360"/></w:tblGrid>'
            '<w:tr><w:tc><w:tcPr><w:tcW w:w="9360" w:type="dxa"/>'
            '<w:shd w:val="clear" w:color="auto" w:fill="FFFBEB"/></w:tcPr>'
            '<w:p><w:pPr><w:spacing w:after="40"/></w:pPr>'
            '<w:r><w:rPr><w:b/><w:color w:val="B45309"/>'
            '<w:sz w:val="19"/><w:szCs w:val="19"/></w:rPr>'
            f'<w:t xml:space="preserve">[MANUAL SCREENSHOT PLACEHOLDER — save as evidence/{escape(filename)}]</w:t></w:r></w:p>'
            '<w:p><w:pPr><w:spacing w:after="20"/></w:pPr>'
            '<w:r><w:rPr><w:b/><w:sz w:val="18"/><w:szCs w:val="18"/></w:rPr>'
            '<w:t xml:space="preserve">Page to capture: </w:t></w:r>'
            '<w:r><w:rPr><w:sz w:val="18"/><w:szCs w:val="18"/></w:rPr>'
            f'<w:t xml:space="preserve">{escape(page)}</w:t></w:r></w:p>'
            '<w:p><w:pPr><w:spacing w:after="0"/></w:pPr>'
            '<w:r><w:rPr><w:b/><w:sz w:val="18"/><w:szCs w:val="18"/></w:rPr>'
            '<w:t xml:space="preserve">Details: </w:t></w:r>'
            '<w:r><w:rPr><w:sz w:val="18"/><w:szCs w:val="18"/></w:rPr>'
            f'<w:t xml:space="preserve">{escape(details)}</w:t></w:r></w:p>'
            '</w:tc></w:tr></w:tbl>'
        )
        self.paragraph("", space_after=60)

    def table(self, headers: list[str], rows: list[list[str]], col_widths: list[int]) -> None:
        total = sum(col_widths)
        grid = "".join(f'<w:gridCol w:w="{w}"/>' for w in col_widths)
        tr_xml = []

        hdr_cells = []
        for h, w in zip(headers, col_widths):
            hdr_cells.append(
                f'<w:tc><w:tcPr><w:tcW w:w="{w}" w:type="dxa"/>'
                '<w:shd w:val="clear" w:color="auto" w:fill="1E3A8A"/></w:tcPr>'
                '<w:p><w:pPr><w:spacing w:before="40" w:after="40"/></w:pPr>'
                '<w:r><w:rPr><w:b/><w:color w:val="FFFFFF"/>'
                '<w:sz w:val="18"/><w:szCs w:val="18"/></w:rPr>'
                f'<w:t xml:space="preserve">{escape(h)}</w:t></w:r></w:p></w:tc>'
            )
        tr_xml.append(f'<w:tr>{"".join(hdr_cells)}</w:tr>')

        for r_idx, row in enumerate(rows):
            fill = "F8FAFC" if r_idx % 2 == 1 else "FFFFFF"
            cells = []
            for val, w in zip(row, col_widths):
                cells.append(
                    f'<w:tc><w:tcPr><w:tcW w:w="{w}" w:type="dxa"/>'
                    f'<w:shd w:val="clear" w:color="auto" w:fill="{fill}"/></w:tcPr>'
                    '<w:p><w:pPr><w:spacing w:before="30" w:after="30"/></w:pPr>'
                    '<w:r><w:rPr><w:color w:val="1E293B"/>'
                    '<w:sz w:val="17"/><w:szCs w:val="17"/></w:rPr>'
                    f'<w:t xml:space="preserve">{escape(val)}</w:t></w:r></w:p></w:tc>'
                )
            tr_xml.append(f'<w:tr>{"".join(cells)}</w:tr>')

        self._body.append(
            f'<w:tbl><w:tblPr><w:tblW w:w="{total}" w:type="dxa"/>'
            '<w:tblBorders>'
            '<w:top w:val="single" w:sz="4" w:color="CBD5E1"/>'
            '<w:left w:val="single" w:sz="4" w:color="CBD5E1"/>'
            '<w:bottom w:val="single" w:sz="4" w:color="CBD5E1"/>'
            '<w:right w:val="single" w:sz="4" w:color="CBD5E1"/>'
            '<w:insideH w:val="single" w:sz="4" w:color="E2E8F0"/>'
            '<w:insideV w:val="single" w:sz="4" w:color="E2E8F0"/>'
            '</w:tblBorders>'
            '<w:tblCellMar><w:top w:w="50" w:type="dxa"/>'
            '<w:left w:w="90" w:type="dxa"/><w:bottom w:w="50" w:type="dxa"/>'
            '<w:right w:w="90" w:type="dxa"/></w:tblCellMar></w:tblPr>'
            f'<w:tblGrid>{grid}</w:tblGrid>{"".join(tr_xml)}</w:tbl>'
        )
        self.paragraph("", space_after=80)

    def image(self, path: Path, caption: str, max_width_in: float = 6.2) -> None:
        w_px, h_px = _png_size(path)
        width_in = max_width_in
        if h_px > 0 and (w_px / h_px) < 1.0:
            width_in = min(width_in, 4.4)
        cx = int(width_in * EMU_PER_INCH)
        cy = int(cx * (h_px / max(1, w_px)))
        max_cy = int(7.2 * EMU_PER_INCH)
        if cy > max_cy:
            scale = max_cy / cy
            cy = max_cy
            cx = int(cx * scale)

        rid = f"rId{self._next_rid}"
        self._next_rid += 1
        docpr_id = self._next_docpr
        self._next_docpr += 1
        media_name = f"image{docpr_id}.png"
        self._images.append((rid, media_name, path))

        self._body.append(
            '<w:p><w:pPr><w:jc w:val="center"/><w:spacing w:before="80" w:after="40"/></w:pPr>'
            '<w:r><w:drawing>'
            '<wp:inline distT="0" distB="0" distL="0" distR="0">'
            f'<wp:extent cx="{cx}" cy="{cy}"/>'
            '<wp:effectExtent l="0" t="0" r="0" b="0"/>'
            f'<wp:docPr id="{docpr_id}" name="Picture {docpr_id}"/>'
            '<wp:cNvGraphicFramePr>'
            '<a:graphicFrameLocks xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" noChangeAspect="1"/>'
            '</wp:cNvGraphicFramePr>'
            '<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
            '<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
            '<pic:nvPicPr>'
            f'<pic:cNvPr id="{docpr_id}" name="{escape(path.name)}"/>'
            '<pic:cNvPicPr/>'
            '</pic:nvPicPr>'
            '<pic:blipFill>'
            f'<a:blip r:embed="{rid}"/>'
            '<a:stretch><a:fillRect/></a:stretch>'
            '</pic:blipFill>'
            '<pic:spPr>'
            f'<a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
            '</pic:spPr>'
            '</pic:pic>'
            '</a:graphicData>'
            '</a:graphic>'
            '</wp:inline></w:drawing></w:r></w:p>'
        )
        self.caption(caption)

    def save(self, out_path: Path) -> None:
        content_types = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Default Extension="png" ContentType="image/png"/>'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
            '</Types>'
        )
        root_rels = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
            '</Relationships>'
        )
        doc_rels_items = [
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        ]
        for rid, media_name, _ in self._images:
            doc_rels_items.append(
                f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/{media_name}"/>'
            )
        doc_rels = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'{"".join(doc_rels_items)}'
            '</Relationships>'
        )
        styles_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            '<w:docDefaults><w:rPrDefault><w:rPr>'
            '<w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri"/>'
            '<w:sz w:val="21"/><w:szCs w:val="21"/>'
            '</w:rPr></w:rPrDefault></w:docDefaults>'
            '<w:style w:type="paragraph" w:default="1" w:styleId="Normal">'
            '<w:name w:val="Normal"/></w:style>'
            '<w:style w:type="paragraph" w:styleId="Heading1">'
            '<w:name w:val="heading 1"/><w:basedOn w:val="Normal"/>'
            '<w:pPr><w:keepNext/><w:outlineLvl w:val="0"/></w:pPr></w:style>'
            '<w:style w:type="paragraph" w:styleId="Heading2">'
            '<w:name w:val="heading 2"/><w:basedOn w:val="Normal"/>'
            '<w:pPr><w:keepNext/><w:outlineLvl w:val="1"/></w:pPr></w:style>'
            '</w:styles>'
        )
        document_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<w:document '
            'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
            'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing">'
            '<w:body>'
            f'{"".join(self._body)}'
            '<w:sectPr>'
            '<w:pgSz w:w="11906" w:h="16838"/>'
            '<w:pgMar w:top="1080" w:right="1080" w:bottom="1080" w:left="1080" w:header="720" w:footer="720" w:gutter="0"/>'
            '</w:sectPr>'
            '</w:body></w:document>'
        )

        with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("[Content_Types].xml", content_types.encode("utf-8"))
            zf.writestr("_rels/.rels", root_rels.encode("utf-8"))
            zf.writestr("word/_rels/document.xml.rels", doc_rels.encode("utf-8"))
            zf.writestr("word/styles.xml", styles_xml.encode("utf-8"))
            zf.writestr("word/document.xml", document_xml.encode("utf-8"))
            for _, media_name, src_path in self._images:
                zf.write(src_path, arcname=f"word/media/{media_name}")


def _embed_text(doc: DocxBuilder, filename: str, caption: str) -> None:
    path = EVIDENCE / filename
    if path.exists():
        doc.code_block(_read_text_auto(path))
        doc.caption(caption)
    else:
        doc.placeholder(filename, f"Generate or copy {filename}", "File missing from evidence/ at build time.")


def _embed_img(
    doc: DocxBuilder,
    filename: str,
    caption: str,
    placeholder_page: str = "",
    placeholder_details: str = "",
) -> None:
    path = EVIDENCE / filename
    if path.exists():
        doc.image(path, caption)
    else:
        doc.placeholder(filename, placeholder_page, placeholder_details)


def build_bundle() -> None:
    doc = DocxBuilder()

    doc.heading("OfficeHours & LabSlot Tracker", level=0)
    doc.paragraph(
        "COMP637 Cloud Computing Development — Compiled Evidence Bundle & Draft Technical Sections\n"
        "HTTP-Only Elastic Beanstalk Deployment (ap-southeast-2) · Updated 27 December 2026",
        color="475569",
        size_pt=10.5,
        align="center",
        space_after=100,
    )
    doc.paragraph(
        "Submission Note: Target submission date is 30 December 2026 (exact Turnitin cutoff time "
        "and timezone remain UNCONFIRMED — verify in MyBeckett). Redact AWS Account ID and IAM "
        "User ID from all console screenshots prior to final submission.",
        italic=True,
        color="B45309",
        size_pt=9.0,
        space_after=180,
    )

    doc.heading("1. Active AWS Services Summary", level=1)
    doc.paragraph(
        "The deployed OfficeHours & LabSlot Tracker environment in AWS region ap-southeast-2 "
        "(Sydney) uses five active AWS services plus AWS Billing & Budgets for cost governance. "
        "Amazon RDS / PostgreSQL, Supabase, and Lambda-only hosting are intentionally excluded. "
        "Amazon CloudFront (HTTPS) is deferred as future work."
    )
    doc.table(
        ["AWS Service", "Status", "Role in OfficeHours & LabSlot Tracker"],
        [
            [
                "AWS Elastic Beanstalk (PaaS)",
                "Active",
                "Hosts and manages officehours-tracker-prod (Python 3.12 on 64-bit Amazon Linux 2023 v4.16.0), nginx reverse proxy, Procfile execution, /health checks, and rolling deployments.",
            ],
            [
                "Amazon EC2 (t3.micro)",
                "Active (EB-managed)",
                "Single compute instance running Uvicorn with 1 worker behind nginx so in-process threading.RLock serializes mutations to Amazon S3.",
            ],
            [
                "Amazon S3 (Private Bucket)",
                "Active",
                "Private bucket (all 4 Block Public Access flags ON, Versioning Enabled, AES-256 SSE) storing data/{users,slots,bookings,history}.json, PBKDF2-SHA256 auth/credentials.json, and deploy/*.zip.",
            ],
            [
                "AWS IAM",
                "Active",
                "Least-privilege EC2 instance profile (officehours-eb-ec2-role, inline policy scoped strictly to data/* and auth/*) plus EB service role. Zero static AWS access keys stored on the instance or in Git.",
            ],
            [
                "Amazon CloudWatch Logs",
                "Active",
                "Streams 7 Elastic Beanstalk log groups (eb-engine, eb-hooks, httpd, nginx, web.stdout) with 7-day retention for diagnostics and audit inspection.",
            ],
            [
                "AWS Billing & Budgets",
                "Active (Manual Governance)",
                "Tracks spend across the t3.micro EC2 instance, S3 storage, and CloudWatch log ingestion; budget alert prevents unexpected charges.",
            ],
        ],
        [2400, 1760, 5200],
    )

    doc.heading("2. UML Diagrams (Rendered from docs/diagrams/*.puml)", level=1)
    _embed_img(
        doc,
        "01_uml_use_case.png",
        "Figure 1: UML Use-Case diagram for Student, Tutor, and Admin interactions.",
    )
    _embed_img(
        doc,
        "02_uml_component.png",
        "Figure 2: UML Component and deployment diagram reflecting the active HTTP-only Elastic Beanstalk stack (deferred CloudFront and RDS noted).",
    )
    _embed_img(
        doc,
        "03_uml_sequence_booking.png",
        "Figure 3: UML Sequence diagram showing booking validation (server-clock cutoff, capacity/overlap HTTP 409) and append-only S3 history write.",
    )

    doc.heading("3. Source Control & Local Automated Testing Evidence", level=1)
    doc.paragraph("Clean GitHub repository snapshot (main branch, secrets and bundles gitignored):")
    _embed_text(doc, "git_info.txt", "Listing 1: Git commit history snapshot (evidence/git_info.txt).")
    doc.paragraph(
        "Local automated pytest suite run against moto-simulated private Amazon S3 verifying "
        "PBKDF2-SHA256 hashing, HMAC token tampering/expiry, CSRF checks, S3 AES-256 writes, "
        "capacity/duplicate/overlap HTTP 409 conflicts, exact UTC cutoff equality, RBAC denial, "
        "and the append-only booking history ledger:"
    )
    _embed_text(doc, "pytest.txt", "Listing 2: Automated pytest output — 16 passed, 0 failed (evidence/pytest.txt).")

    doc.heading("4. Live HTTP-Only Elastic Beanstalk Deployment Evidence", level=1)
    doc.paragraph(
        "Non-destructive live probes captured against "
        "http://officehours-tracker-prod.eba-jnecctdu.ap-southeast-2.elasticbeanstalk.com "
        "and AWS CLI (Account ID, IAM User ID, passwords, and tokens redacted):"
    )
    _embed_text(doc, "04_health_live.json", "Listing 3: Live GET /health response headers and JSON body confirming s3_reachable=true (evidence/04_health_live.json).")
    _embed_text(doc, "05_aws_eb_env_status.json", "Listing 4: Live Elastic Beanstalk status (Ready/Green/Ok), t3.micro, COOKIE_SECURE=false, and 7-day CloudWatch retention (evidence/05_aws_eb_env_status.json).")
    _embed_text(doc, "06_aws_s3_security_and_objects.json", "Listing 5: Private S3 Block Public Access, versioning, AES-256 SSE, and seeded objects (evidence/06_aws_s3_security_and_objects.json).")
    _embed_text(doc, "07_aws_iam_roles_policy.json", "Listing 6: IAM EC2 role and least-privilege OfficeHoursS3LeastPrivilege inline policy — Account ID redacted (evidence/07_aws_iam_roles_policy.json).")
    _embed_text(doc, "08_aws_cw_logs_tail.txt", "Listing 7: CloudWatch Logs groups (7-day retention) and recent EB engine stream (evidence/08_aws_cw_logs_tail.txt).")
    _embed_text(doc, "09_live_api_demo_transcript.txt", "Listing 8: Live HTTP-only API demo verifying /api/docs, PBKDF2 login, S3 reads, and RBAC 401/403 denials (evidence/09_live_api_demo_transcript.txt).")

    doc.heading("5. Manual AWS Console & Browser Screenshot Slots", level=1)
    doc.paragraph(
        "Authenticated AWS Console and interactive browser captures require manual login. "
        "Save each PNG into evidence/ using the filename below, redacting AWS Account ID and "
        "any secret values before inserting them into the final report."
    )
    _embed_img(
        doc,
        "11_console_eb_health_ok.png",
        "Figure 4: AWS Elastic Beanstalk console showing officehours-tracker-prod Health = Ok.",
        "AWS Console -> Elastic Beanstalk -> Environments -> officehours-tracker-prod",
        "Capture Environment overview showing Health: Ok, Python 3.12 on AL2023, and t3.micro. Redact Account ID.",
    )
    _embed_img(
        doc,
        "12_console_s3_objects_and_encryption.png",
        "Figure 5: Amazon S3 private bucket showing data/*.json, auth/credentials.json, Block Public Access, and AES-256 encryption.",
        "AWS Console -> S3 -> officehours-tracker-***-ap-southeast-2 (Objects & Permissions/Properties)",
        "Show Block all public access = On, Versioning = Enabled, SSE-S3 (AES-256), and data/ + auth/ prefixes. Redact Account ID.",
    )
    _embed_img(
        doc,
        "13_console_iam_least_privilege.png",
        "Figure 6: IAM role officehours-eb-ec2-role showing OfficeHoursS3LeastPrivilege inline policy.",
        "AWS Console -> IAM -> Roles -> officehours-eb-ec2-role -> Permissions",
        "Expand OfficeHoursS3LeastPrivilege JSON scoped to data/* and auth/*. Redact Account ID in ARNs.",
    )
    _embed_img(
        doc,
        "14_console_cloudwatch_logs.png",
        "Figure 7: CloudWatch Logs showing 7-day retention and Elastic Beanstalk /health + API log lines.",
        "AWS Console -> CloudWatch -> Log groups -> /aws/elasticbeanstalk/officehours-tracker-prod/...",
        "Show Retention = 7 days and recent nginx/web.stdout lines matching live requests. Confirm zero secrets appear.",
    )
    _embed_img(
        doc,
        "15_console_billing_budget.png",
        "Figure 8: AWS Billing & Budgets alert protecting against unintended spend.",
        "AWS Console -> Billing and Cost Management -> Budgets",
        "Capture active budget threshold and current spend. Redact Account ID and payment method details.",
    )
    _embed_img(
        doc,
        "16_ui_live_booking_and_history.png",
        "Figure 9: Live browser client on deployed EB URL showing booking, HTTP 409 conflict rejection, and append-only ledger.",
        "Browser -> http://officehours-tracker-prod.eba-jnecctdu.ap-southeast-2.elasticbeanstalk.com/dashboard",
        "Keep full EB URL visible in address bar. Show a booking, an overlap/capacity HTTP 409 banner, and history rows.",
    )
    _embed_img(
        doc,
        "17_prior_ccd3_reference.png",
        "Figure 10: Prior reference image(s) from ccd_3.docx (external to C:\\Projects).",
        "Source document: ccd_3.docx (not located inside C:\\Projects\\ccd-2026-project-final)",
        "If any ccd_3.docx images are needed in the compiled bundle, export them to evidence/17_prior_ccd3_reference.png.",
    )

    doc.heading("6. Architectural Trade-offs, Limitations & Future Work (Draft)", level=1)
    doc.paragraph(
        "The active deployment reflects deliberate engineering trade-offs balancing security, "
        "cost predictability, module constraints, and delivery schedule for a single-class "
        "coursework demonstration."
    )

    doc.heading("6.1 Deferral of Amazon CloudFront (HTTPS / COOKIE_SECURE=false)", level=2)
    doc.paragraph(
        "Single-instance Elastic Beanstalk terminates traffic over HTTP on port 80 at its nginx "
        "reverse proxy. Adding Amazon CloudFront TLS termination (redirect-to-https) allows "
        "session cookies to carry the Secure flag so browsers transmit them only over encrypted "
        "connections. In this deployment, CloudFront was intentionally deferred to avoid "
        "extra multi-service provisioning complexity, edge propagation delays (5–15 minutes per "
        "change), and additional teardown steps inside the final submission window. As a result, "
        "COOKIE_SECURE is set to false. Risk is bounded strictly by using fictional seeded "
        "accounts and non-sensitive demo data, while retaining HttpOnly, SameSite=Lax, "
        "HMAC-SHA256 signed 1-hour tokens, PBKDF2-SHA256 password hashing (200,000 iterations), "
        "and X-CSRF-Token verification on cookie-authenticated mutations. Because plain HTTP does "
        "not encrypt traffic in transit, credentials and cookies remain exposed to passive "
        "interception on untrusted networks; this configuration is unsuitable for production "
        "personal data."
    )

    doc.heading("6.2 Deferral of Amazon RDS / PostgreSQL (Private S3 JSON Store)", level=2)
    doc.paragraph(
        "Amazon RDS (PostgreSQL) was deferred to avoid ongoing managed-database charges, "
        "VPC/subnet setup overhead, and the module prohibition on external Supabase PostgreSQL. "
        "Structured collections (users, slots, bookings, append-only history) and credential "
        "hashes are instead stored as JSON objects inside a private, versioned, AES-256 encrypted "
        "Amazon S3 bucket accessed solely via an IAM instance profile. Although S3 offers strong "
        "read-after-write consistency and high durability, it lacks ACID transactions, row-level "
        "locking, secondary indexes, and atomic array appends:"
    )
    doc.bullet(
        "Single-instance, single-worker constraint: ",
        "threading.RLock serializes read-modify-write mutations only within one Uvicorn worker on one EC2 t3.micro instance. Scaling horizontally would introduce lost-update race conditions.",
    )
    doc.bullet(
        "Write amplification: ",
        "Every booking or attendance transition rewrites the entire bookings.json or history.json object, acceptable for a single module cohort but unsuitable for high-concurrency multi-tenant traffic.",
    )
    doc.bullet(
        "Stateless session revocation: ",
        "HMAC-SHA256 tokens stay valid until their 1-hour expiry unless paired with a shared revocation list (account deactivation is still checked on each request).",
    )

    doc.heading("6.3 Future-Work Recommendations", level=2)
    doc.bullet(
        "Enable HTTPS termination: ",
        "Deploy Amazon CloudFront (or an Application Load Balancer with ACM TLS certificate on a custom domain), enforce redirect-to-https, enable COOKIE_SECURE=true, and add HSTS headers.",
    )
    doc.bullet(
        "Adopt transactional persistence for scale: ",
        "Migrate structured booking/audit data to Amazon DynamoDB (conditional writes/transactions) or Amazon RDS for PostgreSQL in private subnets, retaining S3 for immutable archives.",
    )
    doc.bullet(
        "Add optimistic concurrency & token revocation: ",
        "Use S3 conditional writes (If-Match ETag) as an interim safeguard and add a shared session/revocation store for immediate forced logout.",
    )
    doc.bullet(
        "Expand observability & CI/CD: ",
        "Attach CloudWatch alarms on HTTP 5xx rates and /health failures, and automate pytest and EB deployments via GitHub Actions with OIDC-federated IAM roles.",
    )

    doc.save(OUT_DOCX)
    print(f"Saved Word bundle: {OUT_DOCX} ({OUT_DOCX.stat().st_size} bytes)")


def build_index() -> None:
    rows = [
        ("git_info.txt", "Existing (text)", "Proves clean Git commit history (`937d42f`, `d529a39`) with secrets excluded."),
        ("pytest.txt", "Existing (text)", "Proves 16/16 local unit and integration tests pass against moto-simulated S3."),
        ("01_uml_use_case.png", "AGY (rendered)", "UML Use-Case diagram for Student, Tutor, and Admin roles."),
        ("02_uml_component.png", "AGY (rendered)", "UML Component/deployment diagram matching live HTTP-only EB stack + deferred CloudFront/RDS note."),
        ("03_uml_sequence_booking.png", "AGY (rendered)", "UML Sequence diagram for booking validation (HTTP 409 cutoff/capacity/overlap) and append-only history write."),
        ("04_health_live.json", "AGY (live CLI)", "Proves deployed EB `/health` returns HTTP 200, security headers, and `s3_reachable: true`."),
        ("05_aws_eb_env_status.json", "AGY (live CLI)", "Proves EB `officehours-tracker-prod` is Ready/Green/Ok, `t3.micro`, `COOKIE_SECURE=false`, 7-day CW Logs retention."),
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
        "Account IDs, IAM User IDs, passwords, and tokens are redacted from all CLI outputs. Submission cutoff time/timezone on 30 December 2026 remains **unconfirmed**.",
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
    build_bundle()
    build_index()
