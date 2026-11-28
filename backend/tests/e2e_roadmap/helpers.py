"""Pure fixture builders and public-contract inspectors for the E2E roadmap suite."""

from __future__ import annotations

import importlib.util
import io
import json
import subprocess
import zipfile
from pathlib import Path
from typing import Any

from arp.schemas.common import DocType, DocumentChunk, SourceDocument

TESTS_DIR = Path(__file__).resolve().parent
BACKEND_ROOT = TESTS_DIR.parents[1]
REPO_ROOT = BACKEND_ROOT.parent
FRONTEND_ROOT = REPO_ROOT / "frontend"
SPECS_DIR = REPO_ROOT / "docs" / "superpowers" / "specs"
OPENAPI_PATH = FRONTEND_ROOT / "src" / "api" / "openapi.json"
SCHEMA_GEN_PATH = FRONTEND_ROOT / "src" / "api" / "schema.gen.ts"
CONTRACT_TS_PATH = FRONTEND_ROOT / "src" / "api" / "contract.ts"


def minimal_pdf_bytes(pages: list[str] | None = None) -> bytes:
    """Build a valid minimal PDF-1.4 file with one or more text pages."""
    page_texts = pages or ["Sample PDF text for Agentic Research Pipeline."]
    objects: list[bytes] = []

    def add_obj(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    font_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    page_ids: list[int] = []
    pages_placeholder_id = add_obj(b"")

    for text in page_texts:
        safe = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream = f"BT /F1 12 Tf 72 720 Td ({safe}) Tj ET".encode("latin-1", errors="replace")
        content_id = add_obj(
            b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n" + stream + b"\nendstream"
        )
        page_body = (
            f"<< /Type /Page /Parent {pages_placeholder_id} 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> /Contents {content_id} 0 R >>"
        ).encode("ascii")
        page_ids.append(add_obj(page_body))

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[pages_placeholder_id - 1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("ascii")
    catalog_id = add_obj(f"<< /Type /Catalog /Pages {pages_placeholder_id} 0 R >>".encode("ascii"))

    buf = io.BytesIO()
    buf.write(b"%PDF-1.4\n")
    offsets: list[int] = [0]
    for idx, body in enumerate(objects, start=1):
        offsets.append(buf.tell())
        buf.write(f"{idx} 0 obj\n".encode("ascii"))
        buf.write(body)
        buf.write(b"\nendobj\n")

    xref_pos = buf.tell()
    buf.write(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    buf.write(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buf.write(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.write(
        f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return buf.getvalue()


def minimal_docx_bytes(text: str = "Sample DOCX report text.") -> bytes:
    """Build a valid minimal .docx ZIP archive with extractable paragraph XML."""
    buf = io.BytesIO()
    escaped = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/word/document.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            "</Types>",
        )
        zf.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="word/document.xml"/>'
            "</Relationships>",
        )
        zf.writestr(
            "word/document.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f"<w:body><w:p><w:r><w:t>{escaped}</w:t></w:r></w:p></w:body></w:document>",
        )
    return buf.getvalue()


def minimal_xlsx_bytes(cell_text: str = "Revenue 1000") -> bytes:
    """Build a valid minimal .xlsx ZIP archive."""
    buf = io.BytesIO()
    escaped = cell_text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            "</Types>",
        )
        zf.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="xl/workbook.xml"/>'
            "</Relationships>",
        )
        zf.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>',
        )
        zf.writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            'Target="worksheets/sheet1.xml"/>'
            "</Relationships>",
        )
        zf.writestr(
            "xl/worksheets/sheet1.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f'<sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>{escaped}</t></is></c></row></sheetData>'
            "</worksheet>",
        )
    return buf.getvalue()


