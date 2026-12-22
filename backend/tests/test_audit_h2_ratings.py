"""Audit H2, slice 2 (spec audit-h2-numbers): ratings and plan analysis read converted values, keep overrides, pick
facts deterministically. AC-1 to AC-4d, AC-18 to AC-32."""

from __future__ import annotations

import threading
from datetime import date

import pytest
from sqlalchemy import select

from arp.db import models as m
from arp.db.session import transaction
from arp.domains.transition import ratings, scorecards
from arp.domains.transition.argus_values import argus_companies, refs_of
from arp.domains.transition.inputs import stored_inputs
from tests import test_ratings_api_pg as base
from tests import transition_alignment_helpers as helpers
from tests.transition_alignment_helpers import publish

api, facts, ANALYST, APPROVER = base.api, base.facts, base.ANALYST, base.APPROVER
seed_defaults = helpers.seed_defaults
TP = "/api/transition-projects/climate_transition"
RANK = {"type": "rank", "better": "higher"}
BANDS = {"type": "scale", "bands": [{"op": ">=", "value": 1000000000, "score": 3}, {"op": ">", "value": 0, "score": 1}]}
YES_NO = {"type": "yes_no"}


def one(field_id: str, rule: dict) -> dict:
    return two((field_id, rule))


def two(*metrics: tuple[str, dict]) -> dict:
    return {"pillars": [{"id": "P", "weight": 100, "themes": [{"id": "T", "weight": 100, "metrics": [
        {"field_id": f, "weight": 1, "missing_policy": "reweight", "rule": r} for f, r in metrics]}]}]}


def company(pg, name: str):
    with transaction(pg) as s:
        return s.scalar(select(m.Company.id).where(m.Company.name == f"Co {name}"))


def put(pg, run_store, name, field_id, value, *, period=None, canonical=None, basis="", page=47, **kw):
    """An approved fact of company `name` (created on first use through the `facts` fixture's resolver)."""
    kw = {"canonical_value": canonical, "canonical_unit": "EUR" if canonical is not None else None, **kw}
    publish(pg, run_store, [(company(pg, name), field_id, period, value, None, "P2", page)], basis=basis, **kw)


@pytest.fixture
def two_companies(facts, pg, run_store):
    facts("A", "f_a", True)  # creates the companies and registers the documents
    facts("B", "f_a", True)
    return pg, run_store


def preview(api, defn: dict) -> dict[str, dict]:
    res = api.as_(ANALYST).post("/api/ratings/preview", json={"definition": defn})
    assert res.status_code == 200, res.text
    return {c["company"]: c for c in res.json()["companies"]}


def test_rating_scores_the_converted_value(api, two_companies):  # AC-1
    pg, rs = two_companies
    put(pg, rs, "A", "f_num", 2.0, canonical=2e9)
    put(pg, rs, "B", "f_num", 1500, canonical=1.5e9)
    rows = preview(api, one("f_num", RANK))
    assert (rows["Co A"]["score"], rows["Co A"]["letter"], rows["Co A"]["indicators"]["f_num"]["value"]) == (100, "AAA", 2e9)
    assert (rows["Co B"]["score"], rows["Co B"]["letter"], rows["Co B"]["indicators"]["f_num"]["value"]) == (0, "CCC", 1.5e9)


def test_scale_bands_see_converted_values(api, two_companies):  # AC-2
    pg, rs = two_companies
    put(pg, rs, "A", "f_num", 2.0, canonical=2e9)
    put(pg, rs, "B", "f_num", 1500, canonical=1.5e9)
    rows = preview(api, one("f_num", BANDS))
    assert [rows[c]["indicators"]["f_num"]["points"] for c in ("Co A", "Co B")] == [3, 3]
    assert rows["Co A"]["score"] == rows["Co B"]["score"]


