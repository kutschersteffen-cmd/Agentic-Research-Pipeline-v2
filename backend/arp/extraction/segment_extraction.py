"""Revenue by segment and critical activity (spec sector-schemas, slice 3): the list rows of `sch_segment_revenue`.

Amounts come from the XBRL store when the latest financial year's segments add up to the group's revenue (`tagged`, no model
call); otherwise one model call reads the segment note. NACE shares and critical activities always come from one second call
that sees the segment names and the report's passages. Built like `plan_extraction.py`, whose row builder it uses."""

from __future__ import annotations

import asyncio
import re
import unicodedata
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from arp.config import Settings
from arp.core.nace import nace_known, normalise_nace
from arp.extraction.extractor_agent import PeriodValue, format_evidence
from arp.extraction.plan_extraction import Cited, _row, plan_evidence
from arp.job_runtime import run_trace
from arp.normalise.value import typed_value
from arp.platform.llm.base import LLMClient, LLMUsage
from arp.schemas.common import Citation, CompanyRef, DocType, DocumentChunk, ProvenanceInfo, SourceDocument
from arp.schemas.datapoints import ExtractedField, FieldDefinition
from arp.schemas.segment_fields import ACT_HIGH, ACT_LOW, ACTIVITIES, CALCULATED, EXTERNAL, GROUP, INTERNAL, NACE_SHARE, OTHER
from arp.storage.xbrl_store import XbrlStore

_ROUNDING = 0.001  # share of group revenue the printed segment figures may miss it by
REPORTS = (DocType.ANNUAL_REPORT, DocType.ANNUAL_REPORT_10K)
Activity = Literal[ACTIVITIES]  # type: ignore[valid-type]


def _quote_is_asked(schema: dict) -> None:
    schema["required"] = ["value", "quote"]


class Printed(Cited):
    """A value with its line. The model is told that the quote must be there, else it leaves it out; an answer without one still counts,
    and its value goes to a person."""

    model_config = ConfigDict(json_schema_extra=_quote_is_asked)

    quote: str = Field(default="", description="The whole printed line the value stands in, with its label, copied character by character "
                                               "from the evidence; for a table the full row. Never empty and never the number alone.")


class SegmentLine(BaseModel):
    name: Cited
    external: Printed
    internal: Printed | None = None


class AmountsDraft(BaseModel):
    segments: list[SegmentLine] = Field(default_factory=list)
    other: Printed | None = None
    group: Printed | None = None
    confidence: float = Field(ge=0.0, le=1.0)


class ShareDraft(BaseModel):
    segment: str
    nace: str
    share_pct: float
    estimated: bool = False  # true when the report does not split the segment and this is the model's estimate
    quote: str = ""
    page: int | None = None


class ActivityDraft(BaseModel):
    activity: Activity
    low: Printed | None = None  # an amount, or
    high: Printed | None = None
    share_low_pct: Printed | None = None  # a share of group revenue
    share_high_pct: Printed | None = None


class ClassifyDraft(BaseModel):
    shares: list[ShareDraft] = Field(default_factory=list)
    activities: list[ActivityDraft] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)


_AMOUNTS = """\
You read the segment note of a company's annual report and list its reportable segments with their revenue.
Rules:
- One entry per reportable segment, in the order the note states them. name: the segment name exactly as printed.
- external: the segment's revenue with third parties; internal: its revenue with other segments, if the note states it.
- other: the consolidation, elimination and 'other' amount that links the segments to group revenue, with its sign. Leave it
  out when the external revenues already add up to group revenue: it then only removes the revenue between segments.
- group: the group's revenue. For every value give the number as printed, its unit (the ISO currency code and the scale
  word, e.g. "EUR million"; never convert), the page and a `quote` that is an EXACT, VERBATIM substring of the evidence.
- Leave a value out when the report does not state it. NEVER estimate, infer or compute a value."""

