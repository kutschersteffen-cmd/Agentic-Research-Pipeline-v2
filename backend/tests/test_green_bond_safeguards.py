"""Green Bonds: what keeps a wrong, outdated or unseen value out of the total, the estimate and the released report. Invented data."""

# ruff: noqa: F811 - the fixtures are imported
from __future__ import annotations

import io
import json
import zipfile

import pytest
from pydantic import ValidationError

from arp.api.auth import Principal, current_user
from arp.api.main import app
from arp.domains.argus.green_bonds import service
from arp.domains.argus.green_bonds.calculation import calculate
from arp.domains.argus.green_bonds.estimate import estimate_lines
from arp.domains.argus.green_bonds.investor_report import GROUPS, STATES
from arp.domains.argus.green_bonds.model import DerivedFigure
from arp.domains.argus.green_bonds.package import DocumentEntry, FigureEntry, Package
from arp.domains.argus.projects.store import Invalid
from tests.test_argus_projects_api import client, run_store, settings  # noqa: F401 - fixtures
from tests.test_green_bond_calculation import _figure, _input
from tests.test_green_bond_sign_off import LIST, _as, _confirm, _save
from tests.test_green_bonds_api import ALPHA, API, _avoided, _package

NOT_A_NUMBER = [float("nan"), float("inf"), float("-inf")]


def _with(*figures: dict, **first) -> Package:
    """The package of one bond, its CO2 figure changed by `first`, with more figures of the same report."""
    entries = _package().model_dump()
    base = entries["figures"][0]
    empty = {"value": None, "yearly": None, "whole_project": None, "unit": None, "allocated_amount": None, "reference_amount": None, "reference_currency": None}
    entries["figures"] = [base | first, *(base | empty | {"ref": f"alpha-1-{i}"} | f for i, f in enumerate(figures, start=2))]
    entries["documents"] = [DocumentEntry(document="alpha.pdf", kind="report", dated="2026-04").model_dump()]
    return Package.model_validate(entries)


@pytest.fixture
def analyst(client):
    _as("ana", "analyst")
    return client


def _to_check(client) -> dict[str, dict]:
    return {f["ref"]: f for f in client.get(f"{API}/figures", params=LIST).json()["figures"]}


def _check(client, ref: str, **seen) -> None:
    assert client.post(f"{API}/figures/{_to_check(client)[ref]['figure_id']}/check", json=seen).status_code == 204


def _missing(client, calculation: str) -> list[str]:
    return client.get(f"{API}/calculations/{calculation}/release").json()["missing"]


# The calculation


def test_a_bond_of_the_report_in_a_currency_without_a_rate_raises_a_doubt():
    known = calculate(_input([_figure()], issued={"EUR": 100e6}))
    unknown = calculate(_input([_figure()], issued={"EUR": 50e6, "XXX": 200e6}))
    assert (known.bonds[0].doubtful, unknown.bonds[0].doubtful) == (0, 1)


def test_a_figure_that_already_is_the_financed_part_is_not_reduced_again():
    assert calculate(_input([_figure(whole_project=False, financing_share=0.5)])).totals["ghg_avoided"].amount == 100
    assert calculate(_input([_figure(whole_project=True, financing_share=0.5)])).totals["ghg_avoided"].amount == 50


def test_a_figure_below_zero_stays_out_with_a_reason():
    result = calculate(_input([_figure(value=-1000)]))
    assert (result.totals["ghg_avoided"].amount, result.bonds[0].state) == (0, "not_usable")


@pytest.mark.parametrize("changes", [{"left_out": "Not right on the page: another plant"}, {"yearly": False}])
def test_the_estimate_does_not_recalculate_with_an_output_that_is_left_out_or_for_several_years(changes):
    [usable] = estimate_lines(_input([_figure(label="Wind"), _figure("re_generation", 2000, ref="mwh", unit="MWh", label="Wind")]))
    [other] = estimate_lines(_input([_figure(label="Wind"), _figure("re_generation", 2000, ref="mwh", unit="MWh", label="Wind", **changes)]))
    assert (usable.mwh, usable.output_ref) == (200, "mwh")
    assert (other.mwh, other.output_ref, other.kind) == (None, None, "reported_only")


# What comes in


@pytest.mark.parametrize("number", NOT_A_NUMBER)
def test_a_package_with_a_number_that_is_none_is_refused(number):
    with pytest.raises(ValidationError):
        FigureEntry.model_validate(_package().figures[0].model_dump() | {"value": number})


