"""Green Bonds: the ranges plants and buildings allow, the second look into the reports and a person's check. Invented data and reports."""

# ruff: noqa: F811 - the fixtures are imported
from __future__ import annotations

import pytest

from arp.domains.argus.green_bonds import service
from arp.domains.argus.green_bonds.checks import doubts, open_points
from arp.domains.argus.green_bonds.package import Package
from tests.test_argus_projects_api import client, run_store, settings  # noqa: F401 - fixtures
from tests.test_green_bond_calculation import RATES, _figure, _input
from tests.test_green_bonds_api import API, DAY, _avoided, _package

LIST = {"portfolio_id": "P", "as_of_date": DAY}


# The ranges


def _of(field: str, value: float, label: str = "Solar", **kw):
    return _figure(field, value, ref=field, label=label, allocated_amount=100e6, **kw)


def _checked(*figures):
    pool, rates = _input(list(figures)).pools["p"], {**RATES, "USD": 0.9}
    return doubts(pool, rates), {ref: {(s.question, s.suspected) for s in found} for ref, found in open_points(pool, rates).items()}


def test_solar_plants_for_100_million_can_generate_only_so_much():
    assert _checked(_of("re_generation", 900_000))[0] == {}
    found, readings = _checked(_of("re_generation", 5_000_000))
    assert "at most 1,012,147" in found["re_generation"] and ("share", "whole_project") in readings["re_generation"]


def test_plants_far_too_cheap_are_whole_plants_and_not_the_financed_part():
    found, readings = _checked(_of("re_capacity", 2000))
    assert "EUR 0.05 million for each MW" in found["re_capacity"] and ("share", "whole_project") in readings["re_capacity"]
    assert _checked(_of("re_capacity", 2000, whole_project=True))[0] == {}


@pytest.mark.parametrize(("label", "hours", "fits"), [("Solar", 1200, True), ("Solar", 4500, False), ("Offshore wind", 4500, True), ("Onshore wind", 1000, True), ("Onshore wind", 8000, False), ("Renewables", 4500, True)])
def test_the_hours_at_full_power_depend_on_the_technology(label, hours, fits):
    assert (_checked(_of("re_capacity", 50, label), _of("re_generation", 50 * hours, label))[0] == {}) == fits


def test_a_total_over_a_lifetime_is_suspected_from_the_hours():
    _, readings = _checked(_of("re_capacity", 50), _of("re_generation", 50 * 1200 * 25))
    assert ("span", "total") in readings["re_generation"]


def test_a_building_cannot_save_more_energy_than_the_worst_buildings_use():
    area = _of("certified_area_m2", 10_000, "Offices")
    assert _checked(area, _of("energy_savings", 1000, "Offices"))[0] == {} and set(_checked(area, _of("energy_savings", 1_000_000, "Offices"))[0]) == {"certified_area_m2", "energy_savings"}


def test_the_money_can_save_only_so_much_energy():
    assert _checked(_of("energy_savings", 300_000, "Efficient lighting"))[0] == {}
    found, readings = _checked(_of("energy_savings", 1_000_000, "Efficient lighting"))
    assert "10,000 MWh saved a year for each EUR 1 million" in found["energy_savings"] and ("unit", "1,000 times smaller") in readings["energy_savings"]
    assert _checked(_of("energy_savings", 1_000_000, "Efficient lighting", whole_project=True))[0] == {}


# The reports


@pytest.fixture
def report(settings, tmp_path, monkeypatch):
    """Stores a one-page report, given as (x, y, text), under the name the figures of `_package` use."""
    pymupdf = pytest.importorskip("pymupdf")
    monkeypatch.setattr(settings, "documents_dir", tmp_path / "documents")

    def store(*texts) -> None:
        with pymupdf.open() as pdf:
            for _ in range(6):
                pdf.new_page()
            page = pdf.new_page()
            for x, y, text in texts:
                page.insert_text((x, y), text, fontsize=10)
            (tmp_path / "in").mkdir()
            pdf.save(tmp_path / "in" / "alpha.pdf")
        assert service.store_reports(tmp_path / "in", settings.documents_dir / "green-bonds") == 1

    return store


ROW = [(60, 200, "Wind power"), (300, 200, "100"), (420, 200, "1,000")]
HEAD = [(60, 170, "Projects"), (300, 170, "Allocated EUR m")]


def _look(settings) -> dict:
    return service.look_again("P", DAY, settings.documents_dir / "green-bonds").model_dump()


def _figure_now(client) -> dict:
    (pool,) = client.get(f"{API}/bonds/US0378331005").json()["pools"]
    return next(f for f in pool["figures"] if f["field"] == "ghg_avoided")


@pytest.mark.parametrize("heading", ["Avoided tCO2e 2021-2024", "Cumulative tCO2e", "Avoided over the lifetime"])
def test_the_heading_that_says_several_years_stops_the_figure(client, settings, report, heading):
    service.import_package(_package(), "ana")
    report(*HEAD, (420, 170, heading), *ROW)
    assert _look(settings)["settled"] == 1 and _avoided(client) == 0
    figure = _figure_now(client)
    assert figure["yearly"] is False and heading in figure["second_look"]
    assert _look(settings)["figures"] == 0  # nothing left to look at


