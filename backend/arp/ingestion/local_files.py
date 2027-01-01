from __future__ import annotations

import asyncio
import bisect
import functools
import gc
import hashlib
import logging
import os
import re
import tempfile
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _pkg_version
from itertools import accumulate
from pathlib import Path
from typing import Literal

import arp.compute_client as compute_client
from arp.config import Settings, get_settings
from arp.core.pdf_text import CODED_DIGIT, DIGIT_OF_CODE, PAGE_TEXT_VERSION, digits_are_coded, page_text, pymupdf_page_text
from arp.core.safe_path import UnsafeIdentifierError, safe_id
from arp.core.zip_guard import check_zip
from arp.db.doc_identity import CORRECTION_MARKERS, assign_identity, published_at_for
from arp.ingestion import esef, picture_tables
from arp.ingestion.base import DocumentSource
from arp.ingestion.docling_tables import keep_the_picture
from arp.ingestion.html_text import extract_html_text
from arp.ingestion.intake import IntakeResult, IntakeState, append_intake, check_intake
from arp.ingestion.markdown_tables import extract_markdown_table_spans
from arp.ingestion.pdf_router import (
    FAST_READER_VERSION,
    build_routing_report,
    chart_pages_of,
    checkpoint_config_hash,
    checkpoint_path,
    classify_pdf_page,
    cleanup_checkpoints,
    extract_fast_pages,
    hybrid_parser_available,
    load_page_checkpoint,
    preset_config,
    write_page_checkpoint,
)
from arp.models.device import torch_device
from arp.normalise.locale import decimal_for, detect_language
from arp.normalise.units import lookup_scale
from arp.platform.storage.indexing_config import IndexingConfig
from arp.schemas.common import CompanyRef, DocType, SourceDocument, TableCell, TableSpan
from arp.storage.document_store import DocumentContentStore, derive_doc_id
from arp.storage.parsed_content_cache import ParsedContent

logger = logging.getLogger(__name__)

_TEXT_SUFFIXES = {".txt", ".md"}
_HTML_SUFFIXES = {".html", ".htm"}
_PDF_SUFFIXES = {".pdf"}
_XLSX_SUFFIXES = {".xlsx", ".xlsm"}
_DOCX_SUFFIXES = {".docx"}

# Bump whenever the extraction logic here changes -- including the
# `cursor += len(text) + 2` page-join arithmetic in _extract_pdf_text --
# since that silently changes what a cached page_breaks means without
# changing any package version.
_PARSER_LOGIC_VERSION = 5  # 5: digits that a font files under private codes are read


# Set once docling failed to load in this process: PDFs are then read with pypdf (sticky, so docling is not retried).
_plain_pdf = False

_on_pages: ContextVar[Callable[[int, int], None] | None] = ContextVar("on_pages", default=None)


@contextmanager
def page_progress(report: Callable[[int, int], None]) -> Iterator[None]:
    """Within it, a PDF parse calls `report(pages read, pages of all)` as it goes; Docling reading a whole document at once
    reports nothing until it ends."""
    token = _on_pages.set(report)
    try:
        yield
    finally:
        _on_pages.reset(token)


def _report_pages(done: int, total: int) -> None:
    if report := _on_pages.get():
        report(done, total)


def parser_version(settings: Settings | None = None) -> str:
    """Identifies exactly what produced a DocumentContentStore row, so a
    library upgrade (or a bump to _PARSER_LOGIC_VERSION) orphans old cache
    entries instead of silently mixing parse outputs from two different
    parser behaviors under one key. The hybrid PDF parse reads PDFs page by
    page, so its output gets its own key, with the preset and the TableFormer mode it ran with. Once PDFs fall
    back to pypdf, the version says so, so plain parses never stand in for docling's. With a parse service
    answering, a hybrid key also names the service: its pages come from there, not from this machine's parse.
    Read it after the parse: a service that failed during it (cooldown) leaves the local key.
    The text reader (`pdf_parser="text"`) has its own key. `settings`: the run's (None: the app's)."""
    settings = settings if settings is not None else get_settings()
    if settings.pdf_parser == "docling_pictures":  # without a graphics card the reading is docling's, and so is its key
        pictures = f"|pictures={picture_tables.VERSION}" if picture_tables.available() else ""
        return parser_version(_as_docling(settings)) + pictures
    if settings.pdf_parser == "text":
        reader = "text" if _pymupdf_importable() else "text-pypdf"
        return _remote_parser_version() + f"|raised={PAGE_TEXT_VERSION}|pdf={reader}"
    hybrid = ""
    if preset := _hybrid_preset(settings):
        hybrid = f"|hybrid={preset}|tf={_effective_tableformer_mode()}|fast={FAST_READER_VERSION}"
        if _parse_service_reads(settings):  # after a failed call the parse ran here: its key says so
            hybrid += f"|compute={settings.compute_parse_url}"
    return _docling_parser_version() + hybrid + (f"|raised={PAGE_TEXT_VERSION}|pdf=pypdf" if _plain_pdf else "")


# Readings made under the label part on the right stay in use under the one on the left, with their own label, so an
# upgrade does not read every report again. Only for a pair whose readings were compared (PR 1055: no number lost;
# logic 4 only stops writing "&" as "&amp;"; logic 5 only changes readings with coded digits, see `earlier_reading`).
# The newest step comes first.
_KEEPS_READINGS_OF = {
    "logic=5|docling=": "logic=4|docling=",
    "logic=4|docling=": "logic=3|docling=",  # with "docling=": the labels of SEC filings count their logic on their own
    "|docling=2.144.0|docling-core=2.105.0|": "|docling=2.140.0|docling-core=2.101.1|",
}


def earlier_version(version: str) -> str | None:
    """The label one step before `version` whose stored readings stay in use; None when there is none."""
    return next((version.replace(now, before) for now, before in _KEEPS_READINGS_OF.items() if now in version), None)


def earlier_versions(version: str) -> list[str]:
    """Every earlier label whose stored readings stay in use under `version`, oldest first."""
    labels: list[str] = []
    while (earlier := earlier_version(version)) is not None:
        labels.insert(0, earlier)
        version = earlier
    return labels


def earlier_reading(content_store: DocumentContentStore, content_key: str, version: str) -> ParsedContent | None:
    """The oldest reading of the document that stays in use under `version`. One with coded digits does not: before logic 5 they
    were stored unread."""
    kept = (content_store.lookup(content_key, v) for v in earlier_versions(version))
    return next((k for k in kept if k and not CODED_DIGIT.search(k.full_text)), None)