@pytest.mark.parametrize("number", ["nan", "inf"])
def test_a_list_with_a_volume_that_is_no_number_is_refused(analyst, number):
    answer = analyst.post(f"{API}/lists", data={"portfolio": "Fund P", "portfolio_id": "P", "as_of_date": "2026-12-31", "volume_eur": number},
                          files={"file": ("list.csv", b"ISIN;Name;Issuer;Currency;Nominal;Market value EUR\n", "text/csv")})
    assert answer.status_code == 422


def test_a_known_bond_in_another_currency_is_refused_with_the_reason(analyst):
    service.import_package(_package(), "ana")
    entries = _package().model_dump()
    entries["bonds"][0]["currency"] = "USD"
    with pytest.raises(Invalid, match=f"ARP holds the bond {ALPHA} in EUR, the file says USD"):
        service.import_package(Package.model_validate(entries), "ana")


def test_the_same_package_again_keeps_what_a_person_decided_and_a_corrected_one_replaces_it(analyst):
    service.import_package(_with(), "ana")
    _check(analyst, "alpha-1-1", value=500)
    assert _avoided(analyst) == 50
    assert service.import_package(_with(), "ben").figures == 0
    assert _avoided(analyst) == 50 and _to_check(analyst)["alpha-1-1"]["confirmed_by"] == "ana"
    assert service.import_package(_with(value=700), "ben").figures == 1
    assert _avoided(analyst) == 70 and _to_check(analyst)["alpha-1-1"]["confirmed_by"] is None


def test_a_statement_a_person_rejected_has_no_effect(analyst):
    service.import_package(_with({"field": "impact_stage", "category": "alpha-1-1", "value_text": "realised", "quote": "in operation"}), "ana")
    assert [s["stage"] for s in analyst.get(f"{API}/impact", params=LIST).json()["stages"]] == ["realised"]
    _check(analyst, "alpha-1-2", wrong="It is about another plant")
    assert [s["stage"] for s in analyst.get(f"{API}/impact", params=LIST).json()["stages"]] == ["open"]


@pytest.mark.parametrize(("unit", "half", "total", "left"), [("EUR", 50e6, [], 0.5), ("pct", 50, [], 0.5), ("EUR", 50e6, [{"field": "pool_amount", "value": 100e6, "unit": "EUR"}], 0.5),
                                                             ("EUR", 50e6, [{"field": "pool_amount", "value": 50e6, "unit": "EUR"}], 1), ("pct", 100, [], 1)])
def test_a_rejected_use_or_region_does_not_give_its_money_to_the_others(analyst, unit, half, total, left):
    """`left`: the part of the use that stays. It is all of it where the rejected one was a part too many."""
    parts = [{"field": "use_of_proceeds", "category": use, "value": half, "unit": unit} for use in ("Alternative Energy", "Green Building")]
    regions = [{"field": "project_region", "region": region, "value": half, "unit": unit} for region in ("Germany", "France")]
    service.import_package(_with(*parts, *regions, *total), "ana")
    _check(analyst, "alpha-1-3", wrong="The page names no such use")
    _check(analyst, "alpha-1-5", wrong="The page names no such region")
    [bond] = [b for b in analyst.get(f"{API}/impact", params=LIST).json()["bonds"] if b["uses"]]
    assert bond["uses"] == {"Alternative Energy": pytest.approx(left)} and bond["regions"] == {"Germany": pytest.approx(left)}
    detail = analyst.get(f"{API}/bonds/{bond['security_id']}").json()
    [taxonomy] = [pool["taxonomy"] for pool in detail["pools"] if pool["taxonomy"]]
    assert sum(use["share"] for use in taxonomy["uses"]) == pytest.approx(left)
    assert sum(use["share"] for use in detail["criteria"]["uses"]) == pytest.approx(left)


def test_a_region_listed_twice_leaves_the_others_as_they_are_once_it_is_rejected(analyst):
    regions = [{"field": "project_region", "region": region, "value": 50e6, "unit": "EUR"} for region in ("Germany", "France", "France")]
    service.import_package(_with({"field": "use_of_proceeds", "category": "Alternative Energy", "value": 100e6, "unit": "EUR"}, *regions), "ana")
    _check(analyst, "alpha-1-5", wrong="The same row again")
    [bond] = [b for b in analyst.get(f"{API}/impact", params=LIST).json()["bonds"] if b["regions"]]
    assert bond["regions"] == {"Germany": pytest.approx(0.5), "France": pytest.approx(0.5)}


# What goes out