_CLASSIFY = f"""\
You classify a company's segments by industry and find the revenue of critical activities.
Rules:
- shares: for each segment, the NACE Rev. 2 classes (four digits with a dot, e.g. 35.11) its external revenue falls into,
  with each class's share of the segment's revenue in percent; the shares of one segment add up to 100. When the report
  states the split, give a verbatim `quote`; when it does not, give your best estimate and set estimated true.
- activities: only an activity the report states an amount or a share of group revenue for, from: {", ".join(ACTIVITIES)}.
  Give an amount as `low` (and `high` for a range), or a share of group revenue as `share_low_pct` (and `share_high_pct`),
  each with its verbatim `quote`. One stated figure goes in both the low and the high field.
- Never estimate an activity."""


def segment_basis(name: str) -> str:
    """`segment:<name>`: `/`, `:` and `|` in the name become a space (they separate parts of an item key), and so do the
    control characters some PDFs hold; soft hyphens and other invisible signs go. The model leaves them all out when it repeats a name."""
    visible = "".join(c for c in name if unicodedata.category(c) != "Cf")
    return "segment:" + " ".join(re.sub(r"[/:|\x00-\x1f\x7f-\x9f]", " ", visible).split())


@dataclass
class Tagged:
    period_end: str
    unit: str | None
    segments: list[tuple[str, float]]
    reconciling: float
    accession: str | None
    cik: str
    total: float | None = None  # the group's reported revenue, when the store has it


def tagged_segments(company: CompanyRef, store: XbrlStore) -> Tagged | None:
    """The newest financial year of the company's XBRL segment rows whose segments add up to the group's revenue."""
    keys = store.ciks()
    cik = company.cik.zfill(10) if company.cik and company.cik.zfill(10) in keys else None
    cik = cik or next((k for k in keys if company.company_id in store.company_ids(k)), None)
    if cik is None:
        return None
    rows = [r for r in store.read_segments(cik) if r.metric == "revenue" and r.axis_kind == "segment" and r.level is None and r.sum_matches_total]
    if not rows:
        return None
    year = max(r.fiscal_year for r in rows)
    latest = [r for r in rows if r.fiscal_year == year]
    first = latest[0]
    # the same concept over the same period as the segments: `fiscal_year` of a filing also labels its earlier years
    total = next((f.value for f in store.read_facts(cik) if first.concept in (f.concept, f.tag_id) and f.unit == first.unit
                  and (f.period_start, f.period_end) == (first.period_start, first.period_end)), None)
    return Tagged(first.period_end, first.unit, [(r.segment, r.value) for r in latest], first.reconciling or 0.0, first.accession, cik, total)


def _tagged_row(field: FieldDefinition, value: float, tagged: Tagged, label: str, basis: str, provenance: ProvenanceInfo,
                qualifiers: list[str]) -> ExtractedField:
    tv = typed_value(field, PeriodValue(value=value, unit_text=tagged.unit), fiscal_year_end=None)
    cite = Citation(doc_id=f"xbrl:{tagged.cik}:{tagged.accession or 'segments'}", doc_type=DocType.OTHER,
                    quote=f"{label}: {value:g} {tagged.unit or ''}".strip(), location="XBRL segment information", grounded=True)
    return ExtractedField(
        field_id=field.field_id, field_name=field.name, value=tv.value, citations=[cite], confidence=1.0, extractor_confidence=1.0,
        grounded=True, verifier_notes=" ".join(tv.notes) or None, review_reasons=tv.reasons, value_state=tv.value_state,
        unit=tv.unit, canonical_value=tv.canonical_value, canonical_unit=tv.canonical_unit, scale_applied=tv.scale_applied,
        period_end=tagged.period_end, basis=basis, qualifiers=qualifiers, provenance=provenance, method="tagged")


def tagged_rows(defs: dict[str, FieldDefinition], tagged: Tagged, schema_version: str) -> list[ExtractedField]:
    def prov(field_id: str) -> ProvenanceInfo:
        return ProvenanceInfo(schema_version=schema_version, field_version=defs[field_id].version)

    qualifiers = ["may_include_internal"] if tagged.reconciling else []
    out = [_tagged_row(defs[EXTERNAL], v, tagged, name, segment_basis(name), prov(EXTERNAL), qualifiers) for name, v in tagged.segments]
    if tagged.reconciling:
        out.append(_tagged_row(defs[OTHER], tagged.reconciling, tagged, "Consolidation and other", "", prov(OTHER), []))
    # The reported total when the store has it; else the segments plus the reconciling amount, which no check can contradict.
    if tagged.total is not None:
        group, how = tagged.total, []
    else:
        group, how = sum(v for _, v in tagged.segments) + tagged.reconciling, [CALCULATED]
    return [*out, _tagged_row(defs[GROUP], group, tagged, "Group revenue", "", prov(GROUP), how)]


