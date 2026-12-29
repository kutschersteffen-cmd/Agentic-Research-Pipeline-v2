"""The golden set: texts of real companies with labels a person checked, read by the real model and judged by the standard rules."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from arp.domains.argus.involvement import reading
from arp.domains.argus.involvement.collect import with_entailment
from arp.domains.argus.involvement.items import all_items
from arp.domains.argus.involvement.model import Block, Evidence, Passage, RevenueAmount, SearchRecord
from arp.domains.argus.involvement.rules import VerdictRules
from arp.domains.argus.involvement.verdict import VerdictName, verdict_of
from arp.platform.llm.base import LLMClient

Label = Literal["involved", "denied", "not_involved"]


class Case(BaseModel):
    """One line of the cases file: what a collection would read about a company, and the right answer for each activity."""

    company: str
    year: int
    group_revenue: RevenueAmount
    consolidation: RevenueAmount | None = None
    blocks: list[Block]
    passages: dict[str, list[Passage]] = {}  # activity -> what the word search found
    labels: dict[str, Label]


def load_cases(path: Path) -> list[Case]:
    return [Case.model_validate_json(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


async def _verdicts(case: Case, rules: VerdictRules, llm: LLMClient) -> dict[str, VerdictName]:
    activities = [a for a in rules.activities if a.id in case.labels]
    fits = await reading.read_fits(case.company, case.blocks, activities, llm)
    fits = await asyncio.to_thread(with_entailment, fits, case.blocks, activities)
    searches = []
    for a in activities:
        found = case.passages.get(a.id, [])
        passages = await reading.sort_passages(case.company, a, found, llm) if found else []
        searches.append(SearchRecord(activity=a.id, words=a.search_words, documents=1, passages=passages, search_complete=True))
    evidence = Evidence(
        company_id=case.company, year=case.year, collected_at="", group_revenue=case.group_revenue, consolidation=case.consolidation,
        blocks=case.blocks, fits=fits, searches=searches, items=[], activity_hashes={a.id: a.content_hash for a in activities})
    evidence.items = all_items(evidence, [], activities)
    return {a.id: verdict_of(evidence, a, rules).verdict for a in activities}


async def score(cases: list[Case], rules: VerdictRules, llm: LLMClient) -> tuple[list[str], bool]:
    """The lines to print, and whether the run passes: no involved pair is called not involved, and at least 90 % of the
    denied pairs are found."""
    pairs: list[tuple[str, Label, VerdictName]] = []
    for case in cases:
        verdicts = await _verdicts(case, rules, llm)
        pairs += [(f"{case.company}, {activity}", label, verdicts[activity]) for activity, label in case.labels.items()]
    wrong = [f"wrong: {name} is involved, verdict {verdict}" for name, label, verdict in pairs if label == "involved" and verdict.startswith("not_involved")]
    denied = [verdict for _, label, verdict in pairs if label == "denied"]
    stated = denied.count("not_involved_stated")
    others = [verdict for _, label, verdict in pairs if label != "involved"]
    lines = [*wrong, f"denied: {stated} of {len(denied)} denied pairs", f"derived: {others.count('not_involved_derived')} of {len(others)} not-involved pairs"]
    return lines, not wrong and stated >= 0.9 * len(denied)
