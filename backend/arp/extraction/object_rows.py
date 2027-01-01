"""The rows two readings of an object type become (spec page-reading-fact-vocabulary, slice 4): one row per fact, checked
against its quote and against the other reading. No model call and no store."""

from __future__ import annotations

import functools
import hashlib
import math
import re
import unicodedata
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace
from itertools import accumulate
from pathlib import Path

from arp.checks.numeric import candidates, numbers_in, spelled_out
from arp.extraction.fact_rows import Fact, Row, same_value
from arp.extraction.object_reading import FactDraft, ObjectDraft
from arp.extraction.page_evidence import page_text
from arp.extraction.page_layout import PageLayout, read_layout
from arp.extraction.page_rules import contradictions, names_field, notes_as_texts, page_answers, row_prints, shown
from arp.extraction.special_cases import KINDS, UNKNOWN, special_cases
from arp.extraction.table_sums import misread_rows, printed_numbers
from arp.grounding import ground_citations
from arp.normalise.currency import printed_currency, unit_of_same_label
from arp.normalise.locale import citation_decimal
from arp.normalise.units import lookup_unit
from arp.normalise.value import NUMERIC, TypedValue, typed_value
from arp.retrieval.evidence import contains_phrase
from arp.schemas.common import Citation, DocumentChunk, ProvenanceInfo, SourceDocument, TableRef
from arp.schemas.datapoints import (
    Alternative,
    ExtractedField,
    FieldDataType,
    FieldDefinition,
    PeriodValue,
    SpecialCase,
    ValueState,
)
from arp.schemas.object_types import DISTINGUISH, OPTIONAL, ObjectType
from arp.schemas.review import ReasonCode

MAX_SLUG = 60
MIN_ROW_WORDS, ROW_WORDS_SHARE = 5, 0.9  # a table row found on its page word by word (`_by_words`)
_WORD = re.compile(r"\w[\w.,%/-]*\w|\w")
_NUMBER_TEXT = re.compile(r"[-+(]?\d[\d.,\s'’]*\)?")
_ISIN = re.compile(r"\b[A-Z]{2}[A-Z0-9]{9}\d\b")
_TOTAL = re.compile(r"\b(?:(?:sub|sous)-?)?total\b|\b(?:zwischen)?summe\b|\b(?:ins)?gesamt\b", re.IGNORECASE)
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
    one_reader: bool = False  # no second model reads: a row that passes every check of the code needs no person


def slug_of(name: str, same_as: str | None, known: list[str]) -> str:
    if same_as in known:
        return same_as
    name = name.replace("’", "'")  # one report prints both
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name).strip("-")
    if slug and len(slug) <= MAX_SLUG:
        return slug
    tail = "-" + hashlib.sha256(name.encode()).hexdigest()[:8]
    return slug[:MAX_SLUG - len(tail)] + tail


def rows_of(first: list[ObjectDraft], second: list[ObjectDraft], ctx: RowContext, provenance: Callable[[FieldDefinition], ProvenanceInfo]) -> list[ExtractedField]:
    return [_extracted(row, special_cases(row, ctx.fields.values()), provenance(row.fact.field), ctx.one_reader) for row in compared(first, second, ctx)]


def compared(first: list[ObjectDraft], second: list[ObjectDraft], ctx: RowContext) -> list[Row]:
    """One row per fact of the first reading, then one per fact that only the second reading has."""
    mine, others = _facts(first, ctx), _facts(second, ctx)
    mine, others = _tables_apart(mine, others), _tables_apart(others, mine)
    rows = _merged(mine, "Read once; the code checked it." if ctx.one_reader else "Only the first reading found this.", "extractor")
    if ctx.one_reader:
        rows += [line for row in rows for line in _other_lines(row)]
    spare = _confirm(rows, others, ctx)
    by_key = {r.fact.row_key: r for r in rows}
    only_second = []
    for fact in spare:
        if row := by_key.get(fact.row_key):
            row.others.append((fact, "verifier"))
            row.note = "The readings differ."
        else:
            only_second.append(fact)
    rows += _merged(only_second, "Only the second reading found this.", "verifier")
    rows = _printed_once(rows)
    _check_sums(rows, ctx.evidence)
    _check_shares(rows)
    _mark_totals(rows)
    _check_pages(rows, ctx.documents_by_id, ctx.evidence)
    return rows


