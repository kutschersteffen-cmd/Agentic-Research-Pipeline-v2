"""What code checks before a step is stored: quotes stand in the source, evidence points at a finding, the second calculation
agrees with the first, and the report states no number that the folder does not hold."""

from __future__ import annotations

import re
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from arp.agent.narrative_check import unverified_numbers
from arp.core.errors import ClientInputError
from arp.core.valuation.company_value import value_company
from arp.domains.rd_lab.research_folder.contents import (
    Assumptions,
    Calculation,
    Check,
    CompanyResult,
    Finding,
    Findings,
    GivenFigures,
    Question,
    Report,
    Sources,
)
from arp.domains.rd_lab.research_folder.folder import OBJECTION, ResearchFolder, Step
from arp.grounding import is_grounded

CONTENTS: dict[Step, type[BaseModel]] = {
    "question": Question, "sources": Sources, "findings": Findings, "assumptions": Assumptions, "check": Check, "report": Report,
}  # fmt: skip
TOLERANCE = 0.005  # of the company value
WORD_FOR_WORD = 1.01  # above any likeness: only spaces, dashes and quotation marks may differ
_NUMBER = re.compile(r"(?<![\w.,])(?:\d+(?:[.,]\d+)*|\.\d+)")  # not the 2 of CO2
_THOUSANDS = re.compile(r"[1-9]\d{0,2}(?:,\d{3})+(?:\.\d+)?")
T = TypeVar("T", bound=BaseModel)


class NotAccepted(ClientInputError):
    status_code = 422


