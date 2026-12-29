"""The agent of a research folder: writes one step after the other and stops where a person has to approve.

The order is fixed in `folder.py`; the model only fills in a step. Whatever it writes goes through the same checks as a person's input.
A refused answer goes back to the model with the fault, at most twice. The check gets `check_brief` and its own model."""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from arp.core.valuation.request import CashFlowEffect, CompanyFigures, ValueCompanyRequest
from arp.domains.rd_lab.research_folder import drafts, rules
from arp.domains.rd_lab.research_folder.contents import (
    Assumptions,
    CompanyCase,
    CounterEvidence,
    FilingExtract,
    Finding,
    Findings,
    Question,
    Recalculated,
    Source,
    Sources,
)
from arp.domains.rd_lab.research_folder.folder import ResearchFolder, Step, check_brief, state_of, step_to_run
from arp.domains.rd_lab.research_folder.store import ResearchFolderStore
from arp.domains.rd_lab.research_folder.studies import Study
from arp.platform.llm.base import LLMClient

ATTEMPTS = 3
MOST_SOURCES = 12
_CHECK_TOKENS = 32_768  # the check thinks long: with the default its answer was cut off twice, and each cut answer is paid for
_FENCE = re.compile(r"^\s*```\w*\s*$", re.MULTILINE)  # models like to wrap code in Markdown
T = TypeVar("T", bound=BaseModel)
Content = dict[str, Any]


class Stopped(RuntimeError):
    """The agent cannot go on without a person; the text says what is needed."""


class CodeFailed(RuntimeError):
    """The checker's code did not run; the text is its error."""


@dataclass(frozen=True)
class Tools:
    """Everything the agent reaches outside its folder."""

    model: LLMClient
    model_name: str
    checker: LLMClient
    checker_name: str
    search: Callable[[list[str]], Awaitable[list[Study]]]
    figures: Callable[[str], Awaitable[tuple[CompanyFigures, list[str]]]]  # with where they come from; raises when there are none
    filing: Callable[[str, list[str]], Awaitable[FilingExtract | None]]  # what a company's annual report says about these words
    run_code: Callable[[str], Awaitable[Any]]  # the RESULT of Python code in the sandbox; raises CodeFailed


async def work(store: ResearchFolderStore, folder_id: str, tools: Tools) -> str:
    """Writes steps until a person is needed; returns why it stopped."""
    while (step := step_to_run(folder := store.get(folder_id))) is not None:
        store.run_reached(folder_id, step)
        version = folder.steps[step].version if step in folder.steps else 0
        if step == "calculation":
            folder = store.calculate(folder_id, version, "ARP")
        else:
            folder = await _write(store, folder, step, version, tools)
        if state_of(folder, step) == "problem":
            return "The check found something. Correct the assumptions, or run the check again."
        if step_to_run(folder) == step:
            raise Stopped(f"The agent wrote {step}, but it is still not complete.")
    waiting = next((s for s in folder.steps if state_of(folder, s) == "to_approve"), None)
    return f"Please approve: {waiting}." if waiting else "The folder is complete."


async def _write(store: ResearchFolderStore, folder: ResearchFolder, step: Step, version: int, tools: Tools) -> ResearchFolder:
    by = f"agent ({tools.checker_name if step == 'check' else tools.model_name})"
    faults = ""
    for _ in range(ATTEMPTS):
        try:
            content = await _DRAFTS[step](folder, tools, faults)
            return store.save(folder.folder_id, step, content, version, by)
        except (rules.NotAccepted, ValidationError) as exc:
            faults = str(exc)[:2000]
    raise Stopped(f"The agent could not write {step}: {faults}")


async def _ask(model: LLMClient, system: str, prompt: str, faults: str, shape: type[T], max_tokens: int = 8192) -> T:
    answer, _ = await model.complete_structured(
        system=system, prompt=drafts.with_faults(prompt, faults), output_model=shape, max_tokens=max_tokens)
    return answer


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _question(folder: ResearchFolder) -> Question:
    return rules.read(folder, "question", Question)


def _asked(question: Question) -> str:
    return f"Question: {question.question}\nCompanies: {', '.join(question.companies)}\nPlan: {question.plan or 'none yet'}"