def stored_reading(content_store: DocumentContentStore, content_key: str, settings: Settings | None = None) -> ParsedContent | None:
    """The stored reading the app uses for a document: one from before the upgrade first, so the citations and the
    index made from it keep matching; None when the document has to be read."""
    version = parser_version(settings)
    return earlier_reading(content_store, content_key, version) or content_store.lookup(content_key, version)


def other_reader(settings: Settings | None) -> Settings | None:
    """`settings` when its PDF reader is not the app's, else None: callers then parse exactly as the app does."""
    return settings if settings is not None and settings.pdf_parser != get_settings().pdf_parser else None


def _as_docling(settings: Settings) -> Settings:
    return settings.model_copy(update={"pdf_parser": "docling"})


def _hybrid_preset(settings: Settings) -> str | None:
    """The preset of the hybrid parse these settings ask for; None when Docling reads the whole document. The
    `hybrid` reader always uses `tables`; the `docling` reader turns hybrid on with `pdf_hybrid_routing_enabled`."""
    if not hybrid_parser_available():
        return None
    if settings.pdf_parser == "hybrid":
        return "tables"
    return settings.pdf_hybrid_preset if settings.pdf_parser == "docling" and settings.pdf_hybrid_routing_enabled else None


def _parse_service_reads(settings: Settings) -> bool:
    """Only the `docling` reader is sent to the compute parse service; `hybrid` and `text` parse here."""
    return settings.pdf_parser == "docling" and compute_client.parse_available()


def _pymupdf_importable() -> bool:
    try:
        import pymupdf  # noqa: F401
    except ImportError:
        return False
    return True


@functools.lru_cache(maxsize=1)
def _docling_parser_version() -> str:
    parts = [f"logic={_PARSER_LOGIC_VERSION}"]
    for pkg in ("docling", "docling-core", "trafilatura", "openpyxl"):
        try:
            parts.append(f"{pkg}={_pkg_version(pkg)}")
        except PackageNotFoundError:
            parts.append(f"{pkg}=unknown")
    return "|".join(parts)


_remote_parser_version = _docling_parser_version  # what a compute service is asked for: no hybrid or TableFormer flags,
# so a CPU client and a GPU service (fast vs accurate TableFormer) never refuse each other with a 409


def _effective_tableformer_mode() -> Literal["fast", "accurate"]:
    """`auto`: the fast TableFormer on a CPU, the accurate one on a GPU."""
    settings = get_settings()
    if settings.docling_tableformer_mode != "auto":
        return settings.docling_tableformer_mode
    try:
        return "accurate" if torch_device() == "cuda" else "fast"
    except Exception:  # noqa: BLE001 - cuda requested without a GPU: Docling itself fails later with the clear message
        return "fast"


@functools.lru_cache(maxsize=4)
def _docling_converter(ocr: bool = True, tf_mode: str = "accurate"):
    """One converter per (OCR, TableFormer mode) setting, reused for every document in the process. Docling's
    standard PDF pipeline loads a layout-detection (and, when tables are
    present, TableFormer) model, downloaded from Hugging Face Hub on first
    use anywhere on the machine -- paying that init cost per file instead
    of once per process would be prohibitive. Only call it through
    _convert() or under _DOCLING_LOCK: concurrent conversions crash the process.
    """
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions, TableFormerMode
    from docling.document_converter import DocumentConverter, PdfFormatOption

    keep_the_picture()
    options = PdfPipelineOptions(do_ocr=ocr)
    if tf_mode == "fast":
        options.table_structure_options.mode = TableFormerMode.FAST
    mode = get_settings().model_device
    if mode != "auto":  # auto keeps docling's own choice (DOCLING_DEVICE, mps)
        from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions

        device = torch_device()  # cuda without a GPU raises here
        options.accelerator_options = AcceleratorOptions(
            device=AcceleratorDevice.CUDA if device == "cuda" else AcceleratorDevice.CPU)
    return DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)})


def _has_text_layer(path: Path, sample: int = 5, min_chars: int = 50) -> bool:
    """Most sampled pages carry extractable text, so OCR would only re-read what is already
    there (and costs most of the parse time). A scanned PDF has next to none."""
    try:
        import pypdfium2
    except ImportError:  # comes with the [parsing] extra; without it, pypdf reads the sample pages
        from pypdf import PdfReader
        from pypdf.errors import PyPdfError

        try:
            pages = PdfReader(path).pages[:sample]
            return len(pages) > 0 and sum(len((p.extract_text() or "").strip()) >= min_chars for p in pages) * 2 >= len(pages)
        except PyPdfError:
            return False

    try:
        pdf = pypdfium2.PdfDocument(str(path))
    except pypdfium2.PdfiumError:
        return False  # unreadable here: docling decides, and reports it invalid as before
    try:
        pages = range(min(len(pdf), sample))
        texty = sum(len(pdf[i].get_textpage().get_text_range().strip()) >= min_chars for i in pages)
        return len(pages) > 0 and texty * 2 >= len(pages)
    finally:
        pdf.close()


# Concurrent docling conversions crash the whole process on Windows (access violation in
# docling_parse's native PDF reader), killing the API server mid-run. One at a time; pdfium
# (the text-layer check) is not thread-safe either.
# ponytail: process-wide lock; a parse worker process (or pool) if parse throughput matters
_DOCLING_LOCK = threading.Lock()
# What the current thread's parse saw (ocr, tables_found, compute, routing), read by parse_file_with_report.
_parse_facts = threading.local()


def _markdown(doc, page_no: int | None = None) -> str:
    """The document (or one page of it) as markdown with its signs as printed: by default Docling writes "R&D" as
    "R&amp;D" in running text, and a quote of it then no longer matches the report."""
    return doc.export_to_markdown(page_no=page_no, escape_html=False, escape_underscores=False)


def _convert(path: Path):
    """OCR only for a PDF without a text layer (a scan). Text in images inside an otherwise
    digital PDF (e.g. a chart's labels) is not read; tables and body text are."""
    with _DOCLING_LOCK:
        ocr = path.suffix.lower() == ".pdf" and not _has_text_layer(path)
        doc = _docling_converter(ocr).convert(str(path)).document
        _parse_facts.ocr, _parse_facts.tables_found = ocr, len(doc.tables)
        return doc


_UNIT_NOTE = re.compile(r"\bin\s+[^()\n,;:]+", re.I)


def _unit_note(caption: str | None) -> str | None:
    """The "in EUR million" phrase of a caption: an "in ..." run holding a scale word."""
    for m in _UNIT_NOTE.finditer(caption or ""):
        if any(lookup_scale(w.strip(".")) for w in m.group().split()[1:]):
            return m.group().strip()
    return None