@pytest.mark.parametrize("change", [_with(value=2000), _with({"field": "use_of_proceeds", "category": "Green Building", "value": 100e6, "unit": "EUR"})])
def test_a_result_is_not_released_after_the_figures_behind_it_have_changed(analyst, change):
    service.import_package(_with(), "ana")
    _confirm(analyst)
    _check(analyst, "alpha-1-1")
    calculation = _save(analyst)
    assert _missing(analyst, calculation) == []
    service.import_package(change, "ana")
    [missing] = _missing(analyst, calculation)
    assert "changed since this result was saved. Save it again" in missing
    _as("ben", "approver")
    assert analyst.post(f"{API}/calculations/{calculation}/release").status_code == 422


def test_the_tonnes_count_as_confirmed_only_with_the_statements_about_them(analyst):
    service.import_package(_with({"field": "financed_part", "value_text": "yes", "quote": "our share"}, {"field": "figure_country", "category": "alpha-1-1", "value": 100, "value_text": "DE"}), "ana")
    _confirm(analyst)
    assert list(_to_check(analyst)) == ["alpha-1-1", "alpha-1-2", "alpha-1-3"]
    _check(analyst, "alpha-1-1")
    _check(analyst, "alpha-1-2")
    assert _missing(analyst, _save(analyst)) == ["A person has confirmed 0 % of the avoided CO₂ in this result; 95 % are needed"]
    _check(analyst, "alpha-1-3")
    assert _missing(analyst, _save(analyst)) == []


def test_uses_and_regions_of_the_largest_positions_need_a_person(analyst):
    service.import_package(_with({"field": "use_of_proceeds", "category": "Green Building", "value": 100e6, "unit": "EUR"},
                                 {"field": "project_region", "region": "Europe", "value": 100, "unit": "pct"}), "ana")
    _confirm(analyst)
    _check(analyst, "alpha-1-1")
    assert _missing(analyst, _save(analyst)) == ["Nobody has compared 2 of 3 figures and quotes from the reports of the largest positions with their page"]


def _eleven_bonds() -> Package:
    """Ten large bonds without a report, and the bond with the report as the smallest."""
    entries = _with({"field": "use_of_proceeds", "category": "Green Building", "value": 100e6, "unit": "EUR"}).model_dump()
    for i in range(10):
        isin = _isin(f"XS99900001{i:01d}")
        entries["bonds"].append({"isin": isin, "name": f"Large {i}", "issuer": "Large", "currency": "EUR"})
        entries["lists"][0]["positions"].append({"isin": isin, "nominal": 1e6, "market_value_eur": 20e6})
    entries["lists"][0]["volume_eur"] = 300e6
    return Package.model_validate(entries)


def _isin(body: str) -> str:
    digits = "".join(str(int(c, 36)) for c in body)
    total = sum(sum(divmod(int(d) * (2 if i % 2 == 0 else 1), 10)) for i, d in enumerate(reversed(digits)))
    return f"{body}{-total % 10}"


def test_the_sums_over_all_bonds_need_95_percent_confirmed(analyst):
    service.import_package(_eleven_bonds(), "ana")
    _confirm_all_assignments(analyst)
    _check(analyst, "alpha-1-1")
    assert _missing(analyst, _save(analyst)) == ["Less than 95 % is confirmed of: Use of the money"]
    _check(analyst, "alpha-1-2")
    assert _missing(analyst, _save(analyst)) == []


def _confirm_all_assignments(client) -> None:
    [bond] = [b["security_id"] for b in client.get(f"{API}/impact", params=LIST).json()["bonds"] if b["name"] == "Alpha 2030"]
    assert client.post(f"{API}/bonds/{bond}/reports/alpha-1/confirm").status_code == 204


def test_the_audit_package_holds_the_result_exactly_as_it_was_saved(analyst, monkeypatch):
    service.import_package(_with(), "ana")
    calculation = _save(analyst)
    of_today = DerivedFigure(kind="enabled", share_known=True, security_id="x", bond="x", ref="x", label=None, stated=1, years=1, yearly=1, amount=1, document="x", page=1)
    monkeypatch.setattr("arp.domains.argus.green_bonds.calculation.derived_of", lambda *_: [of_today])
    package = zipfile.ZipFile(io.BytesIO(analyst.get(f"{API}/calculations/{calculation}/package").content))
    [name] = [n for n in package.namelist() if n.endswith("result.json")]
    assert "enabled" not in json.dumps(json.loads(package.read(name)))


def test_a_bond_nobody_looked_for_is_not_called_none_found():
    assert GROUPS[STATES["not_read"][0]] == "Not looked for yet"
    assert GROUPS[STATES["not_found"][0]] == "None found"


def test_every_page_needs_access_to_holdings(client):
    app.dependency_overrides[current_user] = lambda: Principal(user_id="ana", name="ana", role="analyst", roles=[])
    for path in ("portfolios", "impact", "figures", "calculations"):
        assert client.get(f"{API}/{path}", params=LIST).status_code == 403, path
