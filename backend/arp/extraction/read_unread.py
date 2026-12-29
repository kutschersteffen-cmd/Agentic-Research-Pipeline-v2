"""The check for completeness after the loop: every figure the pages print with the unit of a feature, and no reading has, is
put to both readers. They say what it is or that it is no value of the object type. What they add joins their readings and is
compared like everything else; what stays unread is written down with their answer, so no figure is passed over in silence."""

from __future__ import annotations

import asyncio
import itertools
import logging
import math
from dataclasses import dataclass, field

from pydantic import BaseModel, Field

from arp.extraction.extractor_agent import format_evidence
from arp.extraction.fact_rows import Row
from arp.extraction.object_reading import Answers, FactDraft, ObjectDraft, ObjectQuestion, feature
from arp.extraction.object_rows import RowContext
from arp.extraction.page_evidence import image_option
from arp.extraction.page_layout import read_layout
from arp.extraction.read_again import AGAIN_SECONDS, Said
from arp.extraction.unread_figures import MONEY, figures_with_units
from arp.job_runtime import run_trace
from arp.normalise.units import lookup_unit
from arp.platform.llm.base import LLMClient, LLMUsage
from arp.schemas.common import DocumentChunk
from arp.schemas.datapoints import FieldDataType, FieldDefinition

logger = logging.getLogger(__name__)

MAX_PAGES = 4  # of one call
MAX_FIGURES = 60


@dataclass(frozen=True)
class Unread:
    """One printed figure without a reading."""

    doc_id: str
    page: int
    figure: str
    label: str
    features: tuple[FieldDefinition, ...] = field(compare=False)  # those with its unit


class FigureReply(BaseModel):
    figure: int = Field(description="The number of the question.")
    feature: str | None = Field(default=None, description="The feature the figure is a value of; null when it is a value of none.")
    otherwise: str = Field(default="", description="When it is a value of none: what the figure is, in a few words.")
    object_name: str = Field(default="", description="The object the value belongs to, as printed.")
    value: float | None = Field(default=None, description="The number as printed.")
    unit: str | None = Field(default=None, description="As printed, with a scale word from a table header.")
    year: int | None = None
    quote: str = Field(default="", description="Verbatim substring of the evidence that contains the value, at most 30 words.")
    distinctions: list[Said] = Field(default_factory=list, description="One entry for every distinction of the feature.")


class ReadUnread(BaseModel):
    replies: list[FigureReply] = Field(default_factory=list)


class SecondReadUnread(ReadUnread):
    """The second reader's answers, under their own name as in `ObjectSecondReading`."""


_SYSTEM = """\
A first reading of these report pages passed over the figures listed. Say of each what it is. Rules:
- One reply per question, with its number.
- feature: the feature the figure is a value of, exactly as its description defines it, for an object of the type described. Most
  figures passed over are none: an intensity, a consumption, a baseline, a target, a value of the whole company, a part or a
  sum the description leaves out. Then feature is null and otherwise says in a few words what the figure is.
- For a value: the number as printed, the unit as printed with a scale word from the table header, the object it belongs to and
  its year where the page says it. NEVER estimate, infer, convert or add up.
- quote: an EXACT, VERBATIM substring of the evidence, at most 30 words, that contains the value as printed.
- distinctions: EVERY distinction of the feature gets an entry with one of its allowed answers and the words that say it,
  verbatim. Only when nothing on the pages says it, the answer is "not said". Do not guess."""


def unread_figures(rows: list[Row], ctx: RowContext) -> list[Unread]:
    """Blocking: reads the layout of every page the readers saw. Reports are full of money that is no value of the object type, so
    an amount counts as passed over only on a page where a reader found another value of its feature."""
    facts = [fact for row in rows for fact in (row.fact, row.twin) if fact]
    read = [abs(float(f.typed.value)) for f in facts if type(f.typed.value) in (int, float)]
    places = {(f.field.field_id, f.citation.doc_id, f.draft.page) for f in facts}
    features = [(f, dimension) for f in ctx.fields.values() if (dimension := _dimension(f))]
    found: dict[Unread, None] = {}
    for doc_id, page in sorted({(b.doc_id, b.page) for b in ctx.evidence if b.page}) if features else []:
        here = [(f, d) for f, d in features if d != MONEY or (f.field_id, doc_id, page) in places]
        layout = read_layout(ctx.documents_by_id[doc_id].local_path, page) if here else None
        for figure in figures_with_units(layout) if layout else []:
            of = tuple(f for f, dimension in here if figure.can_be(dimension))
            if of and not any(math.isclose(abs(n), r, rel_tol=1e-9) for n in figure.values for r in read):
                found[Unread(doc_id, page, figure.text, figure.label, of)] = None
    return list(found)