def _printed_once(rows: list[Row]) -> list[Row]:
    """A reading can list one printed number of an object twice, once without saying what it stands for: the row that says most
    stays. Another name is another object, also when it only adds a word: the subsidiary's line can be named like the parent's."""
    kept: list[Row] = []
    for row in sorted(rows, key=lambda r: (not r.confirmed, len(r.fact.unanswered))):
        if not any(row.fact.slug == k.fact.slug and _same_place(row.fact.citation, k.fact.citation) and _same_but_open(row.fact, k.fact) for k in kept):
            kept.append(row)
    return [r for r in rows if any(r is k for k in kept)]


def _check_sums(rows: list[Row], evidence: list[DocumentChunk]) -> None:
    """Sets `fits_as` on the rows whose table adds up to its printed total only with another reading of their number."""
    pages = {b.chunk_id: b for b in evidence if b.page}
    tables: dict[tuple, dict[str, Row]] = {}
    for row in rows:
        f = row.fact
        if f.grounded and f.citation.passage_id in pages and type(f.typed.value) in (int, float):
            tables.setdefault((f.citation.passage_id, f.field.field_id, f.typed.period_end, tuple(f.answers.items())), {}).setdefault(f.slug, row)
    for (page, *_), table in tables.items():
        found = list(table.values())
        for i, value in misread_rows([abs(float(r.fact.typed.value)) for r in found], printed_numbers(pages[page].text)).items():
            found[i].fits_as = value


def _check_shares(rows: list[Row]) -> None:
    """Shares of one whole cannot exceed it: then some are shares of a part, such as of the wind projects only."""
    wholes: dict[tuple, list[Row]] = {}
    for row in rows:
        f = row.fact
        if f.field.unit == "%" and f.answers.get("level") == "portfolio" and type(f.typed.value) in (int, float):
            wholes.setdefault((f.field.field_id, f.typed.period_end), []).append(row)
    for shares in wholes.values():
        total = sum(float(r.fact.typed.value) for r in shares)
        if total > 100 + 0.5 * len(shares):  # rounding
            for row in shares:
                row.shares_total = total


def _mark_totals(rows: list[Row]) -> None:
    """A total beside its parts would count them twice: a row named so, or one that is the sum of the rows right before or after it."""
    printed = Counter((_page_of(r.fact), r.fact.field.field_id, r.fact.typed.period_end) for r in rows)
    tables: dict[tuple, list[Row]] = {}
    for row in rows:
        f = row.fact
        row.is_total = f.field.unit != "%" and printed[_page_of(f), f.field.field_id, f.typed.period_end] > 1 and bool(_TOTAL.search(f.object_name))
        if f.field.unit != "%" and type(f.typed.value) in (int, float) and f.typed.value:  # shares have `_check_shares`
            apart = tuple((k, v) for k, v in f.answers.items() if k not in ("level", "timing"))  # a total and its parts can differ in these
            tables.setdefault((_page_of(f), f.field.field_id, f.typed.period_end, apart), []).append(row)
    for table in tables.values():
        for in_order in (table, table[::-1]):
            parts: list[float] = []  # the nearest first
            for row in in_order:
                value = float(row.fact.typed.value)
                row.is_total |= any(n > 1 and math.isclose(value, total, rel_tol=1e-9) for n, total in enumerate(accumulate(parts), 1))
                if not row.is_total:
                    parts.insert(0, value)