async def _plan(folder: ResearchFolder, tools: Tools, faults: str) -> Content:
    question = _question(folder)
    answer = await _ask(tools.model, drafts.PLAN, _asked(question), faults, drafts.PlanDraft)
    if not answer.plan.strip() or not answer.searches:
        raise rules.NotAccepted("the plan or the searches are empty")
    return question.model_dump(mode="json") | {
        "plan": answer.plan, "searches": answer.searches[:6], "counter_searches": answer.counter_searches[:3],
        "filing_words": answer.filing_words[:8]}


async def _sources(folder: ResearchFolder, tools: Tools, faults: str) -> Content:
    question = _question(folder)
    if not question.searches:
        raise Stopped("The question names no searches. Add some, or add the sources yourself.")
    found = await tools.search(question.searches)
    if not found:
        raise Stopped("No study was found. Change the searches in the question, or add the sources yourself.")
    prompt = f"{_asked(question)}\n\n{_numbered(found)}"
    answer = await _ask(tools.model, drafts.SOURCES, prompt, faults, drafts.SourcesDraft)
    chosen = {c.number: c.why for c in answer.chosen if 1 <= c.number <= len(found)}
    if not chosen:
        raise Stopped(f"None of the {len(found)} studies found fits. Change the searches in the question, or add the sources yourself.")
    sources = [
        Source(id=f"s{place}", title=(study := found[number - 1]).title, authors=study.authors, year=study.year, url=study.url,
               text=study.abstract, abstract_only=True, why=why[:1000])
        for place, (number, why) in enumerate(list(chosen.items())[:MOST_SOURCES], start=1)
    ]
    return Sources(sources=sources).model_dump(mode="json")


def _numbered(studies: list[Study]) -> str:
    return "\n\n".join(drafts.study_block(n, s.title, s.year, s.abstract) for n, s in enumerate(studies, start=1))


async def _findings(folder: ResearchFolder, tools: Tools, faults: str) -> Content:
    question, sources = _question(folder), rules.read(folder, "sources", Sources)
    read = await asyncio.gather(*(_read_study(question, s, tools, faults) for s in sources.sources))
    kept, left_out = [], []
    for source, (found, nothing) in zip(sources.sources, read, strict=True):
        if not found:
            left_out.append(f"{source.id}: no finding. {nothing}")
        for number, draft in enumerate(found, start=1):
            name = f"{source.id}-{number}"
            try:
                finding = Finding(id=name, source_id=source.id, **draft.model_dump())
            except ValidationError as exc:
                left_out.append(f"{name}: {exc.errors()[0]['msg']}")
                continue
            if fault := rules.unproven([finding], sources):
                left_out += fault
            else:
                kept.append(finding)
    if not kept:
        raise Stopped("No finding could be shown with a word-for-word quote. Add sources that state a result, best with their full text.")
    return Findings(findings=kept, left_out=left_out).model_dump(mode="json")


async def _read_study(question: Question, source: Source, tools: Tools, faults: str) -> tuple[list[drafts.FindingDraft], str]:
    """The findings of one study, or why it has none. A study without one is read a second time: the person approved it for a reason."""
    prompt = f"{_asked(question)}\n\n{drafts.study_block(1, source.title, source.year, source.text)}"
    answer = await _ask(tools.model, drafts.FINDINGS, prompt, faults, drafts.FindingsDraft)
    if not answer.findings:
        again = f"{prompt}\n\n{drafts.SECOND_READING}\nWhy it was chosen: {source.why or 'not said'}"
        answer = await _ask(tools.model, drafts.FINDINGS, again, faults, drafts.FindingsDraft)
    return answer.findings, answer.nothing_because


async def _assumptions(folder: ResearchFolder, tools: Tools, faults: str) -> Content:
    question = _question(folder)
    given = {g.company: g for g in question.figures}
    cases = []
    for company in question.companies:
        if company in given:
            figures, notes = given[company].figures, [f"Figures given by a person: {given[company].source}"]
        else:
            figures, notes = await tools.figures(company)
        filing = await tools.filing(company, question.filing_words) if question.filing_words else None
        if filing is None:
            notes = [*notes, "No passage of an annual report was found for this question."]
        cases.append(await _case(folder, question, company, figures, notes, filing, tools, faults))
    return Assumptions(cases=cases).model_dump(mode="json")


