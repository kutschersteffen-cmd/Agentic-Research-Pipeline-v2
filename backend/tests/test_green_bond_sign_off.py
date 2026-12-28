"""Green Bonds: a person confirms that a report belongs to a bond, and an approver releases a saved result. Invented data."""

# ruff: noqa: F811 - the fixtures are imported
from __future__ import annotations

import io

import pytest
from openpyxl import load_workbook

from arp.api.auth import Principal, current_user
from arp.api.main import app
from arp.domains.argus.green_bonds import service
from arp.domains.argus.green_bonds.package import DocumentEntry, Package
from tests.test_argus_projects_api import client, run_store, settings  # noqa: F401 - fixtures
from tests.test_green_bonds_api import ALPHA, API, DAY, _package

LIST = {"portfolio_id": "P", "as_of_date": DAY}


def _as(user: str, role: str) -> None:
    app.dependency_overrides[current_user] = lambda: Principal(user_id=user, name=user, role=role, roles=["holdings_reader"])


def _bond(client) -> str:
    return client.get(f"{API}/impact", params=LIST).json()["bonds"][0]["security_id"]


def _check(client, key: str) -> dict:
    [bond] = client.get(f"{API}/impact/checks", params=LIST).json()["bonds"]
    return next(c for c in bond["checks"] if c["key"] == key)


def _confirm(client):
    return client.post(f"{API}/bonds/{_bond(client)}/reports/alpha-1/confirm")


def _save(client) -> str:
    return client.post(f"{API}/calculations", json=LIST).json()["calculation_id"]


def _dated(kind: str = "report") -> Package:
    return Package(documents=[DocumentEntry(document="alpha.pdf", kind=kind, dated="2026-04")])


@pytest.fixture
def loaded(client):
    service.import_package(_package(), "ana")
    _as("ana", "analyst")
    return client


def test_a_person_confirms_that_a_report_belongs_to_a_bond(loaded):
    assert _check(loaded, "assignment")["state"] == "person"
    assert _confirm(loaded).status_code == 204
    assert _check(loaded, "assignment") == {"key": "assignment", "state": "fine", "note": "Confirmed by ana"}
    detail = loaded.get(f"{API}/bonds/{_bond(loaded)}").json()
    assert detail["pools"][0]["confirmed_by"] == "ana"
    assert loaded.post(f"{API}/bonds/{_bond(loaded)}/reports/other/confirm").status_code == 404


def test_the_same_package_keeps_the_confirmation_and_another_relation_removes_it(loaded):
    _confirm(loaded)
    service.import_package(_package(), "ben")
    assert _check(loaded, "assignment")["state"] == "fine"
    changed = _package().model_dump()
    changed["pools"][0]["bonds"] = [{"isin": ALPHA, "relation": "older_bond"}]
    service.import_package(Package.model_validate(changed), "ben")
    assert _check(loaded, "assignment")["state"] == "person"


def test_a_document_gets_its_kind_and_date_from_a_package_once(loaded):
    assert _check(loaded, "documents")["state"] == "person"
    assert service.import_package(_dated(), "ana").documents == 1
    assert service.import_package(_dated(), "ana").documents == 0
    assert _check(loaded, "documents") == {"key": "documents", "state": "fine", "note": "alpha.pdf (2026-04)"}


def test_a_result_is_released_only_when_people_have_confirmed_everything_behind_it(loaded):
    first = _save(loaded)
    _as("ben", "approver")
    missing = loaded.get(f"{API}/calculations/{first}/release").json()["missing"]
    assert [m.split(" ")[0] for m in missing] == ["A", "For", "Nobody", "Kind"] and "95 % are needed" in missing[0]
    refused = loaded.post(f"{API}/calculations/{first}/release")
    assert refused.status_code == 422 and missing[0] in refused.json()["detail"]

    _confirm(loaded)
    service.import_package(_dated(), "ana")
    [figure] = loaded.get(f"{API}/figures", params=LIST).json()["figures"]
    loaded.post(f"{API}/figures/{figure['figure_id']}/check", json={})
    assert len(loaded.get(f"{API}/calculations/{first}/release").json()["missing"]) == 2  # the saved result still holds the unconfirmed figure

    _as("ana", "analyst")
    second = _save(loaded)
    assert loaded.get(f"{API}/calculations/{second}/release").json()["missing"] == []
    assert loaded.post(f"{API}/calculations/{second}/release").status_code == 403
    _as("ana", "approver")
    assert loaded.post(f"{API}/calculations/{second}/release").status_code == 409  # her own
    _as("ben", "approver")
    assert loaded.post(f"{API}/calculations/{second}/release").status_code == 204
    assert loaded.post(f"{API}/calculations/{second}/release").status_code == 409  # only once
    released = {c["calculation_id"]: c["released_by"] for c in loaded.get(f"{API}/calculations", params={"portfolio_id": "P"}).json()["calculations"]}
    assert released == {first: None, second: "ben"}


def test_the_file_of_a_list_shows_the_checks_and_the_taxonomy(loaded):
    answer = loaded.get(f"{API}/impact/workbook", params=LIST)
    book = load_workbook(io.BytesIO(answer.content))
    assert {"Checks", "EU taxonomy"} <= set(book.sheetnames)
    assert "Alpha 2030" in [c.value for c in book["Checks"][2]]
