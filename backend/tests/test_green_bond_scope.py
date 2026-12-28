"""How a use of proceeds stands to the text of ICMA's principles and of the European Green Bond Standard."""

import json
import os
from pathlib import Path

import pytest

from arp.domains.argus.green_bonds.model import Figure
from arp.domains.argus.green_bonds.scope import uses_in_scope, verdicts


def _use(label: str | None, category: str | None = "Alternative Energy", value: float | None = 10) -> Figure:
    return Figure(figure_id=1, version=1, ref=f"{label}{value}", field="use_of_proceeds", value=value, unit="EUR", category=category, label=label, document="report.pdf", page=1, quote="q")


@pytest.mark.parametrize(("label", "category", "icma", "eu"), [
    ("Solar", "Alternative Energy", "in_scope", "with_condition"),
    ("Power purchase agreements", "Alternative Energy", "silent", "out_of_scope"),
    ("Wind and solar REPAs", "Alternative Energy", "silent", "out_of_scope"),
    ("H2-ready gas network", "Other", "silent", "with_condition"),
    ("Network connecting biomethane plants", "Other", "with_condition", "with_condition"),
    ("Waste-to-energy", "Pollution Prevention and Control", "with_condition", "out_of_scope"),
    ("Fibre network", "Energy Efficiency", "silent", "out_of_scope"),
    ("Employment support", "Other", "out_of_scope", "out_of_scope"),
    ("Hydropower", "Alternative Energy", "in_scope", "with_condition"),
    ("EPC 'B' rated homes", "Green Building", "in_scope", "out_of_scope"),
    ("EPC 'A' rated homes", "Green Building", "in_scope", "with_condition"),
    ("Replacement of rolling stock", "Low-carbon Transportation", "in_scope", "with_condition"),
    ("Various", "Mixed", "silent", "with_condition"),
    ("District heating network", "Energy Efficiency", "with_condition", "with_condition"),
    ("Pollution Prevention and Control", "Pollution Prevention and Control", "needs_person", "with_condition"),
    (None, "Pollution Prevention and Control", "needs_person", "with_condition"),
    ("Pollution prevention and control: waste collection", "Pollution Prevention and Control", "in_scope", "with_condition"),
    ("Circular economy adapted products and processes", "Circular Economy", "in_scope", "needs_person"),
    ("Sustainable Products and Materials", "Circular Economy", "with_condition", "needs_person"),
    (None, "Unallocated", "not_allocated", "not_allocated")])
def test_the_text_of_each_standard_decides(label, category, icma, eu):
    found = verdicts(_use(label, category), taxonomy_met=False)
    assert tuple(v.scope for v in found) == (icma, eu) and all(v.reason and v.source for v in found)


def test_a_report_that_calls_the_proceeds_aligned_does_not_bring_a_social_purpose_into_scope():
    assert verdicts(_use("Solar"), taxonomy_met=True)[1].scope == "in_scope"
    assert verdicts(_use("Employment support", "Other"), taxonomy_met=True)[1].scope == "out_of_scope"


def test_projects_with_the_same_verdicts_share_a_row():
    rows = uses_in_scope([_use("Plant A", value=10), _use("Plant B", value=20), _use("Power purchase agreements", value=70)], taxonomy_met=False)
    assert [(r.name, round(r.share, 2)) for r in rows] == [("Power purchase agreements", 0.7), ("Alternative Energy", 0.3)]


def test_a_use_shows_its_goal_and_who_says_it():
    said = _use("Factory", "Pollution Prevention and Control").model_copy(update={"field": "main_goal", "value_text": "climate", "document": "report.pdf", "page": 4, "quote": "to cut CO2"})
    rows = uses_in_scope([_use("Factory", "Pollution Prevention and Control"), _use("Reuse", "Circular Economy"), _use("Many things", "Mixed")], False, {"Pollution Prevention and Control": said})
    assert {r.name: (r.goal, r.goal_source) for r in rows} == {
        "Factory": ("climate", "report.pdf, page 4: “to cut CO2”"), "Reuse": ("circular_economy", "ICMA Green Project Mapping, June 2021, Annex A"), "Many things": (None, None)}


def test_proceeds_not_allocated_yet_have_a_row_of_their_own():
    rows = uses_in_scope([_use("Solar", value=21)], taxonomy_met=False, allocated_share=0.25)
    assert [(r.name, r.share, r.icma.scope, r.eu.scope) for r in rows] == [("Unallocated", 0.75, "not_allocated", "not_allocated"), ("Solar", 0.25, "in_scope", "with_condition")]


def test_uses_without_amounts_have_no_share():
    assert uses_in_scope([_use("Solar", value=None)], taxonomy_met=False)[0].share is None


def test_a_report_that_calls_the_proceeds_aligned_answers_which_products_they_are():
    assert verdicts(_use("Circular economy adapted products", "Circular Economy"), taxonomy_met=True)[1].scope == "in_scope"


STRICTNESS = {"in_scope": 0, "with_condition": 1, "needs_person": 1, "silent": 2, "out_of_scope": 3, "not_allocated": 4}


@pytest.mark.skipif("ARP_SCOPE_TABLE" not in os.environ, reason="set ARP_SCOPE_TABLE to a table of uses classified by hand")
def test_no_use_is_judged_milder_than_in_the_table():
    """The table holds the uses of a real portfolio, so it stays outside the repository."""
    milder = []
    for row in json.loads(Path(os.environ["ARP_SCOPE_TABLE"]).read_text()):
        found = verdicts(_use(row["label"], row["category"]), row["taxonomy_met"])
        for standard, verdict in zip(("icma", "eu"), found, strict=True):
            if verdict.scope != "needs_person" and STRICTNESS[verdict.scope] < STRICTNESS[row[standard]]:
                milder.append((standard, row["category"], row["label"], row[standard], verdict.scope))
    assert milder == []
