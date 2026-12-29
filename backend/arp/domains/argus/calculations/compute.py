"""From a stored formula and the project's cells to the result of every company and year (spec calculation-workbench, "How a result is made")."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from arp.core.rule_formula import FormulaError, FormulaField, Tree, write_calculation
from arp.core.rule_formula.tree import walk
from arp.domains.argus.calculations.fields import ProjectSchemas
from arp.domains.argus.calculations.model import Calculation, Cell, Group, Input, Result, read_way
from arp.domains.argus.calculations.solve import fingerprint, solve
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


def parse_ways(body: Body, result: FormulaField, fields: list[FormulaField]) -> list[Tree]:
    """The trees of all ways; raises the `FormulaError` of the first way that is wrong."""
    group = group_of(body.group)
    return [read_way(text, result, fields, group) for text in body.ways]


def stored_body(body: Body, trees: list[Tree], all_fields: list[FormulaField]) -> dict:
    """What a released version keeps: trees naming fields by id, and the names to say what is gone."""
    names = {f.id: f.name for f in all_fields}
    return {"ways": trees, "scope": body.scope, "group": body.group.model_dump() if body.group else None,
            "names": {i: names.get(i, i) for i in field_ids(*trees)}}


def body_of(stored: dict, all_fields: list[FormulaField]) -> Body:
    """The released version as the text a person reads, with the names the schema has now (a field that is gone keeps its old name)."""
    known = {f.id: f for f in all_fields}
    fields = [*all_fields, *(FormulaField(i, name, "number") for i, name in stored["names"].items() if i not in known)]
    return Body(ways=[write_calculation(tree, fields) for tree in stored["ways"]], scope=stored["scope"], group=stored["group"])


def missing_field(stored: dict, all_fields: Iterable[FormulaField]) -> str | None:
    known = {f.id for f in all_fields}
    gone = next((i for i in field_ids(*stored["ways"]) if i not in known), None)
    return f"{stored['names'][gone]} is no longer in the schema." if gone else None


def calculation_of(stored: dict, result: FormulaField, all_fields: list[FormulaField]) -> Calculation:
    return Calculation(result, all_fields, stored["ways"], stored["scope"], group_of(stored["group"]))


def result_field(schemas: ProjectSchemas, field_id: str) -> tuple[FormulaField, FieldDefinition] | None:
    found = schemas.definition(field_id)
    return None if found is None else (next(f for f in found[0].formula_fields() if f.id == field_id), found[1])


def input_json(i: Input) -> dict:
    c = i.cell
    return {"field_id": i.field_id, "name": i.name, "year": i.year, "part": i.part, "value": c.value if c else None, "unit": c.unit if c else None,
            "status": c.status if c else None, "origin": "read", "run_id": c.run_id if c else None, "item_key": c.item_key if c else None}


def result_json(r: Result) -> dict:
    return {"state": r.state, "value": r.value, "unit": r.unit, "parts": [{"name": s.name, "share": s.share} for s in r.parts] if r.parts else None,
            "reason": r.reason, "way": r.way, "worked": r.worked, "inputs": [input_json(i) for i in r.inputs], "printed": r.printed,
            "printed_unit": r.printed_unit, "gap": r.gap}


@dataclass(frozen=True)
class Made:
    result: Result
    watched: list


def years_of(cells_by_company: Mapping[str, list[Cell]], companies: Iterable[str], read: set[str]) -> list[int]:
    """The years in which any company has a cell for a field the ways read."""
    return sorted({c.year for company in companies for c in cells_by_company.get(company, ()) if c.field_id in read})


def results_of(calculation: Calculation, stored: dict, cells_by_company: Mapping[str, list[Cell]], companies: list[str],
               years: list[int] | None = None) -> dict[tuple[str, int], Made]:
    """Every company's result for each year. A formula that reads a field the schema lost is refused everywhere."""
    gone = missing_field(stored, calculation.fields)
    read = set(field_ids(*stored["ways"])) | {calculation.result.id}
    out: dict[tuple[str, int], Made] = {}
    for year in years if years is not None else years_of(cells_by_company, companies, read - {calculation.result.id}):
        for company in companies:
            if gone:
                out[company, year] = Made(Result("refused", reason=gone), [])
                continue
            cells = [c for c in cells_by_company.get(company, ()) if c.field_id in read]
            made = solve(calculation, cells, year)
            out[company, year] = Made(made, fingerprint(cells, made.reads))
    return out


def error_of(why: FormulaError) -> dict:
    return {"message": why.message, "start": why.start, "end": why.end}
