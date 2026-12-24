"""Unit & property tests for Slice 1 (PR 1): Hybrid CPU PDF Parser & Chart Vision Fallback.

Covers AC-1a..AC-7b, AC-25, AC-34, AC-35, AC-36 from docs/superpowers/specs/2026-12-12-transition-pipeline-v2.md.
"""

from __future__ import annotations

import asyncio
import tomllib
from pathlib import Path
from types import SimpleNamespace

import pymupdf
import pytest
from hypothesis import HealthCheck, given
from hypothesis import settings as hyp_settings
from hypothesis import strategies as st
from PIL import Image
from reportlab.pdfgen import canvas

from arp.config import Settings, get_settings
from arp.extraction.extractor_agent import ExtractionDraft
from arp.extraction.field_graph import extract_one_field
from arp.extraction.verifier_agent import VerifierOutput
from arp.extraction.vision_check import PageReading, chart_candidate_pages, read_chart_pages
from arp.ingestion import local_files
from arp.ingestion.local_files import (
    LocalFileDocumentSource,
    _remote_parser_version,
    parse_file_with_report,
    parser_version,
)
from arp.retrieval import index as doc_index
from arp.schemas.common import CompanyRef, DocType, SourceDocument, TableCell, TableSpan
from arp.schemas.datapoints import ExtractedField, FieldDataType, FieldDefinition, ValueState
from arp.schemas.review import ReasonCode
from arp.storage.document_store import DocumentContentStore
from tests.postgres_helpers import pg_dsn

REPO_ROOT = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------------------
# Helpers: synthetic PDF builders + deterministic Docling stand-in
# ---------------------------------------------------------------------------


def _draw_prose_page(c: canvas.Canvas, idx: int) -> None:
    y = 750
    c.drawString(72, y, f"Section {idx}: Corporate Climate Transition Narrative")
    y -= 24
    paragraphs = [
        "The group is implementing its decarbonization roadmap across European operations.",
        "Management reviews transition governance quarterly with the sustainability committee.",
        "Supplier engagement programs support upstream emissions transparency and reporting.",
        "Regulatory monitoring tracks evolving disclosure requirements under CSRD and ESRS.",
    ]
    for line in paragraphs:
        c.drawString(72, y, line)
        y -= 18
    c.showPage()


def _draw_table_page(c: canvas.Canvas, idx: int) -> None:
    y = 750
    c.drawString(72, y, f"Table {idx}: Emissions & CapEx Schedule (in EUR million)")
    y -= 24
    rows = [
        ("Metric", "2023", "2024", "2025", "Target"),
        ("Scope 1", "12.4", "11.8", "10.9", "8.5"),
        ("Scope 2", "4.2", "3.9", "3.5", "2.0"),
        ("Scope 3", "84.1", "81.0", "78.2", "60.0"),
        ("Green CapEx", "1,250", "1,480", "1,720", "2,400"),
        ("Aligned %", "18.5%", "22.1%", "26.4%", "40.0%"),
    ]
    xs = [72, 210, 285, 360, 440]
    for row in rows:
        for x, val in zip(xs, row, strict=True):
            c.drawString(x, y, val)
        y -= 18
        c.line(70, y + 12, 510, y + 12)
    c.showPage()


def _draw_scanned_page(c: canvas.Canvas, tmp_path: Path) -> None:
    img_path = tmp_path / "scan_img.png"
    Image.new("RGB", (400, 600), color=(235, 235, 235)).save(img_path)
    c.drawImage(str(img_path), 10, 10, width=575, height=820)
    c.showPage()


def _draw_empty_page(c: canvas.Canvas) -> None:
    c.showPage()


def _draw_chart_page(c: canvas.Canvas) -> None:
    c.drawString(72, 760, "Emissions bridge (MtCO2e)")
    for i in range(30):
        x = 72 + i * 14
        c.line(x, 200, x, 200 + (i % 7) * 35)
    c.showPage()


