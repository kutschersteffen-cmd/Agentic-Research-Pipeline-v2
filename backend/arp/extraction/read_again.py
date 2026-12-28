"""The loop after two readings of an object type: whatever is still open is asked again on its own, on its page. A value only
one reading has is asked of the other, blind; a value the readings differ on, of both; a distinction left open, of whoever left
it open; a distinction they answer differently, of both; a row of a table that neither read although both read its neighbours
in that column, of both. The answers join the readings, which are then compared as before, so nothing counts because of the
loop alone."""

from __future__ import annotations

import asyncio
import functools
import itertools
import logging
import math
from collections.abc import Iterable
from dataclasses import dataclass, field

from pydantic import BaseModel, Field

from arp.checks.numeric import candidates
from arp.extraction.extractor_agent import format_evidence
from arp.extraction.fact_rows import Fact, Row
from arp.extraction.object_reading import Answers, FactDraft, ObjectDraft, ObjectQuestion, feature
from arp.extraction.object_rows import RowContext
from arp.extraction.page_evidence import image_option
from arp.extraction.page_layout import PageLayout, read_layout
from arp.extraction.page_rules import answers_said, row_named
from arp.job_runtime import run_trace
from arp.platform.llm.base import LLMClient, LLMUsage
from arp.schemas.common import DocumentChunk
from arp.schemas.datapoints import FieldDataType, FieldDefinition

logger = logging.getLogger(__name__)

ROUNDS = 2  # what the first round finds can leave a distinction open once more
MAX_POINTS = 30  # of one call; a page with more is asked in several
MAX_CONTEXT_PAGES = 3  # further pages whose words answer the distinctions asked for
AGAIN_SECONDS = 180


@dataclass(frozen=True)
class Point:
    """One open question about one object on one page."""

    spec: FieldDefinition = field(compare=False)  # it has no hash; its id stands for it
    field_id: str
    object_name: str
    year: int | None
    doc_id: str
    page: int
    printed: str | None = None  # the figure whose distinctions are asked for; None: the value itself is asked for
    keys: tuple[str, ...] = ()  # those distinctions
    unit: str | None = field(default=None, compare=False)  # of the other rows of the column, where the reply gives none


class Said(BaseModel):
    distinction: str = Field(description="Its name, as in the question.")
    answer: str = Field(description="One of the allowed answers, or `not said`.")
    because: str = Field(default="", description="The words of the evidence that say it, verbatim.")


class Reply(BaseModel):
    point: int = Field(description="The number of the question.")
    stated: bool = Field(default=False, description="Whether the pages state it.")
    value: str | float | bool | None = None
    unit: str | None = Field(default=None, description="As printed, with a scale word from a table header.")
    page: int | None = None
    quote: str = Field(default="", description="Verbatim substring of the evidence, at most 30 words.")
    distinctions: list[Said] = Field(default_factory=list, description="One entry for every distinction of the feature or the question.")


class ReadAgain(BaseModel):
    replies: list[Reply] = Field(default_factory=list)


class SecondReadAgain(ReadAgain):
    """The second reader's answers, under their own name as in `ObjectSecondReading`."""


_SYSTEM = """\
You answer single questions about figures on pages of a company's report. Rules:
- One reply per question, with its number; a second reply only when the page states two values that a distinction tells apart.
  stated is false when the pages do not state it; then leave the rest empty.
- A question for a feature: value is the number as printed, unit the unit as printed with a scale word from the table header
  ("$2.0 billion" -> value 2.0, unit "$ billion"). NEVER estimate, infer, convert or add up. When the named row or line is no
  object of the type described, stated is false.
- quote: an EXACT, VERBATIM substring of the evidence, at most 30 words, that contains the value as printed; page: the page
  number in the header of its block.
- distinctions: EVERY distinction the feature has, or the question names, gets an entry with one of its allowed answers. It can
  be said by the title of the table, the heading of the column, a footnote, or the text on method: look at all of them. because
  holds those words, verbatim. Only when none of them says it, the answer is "not said". Do not guess."""


