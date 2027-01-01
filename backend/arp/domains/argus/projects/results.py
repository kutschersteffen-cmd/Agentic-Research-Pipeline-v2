"""What a project shows: the counts of its overview and the one shared results table (spec argus-projects, slice 1).
Built on the ledger grid, which owns which run's value wins a cell and what its status is."""

from __future__ import annotations

import csv
import io
import uuid
from collections import defaultdict
from collections.abc import Iterable
from typing import Literal, NamedTuple

from pydantic import BaseModel, Field, model_serializer
from sqlalchemy import select

from arp.argus.flows import FlowStore, safe_key
from arp.argus.ledger_grid import (
    GridCell,
    Status,
    busiest_year,
    cells_keeping_decided,
    companies_with_value,
    object_cells,
    segment_cells,
    standing_rows,
)
from arp.argus.ledger_grid import stored_values as ledger_stored_values
from arp.argus.run_list import run_list
from arp.config import get_settings
from arp.core.auth import Principal
from arp.core.csv_safe import csv_row
from arp.db.companies import universe_keys
from arp.db.fields import SchemaRegistry
from arp.db.models import Company
from arp.db.origin_facts import activity_codes
from arp.db.runs import RunStore
from arp.db.session import transaction
from arp.domains.argus.calculations import overlay
from arp.domains.argus.calculations.model import Cell
from arp.domains.argus.calculations.views import CalculationRef
from arp.domains.argus.projects.model import Project
from arp.domains.argus.projects.store import Conflict, Invalid, NotFound
from arp.normalise.value import base_unit
from arp.planning.applicability import not_applicable_reason
from arp.presets.sector_kpis import SECTORS, sector_of
from arp.review.items import list_open_items
from arp.schemas.common import CompanyRef
from arp.schemas.datapoints import DataPointSchema, FieldDefinition, SchemaRef

_HANDED_OVER = ("approved", "calculated", "not_disclosed")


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
    calculation: CalculationRef | None = Field(default=None, description="The calculation that made a `calculated` value of its own; left out for every value of a run.")

    @model_serializer(mode="wrap")
    def _omit_calculation(self, handler):
        out = handler(self)  # a value of a run keeps the shape it had before calculations
        if self.calculation is None:
            out.pop("calculation", None)
        return out


class ResultRow(BaseModel):
    company_id: str
    name: str
    values: dict[str, ResultCell]


class SectorRef(BaseModel):
    id: str
    name: str


class ProjectResults(BaseModel):
    year: int | None
    fields: list[ResultField]
    rows: list[ResultRow]
    sectors: list[SectorRef] = []


def schema_ref_of(project: Project, addon_id: str | None) -> SchemaRef | None:
    """The schema the results show: the main one, or the add-on's (404 when the project has no such add-on)."""
    if addon_id is None:
        return project.schema_ref
    addon = project.addon(addon_id)
    if addon is None:
        raise NotFound(f"Add-on {addon_id} not found.")
    return addon.schema_ref


def _schema(ref: SchemaRef | None) -> DataPointSchema | None:
    return None if ref is None else SchemaRegistry(get_settings().postgres_dsn).get(ref.schema_id, ref.version)


def _fields(ref: SchemaRef | None) -> list[ResultField]:
    schema = _schema(ref)
    return [] if schema is None else [ResultField(field_id=f.field_id, name=f.name, unit=f.unit) for f in schema.fields]


def _sectors(schema: DataPointSchema | None) -> list[SectorRef]:
    """The sectors the schema has fields for, in the preset's sector order."""
    have = {sector_of(f) for f in schema.fields} if schema else set()
    return [SectorRef(id=s["id"], name=s["name"]) for s in SECTORS if s["id"] in have]


def _in_sector(schema: DataPointSchema, sector: str, universe: list[tuple[str, str, str]]) -> tuple[list[FieldDefinition], list[tuple[str, str, str]]]:
    """The sector's fields and the universe companies at least one of them applies to."""
    fields = [f for f in schema.fields if sector_of(f) == sector]
    if not fields:
        raise Invalid(f"Unknown sector {sector}.")
    with transaction() as session:
        ids = [uuid.UUID(i) for i, _, _ in universe]
        isic = dict(session.execute(select(Company.id, Company.isic_code).where(Company.id.in_(ids))).all())
        activities = activity_codes(ids, session=session)

    def applies(rid: str, name: str) -> bool:
        company = CompanyRef(company_id=rid, name=name, isic_code=isic.get(uuid.UUID(rid)), activity_codes=activities.get(uuid.UUID(rid), []))
        return any(not_applicable_reason(f, company, schema.default_applicability) is None for f in fields)
    return fields, [u for u in universe if applies(u[0], u[1])]


