from __future__ import annotations

import functools
import logging
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    Field,
    StrictBool,
    ValidationError,
    create_model,
    field_validator,
    model_validator,
)

from arp.extraction.page_evidence import PageChunk, image_option
from arp.platform.llm.base import LLMClient, LLMUsage
from arp.schemas.common import DocumentChunk
from arp.schemas.datapoints import FieldDataType, FieldDefinition

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = """\
You are a precise financial/ESG data extraction analyst. You will be given \
a field definition (what to extract, its data type/unit, and explicit \
extraction instructions) and excerpts from a company's disclosures.

Extract the value strictly according to the instructions. Rules:
- Return one entry in `values` per reported period (e.g. each fiscal \
  year shown), each with its own citations. List the most recent period \
  first.
- An empty `values` list means the data point is not disclosed. NEVER \
  estimate, infer, or compute a value that is not explicitly stated.
- Copy unit_text, period_text and basis_text verbatim from the evidence, \
  including a scale word from a table header (e.g. "in thousands").
- Never convert units or scales yourself: value is the number as printed   ("$2.0 billion" -> value 2.0, unit_text "$ billion"), even when the   field's extraction instructions ask for a conversion. The app converts.
- Use state="zero" only when the document states the value is zero, and \
  state="not_applicable" only when it states the item does not apply.
- raw_value_text must be the literal text each value was read from.
- Every citation's `quote` must be an EXACT, VERBATIM substring copied \
  from the evidence block, tagged with the matching doc_id and the \
passage_id of the block the quote was copied from.
- If the evidence contains materially conflicting values for this field \
  from different documents, set conflicting_sources=true and pick the most \
  authoritative/recent one as the primary value, citing both."""

BOOLEAN_RULE = (
    "This is a yes/no criterion. value=true: the evidence shows the criterion is met (quote it). "
    "value=false: the evidence addresses this topic but shows the criterion is NOT met (quote what it says instead, "
    "e.g. only an intensity target where an absolute target is asked for). If nothing in the evidence addresses "
    "the topic, return an empty `values` list (not disclosed): never return false for missing evidence. "
    "Where the extraction instructions say 'NO otherwise', apply NO only when the topic is addressed."
    " Where the extraction instructions say to answer N/A, return an empty `values` list (not disclosed); "
    "never use state not_applicable for a yes/no criterion."
)


_IMAGE_RULE = """\
Each block below is a page of a report. The attached images show these pages: image=<n> in a block's header is the n-th \
image. Read the layout of tables off the image; copy every quote from the block's text.

"""


def format_evidence(chunks: list[DocumentChunk], header: tuple[str, ...] = ("doc_id", "passage_id", "doc_type", "section", "unit_note")) -> str:
    """Chunks as prompt evidence, each under a `[name=value | ...]` line of
    the `header` fields asked for, in that order; section, speaker, unit_note and page only when set. A page sent as an
    image too (`image_option`) names its number."""
    blocks = []
    images = 0
    for c in chunks:
        values = {"doc_id": c.doc_id, "passage_id": c.chunk_id, "doc_type": c.doc_type.value, "section": c.section, "speaker": c.speaker, "unit_note": c.unit_note, "page": c.page}
        fields = " | ".join(f"{name}={values[name]}" for name in header if name not in ("section", "speaker", "unit_note", "page") or values[name])
        if isinstance(c, PageChunk) and c.image:
            images += 1
            fields += f" | image={images}"
        blocks.append(f"[{fields}]\n{c.text}")
    return (_IMAGE_RULE if images else "") + "\n\n---\n\n".join(blocks)


from arp.schemas.datapoints import PeriodValue  # noqa: E402, F401


class ExtractionDraft(BaseModel):
    values: list[PeriodValue] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    conflicting_sources: bool = False

    @model_validator(mode="before")
    @classmethod
    def _from_single_value(cls, data):
        # The old single-value shape: {"value", "raw_value_text", "citations"}.
        if isinstance(data, dict) and "values" not in data and {"value", "raw_value_text", "citations"} & data.keys():
            data = dict(data)
            pv = {k: data.pop(k, None) for k in ("value", "raw_value_text")}
            citations = data.pop("citations", None) or []
            data["values"] = [] if pv["value"] is None and not citations else [{**pv, "citations": citations}]
        return data


def _field_spec(field: FieldDefinition) -> str:
    return (
        f"Field: {field.name}\n"
        f"Description: {field.description}\n"
        f"Data type: {field.data_type.value}"
        + (f" ({field.unit})" if field.unit else "")
        + (f"\nAllowed values: {field.allowed_values}" if field.allowed_values else "")
        + f"\nExtraction instructions: {field.model_instructions}\n\n"
        + (f"{BOOLEAN_RULE}\n\n" if field.data_type == FieldDataType.BOOLEAN else "")
    )


def _periods(planned_periods: list[str] | None) -> str:
    if not planned_periods:
        return ""
    return (
        "Report a value for each of these periods where disclosed (period end): "
        f"{', '.join(planned_periods)}. Set planned_period_end to the one each value belongs to; "
        "leave it empty if none fits.\n\n"
    )


def _text(v):
    # a number given for a text field is kept as its text ("11115"), so the format check can flag it
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return f"{v:g}" if isinstance(v, float) else str(v)
    return v