def open_points(rows: list[Row], ctx: RowContext) -> dict[str, list[Point]]:
    """What to ask the reader of each reading, extractor and verifier."""
    points: dict[str, dict[Point, None]] = {"extractor": {}, "verifier": {}}  # dicts: each question once, in order
    for row in (r for r in rows if _can_agree(r.fact.field)):
        fact, other = row.fact, "verifier" if row.source == "extractor" else "extractor"
        if fact.citation.page is None and fact.draft.page is None:
            continue
        if row.others and not row.settled:
            for reader in points:
                points[reader][_for_value(fact)] = None
        elif not row.confirmed and row.twin is None:
            points[other][_for_value(fact)] = None
        twin = row.twin or (fact if row.confirmed else None)
        for reader, read, left_open in ((row.source, fact, row.left_open), (other, twin, twin.unanswered if twin else [])):
            if read and (keys := tuple(dict.fromkeys([*row.disputed, *left_open]))):
                points[reader][_for_answers(read, keys)] = None
    for point in _unread_rows(rows, ctx):
        for reader in points:
            points[reader][point] = None
    return {reader: list(asked) for reader, asked in points.items()}


def _can_agree(spec: FieldDefinition) -> bool:
    """Two readings never put a free text the same way, however often they are asked."""
    return spec.data_type != FieldDataType.STRING or bool(spec.allowed_values)


def _for_value(fact: Fact) -> Point:
    return Point(fact.field, fact.field.field_id, fact.object_name, fact.draft.year, fact.citation.doc_id, fact.citation.page or fact.draft.page)


def _for_answers(fact: Fact, keys: tuple[str, ...]) -> Point:
    return Point(fact.field, fact.field.field_id, fact.object_name, fact.draft.year, fact.citation.doc_id, fact.citation.page or fact.draft.page,
                 _figure(fact.draft), keys)


def _figure(draft: FactDraft) -> str:
    number = f"{draft.value:,.10g}" if type(draft.value) in (int, float) else str(draft.value)
    return f"{number} {draft.unit or ''}".strip()


def _unread_rows(rows: list[Row], ctx: RowContext) -> Iterable[Point]:
    """The named rows of a table column that nobody read, where at least two of its other rows were read for one feature."""
    @functools.cache
    def layout_of(doc_id: str, page: int) -> PageLayout | None:
        return read_layout(ctx.documents_by_id[doc_id].local_path, page)

    read: dict[tuple[str, int, str, int | None], list[Fact]] = {}
    for fact in (r.fact for r in rows):
        if fact.citation.page and type(fact.typed.value) in (int, float):
            read.setdefault((fact.citation.doc_id, fact.citation.page, fact.field.field_id, fact.draft.year), []).append(fact)
    for (doc_id, page, _, year), facts in read.items():
        if len(facts) < 2 or (layout := layout_of(doc_id, page)) is None:
            continue
        table = [row for row in layout.table() if any(row[1:])]
        for column in range(1, len(table[0]) if table else 0):
            cells = [(row[0], number) for row in table if (number := _number(row[column])) is not None]
            known = [f for f in facts if any(row_named(name, f.object_name) and _equal(n, f) for name, n in cells)]
            if len(known) >= 2:
                yield from (Point(known[0].field, known[0].field.field_id, name, year, doc_id, page, unit=known[0].draft.unit) for name, n in cells
                            if len(name) > 2 and not any(_equal(n, f) for f in facts))


def _number(cell: str) -> float | None:
    return next(iter(candidates(cell)), None) if cell else None


def _equal(number: float, fact: Fact) -> bool:
    return math.isclose(abs(number), abs(float(fact.typed.value)), rel_tol=1e-9)


async def ask(
    question: ObjectQuestion, points: list[Point], evidence: list[DocumentChunk], llm: LLMClient, answer: type[ReadAgain] = ReadAgain,
) -> tuple[list[tuple[Point, Reply]], list[LLMUsage]]:
    """The replies to the points, one call for each page. A call that fails leaves its points open."""
    def place(p: Point) -> tuple[str, int]:
        return p.doc_id, p.page

    by_page = [list(group) for _, group in itertools.groupby(sorted(points, key=place), key=place)]
    pages = [group[i:i + MAX_POINTS] for group in by_page for i in range(0, len(group), MAX_POINTS)]
    done = await asyncio.gather(*(_ask_page(question, batch, evidence, llm, answer) for batch in pages))
    replies = [(batch[r.point - 1], r) for batch, result in zip(pages, done, strict=True) if result
               for r in result[0].replies if r.stated and 1 <= r.point <= len(batch)]
    return replies, [result[1] for result in done if result]