def _check_pages(rows: list[Row], documents_by_id: dict[str, SourceDocument], evidence: list[DocumentChunk]) -> None:
    """Reads the layout of each value's page for its footnotes and, where the readings differ, for the table's own answer."""
    @functools.cache
    def layout_of(doc_id: str, page: int | None) -> PageLayout | None:
        doc = documents_by_id[doc_id]
        return read_layout(doc.local_path, page, page_text(doc, page)) if page else None

    def printed(name: str, fact: Fact) -> bool:
        layout = layout_of(fact.citation.doc_id, fact.citation.page)
        return layout is not None and row_prints(layout, name, float(fact.typed.value))

    for row in rows:
        fact, others = row.fact, [other for other, _ in row.others]
        if not fact.grounded or not all(type(f.typed.value) in (int, float) for f in (fact, *others)):
            continue
        if layout := layout_of(fact.citation.doc_id, fact.citation.page):
            row.footnotes = layout.notes_of(float(fact.typed.value))
            labels = layout.labels_of(float(fact.typed.value))
            row.label = labels[0] if labels and all(names_field(label, fact.field.name) for label in labels) else None
            row.beside = " / ".join(dict.fromkeys(labels)) if all(labels) and not row.label else None
            row.heading = None if row.label else " / ".join(dict.fromkeys(layout.table_headings_of(float(fact.typed.value)))) or None
            row.line, row.cells = _line_of(fact.citation, documents_by_id), layout.cells_with(float(fact.typed.value))
            headings = [("The heading of the column", text) for text in layout.headings_of(float(fact.typed.value))]
            if row.twin and not row.confirmed and not row.disputed:
                _let_the_page_answer(row, layout, evidence)
            beside = [*notes_as_texts(row.footnotes), *headings]
            row.contradicted = {k: said[0] for k, v in sorted(fact.answers.items()) if (said := contradictions(beside, {k: v}))}
            row.elsewhere = contradictions(notes_as_texts([n for n in layout.notes.values() if n not in row.footnotes]), fact.answers)
        # every other reading is looked up on its own page and on this one: one name can stand in several tables
        row.settled = bool(others) and printed(fact.object_name, fact) and not any(
            f.citation.page is None or printed(fact.object_name, f) or row_prints(layout, fact.object_name, float(f.typed.value)) for f in others)


def _line_of(citation: Citation, documents_by_id: dict[str, SourceDocument]) -> str | None:
    """The line of the document's text the value stands in, where it has more than one number."""
    if citation.char_start is None or citation.char_end is None:
        return None
    text = documents_by_id[citation.doc_id].full_text
    end = text.find("\n", citation.char_end)
    line = text[text.rfind("\n", 0, citation.char_start) + 1:end if end >= 0 else len(text)].strip()
    return line if len(numbers_in(line)) > 1 else None


def _let_the_page_answer(row: Row, layout: PageLayout, evidence: list[DocumentChunk]) -> None:
    """A distinction only one reading answers counts when the page's own words, or the words that reading rests on, give the
    same answer and no other."""
    open_in_one = {k: v for k, v in row.fact.answers.items() if k not in row.twin.answers or k not in row.answers_read}
    page = " ".join(w.text for w in layout.words)
    because = {**row.fact.draft.because, **row.twin.draft.because}
    if not row.fact.year_missing and all({v} in (page_answers(k, page), page_answers(k, _found(because.get(k, ""), evidence))) for k, v in open_in_one.items()):
        row.confirmed, row.note = True, "Both readings have the value; what it stands for is from one of them and the words of the page."


def _found(quote: str, evidence: list[DocumentChunk]) -> str:
    """The quote when the evidence prints it, whatever the line breaks; else nothing."""
    words = "".join(quote.split())
    return quote if words and any(words in "".join(b.text.split()) for b in evidence) else ""


def _facts(objects: list[ObjectDraft], ctx: RowContext) -> list[Fact]:
    return [_fact(o, f, ctx) for o in objects for f in o.facts if f.field_id in ctx.fields and f.value not in (None, "")]


