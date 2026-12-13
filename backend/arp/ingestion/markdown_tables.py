"""Fallback TableSpan/TableCell extractor for GFM Markdown pipe tables and openpyxl XLSX blocks.

Used when Docling does not emit structured TableSpans (e.g., HTML, XLSX sheets, or PyMuPDF4LLM
fallback pages) so programmatic citation grounding still resolves exact `row_label` and `col_label`.
"""

from __future__ import annotations

import re

from arp.schemas.common import TableCell, TableSpan

_GFM_SEP_RE = re.compile(r"^\s*\|?(?:\s*:?-{2,}:?\s*\|)+\s*:?-{2,}:?\s*\|?\s*$")
_SHEET_HEAD_RE = re.compile(r"^##\s+Sheet:\s*(.+?)\s*$")


def _line_offsets(text: str) -> list[tuple[int, int, str]]:
    out: list[tuple[int, int, str]] = []
    pos = 0
    for raw in text.splitlines(keepends=True):
        line = raw.rstrip("\r\n")
        out.append((pos, pos + len(line), line))
        pos += len(raw)
    return out


def _split_pipe_cells(line: str, line_start: int) -> list[tuple[str, int, int]]:
    """Return `(cell_text, abs_char_start, abs_char_end)` for each pipe-separated cell on `line`."""
    stripped = line.strip()
    lead = line.find(stripped)
    inner_start = lead + (1 if stripped.startswith("|") else 0)
    inner_end = lead + len(stripped) - (1 if stripped.endswith("|") and len(stripped) > 1 else 0)
    segment = line[inner_start:inner_end]
    cells: list[tuple[str, int, int]] = []
    cursor = 0
    for part in segment.split("|"):
        val = part.strip()
        if val:
            rel = part.find(val)
            a = line_start + inner_start + cursor + rel
            cells.append((val, a, a + len(val)))
        else:
            a = line_start + inner_start + cursor
            cells.append(("", a, a))
        cursor += len(part) + 1
    return cells


def _build_span(
    table_id: str,
    header_cells: list[tuple[str, int, int]],
    data_rows: list[tuple[int, int, str]],
    span_start: int,
    span_end: int,
    caption: str | None = None,
) -> TableSpan:
    col_labels = [c[0] for c in header_cells]
    cells: list[TableCell] = []
    for line_start, _line_end, line in data_rows:
        row_parts = _split_pipe_cells(line, line_start)
        if not row_parts:
            continue
        row_label = row_parts[0][0] or None
        for col_idx, (val, a, b) in enumerate(row_parts[1:], start=1):
            if not val:
                continue
            col_label = col_labels[col_idx] if col_idx < len(col_labels) else None
            cells.append(TableCell(row_label=row_label, col_label=col_label, char_start=a, char_end=b))
    return TableSpan(
        table_id=table_id,
        char_start=span_start,
        char_end=span_end,
        caption=caption,
        cells=cells,
    )


def _extract_gfm_tables(lines: list[tuple[int, int, str]], start_idx: int) -> tuple[TableSpan | None, int]:
    """Try to parse a GFM Markdown table starting at `start_idx`; returns (span, next_idx)."""
    if start_idx + 1 >= len(lines):
        return None, start_idx + 1
    h_start, _h_end, h_line = lines[start_idx]
    _s_start, s_end, s_line = lines[start_idx + 1]
    if "|" not in h_line or not _GFM_SEP_RE.match(s_line):
        return None, start_idx + 1
    header_cells = _split_pipe_cells(h_line, h_start)
    if len(header_cells) < 2:
        return None, start_idx + 1
    data_rows: list[tuple[int, int, str]] = []
    j = start_idx + 2
    span_end = s_end
    while j < len(lines) and "|" in lines[j][2] and lines[j][2].strip():
        data_rows.append(lines[j])
        span_end = lines[j][1]
        j += 1
    if not data_rows:
        return None, j
    caption = lines[start_idx - 1][2].strip() if start_idx > 0 and lines[start_idx - 1][2].strip() and "|" not in lines[start_idx - 1][2] else None
    span = _build_span("", header_cells, data_rows, h_start, span_end, caption=caption)
    return span, j


def _extract_xlsx_sheet_table(
    lines: list[tuple[int, int, str]], start_idx: int, min_pipes: int
) -> tuple[TableSpan | None, int]:
    """Parse an `openpyxl` `## Sheet: <name>` pipe-delimited block starting at `start_idx`."""
    m = _SHEET_HEAD_RE.match(lines[start_idx][2])
    if not m:
        return None, start_idx + 1
    sheet_name = m.group(1).strip()
    j = start_idx + 1
    while j < len(lines) and not lines[j][2].strip():
        j += 1
    pipe_rows: list[tuple[int, int, str]] = []
    while j < len(lines) and lines[j][2].strip() and lines[j][2].count("|") >= min_pipes:
        if _SHEET_HEAD_RE.match(lines[j][2]):
            break
        pipe_rows.append(lines[j])
        j += 1
    if len(pipe_rows) < 2:
        return None, max(j, start_idx + 1)
    h_start, _h_end, h_line = pipe_rows[0]
    header_cells = _split_pipe_cells(h_line, h_start)
    span = _build_span("", header_cells, pipe_rows[1:], h_start, pipe_rows[-1][1], caption=sheet_name)
    return span, j


def extract_markdown_table_spans(text: str, *, min_xlsx_pipes: int = 1) -> list[TableSpan]:
    """Extract TableSpans + TableCells from GFM Markdown tables and openpyxl `## Sheet:` pipe blocks."""
    lines = _line_offsets(text)
    spans: list[TableSpan] = []
    i = 0
    while i < len(lines):
        if _SHEET_HEAD_RE.match(lines[i][2]):
            span, next_i = _extract_xlsx_sheet_table(lines, i, min_pipes=min_xlsx_pipes)
            if span is not None:
                spans.append(span.model_copy(update={"table_id": f"md_table_{len(spans)}"}))
            i = next_i
            continue
        span, next_i = _extract_gfm_tables(lines, i)
        if span is not None:
            spans.append(span.model_copy(update={"table_id": f"md_table_{len(spans)}"}))
            i = next_i
            continue
        i += 1
    return spans
