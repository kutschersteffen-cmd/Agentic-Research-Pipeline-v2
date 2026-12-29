"""What the calculations API does (spec calculation-workbench, "API"). Reading needs any role, every write an analyst (the router says)."""

from __future__ import annotations

import logging
from collections import Counter
from dataclasses import replace
from functools import cache

from arp.argus.flows import FlowStore
from arp.config import Settings, get_settings
from arp.core.rule_formula import FormulaError, Tree
from arp.db.runs import RunStore
from arp.domains.argus.calculations import compute, draft, overlay, step, store
from arp.domains.argus.calculations.fields import ProjectSchemas, can_be_calculated, project_schemas
from arp.domains.argus.calculations.model import Calculation, Cell, Result
from arp.domains.argus.calculations.solve import solve
from arp.domains.argus.calculations.views import (
    Body,
    CalculationLine,
    CalculationList,
    CalculationView,
    Counts,
    InputCoverage,
    InputView,
    Queued,
    Release,
    Results,
    ResultView,
    SaveDraft,
    ShareView,
    TryRequest,
    TryResult,
    Version,
    WayDrafted,
    WayError,
)
from arp.domains.argus.projects import results as project_results
from arp.domains.argus.projects.model import Project
from arp.domains.argus.projects.store import Invalid
from arp.job_runtime.jobs import has_active_job
from arp.platform.llm.base import LLMClient
from arp.schemas.datapoints import FieldDefinition

logger = logging.getLogger(__name__)


def _view_of(company_id: str, year: int, r: dict, released_value: float | str | None = None) -> ResultView:
    return ResultView(
        company_id=company_id, year=year, state=r["state"], value=r["value"], unit=r["unit"], reason=r["reason"], way=r["way"], worked=r["worked"],
        parts=[ShareView(**s) for s in r["parts"]] if r["parts"] else None, inputs=[InputView(**i) for i in r["inputs"]], printed=r["printed"],
        printed_unit=r.get("printed_unit"), gap=r["gap"], released_value=released_value)


def _row_view(company_id: str, year: int, result: Result, released_value: float | str | None = None) -> ResultView:
    return _view_of(company_id, year, compute.result_json(result), released_value)


def _requeue(project_id: str, settings: Settings) -> None:
    """Never fails the change that asks for it: the next run, decision or `Run calculations` calculates."""
    try:
        step.queue(project_id, settings)
    except Exception:  # noqa: BLE001
        logger.warning("Calculations of project %s were not queued", project_id, exc_info=True)


def _definition(schemas: ProjectSchemas, field_id: str, addon_id: str | None) -> FieldDefinition:
    found = schemas.definition(field_id)
    if found is None or found[0].addon_id != addon_id:
        raise Invalid(f"No field {field_id} in this project's schema.")
    return found[1]


def _unit_of(schemas: ProjectSchemas, field_id: str) -> str | None:
    found = schemas.definition(field_id)
    return found[1].unit if found else None


def create(project: Project, field_id: str, addon_id: str | None, by: str, settings: Settings) -> CalculationView:
    schemas = project_schemas(project)
    field = _definition(schemas, field_id, addon_id)
    if field.computed_from or field.derived_rule:
        raise Invalid(f"{field.name} is already calculated in the extraction.")
    if not can_be_calculated(field):
        raise Invalid(f"{field.name} is no number or text, so it cannot be calculated.")
    row = store.create(project.project_id, field_id, addon_id, field.name, by)
    return _calculation_view(project, row, schemas, None, None)