def _universe(project: Project) -> list[tuple[str, str, str]]:
    """(registry id, name, the key the company's runs are filed under) for each universe company, in universe order."""
    keys = [uuid.UUID(i) for i in project.universe]
    with transaction() as session:
        names = dict(session.execute(select(Company.id, Company.name).where(Company.id.in_(keys))).all())
        filed = universe_keys(session, [k for k in keys if k in names])
    return [(str(k), names[k], safe_key(filed[k])) for k in keys if k in names]


def _flow_years(flows: FlowStore) -> dict[str, int]:
    return {f.run_id: f.reporting_year for f in flows.list() if f.run_id and f.reporting_year}


def _cells(ref: SchemaRef | None, run_store: RunStore, flows: FlowStore, universe: list[tuple[str, str, str]],
           inputs: dict[str, list[str]] | None = None) -> list[GridCell]:
    """The cells of the schema's fields, in every year, with `company_id` the registry id."""
    registry_id = {key.lower(): rid for rid, _, key in universe}
    cells = cells_keeping_decided(run_store, _flow_years(flows), fields={f.field_id for f in _fields(ref)}, companies=set(registry_id), inputs=inputs)
    for c in cells:  # built for this call; a copy of tens of thousands takes a quarter second
        c.company_id = registry_id[c.company_id.lower()]
    return cells


def _standing_rows(ref: SchemaRef | None, run_store: RunStore, flows: FlowStore, universe: list[tuple[str, str, str]]) -> list[GridCell]:
    """The standing rows of the schema's fields, in every year, with `company_id` the registry id."""
    registry_id = {key.lower(): rid for rid, _, key in universe}
    rows = standing_rows(run_store, _flow_years(flows), fields={f.field_id for f in _fields(ref)}, companies=set(registry_id))
    for r in rows:
        r.company_id = registry_id[r.company_id.lower()]
    return rows


def _holds(c: GridCell) -> bool:
    """A value, or a person's word that there is none; a year of misses alone is not worth showing."""
    return c.value is not None or c.status == "not_disclosed"


def _newest_years(cells: list[GridCell], count: int, default_year: int | None) -> list[int]:
    """`count` years with a value back from the default year, and every later one: a target for 2030 must not hide last year."""
    held = sorted({c.year for c in cells if _holds(c)}, reverse=True)
    if default_year is None:
        return held[:count]
    later = [y for y in held if y > default_year]
    return later + [y for y in held if y <= default_year][:count]


def _year_shown(cells: list[GridCell]) -> int | None:
    """The year with the most values, the newer on a tie."""
    return busiest_year(c.year for c in cells if _holds(c))


def _calculated_year(project: Project, addon_id: str | None, run_store: RunStore, flows: FlowStore) -> int | None:
    """The newest year with a current calculated value for a field of the schema: the year of a schema whose fields are all of objects."""
    return max((v.year for v in overlay.calculated_values(project.project_id, addon_id, lambda: calculation_cells(project, run_store, flows),
                                                          lambda companies: stored_values(project, run_store, flows, companies))), default=None)


def _schema_version(run_store: RunStore, run_id: str, cache: dict[str, int | None]) -> int | None:
    if run_id not in cache:
        manifest = run_store.load_manifest(run_id)
        tag = str(manifest.params.get("schema_version", "")) if manifest else ""
        cache[run_id] = int(tag.rsplit(":v", 1)[1]) if ":v" in tag else None
    return cache[run_id]


