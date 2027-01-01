"""One model's reading of an object type (spec page-reading-fact-vocabulary, slice 4): the pages it is shown, the prompt,
and the answer, a list of objects with their facts. What the facts become is in `object_rows.py`."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

from pydantic import BaseModel, Field
from pydantic.json_schema import SkipJsonSchema

from arp.config import Settings
from arp.extraction.extractor_agent import format_evidence
from arp.extraction.field_graph import document_evidence
from arp.extraction.page_evidence import (
    image_option,
    passages_wanted,
    ranked_pages,
    with_images,
    with_picture_pages,
    with_wide_reading,
    with_worded_pages,
)
from arp.planning.doc_routing import same_kind
from arp.platform.llm.base import LLMClient, LLMUsage
from arp.schemas.common import DocumentChunk, SourceDocument
from arp.schemas.datapoints import FieldDefinition
from arp.schemas.object_types import ObjectType

logger = logging.getLogger(__name__)

MAX_UNPAGED_PASSAGES = 24  # of all documents without pages together
MAX_BLOCKS = 30  # of one call
MAX_ANSWER_TOKENS = 60_000  # a long list of facts, each with its quote; an answer cut off at the limit is paid for and asked again
READING_SECONDS = 240  # a list too long for one answer: reading each half of the pages is faster than waiting longer


class Answers(BaseModel):
    level: str | None = None
    net: str | None = None
    gas: str | None = None
    per: str | None = None
    s2: str | None = None
    share: str | None = None
    timing: str | None = None
    effect: str | None = None
    span: str | None = None


class FactDraft(BaseModel):
    field_id: str
    value: str | float | bool | None = None
    unit: str | None = Field(default=None, description="As printed, with a scale word from a table header.")
    year: int | None = Field(default=None, description="The reporting year the figure is for.")
    page: int | None = Field(default=None, description="The `page` of the block the quote is from.")
    quote: str = Field(default="", description="Verbatim substring of the evidence, at most 30 words.")
    answers: Answers | None = None
    because: SkipJsonSchema[dict[str, str]] = Field(default_factory=dict)  # distinction -> the words a later answer rests on (`read_again.py`)


class ObjectDraft(BaseModel):
    name: str = Field(description="The object's name as printed.")
    same_as: str | None = Field(default=None, description="The known object it is, exactly as listed.")
    facts: list[FactDraft] = Field(default_factory=list)


class ObjectReading(BaseModel):
    objects: list[ObjectDraft] = Field(default_factory=list)


class ObjectPagesReading(BaseModel):
    """The same answer with the pages first: naming what each page shows keeps the model from ending with an empty list at once."""

    named_on: str = Field(description="First, before the list: page by page, which objects of this type the page names in text, table or image, "
                                      'by name; "none" for a page without one.')
    objects: list[ObjectDraft]


class ObjectSecondReading(ObjectReading):
    """The verifier model's reading: the same answer under its own name, so the two are told apart in logs and stand-ins."""


Answer = ObjectReading | ObjectPagesReading

_SYSTEM = """\
You read pages of a company's reports and list every object of one type with the facts the pages state about it.
Rules:
- One entry per object, with its name exactly as printed. When it is one of the known objects, put that id into same_as,
  exactly as listed; otherwise leave same_as empty.
- One fact per stated value: the same feature for another year, or with another distinction, is a fact of its own.
- Only the listed features, by their field_id. Leave a feature out when the pages do not state it for this object. NEVER
  estimate, infer or compute a value, and never convert one: value is the number as printed, unit is the unit as printed
  with a scale word from the table header ("$2.0 billion" -> value 2.0, unit "$ billion").
- quote: an EXACT, VERBATIM substring of the evidence, at most 30 words, that contains the value as printed; page: the
  page number in the header of the block it is copied from.
- answers: for each distinction the feature asks for, one of the allowed answers, or null when the report does not say
  which it is. Do not guess: a total that is not called gross or net has no answer for net.
- A yes/no feature is true or false only when the pages address it."""


@dataclass(frozen=True)
class ObjectQuestion:
    company_name: str
    object_type: ObjectType
    fields: list[FieldDefinition]
    known: list[str]  # slugs of the objects of this type the company already has facts about


@dataclass(frozen=True)
class Reading:
    objects: list[ObjectDraft]
    usages: list[LLMUsage]
    failed: int = 0  # halves of the evidence that got no answer

    @property
    def answered(self) -> bool:
        return bool(self.usages)


