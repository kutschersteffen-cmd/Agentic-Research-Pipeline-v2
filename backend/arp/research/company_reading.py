"""The reading of one company for a theme (spec theme-company-reading, slice 1): the share of revenue that belongs to the theme,
up to three risks and three opportunities, and what the company says it does about each, from its newest annual report.

Two model calls: the first reads the passages, the second checks that draft against the same passages. Code finds every quote
in the passages the model was shown; what is stored is the draft, the check and where each quote was found. What follows from
it (the level, the items to show) is derived when it is read, in `arp/domains/rd_lab/theme_builder/reading.py`."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import Literal
from urllib.parse import quote as url_quote

from pydantic import BaseModel, Field

from arp.config import Settings
from arp.db.company_universe import ANNUAL_DOC_TYPES
from arp.domains.argus.public import Row, document_evidence, format_evidence, merge_evidence, question_lines, read_checked
from arp.grounding import ground_citations
from arp.platform.llm.base import LLMClient, LLMUsage
from arp.research.revenue_exposure.resolver import SIGNIFICANT_SHARE
from arp.schemas.common import Citation, DocumentChunk, SourceDocument
from arp.schemas.datapoints import DataPointSchema
from arp.schemas.thematic import CompanyMatch, MatchVerdict, ThemeDefinition

MAX_PASSAGES = 60
MAX_ITEMS = 3
MAX_TOKENS = 16384
Level = Literal["High", "Medium", "Low", "Unclear"]


class Quote(BaseModel):
    quote: str = Field(description="Word for word from one passage.")
    passage_id: str


class Proven(Quote):
    """A quote as stored: whether code found it in a passage the model was shown, and on which page."""

    found: bool
    page: int | None = None


class Business(BaseModel):
    name: str
    revenue: str = Field(description="As printed, with its unit.")
    matches: Literal["fully", "partly", "no"]
    evidence: Quote | None = None


class Item(BaseModel):
    title: str = Field(description="At most 12 words.")
    text: str = Field(description="What the report says, one or two sentences.")
    evidence: Quote
    management: str | None = Field(default=None, description="What the company says it does about it; null if the passages are silent.")
    management_evidence: Quote | None = None


class CompanyReadingDraft(BaseModel):
    businesses: list[Business] = Field(default_factory=list, description="The lines of the revenue breakdown.")
    share_low_pct: float | None = Field(default=None, description="Revenue of the fully matching businesses / total revenue, in percent.")
    share_high_pct: float | None = Field(default=None, description="The same with the partly matching businesses in full.")
    calculation: str = Field(default="not stated", description="The sum with the printed figures, or 'not stated'.")
    fossil_power_pct: float | None = Field(default=None, description="Power producers only: share of coal and gas in their generation, as printed.")
    fossil_power_evidence: Quote | None = None
    risks: list[Item] = Field(default_factory=list, description="At most 3.")
    opportunities: list[Item] = Field(default_factory=list, description="At most 3.")


class ItemCheck(BaseModel):
    kind: Literal["risk", "opportunity"]
    index: int = Field(description="Position in the draft's list, from 0.")
    supported: bool
    management_supported: bool = Field(default=False, description="For an item without `management`: the passages are indeed silent.")
    note: str = ""


class CompanyReadingCheck(BaseModel):
    share_low_pct: float | None = None
    share_high_pct: float | None = None
    share_note: str = ""
    fossil_power_supported: bool = False
    items: list[ItemCheck] = Field(default_factory=list)


class ProvenBusiness(Business):
    evidence: Proven | None = None


class ProvenItem(Item):
    evidence: Proven
    management_evidence: Proven | None = None


class ProvenDraft(CompanyReadingDraft):
    businesses: list[ProvenBusiness] = Field(default_factory=list)
    fossil_power_evidence: Proven | None = None
    risks: list[ProvenItem] = Field(default_factory=list)
    opportunities: list[ProvenItem] = Field(default_factory=list)


class ReadDocument(BaseModel):
    doc_id: str
    title: str
    url: str | None = None


class ReadingFinding(BaseModel):
    """A rule of the schema that the numbers of the draft broke, with the sentence it was asked again with (levels 1 and 2) or noted (level 3)."""

    row: str
    field_id: str
    rule: str
    level: int
    sentence: str


class StoredReading(BaseModel):
    """What a result row keeps under `company_reading`; `findings` is empty for a reading made before the schema checks."""

    document: ReadDocument
    draft: ProvenDraft
    check: CompanyReadingCheck
    findings: list[ReadingFinding] = Field(default_factory=list)


def share_range(draft: CompanyReadingDraft, check: CompanyReadingCheck) -> tuple[float | None, float | None]:
    """The smallest and the largest of the four shares the two models gave, each cut to 0 to 100; None without any."""
    shares = [min(max(s, 0.0), 100.0) for s in (draft.share_low_pct, draft.share_high_pct, check.share_low_pct, check.share_high_pct) if s is not None]
    return (min(shares), max(shares)) if shares else (None, None)


def level_of(low: float | None, high: float | None, settings: Settings) -> Level:
    """High from the pure-play threshold, Medium from the significant one, else Low. `Unclear` when the shares lie in two bands,
    when there is none, or when the largest is 0."""
    if low is None or high is None or high == 0:
        return "Unclear"

    def band(pct: float) -> Level:
        if pct >= round(settings.revenue_exposure_pure_play_threshold * 100, 9):
            return "High"
        return "Medium" if pct >= round(SIGNIFICANT_SHARE * 100, 9) else "Low"

    return band(low) if band(low) == band(high) else "Unclear"


def reading_level(stored: StoredReading, settings: Settings) -> Level:
    """`level_of` the shares, `Unclear` when a share still broke a rule of level 1 or 2 after it was asked again (the number is cut, not right)."""
    if any(f.level < 3 and f.field_id in ("cr_share_low_pct", "cr_share_high_pct") for f in stored.findings):
        return "Unclear"
    return level_of(*share_range(stored.draft, stored.check), settings)


# --- which report -------------------------------------------------------------------------------------------------------

_TITLE_PERIOD = re.compile(r"\((?:period )?(\d{4}-\d{2}-\d{2})\)\s*$")
_FROM_YEAR = re.compile(r"\d{4}.*")


def _period_end(doc: SourceDocument) -> str:
    """The date before the closing bracket at the end of the title (SEC filings have the filing date as `fiscal_period`), else
    `fiscal_period` from its first four-digit year on; empty without either."""
    if (in_title := _TITLE_PERIOD.search(doc.title.rstrip())):
        return in_title.group(1)
    in_period = _FROM_YEAR.search(doc.fiscal_period or "")
    return in_period.group(0) if in_period else ""


def newest_report(documents: list[SourceDocument]) -> SourceDocument | None:
    """The newest annual report; without one, the newest of the other documents. Equal periods: the later `published_at`, then `fetched_at`."""
    annual = [d for d in documents if d.doc_type.value in ANNUAL_DOC_TYPES]
    pool = annual or documents
    return max(pool, key=lambda d: (_period_end(d), d.published_at or "", d.fetched_at or ""), default=None)


# --- which passages -----------------------------------------------------------------------------------------------------


def searches(theme: ThemeDefinition) -> list[tuple[str, list[str]]]:
    """The seven neutral questions, each with its keywords, in the order the spec lists them."""
    name = theme.name
    k = list(dict.fromkeys(w for a in theme.activities for w in a.seed_keywords))
    return [
        ("revenue by segment, net sales by reportable segment, total net sales, disaggregation of revenue by product and end market",
         ["net sales", "segment", "revenue", "total"]),
        (f"percentage of total revenues from {name}", ["percent of revenue", "% of total revenue", "approximately", *k]),
        ("consolidated statements of operations and segment note: total operating revenues, sales by product and by segment",
         ["total operating revenues", "total net sales", "sales", *k]),
        ("electricity generation by fuel source: percent from nuclear, coal, natural gas, renewables",
         ["coal", "nuclear", "natural gas", "electric supply", "generation mix"]),
        (f"risk factors: raw material prices, supply chain, permitting, regulation, tariffs, demand for {name}", k),
        (f"growth opportunity from {name}: strategy, investment, capacity expansion, backlog", k),
        (f"how the company manages the risks of {name}: hedging, long-term contracts, supplier diversification, price adjustment, oversight",
         ["hedging", "supply chain", "long-term contracts", "tariffs"]),
    ]


async def find_passages(theme: ThemeDefinition, report: SourceDocument, settings: Settings) -> list[DocumentChunk]:
    rankings = [await asyncio.to_thread(document_evidence, [report], question, words, settings) for question, words in searches(theme)]
    return merge_evidence(rankings, MAX_PASSAGES)


# --- the two calls ------------------------------------------------------------------------------------------------------


def _theme_text(theme: ThemeDefinition) -> str:
    counts = "\n".join(f"- {a.name}: {a.in_scope_description}" for a in theme.activities)
    not_counts = "\n".join(f"- {a.name}: {a.out_of_scope_description}" for a in theme.activities if a.out_of_scope_description)
    return (f"Theme: {theme.name}. {theme.description}\n\nWhat counts as the theme:\n{counts}\n\n"
            f"What does not count:\n{not_counts or '-'}\n{theme.scope}".strip())


_READ = """\
You read passages of one company's annual report for a theme. Report the share of its revenue that belongs to the theme, up to three \
risks and up to three opportunities of the matching business, and what the company says it does about each one.