def _fact(obj: ObjectDraft, draft: FactDraft, ctx: RowContext) -> Fact:
    spec = ctx.fields[draft.field_id]
    citation = _located(draft, obj.name, ctx)
    year = draft.year if ctx.object_type.dated and draft.year and 1900 <= draft.year <= 2100 else None
    borrowed = _unit_from_elsewhere(spec, draft, citation, ctx)
    printed = PeriodValue(
        value=_as_type(draft.value, spec), raw_value_text=draft.value if isinstance(draft.value, str) else None,
        unit_text=borrowed[0] if borrowed else draft.unit,
        period_text=str(year) if year else None, planned_period_end=ctx.latest_period, citations=[citation])
    typed = typed_value(spec, printed, fiscal_year_end=ctx.fiscal_year_end, planned={ctx.latest_period} - {None},
                        decimal=citation_decimal([citation], ctx.documents_by_id),
                        currency=printed_currency(printed, ctx.documents_by_id, {b.chunk_id: b for b in ctx.evidence}))
    if spec.data_type == FieldDataType.CURRENCY_AMOUNT and typed.canonical_value is not None and not _is_money(typed.canonical_unit):
        typed = replace(typed, canonical_value=None, canonical_unit=None, reasons=[*typed.reasons, ReasonCode.CHECK_FAILED],
                        notes=[*typed.notes, "No currency was read."])  # 52 without "USD m" would count as 52
    if borrowed:  # a person confirms it: another page says what this one leaves open
        typed = replace(typed, reasons=list(dict.fromkeys([*typed.reasons, ReasonCode.CHECK_FAILED])), notes=[*typed.notes, f"The page prints no currency; {borrowed[0]} stands at \"{borrowed[1]}\" elsewhere in the report."])
    given = draft.answers.model_dump() if draft.answers else {}
    return Fact(
        field=spec, object_name=obj.name, slug=slug_of(obj.name, obj.same_as, ctx.known),
        answers={k: given[k] for k in DISTINGUISH if given.get(k) in spec.distinguish.get(k, ())},
        typed=typed, printed=printed, citation=citation,
        grounded=citation.grounded and any(_quote_has_value(spec, typed, text) for text in (draft.quote, citation.span_text or "")),
        year_missing=ctx.object_type.dated and year is None, draft=draft)


def _unit_from_elsewhere(spec: FieldDefinition, draft: FactDraft, citation: Citation, ctx: RowContext) -> tuple[str, str] | None:
    """(unit, label) for an amount read without a unit, as another page of the report prints it at the same label."""
    if draft.unit or isinstance(draft.value, str) or spec.data_type != FieldDataType.CURRENCY_AMOUNT or not (citation.grounded and citation.page):
        return None
    doc = ctx.documents_by_id[citation.doc_id]
    return unit_of_same_label(doc.full_text, page_text(doc, citation.page))


def _is_money(unit: str | None) -> bool:
    info = lookup_unit(unit) if unit else None
    return info is not None and info.dimension == "currency"


def _as_type(value: str | float | bool, spec: FieldDefinition) -> str | float | bool:
    if spec.data_type == FieldDataType.BOOLEAN and isinstance(value, str):
        return _YES_NO.get(value.strip().lower(), value)
    return value