def _build_mixed_10page_pdf(path: Path) -> Path:
    c = canvas.Canvas(str(path))
    table_pages = {3, 6, 9}
    for pno in range(1, 11):
        if pno in table_pages:
            _draw_table_page(c, pno)
        else:
            _draw_prose_page(c, pno)
    c.save()
    return path


def _build_all_table_10page_pdf(path: Path) -> Path:
    c = canvas.Canvas(str(path))
    for pno in range(1, 11):
        _draw_table_page(c, pno)
    c.save()
    return path


def _build_scanned_and_empty_6page_pdf(path: Path, tmp_path: Path) -> Path:
    c = canvas.Canvas(str(path))
    for pno in range(1, 7):
        if pno == 4:
            _draw_scanned_page(c, tmp_path)
        elif pno == 6:
            _draw_empty_page(c)
        elif pno == 2:
            _draw_table_page(c, pno)
        else:
            _draw_prose_page(c, pno)
    c.save()
    return path


def _build_chart_4page_pdf(path: Path) -> Path:
    c = canvas.Canvas(str(path))
    _draw_prose_page(c, 1)
    _draw_prose_page(c, 2)
    _draw_chart_page(c)
    _draw_prose_page(c, 4)
    c.save()
    return path


class _FakeTable:
    def __init__(self, md: str) -> None:
        self._md = md
        self.data = SimpleNamespace(table_cells=[])

    def export_to_markdown(self, _doc) -> str:
        return self._md

    def caption_text(self, _doc) -> str:
        return ""


class _FakeDoc:
    def __init__(self, pages: list[str], tables: list[str]) -> None:
        self._pages = pages
        self.pages = {i + 1: object() for i in range(len(pages))}
        self.tables = [_FakeTable(t) for t in tables]

    def export_to_markdown(self, page_no: int | None = None, **_signs) -> str:
        if page_no is None:
            return "\n\n".join(self._pages)
        return self._pages[page_no - 1]


class _StubDoclingConverter:
    """Deterministic Docling stub reading the subset PDF's actual pages via pymupdf."""

    def __init__(self, *, ocr: bool, tf_mode: str, fail_on_marker: str | None = None) -> None:
        self.ocr = ocr
        self.tf_mode = tf_mode
        self.fail_on_marker = fail_on_marker

    def convert(self, path: str):
        pdf = pymupdf.open(path)
        pages: list[str] = []
        tables: list[str] = []
        try:
            for i in range(len(pdf)):
                raw = (pdf[i].get_text("text") or "").strip()
                if self.fail_on_marker and self.fail_on_marker in raw:
                    raise RuntimeError(f"Injected Docling failure on {self.fail_on_marker}")
                if self.ocr:
                    pages.append(f"OCR scanned content for page {i + 1}: Emissions verified 14.2 MtCO2e.")
                else:
                    label = raw.splitlines()[0] if raw else f"Page {i + 1}"
                    tbl = f"| Metric | Value |\n| --- | --- |\n| {label[:24]} | 10.9 |"
                    pages.append(f"{label}\n\n{tbl}")
                    tables.append(tbl)
        finally:
            pdf.close()
        return SimpleNamespace(document=_FakeDoc(pages, tables))


@pytest.fixture(autouse=True)
def _reset_settings_cache():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _install_stub_docling(monkeypatch, *, fail_on_marker: str | None = None):
    calls: list[tuple[bool, str]] = []

    def _factory(ocr: bool = True, tf_mode: str = "accurate"):
        calls.append((ocr, tf_mode))
        return _StubDoclingConverter(ocr=ocr, tf_mode=tf_mode, fail_on_marker=fail_on_marker)

    monkeypatch.setattr(local_files, "_docling_converter", _factory)
    monkeypatch.setattr(local_files, "_plain_pdf", False)
    return calls


# ---------------------------------------------------------------------------
# AC-1a & AC-1b: Hybrid page routing & TableSpan offsets
# ---------------------------------------------------------------------------


