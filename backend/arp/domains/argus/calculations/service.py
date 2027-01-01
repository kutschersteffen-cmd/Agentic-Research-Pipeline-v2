"""What the calculations API does (spec calculation-workbench, "API"). Reading needs any role, every write an analyst (the router says)."""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, replace
from functools import cache
from typing import Literal

from pydantic import ValidationError

from arp.argus.flows import FlowStore
from arp.config import Settings, get_settings
from arp.core.auth import Principal
from arp.core.rule_formula import FormulaError, FormulaField, Tree
from arp.db.runs import RunStore
from arp.domains.argus.calculations import cases as case_bodies
from arp.domains.argus.calculations import compute, draft, overlay, sources, step, store
from arp.domains.argus.calculations.fields import ProjectSchemas, can_be_calculated, project_schemas
from arp.domains.argus.calculations.model import Calculation, Cell, OwnCase, Result, read_way
from arp.domains.argus.calculations.objects import fits, is_object_row, row_of
from arp.domains.argus.calculations.solve import objects_for, parts_for, solve
from arp.domains.argus.calculations.tables import Released
from arp.domains.argus.calculations.views import (
    Body,
    CalculationCase,
    CalculationLine,
    CalculationList,
    CalculationView,
    CaseList,
    Counts,
    DecideCase,
    DecideSuggestion,
    InputCoverage,
    InputView,
    LookedUpView,
    NewCase,
    ObjectView,
    Queued,
    Release,
    Results,
    ResultView,
    SaveDraft,
    ShareView,
    StoredValue,
    StoredValues,
    StoredValuesList,
    TryRequest,
    TryResult,
    Version,
    WayDrafted,
    WayError,
)
from arp.domains.argus.projects import results as project_results
from arp.domains.argus.projects.model import Project
from arp.domains.argus.projects.store import Conflict, Invalid
from arp.job_runtime.jobs import has_active_job
from arp.platform.llm.base import LLMClient
from arp.schemas.datapoints import FieldDefinition

logger = logging.getLogger(__name__)
TRIAL = "try"  # the id of a case that is only tried out


def _stored_value(c: Cell) -> StoredValue:
    row = row_of(c) if is_object_row(c) else None
    return StoredValue(run_id=c.run_id or "", item_key=c.item_key or "", value=c.value, unit=c.unit, status=c.status, basis=c.basis,
                       object=c.object_name if row else None, answers=dict(row.answers) if row else {})


def _view_of(company_id: str, year: int, r: dict, released_value: bool | float | str | None = None, case_id: str | None = None,
             open_case: str | None = None) -> ResultView:
    return ResultView(
        company_id=company_id, year=year, state=r["state"], value=r["value"], unit=r["unit"], reason=r["reason"], way=r["way"], worked=r["worked"],
        parts=[ShareView(**s) for s in r["parts"]] if r["parts"] else None, inputs=[InputView(**i) for i in r["inputs"]], objects=[ObjectView(**o) for o in r.get("objects", [])],
        tables=[LookedUpView(**t) for t in r.get("tables", [])], printed=r["printed"],
        printed_unit=r.get("printed_unit"), gap=r["gap"], case_id=case_id, open_case=open_case, released_value=released_value)


def _row_view(company_id: str, year: int, result: Result, released_value: bool | float | str | None = None, case_id: str | None = None,
              open_case: str | None = None) -> ResultView:
    return _view_of(company_id, year, compute.result_json(result), released_value, case_id, open_case)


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


def has_field(project: Project, name: str) -> bool:
    """Whether a schema of the project has a field of this name."""
    wanted = name.strip().casefold()
    return any(f.name.strip().casefold() == wanted for s in project_schemas(project).schemas for f in s.schema.fields)


def _creatable(schemas: ProjectSchemas, field_id: str, addon_id: str | None) -> FieldDefinition:
    """The field a calculation may be made for; the extraction's own calculated fields, fields of objects and non-numbers are refused."""
    field = _definition(schemas, field_id, addon_id)
    if field.computed_from or field.derived_rule:
        raise Invalid(f"{field.name} is already calculated in the extraction.")
    if field.object_type:
        raise Invalid(f"{field.name} has one value per object. Choose a field with one value per company.")
    if not can_be_calculated(field):
        raise Invalid(f"{field.name} is a date, so it cannot be calculated.")
    return field