def _located(draft: FactDraft, name: str, ctx: RowContext) -> Citation:
    """The quote's place: looked for in the blocks with the stated page number first, then in all others."""
    blocks = sorted(ctx.evidence, key=lambda b: draft.page is None or b.page != draft.page)  # stable: prompt order otherwise
    cite = None
    for block in blocks:
        cite = Citation(doc_id=block.doc_id, doc_type=block.doc_type, quote=draft.quote, passage_id=block.chunk_id,
                        location=f"p. {draft.page}" if draft.page else None)
        (found,) = ground_citations([cite], ctx.documents_by_id, ctx.fuzzy_threshold, passages={block.chunk_id: block})
        if found.grounded:
            return found
    for block in (b for b in blocks if b.page and b.page == draft.page):
        doc = ctx.documents_by_id[block.doc_id]
        if found := _by_words(cite, draft, block, doc) or _by_row(cite, draft, name, block, doc):
            return found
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
    if number := _numbers(draft):
        pointer = next((w for w in quoted if any(math.isclose(abs(v), abs(n), rel_tol=1e-9) for v in number for n in candidates(w))), None)
    else:
        pointer = max(quoted, key=len, default=None)
    places = on_page.get(pointer.casefold(), []) if pointer else []
    enough = share >= ROW_WORDS_SHARE if len(words) >= MIN_ROW_WORDS else number and share == 1 and len(places) == 1
    return _cited_at(cite, places[0], block, doc, share) if places and enough else None


def _by_row(cite: Citation, draft: FactDraft, name: str, block: DocumentChunk, doc: SourceDocument) -> Citation | None:
    """A quote put together from a table's image: the table on the named page prints the value in the row of the object's name."""
    if not (number := _numbers(draft)):
        return None
    value = number[0]
    at = next((m for m in _WORD.finditer(block.text) if any(math.isclose(abs(value), abs(n), rel_tol=1e-9) for n in candidates(m[0]))), None)
    layout = read_layout(doc.local_path, block.page, page_text(doc, block.page)) if at and block.page else None
    return _cited_at(cite, at, block, doc, 1.0) if layout and row_prints(layout, name, value) else None


def _numbers(draft: FactDraft) -> list[float]:
    """The one number the reading gave, also when it wrote it as text ("12.5"); empty for words, yes or no."""
    if isinstance(draft.value, str):
        found = candidates(draft.value) if _NUMBER_TEXT.fullmatch(draft.value.strip()) else []
        return found if len(found) == 1 else []
    return [] if isinstance(draft.value, bool) else [float(draft.value)]


def _cited_at(cite: Citation, at: re.Match, block: DocumentChunk, doc: SourceDocument, share: float) -> Citation:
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
    return isinstance(v, (int, float)) and any(math.isclose(abs(v), abs(n), rel_tol=1e-9) for n in (*candidates(quote), *spelled_out(quote)))


def _tables_apart(facts: list[Fact], others: list[Fact]) -> list[Fact]:
    """Two tables with rows of the same names, such as the parent's and the subsidiary's or one table per bond: a value that both
    readings have beside another one from an earlier page is a fact of its own. It takes the other reading's name where that
    tells the tables apart, else its page."""
    # shortcut: the page keeps the two apart, not the table's title; next year's report can print it on another page
    lines: dict[tuple, list[Fact]] = {}  # the same line of every table
    for f in sorted((f for f in (*facts, *others) if _page_of(f)), key=_page_of):
        lines.setdefault((f.field.field_id, f.typed.period_end, f.slug), []).append(f)

    def apart(f: Fact) -> Fact:
        page = _page_of(f)
        same_line = lines[f.field.field_id, f.typed.period_end, f.slug] if page else []
        earlier = [h for h in same_line if _page_of(h) < page and not same_value(f, h) and _compatible(h, f)]
        twins = [o for o in others if _page_of(o) == page and _same_but_open(f, o)] if earlier else []
        if named := next((o for o in twins if o.slug != f.slug), None):
            return replace(f, slug=named.slug, object_name=named.object_name, also_on_page=_page_of(earlier[0]))
        if twins and any(h.row_key == f.row_key for h in earlier):
            return replace(f, slug=f"{f.slug}-p{page}", object_name=f"{f.object_name} (page {page})", also_on_page=_page_of(earlier[0]))
        return f

    return [apart(f) for f in facts]


def _page_of(fact: Fact) -> int | None:
    """The page the quote was found on; the one the reading named when the quote alone does not say where, such as "5%"."""
    return fact.citation.page or fact.draft.page


