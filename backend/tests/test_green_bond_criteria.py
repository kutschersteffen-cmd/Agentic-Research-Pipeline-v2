"""Which criteria of ICMA and the EU standard a bond meets, from statements and from the figures of its report."""

from __future__ import annotations

import pytest

from arp.domains.argus.green_bonds.criteria import NAMES, CriteriaProfile, profile
from arp.domains.argus.green_bonds.model import Figure, Pool


def _figure(field: str, value: float | None = None, **changes) -> Figure:
    base = {"figure_id": 1, "ref": f"{field}-{value}", "version": 1, "field": field, "value": value, "unit": "EUR", "document": "report.pdf", "page": 3, "quote": "as printed"}
    return Figure(**{**base, **changes})


def _said(key: str, status: str = "met", **changes) -> Figure:
    return _figure("criterion", category=key, value_text=status, label="auditor Beta", **changes)


def _profile(*figures: Figure, relation: str = "covers", year: int = 2026, issued: int = 2023, **pool) -> CriteriaProfile:
    report = Pool(**{"pool_id": "p", "name": "Report", "level": "bond", "report_state": "read", "figures": list(figures), **pool})
    return profile([(relation, report)], issued, year, {"EUR": 1})


def _status(found: CriteriaProfile) -> dict[str, str]:
    return {c.key: c.status for c in found.criteria}


WIND = _figure("use_of_proceeds", 90, category="Alternative Energy")
AVOIDED = _figure("ghg_avoided", 1000, unit="t", whole_project=False, yearly=True, reference_amount=1e7, reference_currency="EUR")


def test_a_statement_carries_who_says_it_and_where():
    [review] = [c for c in _profile(WIND, _said("review_after")).criteria if c.key == "review_after"]
    assert (review.status, review.said_by, review.document, review.page, review.quote) == ("met", "auditor Beta", "report.pdf", 3, "as printed")


def test_what_no_document_says_is_not_verifiable_and_never_not_met():
    status = _status(_profile(WIND, AVOIDED))
    assert {k for k, s in status.items() if s == "not_verifiable"} == {"selection", "tracking", "review_before", "review_after", "eu_taxonomy"}


@pytest.mark.parametrize(("figures", "status"), [
    ([WIND], "met"), ([], "not_verifiable"), ([WIND, _figure("use_of_proceeds", 10, category="Other")], "partly"), ([_figure("use_of_proceeds", 10, category="Other")], "not_verifiable")])
def test_the_uses_decide_whether_the_proceeds_go_to_green_categories(figures, status):
    assert _status(_profile(*figures))["use_of_proceeds"] == status


@pytest.mark.parametrize(("figures", "status", "eu"), [
    ([AVOIDED], "met", "partly"), ([_figure("ghg_avoided", 1000, unit="t")], "partly", "partly"), ([_figure("passengers", 5000)], "met", "partly"), ([], "not_met", "not_met")])
def test_impact_needs_figures_and_without_the_label_never_meets_the_eu_format(figures, status, eu):
    found = _status(_profile(WIND, *figures))
    assert (found["impact"], found["eu_impact"]) == (status, eu)


def test_the_eu_criteria_are_a_comparison_without_the_label():
    found = _profile(WIND, AVOIDED, _said("review_after"))
    assert not found.european_label and _status(found)["eu_factsheet"] == "not_met" and _status(found)["eu_report"] == "partly"


def test_a_european_green_bond_owes_its_impact_report_only_once_all_is_allocated():
    label = [_said("eu_factsheet"), _said("review_after"), _said("eu_taxonomy", value=100)]
    found = _profile(WIND, *label, allocated_share=0.2)
    assert found.european_label and {_status(found)[k] for k in ("impact", "eu_impact")} == {"not_due"} and _status(found)["eu_report"] == "met"
    assert _status(_profile(WIND, *label))["eu_impact"] == "not_met"
    assert next(c for c in found.criteria if c.key == "eu_taxonomy").note == "100 % according to the document"


@pytest.mark.parametrize(("issued", "changes", "report"), [
    (2025, {"relation": "older_bond"}, "not_due"), (2020, {"relation": "older_bond"}, "not_verifiable"), (2025, {"report_state": "not_accessible"}, "not_verifiable")])
def test_without_a_report_nothing_is_met_and_a_new_bond_is_not_blamed(issued, changes, report):
    found = _status(_profile(WIND, AVOIDED, _said("selection"), issued=issued, **changes))
    assert found["allocation_report"] == report and found["selection"] == "not_verifiable" and set(found) == set(NAMES)


@pytest.mark.parametrize(("value", "status", "note"), [(100, "met", "100 % according to the document"), (60, "partly", "60 % according to the document"), (100, "partly", "Not every part of the taxonomy test is confirmed")])
def test_the_note_on_the_taxonomy_says_why_it_is_only_partly_met(value, status, note):
    found = _profile(WIND, _said("eu_taxonomy", status, value=value))
    assert next(c.note for c in found.criteria if c.key == "eu_taxonomy") == note


def test_impact_told_only_in_a_text_also_counts_for_the_comparison_with_the_eu():
    found = _status(_profile(WIND, _said("impact", "partly")))
    assert (found["impact"], found["eu_impact"]) == ("partly", "partly")


@pytest.mark.parametrize("share", [12.5, 0, None])
def test_the_part_that_pays_operating_costs_is_shown_with_its_page_and_is_no_criterion(share):
    without = _profile(WIND)
    found = _profile(WIND, _figure("operating_costs", share, unit="pct", label="20 of 200"))
    assert (found.operating_costs.share, found.operating_costs.note, found.operating_costs.page) == (share, "20 of 200", 3)
    assert found.criteria == without.criteria and without.operating_costs is None


def test_operating_costs_stated_for_an_older_bond_do_not_count():
    assert _profile(_figure("operating_costs", 5), relation="older_bond").operating_costs is None


@pytest.mark.parametrize(("share", "scope"), [(None, "in_scope"), (100, "in_scope"), (85, "with_condition")])
def test_uses_count_as_aligned_only_where_the_report_says_so_for_all_of_them(share, scope):
    assert _profile(WIND, _said("eu_taxonomy", value=share)).uses[0].eu.scope == scope


@pytest.mark.parametrize(("status", "value", "note"), [
    ("partly", 40, "40 % according to the document"), ("partly", None, "no per cent"), ("partly", 140, "no per cent"), ("met", 100, "100 % according")])
def test_partly_aligned_needs_a_per_cent(status, value, note):
    [found] = [c for c in _profile(WIND, _said("eu_taxonomy", status, value=value)).criteria if c.key == "eu_taxonomy"]
    assert note in (found.note or "")
