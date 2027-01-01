"""What a project still misses, per company and with the reason (spec task-files, decision 7). Only reads."""

from __future__ import annotations

from collections import Counter
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from arp.argus.flows import FlowStore
from arp.config import get_settings
from arp.db.fields import SchemaRegistry
from arp.db.runs import RunStore
from arp.db.session import transaction
from arp.domains.argus.companies import register_refs
from arp.domains.argus.projects import store
from arp.domains.argus.projects.results import YearCells, year_cells
from arp.domains.argus.projects.runs import ReadingState, reading_states
from arp.domains.argus.projects.store import Conflict
from arp.planning.applicability import not_applicable_reason

Reason = Literal["waiting", "not_approved", "nothing_found", "not_disclosed"]
_HANDED_OVER = ("approved", "calculated")


class CompanyGap(BaseModel):
    company_id: str
    company: str
    state: ReadingState
    waiting: int = Field(default=0, description="Values that need a decision, also a second person's.")
    not_approved: int = Field(default=0, description="Values ARP accepted that no person approved.")
    nothing_found: int = Field(default=0, description="Fields without a value, which nobody confirmed.")
    not_disclosed: int = Field(default=0, description="Fields a person confirmed are not in the report.")


class ProjectGaps(BaseModel):
    project_id: str
    year: int | None
    ready: int = Field(description="Values a person approved, and calculated ones: what the project can hand over.")
    gaps: list[CompanyGap]


def _has_value(view: YearCells, at: tuple[str, str]) -> bool:
    cell = view.cells.get(at)
    return (cell is not None and cell.status in _HANDED_OVER) or (at in view.calculated and (cell is None or cell.value is None))


def _reason(view: YearCells, at: tuple[str, str]) -> Reason | None:
    """Why this field of a company is missing in the year; None when it is not, or does not apply to the company."""
    if _has_value(view, at):
        return None
    cell = view.cells.get(at)
    if view.year and (cell is None or (cell.value is None and not cell.dated)):  # its year is a guess: any run's row counts, a confirmed one first
        cell = view.undated.get(at, cell)
    if cell is None:
        return "nothing_found"
    if cell.status == "needs_you":
        return "waiting"
    if cell.status == "not_disclosed":
        return "not_disclosed"
    if not cell.applies:
        return None
    return "nothing_found" if cell.value is None else "not_approved"


def _fields_that_apply(schema, company_ids: list[str]) -> dict[str, list[str]]:
    """Registry id -> the schema's fields a run asks for this company."""
    with transaction() as session:
        refs = register_refs(session, [UUID(i) for i in company_ids])
    return {str(ref.entity_id): [f.field_id for f in schema.fields if not_applicable_reason(f, ref, schema.default_applicability) is None] for ref in refs}


def list_gaps(project_id: str, year: int | None, run_store: RunStore, flows: FlowStore) -> ProjectGaps:
    """`year`: None for the project's own default year. A company that misses nothing is left out."""
    project = store.get_project(project_id)
    if project.schema_ref is None:
        raise Conflict("Copy a schema first.")
    schema = SchemaRegistry(get_settings().postgres_dsn).get(project.schema_ref.schema_id, project.schema_ref.version)
    states = reading_states(project, run_store)
    view = year_cells(project, run_store, flows, year)
    fields = _fields_that_apply(schema, [i for i, (_, state) in states.items() if state == "read"])
    gaps = []
    for company_id, (name, state) in sorted(states.items(), key=lambda s: s[1][0].lower()):
        reasons = Counter(r for f in fields.get(company_id, []) if (r := _reason(view, (company_id, f))))
        if reasons or state != "read":
            gaps.append(CompanyGap(company_id=company_id, company=name, state=state, **reasons))
    wanted = {(c, f.field_id) for c in project.universe for f in schema.fields}
    return ProjectGaps(project_id=project_id, year=view.year, ready=sum(_has_value(view, at) for at in wanted), gaps=gaps)