def test_hybrid_10page_routing_and_table_spans(monkeypatch, tmp_path):  # AC-1a, AC-1b
    _install_stub_docling(monkeypatch)
    monkeypatch.setenv("ARP_PDF_HYBRID_ROUTING_ENABLED", "true")
    monkeypatch.setenv("ARP_PDF_HYBRID_PRESET", "high_recall")
    monkeypatch.setenv("ARP_DOCLING_PAGE_CHECKPOINT_DIR", str(tmp_path / "cp"))
    get_settings.cache_clear()

    pdf_path = _build_mixed_10page_pdf(tmp_path / "mixed10.pdf")
    text, page_breaks, table_spans, report = parse_file_with_report(pdf_path)

    routing = report["routing"]
    assert routing["text_only"] == 7
    assert routing["table_heavy"] == 3
    assert routing["scanned"] == 0
    assert routing["empty"] == 0
    assert len(page_breaks) == 10
    assert len(table_spans) >= 3
    for span in table_spans:
        assert 0 <= span.char_start < span.char_end <= len(text)


# ---------------------------------------------------------------------------
# AC-2a & AC-2b: Parser version & TableFormer mode selection
# ---------------------------------------------------------------------------


def test_parser_version_hybrid_and_remote_split(monkeypatch):  # AC-2a
    monkeypatch.setenv("ARP_PDF_HYBRID_ROUTING_ENABLED", "true")
    monkeypatch.setenv("ARP_PDF_HYBRID_PRESET", "high_recall")
    monkeypatch.setenv("ARP_DOCLING_TABLEFORMER_MODE", "auto")
    monkeypatch.setenv("ARP_MODEL_DEVICE", "cpu")
    get_settings.cache_clear()

    v_cpu = parser_version()
    assert "logic=4" in v_cpu
    assert "hybrid=high_recall" in v_cpu
    assert "tf=fast" in v_cpu

    monkeypatch.setenv("ARP_MODEL_DEVICE", "cuda")
    monkeypatch.setattr("arp.models.device._torch_gpu", lambda: (True, ""))  # a visible GPU: no CUDA in CI
    get_settings.cache_clear()
    v_cuda = parser_version()
    assert "logic=4" in v_cuda
    assert "hybrid=high_recall" in v_cuda
    assert "tf=accurate" in v_cuda

    remote_v = _remote_parser_version()
    assert "logic=4" in remote_v
    assert "hybrid=" not in remote_v
    assert "tf=" not in remote_v


def test_tableformer_mode_recorded_in_routing_report(monkeypatch, tmp_path):  # AC-2b
    _install_stub_docling(monkeypatch)
    pdf_path = _build_mixed_10page_pdf(tmp_path / "tf.pdf")

    monkeypatch.setenv("ARP_PDF_HYBRID_ROUTING_ENABLED", "true")
    monkeypatch.setenv("ARP_DOCLING_TABLEFORMER_MODE", "auto")
    monkeypatch.setenv("ARP_MODEL_DEVICE", "cpu")
    monkeypatch.setenv("ARP_DOCLING_PAGE_CHECKPOINT_DIR", str(tmp_path / "cp1"))
    get_settings.cache_clear()
    _, _, _, report_cpu = parse_file_with_report(pdf_path)
    assert report_cpu["routing"]["tableformer_mode"] == "fast"

    monkeypatch.setenv("ARP_DOCLING_TABLEFORMER_MODE", "accurate")
    monkeypatch.setenv("ARP_DOCLING_PAGE_CHECKPOINT_DIR", str(tmp_path / "cp2"))
    get_settings.cache_clear()
    _, _, _, report_acc = parse_file_with_report(pdf_path)
    assert report_acc["routing"]["tableformer_mode"] == "accurate"


# ---------------------------------------------------------------------------
# AC-3a & AC-3b: Scanned OCR & Empty page skipping
# ---------------------------------------------------------------------------


