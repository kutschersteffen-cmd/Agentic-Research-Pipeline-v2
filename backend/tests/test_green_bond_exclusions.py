"""Green Bonds: excluded activities in the uses of the proceeds, and the other checks around a bond. Invented data."""

from __future__ import annotations

import pytest

from arp.domains.argus.green_bonds.bond_checks import Link, checks
from arp.domains.argus.green_bonds.exclusions import exclusions
from arp.domains.argus.green_bonds.model import Figure, Pool
from arp.domains.argus.green_bonds.package import DocumentEntry


def _figure(field: str, value: float | None = None, **changes) -> Figure:
    base = {"figure_id": 1, "ref": f"{field}-{value}", "version": 1, "field": field, "value": value, "unit": "EUR", "document": "report.pdf", "page": 3, "quote": "as printed"}
    return Figure(**{**base, **changes})


def _use(label: str, value: float | None = 10, category: str = "Other") -> Figure:
    return _figure("use_of_proceeds", value, label=label, category=category, ref=label)


def _pool(*figures: Figure, state: str = "read") -> Pool:
    return Pool(pool_id="p", name="Report", level="bond", report_state=state, figures=list(figures))


def _found(*figures: Figure, relation: str = "covers", european: bool = False, issued: int | None = 2025, state: str = "read"):
    return exclusions([(relation, _pool(*figures, state=state))], european, issued, 2026)


@pytest.mark.parametrize(("label", "share", "state"), [
    ("Solar parks", 100, "fine"),
    ("Natural gas network", 50, "person"), ("Natural gas network", 49, "fine"),
    ("Gas distribution network for biomethane", 100, "fine"),
    ("Diesel replacement", 10, "person"), ("Diesel replacement", 9, "fine"),
    ("Coal phase-out", 1, "person"),
    ("Tobacco sorting", 0.1, "person"), ("Weapons", 0.1, "person"),
    ("Hydropower plants", 50, "person"), ("Biomass plant", 49, "fine"),
])
def test_a_person_looks_where_the_uses_reach_the_limit_of_the_regulation(label, share, state):
    assert _found(_use(label, share), _use("Bicycle paths", 100 - share)).state == state


def test_money_not_spent_yet_does_not_hide_an_excluded_activity():
    gas, rest, waiting = _use("Natural gas network", 60), _use("Bicycle paths", 40), _use("Cash", 900, "Unallocated")
    found = _found(gas, rest, waiting)
    [row] = [r for r in found.rows if r.point == "f"]
    assert (found.state, row.share, row.uses) == ("person", 0.6, ["Natural gas network"])


def test_a_hit_without_amounts_goes_to_a_person():
    [row] = [r for r in _found(_use("Natural gas network", None)).rows if r.point == "f"]
    assert (row.state, row.share) == ("person", None)


def test_a_european_green_bond_needs_no_check():
    found = _found(_use("Natural gas network"), european=True)
    assert (found.state, found.conduct) == ("not_needed", "not_needed")


@pytest.mark.parametrize(("issued", "state"), [(2024, "person"), (2025, "open"), (None, "open")])
def test_without_a_report_a_person_looks_from_the_second_year_on(issued, state):
    assert exclusions([], False, issued, 2026).state == state


def test_a_young_bond_is_judged_by_the_uses_of_an_older_one():
    assert _found(_use("Natural gas network"), relation="older_bond").state == "person"
    assert _found(_use("Natural gas network"), relation="older_bond").note.startswith("The uses of an older bond")


def test_a_report_without_a_split_leaves_the_question_open():
    assert _found(_figure("ghg_avoided", 5)).state == "open"


def test_the_conduct_of_the_issuer_needs_a_source():
    assert _found(_use("Solar parks")).conduct == "open"
    said = _found(_use("Solar parks"), _figure("issuer_conduct", value_text="fine", label="Rating agency"))
    assert (said.conduct, said.conduct_note) == ("fine", "Rating agency, page 3: “as printed”")


def _checks(*links: Link, documents: dict | None = None) -> dict[str, str]:
    return {c.key: c.state for c in checks(list(links), documents or {}, 2025, 2026)}


def test_a_report_of_the_issuer_proves_the_label_and_an_older_bond_does_not():
    report = _pool(_use("Solar parks"))
    assert _checks(Link(relation="covers", pool=report))["label"] == "fine"
    assert _checks(Link(relation="older_bond", pool=report))["label"] == "open"
    assert _checks()["label"] == "open"


def test_each_document_needs_kind_and_date_and_each_report_a_person():
    link = Link(relation="covers", pool=_pool(_use("Solar parks")))
    before, dated = _checks(link), {"report.pdf": DocumentEntry(document="report.pdf", kind="report", dated="2026-04")}
    after = _checks(link.model_copy(update={"confirmed_by": "ana"}), documents=dated)
    assert (before["documents"], before["assignment"]) == ("person", "person")
    assert (after["documents"], after["assignment"]) == ("fine", "fine")
