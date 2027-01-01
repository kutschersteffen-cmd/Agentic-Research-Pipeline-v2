"""The questions formula rules ask the report (spec rule-formulas, "Questions to the report"): `answer("Is the exit firm?")`.

A question is put to the model only when a rule's result depends on it, once per period and wording for a company, and an answer
counts only with a quote that stands in a passage the model was shown. Everything else leaves the question without an answer."""

from __future__ import annotations

import asyncio
import logging
from typing import Literal

from pydantic import BaseModel, Field

from arp.checks.rules import question_to_ask
from arp.checks.types import CheckContext
from arp.config import Settings
from arp.extraction.extractor_agent import format_evidence
from arp.extraction.field_graph import document_evidence
from arp.grounding import cited_document, ground_citations
from arp.job_runtime.step_tally import record_call_cost
from arp.platform.cost_tracker import estimate_cost_usd
from arp.platform.llm.base import LLMClient, LLMUsage
from arp.schemas.common import Citation, DocumentChunk, SourceDocument
from arp.schemas.datapoints import ExtractedField, RuleQuestionAnswer
from arp.schemas.rules import FormulaRule

logger = logging.getLogger(__name__)

_PROMPT = """\
You answer one question about a company from passages of its reports. The answer decides whether a check rule is kept, so be strict.

answer "yes" when the passages clearly say so, and "no" when they clearly say the opposite or clearly describe something else than what \
the question asks for (a plan or an ambition is not a firm commitment). answer "unclear" when the passages do not settle the question; \
never fill a gap with what you know about the company or what is usual. When a period is named, a change, a figure or an event in the \
question is one of that period.

quote: the whole sentence or table row that decides it, copied word for word from one passage, with every "not" and every condition in \
it. Never shorten it with "..." and never join two places. Empty for "unclear"."""


class RuleAnswer(BaseModel):
    """What the model answers."""

    answer: Literal["yes", "no", "unclear"]
    quote: str = Field(default="", description="Word for word from one passage; empty for unclear.")


def _whole_words(text: str, cited: Citation) -> bool:
    """Whether the quote begins and ends where a word of the text does."""
    return not any(text[at - 1 : at + 1].isalnum() and 0 < at < len(text) for at in (cited.char_start, cited.char_end))


def _with_place(question: str, said: RuleAnswer, passages: list[DocumentChunk], documents: list[SourceDocument], fuzzy: float) -> RuleQuestionAnswer | None:
    """The answer with the page and document of its quote; None for `unclear` and for a quote that stands in no passage.

    An approximate match does not count: the word that differs may be a "not". Nor does a single word, which stands anywhere, or a part of
    one ("able to exit" in "unable to exit")."""
    if said.answer == "unclear" or len(said.quote.split()) < 2:
        return None
    by_id = {d.doc_id: d for d in documents}
    shown = {p.chunk_id: p for p in passages}
    for doc_id in dict.fromkeys(p.doc_id for p in passages):
        claim = Citation(doc_id=doc_id, doc_type=by_id[doc_id].doc_type, quote=said.quote)
        (cited,) = ground_citations([claim], by_id, fuzzy, passages=shown)
        if cited.match_method in ("exact", "normalised") and _whole_words(by_id[doc_id].full_text, cited):
            return RuleQuestionAnswer(question=question, answer=said.answer, quote=said.quote, page=cited.page, document=by_id[doc_id].title,
                                      src=cited_document(cited.model_dump())[1])  # fmt: skip
    return None


async def ask_report(
    question: str, company_name: str, documents: list[SourceDocument], llm: LLMClient, settings: Settings, period_end: str | None = None
) -> tuple[RuleQuestionAnswer | None, LLMUsage | None]:
    """The report's answer, or None. No passage about the question: the model is not asked."""
    passages = await asyncio.to_thread(document_evidence, documents, question, [], settings) if documents else []
    if not passages:
        return None, None
    period = f"Period: the one that ends on {period_end}\n\n" if period_end else ""
    prompt = f"Company: {company_name}\n\n{period}Question: {question}\n\nPassages:\n{format_evidence(passages)}"
    said, usage = await llm.complete_structured(system=_PROMPT, prompt=prompt, output_model=RuleAnswer)
    return await asyncio.to_thread(_with_place, question, said, passages, documents, settings.grounding_fuzzy_threshold), usage


class _Questions:
    """One company's questions in a run: each is asked once per period and wording, however many rules ask it."""

    def __init__(self, ctx: CheckContext, documents: list[SourceDocument], llm: LLMClient, settings: Settings, limit: asyncio.Semaphore) -> None:
        self.ctx, self.documents, self.llm, self.settings, self.limit = ctx, documents, llm, settings, limit
        self.usages: list[LLMUsage] = []
        self._asked: dict[tuple[str | None, str], asyncio.Task[RuleQuestionAnswer | None]] = {}

    def _documents_for(self, period_end: str | None) -> list[SourceDocument]:
        """The documents that report the period; all of them when the period is unknown or none names it."""
        return [d for d in self.documents if d.period_plan and period_end in d.period_plan.planned] or self.documents

    async def _answer(self, period_end: str | None, question: str) -> RuleQuestionAnswer | None:
        try:
            async with self.limit:
                documents = self._documents_for(period_end)
                answer, usage = await ask_report(question, self.ctx.company.name, documents, self.llm, self.settings, period_end)
        except Exception as exc:  # noqa: BLE001 -- the rule is then not checked, and the run goes on
            logger.warning("the question %r got no answer: %s", question, exc)
            return None
        if usage:
            self.usages.append(usage)
            record_call_cost(estimate_cost_usd(usage.model or self.settings.llm_model, usage))
        return answer

    async def settle(self, rule: FormulaRule, row: ExtractedField) -> None:
        """Asks one question after the other until the rule has a result on this row or nothing is left to ask."""
        asked: set[str] = set()
        while question := question_to_ask(rule, row, self.ctx, asked):
            asked.add(question)
            key = (row.period_end, question)
            if key not in self._asked:
                self._asked[key] = asyncio.create_task(self._answer(*key))
            if answer := await self._asked[key]:
                self.ctx.answers[key] = answer


async def answer_questions(
    ctx: CheckContext, documents: list[SourceDocument], llm: LLMClient, settings: Settings, limit: asyncio.Semaphore
) -> list[LLMUsage]:
    """Puts into `ctx.answers` what the formula rules on `ctx.record_fields` need to know from the company's `documents`."""
    rules = {f.field_id: [r for r in f.rules if isinstance(r, FormulaRule) and r.questions()] for f in ctx.schema.fields}
    questions = _Questions(ctx, documents, llm, settings, limit)
    await asyncio.gather(*(questions.settle(rule, row) for row in ctx.record_fields for rule in rules.get(row.field_id, [])))
    return questions.usages
