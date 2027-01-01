"""From what a run read in a green bond report to the figures that count. Invented data."""

# ruff: noqa: F811 - the fixtures are imported
from __future__ import annotations

import pytest

from arp.db.green_bond_models import BondTerms
from arp.db.postgres_models import SecurityModel
from arp.db.session import transaction
from arp.domains.argus.green_bonds import service
from arp.domains.argus.green_bonds.calculation import not_counted
from arp.domains.argus.green_bonds.from_reading import HeldBond, package_of
from arp.domains.argus.green_bonds.model import Figure, Pool, Rules
from arp.domains.argus.projects.store import Invalid, NotFound
from arp.schemas.common import Citation, CompanyRef, RunManifest
from arp.schemas.datapoints import ExtractedField
from arp.schemas.review import results_field_key
from tests.test_argus_projects_api import _company, run_store, settings  # noqa: F401 - fixtures

ALPHA, BETA = "XS9990000010", "XS9990000028"
SURE = {"level": "portfolio", "effect": "avoided", "span": "year", "share": "financed"}


def _row(field: str, value, name: str = "Wind", unit: str = "tCO2e", year: int = 2025, waits: bool = False, page: int | None = 4, **answers) -> ExtractedField:
    kind = "issue" if unit == "EUR" and field != "gbf_use_amount" else "impact"
    said = [f"{k}={v}" for k, v in answers.items() if v]
    return ExtractedField(
        field_id=field, field_name=field, value=value, canonical_value=value if isinstance(value, float) else None, canonical_unit=unit, unit=unit, scale_applied=1,
        confidence=1, period_end=f"{year}-12-31", object_type=kind, object_name=name, basis=":".join(["object", kind, name.lower().replace(" ", "-"), *said]),
        qualifiers=said, review_reasons=["conflict"] if waits else [],
        citations=[Citation(doc_id="d", doc_type="sustainability_report", quote=f"{name} {value}", page=page, source_filename="alpha.pdf")])


def _co2(value: float, name: str = "Wind", **changes) -> ExtractedField:
    return _row("gbf_avoided_co2", value, name, **{**SURE, **changes})


def _amount(value: float, field: str = "gbf_allocated", name: str = "Green bond portfolio", level: str = "portfolio", **changes) -> ExtractedField:
    return _row(field, value, name, "EUR", level=level, **changes)


def _read(*rows: ExtractedField, bonds: tuple[HeldBond, ...] = (HeldBond(isin=ALPHA, issue_year=2024),), said: dict | None = None):
    """The pools, and per CO2 figure that stays out its reason."""
    package = package_of(list(rows), "Alpha", list(bonds), said)
    counted, out = [], {}
    for entry in package.pools:
        figures = [Figure(figure_id=n, version=1, **f.model_dump(exclude={"pool_id"})) for n, f in enumerate(package.figures) if f.pool_id == entry.pool_id]
        reasons = not_counted(Pool(pool_id="p", name="p", level=entry.level, report_state="read", figures=figures), Rules(), {"EUR": 1})
        counted += [(f.value, f.reference_amount) for f in figures if f.field == "ghg_avoided" and f.ref not in reasons]
        out |= {f.value: reasons[f.ref] for f in figures if f.field == "ghg_avoided" and f.ref in reasons}
    return package.pools, counted, out


def test_a_figure_with_clear_answers_counts_against_the_amount_of_the_report():
    (pool,), counted, out = _read(_co2(900.0), _amount(100e6))
    assert (pool.level, pool.bonds[0].relation, counted, out) == ("portfolio", "covers", [(900, 100e6)], {})


@pytest.mark.parametrize(("changes", "reason"), [
    ({"effect": "stored"}, "stored"), ({"effect": "emitted"}, "emit"), ({"effect": "enabled"}, "others"), ({"effect": None}, "whether the CO2 is avoided"),
    ({"span": "total"}, "several years"), ({"span": None}, "for one year"), ({"share": "whole_project"}, "part of the project"), ({"share": None}, "part of the project"),
    ({"level": None}, "which bonds"), ({"waits": True}, "waits for a person")])