async def _case(
    folder: ResearchFolder, question: Question, company: str, figures: CompanyFigures, notes: list[str], filing: FilingExtract | None,
    tools: Tools, faults: str,
) -> CompanyCase:  # fmt: skip
    prompt = (f"{_asked(question)}\n\nCompany: {company}\nFigures: {_json(figures.model_dump(exclude_none=True))}\nAbout the figures: "
              f"{' '.join(notes)}\n\nFindings: {_json(folder.steps['findings'].content['findings'])}"
              f"\n\n{drafts.filing_block(filing.title, filing.text) if filing else 'No passage of an annual report was found.'}")
    answer = await _ask(tools.model, drafts.CASE, prompt, faults, drafts.CaseDraft)
    valuation = ValueCompanyRequest(
        figures=figures, revenue_growth_pct=answer.revenue_growth_pct, terminal_growth_pct=answer.terminal_growth_pct,
        wacc_pct=answer.wacc_pct, effects=[_effect(e) for e in answer.effects])
    return CompanyCase(company=company, valuation=valuation, notes=[*notes, *(r for r in answer.reasons if r.strip())][:30],
                       filing=filing and filing.model_copy(update={"quotes": [q for q in answer.filing_quotes if q.strip()][:10]}))


def _effect(draft: drafts.EffectDraft) -> CashFlowEffect:
    return CashFlowEffect(
        **draft.model_dump(exclude={"change_low", "change_high", "finding"}), change_range=(draft.change_low, draft.change_high),
        basis="evidence" if draft.finding else "assumption", source=draft.finding)


async def _check(folder: ResearchFolder, tools: Tools, faults: str) -> Content:
    question, brief = _question(folder), check_brief(folder)
    known = {s["url"] for s in brief["sources"]["sources"]}
    against = [s for s in await tools.search(question.counter_searches) if s.url not in known] if question.counter_searches else []
    prompt = (f"{_asked(question)}\n\nFindings: {_json(brief['findings']['findings'])}\n\nAssumptions: {_json(_without_filings(brief['assumptions']))}"
              f"\n\n{_filings(brief['assumptions'])}"
              f"\n\nStudies that may speak against it:\n{_numbered(against) or 'none found'}{_settled(folder)}")
    answer = await _ask(tools.checker, drafts.CHECK, prompt, faults, drafts.CheckDraft, _CHECK_TOKENS)
    cases = _json(brief["assumptions"]["cases"])
    try:
        result = await tools.run_code(f"import json\nCASES = json.loads({cases!r})\n{_FENCE.sub('', answer.code)}")
        companies = [Recalculated(**{k: row[k] for k in Recalculated.model_fields}) for row in result]
    except (CodeFailed, TypeError, KeyError) as exc:
        raise rules.NotAccepted(f"the code gave no usable RESULT: {exc}") from exc
    evidence = [CounterEvidence(claim=c.claim, url=against[c.number - 1].url) for c in answer.counter_evidence if 1 <= c.number <= len(against)]
    return {"checked_with": tools.checker_name, "companies": [c.model_dump() for c in companies], "objections": answer.objections,
            "remarks": answer.remarks, "counter_evidence": [e.model_dump() for e in evidence]}


def _without_filings(assumptions: Content) -> Content:
    return {"cases": [{k: v for k, v in case.items() if k != "filing"} for case in assumptions["cases"]]}


def _filings(assumptions: Content) -> str:
    read = [case["filing"] for case in assumptions["cases"] if case.get("filing")]
    return "\n\n".join(drafts.filing_block(f["title"], f["text"]) for f in read) or "No annual report was read."


def _settled(folder: ResearchFolder) -> str:
    settled = folder.steps["check"].overruled if "check" in folder.steps else []
    lines = "\n".join(f"- {o.objection}\n  Decision: {o.reason}" for o in settled)
    return f"\n\nA person has already decided on these objections. Do not raise them again:\n{lines}" if settled else ""


async def _report(folder: ResearchFolder, tools: Tools, faults: str) -> Content:
    sources = rules.read(folder, "sources", Sources).sources
    titles = "\n".join(f"{s.id}: {s.authors} ({s.year}): {s.title}" for s in sources)
    answer = await _ask(tools.model, drafts.REPORT, f"Folder: {_json(rules.held_by(folder))}\n\nStudies:\n{titles}", faults, drafts.ReportDraft)
    abstracts = [f"Read only as an abstract: {', '.join(s.id for s in sources if s.abstract_only)}."] if any(s.abstract_only for s in sources) else []
    return {"text": answer.text, "limits": [*abstracts, *answer.limits][:30]}


_DRAFTS: dict[Step, Callable[[ResearchFolder, Tools, str], Awaitable[Content]]] = {
    "question": _plan, "sources": _sources, "findings": _findings, "assumptions": _assumptions, "check": _check, "report": _report,
}  # fmt: skip