def report_of(kept: list[SourceDocument]) -> SourceDocument | None:
    """The newest annual report among the documents."""
    reports = [d for d in kept if d.doc_type in REPORTS]
    return max(reports, key=lambda d: (d.published_at or "", d.fetched_at), default=None)


async def read_amounts(
    company: CompanyRef, document: SourceDocument, chunks: list[DocumentChunk], llm: LLMClient,
) -> tuple[AmountsDraft, LLMUsage]:
    prompt = f"Company: {company.name}\n\nEvidence:\n{format_evidence(chunks)}"
    return await llm.complete_structured(system=_AMOUNTS, prompt=prompt, output_model=AmountsDraft)


async def classify(
    company: CompanyRef, segments: list[str], chunks: list[DocumentChunk], llm: LLMClient,
) -> tuple[ClassifyDraft, LLMUsage]:
    prompt = (f"Company: {company.name}\nSegments: {'; '.join(segments) or 'none stated'}\n\nEvidence:\n{format_evidence(chunks)}")
    return await llm.complete_structured(system=_CLASSIFY, prompt=prompt, output_model=ClassifyDraft)


def _only_internal(other: ExtractedField, external: list[ExtractedField], group: ExtractedField) -> bool:
    """Whether the external revenues add up to the group's without `other`: it then removes the revenue between segments, which
    they never held."""
    rows = [other, *external, group]
    if not external or not group.canonical_value or any(r.canonical_value is None for r in rows) or len({r.canonical_unit for r in rows}) > 1:
        return False
    gap = abs(sum(float(r.canonical_value) for r in external) - float(group.canonical_value))
    return gap <= _ROUNDING * abs(float(group.canonical_value)) and gap < abs(float(other.canonical_value))


def amount_rows(
    draft: AmountsDraft, defs: dict[str, FieldDefinition], document: SourceDocument, passages: dict, fuzzy: float,
    period_end: str | None, provenance: dict[str, ProvenanceInfo],
) -> list[ExtractedField]:
    def row(field_id: str, c: Cited, basis: str) -> ExtractedField:
        return _row(defs[field_id], c, document, passages, fuzzy, draft.confidence, basis=basis, period_end=period_end,
                    provenance=provenance[field_id])

    out: list[ExtractedField] = []
    for s in draft.segments:
        if s.name.value is None or s.external.value is None:
            continue
        basis = segment_basis(str(s.name.value))
        out.append(row(EXTERNAL, s.external, basis))
        if s.internal is not None and s.internal.value is not None:
            out.append(row(INTERNAL, s.internal, basis))
    external = [r for r in out if r.field_id == defs[EXTERNAL].field_id]
    group = row(GROUP, draft.group, "") if draft.group is not None and draft.group.value is not None else None
    if draft.other is not None and draft.other.value is not None:
        other = row(OTHER, draft.other, "")
        if group is None or not _only_internal(other, external, group):
            out.append(other)
    return [*out, group] if group else out


def classification_rows(
    draft: ClassifyDraft, defs: dict[str, FieldDefinition], document: SourceDocument, passages: dict, fuzzy: float,
    period_end: str | None, provenance: dict[str, ProvenanceInfo], group: ExtractedField | None, *, older_report: bool = False,
) -> list[ExtractedField]:
    """`older_report`: the report is of an earlier year than the period of the rows (newer XBRL data). Its shares are then
    estimates for that period, and its activities, which belong to the report's year, are left out."""
    def row(field_id: str, c: Cited, basis: str) -> ExtractedField:
        return _row(defs[field_id], c, document, passages, fuzzy, draft.confidence, basis=basis, period_end=period_end,
                    provenance=provenance[field_id])

    out: list[ExtractedField] = []
    for s in draft.shares:
        nace = normalise_nace(s.nace)
        if not nace_known(nace, "2"):  # a class Rev. 2 does not know is dropped
            continue
        r = row(NACE_SHARE, Cited(value=s.share_pct, unit="%", quote=s.quote, page=s.page), f"{segment_basis(s.segment)} nace:{nace}")
        out.append(r.model_copy(update={"qualifiers": ["estimated"]}) if s.estimated or older_report else r)
    for a in () if older_report else draft.activities:
        low, high = _activity_amounts(a, group)
        if low is None or high is None:
            continue
        out += [row(ACT_LOW, low, f"activity:{a.activity}"), row(ACT_HIGH, high, f"activity:{a.activity}")]
    return out


