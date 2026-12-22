"""Argus ledger grid (spec desk-uploads-ledger, slice 4): one year of values for many companies, a status per cell."""


from typing import NamedTuple

import pytest

from arp.argus.flows import ArgusFlow, FlowStore
from arp.argus.ledger_grid import build_grid
from arp.db.runs import RunStore
from arp.schemas.common import CompanyRef, RunManifest


class Env(NamedTuple):
    store: RunStore
    flows: FlowStore


@pytest.fixture
def env(tmp_path, pg):
    return Env(RunStore(pg, tmp_path / "runs"), FlowStore(pg, tmp_path / "imports"))  # the grid reads a run's schema input


def _field(value, year="2025", field_id="capex", name="Total capex", route="auto_accept", state="found", unit="EUR m", **extra):
    return {"field_id": field_id, "field_name": name, "value": value, "confidence": 0.9, "value_state": state, "unit": unit,
            "period_end": f"{year}-12-31" if year else None, "route": route, **extra}


def _run(store, run_id, created, fields, company_id="rwe", name="RWE", batch=None):
    params = {"schema_name": "Capex"} | ({"batch_id": batch} if batch else {})
    store.save_manifest(RunManifest(run_id=run_id, run_type="extraction", created_at=created, company_count=1, params=params))
    store.save_companies(run_id, [CompanyRef(company_id=company_id, name=name)])
    store.append_result(run_id, {"company_id": company_id, "name": name, "issuer_key": f"ik-{company_id}", "fields": fields})


def _key(company_id, f):
    return f"ik-{company_id}:{f['field_id']}:{f['period_end']}"


def _decide(store, run_id, f, decision, *, reason="other", decided_at="2026-12-01T00:00:00+00:00", corrected=None, company_id="rwe"):
    key = _key(company_id, f)
    store.append_review_item(run_id, {"item_key": key, "field": f})
    row = {"item_key": key, "decision": decision, "reason_code": reason, "step": "first", "second_required": False,
           "decided_at": decided_at, "user_id": "u"}
    if corrected is not None:
        row["corrected_value"] = corrected
    store.append_decision_row(run_id, row)


def _cells(env, **params):
    """The grid as the projects results page builds it: the reporting years of the flows that started the runs."""
    flow_years = {f.run_id: f.reporting_year for f in env.flows.list() if f.run_id and f.reporting_year}
    return build_grid(env.store, flow_years, **params).model_dump()


def test_a_newer_year_comes_from_the_newer_run_and_a_field_in_review_needs_you(env):
    store = env.store
    old = _field(11320, "2024", route="review")
    _run(store, "R1", "2026-10-12T09:00:00+00:00", [old])
    _decide(store, "R1", old, "approve")
    new, coal = _field(11887, "2025", route="review"), _field(None, "2025", "coal", "Coal exit year", route="review", state="not_found", unit=None)
    _run(store, "R2", "2026-11-29T09:00:00+00:00", [new, coal])
    _decide(store, "R2", new, "approve")
    body = _cells(env, year=2025)
    assert body["years"] == [2025, 2024] and body["year"] == 2025
    by_field = {c["field_id"]: c for c in body["cells"]}
    assert by_field["capex"] | {} == {"company_id": "rwe", "field_id": "capex", "year": 2025, "value": 11887, "unit": "EUR m",
                                     "status": "approved", "run_id": "R2", "item_key": _key("rwe", new)}
    assert by_field["coal"]["status"] == "needs_you" and by_field["coal"]["value"] is None
    assert _cells(env)["year"] == 2025  # no year: the newest