def test_an_edited_value_without_canonical_keeps_its_value(api, two_companies):  # AC-3
    pg, rs = two_companies
    put(pg, rs, "A", "f_num", 40)
    assert preview(api, one("f_num", RANK))["Co A"]["indicators"]["f_num"]["value"] == 40


def test_what_if_and_fields_unit(api, two_companies):  # AC-4b, AC-4c
    pg, rs = two_companies
    put(pg, rs, "A", "f_num", 2.0, canonical=2e9)
    rid = api.as_(ANALYST).post("/api/ratings", json={"name": "R", "definition": one("f_num", RANK)}).json()["scorecard_id"]
    ref = api.as_(ANALYST).get(f"/api/ratings/{rid}/versions/1/results").json()["companies"][0]["issuer_ref"]
    res = api.as_(ANALYST).post(f"/api/ratings/{rid}/versions/1/what-if", json={"issuer_ref": ref, "values": {}})
    assert res.status_code == 200, res.text
    assert res.json()["indicators"]["f_num"]["value"] == 2e9
    fields = {f["field_id"]: f for f in api.get("/api/ratings/fields").json()}
    assert fields["f_num"]["unit"] is None  # base._fields defines f_num without a unit; the key is what the rule reads


def test_plan_detail_reads_the_converted_value(api, seed_defaults, pg, run_store):  # AC-4
    from arp.db.companies import resolve

    with transaction(pg) as s:
        cid = resolve(s, [(m.IdScheme.UNIVERSE, "zed")], name="Zed Power", allow_create=True).company_id
    publish(pg, run_store, [(cid, "tc_lowcarbon_capex_share_pct", None, 5.0, "%", "P2", 3)],
            canonical_value=50.0, canonical_unit="%")
    detail = api.get(f"{TP}/companies/{cid}/detail")
    assert detail.status_code == 200, detail.text
    assert detail.json()["capex_detail"]["ry_pct"] == 50.0


# --- E03 ------------------------------------------------------------------------------------------------
def _add_isin(pg, name, value):
    with transaction(pg) as s:
        s.add(m.CompanyIdentifier(company_id=company(pg, name), scheme=m.IdScheme.ISIN, value=value))


def _rating(api, defn=None) -> str:
    return api.as_(ANALYST).post("/api/ratings", json={"name": "R", "definition": defn or one("f_a", YES_NO)}).json()["scorecard_id"]


def _row(api, rid, v=1):
    return api.as_(ANALYST).get(f"/api/ratings/{rid}/versions/{v}/results").json()["companies"][0]


def test_override_survives_the_company_gaining_an_isin(api, facts, pg):  # AC-18
    facts("X", "f_a", True)
    rid = _rating(api)
    ref = _row(api, rid)["issuer_ref"]
    assert api.as_(ANALYST).post(f"/api/ratings/{rid}/versions/1/overrides",
                                 json={"issuer_ref": ref, "letter": "CCC", "reason": "x"}).status_code == 201
    assert api.as_(APPROVER).post(f"/api/ratings/{rid}/versions/1/overrides/{ref}/approve").status_code == 200
    _add_isin(pg, "X", "DE0001234567")
    row = _row(api, rid)
    assert row["issuer_ref"] == "isin_DE0001234567" and (row["letter"], row["override"]["status"]) == ("CCC", "approved")
    assert row["calc_letter"] != "CCC"


def test_issuer_ref_is_the_first_isin(api, facts, pg):  # AC-19
    facts("X", "f_a", True)
    _add_isin(pg, "X", "DE000B")
    _add_isin(pg, "X", "DE000A")
    rid = _rating(api)
    assert [_row(api, rid)["issuer_ref"] for _ in range(2)] == ["isin_DE000A", "isin_DE000A"]


