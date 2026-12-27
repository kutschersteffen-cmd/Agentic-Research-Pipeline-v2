"""Green Bonds: the report for investors about a saved result. It holds only what the saved result, its inputs and the rules hold.
Invented data."""

# ruff: noqa: F811 - the fixtures are imported
from __future__ import annotations

import io
import re
import uuid
import zipfile

import pytest
from openpyxl import load_workbook

from arp.db.green_bond_models import ImpactCalculation
from arp.db.session import transaction
from arp.domains.argus.green_bonds import service
from arp.domains.argus.green_bonds.package import DocumentEntry, Package
from tests.test_argus_projects_api import client, run_store, settings  # noqa: F401 - fixtures
from tests.test_green_bond_sign_off import LIST, _as, _bond, _save
from tests.test_green_bonds_api import ALPHA, API, BETA, _package

QUOTE = "We finance <b>wind</b> & solar farms."


def _two_bonds(**statement) -> Package:
    """Alpha counts with 1,000 t. The report on Beta covers an older bond only."""
    entries = _package().model_dump()
    entries["bonds"].append({"isin": BETA, "name": "Beta 2031", "issuer": "Beta", "currency": "EUR", "issue_size": 50e6})
    entries["pools"].append({"pool_id": "beta-1", "issuer": "Beta", "name": "Beta report", "level": "bond", "bonds": [{"isin": BETA, "relation": "older_bond"}]})
    figure = entries["figures"][0] | {"document_url": "https://example.com/alpha.pdf"}
    said = figure | {"value": None, "yearly": None, "whole_project": None, "unit": None, "allocated_amount": None, "reference_amount": None, "field": "report_statement", "value_text": "quoted"}
    entries["figures"] = [figure, said | {"ref": "alpha-1-2", "category": "money", "quote": QUOTE} | statement,
                          figure | {"ref": "beta-1-1", "pool_id": "beta-1", "value": 777, "document": "beta.pdf", "document_url": "javascript:alert(1)", "page": 3}]
    entries["lists"][0]["positions"].append({"isin": BETA, "nominal": 5e6, "market_value_eur": 5e6})
    entries["documents"] = [DocumentEntry(document="alpha.pdf", kind="report", dated="2026-04")]
    return Package.model_validate(entries)


def _report(client, calculation_id: str) -> str:
    answer = client.get(f"{API}/calculations/{calculation_id}/report")
    assert answer.status_code == 200, answer.text
    return answer.text


def _text(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.split("<main", 1)[1].split("<script", 1)[0].split("Made by ARP", 1)[0])).replace("\u00a0", " ")


@pytest.fixture
def loaded(client):
    service.import_package(_two_bonds(), "ana")
    _as("ana", "analyst")
    return client


def test_the_report_shows_the_saved_result_and_not_todays_figures(loaded):
    calculation = _save(loaded)
    service.import_package(_package(value=9000).model_copy(update={"lists": []}), "ana")
    text = _text(_report(loaded, calculation))
    assert "100 t CO₂e avoided a year, as the issuers report it" in text
    assert "1 of 2 bonds have a report that covers them" in text
    assert "9,000" not in text and "900 t" not in text


def _released(client) -> str:
    client.post(f"{API}/bonds/{_bond(client)}/reports/alpha-1/confirm")
    for f in client.get(f"{API}/figures", params=LIST).json()["figures"]:
        client.post(f"{API}/figures/{f['figure_id']}/check", json={})
    calculation = _save(client)
    _as("ben", "approver")
    assert client.post(f"{API}/calculations/{calculation}/release").status_code == 204
    return calculation


def test_a_draft_comes_out_the_same_after_every_later_change_of_the_data(loaded):
    calculation = _save(loaded)
    before = _report(loaded, calculation)
    assert _report(loaded, calculation) == before
    changed = _two_bonds(quote="Another sentence.").model_copy(update={"lists": [], "documents": [DocumentEntry(document="beta.pdf", kind="report", dated="2020-01")]})
    changed.figures[0].value = 9000
    service.import_package(changed, "ana")
    loaded.post(f"{API}/bonds/{_bond(loaded)}/reports/alpha-1/confirm")
    assert _report(loaded, calculation) == before