def test_every_answer_that_is_missing_or_other_keeps_a_figure_out_with_its_reason(changes, reason):
    _, counted, out = _read(_co2(900.0, **changes), _amount(100e6))
    assert not counted and reason in out[900]


def test_a_person_answers_once_for_the_whole_report():
    (pool,), counted, _ = _read(_co2(900.0, share=None), _co2(50.0, "Sun", share="whole_project"), _amount(100e6), said={"share": "financed"})
    assert counted == [(900, 100e6)] and "share = financed" in pool.note  # what the report says itself is not overruled


@pytest.mark.parametrize(("reference", "share"), [(None, 0.4), (250e6, 1)])  # figures divided by all proceeds already say it
def test_proceeds_that_are_not_spent_yet_lower_the_allocated_share(reference, share):
    rows = [_co2(900.0), _amount(100e6), _amount(150e6, "gbf_unallocated")]
    (pool,), _, _ = _read(*rows, *([_amount(reference, "gbf_reference_amount")] if reference else []))
    assert pool.allocated_share == share


def test_a_total_and_its_parts_are_counted_once():
    parts = [_co2(600.0, "Wind"), _co2(200.0, "Onshore"), _co2(400.0, "Offshore"), _co2(300.0, "Sun")]
    assert _read(*parts, _amount(100e6))[1] == [(600, 100e6), (300, 100e6)]
    assert _read(*parts, _co2(900.0, "Total"), _amount(100e6))[1] == [(900, 100e6)]
    assert _read(_co2(900.0), _co2(900.0, "Wind power", timing="measured"), _amount(100e6))[1] == [(900, 100e6)]


def test_only_the_last_year_counts_and_a_figure_without_a_page_never():
    _, counted, out = _read(_co2(900.0), _co2(700.0, year=2024), _co2(30.0, "Sun", page=None), _amount(100e6))
    assert counted == [(900, 100e6)] and not out


def test_the_amount_named_for_the_impact_goes_first_and_its_currency_is_the_one_of_the_uses():
    dollars = _amount(900e6, "gbf_reference_amount", "Subsidiary").model_copy(update={"canonical_unit": "USD"})
    rows = [_co2(900.0), _amount(100e6), _amount(300e6, "gbf_eligible_assets"), _amount(200e6, "gbf_reference_amount"), dollars, _amount(80e6, "gbf_use_amount", "Wind")]
    assert _read(*rows)[1] == [(900, 200e6)]
    assert _read(rows[0], rows[1], rows[2])[1] == [(900, 300e6)]


def test_a_total_stands_for_the_whole_amount_the_report_sets_it_against():
    rows = [_co2(600.0), _co2(300.0, "Sun"), _co2(900.0, "Total"), _amount(70e6, "gbf_use_amount", "Wind"), _amount(50e6, "gbf_use_amount", "Social housing")]
    assert _read(*rows, _amount(100e6, "gbf_reference_amount"))[1] == [(900, 100e6)]
    assert "cost more" in _read(*rows, _amount(100e6))[2][900]  # an amount we chose ourselves has to fit the uses


def test_a_bond_gets_the_figures_of_its_own_name_and_is_not_covered_by_a_list_without_it():
    bonds = (HeldBond(isin=ALPHA, issue_year=2024), HeldBond(isin=BETA, issue_year=2025))
    pools, counted, _ = _read(_co2(100.0, f"Wind {ALPHA}", level="bond"), _amount(50e6, name=ALPHA, level="bond"), _co2(900.0), _amount(100e6), bonds=bonds)
    assert [(p.level, p.bonds[0].isin, p.bonds[0].relation) for p in pools] == [("bond", ALPHA, "covers"), ("portfolio", BETA, "older_bond")]
    assert counted == [(100, 50e6), (900, 100e6)]
    (pool,), counted, _ = _read(_co2(100.0, "Issue of 4 April 2024", level="bond"), _amount(50e6, name="Issue of 4 April 2024", level="bond"))
    assert pool.level == "bond" and counted == [(100, 50e6)]
    (pool,), _, _ = _read(_co2(900.0), _amount(100e6), bonds=(HeldBond(isin=ALPHA, issue_year=2026),))
    assert pool.bonds[0].relation == "older_bond"


