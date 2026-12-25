"""The rows two readings of an object type become (spec page-reading-fact-vocabulary, slice 4): one row per fact, checked
against its quote and against the other reading. No model call and no store."""

from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path

from arp.checks.numeric import candidates
from arp.extraction.object_reading import FactDraft, ObjectDraft
from arp.extraction.table_sums import misread_rows, printed_numbers
from arp.grounding import ground_citations
from arp.normalise.currency import printed_currency
from arp.normalise.locale import citation_decimal
from arp.normalise.units import lookup_unit
from arp.normalise.value import NUMERIC, TypedValue, printed_amount, typed_value
from arp.retrieval.evidence import contains_phrase
from arp.schemas.common import Citation, DocumentChunk, ProvenanceInfo, SourceDocument
from arp.schemas.datapoints import Alternative, ExtractedField, FieldDataType, FieldDefinition, PeriodValue, ValueState
from arp.schemas.object_types import BASIS_PREFIX, DISTINGUISH, ObjectType
from arp.schemas.review import ReasonCode

MAX_SLUG = 60
MIN_ROW_WORDS, ROW_WORDS_SHARE = 5, 0.9  # a table row found on its page word by word (`_by_words`)
_WORD = re.compile(r"\w[\w.,%/-]*\w|\w")
_ISIN = re.compile(r"\b[A-Z]{2}[A-Z0-9]{9}\d\b")
_YES_NO = {"yes": True, "true": True, "no": False, "false": False}


@dataclass(frozen=True)
class RowContext:
    object_type: ObjectType
    fields: dict[str, FieldDefinition]
    known: list[str]  # the slugs the prompt listed
    evidence: list[DocumentChunk]
    documents_by_id: dict[str, SourceDocument]
    fuzzy_threshold: float
    fiscal_year_end: str | None
    latest_period: str | None  # the period of a fact without a year


@dataclass(frozen=True)
class Fact:
    field: FieldDefinition
    object_name: str
    slug: str
    answers: dict[str, str]
    typed: TypedValue
    printed: PeriodValue
    citation: Citation  # its `passage_id` names the block of the prompt when it is grounded
    grounded: bool
    year_missing: bool

    @property
    def basis(self) -> str:
        return ":".join([f"{BASIS_PREFIX}{self.field.object_type}", self.slug, *(f"{k}={v}" for k, v in self.answers.items())])

    @property
    def row_key(self) -> tuple:
        return self.field.field_id, self.typed.period_end, self.basis

    @property
    def unanswered(self) -> list[str]:
        return [k for k in DISTINGUISH if k in self.field.distinguish and k not in self.answers]


@dataclass
class _Row:
    """One fact that becomes a row, and what else was read for the same field, period and basis."""

    fact: Fact
    note: str
    confirmed: bool = False
    others: list[tuple[Fact, str]] = field(default_factory=list)  # (fact with another value, the reading it is from)
    fits_as: float | None = None  # the number with which its table adds up to the printed total, when the one read does not


def slug_of(name: str, same_as: str | None, known: list[str]) -> str:
    if same_as in known:
        return same_as
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name).strip("-")
    if slug and len(slug) <= MAX_SLUG:
        return slug
    tail = "-" + hashlib.sha256(name.encode()).hexdigest()[:8]
    return slug[:MAX_SLUG - len(tail)] + tail


def rows_of(first: list[ObjectDraft], second: list[ObjectDraft], ctx: RowContext, provenance: Callable[[FieldDefinition], ProvenanceInfo]) -> list[ExtractedField]:
    """One row per fact of the first reading, then one per fact that only the second reading has."""
    rows = _merged(_facts(first, ctx), "Only the first reading found this.", "extractor")
    spare = _confirm(rows, _facts(second, ctx))
    by_key = {r.fact.row_key: r for r in rows}
    only_second = []
    for fact in spare:
        if row := by_key.get(fact.row_key):
            row.others.append((fact, "verifier"))
            row.note = "The readings differ."
        else:
            only_second.append(fact)
    rows += _merged(only_second, "Only the second reading found this.", "verifier")
    _check_sums(rows, ctx.evidence)
    return [_extracted(row, provenance(row.fact.field)) for row in rows]


def _check_sums(rows: list[_Row], evidence: list[DocumentChunk]) -> None:
    """Sets `fits_as` on the rows whose table adds up to its printed total only with another reading of their number."""
    pages = {b.chunk_id: b for b in evidence if b.page}
    tables: dict[tuple, dict[str, _Row]] = {}
    for row in rows:
        f = row.fact
        if f.grounded and f.citation.passage_id in pages and type(f.typed.value) in (int, float):
            tables.setdefault((f.citation.passage_id, f.field.field_id, f.typed.period_end, tuple(f.answers.items())), {}).setdefault(f.slug, row)
    for (page, *_), table in tables.items():
        found = list(table.values())
        for i, value in misread_rows([abs(float(r.fact.typed.value)) for r in found], printed_numbers(pages[page].text)).items():
            found[i].fits_as = value