def test_override_is_found_under_another_key_of_the_company(api, facts, pg):  # AC-20, AC-20b
    facts("X", "f_a", True)
    _add_isin(pg, "X", "DE000A")
    rid = _rating(api)
    assert api.as_(ANALYST).post(f"/api/ratings/{rid}/versions/1/overrides",
                                 json={"issuer_ref": "isin_DE000A", "letter": "CCC", "reason": "x"}).status_code == 201
    assert set(ratings._overrides(rid, 1)) == {"isin_DE000A"}  # stored under the key it was proposed with
    uuid_ref = str(company(pg, "X"))
    res = api.as_(APPROVER).post(f"/api/ratings/{rid}/versions/1/overrides/{uuid_ref}/approve")
    assert res.status_code == 200 and res.json()["status"] == "approved"
    assert _row(api, rid)["override"]["status"] == "approved"


def test_analyst_inputs_follow_the_company_to_its_isin(api, seed_defaults, pg):  # AC-20c
    ref = str(seed_defaults["C"])
    assert api.as_(ANALYST).put(f"{TP}/companies/{ref}/inputs", json={"indicators": {"tc_new_unabated_coal": True}}).status_code == 200
    with transaction(pg) as s:
        s.add(m.CompanyIdentifier(company_id=seed_defaults["C"], scheme=m.IdScheme.ISIN, value="DE0007654321"))
    rows = [r for r in api.get(f"{TP}/analysis").json()["companies"] if r["issuer_ref"] in (ref, "isin_DE0007654321")]
    assert [r["issuer_ref"] for r in rows] == ["isin_DE0007654321"]


def test_a_company_with_saved_inputs_keeps_its_framework_and_stored_fields_after_gaining_an_isin(api, seed_defaults, pg):  # AC-20d
    from arp.domains.transition import framework_companies
    from arp.domains.transition.argus_values import transition_field_ids as fields
    from arp.domains.transition.frameworks import default_scoring
    ref = str(seed_defaults["C"])
    assert api.as_(ANALYST).put(f"{TP}/companies/{ref}/inputs", json={"indicators": {"tc_new_unabated_coal": True}, "coverage_pct": 40}).status_code == 200
    framework = {"project_id": "climate_transition", "framework_id": "not_climate", "scoring": default_scoring()}
    assert list(framework_companies._members(framework, fields())) == [ref]
    with transaction(pg) as s:
        s.add(m.CompanyIdentifier(company_id=seed_defaults["C"], scheme=m.IdScheme.ISIN, value="DE0007654321"))
    assert list(framework_companies._members(framework, fields())) == ["isin_DE0007654321"]
    stored = stored_inputs("climate_transition")  # saved under the id, read under the ISIN key
    assert next(stored[k] for k in refs_of("isin_DE0007654321") if k in stored)["coverage_pct"] == 40


def test_inputs_saved_under_the_id_and_the_isin_merge_the_same_way_every_time(api, seed_defaults, pg):  # AC-20e
    ref = str(seed_defaults["C"])
    with transaction(pg) as s:
        s.add(m.CompanyIdentifier(company_id=seed_defaults["C"], scheme=m.IdScheme.ISIN, value="DE0007654321"))
    for key, pct in ((ref, 10), ("isin_DE0007654321", 20)):
        assert api.as_(ANALYST).put(f"{TP}/companies/{key}/inputs", json={"coverage_pct": pct}).status_code == 200
    from arp.domains.transition.argus_values import project_companies
    assert {project_companies("climate_transition", [])["isin_DE0007654321"]["coverage_pct"] for _ in range(5)} == {20}


# --- E04 ------------------------------------------------------------------------------------------------
def test_list_items_pick_the_lowest_basis_every_time(api, two_companies):  # AC-21, AC-21b, AC-21c
    pg, rs = two_companies
    put(pg, rs, "A", "f_num", 100, basis="action:P2:1:1", page=1)
    put(pg, rs, "A", "f_num", 5, basis="action:P2:2:1", page=2)
    assert {preview(api, one("f_num", BANDS))["Co A"]["indicators"]["f_num"]["value"] for _ in range(5)} == {100}
    put(pg, rs, "B", "f_num", 7, page=3)
    put(pg, rs, "B", "f_num", 9, basis="region:UK", page=4)
    assert preview(api, one("f_num", BANDS))["Co B"]["indicators"]["f_num"]["value"] == 7


