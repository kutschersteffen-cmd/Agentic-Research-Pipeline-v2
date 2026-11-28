"""Pure fixture builders and public-contract inspectors for the E2E roadmap suite."""

from __future__ import annotations

import importlib.util
import io
import json
import re
import subprocess
import zipfile
from pathlib import Path
from typing import Any

from arp.schemas.common import CompanyRef, DocType, DocumentChunk, SourceDocument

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
        "adjudicator_rationale": "Grounded evidence supports the match.",
        "citations": [citation],
    }
    if relation is not None:
        out["relation"] = relation
    return {"output": out}


def extract_jsx_visible_text(tsx_source: str) -> str:
    """Extract user-visible JSX text nodes and UI copy props (label, title, placeholder, aria-label, description)."""
    cleaned = re.sub(r"/\*.*?\*/", " ", tsx_source, flags=re.DOTALL)
    cleaned = re.sub(r"//[^\n]*", " ", cleaned)
    parts: list[str] = []
    for match in re.finditer(r">([^<>{}]+)<", cleaned):
        text = match.group(1).strip()
        if text:
            parts.append(text)
    for match in re.finditer(r"""\b(?:label|title|placeholder|aria-label|description)\s*=\s*(?:"([^"]*)"|'([^']*)')""", cleaned):
        val = (match.group(1) or match.group(2) or "").strip()
        if val:
            parts.append(val)
    return "\n".join(parts)


def seed_registry_company(
    dsn: str,
    company_id: str,
    name: str,
    *,
    lei: str | None = None,
    isin: str | None = None,
    cik: str | None = None,
):
    """Seed a company into the Postgres `companies` / `company_identifiers` registry via public `resolve_company`."""
    from arp.db.companies import resolve_company
    from arp.db.session import transaction

    ref = CompanyRef(company_id=company_id, name=name, lei=lei, isin=isin, cik=cik)
    with transaction(dsn) as s:
        res = resolve_company(s, ref)
        assert res.company_id is not None
        return res.company_id


def make_segment_row(
    company_id: str,
    segment: str,
    value: float,
    *,
    market: str = "sec",
    fiscal_year: int = 2025,
    metric: str = "revenue",
    concept: str = "us-gaap:Revenues",
    axis: str = "srt:StatementBusinessSegmentsAxis",
    member: str | None = None,
    unit: str = "USD",
    period_start: str = "2025-01-01",
    period_end: str = "2025-12-31",
    accession: str = "0000123456-25-000001",
    sum_matches_total: bool = True,
    reconciling: float | None = None,
    axis_kind: str = "segment",
    level: str | None = None,
):
    """Construct a valid `arp.storage.xbrl_models.SegmentRow` matching the v2 schema."""
    from arp.storage.xbrl_models import SegmentRow

    member_id = member or f"co:{re.sub(r'[^A-Za-z0-9]+', '', segment)}Member"
    return SegmentRow(
        company_id=company_id,
        market=market,
        fiscal_year=fiscal_year,
        metric=metric,
        concept=concept,
        axis=axis,
        member=member_id,
        segment=segment,
        value=value,
        unit=unit,
        period_start=period_start,
        period_end=period_end,
        accession=accession,
        sum_matches_total=sum_matches_total,
        reconciling=reconciling,
        axis_kind=axis_kind,
        level=level,
    )


def build_fixture_value_chain(tmp_path: Path, run_cli) -> Path:
    """Build a minimal valid EXIOBASE ValueChain directory in `tmp_path` via `arp io build-full`."""
    from tests.io_tier_fixture import write_fixture_v

    vc_dir = tmp_path / "vc_built"
    res = run_cli("io", "build-full", str(write_fixture_v(tmp_path / "vc_src")), "--out", str(vc_dir))
    assert res.exit_code == 0, res.output
    return vc_dir