def _facts(objects: list[ObjectDraft], ctx: RowContext) -> list[Fact]:
    return [_fact(o, f, ctx) for o in objects for f in o.facts if f.field_id in ctx.fields and f.value not in (None, "")]


def _fact(obj: ObjectDraft, draft: FactDraft, ctx: RowContext) -> Fact:
    spec = ctx.fields[draft.field_id]
    citation = _located(draft, ctx)
    year = draft.year if ctx.object_type.dated and draft.year and 1900 <= draft.year <= 2100 else None
    printed = PeriodValue(
        value=_as_type(draft.value, spec), raw_value_text=draft.value if isinstance(draft.value, str) else None, unit_text=draft.unit,
        period_text=str(year) if year else None, planned_period_end=ctx.latest_period, citations=[citation])
    typed = typed_value(spec, printed, fiscal_year_end=ctx.fiscal_year_end, planned={ctx.latest_period} - {None},
                        decimal=citation_decimal([citation], ctx.documents_by_id),
                        currency=printed_currency(printed, ctx.documents_by_id, {b.chunk_id: b for b in ctx.evidence}))
    if spec.data_type == FieldDataType.CURRENCY_AMOUNT and typed.canonical_value is not None and not _is_money(typed.canonical_unit):
        typed = replace(typed, canonical_value=None, canonical_unit=None, reasons=[*typed.reasons, ReasonCode.CHECK_FAILED],
                        notes=[*typed.notes, "No currency was read."])  # 52 without "USD m" would count as 52
    given = draft.answers.model_dump() if draft.answers else {}
    return Fact(
        field=spec, object_name=obj.name, slug=slug_of(obj.name, obj.same_as, ctx.known),
        answers={k: given[k] for k in DISTINGUISH if given.get(k) in spec.distinguish.get(k, ())},
        typed=typed, printed=printed, citation=citation, grounded=citation.grounded and _quote_has_value(spec, typed, draft.quote),
        year_missing=ctx.object_type.dated and year is None)


def _is_money(unit: str | None) -> bool:
    info = lookup_unit(unit) if unit else None
    return info is not None and info.dimension == "currency"


def _as_type(value: str | float | bool, spec: FieldDefinition) -> str | float | bool:
    if spec.data_type == FieldDataType.BOOLEAN and isinstance(value, str):
        return _YES_NO.get(value.strip().lower(), value)
    return value


def _located(draft: FactDraft, ctx: RowContext) -> Citation:
    """The quote's place: looked for in the blocks with the stated page number first, then in all others."""
    blocks = sorted(ctx.evidence, key=lambda b: draft.page is None or b.page != draft.page)  # stable: prompt order otherwise
    cite = None
    for block in blocks:
        cite = Citation(doc_id=block.doc_id, doc_type=block.doc_type, quote=draft.quote, passage_id=block.chunk_id,
                        location=f"p. {draft.page}" if draft.page else None)
        (found,) = ground_citations([cite], ctx.documents_by_id, ctx.fuzzy_threshold, passages={block.chunk_id: block})
        if found.grounded:
            return found
    if by_words := next((c for b in blocks if b.page and b.page == draft.page and (c := _by_words(cite, draft, b, ctx.documents_by_id[b.doc_id]))), None):
        return by_words
    # nowhere: the reviewer still sees the quote, under the document whose page the model named
    return cite.model_copy(update={"doc_id": blocks[0].doc_id, "doc_type": blocks[0].doc_type, "passage_id": None})