def _caption_before(text: str, start: int) -> str | None:
    """The last non-empty line before a table, for a table Docling found no caption for."""
    lines = [ln.strip() for ln in text[:start].splitlines() if ln.strip()]
    return lines[-1] if lines and not lines[-1].startswith("|") else None  # never another table's row


def table_spans_from_docling(doc, text: str, page_breaks: Sequence[int] = ()) -> list[TableSpan]:
    """Locates each of `doc.tables` (Docling TableItems) in `text` by its own
    exported markdown, and each data cell inside that block by its text.
    A table whose markdown is not in `text` is skipped.

    Reads `table.export_to_markdown(doc)`, `table.caption_text(doc)` and
    `table.data.table_cells` (`text`, `start_row_offset_idx`,
    `start_col_offset_idx`, `row_header`, `column_header`). Row 0 and column
    0 count as headers too: markdown always prints row 0 as the header row,
    and TableFormer does not always flag row headers. A table with a caption
    item exports it above the grid; the span covers the grid only.

    With `page_breaks`, tables that continue over a page break are merged into one span
    (see `_stitch_multipage_tables`).
    """
    spans: list[TableSpan] = []
    cursor = 0
    for i, table in enumerate(doc.tables):
        md = table.export_to_markdown(doc)
        grid_at = 0 if md.startswith("|") else md.find("\n|") + 1  # 0 (not found) leaves md whole
        found = text.find(md, cursor) if md.strip() else -1
        if found == -1:
            continue
        cursor = found + len(md)
        start, md = found + grid_at, md[grid_at:]
        cells = sorted(table.data.table_cells, key=lambda c: (c.start_row_offset_idx, c.start_col_offset_idx))
        row_labels: dict[int, str] = {}
        col_labels: dict[int, str] = {}
        for c in cells:
            r, k, t = c.start_row_offset_idx, c.start_col_offset_idx, c.text.strip()
            if t and (c.row_header or k == 0):
                row_labels.setdefault(r, t)
            if t and (c.column_header or r == 0):
                col_labels[k] = t  # the lowest header row wins
        lines = md.split("\n")
        line_starts = [0]
        for ln in lines:
            line_starts.append(line_starts[-1] + len(ln) + 1)
        out_cells: list[TableCell] = []
        for c in cells:
            r, k, t = c.start_row_offset_idx, c.start_col_offset_idx, c.text.replace("\n", " ").strip()
            if not t or c.row_header or c.column_header or r == 0 or k == 0:
                continue
            li = r + 1  # line 1 is the |---| separator
            if li >= len(lines):
                continue
            pipes = [j for j, ch in enumerate(lines[li]) if ch == "|"]
            if k + 1 >= len(pipes):
                continue
            off = lines[li].find(t, pipes[k], pipes[k + 1])
            if off == -1:
                continue
            a = start + line_starts[li] + off
            out_cells.append(TableCell(row_label=row_labels.get(r), col_label=col_labels.get(k), char_start=a, char_end=a + len(t)))
        caption = table.caption_text(doc).strip() or _caption_before(text, start)
        spans.append(TableSpan(table_id=f"table_{i}", char_start=start, char_end=cursor, caption=caption,
                               unit_note=_unit_note(caption), cells=out_cells))
    return _stitch_multipage_tables(spans, text, page_breaks)


_FOOTNOTE_LINE_RE = re.compile(r"^\s*(?:\d+[.)]|[*†‡])\s+")


def _table_column_count(md_block: str) -> int:
    for line in md_block.splitlines():
        s = line.strip()
        if s.startswith("|") and s.endswith("|"):
            return len([p for p in s.strip("|").split("|")])
    return 0


def _gap_is_stitchable(gap: str) -> bool:
    lines = [ln.strip() for ln in gap.splitlines() if ln.strip()]
    return len(lines) <= 3 and all(_FOOTNOTE_LINE_RE.match(ln) for ln in lines)


def _stitch_multipage_tables(spans: list[TableSpan], text: str, page_breaks: Sequence[int]) -> list[TableSpan]:
    """Merge consecutive table spans that continue over a page break: at most 3 footnote lines in between and
    column counts within one. The merged span keeps the first table's caption, unit note and column labels."""
    if len(spans) < 2 or not page_breaks:
        return spans
    merged: list[TableSpan] = [spans[0]]
    for curr in spans[1:]:
        prev = merged[-1]
        cols_a = _table_column_count(text[prev.char_start:prev.char_end])
        cols_b = _table_column_count(text[curr.char_start:curr.char_end])
        over_a_break = any(prev.char_end <= b <= curr.char_start for b in page_breaks)
        if (over_a_break and cols_a > 0 and cols_b > 0 and abs(cols_a - cols_b) <= 1
                and _gap_is_stitchable(text[prev.char_end:curr.char_start])):
            prev_cols = list(dict.fromkeys(c.col_label for c in prev.cells if c.col_label))
            curr_cols = list(dict.fromkeys(c.col_label for c in curr.cells if c.col_label))
            col_remap = {old: prev_cols[idx] for idx, old in enumerate(curr_cols) if idx < len(prev_cols)}
            extra_cells = [c.model_copy(update={"col_label": col_remap.get(c.col_label, c.col_label)}) for c in curr.cells]
            merged[-1] = prev.model_copy(update={"char_end": curr.char_end, "cells": [*prev.cells, *extra_cells]})
        else:
            merged.append(curr)
    return merged


def _extract_pdf_text(path: Path, settings: Settings | None = None) -> tuple[str, list[int], list[TableSpan]]:
    """Renders each page as markdown via Docling's layout-aware PDF
    pipeline rather than plain reading-order text -- disclosure PDFs are
    table-heavy (segment breakdowns, GHG inventories, revenue tables), and
    Docling's TableFormer model turns those into real markdown tables
    instead of row/column-scrambled flat text. Still zero-LLM and
    deterministic, but a genuine ML pipeline runs over every page, so this
    is far slower and heavier per document than the old MuPDF-only path --
    accepted at the ~400-company scale this pipeline targets, on the
    strength of DocumentContentStore already making this a one-time cost
    per unique file rather than a per-run one.

    Docling's default backend auto-tries an empty user password, so an
    owner-password-only "no printing/copying" disclosure PDF (the common
    case) reads transparently; a genuinely user-password-locked PDF is
    reported invalid and raises, same as before, and is caught by the
    caller as a normal per-file parse error.
    """
    global _plain_pdf
    settings = settings if settings is not None else get_settings()
    if settings.pdf_parser == "text":
        return _extract_pdf_text_pages(path)
    if settings.pdf_parser == "docling_pictures":
        return _with_pictures(path, *_extract_pdf_text(path, _as_docling(settings)))
    remote = compute_client.parse_pdf(path, _remote_parser_version()) if settings.pdf_parser == "docling" else None
    if remote is not None:
        _parse_facts.compute = True
        return remote
    if not _plain_pdf:
        try:
            return _extract_pdf_text_local(path, settings)
        except (ImportError, OSError) as exc:  # no [parsing] extra, or its layout model can't be downloaded (offline)
            _plain_pdf = True
            logger.warning("Docling is not usable (%s: %s); PDFs are read as plain text with pypdf, without tables",
                           type(exc).__name__, exc)
    _parse_facts.plain = True
    return _extract_pdf_text_plain(path)