def _percent(c: Cited) -> float | None:
    """The number of a share the model gave as a number or as text such as "5 %"; none for anything else."""
    text = str(c.value).replace("%", "").replace(",", ".").strip() if c.value is not None else ""
    try:
        return float(text)
    except ValueError:
        return None


def _activity_amounts(a: ActivityDraft, group: ExtractedField | None) -> tuple[Cited | None, Cited | None]:
    """A stated amount as it is; a stated share multiplied by group revenue (in the group row's unit)."""
    low, high = a.low or a.high, a.high or a.low
    if low is not None and low.value is not None:
        return low, high
    low_s, high_s = a.share_low_pct or a.share_high_pct, a.share_high_pct or a.share_low_pct
    if low_s is None or high_s is None or group is None or not isinstance(group.value, int | float):
        return None, None
    shares = [(s, _percent(s)) for s in (low_s, high_s)]
    if any(p is None for _, p in shares):
        return None, None
    return tuple(Cited(value=round(group.value * p / 100, 6), unit=group.unit, quote=s.quote, page=s.page)  # type: ignore[return-value]
                 for s, p in shares)



async def extract_segments(
    company: CompanyRef, defs: dict[str, FieldDefinition], kept: list[SourceDocument], llm: LLMClient, settings: Settings,
    *, schema_version: str, store: XbrlStore | None,
) -> tuple[list[ExtractedField], list[LLMUsage]]:
    """All rows of the schema's fields for one company (`defs`: schema field id -> its definition here) and the model calls made.
    No annual report: no amounts from a note and no classification, as the model would see no segment description."""
    usages: list[LLMUsage] = []
    tagged = await asyncio.to_thread(tagged_segments, company, store) if store is not None else None
    document = report_of(kept)
    chunks = await asyncio.to_thread(plan_evidence, list(defs.values()), document, settings) if document else []
    passages = {c.chunk_id: c for c in chunks}
    field_ids = [f.field_id for f in defs.values()]
    fuzzy = settings.grounding_fuzzy_threshold
    report_period = document.period_plan.current if document and document.period_plan else None
    if tagged and chunks and report_period and report_period[:4] > tagged.period_end[:4]:
        tagged = None  # the XBRL data are older than the newest report: the report is read, so every row is of one period
    period_end = tagged.period_end if tagged else report_period

    def provenance(usage: LLMUsage) -> dict[str, ProvenanceInfo]:
        return {fid: ProvenanceInfo(provider=usage.provider, extractor_model=usage.model, extractor_prompt_version=usage.prompt_version,
                                    schema_version=schema_version, field_version=f.version, call_ids=usage.call_ids) for fid, f in defs.items()}

    rows: list[ExtractedField] = tagged_rows(defs, tagged, schema_version) if tagged else []
    if tagged is None and document and chunks:
        async with run_trace.field_scope(field_ids, sent=chunks):
            draft, usage = await read_amounts(company, document, chunks, llm)
        usages.append(usage)
        rows = amount_rows(draft, defs, document, passages, fuzzy, period_end, provenance(usage))
    if document and chunks:
        names = list(dict.fromkeys(r.basis.removeprefix("segment:") for r in rows if r.field_id == defs[EXTERNAL].field_id and r.basis))
        async with run_trace.field_scope(field_ids, sent=chunks):
            classes, usage = await classify(company, names, chunks, llm)
        usages.append(usage)
        group = next((r for r in rows if r.field_id == defs[GROUP].field_id), None)
        older_report = bool(tagged and report_period and report_period[:4] < tagged.period_end[:4])
        rows += classification_rows(classes, defs, document, passages, fuzzy, period_end, provenance(usage), group, older_report=older_report)
    return rows, usages