def write_exposure_golden_set(
    root: Path,
    set_id: str,
    cases: list[dict[str, Any]],
    *,
    kind: str = "activity",
    subject: str = "Electrolyser manufacturing",
    labels: list[str] | None = None,
    checked_on: str = "2026-11-25",
) -> Path:
    """Write a valid exposure golden set (`cases.json` + local docs) matching `arp.golden_set.exposure.ExposureSet`."""
    set_dir = root / set_id
    docs_dir = set_dir / "docs"
    docs_dir.mkdir(parents=True, exist_ok=True)
    default_labels = (
        ["exposed_disclosed", "exposed_undisclosed", "not_exposed"]
        if kind == "risk"
        else ["core", "peripheral", "not"]
    )
    normalized_cases: list[dict[str, Any]] = []
    for idx, case in enumerate(cases, start=1):
        case_id = case.get("case_id", f"c{idx}")
        doc_rel = f"docs/{case_id}.txt"
        doc_text = case.get("doc_text") or (
            f"{case['company']} annual report 2025: detailed operational disclosure for {subject}."
        )
        (set_dir / doc_rel).write_text(doc_text, encoding="utf-8")
        entry: dict[str, Any] = {
            "case_id": case_id,
            "company": case["company"],
            "label": case["label"],
            "role": case.get("role", "pure_player" if case["label"] not in ("not", "not_exposed", "negative") else "none"),
            "rationale": case.get("rationale", f"Documented evidence for {case['company']}."),
            "label_sources": case.get("label_sources", [f"https://example.com/filings/{case_id}"]),
            "documents": case.get("documents", [{"path": doc_rel}]),
        }
        if "split" in case and case["split"] is not None:
            entry["split"] = case["split"]
        if "nace_code" in case and case["nace_code"] is not None:
            entry["nace_code"] = case["nace_code"]
        normalized_cases.append(entry)
    payload = {
        "set_id": set_id,
        "kind": kind,
        "subject": subject,
        "labels": labels or default_labels,
        "checked_on": checked_on,
        "cases": normalized_cases,
    }
    (set_dir / "cases.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return set_dir


def release_taxonomy_schema(dsn: str, taxonomy):
    """Build, save, and release the extraction `DataPointSchema` for a ratified taxonomy version."""
    from arp.db.fields import SchemaRegistry
    from arp.research.taxonomy_schema import build_taxonomy_schema

    reg = SchemaRegistry(dsn)
    saved = reg.save(build_taxonomy_schema(taxonomy))
    return reg.release(saved.schema_id, saved.version, released_by="e2e_tester")


def make_minimal_revenue_schema(activity_id: str = "elec", taxonomy_id: str = "t_rev"):
    """Build a minimal `DataPointSchema` suitable for `RevenueResolverContext` unit/E2E tests."""
    from arp.schemas.datapoints import DataPointSchema, FieldDataType, FieldDefinition

    return DataPointSchema(
        schema_id=f"sch_{taxonomy_id}_v1",
        name=f"Schema {taxonomy_id}",
        description="Minimal revenue schema",
        fields=[
            FieldDefinition(
                field_id=f"{taxonomy_id}_{activity_id}_revenue_pct",
                name="Activity revenue %",
                description="Share of revenue from activity",
                data_type=FieldDataType.PERCENTAGE,
                extraction_instructions="Extract explicitly stated revenue percentage.",
            )
        ],
    )


def make_revenue_resolver_ctx(
    *,
    catalogue_by_company: dict[str, list] | None = None,
    mappings: list | None = None,
    settings=None,
    schema=None,
    activity_id: str = "elec",
    **extra_kwargs: Any,
):
    """Build a valid `RevenueResolverContext` with required `registry`, `settings`, and `schema`."""
    from arp.config import Settings
    from arp.ingestion.registry import DocumentSourceRegistry
    from arp.research.revenue_exposure.resolver import RevenueResolverContext

    return RevenueResolverContext(
        catalogue_by_company=catalogue_by_company or {},
        mappings=mappings or [],
        registry=DocumentSourceRegistry([]),
        settings=settings or Settings(),
        schema=schema or make_minimal_revenue_schema(activity_id=activity_id),
        **extra_kwargs,
    )


def read_argus_page_text(page_filename: str) -> str:
    """Read an Argus page from `frontend/src/pages/<name>` (or `frontend/src/pages/argus/<name>` if placed there)."""
    direct = FRONTEND_ROOT / "src" / "pages" / page_filename
    nested = FRONTEND_ROOT / "src" / "pages" / "argus" / page_filename
    if direct.is_file():
        return direct.read_text(encoding="utf-8")
    if nested.is_file():
        return nested.read_text(encoding="utf-8")
    raise AssertionError(f"Expected Argus frontend page missing at {direct} (and {nested})")


def make_nli_polar_classifier(pos_marker: str, prov: dict[str, str]):
    """Build a deterministic NLI `classify(texts, labels)` stub with strict positive/negative label polarity."""

    def _classify(texts: list[str], labels: list[str], **_kw):
        has_prefix = any(lab.startswith("The company researches") for lab in labels)

        def _is_pos(idx: int, lab: str) -> bool:
            return lab.startswith("The company researches") if has_prefix else idx == 0

        scores = [
            {
                lab: (0.9 if (_is_pos(idx, lab) == (pos_marker in text)) else 0.1)
                for idx, lab in enumerate(labels)
            }
            for text in texts
        ]
        return scores, prov

    return _classify