def results(project: Project, run_store: RunStore, flows: FlowStore, addon_id: str | None = None, sector: str | None = None) -> ProjectResults:
    ref = schema_ref_of(project, addon_id)
    schema = _schema(ref)
    fields = _fields(ref)
    universe = _universe(project)
    sectors = _sectors(schema)
    if sector:
        if schema is None:
            raise Invalid(f"Unknown sector {sector}.")
        defs, universe = _in_sector(schema, sector, universe)
        fields = [ResultField(field_id=f.field_id, name=f.name, unit=f.unit) for f in defs]
    if not fields or not universe:
        return ProjectResults(year=None, fields=fields, sectors=sectors, rows=[ResultRow(company_id=i, name=n, values={}) for i, n, _ in universe])
    cells = _cells(ref, run_store, flows, universe, _inputs(schema)) if schema else []
    year = _year_shown(cells) or _calculated_year(project, addon_id, run_store, flows)
    wanted = {f.field_id for f in fields}
    versions: dict[str, int | None] = {}
    values: dict[str, dict[str, ResultCell]] = {rid: {} for rid, _, _ in universe}
    for c in cells:
        if c.year == year and c.field_id in wanted:
            values[c.company_id][c.field_id] = ResultCell(
                value=c.value, unit=c.unit, status=c.status, needs_review=c.status == "needs_you",
                schema_version=_schema_version(run_store, c.run_id, versions))
    _fill_gaps(project, addon_id, run_store, flows, year, wanted, values)
    return ProjectResults(
        year=year, fields=fields, sectors=sectors, rows=[ResultRow(company_id=i, name=n, values=values[i]) for i, n, _ in universe])


def _fill_gaps(project: Project, addon_id: str | None, run_store: RunStore, flows: FlowStore, year: int | None, wanted: set[str],
               values: dict[str, dict[str, ResultCell]]) -> None:
    """A calculated value stands where the field has no value of a run; a printed one is never replaced."""
    for v in overlay.calculated_values(project.project_id, addon_id, lambda: calculation_cells(project, run_store, flows),
                                      lambda companies: stored_values(project, run_store, flows, companies)):
        shown = values.get(v.company_id, {}).get(v.field_id)
        if v.year == year and v.field_id in wanted and v.company_id in values and (shown is None or shown.value is None):
            values[v.company_id][v.field_id] = ResultCell(
                value=v.value, unit=v.unit, status="calculated", needs_review=False, schema_version=None,
                calculation=CalculationRef(calculation_id=v.calculation_id, version=v.version, case_id=v.case_id))


def companies_of(project: Project) -> list[str]:
    """The registry ids of the project's companies, in universe order."""
    return [rid for rid, _, _ in _universe(project)]


def company_names(project: Project) -> dict[str, str]:
    """Registry id -> name of the project's companies."""
    return {rid: name for rid, name, _ in _universe(project)}


def default_year(project: Project, run_store: RunStore, flows: FlowStore) -> int | None:
    """The year `results` shows for the main schema."""
    schema = _schema(project.schema_ref)
    shown = _year_shown(_cells(project.schema_ref, run_store, flows, _universe(project), _inputs(schema))) if schema else None
    return shown or _calculated_year(project, None, run_store, flows)


class YearCells(NamedTuple):
    """One year of a project's main schema, by (registry id, field id)."""

    year: int | None
    cells: dict[tuple[str, str], GridCell]
    calculated: set[tuple[str, str]]  # a calculated value of its own; it counts where the cell holds none
    undated: dict[tuple[str, str], GridCell]  # a single value's entry without a value and a period, from any run: one a person settled first, then the newest
    rows: list[GridCell]  # the standing rows


def year_cells(project: Project, run_store: RunStore, flows: FlowStore, year: int | None) -> YearCells:
    """`year`: None for the year `results` shows; null in the answer when the project holds no value at all. A project of row fields alone shows the
    year with the most standing rows."""
    schema = _schema(project.schema_ref)
    universe = _universe(project)
    cells = _cells(project.schema_ref, run_store, flows, universe, _inputs(schema)) if schema else []
    rows = _standing_rows(project.schema_ref, run_store, flows, universe)
    year = year or _year_shown(cells) or _calculated_year(project, None, run_store, flows) or _year_shown(rows)
    registry_id = {key.lower(): rid for rid, _, key in universe}
    stored = ledger_stored_values(run_store, _flow_years(flows), fields={f.field_id for f in _fields(project.schema_ref)}, companies=set(registry_id))
    undated = [c for found in stored.values() for c in found if not c.dated and c.value is None]
    undated.sort(key=lambda c: (c.status == "not_disclosed", c.year))  # the last one of a field stays in the dict
    calculated = overlay.calculated_values(project.project_id, None, lambda: calculation_cells(project, run_store, flows),
                                           lambda companies: stored_values(project, run_store, flows, companies))
    return YearCells(year=year, cells={(c.company_id, c.field_id): c for c in cells if c.year == year},
                     calculated={(v.company_id, v.field_id) for v in calculated if v.year == year},
                     undated={(registry_id[c.company_id.lower()], c.field_id): c for c in undated},
                     rows=[r for r in rows if r.year == year])


