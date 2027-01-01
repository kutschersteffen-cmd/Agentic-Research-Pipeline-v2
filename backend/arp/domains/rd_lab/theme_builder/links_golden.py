"""Golden set for the types of link (spec theme-lab-link-types, AC-36): does the real model name the links of a company to a theme the way a person did.
Run by hand only; each run costs money and needs the owner's yes."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from pydantic import BaseModel

from arp.config import Settings
from arp.domains.rd_lab.theme_builder.reading_golden import Passage, _report_of
from arp.platform.cost_tracker import estimate_cost_usd
from arp.platform.hooks import get_schema
from arp.platform.llm.base import LLMClient
from arp.research.company_links import LinkType, read_passages
from arp.schemas.thematic import ThemeDefinition


class LinksCase(BaseModel):
    """One company of the cases file: the theme, the passages the searches found and the types of link a person read."""

    company: str
    theme: ThemeDefinition
    passages: list[Passage]
    types: list[LinkType]


class LinksResult(BaseModel):
    company: str
    expected: list[str]
    got: list[str]  # the types of the links whose quote was found
    cost_usd: float

    @property
    def right(self) -> bool:
        return set(self.expected) == set(self.got)


class LinksReport(BaseModel):
    results: list[LinksResult]

    @property
    def score(self) -> float:
        """The share of companies whose set of types is exactly right."""
        return sum(r.right for r in self.results) / len(self.results) if self.results else 0.0

    @property
    def cost_usd(self) -> float:
        return sum(r.cost_usd for r in self.results)


def load_cases(path: Path) -> list[LinksCase]:
    """The cases file is a JSON list with one case per company."""
    return [LinksCase.model_validate(case) for case in json.loads(path.read_text(encoding="utf-8"))]


async def run_links(cases: list[LinksCase], llm: LLMClient, settings: Settings) -> LinksReport:
    limit = asyncio.Semaphore(settings.max_concurrent_llm_calls)

    async def one(case: LinksCase) -> LinksResult:
        document, chunks = _report_of(case)  # the passages as one document, so their quotes can be found in it
        async with limit:
            stored, usages = await read_passages(case.theme, case.company, chunks, {document.doc_id: document}, schema=get_schema("company_link_type"), llm=llm, settings=settings)
        cost = sum(estimate_cost_usd(u.model or settings.llm_model, u) for u in usages)
        return LinksResult(company=case.company, expected=sorted(case.types), got=sorted({x.type for x in stored.links if x.evidence.found}), cost_usd=cost)

    return LinksReport(results=list(await asyncio.gather(*map(one, cases))))
