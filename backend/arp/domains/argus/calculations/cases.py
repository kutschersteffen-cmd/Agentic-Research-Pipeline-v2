"""A company's own case for one calculation and year (spec calculation-workbench, "The single case"): checked and stored, read back for
the engine, and the rule for which parts count in which year."""

from __future__ import annotations

from collections.abc import Mapping

from arp.core.rule_formula import FormulaError, FormulaField
from arp.core.rule_formula.tree import full_date, is_number
from arp.domains.argus.calculations import store
from arp.domains.argus.calculations.compute import field_ids, misused_total
from arp.domains.argus.calculations.model import Calculation, Cell, Choice, OwnCase, read_way
from arp.domains.argus.calculations.shares import LEAVE_OUT, NOT_ASSIGNED
from arp.domains.argus.calculations.solve import held
from arp.domains.argus.calculations.views import CaseBody
from arp.domains.argus.projects.store import Invalid


def stored_body(body: CaseBody, year: int, calculation: Calculation, parse_fields: list[FormulaField], cells: list[Cell],
                alternatives: Mapping[tuple[str, int], list[Cell]]) -> dict:
    """What a case keeps: its body, what each input showed now, and the tree of its formula (which names fields by id). Raises `Invalid`."""
    out: dict = {}
    names = {f.id: f.name for f in calculation.fields}
    ways = calculation.ways
    if body.formula:
        try:
            if problem := misused_total(body.formula, parse_fields, calculation.object_fields):
                raise problem
            tree = read_way(body.formula, calculation.result, parse_fields, calculation.group)
        except FormulaError as why:
            raise Invalid(why.message) from why
        ways = [tree]
        out |= {"formula": body.formula, "tree": tree, "names": {i: names.get(i, i) for i in field_ids(tree)}}
    out |= _values(body, year, {f.id: f for f in calculation.fields if f.id in set(field_ids(*ways))}, cells, alternatives)
    if body.parts:
        out["parts"] = _parts(body.parts, calculation)
    if body.objects:
        known = {o.type_id for o in calculation.object_fields.values()}
        if unknown := next((t for t in body.objects if t not in known), None):
            raise Invalid(f"No object type {unknown} in this project's schema.")
        out["objects"] = body.objects
    if body.accepted:
        out["accepted"] = body.accepted
    if not any(key in out for key in ("values", "parts", "formula", "objects", "accepted")):
        raise Invalid("A case changes something: an input, the parts, the object, the formula or the check it accepts.")
    return out


_OWN = {  # kind of field -> what its own value must be, and how the message says it
    "number": (is_number, "a number"), "yes_no": (lambda v: isinstance(v, bool), "a yes or no"), "text": (lambda v: isinstance(v, str), "a text"),
    "date": (lambda v: isinstance(v, str) and full_date(v) == v, "a date"),
}


def _values(body: CaseBody, year: int, reads: Mapping[str, FormulaField], cells: list[Cell],
            alternatives: Mapping[tuple[str, int], list[Cell]]) -> dict:
    if not body.values:
        return {}
    held_cells, saw = held(cells), {}
    for key, value in body.values.items():
        field_id, _, at = key.partition("@")
        if field_id not in reads or (at and not (at.isascii() and at.isdigit())):
            raise Invalid(f"{key} is not an input of this calculation.")
        slot = (field_id, int(at) if at else year)
        saw[key] = held_cells.shown_at(slot)
        if value.pick and not any((c.run_id, c.item_key) == (value.pick.run_id, value.pick.item_key) for c in alternatives.get(slot, ())):
            raise Invalid(f"That is not one of the values of this company for {reads[field_id].name} in {slot[1]}.")
        fits, needs = _OWN[reads[field_id].kind]
        if value.own is not None and not fits(value.own):
            raise Invalid(f"{reads[field_id].name} needs {needs}.")
        if value.own is not None and reads[field_id].choices:
            try:
                reads[field_id].choice(value.own)
            except FormulaError as why:
                raise Invalid(why.message) from why
    return {"values": {key: value.model_dump(exclude_none=True) for key, value in body.values.items()}, "shown": saw}


def _parts(parts: Mapping[str, str], calculation: Calculation) -> dict[str, str]:
    group = calculation.group
    if group is None:
        raise Invalid("This calculation has no group list to sort parts into.")
    wrong = next((c for c in parts.values() if c not in (*group.choices, NOT_ASSIGNED, LEAVE_OUT)), None)
    if wrong is not None:
        raise Invalid(f"“{wrong}” is no {group.name}, “{NOT_ASSIGNED}” or “{LEAVE_OUT}”.")
    return dict(parts)


def body_of(stored: dict) -> CaseBody:
    """What the API shows: the keys the case uses."""
    return CaseBody.model_validate({key: stored[key] for key in ("values", "parts", "formula", "objects", "accepted") if stored.get(key)})


def own_case(stored: dict, case_id: str, year: int) -> OwnCase:
    saw = stored.get("shown", {})
    values = {key: Choice(pick=(v["pick"]["run_id"], v["pick"]["item_key"]) if "pick" in v else None, own=v.get("own"),
                          leave_out=bool(v.get("leave_out")), shown=saw.get(key)) for key, v in stored.get("values", {}).items()}
    return OwnCase(case_id, year, values, stored.get("parts", {}), stored.get("tree"), stored.get("names", {}),
                   (stored["accepted"],) if isinstance(stored.get("accepted"), str) else tuple(stored.get("accepted") or ()), stored.get("objects", {}))


def approved(calculation_id: str) -> dict[tuple[str, int], OwnCase]:
    """The approved cases of a calculation, by company and year."""
    return {(c.company_id, c.year): own_case(c.body, c.case_id, c.year) for c in store.cases_in_state([calculation_id], "approved")}


def companies_that_pick(cases: Mapping[tuple[str, int], OwnCase]) -> set[str]:
    """The companies with a case that takes an input from another stored value."""
    return {company for (company, _), case in cases.items() if any(v.pick for v in case.values.values())}
