"""Green Bonds: unallocated proceeds, figures that do not fit together, the Excel file and the package for auditors. Invented data."""

# ruff: noqa: F811 - the fixtures are imported
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import zipfile

import pytest
from openpyxl import load_workbook

from arp.domains.argus.green_bonds import service
from arp.domains.argus.green_bonds.calculation import calculate
from arp.domains.argus.green_bonds.checks import doubts
from arp.domains.argus.green_bonds.workbook import workbook
from tests.test_argus_projects_api import client, run_store, settings  # noqa: F401 - fixtures
from tests.test_green_bond_calculation import RATES, _figure, _input
from tests.test_green_bonds_api import API, DAY, _package


def test_only_the_allocated_part_of_the_proceeds_counts():
    (bond,) = calculate(_input([_figure()], allocated_share=0.4)).bonds
    assert bond.measures["ghg_avoided"].model_dump() == {"amount": 40, "covered_low": 0.4, "covered_high": 0.4, "confirmed": 0}


def _doubts(*figures) -> dict[str, str]:
    return doubts(_input(list(figures)).pools["p"], {**RATES, "USD": 0.9})


def _plant(co2: float = 40_000, energy: float = 100_000, power: float = 40, **of_co2) -> list:
    return [_figure(value=co2, ref="co2", label="Wind", **of_co2), _figure("re_generation", energy, ref="mwh", label="Wind"), _figure("re_capacity", power, ref="mw", label="wind")]


def test_figures_that_fit_raise_no_doubt():
    assert _doubts(*_plant()) == {}


@pytest.mark.parametrize(("changes", "doubted", "why"), [
    ({"co2": 40e6}, {"co2", "mwh"}, "4e+02 t of CO2 for each MWh"),
    ({"power": 0.04}, {"mwh", "mw"}, "of full power")])
def test_a_unit_that_makes_the_impact_a_thousand_times_too_large_is_noticed(changes, doubted, why):
    found = _doubts(*_plant(**changes))
    assert set(found) == doubted and all(why in w for w in found.values())


@pytest.mark.parametrize("figures", [_plant(co2=40), _plant(power=200), [_figure(value=4)]])
def test_a_figure_that_looks_small_is_no_doubt(figures):
    assert _doubts(*figures) == {}


def test_the_financed_part_beside_the_energy_of_whole_plants_may_look_small():
    assert _doubts(*_plant(co2=2000, whole_project=True, financing_share=0.5)) == {}


def test_a_field_named_twice_for_a_project_is_not_compared():
    assert _doubts(*_plant(co2=40, allocated_amount=1e6), _figure("re_generation", 1, ref="more", label="Wind"), _figure("re_capacity", 1, ref="mw2", label="Wind")) == {}


def test_a_figure_in_doubt_still_counts():
    (bond,) = calculate(_input(_plant(co2=140_000))).bonds
    assert (bond.state, bond.doubtful) == ("counted", 2)


_PROMISE = _figure("promised_share", None, ref="promise", label="The framework", page=9)
_AGAINST = "The framework (page 9) promises only the financed share; the report gives the whole project"


def test_a_whole_project_is_doubted_where_the_framework_promises_the_financed_share():
    assert _doubts(_figure(whole_project=True), _PROMISE) == {"f": _AGAINST}


@pytest.mark.parametrize("figure", [_figure(), _figure(whole_project=None), _figure(whole_project=True, financing_share=0.5)])
def test_no_doubt_where_report_and_framework_agree_or_the_report_is_silent(figure):
    assert _doubts(figure, _PROMISE) == {}


def test_a_whole_project_without_a_promise_is_no_doubt():
    assert _doubts(_figure(whole_project=True)) == {}


def test_the_framework_never_changes_the_result():
    figures = [_figure(), _figure("re_generation", 500, ref="mwh", whole_project=True)]
    (alone,), (beside,) = calculate(_input(figures)).bonds, calculate(_input([*figures, _PROMISE])).bonds
    assert (alone.state, alone.measures) == (beside.state, beside.measures)


def _held_part(book, row) -> float:
    """What the formula of a row in `Figures` gives, following its references to the other sheets."""
    def number(cell) -> float:
        if isinstance(cell.value, str) and (found := re.fullmatch(r"='?([\w ]+)'?!([A-Z]+\d+)", cell.value)):
            return number(book[found[1]][found[2]])
        return cell.value
    sheet, formula = book["Figures"], book["Figures"][f"N{row}"].value
    up, down = formula.removeprefix("=").split("/")
    product = [1.0, 1.0]
    for n, cells in enumerate((up, down)):
        for cell in re.findall(r"[A-Z]\d+", cells):
            product[n] *= number(sheet[cell])
    return product[0] / product[1]