{theme}

What the numbers mean (each line is a field of the answer, named without its `cr_` prefix):
{fields}

Rules:
- Use only the passages. Never estimate a figure: a share comes from printed figures or it is null, and `calculation` shows the sum.
- share_low_pct counts the fully matching businesses only; share_high_pct counts the partly matching ones in full.
- A risk or opportunity concerns the matching business, not the company in general. At most 3 of each, titles of at most 12 words.
- Every quote is copied word for word from one passage, with that passage's id. `management` is what the company says it does about \
the item; null when the passages are silent."""

_CHECK = """\
You check a draft reading of one company's annual report for a theme against the same passages. First work out the shares yourself from \
the printed figures, then judge the draft: is each risk and opportunity stated in the passages and does it concern the matching business, \
and is each `management` text stated there (for an item without one: are the passages really silent about it)? Is the power from coal \
and gas as printed? Use only the passages.

{theme}"""


def _prompt(company: str, passages: list[DocumentChunk]) -> str:
    return f"Company: {company}\n\nPassages:\n{format_evidence(passages)}"


def _proven(
    draft: CompanyReadingDraft, report: SourceDocument, passages: list[DocumentChunk], fuzzy: float,
) -> ProvenDraft:
    """The draft with, for every quote, whether it stands in a passage the model was shown, and its page."""
    shown = {p.chunk_id: p for p in passages}

    def prove(q: Quote | None) -> dict | None:
        if q is None:
            return None
        claim = Citation(doc_id=report.doc_id, doc_type=report.doc_type, quote=q.quote, passage_id=q.passage_id)
        (cited,) = ground_citations([claim], {report.doc_id: report}, fuzzy, passages=shown)
        return {"quote": cited.quote, "passage_id": cited.passage_id or q.passage_id, "found": cited.grounded, "page": cited.page}

    def item(i: Item) -> dict:
        return i.model_dump() | {"evidence": prove(i.evidence), "management_evidence": prove(i.management_evidence)}

    return ProvenDraft.model_validate(draft.model_dump() | {
        "businesses": [b.model_dump() | {"evidence": prove(b.evidence)} for b in draft.businesses],
        "fossil_power_evidence": prove(draft.fossil_power_evidence),
        "risks": [item(i) for i in draft.risks], "opportunities": [item(i) for i in draft.opportunities]})