RowCount = Literal["ready", "waiting", "not_approved", "not_disclosed"]


def row_counts_as(row: GridCell) -> RowCount | None:
    """What a standing row counts as; None for one without a value that waits for nobody."""
    if row.status == "approved":
        return "ready"
    if row.status == "needs_you":
        return "waiting"
    if row.status == "not_disclosed":
        return "not_disclosed"
    return None if row.value is None else "not_approved"


def calculation_cells(project: Project, run_store: RunStore, flows: FlowStore) -> dict[str, list[Cell]]:
    """Every cell of every schema of the project by company (the registry id), with the rows for segments: what the calculations read."""
    universe = _universe(project)
    companies = {key.lower(): rid for rid, _, key in universe}
    out: dict[str, list[Cell]] = defaultdict(list)
    for ref in [project.schema_ref, *(a.schema_ref for a in project.addons)]:
        schema = _schema(ref)
        if schema is None:
            continue
        grid = _cells(ref, run_store, flows, universe, _inputs(schema))
        wanted = {"fields": {f.field_id for f in schema.fields}, "companies": set(companies)}
        rows = [*segment_cells(run_store, _flow_years(flows), **wanted), *object_cells(run_store, _flow_years(flows), **wanted)]
        for c in rows:
            c.company_id = companies[c.company_id.lower()]
        for c in [*grid, *rows]:
            out[c.company_id].append(_cell_of(c))
    return out


def _cell_of(c: GridCell) -> Cell:
    return Cell(c.field_id, c.year, c.value, c.unit, c.status, c.basis, c.hidden_scale, c.run_id, c.item_key, c.object_name)


def stored_values(project: Project, run_store: RunStore, flows: FlowStore, company_ids: Iterable[str]) -> dict[str, dict[tuple[str, int], list[Cell]]]:
    """The values each of these companies (registry ids) has stored per field and year, in any run, the one shown first: what a case can pick."""
    wanted = set(company_ids)
    keys = {rid: key.lower() for rid, _, key in _universe(project) if rid in wanted}
    fields = {f.field_id for ref in [project.schema_ref, *(a.schema_ref for a in project.addons)] if (schema := _schema(ref)) for f in schema.fields}
    out: dict[str, dict[tuple[str, int], list[Cell]]] = {rid: {} for rid in keys}
    by_key = {key: rid for rid, key in keys.items()}
    wanted = set(keys.values())
    for (company, field_id, year), found in ledger_stored_values(run_store, _flow_years(flows), fields=fields, companies=wanted).items():
        out[by_key[company]][field_id, year] = [_cell_of(c) for c in found]
    for c in object_cells(run_store, _flow_years(flows), fields=fields, companies=wanted):  # a case may pick any row of an object field
        out[by_key[c.company_id.lower()]].setdefault((c.field_id, c.year), []).append(_cell_of(c))
    return out


class MatrixCompany(BaseModel):
    company_id: str
    name: str
    sector: str | None


class MatrixField(ResultField):
    source_field_id: str | None = Field(description="The id the field had in the schema first copied.")
    data_type: str


class MatrixCell(BaseModel):
    company_id: str
    field_id: str
    year: int
    value: int | float | str | bool | None
    unit: str | None
    status: Status
    run_id: str | None
    item_key: str | None
    hidden_scale: bool = Field(description="The report states a scale the unit lacks (1.2 \"€\" for \"€1.2 billion\"): do not compare the value.")
    schema_version: int | None
    calculation: CalculationRef | None = Field(default=None, description="Set for a `calculated` value this step made: `run_id` and `item_key` are null then.")
    calculation_inputs: list = Field(default_factory=list, exclude=True)  # what that value was calculated from, read with it


class UnitBase(BaseModel):
    base: str
    factor: float


class HandOverYear(BaseModel):
    """What a dataset of the year would count now."""

    year: int
    approved: int = Field(description="Approved and calculated values, each row of a field with several rows by itself.")
    not_disclosed: int
    open: int