def test_scanned_and_empty_page_routing(monkeypatch, tmp_path):  # AC-3a, AC-3b
    _install_stub_docling(monkeypatch)
    monkeypatch.setenv("ARP_PDF_HYBRID_ROUTING_ENABLED", "true")
    monkeypatch.setenv("ARP_DOCLING_PAGE_CHECKPOINT_DIR", str(tmp_path / "cp"))
    get_settings.cache_clear()

    pdf_path = _build_scanned_and_empty_6page_pdf(tmp_path / "scan6.pdf", tmp_path)
    text, page_breaks, _, report = parse_file_with_report(pdf_path)

    assert report["routing"]["scanned_pages"] == [4]
    assert report["routing"]["empty_pages"] == [6]
    assert text[page_breaks[3] : page_breaks[4]].strip() != ""
    assert text[page_breaks[5] :].strip() == ""


# ---------------------------------------------------------------------------
# AC-4a & AC-4b: Micro-batch fault isolation, single-page fallback & checkpoints
# ---------------------------------------------------------------------------


def test_docling_single_page_failure_isolated_with_checkpoints(monkeypatch, tmp_path):  # AC-4a, AC-4b
    _install_stub_docling(monkeypatch, fail_on_marker="Table 7:")
    cp_dir = tmp_path / "checkpoints"
    monkeypatch.setenv("ARP_PDF_HYBRID_ROUTING_ENABLED", "true")
    monkeypatch.setenv("ARP_DOCLING_BATCH_PAGES", "4")
    monkeypatch.setenv("ARP_DOCLING_PAGE_CHECKPOINT_DIR", str(cp_dir))
    monkeypatch.setenv("ARP_DOCLING_KEEP_CHECKPOINTS", "true")
    get_settings.cache_clear()

    pdf_path = _build_all_table_10page_pdf(tmp_path / "tables10.pdf")
    _, _, table_spans, report = parse_file_with_report(pdf_path)

    assert report["parser"] == "docling"
    assert report["routing"]["fallback_pages"] == [7]
    assert len(table_spans) == 9  # pages 1-6 and 8-10 keep Docling table spans
    cp_files = sorted(p.name for p in cp_dir.glob("*.json"))
    assert len(cp_files) == 9
    for pno in (1, 2, 3, 4, 5, 6, 8, 9, 10):
        assert any(name.endswith(f"_p{pno}.json") for name in cp_files)
    assert not any(name.endswith("_p7.json") for name in cp_files)


# ---------------------------------------------------------------------------
# AC-5a & AC-5b: Checkpoint resume produces identical output
# ---------------------------------------------------------------------------


def test_checkpoint_resume_matches_uninterrupted_parse(monkeypatch, tmp_path):  # AC-5a, AC-5b
    _install_stub_docling(monkeypatch)
    cp_dir = tmp_path / "resume_cp"
    monkeypatch.setenv("ARP_PDF_HYBRID_ROUTING_ENABLED", "true")
    monkeypatch.setenv("ARP_DOCLING_BATCH_PAGES", "4")
    monkeypatch.setenv("ARP_DOCLING_PAGE_CHECKPOINT_DIR", str(cp_dir))
    monkeypatch.setenv("ARP_DOCLING_KEEP_CHECKPOINTS", "true")
    get_settings.cache_clear()

    pdf_path = _build_all_table_10page_pdf(tmp_path / "resume10.pdf")
    full_text, full_breaks, full_spans, full_report = parse_file_with_report(pdf_path)
    assert full_report["routing"]["resumed_pages"] == []

    # Remove checkpoints for pages 5..10 so pages 1..4 remain on disk for resume
    for pno in range(5, 11):
        for f in cp_dir.glob(f"*_p{pno}.json"):
            f.unlink()

    res_text, res_breaks, res_spans, res_report = parse_file_with_report(pdf_path)
    assert res_report["routing"]["resumed_pages"] == [1, 2, 3, 4]
    assert res_text == full_text
    assert res_breaks == full_breaks
    assert res_spans == full_spans


