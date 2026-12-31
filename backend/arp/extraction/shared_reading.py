"""One call for several fields that each bring their own evidence. The model fills a small answer, and code adds the rest: which
document and passage a quote is from follows from the number of its block."""

from __future__ import annotations

import functools
import logging
import re
import zlib
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, WithJsonSchema, create_model, field_validator, model_validator

from arp.extraction.extractor_agent import (
    ExtractionDraft,
    GroupDraft,
    _field_spec,
    _periods,
    draft_model_for,
    format_evidence,
)
from arp.extraction.number_checks import NUMBER_TYPES
from arp.normalise.locale import NUMBER, context_decimal, parse_number
from arp.platform.llm.base import LLMClient, LLMUsage
from arp.schemas.common import DocumentChunk
from arp.schemas.datapoints import FieldDataType, FieldDefinition

logger = logging.getLogger(__name__)
_ONE_NUMBER = re.compile(r"\d+(?:[.,']\d+|[ \u00a0\u202f\u2009]\d{3}(?!\d))*")  # "3\u20135" and "2.5 in 2025" hold two
_ANSWER_TOKENS = 32_768  # thirty answers with their quotes, and the thinking that shares the limit

_SYSTEM_PROMPT = """\
You are a precise financial/ESG data extraction analyst. You get numbered evidence blocks from a company's disclosures, then \
several fields (what to extract, data type, unit, instructions). Read each field strictly by its own instructions. Rules:
- `fields` has one key per field, its field_id. Answer every field, the last as carefully as the first.
- Each field names the blocks that were picked for it: read those for it, and answer from another block only when it plainly \
states this field's value.
- `values` has one entry per reported period (e.g. each fiscal year shown), the most recent first. An empty list means the \
field is not disclosed. NEVER estimate, infer, or compute a value that is not explicitly stated.
- `citations`: each quote is an EXACT, VERBATIM substring of one block, with the number of that block (3 for B3).
- `raw_value_text` is the literal text the value was read from. `value` is the number as printed: never convert units or scales \
("$2.0 billion" -> value 2.0, unit "$ billion"), even when the instructions ask for a conversion. The app converts.
- Copy `unit`, `period` and `basis` (what the value covers, e.g. "market-based") verbatim from the evidence, a scale word from \
a table header (e.g. "in thousands") included. null where nothing is printed.
- For a number, `row` is the printed label of the row it stands in, or the words that name it in a sentence, verbatim. `covers` is \
"company" when the evidence shows that the number is for the whole company or group, "part" when it is for one segment, country, site, \
product, subsidiary or investment of it, and "not stated" when neither can be seen.
- `state` is "zero" only when the document states the value is zero, and "not_applicable" only when it states the item does not \
apply. Otherwise "found".
- If blocks from different documents contradict each other for a field, set conflicting_sources to true, answer with the most \
authoritative or most recent one, and quote both."""


def _every_key(schema: dict) -> None:
    """Every key is asked for and none has a default: a model may stop at a key that it may leave out. Only the schema says so."""
    schema.pop("title", None)
    for name, sub in schema["properties"].items():
        schema["properties"][name] = {k: v for k, v in sub.items() if k not in ("default", "title")}
    schema["required"] = list(schema["properties"])


class _Part(BaseModel):
    model_config = ConfigDict(json_schema_extra=_every_key)


class Quote(_Part):
    block: Annotated[int | None, WithJsonSchema({"type": "integer"})] = None
    quote: str


class Value(_Part):
    citations: list[Quote] = Field(default_factory=list)
    value: str | float | bool | None = None
    period: str | None = None
    planned_period_end: str | None = None
    basis: str | None = None
    state: Literal["found", "zero", "not_applicable"] = "found"


class Printed(Value):  # what a number or a date needs on top; a text or a choice is not written out twice
    raw_value_text: str | None = None
    unit: str | None = None


class LabelledNumber(Printed):
    row: str | None = None
    covers: Literal["company", "part", "not stated"] = "not stated"


class Answer(_Part):
    values: list[Value] = Field(default_factory=list)
    conflicting_sources: bool = False
    confidence: float = 0.0  # from 0 to 1; no bounds in the schema, they make it harder to decode

    @field_validator("confidence")
    @classmethod
    def _within_bounds(cls, v: float) -> float:
        return min(max(v, 0.0), 1.0)


@functools.lru_cache(maxsize=256)
def _answer_of_type(data_type: FieldDataType, allowed: tuple[str, ...]) -> type[Answer]:
    """`Answer` whose schema shows the type of the value. A value of another type costs its own field, not the whole call."""
    name, base, typed = "Text", Value, {"type": "string"}
    if data_type == FieldDataType.BOOLEAN:
        name, typed = "YesNo", {"type": "boolean"}
    elif data_type in (FieldDataType.NUMBER, FieldDataType.CURRENCY_AMOUNT, FieldDataType.PERCENTAGE):
        name, base, typed = "Number", LabelledNumber, {"type": "number"}
    elif data_type == FieldDataType.DATE:
        name, base = "Date", Printed
    elif data_type == FieldDataType.ENUM and allowed:
        name, typed = f"Choice{zlib.crc32(repr(allowed).encode()):x}", {"type": "string", "enum": list(allowed)}
    schema = WithJsonSchema({"anyOf": [typed, {"type": "null"}]})
    value = create_model(f"{name}Value", __base__=base, value=(Annotated[str | float | bool | None, schema], None))
    return create_model(f"{name}Answer", __base__=Answer, values=(list[value], Field(default_factory=list)))