def test_a_draft_stays_the_same_when_its_own_document_gets_a_date(client):
    package = _two_bonds()
    dated, package.documents = package.documents, []
    service.import_package(package, "ana")
    _as("ana", "analyst")
    calculation = _save(client)
    before = _report(client, calculation)
    service.import_package(Package(documents=dated), "ana")
    assert _report(client, calculation) == before


def test_a_released_report_stays_the_same_file_when_rules_or_texts_of_arp_change(loaded, monkeypatch):
    calculation = _released(loaded)
    before = _report(loaded, calculation)
    monkeypatch.setattr(service, "investor_report", lambda *_: "another page")
    assert _report(loaded, calculation) == before
    _as("ana", "analyst")
    assert _report(loaded, _save(loaded)) == "another page"


def test_a_reason_names_the_rule_behind_it(loaded):
    text = _text(_report(loaded, _save(loaded)))
    assert "No tonnes in the total. The issuer has reported on earlier bonds, but not on this one. (Rule 11)" in text


def test_what_a_reader_wrote_about_a_left_out_figure_is_no_text_for_investors(client):
    entries = _two_bonds().model_dump()
    entries["figures"][0]["left_out"] = "Looks odd to me"
    service.import_package(Package.model_validate(entries), "ana")
    _as("ana", "analyst")
    text = _text(_report(client, _save(client)))
    assert "Looks odd" not in text and "The reader of the report left the figure out, the data file gives the reason." in text


def test_a_quote_stands_word_for_word_with_its_page_and_is_no_markup(loaded):
    html = _report(loaded, _save(loaded))
    assert "“We finance &lt;b&gt;wind&lt;/b&gt; &amp; solar farms.”" in html
    assert 'href="https://example.com/alpha.pdf#page=7"' in html
    assert "javascript:" not in html


def test_the_report_stays_a_draft_until_everything_it_shows_is_confirmed_and_released(loaded):
    first = _save(loaded)
    text = _text(_report(loaded, first))
    assert "Draft, not released. Not for investors." in text
    assert "Nobody has compared 3 of 3 figures and quotes from the reports of the largest positions with their page" in text

    loaded.post(f"{API}/bonds/{_bond(loaded)}/reports/alpha-1/confirm")
    figures = loaded.get(f"{API}/figures", params=LIST).json()["figures"]
    assert [(f["field"], f["held_part"]) for f in figures] == [("ghg_avoided", 100), ("report_statement", 0), ("ghg_avoided", 0)]
    for f in figures:
        loaded.post(f"{API}/figures/{f['figure_id']}/check", json={})
    second = _save(loaded)
    _as("ben", "approver")
    assert loaded.post(f"{API}/calculations/{second}/release").status_code == 204
    html = _report(loaded, second)
    assert "Released on" in _text(html) and "Draft" not in html


def test_a_quote_or_figure_a_person_found_wrong_is_not_in_the_next_report(loaded):
    for f in loaded.get(f"{API}/figures", params=LIST).json()["figures"][1:]:
        assert loaded.post(f"{API}/figures/{f['figure_id']}/check", json={"wrong": "not on this page"}).status_code < 300
    html = _report(loaded, _save(loaded))
    assert "We finance" not in html and "777" not in _text(html)


def test_a_result_saved_without_the_estimate_gets_no_report(loaded):
    calculation = _save(loaded)
    with transaction() as session:
        row = session.get(ImpactCalculation, uuid.UUID(calculation))
        row.result = {k: v for k, v in row.result.items() if k != "estimates"}
    answer = loaded.get(f"{API}/calculations/{calculation}/report")
    assert answer.status_code == 422 and "Save the result again" in answer.json()["detail"]


def test_an_unknown_result_has_no_report(loaded):
    assert loaded.get(f"{API}/calculations/{uuid.uuid4()}/report").status_code == 404


def test_the_file_for_auditors_holds_the_estimate_of_each_bond(loaded):
    answer = loaded.get(f"{API}/calculations/{_save(loaded)}/package")
    package = zipfile.ZipFile(io.BytesIO(answer.content))
    [name] = [n for n in package.namelist() if n.endswith(".xlsx")]
    book = load_workbook(io.BytesIO(package.read(name)))
    [row] = [r for r in book["Estimate"].iter_rows(values_only=True) if r[0] == ALPHA]
    assert row[2] == 100 and len(row) == 6 and all(0 <= value <= 100 for value in row[3:])