def _with_pictures(path: Path, text: str, page_breaks: list[int], spans: list[TableSpan]) -> tuple[str, list[int], list[TableSpan]]:
    """Docling's reading with the tables in its pictures added at the end of their pages."""
    added = {n: "\n\n" + tables for n, tables in picture_tables.read_pictures(path).items()}
    if not added:
        return text, page_breaks, spans
    before = list(accumulate((len(added.get(n, "")) for n in range(1, len(page_breaks) + 1)), initial=0))  # added before page n + 1

    def moved(offset: int) -> int:
        return offset + before[bisect.bisect_right(page_breaks, offset) - 1]

    def moved_span(span):  # a table that runs over several pages has cells on each
        ends = {"char_start": moved(span.char_start), "char_end": moved(span.char_end - 1) + 1}
        return span.model_copy(update=ends | ({"cells": [moved_span(c) for c in span.cells]} if isinstance(span, TableSpan) else {}))

    ends = [b - 2 for b in page_breaks[1:]] + [len(text)]  # pages are joined with "\n\n"
    pages = [text[start:end] + added.get(n, "") for n, (start, end) in enumerate(zip(page_breaks, ends, strict=True), 1)]
    starts = [moved(b) for b in page_breaks]
    pictured = [_shift_span(s, starts[n - 1] + ends[n - 1] - page_breaks[n - 1]).model_copy(update={"table_id": f"picture_{n}_{i}"})
                for n, tables in added.items() for i, s in enumerate(extract_markdown_table_spans(tables))]
    return "\n\n".join(pages), starts, sorted([*map(moved_span, spans), *pictured], key=lambda s: s.char_start)


def _extract_pdf_text_plain(path: Path) -> tuple[str, list[int], list[TableSpan]]:
    """The PDF's text layer page by page with pypdf: no layout model, no tables, no OCR."""
    return _join_pages(_pypdf_pages(path))


def _pypdf_pages(path: Path) -> list[str]:
    from pypdf import PdfReader

    return [page_text(page) for page in PdfReader(path).pages]


def _join_pages(parts: list[str]) -> tuple[str, list[int], list[TableSpan]]:
    page_breaks, cursor = [], 0
    for text in parts:
        page_breaks.append(cursor)
        cursor += len(text) + 2  # matches the "\n\n" join below
    return "\n\n".join(parts), page_breaks, []


def _extract_pdf_text_pages(path: Path) -> tuple[str, list[int], list[TableSpan]]:
    """The `text` reader: each page's text layer from PyMuPDF (pypdf without it), no layout model, no tables, no OCR.
    A page without a text layer is empty; the parse report lists those pages."""
    if _pymupdf_importable():
        import pymupdf

        with pymupdf.open(str(path)) as doc:
            if doc.needs_pass and not doc.authenticate(""):
                raise ValueError(f"PDF is encrypted with a user password: {path.name}")
            parts = []
            for page in doc:
                parts.append(pymupdf_page_text(page))
                _report_pages(len(parts), len(doc))
        _parse_facts.text_reader = "pymupdf-text"
    else:
        parts = _pypdf_pages(path)
        _parse_facts.text_reader = "pypdf"
    _parse_facts.text_empty_pages = [number for number, text in enumerate(parts, start=1) if not text.strip()]
    return _join_pages(parts)


def _extract_pdf_text_local(path: Path, settings: Settings | None = None) -> tuple[str, list[int], list[TableSpan]]:
    """The docling parse itself, never sent to the cloud (`arp compute check` compares against it)."""
    settings = settings if settings is not None else get_settings()
    if preset := _hybrid_preset(settings):
        try:
            routed = _extract_pdf_text_routed(path, settings.model_copy(update={"pdf_hybrid_preset": preset}))
        except (ImportError, OSError):
            raise
        except Exception:  # noqa: BLE001 - a classifier or PyMuPDF4LLM failure must not lose the document
            logger.warning("Hybrid parse of %s failed; parsing the whole document with Docling.", path.name, exc_info=True)
            routed = None
        if routed is not None:
            return routed
    doc = _convert(path)
    parts: list[str] = []
    page_breaks: list[int] = []
    cursor = 0
    for page_no in sorted(doc.pages.keys()):
        text = _markdown(doc, page_no)
        page_breaks.append(cursor)
        parts.append(text)
        cursor += len(text) + 2  # matches the "\n\n" join below
    text = "\n\n".join(parts)
    return text, page_breaks, table_spans_from_docling(doc, text, page_breaks)


def _extract_pdf_text_routed(path: Path, settings: Settings) -> tuple[str, list[int], list[TableSpan]] | None:
    """The hybrid parse: blank pages are skipped, prose pages are read by PyMuPDF4LLM (C speed, no model),
    table pages go through Docling and scanned pages through Docling with OCR, in micro-batches of
    `docling_batch_pages`; every finished Docling page is checkpointed so a crashed parse resumes.
    None when PyMuPDF cannot open the file: the caller then lets Docling judge it."""
    import pymupdf

    try:
        src = pymupdf.open(str(path))
    except Exception:  # noqa: BLE001 - not a PDF PyMuPDF reads (e.g. a stub): whole-document Docling decides
        return None
    try:
        if src.needs_pass and not src.authenticate(""):
            raise ValueError(f"PDF is encrypted with a user password: {path.name}")
        cfg = preset_config(settings.pdf_hybrid_preset)
        routes = [classify_pdf_page(src[i], cfg, page_number=i + 1) for i in range(len(src))]
        tf_mode = _effective_tableformer_mode()
        page_texts: dict[int, str] = {r.page_number: "" for r in routes if r.route == "empty"}
        page_spans: dict[int, list[TableSpan]] = {}
        prose = [r.page_number for r in routes if r.route == "text_only"]
        page_texts.update(extract_fast_pages(path, prose))
        resumed_pages: list[int] = []
        fallback_pages: list[int] = []
        used_cps: list[Path] = []
        file_hash = _file_sha256(path)
        tables_found = 0
        for ocr, kind in ((False, "table_heavy"), (True, "scanned")):
            tables_found += _convert_pages(
                path, src, [r.page_number for r in routes if r.route == kind], ocr=ocr, tf_mode=tf_mode,
                settings=settings, file_hash=file_hash, page_texts=page_texts, page_spans=page_spans,
                resumed_pages=resumed_pages, fallback_pages=fallback_pages, used_cps=used_cps,
            )
    finally:
        src.close()
    text, page_breaks, spans = _assemble_pages(len(routes), page_texts, page_spans)
    if not settings.docling_keep_checkpoints:
        cleanup_checkpoints(used_cps)
    _parse_facts.ocr = any(r.route == "scanned" for r in routes)
    _parse_facts.tables_found = tables_found
    _parse_facts.routing = build_routing_report(
        preset=settings.pdf_hybrid_preset, tableformer_mode=tf_mode, routes=routes,
        fallback_pages=fallback_pages, resumed_pages=resumed_pages)
    return text, page_breaks, _stitch_multipage_tables(spans, text, page_breaks)


