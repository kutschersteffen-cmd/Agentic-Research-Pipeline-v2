"""Golden set for the company reading (spec theme-company-reading, AC-31): does the real model read stored passages the way a person did.
Run by hand only; each run costs money and needs the owner's yes."""

from __future__ import annotations

import asyncio
from pathlib import Path

from pydantic import BaseModel

from arp.config import Settings
from arp.platform.cost_tracker import estimate_cost_usd
from arp.platform.hooks import get_schema
from arp.platform.llm.base import LLMClient
from arp.research.company_reading import Level, Proven, StoredReading, level_of, read_passages, share_range
from arp.schemas.common import DocType, DocumentChunk, SourceDocument
from arp.schemas.thematic import ThemeDefinition

MAX_WRONG, MAX_UNCLEAR, MIN_QUOTES_FOUND, MIN_ITEMS_ACCEPTED = 1, 5, 0.9, 0.8


class Passage(BaseModel):
    passage_id: str
    text: str
    page: int | None = None


class ReadingCase(BaseModel):
    """One line of the cases file: the company, the theme, the passages the searches found, and the level a person read."""

    company: str
    theme: ThemeDefinition
    passages: list[Passage]
    level: Level


class CaseResult(BaseModel):
    company: str
    expected: Level
    got: Level
    quotes: int
    quotes_found: int
    items: int
    items_accepted: int
    cost_usd: float


class ReadingReport(BaseModel):
    results: list[CaseResult]

    @property
    def wrong(self) -> int:
        return sum(r.got not in ("Unclear", r.expected) for r in self.results)  # decided, and not as the person read it

    @property
    def unclear(self) -> int:
        return sum(r.got == "Unclear" for r in self.results)

    @property
    def quotes_found(self) -> float:
        return sum(r.quotes_found for r in self.results) / max(sum(r.quotes for r in self.results), 1)

    @property
    def items_accepted(self) -> float:
        return sum(r.items_accepted for r in self.results) / max(sum(r.items for r in self.results), 1)

    @property
    def cost_usd(self) -> float:
        return sum(r.cost_usd for r in self.results)

    @property
    def ok(self) -> bool:
        return bool(self.results) and (
            self.wrong <= MAX_WRONG and self.unclear <= MAX_UNCLEAR and self.quotes_found >= MIN_QUOTES_FOUND and self.items_accepted >= MIN_ITEMS_ACCEPTED)


def load_cases(path: Path) -> list[ReadingCase]:
    return [ReadingCase.model_validate_json(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _report_of(case: ReadingCase) -> tuple[SourceDocument, list[DocumentChunk]]:
    """The passages as one document, so their quotes can be found in it."""
    text, chunks = "", []
    for p in case.passages:
        chunks.append(DocumentChunk(chunk_id=p.passage_id, doc_id="case", company_id=case.company, doc_type=DocType.ANNUAL_REPORT, page=p.page,
                                    text=p.text, char_start=len(text), char_end=len(text) + len(p.text)))
        text += p.text + "\n\n"
    document = SourceDocument(doc_id="case", company_id=case.company, doc_type=DocType.ANNUAL_REPORT, title=case.company, full_text=text)
    return document, chunks


def _quotes(stored: StoredReading) -> list[Proven]:
    d = stored.draft
    items = [*d.risks, *d.opportunities]
    return [q for q in (*(b.evidence for b in d.businesses), d.fossil_power_evidence, *(i.evidence for i in items), *(i.management_evidence for i in items)) if q]


def _result(case: ReadingCase, stored: StoredReading, cost: float, settings: Settings) -> CaseResult:
    quotes = _quotes(stored)
    items = len(stored.draft.risks) + len(stored.draft.opportunities)
    drafted = {("risk", i) for i in range(len(stored.draft.risks))} | {("opportunity", i) for i in range(len(stored.draft.opportunities))}
    accepted = len({(c.kind, c.index) for c in stored.check.items if c.supported} & drafted)  # per draft item, as the reading shows them
    return CaseResult(
        company=case.company, expected=case.level, got=level_of(*share_range(stored.draft, stored.check), settings), quotes=len(quotes),
        quotes_found=sum(q.found for q in quotes), items=items, items_accepted=accepted, cost_usd=cost)


async def run_company_reading(cases: list[ReadingCase], llm: LLMClient, verifier_llm: LLMClient, settings: Settings) -> ReadingReport:
    limit = asyncio.Semaphore(settings.max_concurrent_llm_calls)

    async def one(case: ReadingCase) -> CaseResult:
        report, chunks = _report_of(case)
        async with limit:
            stored, usages = await read_passages(case.theme, case.company, report, chunks, schema=get_schema("company_reading"), llm=llm, verifier_llm=verifier_llm, settings=settings)
        cost = sum(estimate_cost_usd(u.model or settings.llm_model, u) for u in usages)
        return _result(case, stored, cost, settings)

    return ReadingReport(results=list(await asyncio.gather(*map(one, cases))))
