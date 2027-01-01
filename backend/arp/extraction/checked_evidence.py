"""Evidence that code has read first (`evidence_reading` "checked"). A number field: every number of the report is held against
the field's rules (arp/extraction/number_checks.py) and the best ones are marked; a report without pages adds its best sentences. Any other field: the sentences of the best
passages, ranked again one by one. Nothing is thrown away: what does not stand in the first package waits in the second, which
the model reads when code cannot confirm its first answer. The text of a block is the document's own, so a quote grounds as usual."""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from pathlib import Path

import numpy as np

from arp.extraction.number_checks import NEAREST, Checked, Wanted, check, is_bare, nearness, rank, same_value, wanted
from arp.extraction.page_evidence import page_starts
from arp.extraction.printed_numbers import PrintedNumber, read_printed_numbers
from arp.extraction.text_numbers import read_text_numbers
from arp.ingestion.outline import pages_of
from arp.retrieval.embeddings import embed_texts
from arp.schemas.common import DocumentChunk, SourceDocument
from arp.schemas.datapoints import FieldDefinition

PASSAGES = 25  # how many the search brings; the sentences are taken from these
ROWS = 20  # values in the first package, each at its best place; the others stand in the second
PASSAGES_WITH_ROWS, PASSAGE_CHARS = 3, 1200
PASSAGES_AGAIN = 12  # whole passages in the second package
SENTENCE_CHARS = 9000  # of the first package for a field that asks for no number
_AROUND, _SHORTEST, _LONGEST = 250, 80, 600  # characters: text kept beside a sentence, and the length of one
_RRF = 20
_BEFORE, _AFTER = 220, 80  # characters of the page around a number: its row, and the line above
MOST_VECTORS = 50_000
_VECTORS: dict[str, np.ndarray] = {}
_WORD = re.compile(r"[^\W\d_]{3,}")
_TOKEN = re.compile(r"[^\W_]+")
_SENTENCE = re.compile(r"[^.!?\n]+(?:[.!?]+|\n|$)")


@dataclass(frozen=True)
class CheckedEvidence:
    first: list[DocumentChunk]
    rest: list[DocumentChunk] = dataclass_field(default_factory=list)


def checked_evidence(field: FieldDefinition, passages: list[DocumentChunk], documents: list[SourceDocument],
                     fiscal_year: int | None, *, fill_rows: bool = False) -> CheckedEvidence:
    """What the model reads first and what it reads when that did not do, from the `passages` of the search, best first. Blocking.
    `fill_rows`: places among the `ROWS` that stay free go to the numbers whose row is worded most like the field."""
    want = wanted(field)
    ranked = _rows(want, documents, fiscal_year) if want else []
    rows = [row for _, row in ranked]
    by_id = {d.doc_id: d for d in documents}
    if rows and any(not d.page_breaks for d in documents):  # a text's rows miss more, its sentences find them
        first = [*rows[:ROWS], *_best_sentences(field, passages, by_id)]
    elif rows:
        first = [*rows[:ROWS], *(_cut(p, PASSAGE_CHARS) for p in passages[:PASSAGES_WITH_ROWS])]
    else:
        first = _best_sentences(field, passages, by_id)
    if want and fill_rows:
        first[len(rows):len(rows)] = _nearest_rows(want, documents, fiscal_year, [value for value, _ in ranked])
    return CheckedEvidence(first, [*rows[ROWS:], *passages[:PASSAGES_AGAIN]])


def _rows(want: Wanted, documents: list[SourceDocument], fiscal_year: int | None) -> list[tuple[float, DocumentChunk]]:
    """The values beside the field's words, best first, each with the text at its best place."""
    found = [(f, doc) for doc in documents for f in rank(_numbers(doc), want, fiscal_year)]
    best = sorted(found, key=lambda x: (len(x[0].places[0].against), -x[0].points))
    return [(f.places[0].number.value, row) for f, doc in best if (row := _row(f.places[0], doc)) is not None]