def _file_sha256(path: Path) -> str:
    with path.open("rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def _convert_pages(
    path: Path,
    src,
    pages: list[int],
    *,
    ocr: bool,
    tf_mode: str,
    settings,
    file_hash: str,
    page_texts: dict[int, str],
    page_spans: dict[int, list[TableSpan]],
    resumed_pages: list[int],
    fallback_pages: list[int],
    used_cps: list[Path],
) -> int:
    """Fills `page_texts` / `page_spans` for `pages` (1-indexed): from checkpoints where there are any, else
    by Docling in micro-batches. Returns the number of tables Docling found."""
    cp_dir = settings.docling_page_checkpoint_dir or (settings.document_store_dir / "parse_checkpoints")
    cfg_hash = checkpoint_config_hash(settings.pdf_hybrid_preset, tf_mode, ocr, _docling_parser_version())
    pending: list[int] = []
    tables_found = 0
    for pno in pages:
        cp = checkpoint_path(cp_dir, file_hash, cfg_hash, pno)
        cached = load_page_checkpoint(cp)
        if cached is None:
            pending.append(pno)
            continue
        page_texts[pno], page_spans[pno] = cached
        tables_found += len(cached[1])
        resumed_pages.append(pno)
        used_cps.append(cp)

    def convert(batch: list[int]) -> int:
        texts, spans, found = _convert_page_subset(src, batch, ocr=ocr, tf_mode=tf_mode)
        for pno in batch:
            page_texts[pno], page_spans[pno] = texts[pno], spans[pno]
            cp = checkpoint_path(cp_dir, file_hash, cfg_hash, pno)
            write_page_checkpoint(cp, texts[pno], spans[pno])
            used_cps.append(cp)
        _report_pages(len(page_texts), len(src))
        return found

    size = settings.docling_batch_pages
    for i in range(0, len(pending), size):
        batch = pending[i:i + size]
        try:
            tables_found += convert(batch)
        except (ImportError, OSError):
            raise
        except Exception as exc:  # noqa: BLE001 - one bad page must not cost the whole batch: retry them one by one
            logger.warning("Docling failed on pages %s (%s: %s); retrying them one by one", batch, type(exc).__name__, exc)
            for pno in batch:
                try:
                    tables_found += convert([pno])
                except (ImportError, OSError):
                    raise
                except Exception as page_exc:  # noqa: BLE001 - the page through PyMuPDF4LLM instead, no Docling tables
                    logger.warning("Docling failed on page %d (%s: %s); reading it with PyMuPDF4LLM",
                                   pno, type(page_exc).__name__, page_exc)
                    page_texts[pno] = extract_fast_pages(path, [pno]).get(pno, "")
                    page_spans[pno] = extract_markdown_table_spans(page_texts[pno])
                    fallback_pages.append(pno)
    return tables_found


def _convert_page_subset(
    src, pages: list[int], *, ocr: bool, tf_mode: str
) -> tuple[dict[int, str], dict[int, list[TableSpan]], int]:
    """Docling over the given 1-indexed pages of the open PDF `src`: markdown and page-relative table spans per
    page, and the number of tables found."""
    import pymupdf

    fd, tmp_name = tempfile.mkstemp(suffix=".pdf")
    os.close(fd)
    try:
        subset = pymupdf.open()
        try:
            for pno in pages:
                subset.insert_pdf(src, from_page=pno - 1, to_page=pno - 1)
            subset.save(tmp_name)
        finally:
            subset.close()
        with _DOCLING_LOCK:
            doc = _docling_converter(ocr, tf_mode).convert(tmp_name).document
        texts = {pno: _markdown(doc, pos) for pos, pno in enumerate(pages, start=1)}
        batch_breaks: list[int] = []
        cursor = 0
        for pno in pages:
            batch_breaks.append(cursor)
            cursor += len(texts[pno]) + 2
        batch_text = "\n\n".join(texts[pno] for pno in pages)
        spans: dict[int, list[TableSpan]] = {pno: [] for pno in pages}
        for sp in table_spans_from_docling(doc, batch_text):
            idx = max(0, bisect.bisect_right(batch_breaks, sp.char_start) - 1)
            spans[pages[idx]].append(_shift_span(sp, -batch_breaks[idx]))
        return texts, spans, len(doc.tables)
    finally:
        os.unlink(tmp_name)
        gc.collect()


def _shift_span(span: TableSpan, offset: int) -> TableSpan:
    cells = [c.model_copy(update={"char_start": c.char_start + offset, "char_end": c.char_end + offset}) for c in span.cells]
    return span.model_copy(update={"char_start": span.char_start + offset, "char_end": span.char_end + offset, "cells": cells})


def _assemble_pages(
    total_pages: int, page_texts: dict[int, str], page_spans: dict[int, list[TableSpan]]
) -> tuple[str, list[int], list[TableSpan]]:
    """The pages joined with "\n\n", their start offsets, and every page's table spans moved to document offsets."""
    parts: list[str] = []
    page_breaks: list[int] = []
    spans: list[TableSpan] = []
    cursor = 0
    for pno in range(1, total_pages + 1):
        md = page_texts.get(pno, "")
        page_breaks.append(cursor)
        parts.append(md)
        spans += [_shift_span(sp, cursor).model_copy(update={"table_id": f"table_{len(spans) + i}"})
                  for i, sp in enumerate(page_spans.get(pno, ()))]
        cursor += len(md) + 2  # matches the "\n\n" join below
    return "\n\n".join(parts), page_breaks, spans