def _merged(facts: list[Fact], note: str, source: str) -> list[Row]:
    """Facts of one reading: the first of a field, period and basis is the row, another value is kept beside it."""
    rows: dict[tuple, Row] = {}
    for fact in facts:
        row = rows.setdefault(fact.row_key, Row(fact, note, source))
        if not any(same_value(fact, seen) for seen in (row.fact, *(o for o, _ in row.others))):
            row.others.append((fact, source))
    return list(rows.values())


def _other_lines(row: Row) -> list[Row]:
    """The other numbers that other lines print under this name, such as one region per bond: each a row of its own. All of them keep the
    others beside them, so a person says what each stands for. An amount printed in two currencies stays one row."""
    lines = [o for o, _ in row.others if o.draft.quote != row.fact.draft.quote and o.typed.canonical_unit == row.fact.typed.canonical_unit]
    if row.fact.field.data_type not in NUMERIC or not row.in_conflict:
        return []
    values = [row.fact, *(o for o, _ in row.others)]
    # two hyphens: no name makes them, so the second "Group" is never the row of an object named "Group 2"
    return [Row(replace(line, slug=f"{line.slug}--{n}"), row.note, row.source, others=[(v, row.source) for v in values if v is not line])
            for n, line in enumerate(lines, 2)]


def _confirm(rows: list[Row], second: list[Fact], ctx: RowContext) -> list[Fact]:
    """Marks each row the second reading also has; returns the second facts left over. A fact confirms one row at most,
    the row of its own object before any other."""
    spare: list[Fact] = []
    for fact in second:  # the same value twice in one reading is one fact
        if not any(fact.row_key == s.row_key and same_value(fact, s) for s in spare):
            spare.append(fact)
    for same_object in (True, False):
        for row in rows:
            match = None if row.confirmed else next(
                (s for s in spare if _same_object(s, row.fact) == same_object and _agree(row.fact, s)), None)
            if match:
                row.confirmed, row.note = True, "Both readings agree."
                spare.remove(match)
    taken = {row.fact.row_key for row in rows}  # there the second reading's value is a conflict with another row
    for same in (_same_but_open, _same_figure):  # one fact, not two, when only what it stands for is open or disputed
        for row in rows:
            match = None if row.confirmed or row.twin else next(
                (s for s in spare if same(row.fact, s) and (same is _same_but_open or s.row_key not in taken)), None)
            if match:
                _join(row, match, ctx)
                spare.remove(match)
    return spare


def _join(row: Row, twin: Fact, ctx: RowContext) -> None:
    """One fact from two readings of one value: its year, its answers and its place on the page from whichever has them. It is confirmed when only the
    year was missing and the page prints that year. A distinction the two answer differently has no answer."""
    fact, dated = row.fact, twin if row.fact.year_missing else row.fact
    found = twin if twin.grounded and not fact.grounded else fact  # the reading whose quote is on the page
    page = next((b.text for b in ctx.evidence if b.doc_id == fact.citation.doc_id and b.page == fact.citation.page), "")
    row.confirmed = fact.answers == twin.answers and str(dated.draft.year) in page
    row.note = "Both readings agree." if row.confirmed else "Both readings have the value; only one says what it stands for."
    row.twin = twin
    row.answers_read = frozenset(fact.answers)
    row.disputed = {k: (v, twin.answers[k]) for k, v in fact.answers.items() if twin.answers.get(k, v) != v}
    if row.disputed:
        row.note = f"Both readings have the value, but not what it stands for: {'; '.join(_dispute(k, fact, twin) for k in row.disputed)}."
    answers = {k: v for k in DISTINGUISH if k not in row.disputed and (v := fact.answers.get(k) or twin.answers.get(k))}
    row.fact = replace(fact, answers=answers, typed=dated.typed, printed=dated.printed, year_missing=dated.year_missing,
                       citation=found.citation, grounded=found.grounded)