def load_arch_guard():
    """Load `.github/scripts/arch_guard.py` from the active checkout."""
    import sys

    script_path = REPO_ROOT / ".github" / "scripts" / "arch_guard.py"
    spec = importlib.util.spec_from_file_location("arp_e2e_arch_guard", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["arp_e2e_arch_guard"] = mod
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.modules.pop("arp_e2e_arch_guard", None)
    return mod


def run_node_ts(js_module_source: str) -> Any:
    """Execute a Node ESM snippet with `--experimental-strip-types` inside `frontend/` and parse JSON stdout."""
    proc = subprocess.run(
        ["node", "--experimental-strip-types", "--input-type=module", "-e", js_module_source],
        cwd=FRONTEND_ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    if proc.returncode != 0:
        raise AssertionError(f"Node TS execution failed (rc={proc.returncode}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
    return json.loads(proc.stdout)


def read_openapi() -> dict[str, Any]:
    return json.loads(OPENAPI_PATH.read_text(encoding="utf-8"))


def read_frontend_text(rel_path: str) -> str:
    path = FRONTEND_ROOT / rel_path
    assert path.is_file(), f"Expected frontend file missing: {path}"
    return path.read_text(encoding="utf-8")


def read_spec_text(filename: str) -> str:
    path = SPECS_DIR / filename
    assert path.is_file(), f"Expected spec file missing: {path}"
    return path.read_text(encoding="utf-8")


def parse_sse_events(body: str) -> list[tuple[str, dict[str, Any]]]:
    """Parse raw `text/event-stream` text into `(event_name, json_payload)` tuples."""
    events: list[tuple[str, dict[str, Any]]] = []
    event_name = "message"
    data_lines: list[str] = []
    for raw_line in body.splitlines():
        line = raw_line.strip()
        if not line:
            if data_lines:
                events.append((event_name, json.loads("\n".join(data_lines))))
            event_name = "message"
            data_lines = []
            continue
        if line.startswith("event:"):
            event_name = line.split(":", 1)[1].strip()
        elif line.startswith("data:"):
            data_lines.append(line.split(":", 1)[1].strip())
    if data_lines:
        events.append((event_name, json.loads("\n".join(data_lines))))
    return events


def make_chunk(
    chunk_id: str,
    text: str,
    *,
    doc_id: str = "doc_1",
    company_id: str = "c1",
    doc_type: DocType = DocType.ANNUAL_REPORT_10K,
    char_start: int = 0,
    char_end: int | None = None,
    section: str | None = "Overview",
) -> DocumentChunk:
    return DocumentChunk(
        chunk_id=chunk_id,
        doc_id=doc_id,
        company_id=company_id,
        doc_type=doc_type,
        text=text,
        char_start=char_start,
        char_end=char_end if char_end is not None else char_start + len(text),
        section=section,
    )


def make_source_doc(
    doc_id: str,
    company_id: str,
    full_text: str,
    *,
    title: str = "Annual Report 2025",
    doc_type: DocType = DocType.ANNUAL_REPORT_10K,
    page_breaks: list[int] | None = None,
    local_path: str | None = "annual-2025.pdf",
) -> SourceDocument:
    return SourceDocument(
        doc_id=doc_id,
        company_id=company_id,
        doc_type=doc_type,
        title=title,
        full_text=full_text,
        page_breaks=list(page_breaks) if page_breaks is not None else [],
        local_path=local_path,
    )


def make_citation(
    doc_id: str,
    quote: str,
    *,
    doc_type: DocType = DocType.ANNUAL_REPORT_10K,
    grounded: bool = False,
    page: int | None = None,
):
    from arp.schemas.common import Citation

    return Citation(doc_id=doc_id, doc_type=doc_type, quote=quote, grounded=grounded, page=page)


def build_standin_company_match_payload(
    *,
    verdict: str = "include",
    confidence: float = 0.85,
    quote: str = "We manufacture PEM electrolysers.",
    passage_id: str | None = None,
    relation: str | None = None,
    exposure_estimate: str = "significant",
) -> dict[str, Any]:
    citation: dict[str, Any] = {"doc_id": "doc_1", "quote": quote}
    if passage_id is not None:
        citation["passage_id"] = passage_id
    out: dict[str, Any] = {
        "verdict": verdict,
        "confidence": confidence,
        "exposure_estimate": exposure_estimate,
        "rationale": "Grounded evidence supports the match.",
        "citations": [citation],
    }
    if relation is not None:
        out["relation"] = relation
    return {"output": out}
