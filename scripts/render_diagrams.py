"""Render PlantUML diagrams in docs/diagrams/ into PNGs inside evidence/."""

from __future__ import annotations

import base64
import string
import sys
import zlib
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
DIAGRAMS_DIR = ROOT / "docs" / "diagrams"
EVIDENCE_DIR = ROOT / "evidence"

DIAGRAM_MAP = [
    ("use_case.puml", "01_uml_use_case.png"),
    ("component.puml", "02_uml_component.png"),
    ("sequence_booking.puml", "03_uml_sequence_booking.png"),
]

_PLANTUML_ALPHABET = (
    string.digits + string.ascii_uppercase + string.ascii_lowercase + "-_"
)
_STD_ALPHABET = (
    string.ascii_uppercase + string.ascii_lowercase + string.digits + "+/"
)
_TRANS = str.maketrans(_STD_ALPHABET, _PLANTUML_ALPHABET)


def _encode_plantuml(text: str) -> str:
    compressed = zlib.compress(text.encode("utf-8"), level=9)[2:-4]
    return base64.b64encode(compressed).decode("ascii").translate(_TRANS)


def render_puml(source: str) -> tuple[bytes, str]:
    # Try Kroki POST first (supports full Graphviz layout, clean URLs).
    try:
        resp = requests.post(
            "https://kroki.io/plantuml/png",
            data=source.encode("utf-8"),
            headers={"Content-Type": "text/plain; charset=utf-8"},
            timeout=30,
        )
        if resp.status_code == 200 and resp.content.startswith(b"\x89PNG"):
            return resp.content, "kroki.io"
    except Exception:
        pass

    # Fallback to public PlantUML server.
    encoded = _encode_plantuml(source)
    resp = requests.get(
        f"https://www.plantuml.com/plantuml/png/{encoded}",
        timeout=30,
    )
    if resp.status_code == 200 and resp.content.startswith(b"\x89PNG"):
        return resp.content, "plantuml.com"
    raise RuntimeError(
        f"PlantUML render failed (HTTP {resp.status_code}, {len(resp.content)} bytes)."
    )


def main() -> int:
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    for src_name, dst_name in DIAGRAM_MAP:
        src_path = DIAGRAMS_DIR / src_name
        dst_path = EVIDENCE_DIR / dst_name
        source = src_path.read_text(encoding="utf-8")
        png_bytes, engine = render_puml(source)
        dst_path.write_bytes(png_bytes)
        print(f"Rendered {src_name} -> evidence/{dst_name} ({len(png_bytes)} bytes via {engine})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
