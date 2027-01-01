"""What a project still misses, per company and with the reason (specs task-files, decision 7, and gaps-and-handover-of-rows, decision 3). Only reads."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from arp.argus.flows import FlowStore
from arp.argus.ledger_grid import GridCell
from arp.config import get_settings
from arp.db.fields import SchemaRegistry
from arp.db.runs import RunStore
from arp.db.session import transaction
from arp.domains.argus.companies import register_refs
from arp.domains.argus.projects import store
from arp.domains.argus.projects.results import YearCells, row_counts_as, year_cells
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


def _reason(view: YearCells, with_row: set[tuple[str, str]], at: tuple[str, str]) -> Reason | None:
    """Why the single value of this field of a company is missing in the year; None when it is not, when rows count instead, or when the field
    does not apply to the company. `with_row`: the fields with a standing row."""
    if _has_value(view, at):
        return None
    cell = view.cells.get(at)
    if at in with_row and (cell is None or cell.value is None):  # the field's rows count instead
        return None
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
    rows: dict[str, list[GridCell]] = defaultdict(list)
    for row in view.rows:
        rows[row.company_id].append(row)
    with_row = {(r.company_id, r.field_id) for r in view.rows}
    gaps = []
    for company_id, (name, state) in sorted(states.items(), key=lambda s: s[1][0].lower()):
        own = fields.get(company_id, [])
        reasons = Counter(r for f in own if (r := _reason(view, with_row, (company_id, f))))
        reasons.update(counts for row in rows[company_id] if row.field_id in own and (counts := row_counts_as(row)) not in (None, "ready"))
        if reasons or state != "read":
            gaps.append(CompanyGap(company_id=company_id, company=name, state=state, **reasons))
    wanted = {(c, f.field_id) for c in project.universe for f in schema.fields}
    ready = sum(_has_value(view, at) for at in wanted) + sum(row_counts_as(r) == "ready" for r in view.rows)
    return ProjectGaps(project_id=project_id, year=view.year, ready=ready, gaps=gaps)