def test_the_excel_file_leads_from_the_total_to_the_reported_figure():
    data = _input([_figure(value=500, reference_currency="USD", whole_project=True, financing_share=0.5), _figure(ref="old", yearly=False)], currency="USD", allocated_share=0.4)
    result = calculate(data)
    book = load_workbook(io.BytesIO(workbook(data, result)))
    assert _held_part(book, 2) == pytest.approx(result.totals["ghg_avoided"].amount) == pytest.approx(10)
    assert book["Bonds"]["I2"].value.startswith("=SUMIFS(Figures!$N$2:$N$2") and book["Summary"]["B7"].value == "=SUM(Bonds!I2:I2)"
    assert book["Summary"]["E7"].value == pytest.approx(10) and book["Bonds"]["J2"].value is None  # not reported is empty, not zero
    assert [c.value for c in book["Not counted"][2]][6] == "The figure covers several years"


def test_the_excel_file_adds_up_the_stages_of_the_avoided_co2():
    data = _input([_figure(timing="measured", allocated_amount=50e6), _figure(ref="plan", timing="expected", allocated_amount=50e6)])
    data = data.model_copy(update={"rules": data.rules.model_copy(update={"stages": True})})
    result = calculate(data)
    book = load_workbook(io.BytesIO(workbook(data, result)))
    assert [row[0].value for row in book["Stages"].iter_rows(min_row=2)] == ["Realised: running and measured", "Expected: planned, being built or a forecast"]
    assert sum(row[3].value for row in book["Stages"].iter_rows(min_row=2)) == pytest.approx(result.totals["ghg_avoided"].amount)
    assert [book["Summary"][f"A{r}"].value for r in (16, 18)] == ["Realised: running and measured", "Expected: planned, being built or a forecast"]
    assert book["Summary"]["B16"].value == "=SUMIF(Stages!A:A,A16,Stages!D:D)"


def test_the_excel_file_lists_the_other_goals_apart():
    data = _input([_figure(field="waste_treated_t", whole_project=True)])
    data = data.model_copy(update={"rules": data.rules.model_copy(update={"goals": True})})
    book = load_workbook(io.BytesIO(workbook(data, calculate(data))))
    assert [c.value for c in book["Other goals"][2]][:1] == ["Waste treated, t a year"] and book["Other goals"]["D2"].value.startswith("Upper limit")
    assert book["Other goals"]["G2"].value == pytest.approx(100) and book["Summary"]["E7"].value == 0


def test_a_quote_from_a_report_never_becomes_a_formula():
    data = _input([_figure(quote='=HYPERLINK("http://x")\x0b')])
    cell = load_workbook(io.BytesIO(workbook(data, calculate(data))))["Figures"]["R2"]
    assert (cell.value, cell.data_type) == ('=HYPERLINK("http://x")', "s")


def test_the_result_of_a_list_downloads_as_excel(client):
    service.import_package(_package(), "ana")
    answer = client.get(f"{API}/impact/workbook", params={"portfolio_id": "P", "as_of_date": DAY})
    assert answer.headers["content-disposition"] == f'attachment; filename="green-bonds-{DAY}.xlsx"'
    assert load_workbook(io.BytesIO(answer.content))["Figures"]["E2"].value == 1000
    assert client.get(f"{API}/impact/workbook", params={"portfolio_id": "P", "as_of_date": "2020-01-01"}).status_code == 404


def test_the_package_for_auditors_holds_what_was_saved_with_checksums(client):
    service.import_package(_package(), "ana")
    saved = client.post(f"{API}/calculations", json={"portfolio_id": "P", "as_of_date": DAY}).json()["calculation_id"]
    service.import_package(_package(value=2000), "ana")  # a later correction does not reach the saved result
    archive = zipfile.ZipFile(io.BytesIO(client.get(f"{API}/calculations/{saved}/package").content))
    files = {name: archive.read(name) for name in archive.namelist()}
    sums = dict(reversed(line.split("  ")) for line in files.pop("checksums.txt").decode().splitlines())
    assert sums == {name: hashlib.sha256(content).hexdigest() for name, content in files.items()}
    assert json.loads(files["result.json"])["totals"]["ghg_avoided"]["amount"] == 100
    assert list(json.loads(files["inputs.json"])["pools"]) == ["alpha-1"] and "gives the same result" in files["README.txt"].decode()
    assert list(csv.reader(io.StringIO(files["sources.csv"].decode("utf-8-sig"))))[1] == ["alpha.pdf", "", "7"]


def test_a_bond_shows_which_figure_to_look_at_again(client):
    package = _package()
    package.figures[0].allocated_amount = package.figures[0].reference_amount = 50e6
    service.import_package(package, "ana")
    pool = client.get(f"{API}/bonds/{_bond_id(client)}").json()["pools"][0]
    assert (pool["allocated_share"], pool["figures"][0]["not_counted"], pool["figures"][0]["doubt"]) == (1, None, "The allocated proceeds of the bonds are 2 times the amount the figure relates to")


def _bond_id(client) -> str:
    return client.get(f"{API}/impact", params={"portfolio_id": "P", "as_of_date": DAY}).json()["bonds"][0]["security_id"]
