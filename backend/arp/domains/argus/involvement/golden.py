"""The golden set: texts of real companies with labels a person checked, read by the real model and judged by the standard rules."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from arp.domains.argus.involvement import reading
from arp.domains.argus.involvement.collect import with_entailment
from arp.domains.argus.involvement.items import all_items
from arp.domains.argus.involvement.model import Block, Evidence, RevenueAmount, SearchPassage, SearchRecord
from arp.domains.argus.involvement.rules import VerdictRules
from arp.domains.argus.involvement.verdict import VerdictName, verdict_of
from arp.platform.llm.base import LLMClient
from arp.schemas.datapoints import DataPointSchema

Label = Literal["involved", "denied", "not_involved"]
Expected = Literal["stated", "not stated", "unlikely"]


class Case(BaseModel):
    """One line of the cases file: what a collection would read about a company, and the right answer for each activity."""

    company: str
    year: int
    group_revenue: RevenueAmount
    consolidation: RevenueAmount | None = None
    blocks: list[Block]
    passages: dict[str, list[SearchPassage]] = {}  # activity -> what the word search found
    labels: dict[str, Label] = {}
    answers: dict[str, dict[str, Expected]] = {}  # block -> activity -> what the model must say about this text


def load_cases(path: Path) -> list[Case]:
    return [Case.model_validate_json(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


async def _read(case: Case, rules: VerdictRules, llm: LLMClient, schema: DataPointSchema) -> tuple[dict[str, VerdictName], list[str]]:
    """The verdict of each activity, and each answer about a text that is not the expected one."""
    activities = [a for a in rules.activities if a.id in {*case.labels, *(i for wanted in case.answers.values() for i in wanted)}]
    fits = await reading.read_fits(case.company, case.blocks, activities, llm, schema)
    fits = await asyncio.to_thread(with_entailment, fits, case.blocks, activities)
    searches = []
    for a in activities:
        found = case.passages.get(a.id, [])
        passages = await reading.sort_passages(case.company, a, found, llm, schema) if found else []
        searches.append(SearchRecord(activity=a.id, words=a.search_words, documents=1, passages=passages, search_complete=True))
    evidence = Evidence(
        company_id=case.company, year=case.year, collected_at="", group_revenue=case.group_revenue, consolidation=case.consolidation,
        blocks=case.blocks, fits=fits, searches=searches, items=[], activity_hashes={a.id: a.content_hash for a in activities})
    evidence.items = all_items(evidence, [], activities)
    said = {(f.block, f.activity): f.answer for f in fits}
    wrong = [f"wrong: {case.company}, {block}, {activity} is {said[block, activity]}, expected {expected}"
             for block, wanted in case.answers.items() for activity, expected in wanted.items()
             if not (said[block, activity] != "stated" if expected == "not stated" else said[block, activity] == expected)]
    return {a.id: verdict_of(evidence, a, rules).verdict for a in activities}, wrong


async def score(cases: list[Case], rules: VerdictRules, llm: LLMClient, schema: DataPointSchema) -> tuple[list[str], bool]:
    """The lines to print, and whether the run passes: no involved pair is called not involved, every text gets the expected
    answer, and at least 90 % of the denied pairs are found."""
    wrong: list[str] = []
    pairs: list[tuple[str, Label, VerdictName]] = []
    for case in cases:
        verdicts, wrong_answers = await _read(case, rules, llm, schema)
        wrong += wrong_answers
        pairs += [(f"{case.company}, {activity}", label, verdicts[activity]) for activity, label in case.labels.items()]
    wrong += [f"wrong: {name} is involved, verdict {verdict}" for name, label, verdict in pairs if label == "involved" and verdict.startswith("not_involved")]
    denied = [verdict for _, label, verdict in pairs if label == "denied"]
    stated = denied.count("not_involved_stated")
    others = [verdict for _, label, verdict in pairs if label != "involved"]
    lines = [*wrong, f"denied: {stated} of {len(denied)} denied pairs", f"derived: {others.count('not_involved_derived')} of {len(others)} not-involved pairs"]
    return lines, not wrong and stated >= 0.9 * len(denied)