# ---------------------------------------------------------------------------
# AC-6a, AC-6b, AC-6c: Chart detection, hydration, and vision fallback
# ---------------------------------------------------------------------------


def test_chart_page_detected_in_routing_report(monkeypatch, tmp_path):  # AC-6a
    _install_stub_docling(monkeypatch)
    monkeypatch.setenv("ARP_PDF_HYBRID_ROUTING_ENABLED", "true")
    monkeypatch.setenv("ARP_DOCLING_PAGE_CHECKPOINT_DIR", str(tmp_path / "cp"))
    get_settings.cache_clear()

    pdf_path = _build_chart_4page_pdf(tmp_path / "chart4.pdf")
    _, _, _, report = parse_file_with_report(pdf_path)
    assert report["routing"]["chart_pages"] == [3]


@pytest.mark.usefixtures("pg")
def test_chart_pages_hydrated_uncached_cached_and_index_load(monkeypatch, tmp_path):  # AC-6b
    _install_stub_docling(monkeypatch)
    monkeypatch.setenv("ARP_PDF_HYBRID_ROUTING_ENABLED", "true")
    monkeypatch.setenv("ARP_DOCLING_PAGE_CHECKPOINT_DIR", str(tmp_path / "cp"))
    get_settings.cache_clear()

    doc_dir = tmp_path / "docs" / "acme" / DocType.SUSTAINABILITY_REPORT.value
    doc_dir.mkdir(parents=True)
    _build_chart_4page_pdf(doc_dir / "chart4.pdf")
    company = CompanyRef(company_id="acme", name="Acme")

    # 1. Uncached LocalFileDocumentSource
    uncached_src = LocalFileDocumentSource(tmp_path / "docs")
    [doc_uncached] = asyncio.run(uncached_src.fetch(company))
    assert doc_uncached.chart_pages == [3]
    assert chart_candidate_pages(doc_uncached) == [3]

    # 2. Cached via DocumentContentStore (miss then hit)
    store = DocumentContentStore(tmp_path / "store", dsn=pg_dsn())
    cached_src = LocalFileDocumentSource(tmp_path / "docs", content_store=store)
    [doc_first] = asyncio.run(cached_src.fetch(company))
    [doc_cached] = asyncio.run(cached_src.fetch(company))
    assert doc_first.chart_pages == [3]
    assert doc_cached.chart_pages == [3]
    assert chart_candidate_pages(doc_cached) == [3]

    # 3. retrieval/index.py::_load
    ref = store.resolve_document(doc_cached.doc_id)
    assert ref is not None
    loaded = doc_index._load(ref, store)
    assert loaded is not None
    assert loaded.chart_pages == [3]
    assert chart_candidate_pages(loaded) == [3]


