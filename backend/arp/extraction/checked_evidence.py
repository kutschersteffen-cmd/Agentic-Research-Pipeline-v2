"""Rows checked by code as evidence (`evidence_reading` "checked"): every number of the report is held against the field's
rules first (arp/extraction/number_checks.py), and the model reads the rows that remain plus the best passages of the search,
each cut short. The text of a block is the document's own, so a quote grounds as it does from any passage."""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from pathlib import Path

from arp.extraction.number_checks import Checked, rank, wanted
from arp.extraction.page_evidence import page_starts
from arp.extraction.printed_numbers import printed_numbers
from arp.schemas.common import DocumentChunk, SourceDocument
from arp.schemas.datapoints import FieldDefinition

logger = logging.getLogger(__name__)

ROWS = 12  # values, each at its best place
PASSAGES_WITH_ROWS, PASSAGE_CHARS = 3, 1200
PASSAGES_ALONE, PASSAGE_ALONE_CHARS = 6, 1500
_BEFORE, _AFTER = 220, 80  # characters of the page around a number: its row, and the line above
_WORD = re.compile(r"[^\W\d_]{3,}")


def checked_evidence(field: FieldDefinition, passages: list[DocumentChunk], documents: list[SourceDocument],
                     fiscal_year: int | None, siblings: Sequence[FieldDefinition] = ()) -> list[DocumentChunk]:
    """The checked rows of a number field, then the first passages; for any other field the first passages alone. Blocking."""
    rows = _rows(field, documents, fiscal_year, siblings)
    if not rows:
        return [_cut(p, PASSAGE_ALONE_CHARS) for p in passages[:PASSAGES_ALONE]]
    return [*rows, *(_cut(p, PASSAGE_CHARS) for p in passages[:PASSAGES_WITH_ROWS])]


def _rows(field: FieldDefinition, documents: list[SourceDocument], fiscal_year: int | None, siblings: Sequence[FieldDefinition]) -> list[DocumentChunk]:
    want = wanted(field, siblings)
    if want is None:
        return []
    found = [(f, doc) for doc in documents if _is_local_pdf(doc) for f in rank(printed_numbers(doc.local_path), want, fiscal_year)[:ROWS]]
    best = sorted(found, key=lambda x: -x[0].points)[:ROWS]
    return [row for f, doc in best if (row := _row(f.places[0], doc)) is not None]


def _is_local_pdf(doc: SourceDocument) -> bool:
    return bool(doc.page_breaks and doc.local_path) and doc.local_path.lower().endswith(".pdf") and Path(doc.local_path).is_file()


def _row(checked: Checked, doc: SourceDocument) -> DocumentChunk | None:
    """The document text around the number, under what its table says about it; None when the page's text does not hold it."""
    n = checked.number
    bounds = [0, *page_starts(doc), len(doc.full_text)]
    if n.page >= len(bounds):
        return None
    lo, hi = bounds[n.page - 1], bounds[n.page]
    page = doc.full_text[lo:hi]
    words = set(_WORD.findall(f"{n.left} {n.above}".lower()))
    spots = [m.start() for m in re.finditer(rf"(?<![\d.,]){re.escape(n.text.strip())}(?![\d])", page)]
    if not spots:
        return None
    at = max(spots, key=lambda i: len(words & set(_WORD.findall(page[max(0, i - _BEFORE):i].lower()))))
    start, end = lo + max(0, at - _BEFORE), lo + min(len(page), at + len(n.text) + _AFTER)
    note = " | ".join(filter(None, [f"number {n.text}", f"row {n.left[-120:]}", n.column and f"column {n.column[:80]}", n.year and f"year {n.year}"]))
    return DocumentChunk(chunk_id=f"row:{doc.doc_id}:{lo + at}", doc_id=doc.doc_id, company_id=doc.company_id, doc_type=doc.doc_type,
                         section=" > ".join(reversed(n.headings[:2])) or None, unit_note=note, page=n.page, page_start=n.page,
                         page_end=n.page, text=doc.full_text[start:end], char_start=start, char_end=end)


def _cut(passage: DocumentChunk, chars: int) -> DocumentChunk:
    """The middle of a passage: its window is built around the hit."""
    middle = (passage.char_start + passage.char_end) // 2
    start, end = max(passage.char_start, middle - chars // 2), min(passage.char_end, middle + chars // 2)
    return passage.model_copy(update={"text": passage.text[start - passage.char_start:end - passage.char_start], "char_start": start, "char_end": end})
