"""From a stored formula and the project's cells to the result of every company and year (spec calculation-workbench, "How a result is made")."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass

from arp.core.rule_formula import FormulaError, FormulaField, FormulaTable, Tree, write_calculation
from arp.core.rule_formula.tree import walk
from arp.domains.argus.calculations.fields import ProjectSchemas
from arp.domains.argus.calculations.model import Calculation, Cell, Group, Input, ObjectField, OwnCase, Result, read_way
from arp.domains.argus.calculations.solve import fingerprint, objects_for, parts_for, pick_watch, solve
from arp.domains.argus.calculations.tables import table_watch
from arp.domains.argus.calculations.views import Body, GroupBody
from arp.schemas.datapoints import FieldDefinition


def trees_of(tree: Tree) -> list[Tree]:
    return [*(step["formula"] for step in tree["steps"]), tree["result"]]


def field_ids(*ways: Tree) -> list[str]:
    """The ids of the fields the ways read, each once, in the order of the formula."""
    return list(dict.fromkeys(node["field"] for tree in ways for part in trees_of(tree) for node in walk(part) if "field" in node))


def group_of(body: GroupBody | dict | None) -> Group | None:
    if body is None:
        return None
    g = GroupBody.model_validate(body) if isinstance(body, dict) else body
    return Group(g.name, tuple(g.choices))


_BULK = re.compile(r"\b(total|shares)\(\s*\[([^\]]+)\]")


def misused_total(text: str, fields: list[FormulaField], object_fields: Mapping[str, ObjectField]) -> FormulaError | None:
    """`total` and `shares` read the rows for segments, so an object field in them is an error: it has a row per object."""
    ids = {f.name.strip().casefold(): f.id for f in fields}
    for found in _BULK.finditer(text):
        name = found.group(2).strip()
        if ids.get(name.casefold()) in object_fields:
            return FormulaError(f"{name} has values per object. total and shares read segments only.", (found.start(2) - 1, found.end(2) + 1))
    return None


def parse_way(text: str, body: Body, result: FormulaField, fields: list[FormulaField], object_fields: Mapping[str, ObjectField] | None = None) -> Tree:
    """The tree of one way; raises its `FormulaError`."""
    if object_fields and (problem := misused_total(text, fields, object_fields)):
        raise problem
    return read_way(text, result, fields, group_of(body.group))


def parse_ways(body: Body, result: FormulaField, fields: list[FormulaField], object_fields: Mapping[str, ObjectField] | None = None) -> list[Tree]:
    """The trees of all ways; raises the `FormulaError` of the first way that is wrong."""
    return [parse_way(text, body, result, fields, object_fields) for text in body.ways]


def stored_body(body: Body, trees: list[Tree], all_fields: list[FormulaField]) -> dict:
    """What a released version keeps: trees naming fields by id, and the names to say what is gone. The figures and objects stay out when empty."""
    names = {f.id: f.name for f in all_fields}
    return {"ways": trees, "scope": body.scope, "group": body.group.model_dump() if body.group else None,
            "names": {i: names.get(i, i) for i in field_ids(*trees)},
            **({"figures": body.figures} if body.figures else {}), **({"objects": body.objects} if body.objects else {})}


def body_of(stored: dict, all_fields: list[FormulaField], tables: Mapping[str, FormulaTable]) -> Body:
    """The released version as the text a person reads, with the names the schema and the reference tables have now (a field that is gone keeps its old name)."""
    known = {f.id: f for f in all_fields}
    fields = [*all_fields, *(FormulaField(i, name, "number") for i, name in stored["names"].items() if i not in known)]
    return Body(ways=[write_calculation(tree, fields, tables) for tree in stored["ways"]], scope=stored["scope"], group=stored["group"],
                figures=stored.get("figures"), objects=stored.get("objects"))


def missing_field(stored: dict, all_fields: Iterable[FormulaField]) -> str | None:
    known = {f.id for f in all_fields}
    gone = next((i for i in field_ids(*stored["ways"]) if i not in known), None)
    return f"{stored['names'][gone]} is no longer in the schema." if gone else None


def calculation_of(stored: dict, result: FormulaField, all_fields: list[FormulaField], object_fields: Mapping[str, ObjectField] | None = None) -> Calculation:
    return Calculation(result, all_fields, stored["ways"], stored["scope"], group_of(stored["group"]), object_fields or {}, stored.get("figures") or {},
                       stored.get("objects") or {})


def result_field(schemas: ProjectSchemas, field_id: str) -> tuple[FormulaField, FieldDefinition] | None:
    found = schemas.definition(field_id)
    return None if found is None else (next(f for f in found[0].formula_fields() if f.id == field_id), found[1])


def input_json(i: Input) -> dict:
    """What a stored input says; the keys for objects stay out when empty, so results made before them are the same."""
    c = i.cell
    return {"field_id": i.field_id, "name": i.name, "year": i.year, "part": i.part, "value": c.value if c else None, "unit": c.unit if c else None,
            "status": c.status if c else None, "origin": i.origin, "run_id": c.run_id if c else None, "item_key": c.item_key if c else None,
            **({"object": i.object} if i.object else {}), **({"answers": dict(i.answers)} if i.answers else {}),
            **({"assumed": dict(i.assumed)} if i.assumed else {})}


def result_json(r: Result) -> dict:
    return {"state": r.state, "value": r.value, "unit": r.unit, "parts": [{"name": s.name, "share": s.share} for s in r.parts] if r.parts else None,
            "reason": r.reason, "way": r.way, "worked": r.worked, "inputs": [input_json(i) for i in r.inputs], "printed": r.printed,
            "printed_unit": r.printed_unit, "gap": r.gap,
            **({"tables": [asdict(t) for t in r.tables]} if r.tables else {}),
            **({"objects": [{"type_id": o.type_id, "name": o.name, "options": list(o.options), "chosen": o.chosen} for o in r.objects]} if r.objects else {})}


@dataclass(frozen=True)
class Made:
    result: Result
    watched: list
    case_id: str | None = None  # the approved case this result is made with


def years_of(cells_by_company: Mapping[str, list[Cell]], companies: Iterable[str], read: set[str]) -> list[int]:
    """The years in which any company has a cell for a field the ways read."""
    return sorted({c.year for company in companies for c in cells_by_company.get(company, ()) if c.field_id in read})


def one_result(calculation: Calculation, stored: dict, cells: list[Cell], year: int, case: OwnCase | None, answers: Mapping[str, str],
               alternatives: Mapping[tuple[str, int], list[Cell]] | None = None, objects: Mapping[str, str] | None = None) -> Made:
    """One company's result for a year, made with its case if it has one. A formula that reads a field the schema lost is refused."""
    gone = missing_field(stored, calculation.fields) or (case and case.formula and missing_field({"ways": [case.formula], "names": case.names}, calculation.fields))
    if gone:
        return Made(Result("refused", reason=gone), [])
    read = {*field_ids(*stored["ways"]), calculation.result.id, *(field_ids(case.formula) if case and case.formula else ())}
    cells = [c for c in cells if c.field_id in read]
    made = solve(calculation, cells, year, answers, case, alternatives, objects)
    return Made(made, [*fingerprint(cells, (r for r in made.reads if not r.table)), *table_watch(calculation.tables, made.reads), *(pick_watch(case.values, year, alternatives or {}) if case else [])], case and case.case_id)


def results_of(calculation: Calculation, stored: dict, cells_by_company: Mapping[str, list[Cell]], companies: list[str],
               years: list[int] | None = None, cases: Mapping[tuple[str, int], OwnCase] | None = None,
               alternatives: Mapping[str, Mapping[tuple[str, int], list[Cell]]] | None = None) -> dict[tuple[str, int], Made]:
    """Every company's result for each year, made with the approved `cases` (company, year -> case). A year a case is for counts for its company."""
    cases = cases or {}
    shared = years if years is not None else years_of(cells_by_company, companies, set(field_ids(*stored["ways"])))
    out: dict[tuple[str, int], Made] = {}
    for company in companies:
        for year in years if years is not None else sorted({*shared, *(y for c, y in cases if c == company)}):
            out[company, year] = one_result(calculation, stored, cells_by_company.get(company, []), year, cases.get((company, year)),
                                            parts_for(cases, company, year), (alternatives or {}).get(company), objects_for(cases, company, year))
    return out


def error_of(why: FormulaError) -> dict:
    return {"message": why.message, "start": why.start, "end": why.end}