@pytest.mark.usefixtures("pg")
async def test_chart_page_vision_fallback_recovers_not_found_numeric(fake_llm, tmp_path):  # AC-6c
    pdf_path = _build_chart_4page_pdf(tmp_path / "chart_vis.pdf")
    doc = SourceDocument(
        company_id="acme",
        doc_type=DocType.SUSTAINABILITY_REPORT,
        title="Chart Report",
        local_path=str(pdf_path),
        full_text="Page 1 text.\n\nPage 2 text.\n\nEmissions bridge (MtCO2e)\n\nPage 4 text.",
        page_breaks=[0, 14, 28, 55],
        chart_pages=[3],
    )
    field = FieldDefinition(
        name="abatement_bridge_mt",
        description="Total decarbonization bridge reduction in MtCO2e",
        data_type=FieldDataType.NUMBER,
        extraction_instructions="Extract the total bridge abatement in MtCO2e.",
        seed_keywords=["emissions", "bridge"],
    )

    # Direct read_chart_pages check
    ef_missing = ExtractedField(
        field_id=field.field_id,
        field_name=field.name,
        value=None,
        value_state=ValueState.NOT_FOUND,
        confidence=0.0,
    )
    llm_direct = fake_llm({"PageReading": [PageReading(found=True, figure_text="42.5")]})
    updated, usage = await read_chart_pages("Acme", field, ef_missing, doc, [3], llm_direct)
    assert usage is not None
    assert updated.value == 42.5
    assert updated.raw_value_text == "42.5"
    assert updated.value_state == ValueState.FOUND
    assert any(c.page == 3 and c.grounded is False for c in updated.citations)
    assert ReasonCode.NOT_GROUNDED in updated.review_reasons
    assert "chart page 3" in (updated.verifier_notes or "")

    # End-to-end through field_graph with vision_fallback_enabled=True
    settings = Settings(hybrid_retrieval_enabled=False, vision_fallback_enabled=True)
    llm_graph = fake_llm({
        "ExtractionDraft": [ExtractionDraft(values=[], confidence=0.0)],
        "VerifierOutput": [VerifierOutput(agrees=True, confidence=0.9, notes="none in text")],
        "PageReading": [PageReading(found=True, figure_text="42.5")],
    })
    rows, needs_review, _ = await extract_one_field(
        "Acme",
        field,
        documents=[doc],
        documents_by_id={doc.doc_id: doc},
        llm=llm_graph,
        verifier_llm=llm_graph,
        settings=settings,
        fuzzy_threshold=0.92,
        confidence_review_threshold=0.6,
    )
    assert needs_review is True
    assert rows[0].value == 42.5
    assert rows[0].raw_value_text == "42.5"
    assert rows[0].value_state == ValueState.FOUND
    assert any(c.page == 3 and c.grounded is False for c in rows[0].citations)
    assert ReasonCode.NOT_GROUNDED in rows[0].review_reasons
    assert "chart page 3" in (rows[0].verifier_notes or "")


# ---------------------------------------------------------------------------
# AC-7a & AC-7b: Rollback switch pdf_hybrid_routing_enabled=False
# ---------------------------------------------------------------------------


def test_hybrid_routing_disabled_rollback(monkeypatch, tmp_path):  # AC-7a, AC-7b
    _install_stub_docling(monkeypatch)
    monkeypatch.setenv("ARP_PDF_HYBRID_ROUTING_ENABLED", "false")
    get_settings.cache_clear()

    ver = parser_version()
    assert "logic=4" in ver
    assert "hybrid=" not in ver

    pdf_path = _build_mixed_10page_pdf(tmp_path / "off.pdf")
    _, _, _, report = parse_file_with_report(pdf_path)
    assert report["parser"] == "docling"
    assert report.get("routing") is None


# ---------------------------------------------------------------------------
# AC-25: Non-PDF formats remain unchanged
# ---------------------------------------------------------------------------


def test_non_pdf_formats_unaffected(tmp_path):  # AC-25
    html = tmp_path / "filing.html"
    html.write_text("<html><body><h1>Report</h1><p>Scope 1 emissions fell 12%.</p></body></html>")
    txt = tmp_path / "notes.txt"
    txt.write_text("Plain sustainability note.")

    for path, expected_parser in ((html, "html"), (txt, "text")):
        text, breaks, spans, report = parse_file_with_report(path)
        assert text.strip() != ""
        assert breaks == []
        assert spans == []
        assert report["parser"] == expected_parser
        assert report.get("routing") is None


# ---------------------------------------------------------------------------
# AC-35 & AC-36: Packaging hygiene & zero Alembic migrations
# ---------------------------------------------------------------------------


def test_packaging_optional_parsing_and_no_faiss():  # AC-34
    data = tomllib.loads((REPO_ROOT / "backend" / "pyproject.toml").read_text(encoding="utf-8"))
    core_deps = [d.lower() for d in data["project"]["dependencies"]]
    parsing_deps = [d.lower() for d in data["project"]["optional-dependencies"]["parsing"]]
    all_deps = core_deps + [d.lower() for grp in data["project"]["optional-dependencies"].values() for d in grp]

    assert not any("pymupdf" in d for d in core_deps)
    assert any(d.startswith("pymupdf>=") for d in parsing_deps)
    assert any(d.startswith("pymupdf4llm>=") for d in parsing_deps)
    assert not any("faiss" in d for d in all_deps)