def _calculation_view(project: Project, row: store.Row, schemas: ProjectSchemas, run_store: RunStore | None, flows: FlowStore | None) -> CalculationView:
    fields = schemas.all_fields()
    versions = store.versions(row.calculation_id)
    released = next((compute.body_of(body, fields) for number, body, _, _ in versions if number == row.released_version), None)
    draft = Body.model_validate(row.draft) if row.draft else None
    shown = draft or released
    years: list[int] = []
    coverage: list[InputCoverage] = []
    if shown is not None and run_store is not None and flows is not None:
        cells = project_results.calculation_cells(project, run_store, flows)
        ids = _read_ids(shown, row, schemas)
        names = {f.id: f.name for f in fields}
        years = compute.years_of(cells, project_results.companies_of(project), set(ids))
        coverage = [InputCoverage(field_id=i, name=names[i], companies_with_value=sum(
            any(c.field_id == i and c.value is not None for c in found) for found in cells.values())) for i in ids if i in names]
    return CalculationView(
        calculation_id=row.calculation_id, rev=row.rev, name=row.name, unit=_unit_of(schemas, row.field_id), released=released, draft=draft,
        suggestion=Body.model_validate(row.suggestion) if row.suggestion else None,
        versions=[Version(version=n, body=compute.body_of(b, fields), released_by=by, released_at=at.isoformat()) for n, b, by, at in versions],
        years=years, inputs=coverage)


def _read_ids(body: Body, row: store.Row, schemas: ProjectSchemas) -> list[str]:
    """The fields the ways read; a way with an error reads nothing."""
    result = compute.result_field(schemas, row.field_id)
    if result is None:
        return []
    fields, trees = schemas.for_parsing(row.addon_id), []
    for text in body.ways:
        try:
            trees.append(compute.parse_ways(body.model_copy(update={"ways": [text]}), result[0], fields)[0])
        except FormulaError:
            continue
    return compute.field_ids(*trees)


def get(project: Project, calculation_id: str, run_store: RunStore, flows: FlowStore) -> CalculationView:
    return _calculation_view(project, store.get_row(project.project_id, calculation_id), project_schemas(project), run_store, flows)


def save_draft(project: Project, calculation_id: str, req: SaveDraft) -> CalculationView:
    row = store.save_draft(project.project_id, calculation_id, req.rev, req.body.model_dump() if req.body else None)
    return _calculation_view(project, row, project_schemas(project), None, None)


def release(project: Project, calculation_id: str, req: Release, by: str, settings: Settings) -> CalculationView:
    schemas = project_schemas(project)
    current = store.get_row(project.project_id, calculation_id)
    result = compute.result_field(schemas, current.field_id)
    if result is None:
        raise Invalid(f"{current.name} is no longer in the schema.")

    def check(draft: dict) -> dict:
        body = Body.model_validate(draft)
        try:
            trees = compute.parse_ways(body, result[0], schemas.for_parsing(current.addon_id))
        except FormulaError as why:
            raise Invalid(why.message) from why
        return compute.stored_body(body, trees, schemas.all_fields())

    row = store.release(project.project_id, calculation_id, req.rev, by, check)
    _requeue(project.project_id, settings)
    return _calculation_view(project, row, schemas, None, None)


async def formula_draft(project: Project, calculation_id: str, text: str, llm: LLMClient) -> WayDrafted:
    """A way a model wrote for a sentence; the person sees it before it joins the draft."""
    row = store.get_row(project.project_id, calculation_id)
    schemas = project_schemas(project)
    result = compute.result_field(schemas, row.field_id)
    if result is None:
        raise Invalid(f"{row.name} is no longer in the schema.")
    return WayDrafted(ways=[await draft.draft_way(text, result[0], schemas.for_parsing(row.addon_id), llm)])


def remove(project: Project, calculation_id: str, settings: Settings) -> None:
    store.remove(project.project_id, calculation_id)
    _requeue(project.project_id, settings)


def _stored_calculation(row: store.Row, schemas: ProjectSchemas) -> tuple[Calculation, dict] | None:
    result = compute.result_field(schemas, row.field_id)
    if result is None or row.released_version is None:
        return None
    stored = store.version_body(row.calculation_id, row.released_version)
    return compute.calculation_of(stored, result[0], schemas.all_fields()), stored