def test_a_heading_that_says_a_year_changes_nothing(client, settings, report):
    service.import_package(_package(), "ana")
    report(*HEAD, (420, 170, "Annual tCO2e"), *ROW)
    assert _look(settings) == {"figures": 0, "settled": 0, "without_report": 0} and _avoided(client) == 100


def _with_energy() -> Package:
    """1,000 t beside 5 GWh of 1 MW solar: more than a plant of this size can generate in a year."""
    package = _package()
    co2 = package.figures[0]
    co2.label = "Solar"
    for field, value, unit in (("re_generation", 25_000, "MWh"), ("re_capacity", 1, "MW")):
        package.figures.append(co2.model_copy(update={"ref": field, "field": field, "value": value, "unit": unit, "quote": f"{value:,}", "yearly": field != "re_capacity"}))
    return package


def test_an_open_point_is_settled_by_a_sentence_of_the_page(client, settings, report):
    service.import_package(_with_energy(), "ana")
    report((60, 200, "Solar"), (300, 200, "25,000"), (420, 200, "1,000"), (60, 300, "The electricity generated is stated over the lifetime of the plants."))
    assert _look(settings)["settled"] == 1
    figures = client.get(f"{API}/figures", params=LIST).json()["figures"]
    assert "re_generation" not in {f["field"] for f in figures}


def test_an_open_point_the_report_does_not_confirm_goes_to_a_person_with_the_places_searched(client, settings, report):
    service.import_package(_with_energy(), "ana")
    report((60, 200, "Solar"), (300, 200, "25,000"), (420, 200, "1,000"), (60, 300, "The electricity generated is stated per year."))
    assert _look(settings)["settled"] == 0
    figure = next(f for f in client.get(f"{API}/figures", params=LIST).json()["figures"] if f["field"] == "re_generation")
    assert figure["yearly"] and "Searched for the period" in figure["second_look"] and "Page 7 says year" in figure["second_look"]


# A person


def _to_check(client) -> dict:
    return client.get(f"{API}/figures", params=LIST).json()


def _check(client, figure_id: int, **body) -> int:
    return client.post(f"{API}/figures/{figure_id}/check", json=body).status_code


def test_a_confirmed_figure_is_part_of_the_sure_result(client):
    service.import_package(_package(), "ana")
    before = _to_check(client)
    (figure,) = before["figures"]
    assert (before["confirmed"], before["total"], figure["held_part"], figure["has_page"]) == (0, 100, 100, False)
    assert _check(client, figure["figure_id"]) == 204
    after = _to_check(client)
    assert (after["confirmed"], bool(after["figures"][0]["confirmed_by"])) == (100, True)


def test_a_corrected_figure_is_a_new_confirmed_version(client):
    service.import_package(_package(), "ana")
    (figure,) = _to_check(client)["figures"]
    assert _check(client, figure["figure_id"], value=1500) == 204
    after = _to_check(client)
    assert (after["total"], after["confirmed"], after["figures"][0]["version"]) == (150, 150, 2)
    assert _check(client, figure["figure_id"]) == 409  # someone still sees the old version


def test_a_figure_that_is_wrong_does_not_count(client):
    service.import_package(_package(), "ana")
    (figure,) = _to_check(client)["figures"]
    assert _check(client, figure["figure_id"], wrong="This is the plan for 2030") == 204
    assert _to_check(client)["figures"] == [] and "the plan for 2030" in _figure_now(client)["left_out"]


def test_a_correction_after_a_check_starts_unchecked(client):
    service.import_package(_package(), "ana")
    _check(client, _to_check(client)["figures"][0]["figure_id"])
    service.import_package(_package(value=2000), "ben")
    assert _to_check(client)["confirmed"] == 0


def test_the_page_of_a_stored_report_and_the_numbers_in_a_rectangle(client, settings, report):
    service.import_package(_package(), "ana")
    report(*ROW)
    assert _to_check(client)["figures"][0]["has_page"]
    page = f"{API}/reports/alpha.pdf/pages/7"
    assert client.get(page).content.startswith(b"\x89PNG") and client.get(f"{API}/reports/alpha.pdf/pages/99").status_code == 404
    (box,) = client.get(f"{page}/boxes", params={"q": "1,000"}).json()["boxes"]
    inside = client.get(f"{page}/text", params={"left": box["l"] - 0.01, "top": box["t"] - 0.01, "right": box["r"] + 0.01, "bottom": box["b"] + 0.01}).json()
    assert inside == {"text": "1,000", "numbers": [1000]}


@pytest.mark.parametrize("name", ["missing.pdf", "..%2Falpha.pdf", "alpha.txt"])
def test_only_stored_reports_are_shown(client, name):
    assert client.get(f"{API}/reports/{name}/pages/1").status_code == 404