def create(project: Project, field_id: str, addon_id: str | None, by: str, settings: Settings) -> CalculationView:
    schemas = project_schemas(project)
    field = _creatable(schemas, field_id, addon_id)
    row = store.create(project.project_id, field_id, addon_id, field.name, by)
    return _calculation_view(project, row, schemas, None, None)


def _calculation_view(project: Project, row: store.Row, schemas: ProjectSchemas, run_store: RunStore | None, flows: FlowStore | None) -> CalculationView:
    fields, tables = schemas.all_fields(), Released()
    versions = store.versions(row.calculation_id)
    released = next((compute.body_of(body, fields, tables) for number, body, _, _ in versions if number == row.released_version), None)
    draft = Body.model_validate(row.draft) if row.draft else None
    shown = draft or released
    years: list[int] = []
    coverage: list[InputCoverage] = []
    if shown is not None and run_store is not None and flows is not None:
        cells = project_results.calculation_cells(project, run_store, flows)
        ids = _read_ids(shown, row, schemas)
        names = {f.id: f.name for f in fields}
        years = compute.years_of(cells, project_results.companies_of(project), set(ids))
        objects, figures = schemas.object_fields(), shown.figures or {}

        def counts(c: Cell, i: str) -> bool:  # a row of an object counts when it fits the figures
            return c.field_id == i and c.value is not None and (i not in objects or not is_object_row(c) or fits(c, objects[i], figures))
        coverage = [InputCoverage(field_id=i, name=names[i], companies_with_value=sum(
            any(counts(c, i) for c in found) for found in cells.values())) for i in ids if i in names]
    return CalculationView(
        calculation_id=row.calculation_id, rev=row.rev, name=row.name, unit=_unit_of(schemas, row.field_id), released=released, draft=draft,
        suggestion=Body.model_validate(row.suggestion) if row.suggestion else None,
        versions=[Version(version=n, body=compute.body_of(b, fields, tables), released_by=by, released_at=at.isoformat()) for n, b, by, at in versions],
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


def formulas(project: Project) -> dict[str, dict[str, list[str] | None]]:
    """The formulas of each calculation as text: the released version, the draft and the agent's suggestion."""
    schemas = project_schemas(project)
    views = {r.calculation_id: _calculation_view(project, r, schemas, None, None) for r in store.list_rows(project.project_id)}
    return {i: {"released": v.released.ways if v.released else None, "draft": v.draft.ways if v.draft else None,
                "suggestion": v.suggestion.ways if v.suggestion else None} for i, v in views.items()}


def find(project: Project, reference: str) -> store.Row:
    """The calculation a person or the agent names by its id or its name."""
    wanted = reference.strip().casefold()
    row = next((r for r in store.list_rows(project.project_id) if wanted in (r.calculation_id, r.name.casefold())), None)
    if row is None:
        raise Invalid(f"No calculation called “{reference}”.")
    return row


@dataclass(frozen=True)
class Located:
    """The calculation, or the field without one, that a reference names."""

    schemas: ProjectSchemas
    row: store.Row | None
    addon_id: str | None
    field_id: str
    name: str
    result: FormulaField


def locate(project: Project, reference: str) -> Located:
    """By its id, its name or the name of its field. Raises `Invalid`."""
    schemas, wanted = project_schemas(project), reference.strip().casefold()
    row = next((r for r in store.list_rows(project.project_id) if wanted in (r.calculation_id, r.name.casefold())), None)
    found = next(((s.addon_id, f.field_id, f.name) for s in schemas.schemas for f in s.schema.fields if wanted in (f.field_id, f.name.casefold())), None)
    if row is None and found is None:
        raise Invalid(f"No calculation or field called “{reference}”.")
    addon_id, field_id, name = (row.addon_id, row.field_id, row.name) if row else found
    result = compute.result_field(schemas, field_id)
    if result is None:
        raise Invalid(f"{reference} is no longer in the schema.")
    return Located(schemas, row, addon_id, field_id, name, result[0])


def check_creatable(at: Located) -> None:
    """A field without a calculation must be one that may get it; `Invalid` otherwise."""
    if at.row is None:
        _creatable(at.schemas, at.field_id, at.addon_id)


def formula_body(project: Project, at: Located, formula: str, figures: Mapping[str, str] | None = None, objects: Mapping[str, str] | None = None) -> Body:
    """The body a suggested formula makes: the scope, group list, figures and objects stay as the person set them, unless the agent names its own.
    A formula with an error, or for a field that cannot get a calculation, raises `Invalid`."""
    check_creatable(at)
    shown = _calculation_view(project, at.row, at.schemas, None, None) if at.row else None
    base = (shown.draft or shown.released) if shown else None
    try:
        body = Body(ways=[formula], scope=base.scope if base else None, group=base.group if base else None,
                    figures=figures or (base.figures if base else None), objects=objects or (base.objects if base else None))
    except ValidationError as why:
        raise Invalid(why.errors()[0]["msg"].removeprefix("Value error, ")) from why
    _known_objects(body, at.schemas)
    try:
        compute.parse_ways(body, at.result, at.schemas.for_parsing(at.addon_id), at.schemas.object_fields())
    except FormulaError as why:
        raise Invalid(why.message) from why
    return body


def released_ways(project: Project, at: Located) -> list[str]:
    """The ways of the released version, or none."""
    released = _calculation_view(project, at.row, at.schemas, None, None).released if at.row else None
    return released.ways if released else []


def propose_formula(project: Project, reference: str, formula: str, by: str, settings: Settings, figures: Mapping[str, str] | None = None,
                    objects: Mapping[str, str] | None = None) -> CalculationView:
    """The agent's formula as the suggestion of the calculation `reference` names (its id, its name or its field's name); a field without a
    calculation gets one. A formula with an error is refused with its message and nothing is stored."""
    at = locate(project, reference)
    body = formula_body(project, at, formula, figures, objects)
    calculation_id = at.row.calculation_id if at.row else create(project, at.field_id, at.addon_id, by, settings).calculation_id
    return _calculation_view(project, store.suggest(project.project_id, calculation_id, body.model_dump()), at.schemas, None, None)


def decide_suggestion(project: Project, calculation_id: str, req: DecideSuggestion) -> CalculationView:
    row = store.decide_suggestion(project.project_id, calculation_id, req.rev, req.take)
    return _calculation_view(project, row, project_schemas(project), None, None)


def _known_objects(body: Body | None, schemas: ProjectSchemas) -> None:
    """The types an `objects` entry names must be object types of the project's schemas."""
    known = schemas.object_types()
    if unknown := next((t for t in (body.objects or {}) if t not in known), None) if body else None:
        raise Invalid(f"No object type {unknown} in this project's schema.")


def save_draft(project: Project, calculation_id: str, req: SaveDraft) -> CalculationView:
    _known_objects(req.body, project_schemas(project))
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
        _known_objects(body, schemas)
        try:
            trees = compute.parse_ways(body, result[0], schemas.for_parsing(current.addon_id), schemas.object_fields())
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
    return compute.calculation_of(stored, result[0], schemas.all_fields(), schemas.object_fields()), stored


def try_out(project: Project, calculation_id: str, req: TryRequest, run_store: RunStore, flows: FlowStore) -> TryResult:
    """What the formula gives for every company in the year, with nothing stored."""
    row = store.get_row(project.project_id, calculation_id)
    schemas = project_schemas(project)
    result = compute.result_field(schemas, row.field_id)
    if result is None:
        raise Invalid(f"{row.name} is no longer in the schema.")
    _known_objects(req.body, schemas)
    fields, all_fields, object_fields = schemas.for_parsing(row.addon_id), schemas.all_fields(), schemas.object_fields()
    per_way: list[Tree | None] = []  # one entry per way: its tree, or None where it has an error
    errors: list[WayError | None] = []
    for text in req.body.ways:
        try:
            per_way.append(compute.parse_ways(req.body.model_copy(update={"ways": [text]}), result[0], fields, object_fields)[0])
            errors.append(None)
        except FormulaError as why:
            per_way.append(None)
            errors.append(WayError(**compute.error_of(why)))
    trees = [tree for tree in per_way if tree is not None]
    cells, companies = project_results.calculation_cells(project, run_store, flows), project_results.companies_of(project)
    group = compute.group_of(req.body.group)
    base = Calculation(result[0], all_fields, trees, req.body.scope, group, object_fields, req.body.figures or {}, req.body.objects or {})
    # The approved cases apply, and the case a person is trying takes the place of its company's approved one.
    cases = case_bodies.approved(calculation_id)
    approved = dict(cases)  # the trial case takes the place of its company's: what the company has now is the approved one
    proposed = {(c.company_id, c.year): c.case_id for c in store.cases_in_state([calculation_id], "proposed")}
    trying = _company_of(project, req.case.company_id) if req.case else None
    picking = case_bodies.companies_that_pick(cases) | ({trying} if trying else set())
    alternatives = project_results.stored_values(project, run_store, flows, picking) if picking else {}
    if req.case and trying:
        body = case_bodies.stored_body(req.case.body, req.year, base, fields, cells.get(trying, []), alternatives[trying])
        cases[trying, req.year] = case_bodies.own_case(body, TRIAL, req.year)

    def calculate(ways: list, company: str, case: OwnCase | None = None) -> Result:
        calculation = replace(base, ways=ways)
        read = {*compute.field_ids(*ways), result[0].id, *(compute.field_ids(case.formula) if case and case.formula else ())}
        return solve(calculation, [c for c in cells.get(company, ()) if c.field_id in read], req.year, parts_for(cases, company, req.year), case,
                     alternatives.get(company), objects_for(cases, company, req.year))

    works_for = [sum(calculate([tree], company).state in ("check", "waiting", "calculated") for company in companies) if tree else 0
                 for tree in per_way]
    released = _stored_calculation(row, schemas)
    before = {c: _released_value(released, cells, c, req.year, approved, alternatives) for c in companies} if released else {}
    numbers = [n for n, tree in enumerate(per_way, 1) if tree is not None]  # a way's number counts the ways with an error too
    rows = []
    for company in companies:
        case = cases.get((company, req.year))
        made = _numbered(calculate(trees, company, case), numbers) if trees else Result("missing", reason="Write a formula.")
        rows.append(_row_view(company, req.year, made, before.get(company), case.case_id if case and case.case_id != TRIAL else None,
                              proposed.get((company, req.year))))
    return TryResult(errors=errors, works_for=works_for, rows=rows)


def _numbered(result: Result, numbers: list[int]) -> Result:
    return replace(result, way=numbers[result.way - 1]) if result.way else result


def _released_value(released: tuple[Calculation, dict], cells: dict[str, list[Cell]], company: str, year: int, approved: Mapping[tuple[str, int], OwnCase],
                    alternatives: Mapping[str, Mapping[tuple[str, int], list[Cell]]]) -> float | str | None:
    """What the company has now: the released formula with its approved case."""
    calculation, stored = released
    return compute.results_of(calculation, stored, cells, [company], [year], approved, alternatives)[company, year].result.value


def _line(row: store.Row, schemas: ProjectSchemas, counts: Counter) -> CalculationLine:
    return CalculationLine(
        calculation_id=row.calculation_id, field_id=row.field_id, addon_id=row.addon_id, name=row.name, unit=_unit_of(schemas, row.field_id),
        released_version=row.released_version, has_draft=row.draft is not None, has_suggestion=row.suggestion is not None,
        counts=Counts(**counts))


def listing(project: Project, run_store: RunStore, flows: FlowStore) -> CalculationList:
    # read before the results: a calculation that ends in between is still "running", so the screen reads again
    running = has_active_job(get_settings().postgres_dsn, store.KIND, "project_id", project.project_id)
    rows = store.list_rows(project.project_id)
    schemas = project_schemas(project)
    results_of = store.current_results(r.calculation_id for r in rows)
    load = cache(lambda: project_results.calculation_cells(project, run_store, flows))  # read once for all calculations, and only when a row exists

    def picked(companies: set[str]):  # read only for a row with a pick
        return project_results.stored_values(project, run_store, flows, companies)

    results_of = {k: overlay.current(found, load, picked) for k, found in results_of.items()}
    year = project_results.default_year(project, run_store, flows) or max(
        (r.year for found in results_of.values() for r in found), default=None)
    lines = [
        _line(row, schemas, Counter(r.state for r in results_of[row.calculation_id] if r.year == year and r.version == row.released_version))
        for row in rows]
    last = store.finished_last(project.project_id)
    return CalculationList(
        year=year, last_run_at=last.isoformat() if last else None, calculations=lines, running=running)


def results(project: Project, calculation_id: str, year: int | None, run_store: RunStore, flows: FlowStore, company_id: str | None = None) -> Results:
    """With `company_id`: only that company's rows, each input with its document and page."""
    row = store.get_row(project.project_id, calculation_id)
    found = overlay.current([r for r in store.current_results([calculation_id])[calculation_id] if r.version == row.released_version],
                            lambda: project_results.calculation_cells(project, run_store, flows),
                            lambda companies: project_results.stored_values(project, run_store, flows, companies))
    shown = year if year is not None else project_results.default_year(project, run_store, flows) or max((r.year for r in found), default=None)
    proposed = {(c.company_id, c.year): c.case_id for c in store.cases_in_state([calculation_id], "proposed")}
    rows = [_view_of(r.company_id, r.year, r.result, case_id=r.case_id, open_case=proposed.get((r.company_id, r.year)))
            for r in found if r.year == shown and company_id in (None, r.company_id)]
    if company_id:
        sources.add_sources(rows, run_store)
    return Results(year=shown, rows=rows)


def run(project: Project, settings: Settings) -> Queued:
    return Queued(queued=step.queue(project.project_id, settings))


def _company_of(project: Project, company_id: str) -> str:
    if company_id not in project_results.companies_of(project):
        raise Invalid(f"{company_id} is no company of this project.")
    return company_id


def released_calculation(project: Project, calculation_id: str) -> tuple[store.Row, ProjectSchemas, Calculation, dict]:
    row = store.get_row(project.project_id, calculation_id)
    schemas = project_schemas(project)
    found = _stored_calculation(row, schemas)
    if found is None:
        raise Conflict(f"{row.name} has no released formula, so there is nothing to make a case for.")
    return row, schemas, found[0], found[1]


def _case_views(project: Project, row: store.Row, calculation: Calculation, stored: dict, cases: list[store.CaseRow], run_store: RunStore,
                flows: FlowStore) -> list[CalculationCase]:
    """The cases with the result each gives by itself: the company's values, its approved cases' parts, and this case."""
    if not cases:
        return []
    cells = project_results.calculation_cells(project, run_store, flows)
    alternatives = project_results.stored_values(project, run_store, flows, {c.company_id for c in cases})
    approved = case_bodies.approved(row.calculation_id)
    out = []
    for c in cases:
        own = case_bodies.own_case(c.body, c.case_id, c.year)
        mine = {**approved, (c.company_id, c.year): own}
        made = compute.one_result(calculation, stored, cells.get(c.company_id, []), c.year, own, parts_for(mine, c.company_id, c.year),
                                  alternatives.get(c.company_id), objects_for(mine, c.company_id, c.year))
        out.append(CalculationCase(
            case_id=c.case_id, company_id=c.company_id, year=c.year, state=c.state, author=c.author, reason=c.reason, body=case_bodies.body_of(c.body),
            note=c.note, decided_by=c.decided_by, result=_view_of(c.company_id, c.year, compute.result_json(made.result), case_id=c.case_id)))
    return out


def _prepared_case(project: Project, calculation_id: str, req: NewCase, run_store: RunStore, flows: FlowStore):
    """Checks a case and keeps what it needs: the calculation, the company's cells and other stored values, and the body a case stores."""
    row, schemas, calculation, stored = released_calculation(project, calculation_id)
    company = _company_of(project, req.company_id)
    cells = project_results.calculation_cells(project, run_store, flows).get(company, [])
    alternatives = project_results.stored_values(project, run_store, flows, [company])[company]
    body = case_bodies.stored_body(req.body, req.year, calculation, schemas.for_parsing(row.addon_id), cells, alternatives)
    return row, calculation, stored, company, cells, alternatives, body


def save_case(project: Project, calculation_id: str, req: NewCase, by: Principal, run_store: RunStore, flows: FlowStore,
              state: Literal["proposed", "suggested"] = "proposed") -> CalculationCase:
    """`state` `suggested`: the agent's case, which no result waits for until a person takes it."""
    row, calculation, stored, company, _, _, body = _prepared_case(project, calculation_id, req, run_store, flows)
    saved = store.add_case(project.project_id, calculation_id, company, req.year, by, req.reason, body, state)
    return _case_views(project, row, calculation, stored, [saved], run_store, flows)[0]


@dataclass(frozen=True)
class CasePreview:
    """What a case would give, with nothing stored."""

    calculation: Calculation
    stored: dict
    cells: list[Cell]
    alternatives: Mapping[tuple[str, int], list[Cell]]
    result: ResultView


def preview_case(project: Project, calculation_id: str, req: NewCase, run_store: RunStore, flows: FlowStore) -> CasePreview:
    """The checks of `save_case` and the result the case gives, as the panel shows it; nothing is stored."""
    _, calculation, stored, company, cells, alternatives, body = _prepared_case(project, calculation_id, req, run_store, flows)
    own = case_bodies.own_case(body, TRIAL, req.year)
    mine = {**case_bodies.approved(calculation_id), (company, req.year): own}
    made = compute.one_result(calculation, stored, cells, req.year, own, parts_for(mine, company, req.year), alternatives, objects_for(mine, company, req.year))
    return CasePreview(calculation, stored, cells, alternatives, _row_view(company, req.year, made.result))


@dataclass(frozen=True)
class Gives:
    """What a formula would give in the default year: how many companies it works for (as `Works for`), and every company's result."""

    year: int
    works_for: int
    companies: int
    rows: list[ResultView]


def formula_gives(project: Project, at: Located | None, result: FormulaField, formula: str, run_store: RunStore, flows: FlowStore) -> Gives | None:
    """The formula tried on the project's values in the default year, as the editor tries it; nothing is stored. `at` None: a field that is
    not yet in the schema. None when the project has no year yet."""
    year = project_results.default_year(project, run_store, flows)
    if year is None:
        return None
    if at is not None and at.row is not None:
        tried = try_out(project, at.row.calculation_id, TryRequest(body=formula_body(project, at, formula), year=year), run_store, flows)
        return Gives(year, tried.works_for[0], len(tried.rows), tried.rows)
    schemas = project_schemas(project)
    tree = read_way(formula, result, schemas.for_parsing(at.addon_id if at else None))
    calculation = Calculation(result, schemas.all_fields(), [tree], None, None, schemas.object_fields())
    cells, companies = project_results.calculation_cells(project, run_store, flows), project_results.companies_of(project)
    reads = {*compute.field_ids(tree), result.id}
    made = {c: solve(calculation, [x for x in cells.get(c, ()) if x.field_id in reads], year, {}, None, None) for c in companies}
    return Gives(year, sum(r.state in ("check", "waiting", "calculated") for r in made.values()), len(companies),
                 [_row_view(c, year, r) for c, r in made.items()])


def list_cases(project: Project, calculation_id: str, company_id: str | None, year: int | None, run_store: RunStore, flows: FlowStore) -> CaseList:
    row = store.get_row(project.project_id, calculation_id)
    found = _stored_calculation(row, project_schemas(project))
    cases = store.list_cases(project.project_id, calculation_id, company_id, year)
    return CaseList(cases=_case_views(project, row, *found, cases, run_store, flows) if found else [])


def decide_case(project: Project, calculation_id: str, case_id: str, req: DecideCase, by: Principal, run_store: RunStore, flows: FlowStore,
                settings: Settings) -> CalculationCase:
    row, _, calculation, stored = released_calculation(project, calculation_id)
    done = store.decide(project.project_id, calculation_id, case_id, req.decision, by, req.note)
    if req.decision in ("approve", "end"):  # only an approved case changes a stored result
        _requeue(project.project_id, settings)
    return _case_views(project, row, calculation, stored, [done], run_store, flows)[0]


def stored_values(project: Project, calculation_id: str, company_id: str, run_store: RunStore, flows: FlowStore) -> StoredValuesList:
    """The values a company has stored for the inputs of the formula, in any run: what `Change` offers instead of the one the project shows."""
    _, _, calculation, stored = released_calculation(project, calculation_id)
    company = _company_of(project, company_id)
    reads, names = set(compute.field_ids(*stored["ways"])), {f.id: f.name for f in calculation.fields}
    found = project_results.stored_values(project, run_store, flows, [company])[company]
    return StoredValuesList(fields=[
        StoredValues(field_id=field_id, name=names[field_id], year=year, values=[
            _stored_value(c) for c in cells])
        for (field_id, year), cells in sorted(found.items()) if field_id in reads])