def _small(draft: ExtractionDraft) -> dict:
    """A draft in the full format as a small answer; the block of a quote is looked up."""
    return {"confidence": draft.confidence, "conflicting_sources": draft.conflicting_sources, "values": [
        {"citations": [{"quote": c.quote} for c in v.citations], "raw_value_text": v.raw_value_text, "value": v.value, "unit": v.unit_text,
         "period": v.period_text, "planned_period_end": v.planned_period_end, "basis": v.basis_text, "state": v.state} for v in draft.values]}


def _full_format(answers: list) -> dict:
    return {a.field_id: _small(a.draft) for a in GroupDraft.model_validate({"fields": answers}).fields}


def answer_model(fields: list[FieldDefinition]) -> type[BaseModel]:
    """One key per field. Given a list, Gemini answered the first of 30 fields and stopped. A field left out is read on its own.
    The model is called `GroupDraft`, and reads that format too, because the stand-ins write it."""
    class Fields(_Part):
        model_config = ConfigDict(serialize_by_alias=True)  # the disk cache stores what is read back

        @model_validator(mode="before")
        @classmethod
        def _from_full_format(cls, data):
            return _full_format(data) if isinstance(data, list) else data

    of_field = {f"field_{n}": (_answer_of_type(f.data_type, tuple(f.allowed_values or ())), Field(None, alias=f.field_id, exclude_if=lambda v: v is None))
                for n, f in enumerate(fields)}
    return create_model("GroupDraft", __base__=_Part, fields=(create_model("Fields", __base__=Fields, **of_field), ...))


def _draft(field: FieldDefinition, answer: dict, blocks: list[DocumentChunk], own: list[DocumentChunk]) -> ExtractionDraft:
    def citation(quote: dict) -> dict:
        n = quote.get("block")
        block = blocks[n - 1] if n and 0 < n <= len(blocks) else next((c for c in [*own, *blocks] if quote["quote"] in c.text), (own or blocks)[0])
        return {"doc_id": block.doc_id, "doc_type": block.doc_type, "passage_id": block.chunk_id, "quote": quote["quote"]}

    def raw(value: dict) -> str | None:
        read = value["value"] if field.data_type == FieldDataType.STRING else next((q["quote"] for q in value["citations"]), None)
        return value.get("raw_value_text", read)

    def number(value: dict) -> str | float | bool | None:
        """Gemini at times gives the printed number and leaves its `value` out: then code reads it, unless the decimal mark is open."""
        printed = value.get("raw_value_text") or ""
        if value["value"] is not None or value["state"] != "found" or field.data_type not in NUMBER_TYPES or len(_ONE_NUMBER.findall(printed)) != 1:
            return value["value"]
        read, unclear = parse_number(printed, context_decimal(NUMBER.findall("\n".join(b.text for b in blocks))))
        return None if unclear else read

    return draft_model_for(field).model_validate({
        "confidence": answer["confidence"], "conflicting_sources": answer["conflicting_sources"], "values": [
            {"value": number(v), "state": v["state"], "raw_value_text": raw(v), "unit_text": v.get("unit"), "period_text": v["period"],
             "planned_period_end": v["planned_period_end"], "basis_text": v["basis"],
             "row_text": v.get("row"), "covers": v.get("covers"), "citations": [citation(q) for q in v["citations"]]}
            for v in answer["values"]]})


async def extract_questions(
    company_name: str,
    questions: list[tuple[FieldDefinition, list[DocumentChunk]]],
    llm: LLMClient,
    planned_periods: list[str] | None = None,
) -> tuple[dict[str, ExtractionDraft], LLMUsage]:
    """The drafts by field_id; a passage that several fields bring is sent once. A field the model left out, or answered with a
    value that is not of its type, is missing."""
    blocks: dict[str, DocumentChunk] = {}
    for _, chunks in questions:
        blocks |= {c.chunk_id: c for c in chunks if c.chunk_id not in blocks}
    number = {chunk_id: n for n, chunk_id in enumerate(blocks, 1)}
    evidence = "\n\n---\n\n".join(f"B{number[i]} {format_evidence([c], ('doc_id', 'doc_type', 'section', 'unit_note'))}" for i, c in blocks.items())
    specs = "".join(
        f"### field_id: {f.field_id}\n{_field_spec(f)}Evidence blocks for this field: {', '.join(f'B{number[c.chunk_id]}' for c in chunks)}\n\n"
        for f, chunks in questions)
    out, usage = await llm.complete_structured(
        system=_SYSTEM_PROMPT, output_model=answer_model([f for f, _ in questions]), max_tokens=_ANSWER_TOKENS,
        prompt=f"Company: {company_name}\n\n{_periods(planned_periods)}Evidence:\n{evidence}\n\nFields:\n\n{specs}")
    # a list only from a client that does not validate (a test's stand-in)
    answers = _full_format(out.fields) if isinstance(out.fields, list) else out.fields.model_dump()
    drafts = {}
    for field, chunks in questions:
        if answer := answers.get(field.field_id):
            try:
                drafts[field.field_id] = _draft(field, answer, list(blocks.values()), chunks)
            except ValidationError:
                logger.warning("the answer for %s does not fit the field type", field.field_id)
    return drafts, usage