def test_a_newer_not_disclosed_rejection_wins_but_any_other_rejection_is_dropped(env):
    store = env.store
    a, b = _field(100, route="review"), _field(120, route="review")
    _run(store, "R1", "2026-10-01T00:00:00+00:00", [a])
    _decide(store, "R1", a, "approve", decided_at="2026-10-02T00:00:00+00:00")
    _run(store, "R2", "2026-11-01T00:00:00+00:00", [b])
    _decide(store, "R2", b, "reject", reason="not_disclosed", decided_at="2026-11-02T00:00:00+00:00")
    (cell,) = _cells(env, year=2025)["cells"]
    assert (cell["value"], cell["status"], cell["run_id"]) == (None, "not_disclosed", "R2")
    store.append_decision_row("R2", {"item_key": _key("rwe", b), "decision": "reject", "reason_code": "wrong_value", "step": "resolution",
                                    "decided_at": "2026-11-03T00:00:00+00:00", "user_id": "u"})
    (cell,) = _cells(env, year=2025)["cells"]
    assert (cell["value"], cell["status"], cell["run_id"]) == (100, "approved", "R1")


def test_a_newer_run_that_never_needed_review_beats_an_older_decision(env):
    store = env.store
    a = _field(100, route="review")
    _run(store, "R1", "2026-01-01T00:00:00+00:00", [a])
    _decide(store, "R1", a, "approve", decided_at="2026-01-10T00:00:00+00:00")
    _run(store, "R3", "2026-02-01T00:00:00+00:00", [_field(110)])
    (cell,) = _cells(env, year=2025)["cells"]
    assert (cell["value"], cell["status"], cell["run_id"]) == (110, "unreviewed", "R3")  # auto-accepted, nobody approved it


def test_an_auto_accepted_miss_is_unreviewed_not_not_disclosed(env):
    store = env.store
    _run(store, "R1", "2026-02-01T00:00:00+00:00", [_field(None, state="not_found", not_found_reason="no_passage")])
    (cell,) = _cells(env, year=2025)["cells"]
    assert (cell["value"], cell["status"]) == (None, "unreviewed")


def test_a_correction_gives_its_value_and_unit_and_a_derived_boolean_is_calculated(env):
    store = env.store
    capex = _field(11887, route="review")
    flag = _field(True, field_id="coal_exit", name="Coal exit", unit=None)
    _run(store, "R2", "2026-11-01T00:00:00+00:00", [capex, flag])
    _decide(store, "R2", capex, "correct", corrected={"value": 12000, "unit": "EUR bn"})
    fields = [{"field_id": i, "name": i, "data_type": t, "description": "d", "extraction_instructions": "x", **extra}
              for i, t, extra in (("capex", "number", {}), ("capex_flag", "boolean", {}),
                                  ("coal_exit", "boolean", {"derived_rule": {"all_of": ["capex_flag"]}}))]
    store.put_input("R2", "schema", {"name": "S", "fields": fields})
    cells = {c["field_id"]: c for c in _cells(env, year=2025)["cells"]}
    assert (cells["capex"]["value"], cells["capex"]["unit"], cells["capex"]["status"]) == (12000, "EUR bn", "approved")
    assert cells["coal_exit"]["status"] == "calculated"


def test_a_field_without_period_end_takes_the_flow_year_else_the_year_before_the_run(env, pg, tmp_path):
    store = env.store
    _run(store, "R3", "2026-03-02T00:00:00+00:00", [_field(5, year=None)])
    assert _cells(env)["cells"][0]["year"] == 2025
    env.flows.save(ArgusFlow(flow_id="f1", created_at="t", updated_at="t", started_by="u", started_by_name="U", run_id="R3", reporting_year=2022))
    assert _cells(env)["cells"][0]["year"] == 2022


def test_filters_sort_and_the_company_cap(env):
    store = env.store
    for cid, name in (("b-co", "B Co"), ("a-co", "a Co"), ("c-co", "C Co")):
        _run(store, f"r-{cid}", "2026-11-01T00:00:00+00:00", [_field(1), _field(2, field_id="coal", name="Coal")], company_id=cid, name=name)
    body = _cells(env, fields="capex", companies="A-CO,c-co", year=2025)
    assert body["companies"] == [{"company_id": "a-co", "name": "a Co"}, {"company_id": "c-co", "name": "C Co"}]
    assert [f["field_id"] for f in body["fields"]] == ["capex"] and len(body["cells"]) == 2