def test_a_run_is_taken_over_and_again_after_a_person_decided(run_store):
    company = _company("Alpha")
    with transaction() as s:
        s.add(SecurityModel(security_id=ALPHA, isin=ALPHA, name="Alpha 2030", asset_class="corporate_bond", currency="EUR", company_uuid=company))
        s.flush()
        s.add(BondTerms(security_id=ALPHA, issue_year=2024))
    run_store.save_manifest(RunManifest(run_id="r", run_type="extraction", company_count=1, created_at="2026-12-01T00:00:00Z"))
    run_store.save_companies("r", [CompanyRef(company_id="alpha", name="Alpha", entity_id=company)])
    waiting = _co2(900.0, waits=True).model_dump(mode="json")
    record = {"company_id": "alpha", "name": "Alpha", "issuer_key": "ik", "fields": [waiting, _amount(100e6).model_dump(mode="json")]}
    run_store.append_result("r", record)

    def reasons() -> list[str | None]:
        return [f.not_counted for p in service.bond(ALPHA).pools for f in p.figures if f.field == "ghg_avoided"]

    assert service.take_over("r", run_store, "ana").figures == 2 and reasons() == ["The value waits for a person"]
    assert service.take_over("r", run_store, "ana").figures == 0
    run_store.append_decision_row("r", {
        "item_key": results_field_key(record, waiting), "decision": "correct", "reason_code": "wrong_value", "reviewer": "Ben", "user_id": "ben", "role": "analyst",
        "corrected_value": {"value": 800.0}, "snapshot_id": "s", "step": "first", "decided_at": "2026-12-02T00:00:00Z"})
    assert service.take_over("r", run_store, "ana").figures == 1 and reasons() == [None]
    with pytest.raises(Invalid, match="unknown answer"):
        service.take_over("r", run_store, "ana", {"share": "half"})
    with pytest.raises(NotFound):
        service.take_over("unknown", run_store, "ana")


def test_the_split_fields_change_no_figure_and_heat_stays_out():  # spec nine-fact-schemas, AC-5
    """The uses, their categories and the CO2 figures give the pools they gave before; the added fields add none."""
    rows = [_co2(600.0), _co2(300.0, "Sun"), _amount(70e6, "gbf_use_amount", "Wind"), _amount(30e6, "gbf_use_amount", "Sun"), _amount(100e6),
            _row("gbf_use_category", "renewable_energy", "Wind", None), _row("gbf_use_category", "renewable_energy", "Sun", None)]
    package = package_of(rows, "Alpha", [HeldBond(isin=ALPHA, issue_year=2024)])
    (pool,) = package.pools
    assert (pool.pool_id, pool.level, pool.allocated_share) == ("alpha:portfolio", "portfolio", 1)
    assert [(f.field, f.value, f.allocated_amount, f.reference_amount) for f in package.figures] == [
        ("use_of_proceeds", 70e6, None, None), ("use_of_proceeds", 30e6, None, None), ("pool_amount", 100e6, None, None),
        ("ghg_avoided", 600, 70e6, 100e6), ("ghg_avoided", 300, 30e6, 100e6)]
    added = [_row("gbf_heat_generation", 40.0, "Wind", "MWh", **SURE), _amount(900e6, "gbf_use_eligible_amount", "Wind"), _amount(500e6, "gbf_issued_amount")]
    assert package_of([*rows, *added], "Alpha", [HeldBond(isin=ALPHA, issue_year=2024)]) == package
