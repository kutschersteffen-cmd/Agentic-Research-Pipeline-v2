"""The five capabilities of the agent for calculations (spec calculation-workbench, "The agent"). The two reads answer to MCP and the
router; the run and the two proposals are for the agent's own steps. Nothing here releases a formula, approves a case or touches a
person's draft: the agent only suggests, and a person takes it or not."""

from __future__ import annotations

from collections.abc import Callable

from pydantic import BaseModel, Field

from arp.argus.flows import FlowStore
from arp.config import get_settings
from arp.core.auth import ROLE_RANK, Principal
from arp.db.runs import RunStore
from arp.db.session import require_dsn
from arp.domains.argus.calculations import service
from arp.domains.argus.calculations.views import CaseBody, NewCase
from arp.domains.argus.projects import results as project_results
from arp.domains.argus.projects import store as projects
from arp.domains.argus.projects.model import Project
from arp.domains.argus.projects.store import Invalid, ProjectError
from arp.platform.agent.catalog import Capability
from arp.platform.semantic.query_engine import SemanticQueryError

NEEDS_ANALYST = "Requires role 'analyst' or higher."


class Calculations(BaseModel):
    project_id: str = Field(description="The Argus project.")


class ExplainCalculation(Calculations):
    calculation: str = Field(description="The calculation's id or name.")
    company: str = Field(description="The company's id or name.")
    year: int | None = Field(default=None, description="The year; the one the project shows by default.")


class ProposeCalculation(Calculations):
    calculation: str = Field(description="The calculation's id or name, or the name of the field it fills (a field without one gets one).")
    formula: str = Field(min_length=1, max_length=2000, description="The formula, with field names in [brackets].")
    figures: dict[str, str] | None = Field(default=None, description="For fields with one value per object: the answer to read per key, such as {\"level\": \"segment\"}.")
    objects: dict[str, str] | None = Field(default=None, description="Object type id -> the name of the object to read, such as {\"target\": \"Scope 3 target 2030\"}.")


class ProposeCalculationCase(Calculations):
    calculation: str = Field(description="The calculation's id or name; it needs a released formula.")
    company: str = Field(description="The company's id or name.")
    year: int
    body: CaseBody
    reason: str = Field(min_length=1, max_length=500)


def stores() -> tuple[RunStore, FlowStore]:
    settings = get_settings()
    return RunStore(require_dsn(settings), settings.runs_dir), FlowStore(require_dsn(settings), settings.runs_dir / "_flows")


def _project(project_id: str) -> Project:
    return projects.get_project(project_id)


def company_of(project: Project, reference: str) -> str:
    names, wanted = project_results.company_names(project), reference.strip().casefold()
    found = [rid for rid, name in names.items() if wanted in (rid, name.casefold())]
    if len(found) != 1:
        raise Invalid(f"{reference} is no company of this project." if not found else f"More than one company is called {reference}: use its id.")
    return found[0]


def _answer(read: Callable[[BaseModel], dict]) -> Callable[[BaseModel, Principal], dict]:
    """A read that fails says why, as the other reads do."""
    def handler(req: BaseModel, _who: Principal) -> dict:
        try:
            return read(req)
        except ProjectError as why:
            raise SemanticQueryError(str(why)) from why
    return handler


def _analyst(write: Callable[[BaseModel, Principal], dict]) -> Callable[[BaseModel, Principal], dict]:
    def handler(req: BaseModel, who: Principal) -> dict:
        if ROLE_RANK.get(who.role, -1) < ROLE_RANK["analyst"]:
            raise PermissionError(NEEDS_ANALYST)
        return write(req, who)
    return handler


def _list(req: Calculations) -> dict:
    run_store, flows = stores()
    project = _project(req.project_id)
    listed = service.listing(project, run_store, flows).model_dump(mode="json")
    written = service.formulas(project)
    return listed | {"calculations": [line | {"formulas": written[line["calculation_id"]]} for line in listed["calculations"]]}


def _explain(req: ExplainCalculation) -> dict:
    project = _project(req.project_id)
    row, company = service.find(project, req.calculation), company_of(project, req.company)
    run_store, flows = stores()
    rows = service.results(project, row.calculation_id, req.year, run_store, flows, company).rows
    names = {"calculation": row.name, "company": project_results.company_names(project)[company]}
    if rows:
        return names | rows[0].model_dump(mode="json")
    why = f"{row.name} has no released formula." if row.released_version is None else "No result is stored for this year yet: run the calculations."
    return names | {"company_id": company, "year": req.year, "state": "missing", "value": None, "reason": why, "inputs": []}


def _run(req: Calculations, _who: Principal) -> dict:
    return service.run(_project(req.project_id), get_settings()).model_dump()


def _propose(req: ProposeCalculation, who: Principal) -> dict:
    view = service.propose_formula(_project(req.project_id), req.calculation, req.formula, who.name, get_settings(), req.figures, req.objects)
    return {"calculation_id": view.calculation_id, "name": view.name, "suggestion": view.suggestion.model_dump() if view.suggestion else None}


def _propose_case(req: ProposeCalculationCase, who: Principal) -> dict:
    project = _project(req.project_id)
    row, run_store, flows = service.find(project, req.calculation), *stores()
    new = NewCase(company_id=company_of(project, req.company), year=req.year, body=req.body, reason=req.reason)
    case = service.save_case(project, row.calculation_id, new, who, run_store, flows, "suggested")
    return case.model_dump(mode="json", exclude_unset=True)


CALCULATION_CAPABILITIES = (
    Capability("explain_calculation", "One company's result of a calculation: its value, the worked formula, the inputs with document and page, or why there is none.",
                "argus", "read", "router", ExplainCalculation, "Result: state, value, unit, reason, worked, inputs (value, document, page)", _answer(_explain)),
    Capability("list_calculations", "The calculations of an Argus project with the year's counts per state.", "argus", "read", "router", Calculations,
                "List: calculations (name, unit, released_version, has_draft, has_suggestion, counts, formulas: released, draft, suggestion)", _answer(_list)),
    Capability("propose_calculation", "Stores a formula as a suggestion for a new or existing calculation; a person takes it or discards it. A formula with an error is refused with its message.",
                "argus", "propose", "router", ProposeCalculation, "calculation_id, name, suggestion", _analyst(_propose)),
    Capability("propose_calculation_case", "Stores a case for one company and year as a suggestion; a person takes it and a second person approves it.",
                "argus", "propose", "router", ProposeCalculationCase, "The case, state suggested", _analyst(_propose_case)),
    Capability("run_calculations", "Starts the calculation step of a project: the results of every released calculation are made again.",
                "argus", "run", "router", Calculations, "queued: false when a step of the project already waits", _analyst(_run)),
)