def document_url(doc: SourceDocument, documents_dir: Path) -> str | None:
    """Where a person opens the report: the raw address of a file under the documents folder (an upload), else the report's own address.
    Any other local file, such as a cached ESEF package, is not served."""
    if doc.local_path and Path(doc.local_path).resolve().is_relative_to(documents_dir.resolve()):
        return f"/api/documents/{doc.company_id}/{doc.doc_type.value}/{url_quote(Path(doc.local_path).name)}/raw"
    return doc.source_url


NUMBER_FIELDS = ["cr_share_low_pct", "cr_share_high_pct", "cr_fossil_power_pct"]


async def read_passages(
    theme: ThemeDefinition, company: str, report: SourceDocument, passages: list[DocumentChunk], *,
    schema: DataPointSchema, llm: LLMClient, verifier_llm: LLMClient, settings: Settings,
) -> tuple[StoredReading, list[LLMUsage]]:
    """The calls over given passages: the draft (asked once more when a rule of the schema on its numbers is broken), then the check
    of the draft against the same passages."""
    prompt = _prompt(company, passages)
    system = _READ.format(theme=_theme_text(theme), fields=question_lines(schema, NUMBER_FIELDS))
    drafts: list[tuple[CompanyReadingDraft, LLMUsage]] = []

    async def ask(broken: list[str]) -> list[Row]:
        again = "\n\nYour last answer broke these rules; answer again:\n" + "\n".join(f"- {b}" for b in broken) if broken else ""
        drafts.append(await llm.complete_structured(system=system, prompt=prompt + again, output_model=CompanyReadingDraft, max_tokens=MAX_TOKENS))
        last = drafts[-1][0]
        return [Row("company", {"cr_share_low_pct": last.share_low_pct, "cr_share_high_pct": last.share_high_pct, "cr_fossil_power_pct": last.fossil_power_pct})]

    checked = await read_checked(schema, ask)
    draft = drafts[-1][0].model_copy(update={"risks": drafts[-1][0].risks[:MAX_ITEMS], "opportunities": drafts[-1][0].opportunities[:MAX_ITEMS]})
    check, check_usage = await verifier_llm.complete_structured(
        system=_CHECK.format(theme=_theme_text(theme)), prompt=f"{prompt}\n\nDraft:\n{draft.model_dump_json()}",
        output_model=CompanyReadingCheck, max_tokens=MAX_TOKENS)
    proven = await asyncio.to_thread(_proven, draft, report, passages, settings.grounding_fuzzy_threshold)
    stored = StoredReading(
        document=ReadDocument(doc_id=report.doc_id, title=report.title, url=document_url(report, settings.documents_dir)), draft=proven, check=check,
        findings=[ReadingFinding(row=x.row, field_id=x.field_id, rule=x.rule, level=x.level, sentence=x.sentence) for x in checked.findings])
    return stored, [*(usage for _, usage in drafts), check_usage]


def is_in_theme(matches: list[CompanyMatch]) -> bool:
    """A match includes the company, or is unclear with passages a person can read."""
    return any(m.verdict == MatchVerdict.INCLUDE or (m.verdict == MatchVerdict.UNCERTAIN and m.evidence_status == "selected") for m in matches)


async def read_company(
    theme: ThemeDefinition, company: str, documents: list[SourceDocument], matches: list[CompanyMatch], *,
    schema: DataPointSchema, llm: LLMClient, verifier_llm: LLMClient | None, settings: Settings,
) -> tuple[StoredReading | None, list[LLMUsage]]:
    """The company's reading, or None: no report, no passage, or no match that has the company in the theme."""
    report = newest_report(documents)
    if report is None or not is_in_theme(matches):
        return None, []
    passages = await find_passages(theme, report, settings)
    if not passages:
        return None, []
    return await read_passages(theme, company, report, passages, schema=schema, llm=llm, verifier_llm=verifier_llm or llm, settings=settings)