def _nearest_rows(want: Wanted, documents: list[SourceDocument], fiscal_year: int | None, shown: list[float]) -> list[DocumentChunk]:
    """Rows for the places that the `shown` values leave free. Only from PDFs: there `surroundings` doubts an answer whose row does not
    name the field, so it goes to a person."""
    if len(shown) >= ROWS:
        return []
    near = [(share, n, doc) for doc in documents if _is_local_pdf(doc) for n in _numbers(doc) if (share := nearness(n, want)) >= NEAREST]
    this_year = () if fiscal_year is None else (fiscal_year, fiscal_year + 1)
    near.sort(key=lambda x: (is_bare(x[1]), -x[0], x[1].year not in this_year, x[1].place, x[1].page))
    rows, values = [], list(shown)
    for _, n, doc in near:
        if len(values) >= ROWS:
            break
        if not any(same_value(n.value, v) for v in values) and (row := _row(check(n, want, fiscal_year), doc)) is not None:
            # an id of its own: fields read in one call share a block by its id, and its doubt holds for this field only
            rows.append(row.model_copy(update={"chunk_id": f"fill:{row.chunk_id}"}))
            values.append(n.value)
    return rows


def _numbers(doc: SourceDocument) -> tuple[PrintedNumber, ...]:
    if _is_local_pdf(doc):
        return read_printed_numbers(doc.local_path)
    return () if doc.page_breaks else read_text_numbers(doc.full_text)


def _is_local_pdf(doc: SourceDocument) -> bool:
    return bool(doc.page_breaks and doc.local_path) and doc.local_path.lower().endswith(".pdf") and Path(doc.local_path).is_file()


def _row(checked: Checked, doc: SourceDocument) -> DocumentChunk | None:
    """The document text around the number, under what its table says about it; None when the page's text does not hold it."""
    n = checked.number
    if n.at is not None:  # a report without pages
        return _row_at(checked, doc, n.at, 0, len(doc.full_text), None)
    bounds = [0, *page_starts(doc), len(doc.full_text)]
    if n.page >= len(bounds):
        return None
    lo, hi = bounds[n.page - 1], bounds[n.page]
    page = doc.full_text[lo:hi]
    words = set(_WORD.findall(f"{n.left} {n.above}".lower()))
    printed = r"\s".join(map(re.escape, n.text.split()))
    spots = [m.start() for m in re.finditer(rf"(?<![\d.,]){printed}(?![\d])", page)]
    if not spots:
        return None
    at = max(spots, key=lambda i: len(words & set(_WORD.findall(page[max(0, i - _BEFORE):i].lower()))))
    return _row_at(checked, doc, lo + at, lo, hi, n.page)


def _row_at(checked: Checked, doc: SourceDocument, at: int, lo: int, hi: int, page: int | None) -> DocumentChunk:
    """The text around the number that starts at `at`, inside its page (`lo` to `hi`)."""
    n = checked.number
    start, end = max(lo, at - _BEFORE), min(hi, at + len(n.text) + _AFTER)
    note = " | ".join(filter(None, [f"number {n.text}", f"row {n.left[-120:]}", n.column and f"column {n.column[:80]}", n.year and f"year {n.year}",
                                    checked.against and f"doubt: {', '.join(checked.against)}"]))
    return DocumentChunk(chunk_id=f"row:{doc.doc_id}:{at}", doc_id=doc.doc_id, company_id=doc.company_id, doc_type=doc.doc_type,
                         section=" > ".join(reversed(n.headings[:2])) or None, unit_note=note, page=page, page_start=page,
                         page_end=page, text=doc.full_text[start:end], char_start=start, char_end=end)