def _by_words(cite: Citation, draft: FactDraft, block: DocumentChunk, doc: SourceDocument) -> Citation | None:
    """A table row whose cells the page's text holds in another order: the model copied the row from the image. It counts when
    the printed value and nearly every word of the quote stand on the named page; the citation then points at the value, or
    at the longest word when the value is no number. A shorter quote counts only when the page prints its value just once."""
    quoted = _WORD.findall(draft.quote)
    words = {w.casefold() for w in quoted}
    on_page: dict[str, list[re.Match]] = {}
    for m in _WORD.finditer(block.text):
        on_page.setdefault(m[0].casefold(), []).append(m)
    share = len(words & on_page.keys()) / len(words) if words else 0.0
    number = isinstance(draft.value, (int, float)) and not isinstance(draft.value, bool)
    if number:
        pointer = next((w for w in quoted if any(math.isclose(abs(float(draft.value)), abs(n), rel_tol=1e-9) for n in candidates(w))), None)
    else:
        pointer = max(quoted, key=len, default=None)
    places = on_page.get(pointer.casefold(), []) if pointer else []
    enough = share >= ROW_WORDS_SHARE if len(words) >= MIN_ROW_WORDS else number and share == 1 and len(places) == 1
    at = places[0] if places and enough else None
    if at is None:
        return None
    start = block.char_start + at.start()
    return cite.model_copy(update={
        "doc_id": block.doc_id, "doc_type": block.doc_type, "passage_id": block.chunk_id, "page": block.page, "grounded": True,
        "company_id": doc.company_id, "source_filename": Path(doc.local_path).name if doc.local_path else None,
        "source_url": None if doc.local_path else doc.source_url, "content_key": doc.content_key, "parser_version": doc.parser_version,
        "char_start": start, "char_end": start + len(at[0]), "span_text": at[0], "match_method": "fuzzy", "match_score": round(share, 3)})


def _quote_has_value(spec: FieldDefinition, typed: TypedValue, quote: str) -> bool:
    if spec.data_type not in NUMERIC:
        return True
    v = typed.value
    return isinstance(v, (int, float)) and any(math.isclose(abs(v), abs(n), rel_tol=1e-9) for n in candidates(quote))


def _merged(facts: list[Fact], note: str, source: str) -> list[_Row]:
    """Facts of one reading: the first of a field, period and basis is the row, another value is kept beside it."""
    rows: dict[tuple, _Row] = {}
    for fact in facts:
        row = rows.setdefault(fact.row_key, _Row(fact, note))
        if not any(_same_value(fact, seen) for seen in (row.fact, *(o for o, _ in row.others))):
            row.others.append((fact, source))
    return list(rows.values())


def _confirm(rows: list[_Row], second: list[Fact]) -> list[Fact]:
    """Marks each row the second reading also has; returns the second facts left over. A fact confirms one row at most,
    the row of its own object before any other."""
    spare: list[Fact] = []
    for fact in second:  # the same value twice in one reading is one fact
        if not any(fact.row_key == s.row_key and _same_value(fact, s) for s in spare):
            spare.append(fact)
    for same_object in (True, False):
        for row in rows:
            match = None if row.confirmed else next(
                (s for s in spare if _same_object(s, row.fact) == same_object and _agree(row.fact, s)), None)
            if match:
                row.confirmed, row.note = True, "Both readings agree."
                spare.remove(match)
    for row in rows:  # one fact, not two, when a reading left a distinction open: the row still waits for a person
        match = None if row.confirmed else next((s for s in spare if _same_but_open(row.fact, s)), None)
        if match:
            row.note = "Both readings have the value; only one says what it stands for."
            spare.remove(match)
    return spare


def _same_but_open(a: Fact, b: Fact) -> bool:
    """The same value of the same object on the same page, where no answer contradicts another."""
    if (a.field.field_id, a.typed.period_end, a.citation.page) != (b.field.field_id, b.typed.period_end, b.citation.page) or not _same_value(a, b):
        return False
    words = [set(f.slug.split("-")) for f in (a, b)]
    return (_same_object(a, b) or words[0] <= words[1] or words[1] <= words[0]) and all(b.answers.get(k, v) == v for k, v in a.answers.items())


def _agree(a: Fact, b: Fact) -> bool:
    if (a.field.field_id, a.typed.period_end, a.answers) != (b.field.field_id, b.typed.period_end, b.answers) or not _same_value(a, b):
        return False
    return _same_object(a, b) or _same_place(a.citation, b.citation)  # equal values recur between objects: 25 % of two metrics


def _same_object(a: Fact, b: Fact) -> bool:
    """The same name, or one security: one reading names a bond by its ISIN, the other by its coupon and quotes the ISIN."""
    if a.slug == b.slug:
        return True
    one, other = ({*_ISIN.findall(f.object_name), *_ISIN.findall(f.citation.quote)} for f in (a, b))
    return len(one) == 1 and one == other


def _same_place(a: Citation, b: Citation) -> bool:
    """Both quotes were found and overlap in the document."""
    return a.grounded and b.grounded and a.doc_id == b.doc_id and a.char_start < b.char_end and b.char_start < a.char_end