def _extract_docx_text(path: Path) -> tuple[str, list[TableSpan]]:
    """A Word document as markdown via the same Docling converter as PDFs,
    so headings and tables come out the same way. Docling reads DOCX
    declaratively (no layout model), so this is fast. A .docx has no fixed
    pages, hence no page breaks: citations ground to the text, without a
    page number."""
    check_zip(path)
    doc = _convert(path)
    text = _markdown(doc)
    return text, table_spans_from_docling(doc, text)


def _extract_html_text(path: Path) -> str:
    return extract_html_text(path.read_text(errors="ignore"))


def _extract_xlsx_text(path: Path) -> str:
    """Renders every sheet as a pipe-delimited text table, in document
    order, prefixed by its sheet name -- this is disclosure data (e.g. EU
    Taxonomy revenue/capex/opex tables, GHG footprint statbooks), so
    row/column structure and cross-sheet labels carry the meaning; a naive
    cell dump loses which KPI a number belongs to. Empty rows are skipped;
    trailing empty cells on a row are dropped so ragged tables don't turn
    into walls of pipes."""
    from openpyxl import load_workbook

    check_zip(path)
    wb = load_workbook(path, data_only=True, read_only=True)
    sections = []
    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        lines = [f"## Sheet: {sheet_name}"]
        for row in ws.iter_rows(values_only=True):
            cells = list(row)
            while cells and cells[-1] is None:
                cells.pop()
            if not cells:
                continue
            lines.append(" | ".join("" if c is None else str(c) for c in cells))
        if len(lines) > 1:
            sections.append("\n".join(lines))
    return "\n\n".join(sections)


def _with_coded_digits(path: Path, text: str, page_breaks: list[int], spans: list[TableSpan]) -> tuple[str, list[int], list[TableSpan]]:
    """The reading with the digits that a font files under private codes; every place in the text stays the same. Only when each page
    with such codes holds digits there: one page with a picture font leaves the whole document as it is."""
    if not CODED_DIGIT.search(text) or not _pymupdf_importable():
        return text, page_breaks, spans
    import pymupdf

    with pymupdf.open(str(path)) as pdf:
        coded = [digits_are_coded(page) for page in pdf if CODED_DIGIT.search(page.get_text())]
    if not coded or not all(coded):
        return text, page_breaks, spans
    read = [TableSpan.model_validate(_translated(span.model_dump())) for span in spans]
    return text.translate(DIGIT_OF_CODE), page_breaks, read


def _translated(value):
    """The same value with every text in it read as in `_with_coded_digits`."""
    if isinstance(value, str):
        return value.translate(DIGIT_OF_CODE)
    if isinstance(value, dict):
        return {k: _translated(v) for k, v in value.items()}
    return [_translated(v) for v in value] if isinstance(value, list) else value


def parse_file_to_text_with_pages(path: Path, settings: Settings | None = None) -> tuple[str, list[int], list[TableSpan]]:
    """Like parse_file_to_text, but also returns PDF page-start char
    offsets (empty for every other format) -- the raw material for
    resolving a grounded citation's exact page number in grounding.py --
    and the Docling table spans (PDF and DOCX only). `settings`: the run's, for its PDF reader (None: the app's)."""
    suffix = path.suffix.lower()
    if suffix in _PDF_SUFFIXES:
        return _with_coded_digits(path, *(_extract_pdf_text(path) if settings is None else _extract_pdf_text(path, settings)))
    if suffix in _HTML_SUFFIXES:
        text = _extract_html_text(path)
        return text, [], extract_markdown_table_spans(text)
    if suffix in esef.ESEF_SUFFIXES:  # iXBRL text with the same offsets the tagged facts cite
        return esef.parse_file(path)[0], [], []
    if suffix in _TEXT_SUFFIXES:
        return path.read_text(errors="ignore"), [], []
    if suffix in _XLSX_SUFFIXES:
        text = _extract_xlsx_text(path)
        return text, [], extract_markdown_table_spans(text)
    if suffix in _DOCX_SUFFIXES:
        text, spans = _extract_docx_text(path)
        return text, [], spans
    raise ValueError(f"Unsupported document file type: {suffix}")


def parse_file_with_report(path: Path, settings: Settings | None = None) -> tuple[str, list[int], list, dict]:
    """parse_file_to_text_with_pages plus a parse report: parser, version, page count, pages under 50
    characters, OCR, Docling tables found vs kept as spans, and parse seconds. `settings`: the run's, for its PDF
    reader; one that reads as the app does is parsed exactly as without."""
    settings = other_reader(settings)
    _parse_facts.__dict__.clear()
    start = time.perf_counter()
    try:
        text, page_breaks, *rest = (
            parse_file_to_text_with_pages(path) if settings is None else parse_file_to_text_with_pages(path, settings=settings))
        seconds = time.perf_counter() - start
        facts = dict(_parse_facts.__dict__)
    finally:
        _parse_facts.__dict__.clear()
    table_spans = rest[0] if rest else []
    suffix = path.suffix.lower()
    if suffix in _PDF_SUFFIXES:
        parser = ("compute" if facts.get("compute") else "pypdf" if facts.get("plain") else
                  facts.get("text_reader", "docling"))
    elif suffix in _DOCX_SUFFIXES:
        parser = "docling"
    elif suffix in _HTML_SUFFIXES:
        parser = "html"
    elif suffix in esef.ESEF_SUFFIXES:
        parser = "esef"
    elif suffix in _TEXT_SUFFIXES:
        parser = "text"
    else:
        parser = "xlsx"
    docling = parser == "docling"
    ends = [b - 2 for b in page_breaks[1:]] + [len(text)]  # pages are joined with "\n\n"
    report = {
        "parser": parser,
        "parser_version": parser_version(settings),
        "page_count": len(page_breaks) if suffix in _PDF_SUFFIXES else None,
        "short_pages": [i for i, (a, b) in enumerate(zip(page_breaks, ends, strict=False), 1) if len(text[a:b].strip()) < 50],
        "ocr": facts.get("ocr") if docling else None,
        "tables_found": facts.get("tables_found") if docling else None,
        "tables_kept": len(table_spans),
        "parse_seconds": round(seconds, 2),
    }
    if docling and facts.get("routing") is not None:
        report["routing"] = facts["routing"]
    if "text_empty_pages" in facts:
        report["text_empty_pages"] = facts["text_empty_pages"]
    return text, page_breaks, table_spans, report


