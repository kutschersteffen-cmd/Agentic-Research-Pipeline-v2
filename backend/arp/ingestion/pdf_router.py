"""Hybrid CPU PDF page router, fast PyMuPDF4LLM prose extractor, and per-page checkpoints.

Routes born-digital narrative pages to PyMuPDF4LLM (with layout/OCR disabled for C-speed CPU
throughput), skips empty pages, and reserves Docling strictly for table-heavy (no OCR) and
scanned (OCR) pages, while flagging vector-heavy chart pages for optional vision fallback.

Both `pymupdf` and `pymupdf4llm` live in the optional `[parsing]` extra and are imported lazily
so core installations without `[parsing]` never fail at import time.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from arp.core.atomic_io import atomic_write_text, read_text_utf8
from arp.core.pdf_text import pymupdf_page_text
from arp.schemas.common import TableSpan

logger = logging.getLogger(__name__)

FAST_READER_VERSION = 3  # part of the hybrid parser version: bump when `extract_fast_pages` changes what it returns
PageRouteKind = Literal["empty", "scanned", "table_heavy", "text_only"]

# Matches US & European financial tokens: 1,234 | €45.6 | $12.5 | (1,250) | -12.4% | 1.234,5
_FINANCIAL_NUM_RE = re.compile(r"^\(?[-–−+]?[$€£¥]?\d[\d,\.]*%?\)?$")
# PyMuPDF4LLM wraps every bold line in its own `**...**`, so a quote that runs over bold lines would no longer match
# its source text (and a grounded citation of it would fail); Docling's markdown has no such markers on prose.
# A bold line standing alone as a block is a heading: Docling writes it as `## ...`, and the section split and the
# heading path of each chunk (part of its embedded text) need it, so it becomes one before the markers go.
_HEADING_RE = re.compile(r"(?:(?<=\n\n)|\A)\*\*([^*\n]{1,120}?)\*\*[ \t]*(?=\n\s*\n|\s*\Z)")
_EMPHASIS_RE = re.compile(r"</?u>|\*\*|(?<![_\w])__(?=\S)|(?<=\S)__(?![_\w])")


def _clean_fast_text(text: str) -> str:
    return _EMPHASIS_RE.sub("", _HEADING_RE.sub(r"## \1", text))
_LIST_MARKER_RE = re.compile(r"^\d{1,2}\.$")
_CHART_TEXT_RE = re.compile(
    r"(bridge|waterfall|chart|pathway|trajectory|emissions|capex|mtco2|ktco2|tco2|%)",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class HybridPresetConfig:
    numeric_density_threshold: float | None
    min_numeric_tokens: int
    min_aligned_rows: int
    min_vector_lines: int | None
    min_numeric_rows: int | None = None  # lines with at least 2 financial numbers; None: this rule is off


PRESET_CONFIGS: dict[str, HybridPresetConfig] = {
    "high_recall": HybridPresetConfig(
        numeric_density_threshold=0.18,
        min_numeric_tokens=8,
        min_aligned_rows=5,
        min_vector_lines=5,
    ),
    "balanced": HybridPresetConfig(
        numeric_density_threshold=0.25,
        min_numeric_tokens=12,
        min_aligned_rows=7,
        min_vector_lines=8,
    ),
    # Measured on the retrieval golden set (spec parser-routing): a fifth to a third of the pages to Docling instead
    # of nearly all, no gold span lost. Drawings alone no longer make a table: designed reports have ~170 per page.
    "tables": HybridPresetConfig(
        numeric_density_threshold=None,
        min_numeric_tokens=0,
        min_aligned_rows=5,
        min_vector_lines=None,
        min_numeric_rows=3,
    ),
}


@dataclass(frozen=True, slots=True)
class PageRoute:
    page_number: int  # 1-indexed
    route: PageRouteKind
    chart_candidate: bool
    char_count: int = 0
    image_coverage: float = 0.0
    numeric_tokens: int = 0
    numeric_density: float = 0.0
    aligned_rows: int = 0
    numeric_rows: int = 0
    vector_lines: int = 0
    decorative_photo: bool = False


def hybrid_parser_available() -> bool:
    """True when both optional `pymupdf` and `pymupdf4llm` packages can be imported."""
    return (
        importlib.util.find_spec("pymupdf") is not None
        and importlib.util.find_spec("pymupdf4llm") is not None
    )


def preset_config(preset: str) -> HybridPresetConfig:
    return PRESET_CONFIGS.get(preset, PRESET_CONFIGS["high_recall"])


def _is_financial_number(token: str) -> bool:
    return bool(_FINANCIAL_NUM_RE.match(token)) and not bool(_LIST_MARKER_RE.match(token))


def _image_stats(page: Any) -> tuple[float, int, bool]:
    """Return `(image_coverage, image_count, single_fullbleed_color_photo)`.

    Glossy integrated annual reports often contain full-bleed color RGB/CMYK divider
    photographs with <20 text chars. Routing them to RapidOCR wastes CPU returning empty
    text, whereas real scanned documents are typically grayscale/monochrome (colorspace 1)
    or multi-image/partial-page scans.
    """
    rect = getattr(page, "rect", None)
    page_area = max(1.0, float(rect.width) * float(rect.height)) if rect is not None else 1.0
    img_area = 0.0
    images: list[dict[str, Any]] = []
    try:
        raw_imgs = page.get_image_info(xrefs=False) or []
        for img in raw_imgs:
            if not isinstance(img, dict):
                continue
            images.append(img)
            bbox = img.get("bbox")
            if bbox and len(bbox) >= 4:
                w = max(0.0, float(bbox[2]) - float(bbox[0]))
                h = max(0.0, float(bbox[3]) - float(bbox[1]))
                img_area += w * h
    except Exception:  # noqa: BLE001
        return 0.0, 0, False
    coverage = min(1.0, img_area / page_area)
    is_color_photo = False
    if len(images) == 1 and coverage >= 0.95:
        img0 = images[0]
        cs = img0.get("colorspace")
        bpc = img0.get("bpc")
        ext = str(img0.get("ext", "")).lower()
        filt = str(img0.get("filter", "")).lower()
        is_jpeg = ext in ("jpeg", "jpg") or "dct" in filt
        is_color_photo = is_jpeg and (isinstance(cs, int) and cs >= 3) and (bpc is None or int(bpc) >= 8)
    return coverage, len(images), is_color_photo


def _count_vector_lines(page: Any) -> int:
    """Count vector paths / line segments drawn on a PDF page."""
    try:
        drawings = page.get_cdrawings()
    except Exception:  # noqa: BLE001
        return 0
    total = 0
    for d in drawings:
        items = d.get("items") if isinstance(d, dict) else None
        total += len(items) if items else 1
    return total


def _count_aligned_rows(words: list[tuple]) -> int:
    """Count horizontal rows exhibiting tabular multi-column or multi-number alignment."""
    rows_by_y: dict[int, list[tuple[float, float, str]]] = {}
    for w in words:
        x0, y0, x1, _, text = w[0], w[1], w[2], w[3], w[4]
        y_bin = round(float(y0) / 4.0) * 4
        rows_by_y.setdefault(y_bin, []).append((float(x0), float(x1), str(text)))

    aligned = 0
    for rwords in rows_by_y.values():
        rwords.sort(key=lambda item: item[0])
        num_xs = [x0 for x0, _, tok in rwords if _is_financial_number(tok)]
        has_num_cols = len(num_xs) >= 2 and (max(num_xs) - min(num_xs)) >= 35.0
        wide_gaps = sum(1 for a, b in zip(rwords, rwords[1:], strict=False) if (b[0] - a[1]) >= 28.0)
        if has_num_cols or wide_gaps >= 2:
            aligned += 1
    return aligned


def _count_numeric_rows(words: list[tuple]) -> int:
    """Lines (words grouped by y) that hold at least two financial numbers: a table row, whatever its layout."""
    numbers_by_y: dict[int, int] = {}
    for w in words:
        if _is_financial_number(str(w[4])):
            y_bin = round(float(w[1]) / 4.0) * 4
            numbers_by_y[y_bin] = numbers_by_y.get(y_bin, 0) + 1
    return sum(1 for n in numbers_by_y.values() if n >= 2)


def classify_pdf_page(page: Any, cfg: HybridPresetConfig, page_number: int = 1) -> PageRoute:
    """Classify one 1-indexed PyMuPDF page with strict precedence:
    empty -> decorative_photo -> scanned -> table_heavy -> text_only, plus orthogonal chart_candidate.
    """
    words = page.get_text("words") or []
    raw_text = page.get_text("text") or ""
    char_count = sum(len(str(w[4])) for w in words) if words else len(raw_text.strip())
    image_coverage, _img_count, is_color_photo = _image_stats(page)
    vector_lines = _count_vector_lines(page)
    chart_candidate = bool(vector_lines >= 25 and char_count < 300 and _CHART_TEXT_RE.search(raw_text))

    if char_count < 20 and image_coverage < 0.05:
        return PageRoute(
            page_number=page_number,
            route="empty",
            chart_candidate=chart_candidate,
            char_count=char_count,
            image_coverage=image_coverage,
            vector_lines=vector_lines,
        )
    if char_count < 20 and is_color_photo and vector_lines < 5:
        return PageRoute(
            page_number=page_number,
            route="empty",
            chart_candidate=chart_candidate,
            char_count=char_count,
            image_coverage=image_coverage,
            vector_lines=vector_lines,
            decorative_photo=True,
        )
    if char_count < 20 and image_coverage >= 0.05:
        return PageRoute(
            page_number=page_number,
            route="scanned",
            chart_candidate=chart_candidate,
            char_count=char_count,
            image_coverage=image_coverage,
            vector_lines=vector_lines,
        )

    token_count = len(words)
    numeric_tokens = sum(1 for w in words if _is_financial_number(str(w[4])))
    numeric_density = numeric_tokens / max(1, token_count)
    aligned_rows = _count_aligned_rows(words)
    numeric_rows = _count_numeric_rows(words)

    is_table = (
        (
            cfg.numeric_density_threshold is not None
            and numeric_density >= cfg.numeric_density_threshold
            and numeric_tokens >= cfg.min_numeric_tokens
        )
        or aligned_rows >= cfg.min_aligned_rows
        or (cfg.min_vector_lines is not None and vector_lines >= cfg.min_vector_lines)
        or (cfg.min_numeric_rows is not None and numeric_rows >= cfg.min_numeric_rows)
    )
    route: PageRouteKind = "table_heavy" if is_table else "text_only"
    return PageRoute(
        page_number=page_number,
        route=route,
        chart_candidate=chart_candidate,
        char_count=char_count,
        image_coverage=image_coverage,
        numeric_tokens=numeric_tokens,
        numeric_density=numeric_density,
        aligned_rows=aligned_rows,
        numeric_rows=numeric_rows,
        vector_lines=vector_lines,
    )


def extract_fast_pages(pdf_path: Path | str, page_indices: list[int]) -> dict[int, str]:
    """Extract requested 1-indexed pages using PyMuPDF4LLM with layout/OCR disabled."""
    if not page_indices:
        return {}
    import pymupdf
    import pymupdf4llm

    if hasattr(pymupdf4llm, "use_layout"):
        pymupdf4llm.use_layout(False)

    ordered = sorted(dict.fromkeys(page_indices))
    zero_indices = [p - 1 for p in ordered]
    doc = pymupdf.open(str(pdf_path))
    try:
        if getattr(doc, "needs_pass", False):
            doc.authenticate("")
        chunks = pymupdf4llm.to_markdown(
            doc,
            pages=zero_indices,
            page_chunks=True,
            show_progress=False,
            table_strategy=None,
            ignore_images=True,
            ignore_graphics=True,
        )
        out: dict[int, str] = {}
        for pos, chunk in enumerate(chunks):
            meta = chunk.get("metadata") or {}
            pg = meta.get("page") or meta.get("page_number")
            page_no = int(pg) if pg is not None else ordered[pos]
            out[page_no] = _clean_fast_text(chunk.get("text", ""))
        for p in ordered:
            if p not in out and 1 <= p <= len(doc):
                out[p] = pymupdf_page_text(doc[p - 1])
        return out
    finally:
        doc.close()


def checkpoint_config_hash(preset: str, tf_mode: str, ocr: bool, parser: str) -> str:
    """12-char hex digest identifying routing preset, TableFormer mode, OCR setting and the Docling version (`parser`),
    so a page checkpointed by one Docling is never resumed by another."""
    return hashlib.sha256(f"{preset}:{tf_mode}:{ocr}:{parser}".encode()).hexdigest()[:12]


def checkpoint_path(checkpoint_dir: Path, file_sha256: str, cfg_hash12: str, page_no: int) -> Path:
    return checkpoint_dir / f"{file_sha256}_{cfg_hash12}_p{page_no}.json"


def load_page_checkpoint(path: Path) -> tuple[str, list[TableSpan]] | None:
    """Load a previously checkpointed page's markdown and page-relative TableSpans."""
    if not path.is_file():
        return None
    try:
        payload = json.loads(read_text_utf8(path))
        text = payload["text"]
        if not isinstance(text, str):
            return None
        spans = [TableSpan.model_validate(s) for s in payload.get("table_spans", [])]
        return text, spans
    except Exception:  # noqa: BLE001 - corrupt checkpoint treated as miss
        return None