@pytest.mark.parametrize("older, missing", [(date(2023, 12, 31), False), (date(2019, 12, 31), True), (date(2022, 12, 31), True)])
def test_a_fact_two_years_behind_is_stale(api, two_companies, older, missing):  # AC-22, AC-23, AC-23b
    pg, rs = two_companies
    put(pg, rs, "A", "f_num", 10, period=date(2024, 12, 31))
    put(pg, rs, "A", "f_none", 3, period=older, page=2)
    row = preview(api, two(("f_num", RANK), ("f_none", RANK)))["Co A"]
    assert (row["indicators"]["f_num"]["missing"], row["indicators"]["f_none"]["missing"]) == (False, missing)


def test_targets_and_undated_facts_are_never_stale(api, two_companies):  # AC-24
    pg, rs = two_companies
    put(pg, rs, "A", "f_num", 10, period=date(2024, 12, 31))
    put(pg, rs, "A", "f_none", 3, period=date(2030, 12, 31), page=2)
    put(pg, rs, "A", "f_pct", 40, page=3)
    row = preview(api, {"pillars": two(("f_num", RANK), ("f_none", RANK), ("f_pct", RANK))["pillars"]})["Co A"]
    assert [row["indicators"][f]["missing"] for f in ("f_num", "f_none", "f_pct")] == [False, False, False]


def test_picking_is_deterministic_for_equal_facts(pg, run_store, two_companies):
    put(pg, run_store, "A", "f_num", 7, page=1)
    put(pg, run_store, "A", "f_num", 9, page=2)  # the second fact replaces the first (one current fact per slot)
    assert [c["indicators"]["f_num"] for c in argus_companies(["f_num"]).values()] == [9.0]


# --- E06 ------------------------------------------------------------------------------------------------
def _proposed(api, facts, letter="CCC"):
    facts("X", "f_a", True)
    rid = _rating(api)
    ref = _row(api, rid)["issuer_ref"]
    res = api.as_(ANALYST).post(f"/api/ratings/{rid}/versions/1/overrides", json={"issuer_ref": ref, "letter": letter, "reason": "x"})
    assert res.status_code == 201
    return rid, ref


def test_approve_refuses_a_letter_that_changed(api, facts):  # AC-26
    rid, ref = _proposed(api, facts)
    api.as_(ANALYST).post(f"/api/ratings/{rid}/versions/1/overrides", json={"issuer_ref": ref, "letter": "AAA", "reason": "y"})
    res = api.as_(APPROVER).post(f"/api/ratings/{rid}/versions/1/overrides/{ref}/approve", json={"letter": "CCC"})
    assert res.status_code == 409
    assert _row(api, rid)["override"]["status"] == "proposed"


def test_approve_with_the_shown_letter_or_without_a_body(api, facts):  # AC-27, AC-27b
    rid, ref = _proposed(api, facts)
    res = api.as_(APPROVER).post(f"/api/ratings/{rid}/versions/1/overrides/{ref}/approve", json={"letter": "CCC"})
    assert (res.status_code, res.json()["status"]) == (200, "approved")
    rid2, ref2 = _proposed(api, facts)
    assert api.as_(APPROVER).post(f"/api/ratings/{rid2}/versions/1/overrides/{ref2}/approve").status_code == 200


# --- E07 ------------------------------------------------------------------------------------------------
def _both(f1, f2):
    barrier, out = threading.Barrier(2), {}

    def run(name, fn):
        barrier.wait()
        try:
            out[name] = fn()
        except Exception as exc:  # noqa: BLE001 - the test inspects which call failed
            out[name] = exc

    threads = [threading.Thread(target=run, args=a) for a in (("one", f1), ("two", f2))]
    [t.start() for t in threads]
    [t.join() for t in threads]
    return out