def test_list_item_fields_are_left_out_and_the_company_cap_is_200(env):
    store = env.store
    for i in range(205):
        _run(store, f"r{i}", "2026-11-01T00:00:00+00:00", [_field(i), _field(1, field_id="act", name="Action", basis="action:x")],
             company_id=f"c{i:03d}", name=f"Co {i:03d}")
    body = _cells(env, year=2025)
    assert (body["companies_total"], len(body["companies"]), len(body["cells"])) == (205, 200, 200)


def test_an_approved_field_without_a_value_is_not_disclosed_and_the_default_year_has_the_most_cells(env):
    store = env.store
    nothing = _field(None, "2025", route="review", state="not_found")
    _run(store, "R1", "2026-11-01T00:00:00+00:00", [nothing, _field(1, "2025", "b", "B"), _field(2, "2026", "c", "C")])
    _decide(store, "R1", nothing, "approve")
    body = _cells(env)  # 2025 holds two cells, 2026 one: the year with the most
    assert body["year"] == 2025 and body["years"] == [2026, 2025]
    cell = next(c for c in body["cells"] if c["field_id"] == "capex")
    assert (cell["status"], cell["value"]) == ("not_disclosed", None)


def test_company_ids_use_the_newest_runs_spelling_in_companies_and_cells(env):
    store = env.store
    _run(store, "old", "2026-10-01T00:00:00+00:00", [_field(1)], company_id="rwe")
    _run(store, "new", "2026-11-01T00:00:00+00:00", [_field(2, field_id="x", name="X")], company_id="RWE")
    body = _cells(env, year=2025)
    assert [c["company_id"] for c in body["companies"]] == ["RWE"]
    assert {c["company_id"] for c in body["cells"]} == {"RWE"}


def _scan_counter(monkeypatch):
    """The run ids the grid had to read, in order."""
    from arp.argus import ledger_grid

    read: list[str] = []
    real = ledger_grid._run_candidates
    monkeypatch.setattr(ledger_grid, "_run_candidates", lambda store, m, year: read.append(m.run_id) or real(store, m, year))
    return read


def test_a_run_is_read_once_until_one_of_its_rows_changes(env, monkeypatch):
    store = env.store
    read = _scan_counter(monkeypatch)
    f = _field(11, route="review")
    _run(store, "R1", "2026-10-01T00:00:00+00:00", [f])
    _run(store, "R2", "2026-11-01T00:00:00+00:00", [_field(22, field_id="x", name="X")], company_id="eon", name="E.ON")
    first = _cells(env, year=2025)
    assert _cells(env, year=2025) == first and sorted(read) == ["R1", "R2"]  # the second call read nothing
    assert _cells(env, year=2025, fields="x", companies="eon")["cells"][0]["value"] == 22 and len(read) == 2  # filters need no read

    _decide(store, "R1", f, "approve")  # a decision: only its run is read again, and the cell changes
    assert {c["field_id"]: c["status"] for c in _cells(env, year=2025)["cells"]}["capex"] == "approved"
    assert read[2:] == ["R1"]

    store.append_result("R2", {"company_id": "eon", "name": "E.ON", "issuer_key": "ik-eon", "fields": [_field(5, field_id="y", name="Y")]})
    assert {c["field_id"] for c in _cells(env, year=2025)["cells"]} == {"capex", "x", "y"}
    assert read[3:] == ["R2"]


def test_a_flow_year_and_a_new_run_are_picked_up(env, pg, tmp_path, monkeypatch):
    store = env.store
    read = _scan_counter(monkeypatch)
    _run(store, "R1", "2026-10-01T00:00:00+00:00", [_field(1, year=None)])
    assert _cells(env)["years"] == [2025]  # no flow: the year before the run
    env.flows.save(
        ArgusFlow(flow_id="f1", created_at="t", updated_at="t", started_by="u", started_by_name="U", run_id="R1", reporting_year=2023))
    assert _cells(env)["years"] == [2023] and read == ["R1", "R1"]  # the flow's year changed the cache key

    _run(store, "R2", "2026-11-01T00:00:00+00:00", [_field(2, "2024", "z", "Z")], company_id="eon", name="E.ON")
    assert _cells(env)["companies_total"] == 1 and read[2:] == ["R2"]  # R1 stayed cached