def _dispute(key: str, fact: Fact, twin: Fact) -> str:
    return f"{key} is " + " or ".join(
        f.answers[key] + (f' ("{" ".join(because.split())}")' if (because := f.draft.because.get(key)) else "") for f in (fact, twin))


def _same_but_open(a: Fact, b: Fact) -> bool:
    """The same figure, where no answer contradicts another."""
    return _same_figure(a, b) and _compatible(a, b)


def _compatible(a: Fact, b: Fact) -> bool:
    return all(b.answers.get(k, v) == v for k, v in a.answers.items())


def _same_figure(a: Fact, b: Fact) -> bool:
    """The same value of the same object on the same page, where at most one has no year."""
    same_year = a.typed.period_end == b.typed.period_end or a.year_missing != b.year_missing
    if (a.field.field_id, _page_of(a)) != (b.field.field_id, _page_of(b)) or not same_year or not same_value(a, b):
        return False
    words = [set(f.slug.split("-")) for f in (a, b)]
    return _same_object(a, b) or words[0] <= words[1] or words[1] <= words[0]


def _agree(a: Fact, b: Fact) -> bool:
    if (a.field.field_id, a.typed.period_end, a.answers) != (b.field.field_id, b.typed.period_end, b.answers) or not same_value(a, b):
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




def _extracted(row: Row, cases: list[SpecialCase], provenance: ProvenanceInfo, one_reader: bool) -> ExtractedField:
    fact, tv = row.fact, row.fact.typed
    backed = row.confirmed or row.settled or one_reader
    citation = fact.citation
    if (row.label or row.heading) and citation.table_ref is None:  # the quoted line can hold the number without its label
        citation = citation.model_copy(update={"table_ref": TableRef(table_id=f"page {citation.page}", row_label=row.label, col_label=row.heading)})
    needed = [k for k in fact.unanswered if k not in row.disputed and (k not in OPTIONAL or not row.confirmed)]  # both say that the report does not say it
    problems = [
        (ReasonCode.UNVERIFIED_LIST_ITEM, not backed, None),
        (ReasonCode.CONFLICT, row.in_conflict, None),
        (ReasonCode.NOT_GROUNDED, not fact.grounded, "The quote was not found or does not contain the value."),
        (ReasonCode.CITES_EXCLUDED_KEYWORD, contains_phrase(fact.citation.quote, fact.field.exclusion_keywords), None),
        (ReasonCode.CHECK_FAILED, bool(needed), f"The report does not say: {', '.join(needed)}."),
        (ReasonCode.CHECK_FAILED, row.shares_total is not None, f"The shares of the portfolio add up to {row.shares_total or 0:g} %."),
        (ReasonCode.CHECK_FAILED, row.is_total, "This is a total of other rows: counted with them, it would count twice."),
        *((KINDS[c.kind].reason, c.needs_person, f"Special case, {KINDS[c.kind].name}: {c.detail}" if c.kind != UNKNOWN else None) for c in cases),
    ]
    reasons = list(dict.fromkeys(code for code, applies, _ in problems if applies))
    settled = ["The table on the page has this value in the row of this name, and none of the others."] if row.settled else []
    notes = [row.note, *settled, *(note for _, applies, note in problems if applies and note), *map(shown, row.footnotes),
             *(f"Not marked at this number: {problem}" for problem in row.elsewhere), *(n for n in tv.notes if not any(c.needs_person and n in c.detail for c in cases))]
    return ExtractedField(
        field_id=fact.field.field_id, field_name=fact.field.name, value=tv.value, raw_value_text=fact.printed.raw_value_text,
        citations=[citation], confidence=1.0 if backed else 0.5, grounded=fact.grounded,
        alternatives=[Alternative(value=o.typed.value, raw_value_text=o.printed.raw_value_text, source=source, citations=[o.citation])
                      for o, source in row.others],
        verifier_notes=" ".join(notes), conflicting_sources=row.in_conflict, special_cases=cases,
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