def write_page_checkpoint(path: Path, text: str, table_spans: list[TableSpan]) -> None:
    """Atomically write one page's markdown and page-relative TableSpans to disk."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(
        {"text": text, "table_spans": [s.model_dump() for s in table_spans]},
        ensure_ascii=False,
    )
    atomic_write_text(path, payload)


def chart_pages_of(report: dict | None) -> list[int]:
    """The chart pages a parse report's routing lists; none when the parse was not routed."""
    routing = report.get("routing") if isinstance(report, dict) else None
    return list(routing.get("chart_pages", [])) if isinstance(routing, dict) else []


def cleanup_checkpoints(paths: list[Path]) -> None:
    for p in paths:
        try:
            p.unlink(missing_ok=True)
        except OSError:
            logger.debug("Could not remove checkpoint %s", p, exc_info=True)


def build_routing_report(
    *,
    preset: str,
    tableformer_mode: Literal["fast", "accurate"],
    routes: list[PageRoute],
    fallback_pages: list[int],
    resumed_pages: list[int],
) -> dict[str, Any]:
    """Build the canonical `parse_report["routing"]` dictionary."""
    return {
        "preset": preset,
        "tableformer_mode": tableformer_mode,
        "text_only": sum(1 for r in routes if r.route == "text_only"),
        "table_heavy": sum(1 for r in routes if r.route == "table_heavy"),
        "scanned": sum(1 for r in routes if r.route == "scanned"),
        "empty": sum(1 for r in routes if r.route == "empty"),
        "docling_pages": sum(1 for r in routes if r.route in ("table_heavy", "scanned")),
        "scanned_pages": sorted(r.page_number for r in routes if r.route == "scanned"),
        "empty_pages": sorted(r.page_number for r in routes if r.route == "empty"),
        "fallback_pages": sorted(dict.fromkeys(fallback_pages)),
        "resumed_pages": sorted(dict.fromkeys(resumed_pages)),
        "chart_pages": sorted(r.page_number for r in routes if r.chart_candidate),
    }