def test_edit_and_ratify_never_cross(api, facts):  # AC-28
    facts("X", "f_a", True)
    edited = base.body(one("f_b", YES_NO))
    for _ in range(4):
        rid = _rating(api)
        out = _both(lambda r=rid: ratings.update_version(r, 1, edited, "a"), lambda r=rid: ratings.ratify(r, 1, "b"))
        [stored] = [v for v in scorecards.get_scorecard(ratings.RATINGS, rid)["versions"] if v["version"] == 1]
        assert stored["status"] == "ratified"
        assert not isinstance(out["two"], Exception), out
        # what ratify returned is what is stored: an edit either came before it or was refused (Conflict)
        assert stored["definition"] == out["two"]["definition"]
        if isinstance(out["one"], Exception):
            assert type(out["one"]).__name__ == "Conflict"


def test_two_new_versions_get_consecutive_numbers(api, facts):  # AC-29
    facts("X", "f_a", True)
    rid = _rating(api)
    out = _both(lambda: ratings.new_version(rid, None, "a"), lambda: ratings.new_version(rid, None, "b"))
    assert not any(isinstance(v, Exception) for v in out.values()), out
    assert [v["version"] for v in scorecards.get_scorecard(ratings.RATINGS, rid)["versions"]] == [1, 2, 3]


# --- E09 / E10 ------------------------------------------------------------------------------------------
def _cell(api, rating, **extra):
    url = f"{TP}/barriers/cells/PWR-T1/European%20Union"
    res = api.as_(ANALYST).put(url, json={"rating": rating, **extra})
    assert res.status_code == 200, res.text
    return url, res.json()


def test_a_rating_only_cell_proposal_keeps_ratified_evidence(api):  # AC-30
    url, _ = _cell(api, "L", evidence="E", confidence="high")
    assert api.as_(APPROVER).post(url + "/ratify").status_code == 200
    _, proposed = _cell(api, "M")
    assert (proposed["proposed"]["evidence"], proposed["proposed"]["confidence"]) == ("E", "high")


def test_a_rating_only_proposal_on_a_bundled_cell_keeps_bundled_evidence(api):  # AC-30b
    bundled = api.get(f"{TP}/barriers/matrix").json()["cells"]["PWR-T1"]["European Union"]
    _, proposed = _cell(api, "M")
    assert proposed["proposed"]["evidence"] == bundled["evidence"]


def test_walk_talk_share_is_of_the_answered_indicators(api, seed_defaults):  # AC-31, AC-31b, AC-32
    inds = api.get(f"{TP}/indicators").json()
    walk = [i["id"] for i in inds if i.get("classification") == "walk"]
    talk = [i["id"] for i in inds if i.get("classification") == "talk"]
    assert len(walk) >= 3 and len(talk) >= 3, (len(walk), len(talk))
    ref = "iss_wt"
    answers = {walk[0]: True, walk[1]: True, talk[0]: True, talk[1]: False, talk[2]: False}
    assert api.as_(ANALYST).put(f"{TP}/companies/{ref}/inputs", json={"company": "WT", "indicators": answers}).status_code == 200
    row = next(r for r in api.get(f"{TP}/analysis").json()["companies"] if r["issuer_ref"] == ref)
    assert (row["walk_talk"]["walk_pct"], row["walk_talk"]["talk_pct"]) == (100.0, 33.3)
    assert api.as_(ANALYST).put(f"{TP}/companies/{ref}/inputs", json={"company": "WT", "indicators": {}}).status_code == 200
    row = next(r for r in api.get(f"{TP}/analysis").json()["companies"] if r["issuer_ref"] == ref)
    assert row["walk_talk"]["walk_pct"] is None