def object_evidence(object_type: ObjectType, documents: list[SourceDocument], settings: Settings) -> list[DocumentChunk]:
    """The pages the search finds for the object type and the picture pages near them, with their images, then the best passages of documents without
    pages; whatever `evidence_reading` says. Blocking."""
    wanted = [d for d in documents if not object_type.doc_types or any(same_kind(d.doc_type, t) for t in object_type.doc_types)]
    paged = [d for d in wanted if d.page_breaks]
    unpaged = [d for d in wanted if not d.page_breaks]
    pages = settings.model_copy(update={"evidence_max_pages": object_type.max_pages})
    found = ranked_pages(_search(object_type, paged, pages, passages_wanted(pages)), paged, pages)
    if object_type.page_units and object_type.page_words:
        found = with_worded_pages(found, paged, object_type.page_units, object_type.page_words)
    elif object_type.read_wide:
        found = with_wide_reading(found, paged)
    found = with_picture_pages(found, paged)
    return with_images([*found, *_search(object_type, unpaged, settings, MAX_UNPAGED_PASSAGES)], wanted)


def _search(object_type: ObjectType, documents: list[SourceDocument], settings: Settings, passages: int) -> list[DocumentChunk]:
    if not documents:
        return []
    first, *others = [*object_type.search_queries, *object_type.counter_queries]
    return document_evidence(documents, first, [], settings.model_copy(update={"evidence_max_chunks": passages}),
                             queries=tuple(others), esrs_refs=tuple(object_type.standard_refs), spread=True, best_first=True)


def feature(field: FieldDefinition) -> str:
    kind = field.data_type.value + (f" in {field.unit}" if field.unit else "")
    # in the order of `Answers`: a model that writes the keys in the order of the schema cannot go back to one it has passed
    asked = "; ".join(f"{key}: {', '.join(field.distinguish[key])}" for key in Answers.model_fields if key in field.distinguish)
    return "\n".join(line for line in (
        f"- {field.field_id}: {field.name} ({kind})", f"  {field.description}", f"  {field.model_instructions}",
        f"  Allowed values: {', '.join(field.allowed_values)}" if field.allowed_values else "",
        f"  Distinctions: {asked}" if asked else "") if line.strip())


def _prompt(question: ObjectQuestion, evidence: list[DocumentChunk]) -> str:
    t = question.object_type
    year = ("year is the reporting year the figure is for." if t.dated
            else "Leave year empty: the years of the object are features of their own.")
    return "\n\n".join([
        f"Company: {question.company_name}",
        f"Object type: {t.name}\n{t.description}",
        "Features:\n" + "\n".join(feature(f) for f in question.fields),
        year,
        f"Known objects: {', '.join(question.known) or 'none'}",
        f"Evidence:\n{format_evidence(evidence, header=('page', 'doc_type', 'section', 'unit_note'))}"])


async def read_objects(
    question: ObjectQuestion, evidence: list[DocumentChunk], llm: LLMClient, answer: type[Answer] = ObjectReading,
) -> Reading:
    """One reading of the evidence, in parts when it is long: a model skips lines when it reads a whole annual report at once."""
    parts = await asyncio.gather(*(_read_part(question, evidence[i:i + MAX_BLOCKS], llm, answer) for i in range(0, len(evidence), MAX_BLOCKS)))
    return Reading([o for p in parts for o in p.objects], [u for p in parts for u in p.usages], failed=sum(p.failed for p in parts))


async def read_again_if_empty(question: ObjectQuestion, evidence: list[DocumentChunk], llm: LLMClient, first: Reading) -> Reading:
    """A reading that lists nothing is asked for once more, page by page; what that one lists counts."""
    if first.objects or not first.answered:
        return first
    again = await read_objects(question, evidence, llm, ObjectPagesReading)
    return Reading(again.objects, [*first.usages, *again.usages], failed=first.failed + again.failed)


async def _read_part(question: ObjectQuestion, evidence: list[DocumentChunk], llm: LLMClient, answer: type[Answer]) -> Reading:
    """When the call fails or its answer never fits, each half of the part is read once."""
    whole = await _read(question, evidence, llm, answer)
    if whole:
        return Reading(whole[0].objects, [whole[1]])
    middle = (len(evidence) + 1) // 2
    halves = [half for half in (evidence[:middle], evidence[middle:]) if half]
    read = await asyncio.gather(*(_read(question, half, llm, answer) for half in halves))
    return Reading([o for r in read if r for o in r[0].objects], [r[1] for r in read if r], failed=sum(r is None for r in read))


async def _read(
    question: ObjectQuestion, evidence: list[DocumentChunk], llm: LLMClient, answer: type[Answer]
) -> tuple[Answer, LLMUsage] | None:
    try:
        async with asyncio.timeout(READING_SECONDS):
            return await llm.complete_structured(system=_SYSTEM, prompt=_prompt(question, evidence), output_model=answer,
                                                 max_tokens=MAX_ANSWER_TOKENS, **image_option(evidence))
    except Exception:  # noqa: BLE001 -- any failure: the caller reads less at once, then reports the fields as failed
        # shortcut: the failed call's token usage is not counted (the error carries none), as in the field graph
        logger.warning("reading %s of %s failed on %d blocks", question.object_type.type_id, question.company_name,
                       len(evidence), exc_info=True)
        return None
