"""What the researched risks of one company do to its value together. Only approved and calculated folders count, and each cause once."""

from __future__ import annotations

from collections.abc import Sequence

from pydantic import BaseModel, ValidationError

from arp.core.valuation.company_value import value_company
from arp.core.valuation.request import CashFlowEffect, ValueCompanyRequest
from arp.domains.rd_lab.company_risks.contents import ANSWER
from arp.domains.rd_lab.research_folder import rules
from arp.domains.rd_lab.research_folder.contents import Assumptions
from arp.domains.rd_lab.research_folder.folder import ResearchFolder, state_of


class RiskFolder(BaseModel):
    """A research folder about a risk of the company, and why it does not count when it does not."""

    folder_id: str
    title: str
    risk: str
    counted: bool
    why_not: str = ""


class ValueStep(BaseModel):
    folder_id: str
    cause: str
    change: float  # in the unit of the figures, on top of the steps before


class CompanyRiskValue(BaseModel):
    model_config = ANSWER

    folders: list[RiskFolder]
    unit: str = ""
    before: float | None = None
    after: float | None = None
    steps: list[ValueStep] = []


def company_risk_value(company_id: str, company: str, folders: Sequence[ResearchFolder]) -> CompanyRiskValue:
    """The newest folder gives figures, growth and cost of capital; the others add their effects one after the other."""
    views: list[RiskFolder] = []
    base: ValueCompanyRequest | None = None
    before, steps = 0.0, []
    for folder in folders:
        if folder.about is None or folder.about.company_id != company_id:
            continue
        view = RiskFolder(folder_id=folder.folder_id, title=folder.title, risk=folder.about.risk, counted=False)
        views.append(view)
        request, view.why_not = _request(folder, company)
        if request is None:
            continue
        if base is None:
            base = request.model_copy(update={"effects": []})
            before = value_company(base).before.enterprise_value
        added, view.why_not = _added(base, request.effects)
        if added:
            steps += _steps(folder.folder_id, base, request.effects)
            base, view.counted = added, True
    if base is None or not steps:
        return CompanyRiskValue(folders=views)
    return CompanyRiskValue(folders=views, unit=base.figures.unit, before=before, after=before + sum(s.change for s in steps), steps=steps)


def _request(folder: ResearchFolder, company: str) -> tuple[ValueCompanyRequest | None, str]:
    if state_of(folder, "calculation") != "done":
        return None, "not calculated yet"
    case = next((c for c in rules.read(folder, "assumptions", Assumptions).cases if c.company == company), None)
    return (case.valuation, "") if case else (None, f"does not calculate {company}")


def _added(base: ValueCompanyRequest, effects: list[CashFlowEffect]) -> tuple[ValueCompanyRequest | None, str]:
    causes = {(e.cause.casefold(), e.line) for e in base.effects}
    if twice := next((e for e in effects if (e.cause.casefold(), e.line) in causes), None):
        return None, f"'{twice.cause}' is counted already"
    try:
        return ValueCompanyRequest.model_validate(base.model_dump() | {"effects": [e.model_dump() for e in (*base.effects, *effects)]}), ""
    except ValidationError as exc:
        return None, exc.errors()[0]["msg"].removeprefix("Value error, ")


def _steps(folder_id: str, base: ValueCompanyRequest, effects: list[CashFlowEffect]) -> list[ValueStep]:
    steps, reached = [], _value(base)
    for i, effect in enumerate(effects, start=1):
        now = _value(base.model_copy(update={"effects": [*base.effects, *effects[:i]]}))
        steps.append(ValueStep(folder_id=folder_id, cause=effect.cause, change=now - reached))
        reached = now
    return steps


def _value(request: ValueCompanyRequest) -> float:
    answer = value_company(request)
    return (answer.after or answer.before).enterprise_value