def _same_value(a: Fact, b: Fact) -> bool:
    x, y = a.typed.value, b.typed.value
    if a.field.data_type not in NUMERIC or isinstance(x, str) or isinstance(y, str):
        return str(x).strip().casefold() == str(y).strip().casefold()
    if a.typed.canonical_value is not None or b.typed.canonical_value is not None:
        return _same_amount((a.typed.canonical_value, a.typed.canonical_unit), (b.typed.canonical_value, b.typed.canonical_unit))
    return _same_amount(_printed(a), _printed(b))


def _printed(fact: Fact) -> tuple[float, str | None]:
    """The printed number after its scale word and its unit; as printed when the scale word is unclear."""
    unit, raw = fact.printed.unit_text, fact.printed.raw_value_text
    return printed_amount(float(fact.typed.value), unit, raw) or (float(fact.typed.value), unit)


def _same_amount(a: tuple[float | None, str | None], b: tuple[float | None, str | None]) -> bool:
    return a[0] is not None and b[0] is not None and a[1] == b[1] and math.isclose(a[0], b[0], rel_tol=1e-6)


def _are_parts(row: _Row) -> bool:
    """The other values are the parts the row's own value is the sum of: a country's total beside its lines by category."""
    parts: list[Fact] = []
    for other, _ in row.others:
        if not any(_same_value(other, p) for p in parts):
            parts.append(other)
    numbers = [f.typed.canonical_value for f in (row.fact, *parts)]
    return len(parts) > 1 and all(n is not None and n > 0 for n in numbers) and math.isclose(numbers[0], sum(numbers[1:]), rel_tol=1e-6)


def _extracted(row: _Row, provenance: ProvenanceInfo) -> ExtractedField:
    fact, tv = row.fact, row.fact.typed
    conflict = bool(row.others) and not _are_parts(row)
    problems = [
        (ReasonCode.UNVERIFIED_LIST_ITEM, not row.confirmed, None),
        (ReasonCode.CONFLICT, conflict, None),
        (ReasonCode.NOT_GROUNDED, not fact.grounded, "The quote was not found or does not contain the value."),
        (ReasonCode.CITES_EXCLUDED_KEYWORD, contains_phrase(fact.citation.quote, fact.field.exclusion_keywords), None),
        (ReasonCode.CHECK_FAILED, bool(fact.unanswered), f"The report does not say: {', '.join(fact.unanswered)}."),
        (ReasonCode.CHECK_FAILED, row.fits_as is not None, f"The table adds up to its printed total only with {row.fits_as:,g} here." if row.fits_as is not None else None),
    ]
    reasons = list(dict.fromkeys(code for code, applies, _ in problems if applies))
    notes = [row.note, *(note for _, applies, note in problems if applies and note), *tv.notes]
    return ExtractedField(
        field_id=fact.field.field_id, field_name=fact.field.name, value=tv.value, raw_value_text=fact.printed.raw_value_text,
        citations=[fact.citation], confidence=1.0 if row.confirmed else 0.5, grounded=fact.grounded,
        alternatives=[Alternative(value=o.typed.value, raw_value_text=o.printed.raw_value_text, source=source, citations=[o.citation])
                      for o, source in row.others],
        verifier_notes=" ".join(notes), conflicting_sources=conflict,
        review_reasons=[*reasons, *(r for r in tv.reasons if r not in reasons)], provenance=provenance,
        value_state=tv.value_state, unit=tv.unit, canonical_value=tv.canonical_value, canonical_unit=tv.canonical_unit,
        scale_applied=tv.scale_applied, period_text=tv.period_text, period_start=tv.period_start, period_end=tv.period_end,
        basis=fact.basis, reported_precision=tv.reported_precision, fx_rate=tv.fx_rate, fx_rate_ref=tv.fx_rate_ref,
        qualifiers=[*tv.qualifiers, *(f"{k}={v}" for k, v in fact.answers.items()), *(["period_assumed"] if fact.year_missing else [])],
        object_type=fact.field.object_type, object_name=fact.object_name)


def not_found_row(spec: FieldDefinition, reason: str) -> ExtractedField:
    """The one row of a field without any fact; `reason` is its `not_found_reason`."""
    return ExtractedField(
        field_id=spec.field_id, field_name=spec.name, value=None, value_state=ValueState.NOT_FOUND, confidence=0.0,
        grounded=reason == "passages_silent", not_found_reason=reason, verifier_notes=_NOT_FOUND_NOTES[reason],
        review_reasons=[ReasonCode.EXTRACTION_FAILED] if reason == "extraction_failed" else [])


_NOT_FOUND_NOTES = {
    "no_passage": "No page or passage matching the object type's queries was found in the available documents.",
    "passages_silent": "No reading found a stated value.",
    "extraction_failed": "Part of the evidence got no answer from the model.",
}