async def _ask_page(
    question: ObjectQuestion, points: list[Point], evidence: list[DocumentChunk], llm: LLMClient, answer: type[ReadAgain],
) -> tuple[ReadAgain, LLMUsage] | None:
    shown = _pages_for(points, evidence)
    if not shown:
        return None
    t = question.object_type
    fields = list({p.field_id: p.spec for p in points}.values())
    prompt = "\n\n".join([
        f"Company: {question.company_name}", f"Object type: {t.name}\n{t.description}",
        "Features:\n" + "\n".join(feature(f) for f in fields),
        "Questions:\n" + "\n".join(f"{i}. {_asked(p)}" for i, p in enumerate(points, 1)),
        f"Evidence:\n{format_evidence(shown, header=('page', 'doc_type', 'section', 'unit_note'))}"])
    try:
        async with asyncio.timeout(AGAIN_SECONDS), run_trace.field_scope([f.field_id for f in fields], sent=shown):
            return await llm.complete_structured(system=_SYSTEM, prompt=prompt, output_model=answer, **image_option(shown))
    except Exception:  # noqa: BLE001 -- the points stay open and wait for a person
        logger.warning("asking again about page %s failed", points[0].page, exc_info=True)
        return None


def _asked(p: Point) -> str:
    year = f" for {p.year}" if p.year else ""
    if p.printed is None:
        return f'{p.field_id} of "{p.object_name}"{year}: which value does page {p.page} state?'
    return f'{p.field_id} of "{p.object_name}"{year}, the figure {p.printed} on page {p.page}: ' + "; ".join(
        f"{k} ({' or '.join(p.spec.distinguish[k])})" for k in p.keys) + "?"


def _pages_for(points: list[Point], evidence: list[DocumentChunk]) -> list[DocumentChunk]:
    """The page of the points, and the pages whose own words give an answer to the distinctions asked for."""
    own = [b for b in evidence if (b.doc_id, b.page) == (points[0].doc_id, points[0].page)]
    keys = {k for p in points for k in p.keys}
    say = {id(b): sum(bool(answers_said(k, b.text)) for k in keys) for b in evidence if b.page and b not in own}
    further = sorted((b for b in evidence if say.get(id(b))), key=lambda b: -say[id(b)])[:MAX_CONTEXT_PAGES] if own else []
    return [*own, *further]


def with_replies(objects: list[ObjectDraft], replies: list[tuple[Point, Reply]]) -> list[ObjectDraft]:
    """One reader's objects with its own later answers: a value is added, or replaces what it read for the same question;
    a distinction is filled in, now with the words that say so."""
    objects = [o.model_copy(deep=True) for o in objects]
    values: dict[Point, list[Reply]] = {}
    for point, reply in replies:
        if point.printed is not None:
            _fill_answers(objects, point, reply)
        elif reply.value not in (None, ""):
            values.setdefault(point, []).append(reply)
    for point, given in values.items():
        _put_values(objects, point, given)
    return objects


def _put_values(objects: list[ObjectDraft], point: Point, replies: list[Reply]) -> None:
    facts = [FactDraft(field_id=point.field_id, value=r.value, unit=r.unit or point.unit, year=point.year, page=r.page or point.page, quote=r.quote,
                       answers=Answers(**_said(point, r)), because=_reasons(r)) for r in replies]
    home = next((o for o in objects if o.name == point.object_name), None)
    if home is None:
        objects.append(home := ObjectDraft(name=point.object_name))
    before = [f for f in home.facts if (f.field_id, f.year, f.page) == (point.field_id, point.year, point.page)]
    if before and {_digits(f) for f in facts} <= {_digits(f) for f in before}:
        return  # it says the same again: what it read first, with the whole table before it, stays
    home.facts = [f for f in home.facts if f not in before] + facts


def _digits(fact: FactDraft) -> object:
    return next(iter(candidates(str(fact.value))), fact.value)


def _fill_answers(objects: list[ObjectDraft], point: Point, reply: Reply) -> None:
    said = _said(point, reply)
    for fact in (f for o in objects if o.name == point.object_name for f in o.facts):
        if (fact.field_id, fact.year, _figure(fact)) == (point.field_id, point.year, point.printed):
            before = fact.answers.model_dump() if fact.answers else {}
            fact.answers = Answers(**{**before, **{k: said[k] for k in point.keys if k in said}})
            fact.because = {**fact.because, **_reasons(reply)}


def _reasons(reply: Reply) -> dict[str, str]:
    return {s.distinction: s.because for s in reply.distinctions}


def _said(point: Point, reply: Reply) -> dict[str, str]:
    """The allowed answers the reply gives together with the words that say so."""
    allowed = point.spec.distinguish
    return {s.distinction: s.answer for s in reply.distinctions if s.because.strip() and s.answer in allowed.get(s.distinction, ())}