def parse_file_to_text(path: Path) -> str:
    return parse_file_to_text_with_pages(path)[0]


class _ParsedAsPlain(Exception):
    def __init__(self, result: tuple) -> None:
        self.result = result


def cached_parse(content_store: DocumentContentStore, path: Path, parse, settings: Settings | None = None):
    """The content store's parse of `path`, cached under the parser version that produced it: a docling run that failed
    during `parse` left pypdf text, which is stored under the pypdf version and never under docling's. A reading kept
    from before a docling upgrade is used as it is; the result's `parser_version` says which one it was.
    A second caller for the same file waits for the first one's parse."""
    version = parser_version(settings)
    with _parse_lock(path, version):
        return _cached_parse(content_store, path, parse, settings, version)


@functools.cache
def _parse_lock(_path: Path, _version: str) -> threading.Lock:
    return threading.Lock()


def _cached_parse(content_store: DocumentContentStore, path: Path, parse, settings: Settings | None, version: str):
    if earlier_versions(version) and (kept := earlier_reading(content_store, content_store.content_key_for_file(path), version)):
        return kept

    def run(p: Path) -> tuple:
        out = parse(p)
        if parser_version(settings) != version:
            raise _ParsedAsPlain(out)
        return out

    try:
        return content_store.get_or_parse(path, parser_version=version, parse=run)
    except _ParsedAsPlain as plain:
        return content_store.get_or_parse(
            path, parser_version=parser_version(settings), parse=lambda _path, result=plain.result: result)


def _reason(exc: Exception) -> str:
    return f"{type(exc).__name__}: {exc}"[:200]


def _doc_type_of(folder: Path) -> DocType:
    try:
        return DocType(folder.name)
    except ValueError:
        return DocType.OTHER