@functools.lru_cache(maxsize=256)
def _typed_draft(data_type: FieldDataType, allowed: tuple[str, ...]) -> type[ExtractionDraft]:
    validators = {}
    if data_type == FieldDataType.BOOLEAN:
        vtype = StrictBool | None  # "YES", "true" or 1 are retried, not read as yes
    elif data_type in (FieldDataType.NUMBER, FieldDataType.CURRENCY_AMOUNT, FieldDataType.PERCENTAGE):
        vtype = float | None
    elif data_type == FieldDataType.ENUM and allowed:
        vtype = Literal[allowed] | None
    else:
        vtype = str | None
        validators["_as_text"] = field_validator("value", mode="before")(lambda cls, v: _text(v))
    value = create_model("PeriodValue", __base__=PeriodValue, __validators__=validators, value=(vtype, None))
    return create_model("ExtractionDraft", __base__=ExtractionDraft, values=(list[value], Field(default_factory=list)))


def draft_model_for(field: FieldDefinition) -> type[ExtractionDraft]:
    """The draft format for one field: `value` accepts only the field's type, so a wrong type is retried."""
    return _typed_draft(field.data_type, tuple(field.allowed_values or ()))


async def extract_field(
    company_name: str,
    field: FieldDefinition,
    chunks: list[DocumentChunk],
    llm: LLMClient,
    planned_periods: list[str] | None = None,
) -> tuple[ExtractionDraft, LLMUsage]:
    prompt = f"Company: {company_name}\n\n{_field_spec(field)}{_periods(planned_periods)}Evidence:\n{format_evidence(chunks)}"
    return await llm.complete_structured(system=_SYSTEM_PROMPT, prompt=prompt, output_model=draft_model_for(field), **image_option(chunks))


_GROUP_RULE = """
- You are given several fields at once. Return one entry in `fields` per field, with its exact field_id and \
its own draft; read each field on its own definition and instructions, never letting one field's value \
stand in for another's."""


class FieldDraft(BaseModel):
    field_id: str
    draft: ExtractionDraft


class GroupDraft(BaseModel):
    fields: list[FieldDraft] = Field(default_factory=list)


async def extract_group(
    company_name: str,
    fields: list[FieldDefinition],
    chunks: list[DocumentChunk],
    llm: LLMClient,
    planned_periods: list[str] | None = None,
) -> tuple[dict[str, ExtractionDraft], LLMUsage]:
    """One call for several fields over their shared evidence: each field's draft by field_id. A field the
    model left out (or an unknown field_id) is simply missing; the caller extracts it on its own."""
    specs = "".join(f"### field_id: {f.field_id}\n{_field_spec(f)}" for f in fields)
    prompt = f"Company: {company_name}\n\n{specs}{_periods(planned_periods)}Evidence:\n{format_evidence(chunks)}"
    out, usage = await llm.complete_structured(system=_SYSTEM_PROMPT + _GROUP_RULE, prompt=prompt, output_model=GroupDraft,
                                               **image_option(chunks))
    known = {f.field_id for f in fields}
    return {d.field_id: d.draft for d in out.fields if d.field_id in known}, usage


_QUESTIONS_RULE = """
- The evidence blocks are numbered and listed once. Each field names the blocks that were picked for it: read those for it, \
and answer from another block only when it plainly states this field's value.
- `fields` has one key per field, its field_id, and the draft as the value. Answer every field, the last as carefully as the first."""
_QUESTIONS_ANSWER_TOKENS = 32_768  # thirty answers with their quotes, and the thinking that shares the limit


def _by_field(answers: object) -> object:
    """The list form of the answers (`GroupDraft`, as the stand-ins write it) as one draft per field_id."""
    return {a.field_id: a.draft for a in map(FieldDraft.model_validate, answers)} if isinstance(answers, list) else answers


def _answers_for(field_ids: list[str]) -> type[BaseModel]:
    """The answer to a shared reading: a draft per field_id. Its JSON schema has one required key per field, because Gemini, given a
    list, answered the first of 30 fields and stopped. Only the schema requires them: a field left out is read on its own."""
    def one_key_per_field(schema: dict) -> None:
        draft = schema.pop("additionalProperties")
        schema |= {"properties": {i: dict(draft) for i in field_ids}, "required": field_ids}

    drafts = Annotated[dict[str, ExtractionDraft], BeforeValidator(_by_field)]
    return create_model("GroupDraft", fields=(drafts, Field(json_schema_extra=one_key_per_field)))


async def extract_questions(
    company_name: str,
    questions: list[tuple[FieldDefinition, list[DocumentChunk]]],
    llm: LLMClient,
    planned_periods: list[str] | None = None,
) -> tuple[dict[str, ExtractionDraft], LLMUsage]:
    """One call for several fields that each bring their own evidence; a passage that several of them bring is sent once. A field the
    model left out, or answered with a value that is not of its type, is missing."""
    blocks: dict[str, int] = {}
    specs = []
    for field, chunks in questions:
        own = [f"B{blocks.setdefault(format_evidence([c]), len(blocks) + 1)}" for c in chunks]
        specs.append(f"### field_id: {field.field_id}\n{_field_spec(field)}Evidence blocks for this field: {', '.join(own)}\n\n")
    evidence = "\n\n---\n\n".join(f"B{number} {block}" for block, number in blocks.items())
    out, usage = await llm.complete_structured(
        system=_SYSTEM_PROMPT + _GROUP_RULE + _QUESTIONS_RULE, output_model=_answers_for([f.field_id for f, _ in questions]),
        max_tokens=_QUESTIONS_ANSWER_TOKENS, prompt=f"Company: {company_name}\n\n{_periods(planned_periods)}Evidence:\n{evidence}\n\nFields:\n\n{''.join(specs)}")
    answers = _by_field(out.fields)
    drafts = {}
    for field, _ in questions:
        if answer := answers.get(field.field_id):
            try:
                drafts[field.field_id] = draft_model_for(field).model_validate(answer.model_dump())
            except ValidationError:
                logger.warning("the answer for %s does not fit the field type", field.field_id)
    return drafts, usage