class ProjectMatrix(BaseModel):
    years: list[int] = Field(description="The years that hold a value, newest first: the asked number back from `default_year`, and every later one.")
    default_year: int | None = Field(description="The year of `results`: the one with the most cells, the newer on a tie. Where that is null, the one with the most rows of fields with several rows.")
    companies: list[MatrixCompany]
    fields: list[MatrixField]
    units: dict[str, UnitBase] = Field(
        description="A unit as `fields` and `cells` name it -> its base unit: value * factor compares where the base is the same. A unit not listed equals only itself.")
    cells: list[MatrixCell]
    hand_over: list[HandOverYear] = Field(description="Every year with something to hand over, newest first, whatever `years` says.")


class ProjectTable(NamedTuple):
    """Everything a project holds for one of its schemas, in every year."""

    fields: list[FieldDefinition]
    universe: list[tuple[str, str, str]]
    read: list[GridCell]  # the single values of the runs
    values: list[MatrixCell]  # the same with the calculated values in their gaps
    rows: list[GridCell]  # the standing rows
    default_year: int | None


class Leaving(NamedTuple):
    """What of one year goes along with a hand-over, and how many values stay behind."""

    values: list[MatrixCell]
    rows: list[GridCell]
    open: int

    def counts(self) -> dict[str, int]:
        not_disclosed = sum(v.status == "not_disclosed" for v in [*self.values, *self.rows])
        return {"approved": len(self.values) + len(self.rows) - not_disclosed, "not_disclosed": not_disclosed, "open": self.open}


def _inputs(schema: DataPointSchema) -> dict[str, list[str]]:
    """Computed field -> the fields it is made from."""
    computed = {f.field_id: f.computed_from.inputs for f in schema.fields if f.computed_from}
    derived = {f.field_id: [*f.derived_rule.all_of, *f.derived_rule.any_of] for f in schema.fields if f.derived_rule}
    return computed | derived


def _unit_bases(units: set[str | None]) -> dict[str, UnitBase]:
    return {u: UnitBase(base=known[0], factor=known[1]) for u in units if u and (known := base_unit(u))}


def _sector_of_companies(universe: list[tuple[str, str, str]]) -> dict[str, str | None]:
    with transaction() as session:
        rows = session.execute(select(Company.id, Company.sector).where(Company.id.in_([uuid.UUID(i) for i, _, _ in universe])))
        return {str(i): sector for i, sector in rows}


def project_table(project: Project, run_store: RunStore, flows: FlowStore, addon_id: str | None = None) -> ProjectTable:
    ref = schema_ref_of(project, addon_id)
    schema = _schema(ref)
    universe = _universe(project)
    cells = _cells(ref, run_store, flows, universe, _inputs(schema)) if schema else []
    rows = _standing_rows(ref, run_store, flows, universe) if schema else []
    versions: dict[str, int | None] = {}
    values = [MatrixCell(**c.model_dump(), hidden_scale=c.hidden_scale, schema_version=_schema_version(run_store, c.run_id, versions)) for c in cells]
    fields = schema.fields if schema else []
    return ProjectTable(
        fields=fields, universe=universe, read=cells, rows=rows,
        values=_with_calculated(values, project, addon_id, run_store, flows, {f.field_id for f in fields}, {rid for rid, _, _ in universe}),
        default_year=_year_shown(cells) or _calculated_year(project, addon_id, run_store, flows) or _year_shown(rows))


def leaving(table: ProjectTable, year: int | None) -> Leaving:
    """What a dataset of the year would hold (spec gaps-and-handover-of-rows, decision 5)."""
    rows = [r for r in table.rows if r.year == year]
    with_row = {(r.company_id, r.field_id) for r in rows}
    values = [v for v in table.values if v.year == year and v.status in _HANDED_OVER
              and not (v.status == "not_disclosed" and (v.company_id, v.field_id) in with_row)]
    counted = [r for r in rows if row_counts_as(r)]
    going = [r for r in counted if r.status in _HANDED_OVER]
    accounted = {(v.company_id, v.field_id) for v in [*values, *counted]}
    return Leaving(values, going, open=len(counted) - len(going) + len(table.universe) * len(table.fields) - len(accounted))


def _hand_over(table: ProjectTable) -> list[HandOverYear]:
    years = sorted({v.year for v in [*table.values, *table.rows]}, reverse=True)
    found = [(year, leaving(table, year)) for year in years]
    return [HandOverYear(year=year, **left.counts()) for year, left in found if left.values or left.rows]