def _cut(passage: DocumentChunk, chars: int) -> DocumentChunk:
    """The middle of a passage: its window is built around the hit."""
    middle = (passage.char_start + passage.char_end) // 2
    start, end = max(passage.char_start, middle - chars // 2), min(passage.char_end, middle + chars // 2)
    return passage.model_copy(update={"text": passage.text[start - passage.char_start:end - passage.char_start], "char_start": start, "char_end": end})


def _best_sentences(field: FieldDefinition, passages: list[DocumentChunk], documents: dict[str, SourceDocument]) -> list[DocumentChunk]:
    """The sentences that fit the field best by its words, by meaning and by their passage's place, each with the text beside it."""
    place: dict[tuple[str, int, int], int] = {}
    for i, p in enumerate(passages):
        for start, end in _sentences(p):
            place.setdefault((p.doc_id, start, end), i)
    if not place:
        return []
    spans = list(place)
    texts = [documents[doc_id].full_text[start:end] for doc_id, start, end in spans]
    order = _fused(_by_words(f"{field.name} {' '.join(field.seed_keywords)}", texts),
                   _by_meaning([f"{field.name}. {field.description}", *field.search_queries], texts), np.array(list(place.values())) * 2)
    windows: dict[str, list[tuple[int, int]]] = {}
    for i in order:
        doc_id, start, end = spans[i]
        length = len(documents[doc_id].full_text)
        windows[doc_id] = _joined([*windows.get(doc_id, []), (max(0, start - _AROUND), min(length, end + _AROUND))])
        if sum(b - a for w in windows.values() for a, b in w) >= SENTENCE_CHARS:
            break
    return [_window(documents[doc_id], start, end) for doc_id, w in windows.items() for start, end in w]


def _sentences(passage: DocumentChunk) -> list[tuple[int, int]]:
    """Where the passage's sentences stand in its document; short ones go with the next."""
    out, start = [], 0
    for m in _SENTENCE.finditer(passage.text):
        if m.end() - start >= _SHORTEST:
            out.append((start, m.end()))
            start = m.end()
    if len(passage.text) > start:
        out.append((start, len(passage.text)))
    return [(passage.char_start + a, passage.char_start + min(b, a + _LONGEST)) for a, b in out]


def _by_words(query: str, texts: list[str]) -> np.ndarray:
    """The rank of each text by BM25, 0 for the best."""
    counts = [Counter(_TOKEN.findall(t.lower())) for t in texts]
    lengths = np.array([c.total() for c in counts], dtype=float)
    penalty = 1.5 * (0.25 + 0.75 * lengths / max(lengths.mean(), 1.0))
    scores = np.zeros(len(texts))
    for word in _TOKEN.findall(query.lower()):
        n = np.array([c[word] for c in counts], dtype=float)
        holding = np.count_nonzero(n)
        scores += math.log(1 + (len(texts) - holding + 0.5) / (holding + 0.5)) * n * 2.5 / (n + penalty)
    return _ranks(scores)


def _by_meaning(queries: list[str], texts: list[str]) -> np.ndarray:
    vectors = _vectors([*queries, *texts])
    return _ranks((vectors[len(queries):] @ vectors[:len(queries)].T).max(axis=1))


def _vectors(texts: list[str]) -> np.ndarray:
    """One row per text. Kept, since the fields of a schema share most of their sentences; the new ones are embedded together."""
    known = {t: _VECTORS.get(t) for t in texts}
    if new := [t for t, v in known.items() if v is None]:
        found = {t: v / (np.linalg.norm(v) or 1.0) for t, v in zip(new, embed_texts(new), strict=True)}
        known |= found
        if len(_VECTORS) > MOST_VECTORS:
            _VECTORS.clear()
        _VECTORS.update(found)
    return np.stack([known[t] for t in texts])


def _ranks(scores: np.ndarray) -> np.ndarray:
    return np.argsort(np.argsort(-scores, kind="stable"), kind="stable")


def _fused(*ranks: np.ndarray) -> np.ndarray:
    """Reciprocal rank fusion: the places of the texts, best first."""
    return np.argsort(-sum(1 / (_RRF + r) for r in ranks), kind="stable")


def _joined(windows: list[tuple[int, int]]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for start, end in sorted(windows):
        if out and start <= out[-1][1]:
            out[-1] = (out[-1][0], max(end, out[-1][1]))
        else:
            out.append((start, end))
    return out


def _window(doc: SourceDocument, start: int, end: int) -> DocumentChunk:
    page, page_end = pages_of(doc, start, end)
    return DocumentChunk(chunk_id=f"text:{doc.doc_id}:{start}", doc_id=doc.doc_id, company_id=doc.company_id, doc_type=doc.doc_type,
                         page=page, page_start=page, page_end=page_end, text=doc.full_text[start:end], char_start=start, char_end=end)
