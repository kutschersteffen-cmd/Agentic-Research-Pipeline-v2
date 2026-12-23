"""Golden set for the questions formula rules ask the report: does the real model answer them as a person did."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from arp.config import Settings
from arp.extraction.rule_questions import ask_report
from arp.platform.llm.base import LLMClient
from arp.schemas.common import DocType, SourceDocument


class QuestionCase(BaseModel):
    document: str  # a text file, relative to the cases file
    company: str
    question: str
    answer: Literal["yes", "no", "unclear"]


async def run_rule_questions(cases_path: Path, llm: LLMClient, settings: Settings) -> list[tuple[QuestionCase, str]]:
    """Each case with the answer that would count in a run: `unclear` also for one without a quote from the report."""
    cases = [QuestionCase.model_validate_json(line) for line in cases_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    limit = asyncio.Semaphore(settings.max_concurrent_llm_calls)

    async def answered(case: QuestionCase) -> tuple[QuestionCase, str]:
        text = (cases_path.parent / case.document).read_text(encoding="utf-8")
        report = SourceDocument(company_id=case.company, doc_id=case.document, doc_type=DocType.ANNUAL_REPORT, title=case.company, full_text=text)
        async with limit:
            answer, _ = await ask_report(case.question, case.company, [report], llm, settings)
        return case, answer.answer if answer else "unclear"

    return await asyncio.gather(*map(answered, cases))