def try_out(project: Project, calculation_id: str, req: TryRequest, run_store: RunStore, flows: FlowStore) -> TryResult:
    """What the formula gives for every company in the year, with nothing stored."""
    row = store.get_row(project.project_id, calculation_id)
    schemas = project_schemas(project)
    result = compute.result_field(schemas, row.field_id)
    if result is None:
        raise Invalid(f"{row.name} is no longer in the schema.")
    fields, all_fields = schemas.for_parsing(row.addon_id), schemas.all_fields()
    per_way: list[Tree | None] = []  # one entry per way: its tree, or None where it has an error
    errors: list[WayError | None] = []
    for text in req.body.ways:
        try:
            per_way.append(compute.parse_ways(req.body.model_copy(update={"ways": [text]}), result[0], fields)[0])
            errors.append(None)
        except FormulaError as why:
            per_way.append(None)
            errors.append(WayError(**compute.error_of(why)))
    trees = [tree for tree in per_way if tree is not None]
    cells, companies = project_results.calculation_cells(project, run_store, flows), project_results.companies_of(project)
    group = compute.group_of(req.body.group)

    def calculate(ways: list, company: str) -> Result:
        calculation = Calculation(result[0], all_fields, ways, req.body.scope, group)
        read = {*compute.field_ids(*ways), result[0].id}
        return solve(calculation, [c for c in cells.get(company, ()) if c.field_id in read], req.year)

    works_for = [sum(calculate([tree], company).state in ("check", "waiting", "calculated") for company in companies) if tree else 0
                 for tree in per_way]
    released = _stored_calculation(row, schemas)
    before = {c: _released_value(released, cells, c, req.year) for c in companies} if released else {}
    numbers = [n for n, tree in enumerate(per_way, 1) if tree is not None]  # a way's number counts the ways with an error too
    rows = [_row_view(company, req.year, _numbered(calculate(trees, company), numbers) if trees else Result("missing", reason="Write a formula."),
                      before.get(company)) for company in companies]
    return TryResult(errors=errors, works_for=works_for, rows=rows)


def _numbered(result: Result, numbers: list[int]) -> Result:
    return replace(result, way=numbers[result.way - 1]) if result.way else result


def _released_value(released: tuple[Calculation, dict], cells: dict[str, list[Cell]], company: str, year: int) -> float | str | None:
    calculation, stored = released
    made = compute.results_of(calculation, stored, cells, [company], [year])[company, year].result
    return made.value


def _line(row: store.Row, schemas: ProjectSchemas, counts: Counter) -> CalculationLine:
    return CalculationLine(
        calculation_id=row.calculation_id, field_id=row.field_id, addon_id=row.addon_id, name=row.name, unit=_unit_of(schemas, row.field_id),
        released_version=row.released_version, has_draft=row.draft is not None, has_suggestion=row.suggestion is not None,
        counts=Counts(**counts))


def listing(project: Project, run_store: RunStore, flows: FlowStore) -> CalculationList:
    rows = store.list_rows(project.project_id)
    schemas = project_schemas(project)
    results_of = store.current_results(r.calculation_id for r in rows)
    load = cache(lambda: project_results.calculation_cells(project, run_store, flows))  # read once for all calculations, and only when a row exists
    results_of = {k: overlay.current(found, load) for k, found in results_of.items()}
    year = project_results.default_year(project, run_store, flows) or max(
        (r.year for found in results_of.values() for r in found), default=None)
    lines = [
        _line(row, schemas, Counter(r.state for r in results_of[row.calculation_id] if r.year == year and r.version == row.released_version))
        for row in rows]
    last = store.finished_last(project.project_id)
    return CalculationList(
        year=year, last_run_at=last.isoformat() if last else None, calculations=lines,
        running=has_active_job(get_settings().postgres_dsn, store.KIND, "project_id", project.project_id))


def results(project: Project, calculation_id: str, year: int | None, run_store: RunStore, flows: FlowStore) -> Results:
    row = store.get_row(project.project_id, calculation_id)
    found = overlay.current([r for r in store.current_results([calculation_id])[calculation_id] if r.version == row.released_version],
                            lambda: project_results.calculation_cells(project, run_store, flows))
    shown = year if year is not None else project_results.default_year(project, run_store, flows) or max((r.year for r in found), default=None)
    return Results(year=shown, rows=[_view_of(r.company_id, r.year, r.result) for r in found if r.year == shown])


def run(project: Project, settings: Settings) -> Queued:
    return Queued(queued=step.queue(project.project_id, settings))