def test_preset_high_recall_vs_balanced():  # AC-35
    from arp.ingestion.pdf_router import classify_pdf_page, preset_config

    # 45 words total, 9 financial numbers -> numeric_density = 0.20, numeric_tokens = 9
    # Put all words on 4 rows with 4 vector lines (aligned_rows <= 4, vector_lines = 4)
    words = []
    for idx in range(45):
        row = idx % 4
        col = idx // 4
        tok = f"{100 + idx}.5" if idx < 9 else f"word{idx}"
        words.append((50.0 + col * 18.0, 100.0 + row * 20.0, 62.0 + col * 18.0, 110.0 + row * 20.0, tok))

    class _StubPage:
        rect = SimpleNamespace(width=600.0, height=800.0)

        def get_text(self, mode: str):
            return words if mode == "words" else " ".join(w[4] for w in words)

        def get_image_info(self, xrefs: bool = False):
            return []

        def get_cdrawings(self):
            return [{"items": [("l",)]} for _ in range(4)]

    page = _StubPage()
    r_high = classify_pdf_page(page, preset_config("high_recall"), page_number=1)
    r_bal = classify_pdf_page(page, preset_config("balanced"), page_number=1)
    assert r_high.route == "table_heavy"
    assert r_bal.route == "text_only"


def test_missing_pymupdf4llm_falls_back_to_pure_docling(monkeypatch, tmp_path):  # AC-36
    _install_stub_docling(monkeypatch)
    monkeypatch.setenv("ARP_PDF_HYBRID_ROUTING_ENABLED", "true")
    monkeypatch.setattr(local_files, "hybrid_parser_available", lambda: False)
    get_settings.cache_clear()

    pdf_path = _build_mixed_10page_pdf(tmp_path / "fallback_pure.pdf")
    _, _, _, report = parse_file_with_report(pdf_path)
    assert report["parser"] == "docling"
    assert report.get("routing") is None


# ---------------------------------------------------------------------------
# V2 Property Test: Hybrid page assembly offset & TableSpan invariants
# ---------------------------------------------------------------------------


@hyp_settings(max_examples=40, suppress_health_check=[HealthCheck.too_slow])
@given(
    pages=st.lists(st.text(alphabet="abcde012345| \n", min_size=0, max_size=80), min_size=1, max_size=12)
)
def test_assemble_pages_offset_invariants(pages: list[str]):
    page_texts = {i + 1: txt for i, txt in enumerate(pages)}
    page_spans: dict[int, list[TableSpan]] = {}
    for i, txt in enumerate(pages, start=1):
        if len(txt) >= 4:
            page_spans[i] = [
                TableSpan(
                    table_id="t",
                    char_start=1,
                    char_end=len(txt),
                    cells=[TableCell(row_label="r", col_label="c", char_start=1, char_end=3)],
                )
            ]
        else:
            page_spans[i] = []

    text, breaks, spans = local_files._assemble_pages(len(pages), page_texts, page_spans)
    assert len(breaks) == len(pages)
    for i, b in enumerate(breaks):
        assert text[b : b + len(pages[i])] == pages[i]
    for sp in spans:
        assert 0 <= sp.char_start < sp.char_end <= len(text)
        for cell in sp.cells:
            assert sp.char_start <= cell.char_start < cell.char_end <= sp.char_end


# ---------------------------------------------------------------------------
# Default off, stitching rule, CPU/GPU selection (spec transition-pipeline-v2, slice 1 amendments)
# ---------------------------------------------------------------------------