def _dimension(field: FieldDefinition) -> str | None:
    if field.data_type == FieldDataType.CURRENCY_AMOUNT:
        return MONEY
    unit = lookup_unit(field.unit) if field.unit else None
    return unit.dimension if unit else None


async def ask_unread(
    question: ObjectQuestion, figures: list[Unread], evidence: list[DocumentChunk], llm: LLMClient, answer: type[ReadUnread] = ReadUnread,
) -> tuple[list[tuple[Unread, FigureReply]], list[LLMUsage]]:
    """What a reader says about the figures, a few pages at a time. A call that fails leaves its figures without an answer."""
    batches = [batch for _, own in itertools.groupby(figures, key=lambda f: f.doc_id) for batch in _batches(list(own))]
    done = await asyncio.gather(*(_ask(question, batch, evidence, llm, answer) for batch in batches))
    replies = [(batch[r.figure - 1], r) for batch, result in zip(batches, done, strict=True) if result
               for r in result[0].replies if 1 <= r.figure <= len(batch)]
    return replies, [result[1] for result in done if result]


def _batches(figures: list[Unread]) -> list[list[Unread]]:
    batches: list[list[Unread]] = []
    for _, group in itertools.groupby(figures, key=lambda f: f.page):
        own = list(group)[:MAX_FIGURES]
        last = batches[-1] if batches else []
        if last and len({f.page for f in last}) < MAX_PAGES and len(last) + len(own) <= MAX_FIGURES:
            last += own
        else:
            batches.append(own)
    return batches


async def _ask(
    question: ObjectQuestion, figures: list[Unread], evidence: list[DocumentChunk], llm: LLMClient, answer: type[ReadUnread],
) -> tuple[ReadUnread, LLMUsage] | None:
    places = {(f.doc_id, f.page) for f in figures}
    shown = [b for b in evidence if (b.doc_id, b.page) in places]
    t = question.object_type
    asked = "\n".join(f'{i}. Page {f.page} prints {f.figure}{f" beside {f.label!r}" if f.label else ""}: a value of '
                      f'{" or ".join(s.field_id for s in f.features)}, or of none?' for i, f in enumerate(figures, 1))
    fields = list({s.field_id: s for f in figures for s in f.features}.values())
    prompt = "\n\n".join([
        f"Company: {question.company_name}", f"Object type: {t.name}\n{t.description}",
        "Features:\n" + "\n".join(feature(s) for s in fields),
        f"Questions:\n{asked}",
        f"Evidence:\n{format_evidence(shown, header=('page', 'doc_type', 'section', 'unit_note'))}"])
    try:
        async with asyncio.timeout(AGAIN_SECONDS), run_trace.field_scope([s.field_id for s in fields], sent=shown):
            return await llm.complete_structured(system=_SYSTEM, prompt=prompt, output_model=answer, **image_option(shown))
    except Exception:  # noqa: BLE001 -- the figures stay without an answer and are listed as such
        logger.warning("asking about unread figures on page %s failed", figures[0].page, exc_info=True)
        return None


def with_figures(objects: list[ObjectDraft], replies: list[tuple[Unread, FigureReply]]) -> list[ObjectDraft]:
    """One reader's objects with the values it recognised among the unread figures."""
    objects = [o.model_copy(deep=True) for o in objects]
    for figure, reply in replies:
        spec = next((s for s in figure.features if s.field_id == reply.feature), None)
        if spec is None or reply.value is None:
            continue
        name = reply.object_name.strip() or figure.label
        said = {s.distinction: s for s in reply.distinctions if s.because.strip() and s.answer in spec.distinguish.get(s.distinction, ())}
        home = next((o for o in objects if o.name == name), None)
        if home is None:
            objects.append(home := ObjectDraft(name=name))
        home.facts.append(FactDraft(
            field_id=spec.field_id, value=reply.value, unit=reply.unit, year=reply.year, page=figure.page, quote=reply.quote,
            answers=Answers(**{k: s.answer for k, s in said.items()}), because={k: s.because for k, s in said.items()}))
    return objects


def explained(figures: list[Unread], *replies: list[tuple[Unread, FigureReply]]) -> list[dict]:
    """Every unread figure with what each reader said it is, for the run's trace; None where a reader gave no answer."""
    said = [{f: r.feature or r.otherwise or "none of the features" for f, r in reader} for reader in replies]
    return [{"doc_id": f.doc_id, "page": f.page, "figure": f.figure, "label": f.label, "features": [s.field_id for s in f.features],
             "said": [reader.get(f) for reader in said]} for f in figures]