class LocalFileDocumentSource(DocumentSource):
    """Reads documents from `documents_dir/<company_id>/<doc_type>/*`.

    This is the convention used both by manual user uploads and by the
    discovery crawler's downloader, so anything the crawler finds is
    immediately visible to the extraction pipeline with no extra wiring.
    Reports stored under another id of the company are read too, and keep the
    id of the folder they are in.
    """

    name = "local_files"

    def __init__(
        self,
        documents_dir: Path,
        content_store: DocumentContentStore | None = None,
        max_concurrent_parses: int = 4,
        indexing_config: IndexingConfig | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.documents_dir = documents_dir
        self._settings = settings  # the run's PDF reader; None: the app's
        self._content_store = content_store
        self._parse_sem = asyncio.Semaphore(max_concurrent_parses)
        self._indexing_config = indexing_config
        self._identity_lock = threading.Lock()  # family lookup + set_identity must not interleave
        # (content_key, suffix) of files intake already accepted: unchanged bytes aren't re-checked every fetch.
        self._accepted: set[tuple[str, str]] = set()
        self.parse_errors: dict[str, str] = {}  # file name -> why its last parse failed, for the error that names it
        self.unread: dict[str, dict[str, str]] = {}  # company id -> file name -> why its last fetch got no text from the file

    @functools.cached_property
    def _blob_store(self):
        from arp.platform.storage.document_blob_store import blob_store_for

        return blob_store_for(self._indexing_config)

    def _parse_and_identify(self, file_path: Path, company_id: str, doc_type: DocType) -> dict:
        """Blocking: stat + hash + SQLite + parse, called only via
        asyncio.to_thread so it never stalls the event loop. Returns the
        SourceDocument kwargs this parse determines; `doc_id` is absent when
        no content_store is configured, so SourceDocument falls back to its
        own random default -- exactly today's behavior.
        """
        if self._content_store is not None:
            parsed = cached_parse(
                self._content_store, file_path, lambda path: parse_file_with_report(path, settings=self._settings), self._settings)
            doc_id = derive_doc_id(company_id, doc_type.value, parsed.content_key)
            doc_id = self._content_store.register_document(
                doc_id=doc_id,
                company_id=company_id,
                doc_type=doc_type.value,
                content_key=parsed.content_key,
                title=file_path.name,
                local_path=str(file_path),
                source_url=None,
            )
            if self._indexing_config is not None:
                self._index_and_archive(
                    doc_id, company_id, doc_type, file_path, parsed.content_key, parsed.full_text, parsed.table_spans
                )
            return {
                "doc_id": doc_id,
                "full_text": parsed.full_text,
                "page_breaks": parsed.page_breaks,
                "table_spans": parsed.table_spans,
                "chart_pages": chart_pages_of(parsed.parse_report),
                "sha256": parsed.text_sha256,
                "content_key": parsed.content_key,
                "parser_version": parsed.parser_version,
            }

        text, page_breaks, table_spans, report = parse_file_with_report(file_path, settings=self._settings)
        return {
            "full_text": text,
            "page_breaks": page_breaks,
            "table_spans": table_spans,
            "chart_pages": chart_pages_of(report),
            "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        }

    def _identify_batch(self, items: list[tuple[Path, DocType, SourceDocument]]) -> list[SourceDocument]:
        """Blocking, serial identity assignment after the concurrent parse, in a
        deterministic order so version numbers never depend on parse timing:
        known published_at ascending, originals before corrections, then path."""
        from arp.storage.capture_log import latest_capture

        keyed = []
        for file_path, doc_type, doc in items:
            ref = self._content_store.resolve_document(doc.doc_id)
            if ref is not None and ref.family_id is not None:  # identity is fixed; skip the capture-log scan
                published = ref.published_at
            else:
                published = published_at_for(file_path, latest_capture(self.documents_dir, doc.content_key))
            marker = any(k in file_path.name.lower() for k in CORRECTION_MARKERS)
            keyed.append(((published is None, published or "", marker, str(file_path)), published, doc_type, doc))
        out = []
        with self._identity_lock:
            for _, published, doc_type, doc in sorted(keyed, key=lambda k: k[0]):
                ident = self._identity_locked(doc.doc_id, Path(doc.local_path), doc.company_id, doc_type, published, doc.full_text)
                out.append(doc.model_copy(update=ident))
        return out

    def _identity_locked(
        self, doc_id: str, file_path: Path, company_id: str, doc_type: DocType, published_at: str | None, text: str
    ) -> dict:
        """Assigns family/version once per document: a row that already has a
        family_id keeps it, so re-fetching never renumbers versions."""
        store = self._content_store
        ref = store.resolve_document(doc_id)
        if ref is not None and ref.family_id is not None:
            return {k: getattr(ref, k) for k in ("family_id", "version", "supersedes", "published_at")}
        decision = assign_identity(
            doc_id=doc_id, company_id=company_id, doc_type=doc_type.value, title=file_path.name, text=text,
            published_at=published_at, family=store.list_family,
        )
        store.set_identity(
            doc_id, family_id=decision.family_id, version=decision.version, supersedes=decision.supersedes,
            published_at=published_at, confidence=decision.confidence, needs_review=decision.needs_review,
        )
        return {
            "family_id": decision.family_id, "version": decision.version,
            "supersedes": decision.supersedes, "published_at": published_at,
        }

    def _index_and_archive(
        self, doc_id: str, company_id: str, doc_type: DocType, file_path: Path, content_key: str, full_text: str,
        table_spans: list | None = None,
    ) -> None:
        """Mandatory blob-store archival, run synchronously here since this whole
        method (via _parse_and_identify) already executes off the event loop in
        a to_thread worker. A failed or unverified copy raises."""
        from arp.platform.storage.document_blob_store import upload_or_fail

        # CaptureStoreError propagates: _fetch_one drops the file this fetch.
        ref = self._content_store.resolve_document(doc_id) if self._content_store is not None else None
        stored = ref is not None and ref.content_key == content_key and ref.storage_uri and self._blob_store.exists(content_key)
        if not stored:  # else verified when it was stored and still there
            storage_uri = upload_or_fail(self._blob_store, content_key, file_path.read_bytes())
            if self._content_store is not None:
                self._content_store.set_storage_uri(doc_id, storage_uri)

    def _intake_all(self, entries: list[tuple[Path, DocType]], unread: dict[str, str]) -> list[tuple[Path, DocType]]:
        """Blocking, sorted-order intake over one company's files. Non-accepted
        files stay on disk; the verdict goes to _intake.jsonl and, except for a duplicate, to `unread`."""
        seen: dict[str, str] = {}
        accepted = []
        for file_path, doc_type in entries:
            key = ""
            try:
                if self._content_store is not None:
                    key = self._content_store.content_key_for_file(file_path)
                else:
                    with file_path.open("rb") as f:
                        key = hashlib.file_digest(f, "sha256").hexdigest()
                cached = (key, file_path.suffix.lower()) in self._accepted
                if cached and seen.setdefault(key, str(file_path)) == str(file_path):
                    result = IntakeResult(IntakeState.ACCEPTED)
                else:
                    result = check_intake(file_path, key, seen=seen)
            except Exception as exc:  # noqa: BLE001 - one unreadable file must not abort the fetch
                logger.warning("Intake failed for %s: %s", file_path, exc)
                unread[file_path.name] = _reason(exc)
                try:
                    append_intake(
                        self.documents_dir, file_path, key,
                        IntakeResult(IntakeState.QUARANTINED, f"intake error: {type(exc).__name__}: {exc}"),
                    )
                except Exception:  # noqa: BLE001 - the ledger must not break the fetch
                    logger.exception("Could not log intake error for %s", file_path)
                continue
            if result.state == IntakeState.ACCEPTED:
                self._accepted.add((key, file_path.suffix.lower()))
                accepted.append((file_path, doc_type))
            else:
                append_intake(self.documents_dir, file_path, key, result)
                if result.state != IntakeState.DUPLICATE:
                    unread[file_path.name] = result.reason
        return accepted

    def _folders(self, company_id: str) -> list[Path]:
        """Blocking: the company's own folder and the ones its stored reports are in under another id of it."""
        ids = [company_id, *(self._content_store.folders_of(company_id) if self._content_store else [])]
        folders = [self.documents_dir / safe_id(i, label="company_id") for i in dict.fromkeys(ids)]
        return [folder for folder in folders if folder.exists()]

    def _read_file(self, file_path: Path, doc_type: DocType) -> SourceDocument:
        filed_under = file_path.parent.parent.name
        extra = self._parse_and_identify(file_path, filed_under, doc_type)
        language = detect_language(extra["full_text"])
        return SourceDocument(
            language=language,
            decimal=decimal_for(language),
            company_id=filed_under,
            doc_type=doc_type,
            title=file_path.name,
            local_path=str(file_path),
            **extra,
        )

    def read_ahead(self, file_path: Path) -> SourceDocument | None:
        """Blocking: one stored file as `fetch` will read it, so that the next `fetch` finds its text; None for a file the
        intake refuses. Its family and version are left to `fetch`, which numbers all files of a company in one order."""
        doc_type = _doc_type_of(file_path.parent)
        return self._read_file(file_path, doc_type) if self._intake_all([(file_path, doc_type)], {}) else None

    async def fetch(self, company: CompanyRef, doc_types: list[DocType] | None = None) -> list[SourceDocument]:
        try:
            company_dirs = await asyncio.to_thread(self._folders, company.company_id)
        except UnsafeIdentifierError:
            # A malformed company_id (e.g. containing "..") has no local
            # documents by definition -- fail this one company closed
            # rather than resolving outside documents_dir, and don't
            # abort the whole batch over one bad universe row.
            logger.warning("Rejected unsafe company_id in local document fetch: %r", company.company_id)
            return []
        unread = self.unread[company.company_id] = {}
        wanted = set(doc_types) if doc_types else None
        file_entries: list[tuple[Path, DocType]] = []
        for doc_type_dir in sorted(d for company_dir in company_dirs for d in company_dir.iterdir()):
            if not doc_type_dir.is_dir():
                continue
            doc_type = _doc_type_of(doc_type_dir)
            if wanted and doc_type not in wanted:
                continue
            for file_path in sorted(doc_type_dir.iterdir()):
                if file_path.is_file():
                    file_entries.append((file_path, doc_type))

        async def _fetch_one(file_path: Path, doc_type: DocType) -> tuple[Path, DocType, SourceDocument] | None:
            async with self._parse_sem:
                try:
                    doc = await asyncio.to_thread(self._read_file, file_path, doc_type)
                except Exception as exc:  # noqa: BLE001 - isolate one bad file from the whole fetch
                    logger.warning("Failed to parse %s: %s", file_path, exc)
                    self.parse_errors[file_path.name] = unread[file_path.name] = _reason(exc)
                    return None
            self.parse_errors.pop(file_path.name, None)  # parsed this time: an earlier failure's reason is stale
            if not doc.full_text.strip():
                unread[file_path.name] = "no text found"
                return None
            return file_path, doc_type, doc

        accepted = await asyncio.to_thread(self._intake_all, file_entries, unread)
        results = await asyncio.gather(*(_fetch_one(fp, dt) for fp, dt in accepted))
        items = [r for r in results if r is not None]
        if self._content_store is None:
            return [d for _, _, d in items]
        return await asyncio.to_thread(self._identify_batch, items)