def parse(step: Step, content: dict[str, Any]) -> BaseModel:
    if step not in CONTENTS:
        raise NotAccepted(f"{step} is written by code, not by hand")
    try:
        return CONTENTS[step].model_validate(content)
    except ValidationError as exc:
        raise NotAccepted("; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:10])) from exc


def problems_of(folder: ResearchFolder, content: BaseModel) -> list[str]:
    """Refuses content that breaks a rule; returns what a stored check has to show, such as a second result that differs."""
    match content:
        case Sources():
            _refuse(_twice([s.id for s in content.sources]))
        case Findings():
            _refuse(_twice([f.id for f in content.findings]) + unproven(content.findings, read(folder, "sources", Sources)))
        case Assumptions():
            _refuse(_wrong_cases(content, read(folder, "question", Question), read(folder, "findings", Findings)))
        case Check():
            return _differences(content, read(folder, "calculation", Calculation))
        case Report():
            _refuse(_unknown_numbers(content, folder))
    return []


def read(folder: ResearchFolder, step: Step, model: type[T]) -> T:
    return model.model_validate(folder.steps[step].content)


def question_with(folder: ResearchFolder, given: GivenFigures) -> Question:
    """The folder's question with these figures for their company, in place of any it had."""
    if "question" not in folder.steps or given.company not in (question := read(folder, "question", Question)).companies:
        raise NotAccepted(f"{given.company} is not in the question")
    others = [g for g in question.figures if g.company != given.company]
    return question.model_copy(update={"figures": [*others, given]})


def calculate(folder: ResearchFolder) -> Calculation:
    cases = read(folder, "assumptions", Assumptions).cases
    return Calculation(results=[CompanyResult(company=c.company, answer=value_company(c.valuation)) for c in cases])


def _refuse(faults: list[str]) -> None:
    if faults:
        raise NotAccepted("; ".join(faults[:10]))


def _twice(names: list[str]) -> list[str]:
    return [f"{name} appears twice" for name in sorted({n for n in names if names.count(n) > 1})]


def unproven(findings: list[Finding], sources: Sources) -> list[str]:
    texts = {s.id: s.text for s in sources.sources}
    faults = []
    for finding in findings:
        if finding.source_id not in texts:
            faults.append(f"{finding.id}: there is no approved source {finding.source_id}")
        elif not is_grounded(finding.quote, texts[finding.source_id], WORD_FOR_WORD):
            faults.append(f"{finding.id}: the quote does not stand in {finding.source_id}")
        elif finding.size is not None and abs(finding.size) not in numbers_in(finding.quote):
            faults.append(f"{finding.id}: the quote does not state {finding.size:g}")
    return faults


def numbers_in(text: str) -> set[float]:
    """The numbers a text states, without their sign: "1,234.5" is 1234.5, "0,35" and ".35" are 0.35."""
    found = set()
    for written in _NUMBER.findall(text):
        plain = written.replace(",", "") if _THOUSANDS.fullmatch(written) else written.replace(",", ".")
        if plain.count(".") <= 1:  # 1.2.3 is no number
            found.add(float(plain))
    return found


def _wrong_cases(content: Assumptions, question: Question, findings: Findings) -> list[str]:
    named = [c.company for c in content.cases]
    faults = _twice(named) + [f"no case for {c}" for c in question.companies if c not in named]
    faults += [f"{c} is not in the question" for c in named if c not in question.companies]
    known = {f.id for f in findings.findings}
    for case in content.cases:
        if not case.valuation.effects:
            faults.append(f"{case.company}: no effect")
        faults += [f"{case.company}: '{e.cause}' names no finding of this folder" for e in case.valuation.effects
                   if e.basis == "evidence" and e.source not in known]
        if case.filing:
            faults += [f"{case.company}: this does not stand in the annual report: '{q[:80]}'" for q in case.filing.quotes
                       if not is_grounded(q, case.filing.text)]
    return faults


def _differences(check: Check, calculation: Calculation) -> list[str]:
    checked = {c.company: c for c in check.companies}
    problems = [f"{OBJECTION}{o}" for o in check.objections]
    for result in calculation.results:
        mine = checked.get(result.company)
        if mine is None:
            problems.append(f"{result.company} was not checked")
            continue
        value, change = result.answer.before.enterprise_value, result.answer.value_change or 0
        allowed = TOLERANCE * abs(value)
        if abs(mine.enterprise_value - value) > allowed:
            problems.append(f"{result.company}: company value {value:,.1f} here, {mine.enterprise_value:,.1f} in the check")
        if abs(mine.value_change - change) > allowed:
            problems.append(f"{result.company}: change in value {change:,.1f} here, {mine.value_change:,.1f} in the check")
    return problems


def held_by(folder: ResearchFolder) -> dict[str, Any]:
    """What the writer of the report reads: every step but the texts of the studies, with the objections a person overruled."""
    held: dict[str, Any] = {step: record.content for step, record in folder.steps.items() if step not in ("report", "sources")}
    return held | {"overruled_objections": [o.model_dump(mode="json", include={"objection", "reason"}) for o in folder.steps["check"].overruled]}


def _citable(folder: ResearchFolder) -> dict[str, Any]:
    """Where a number of the report may come from: what code calculated or compared with a source, and what a person approved. The
    plan, a finding's method, what was left out and the checker's words are a model's text that nobody checked."""
    question, findings = read(folder, "question", Question), read(folder, "findings", Findings).findings
    return {"question": question.model_dump(mode="json", include={"question", "companies", "figures"}),
            "findings": [{"size": f.size, "quote": f.quote} for f in findings],
            "assumptions": folder.steps["assumptions"].content, "calculation": folder.steps["calculation"].content,
            "check": folder.steps["check"].content["companies"],
            "overruled": [o.model_dump(mode="json", include={"objection", "reason"}) for o in folder.steps["check"].overruled]}


def _unknown_numbers(report: Report, folder: ResearchFolder) -> list[str]:
    held = _citable(folder)
    texts = "\n".join(_texts(held))
    texts += re.sub(r" (million|billion)\b", "", texts)  # a report may write "$36.7m" for "$36.7 million"
    written = unverified_numbers(texts, None)  # against nothing: every number the texts state
    return [f"the report states {n:g}, which is not in the folder"
            for n in unverified_numbers("\n".join([report.text, *report.limits]), [held, _unsigned(held), _unsigned(written)])]


def _texts(value: Any, key: str = "") -> list[str]:
    """Notes, quotes and remarks, but not the pages of an annual report: a report may cite only what a step took from them."""
    if isinstance(value, dict):
        return [t for k, v in value.items() if (key, k) != ("filing", "text") for t in _texts(v, k)]
    if isinstance(value, list):
        return [t for v in value for t in _texts(v, key)]
    return [value] if isinstance(value, str) else []


def _unsigned(value: Any) -> Any:
    """Texts say "falls by 16.75", the folder holds -16.75."""
    if isinstance(value, dict):
        return {k: _unsigned(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_unsigned(v) for v in value]
    return abs(value) if isinstance(value, int | float) and not isinstance(value, bool) else value
