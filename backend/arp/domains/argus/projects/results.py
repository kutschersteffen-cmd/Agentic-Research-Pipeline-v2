"""What a project shows: the counts of its overview and the one shared results table (spec argus-projects, slice 1).
Built on the ledger grid, which owns which run's value wins a cell and what its status is."""

from __future__ import annotations

import csv
import io
import uuid

from pydantic import BaseModel
from sqlalchemy import select

from arp.argus.flows import FlowStore, safe_key
from arp.argus.ledger_grid import LedgerGrid, build_grid
from arp.argus.run_list import run_list
from arp.config import get_settings
from arp.core.auth import Principal
from arp.core.csv_safe import csv_row
from arp.db.companies import universe_keys
from arp.db.fields import SchemaRegistry
from arp.db.models import Company
from arp.db.runs import RunStore
from arp.db.session import transaction
from arp.domains.argus.projects.model import Project
from arp.domains.argus.projects.store import Conflict, NotFound
from arp.review.items import list_open_items
from arp.schemas.datapoints import SchemaRef


class ProjectSummary(BaseModel):
    project_id: str
    name: str
    runs: int
    open_review: int
    companies: int
    covered: int
    rev: int


class ResultField(BaseModel):
    field_id: str
    name: str
    unit: str | None


class ResultCell(BaseModel):
    value: int | float | str | bool | None
    unit: str | None
    status: str
    needs_review: bool
    schema_version: int | None


class ResultRow(BaseModel):
    company_id: str
    name: str
    values: dict[str, ResultCell]


class ProjectResults(BaseModel):
    year: int | None
    fields: list[ResultField]
    rows: list[ResultRow]


def schema_ref_of(project: Project, addon_id: str | None) -> SchemaRef | None:
    """The schema the results show: the main one, or the add-on's (404 when the project has no such add-on)."""
    if addon_id is None:
        return project.schema_ref
    addon = project.addon(addon_id)
    if addon is None:
        raise NotFound(f"Add-on {addon_id} not found.")
    return addon.schema_ref


def _fields(ref: SchemaRef | None) -> list[ResultField]:
    if ref is None:
        return []
    schema = SchemaRegistry(get_settings().postgres_dsn).get(ref.schema_id, ref.version)
    return [ResultField(field_id=f.field_id, name=f.name, unit=f.unit) for f in schema.fields]


def _universe(project: Project) -> list[tuple[str, str, str]]:
    """(registry id, name, the key the company's runs are filed under) for each universe company, in universe order."""
    keys = [uuid.UUID(i) for i in project.universe]
    with transaction() as session:
        names = dict(session.execute(select(Company.id, Company.name).where(Company.id.in_(keys))).all())
        filed = universe_keys(session, [k for k in keys if k in names])
    return [(str(k), names[k], safe_key(filed[k])) for k in keys if k in names]


def _grid_cells(ref: SchemaRef | None, run_store: RunStore, flows: FlowStore, universe: list[tuple[str, str, str]], year: int | None) -> LedgerGrid:
    flow_years = {f.run_id: f.reporting_year for f in flows.list() if f.run_id and f.reporting_year}
    return build_grid(
        run_store, flow_years, year=year, fields=",".join(f.field_id for f in _fields(ref)),
        companies=",".join(key for _, _, key in universe), limit=None)


def _schema_version(run_store: RunStore, run_id: str, cache: dict[str, int | None]) -> int | None:
    if run_id not in cache:
        manifest = run_store.load_manifest(run_id)
        tag = str(manifest.params.get("schema_version", "")) if manifest else ""
        cache[run_id] = int(tag.rsplit(":v", 1)[1]) if ":v" in tag else None
    return cache[run_id]


def results(project: Project, run_store: RunStore, flows: FlowStore, addon_id: str | None = None) -> ProjectResults:
    ref = schema_ref_of(project, addon_id)
    fields = _fields(ref)
    universe = _universe(project)
    if not fields or not universe:
        return ProjectResults(year=None, fields=fields, rows=[ResultRow(company_id=i, name=n, values={}) for i, n, _ in universe])
    grid = _grid_cells(ref, run_store, flows, universe, None)
    registry_id = {key.lower(): rid for rid, _, key in universe}
    wanted = {f.field_id for f in fields}
    versions: dict[str, int | None] = {}
    values: dict[str, dict[str, ResultCell]] = {rid: {} for rid, _, _ in universe}
    for c in grid.cells:
        rid = registry_id.get(c.company_id.lower())
        if rid is None or c.field_id not in wanted:
            continue
        values[rid][c.field_id] = ResultCell(
            value=c.value, unit=c.unit, status=c.status, needs_review=c.status == "needs_you",
            schema_version=_schema_version(run_store, c.run_id, versions))
    return ProjectResults(
        year=grid.year, fields=fields, rows=[ResultRow(company_id=i, name=n, values=values[i]) for i, n, _ in universe])


def results_csv(project: Project, run_store: RunStore, flows: FlowStore, addon_id: str | None = None) -> str:
    """The results table as CSV (RFC 4180, CRLF): a comment line naming project, schema and year, the header, then one row
    per universe company. Text goes through `csv_row`, so a cell never starts a spreadsheet formula."""
    ref = schema_ref_of(project, addon_id)
    if ref is None:
        raise Conflict("Copy a schema first.")
    data = results(project, run_store, flows, addon_id)
    year = data.year if any(row.values for row in data.rows) else None
    name = " ".join(project.name.splitlines())
    out = io.StringIO()
    out.write(f"# project: {name}; schema: {ref.schema_id} v{ref.version}; year: {year or ''}\r\n")
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(csv_row(["company_id", "company", *(f.name for f in data.fields)]))
    for row in data.rows:
        cells = (row.values[f.field_id].value if f.field_id in row.values else None for f in data.fields)
        writer.writerow(csv_row([row.company_id, row.name, *cells]))
    return out.getvalue()


def _covered(project: Project, run_store: RunStore, flows: FlowStore, universe: list[tuple[str, str, str]]) -> int:
    """Universe companies with at least one stored value in a field of the project's schema, in any year."""
    if not universe or project.schema_ref is None:
        return 0
    first = _grid_cells(project.schema_ref, run_store, flows, universe, None)
    have: set[str] = set()
    for year in first.years:
        grid = first if year == first.year else _grid_cells(project.schema_ref, run_store, flows, universe, year)
        have |= {c.company_id.lower() for c in grid.cells if c.value is not None}
    return sum(1 for _, _, key in universe if key.lower() in have)


def summary(project: Project, run_store: RunStore, flows: FlowStore, principal: Principal) -> ProjectSummary:
    rows = run_list(run_store.list_runs("extraction"), None, project=project.project_id)
    universe = _universe(project)
    return ProjectSummary(
        project_id=project.project_id, name=project.name, rev=project.rev, companies=len(project.universe),
        runs=sum(1 for r in rows if not r["workbench_id"]), covered=_covered(project, run_store, flows, universe),
        open_review=len(list_open_items(run_store, principal, project=project.project_id)))
