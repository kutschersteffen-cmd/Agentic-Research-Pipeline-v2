"""Argus company ledger: one company's approved values by year across all extraction runs."""

import pytest
from fastapi.testclient import TestClient

from arp.api.deps import settings_dep
from arp.api.main import app
from arp.config import Settings
from arp.schemas.common import CompanyRef, RunManifest
from arp.storage.run_store import RunStore

IK = "lei:RWE"


@pytest.fixture
def env(tmp_path, pg):
    settings = Settings(anthropic_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache")
    app.dependency_overrides[settings_dep] = lambda: settings
    yield TestClient(app), RunStore(pg, tmp_path / "runs")
    app.dependency_overrides.pop(settings_dep, None)


def _field(value, year, field_id="capex", name="Total capex", route="auto_accept"):
    return {"field_id": field_id, "field_name": name, "value": value, "confidence": 0.9, "value_state": "found",
            "period_end": f"{year}-12-31", "route": route}


def _run(store, run_id, created, fields, company_id="rwe", name="RWE", ticker="RWEG", *, trial=False):
    params = {"schema_name": "Capex", "schema_version": "s:v2"} | ({"trial": True} if trial else {})
    store.save_manifest(RunManifest(run_id=run_id, run_type="extraction", created_at=created, company_count=1, params=params))
    store.save_companies(run_id, [CompanyRef(company_id=company_id, name=name, ticker=ticker)])
    store.append_result(run_id, {"company_id": company_id, "name": name, "issuer_key": IK, "fields": fields})


def _review(store, run_id, field, decision, corrected=None):
    """`corrected` is the value, or the whole `corrected_value` dict as the review form sends it."""
    key = f"{IK}:{field['field_id']}:{field['period_end']}"
    store.append_review_item(run_id, {"item_key": key, "issuer_key": IK, "company_id": "rwe", "name": "RWE", "run_id": run_id,
                                     "field_id": field["field_id"], "period_end": field["period_end"], "field": field})
    if decision:
        row = {"item_key": key, "decision": decision, "decided_at": "t", "user_id": "x"}
        if corrected is not None:
            row["corrected_value"] = corrected if isinstance(corrected, dict) else {"value": corrected}
        store.append_decision_row(run_id, row)


def test_values_by_year_change_and_last_run(env):
    client, store = env
    _run(store, "a", "2026-10-12T09:00:00+00:00", [_field(8690, 2023)])
    reviewed = _field(11000, 2024, route="review")
    _run(store, "b", "2026-11-01T09:00:00+00:00", [reviewed, _field(11887, 2025)])
    _review(store, "b", reviewed, "correct", corrected=11320)
    _run(store, "c", "2026-11-29T09:00:00+00:00", [_field(11887, 2025)])
    r = client.get("/api/argus/ledger/rwe")
    assert r.status_code == 200
    body = r.json()
    assert (body["name"], body["ticker"]) == ("RWE", "RWEG")
    assert body["rows"] == [{"field": "Total capex", "field_id": "capex", "values": {"2023": 8690, "2024": 11320, "2025": 11887},
                             "change": "+5 %", "last_run": "29 Nov"}]
    assert [(x["run_id"], x["label"], x["date"]) for x in body["runs"]] == [("c", "Capex v2", "29 Nov"), ("b", "Capex v2", "1 Nov"),
                                                                              ("a", "Capex v2", "12 Oct")]


def test_the_newer_run_wins_a_year_and_a_missing_year_is_null(env):
    client, store = env
    _run(store, "old", "2026-10-01T00:00:00+00:00", [_field(100, 2024), _field(1, 2023, "x", "Other")])
    _run(store, "new", "2026-11-01T00:00:00+00:00", [_field(120, 2024)])
    rows = {r["field"]: r for r in client.get("/api/argus/ledger/rwe").json()["rows"]}
    assert rows["Total capex"]["values"] == {"2023": None, "2024": 120}
    assert rows["Other"]["values"] == {"2023": 1, "2024": None}
    assert rows["Other"]["change"] is None


def test_values_nobody_accepted_are_left_out(env):
    client, store = env
    waiting, rejected = _field(1, 2024, "a", "A", route="review"), _field(2, 2024, "b", "B", route="review")
    _run(store, "r", "2026-11-01T00:00:00+00:00", [waiting, rejected, _field(3, 2024, "c", "C")])
    _review(store, "r", waiting, None)
    _review(store, "r", rejected, "reject")
    body = client.get("/api/argus/ledger/rwe").json()
    assert [r["field"] for r in body["rows"]] == ["C"]


def test_change_is_null_without_a_number_or_a_base(env):
    client, store = env
    _run(store, "r", "2026-11-01T00:00:00+00:00",
         [_field(0, 2024, "a", "A"), _field(5, 2025, "a", "A"), _field(None, 2024, "b", "B"), _field(5, 2025, "b", "B"),
          _field(10, 2024, "c", "C"), _field(7, 2025, "c", "C")])
    rows = {r["field"]: r for r in client.get("/api/argus/ledger/rwe").json()["rows"]}
    assert (rows["A"]["change"], rows["B"]["change"], rows["C"]["change"]) == (None, None, "-30 %")


def test_unknown_company_is_404_and_a_company_without_values_is_empty(env):
    client, store = env
    assert client.get("/api/argus/ledger/nope").status_code == 404
    waiting = _field(1, 2024, route="review")
    _run(store, "r", "2026-11-01T00:00:00+00:00", [waiting])
    _review(store, "r", waiting, None)
    body = client.get("/api/argus/ledger/RWE").json()
    assert (body["rows"], body["runs"]) == ([], [])


def test_trial_runs_do_not_count(env):
    client, store = env
    _run(store, "t", "2026-11-01T00:00:00+00:00", [_field(1, 2024)], trial=True)
    assert client.get("/api/argus/ledger/rwe").status_code == 404


def test_search_matches_name_id_and_ticker(env):
    client, store = env
    _run(store, "a", "2026-11-01T00:00:00+00:00", [_field(1, 2024)])
    _run(store, "b", "2026-11-02T00:00:00+00:00", [_field(1, 2024)], company_id="e1", name="E.ON SE", ticker="EOAN")
    names = lambda q: [c["company_id"] for c in client.get("/api/argus/ledger", params={"q": q}).json()]  # noqa: E731
    assert names("rw") == ["rwe"]
    assert names("eoan") == ["e1"]
    assert names("") == ["e1", "rwe"]
    assert names("zzz") == []


def _unit(value, year, unit, canonical, canonical_unit="EUR"):
    return _field(value, year) | {"unit": unit, "canonical_value": canonical, "canonical_unit": canonical_unit}


def test_a_year_in_another_unit_is_converted_to_the_newest_values_unit(env):
    client, store = env
    _run(store, "a", "2026-10-01T00:00:00+00:00", [_unit(11.32, 2024, "EUR billion", 11.32e9)])
    _run(store, "b", "2026-11-01T00:00:00+00:00", [_unit(11887, 2025, "EUR million", 11.887e9)])
    [row] = client.get("/api/argus/ledger/rwe").json()["rows"]
    assert row["values"] == {"2024": 11320, "2025": 11887}
    assert row["change"] == "+5 %"


def test_values_that_cannot_be_put_in_one_unit_keep_their_unit_and_have_no_change(env):
    client, store = env
    _run(store, "a", "2026-10-01T00:00:00+00:00", [_unit(72.3, 2024, "Mt", 72.3e6, "t CO2e")])
    _run(store, "b", "2026-11-01T00:00:00+00:00", [_unit(11887, 2025, "EUR million", 11.887e9)])
    [row] = client.get("/api/argus/ledger/rwe").json()["rows"]
    assert row["values"] == {"2024": 72.3, "2025": 11887}
    assert row["change"] is None


def test_a_correction_as_the_review_form_sends_it(env):
    client, store = env
    wrong_year = _unit(10000, 2024, "EUR million", 10e9, "EUR") | {"route": "review"}
    _run(store, "r", "2026-11-01T00:00:00+00:00", [wrong_year, _field(11887, 2025)])
    # the form sends text: the value as "11,320", the period of the value it was read from corrected to 2023
    _review(store, "r", wrong_year, "correct", {"value": "11,320", "unit": "EUR million", "period_end": "2023-12-31"})
    missing = _field(None, 2024, "m", "Missed") | {"route": "review", "value_state": "not_found"}
    store.append_result("r", {"company_id": "rwe", "name": "RWE", "issuer_key": IK, "fields": [missing]})
    _review(store, "r", missing, "correct", {"value": "7"})
    rows = {r["field"]: r for r in client.get("/api/argus/ledger/rwe").json()["rows"]}
    assert rows["Total capex"]["values"] == {"2023": 11320, "2024": None, "2025": 11887}
    assert rows["Missed"]["values"] == {"2023": None, "2024": 7, "2025": None}  # a value supplied for a missing one


def _cited(f, quote, page=41):
    return f | {"citations": [{"doc_id": "d1", "grounded": True, "char_start": 10, "char_end": 10 + len(quote), "quote": quote, "page": page}]}


def _source_fixture(store):
    """R1 reported 2024 in t CO2e, newer R2 reported 2025 in Mt CO2e: the ledger shows both in Mt CO2e."""
    f24 = _cited(_unit(11_000_000, 2024, "t CO2e", 11e6, "t CO2e") | {"field_id": "F", "field_name": "Scope 1"}, "Scope 1 was 11 000 000 t")
    f25 = _unit(12.5, 2025, "Mt CO2e", 12.5e6, "t CO2e") | {"field_id": "F", "field_name": "Scope 1"}
    _run(store, "R1", "2026-10-01T00:00:00+00:00", [f24])
    _run(store, "R2", "2026-11-01T00:00:00+00:00", [f25])
    return f24


def _source(client, year, field="F"):
    return client.get("/api/argus/ledger/rwe/source", params={"field_id": field, "year": year})


def test_every_row_has_its_field_id(env):
    client, store = env
    _source_fixture(store)
    assert [r["field_id"] for r in client.get("/api/argus/ledger/rwe").json()["rows"]] == ["F"]


def test_source_is_the_cell_in_the_rows_unit_and_the_value_as_reported(env):
    client, store = env
    _source_fixture(store)
    body = _source(client, 2024).json()
    assert (body["run_id"], body["value"], body["unit"]) == ("R1", 11.0, "Mt CO2e")
    assert (body["reported_value"], body["reported_unit"]) == (11_000_000, "t CO2e")
    [e] = body["evidence"]
    assert (e["quote"], e["page"], e["doc_id"]) == ("Scope 1 was 11 000 000 t", 41, "d1")


def test_source_of_a_value_that_cannot_be_converted_is_as_reported(env):
    client, store = env
    f24 = _source_fixture(store)
    # the 2024 value has no canonical value
    _run(store, "R1", "2026-10-01T00:00:00+00:00", [f24 | {"canonical_value": None, "canonical_unit": None}])
    body = _source(client, 2024).json()
    assert (body["value"], body["unit"]) == (body["reported_value"], body["reported_unit"]) == (11_000_000, "t CO2e")


def test_source_follows_a_persons_correction(env):
    client, store = env
    f24 = _source_fixture(store)
    _run(store, "R1", "2026-10-01T00:00:00+00:00", [f24 | {"route": "review"}])
    _review(store, "R1", f24 | {"route": "review"}, "correct", {"value": 10.9, "unit": "Mt CO2e"})
    body = _source(client, 2024).json()
    assert (body["reported_value"], body["reported_unit"], body["value"]) == (10.9, "Mt CO2e", 10.9)


def test_one_cell_that_cannot_be_converted_leaves_the_others_converted(env):
    client, store = env
    _source_fixture(store)
    f23 = _unit(5.0, 2023, "kt CO2e", None, None) | {"field_id": "F", "field_name": "Scope 1"}
    _run(store, "R0", "2026-09-01T00:00:00+00:00", [f23])
    body = _source(client, 2024).json()
    assert (body["value"], body["unit"]) == (11.0, "Mt CO2e")
    assert _source(client, 2023).json()["unit"] == "kt CO2e"


def test_source_404s(env):
    client, store = env
    _source_fixture(store)
    for year, field in ((1999, "F"), (2025, "nope")):
        r = _source(client, year, field)
        assert (r.status_code, r.json()["detail"]) == (404, "No value for this field and year")
    r = client.get("/api/argus/ledger/nope/source", params={"field_id": "F", "year": 2025})
    assert (r.status_code, r.json()["detail"]) == (404, "Company not found")