def matrix(project: Project, run_store: RunStore, flows: FlowStore, years: int = 3, addon_id: str | None = None) -> ProjectMatrix:
    """The project's values of `years` years back from the default year, and of later (planned) ones. A cell nobody has read is left out."""
    table = project_table(project, run_store, flows, addon_id)
    sectors = _sector_of_companies(table.universe)
    shown = _newest_years(table.read, years, table.default_year) or ([table.default_year] if table.default_year else [])
    row = {rid: n for n, (rid, _, _) in enumerate(table.universe)}
    column = {f.field_id: n for n, f in enumerate(table.fields)}
    return ProjectMatrix(
        years=shown, default_year=table.default_year, hand_over=_hand_over(table),
        companies=[MatrixCompany(company_id=i, name=n, sector=sectors.get(i)) for i, n, _ in table.universe],
        fields=[MatrixField(field_id=f.field_id, source_field_id=f.source_field_id, name=f.name, unit=f.unit, data_type=f.data_type) for f in table.fields],
        units=_unit_bases({c.unit for c in table.read} | {f.unit for f in table.fields}),
        cells=sorted((c for c in table.values if c.year in shown), key=lambda c: (row[c.company_id], column[c.field_id], -c.year)))


def _with_calculated(cells: list[MatrixCell], project: Project, addon_id: str | None, run_store: RunStore, flows: FlowStore,
                     fields: set[str], companies: set[str]) -> list[MatrixCell]:
    """The cells with a calculated value in each gap: where the field has no cell, or a cell without a value."""
    found = overlay.calculated_values(project.project_id, addon_id, lambda: calculation_cells(project, run_store, flows),
                                      lambda companies: stored_values(project, run_store, flows, companies))
    found = [v for v in found if v.field_id in fields and v.company_id in companies]
    if not found:
        return cells
    at = {(c.company_id, c.field_id, c.year): c for c in cells}
    for v in found:
        if (own := at.get((v.company_id, v.field_id, v.year))) is None or own.value is None:
            at[v.company_id, v.field_id, v.year] = MatrixCell(
                company_id=v.company_id, field_id=v.field_id, year=v.year, value=v.value, unit=v.unit, status="calculated", run_id=None, item_key=None,
                hidden_scale=False, schema_version=None, calculation_inputs=v.inputs,
                calculation=CalculationRef(calculation_id=v.calculation_id, version=v.version, case_id=v.case_id))
    return list(at.values())


def results_csv(project: Project, run_store: RunStore, flows: FlowStore, addon_id: str | None = None, sector: str | None = None) -> str:
    """The results table as CSV (RFC 4180, CRLF): a comment line naming project, schema and year, the header, then one row
    per universe company. Each value is followed by its own unit, since a report's "€ million" can differ from the field's
    "EUR". Text goes through `csv_row`, so a cell never starts a spreadsheet formula."""
    ref = schema_ref_of(project, addon_id)
    if ref is None:
        raise Conflict("Copy a schema first.")
    data = results(project, run_store, flows, addon_id, sector)
    year = data.year if any(row.values for row in data.rows) else None
    name = " ".join(project.name.splitlines())
    out = io.StringIO()
    out.write(f"# project: {name}; schema: {ref.schema_id} v{ref.version}; year: {year or ''}\r\n")
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(csv_row(["company_id", "company", *(h for f in data.fields for h in (f.name, f"{f.name} unit"))]))
    for row in data.rows:
        cells = [row.values.get(f.field_id) for f in data.fields]
        writer.writerow(csv_row([row.company_id, row.name, *(x for c in cells for x in ((c.value, c.unit) if c else (None, None)))]))
    return out.getvalue()


def _covered(project: Project, run_store: RunStore, flows: FlowStore, universe: list[tuple[str, str, str]]) -> int:
    """Universe companies with at least one value, or one a person confirmed as not disclosed, in a field of the project's
    schema, in any year."""
    if not universe or project.schema_ref is None:
        return 0
    return len(companies_with_value(
        run_store, _flow_years(flows), fields={f.field_id for f in _fields(project.schema_ref)}, companies={key.lower() for _, _, key in universe}))


def summary(project: Project, run_store: RunStore, flows: FlowStore, principal: Principal) -> ProjectSummary:
    rows = run_list(run_store.list_runs("extraction"), None, project=project.project_id)
    universe = _universe(project)
    return ProjectSummary(
        project_id=project.project_id, name=project.name, rev=project.rev, companies=len(project.universe),
        runs=sum(1 for r in rows if not r["workbench_id"]), covered=_covered(project, run_store, flows, universe),
        open_review=len(list_open_items(run_store, principal, slim=True, project=project.project_id)))