def test_default_off_keeps_main_parser_version(monkeypatch):
    monkeypatch.delenv("ARP_PDF_HYBRID_ROUTING_ENABLED", raising=False)
    get_settings.cache_clear()
    assert get_settings().pdf_hybrid_routing_enabled is False
    assert parser_version() == _remote_parser_version() == (
        "logic=4|docling=2.144.0|docling-core=2.105.0|trafilatura=2.3.1|openpyxl=3.1.5"
    )


def test_tables_are_stitched_only_across_a_page_break():
    t1 = "| A | B |\n| - | - |\n| 1 | 2 |"
    t2 = "| A | B |\n| - | - |\n| 3 | 4 |"
    text = f"{t1}\n\n{t2}"
    table = lambda md: SimpleNamespace(  # noqa: E731
        export_to_markdown=lambda _d, md=md: md, caption_text=lambda _d: "", data=SimpleNamespace(table_cells=[])
    )
    doc = SimpleNamespace(tables=[table(t1), table(t2)])
    assert len(local_files.table_spans_from_docling(doc, text)) == 2  # same page: two tables stay two
    assert len(local_files.table_spans_from_docling(doc, text, [0, len(t1) + 2])) == 1  # page break between: one


def test_cuda_requested_without_gpu_falls_back_to_the_fast_tableformer(monkeypatch):
    monkeypatch.setenv("ARP_DOCLING_TABLEFORMER_MODE", "auto")
    monkeypatch.setenv("ARP_MODEL_DEVICE", "cuda")
    monkeypatch.setattr("arp.models.device._torch_gpu", lambda: (False, "no gpu"))
    get_settings.cache_clear()
    assert local_files._effective_tableformer_mode() == "fast"
    monkeypatch.setattr("arp.models.device._torch_gpu", lambda: (True, ""))
    assert local_files._effective_tableformer_mode() == "accurate"


def test_page_breaks_are_one_per_page_on_every_route(monkeypatch, tmp_path):
    """Fast, Docling batch, per-page fallback, scanned and empty pages all keep page_breaks aligned with the PDF."""
    _install_stub_docling(monkeypatch, fail_on_marker="Table 2:")  # page 2 (table) falls back to PyMuPDF
    monkeypatch.setenv("ARP_PDF_HYBRID_ROUTING_ENABLED", "true")
    monkeypatch.setenv("ARP_DOCLING_PAGE_CHECKPOINT_DIR", str(tmp_path / "cp"))
    get_settings.cache_clear()

    pdf_path = _build_scanned_and_empty_6page_pdf(tmp_path / "mixed6.pdf", tmp_path)
    text, page_breaks, _, report = parse_file_with_report(pdf_path)

    assert report["routing"]["fallback_pages"] == [2]
    assert report["routing"]["scanned_pages"] == [4] and report["routing"]["empty_pages"] == [6]
    assert len(page_breaks) == 6 and page_breaks[0] == 0
    assert all(a < b for a, b in zip(page_breaks, page_breaks[1:], strict=False))
    assert all(b <= len(text) for b in page_breaks)
    assert text[page_breaks[2]:].lstrip().startswith("Section 3")  # page 3 starts exactly at its break
    assert text[page_breaks[4]:].lstrip().startswith("Section 5")


def test_a_router_failure_falls_back_to_whole_document_docling(monkeypatch, tmp_path):
    _install_stub_docling(monkeypatch)
    monkeypatch.setenv("ARP_PDF_HYBRID_ROUTING_ENABLED", "true")
    monkeypatch.setenv("ARP_DOCLING_PAGE_CHECKPOINT_DIR", str(tmp_path / "cp"))
    get_settings.cache_clear()

    def boom(*_a, **_k):
        raise RuntimeError("PyMuPDF4LLM exploded")

    monkeypatch.setattr(local_files, "extract_fast_pages", boom)
    _, _, _, report = parse_file_with_report(_build_mixed_10page_pdf(tmp_path / "boom.pdf"))
    assert report["parser"] == "docling" and report.get("routing") is None
