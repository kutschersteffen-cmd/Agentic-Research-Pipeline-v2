"""H12 B5-01: a run's results are paged and counted in SQL, a slim page leaves out what a list does not show, and the
run's totals come from one SQL count (no result row is read for them)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from arp.api.main import app
from arp.schemas.common import RunManifest

RUN = "ext_page"
BIG = "x" * 5000


def _field(fid: str, value, **extra) -> dict:
    return {
        "field_id": fid, "field_name": f"Field {fid}", "value": value, "value_state": "found" if value is not None else "not_found",
        "unit": "t", "confidence": 0.9, "grounded": True, "conflicting_sources": False,
        "checks": [{"name": "range", "ok": True, "detail": BIG}], "alternatives": [{"value": 1, "citations": []}],
        "citations": [{"doc_id": "d1", "page": 3, "quote": "q1", "grounded": False}, {"doc_id": "d2", "page": 7, "quote": "q2", "grounded": True}],
        **extra,
    }


def _seed(run_store, n: int = 5) -> None:
    run_store.save_manifest(RunManifest(run_id=RUN, run_type="extraction"))
    for i in range(n):
        # company 0 has no value for f2; company 1 is flagged for review; company 2 has f2 only as an absent value key
        f2 = _field("f2", None) if i == 0 else _field("f2", 10 + i)
        if i == 2:
            f2.pop("value")
        run_store.append_result(RUN, {
            "_key": f"c{i}", "company_id": f"c{i}", "name": f"Company {i}", "run_id": RUN, "needs_review": i == 1,
            "fields": [_field("f1", 100 + i), f2],
        })


def _get(path: str, **params):
    return TestClient(app).get(f"/api/extraction/runs/{RUN}/{path}", params=params)


def test_a_page_is_cut_in_sql_and_total_counts_every_row(run_store):
    _seed(run_store)
    body = _get("results", offset=1, limit=2).json()
    assert body["total"] == 5
    assert [r["company_id"] for r in body["results"]] == ["c1", "c2"]
    assert _get("results", offset=4, limit=10).json()["results"][0]["company_id"] == "c4"
    assert _get("results", offset=9).json()["results"] == []


def test_a_slim_page_says_why_a_value_is_missing(run_store):
    run_store.save_manifest(RunManifest(run_id=RUN, run_type="extraction"))
    missing = _field("f1", None) | {"value_state": "not_found", "not_found_reason": "some_excluded"}
    run_store.append_result(RUN, {"_key": "c", "company_id": "c", "name": "C", "run_id": RUN, "needs_review": True, "fields": [missing]})
    assert _get("results", slim=True).json()["results"][0]["fields"][0]["not_found_reason"] == "some_excluded"


def test_a_slim_page_keeps_the_currency_the_unit_leaves_out(run_store):
    run_store.save_manifest(RunManifest(run_id=RUN, run_type="extraction"))
    amount = _field("f1", 32494) | {"unit": "In millions", "canonical_unit": "USD", "scale_applied": 1e6, "fx_rate": None}
    run_store.append_result(RUN, {"_key": "c", "company_id": "c", "name": "C", "run_id": RUN, "needs_review": True, "fields": [amount]})
    slim = _get("results", slim=True).json()["results"][0]["fields"][0]
    assert (slim["unit"], slim["canonical_unit"], slim["scale_applied"], slim["fx_rate"]) == ("In millions", "USD", 1e6, None)


def test_a_slim_page_keeps_the_values_and_the_best_citation_only(run_store):
    _seed(run_store)
    full = _get("results").json()["results"][0]["fields"][0]
    assert "checks" in full and len(full["citations"]) == 2
    slim = _get("results", slim=True).json()["results"][0]["fields"][0]
    assert slim["value"] == 100 and slim["field_name"] == "Field f1" and slim["corrections"] == []
    assert "checks" not in slim and "alternatives" not in slim
    assert slim["citations"] == [{"doc_id": "d2", "page": 7, "grounded": True}]  # the grounded one, not the first, without its quote
    assert len(_get("results", slim=True).text) < len(_get("results").text) / 5


def test_a_slim_page_of_a_row_without_fields_is_the_row(run_store):
    run_store.save_manifest(RunManifest(run_id=RUN, run_type="extraction"))
    run_store.append_result(RUN, {"_key": "h", "company_id": "h", "name": "Held", "held_documents": [{"doc_id": "d"}]})
    assert _get("results", slim=True).json()["results"] == [{"_key": "h", "company_id": "h", "name": "Held", "held_documents": [{"doc_id": "d"}]}]


def test_filters_narrow_the_rows_and_the_total(run_store):
    _seed(run_store)
    review = _get("results", needs_review=True).json()
    assert (review["total"], [r["company_id"] for r in review["results"]]) == (1, ["c1"])
    missing = _get("results", missing=True).json()  # c0 holds a null value, c2 has no value key at all
    assert [r["company_id"] for r in missing["results"]] == ["c0", "c2"]
    some = _get("results", company_id=["c3", "c4", "zz"]).json()
    assert (some["total"], [r["company_id"] for r in some["results"]]) == (2, ["c3", "c4"])
    both = _get("results", company_id=["c0", "c1"], needs_review=True).json()
    assert [r["company_id"] for r in both["results"]] == ["c1"]


def test_the_summary_counts_the_companies_that_hold_a_value_per_field_in_first_seen_order(run_store):
    _seed(run_store)
    run_store.append_result(RUN, {"_key": "late", "company_id": "late", "name": "Late", "fields": [_field("f0", 1), _field("f1", None)]})
    assert _get("results/summary").json() == {
        "companies": 6,
        "fields": [
            {"field_id": "f1", "field_name": "Field f1", "found": 5},
            {"field_id": "f2", "field_name": "Field f2", "found": 3},  # c0 null, c2 absent
            {"field_id": "f0", "field_name": "Field f0", "found": 1},
        ],
        "field_names": {},  # the run kept no schema
    }


def test_the_summary_of_an_unknown_run_is_404_and_of_a_run_without_results_is_empty(run_store):
    assert _get("results/summary").status_code == 404
    run_store.save_manifest(RunManifest(run_id=RUN, run_type="extraction"))
    assert _get("results/summary").json() == {"companies": 0, "fields": [], "field_names": {}}


def test_the_other_run_types_page_in_sql_too(run_store):
    run_store.save_manifest(RunManifest(run_id="idn1", run_type="identity"))
    for i in range(3):
        run_store.append_result("idn1", {"_key": f"k{i}", "name": f"n{i}"})
    body = TestClient(app).get("/api/identity/runs/idn1/results", params={"offset": 1, "limit": 1}).json()
    assert body["total"] == 3 and [r["name"] for r in body["results"]] == ["n1"]


# --- the scans are kept per process and follow new rows (B5-01b) ---


def test_a_summary_and_a_filter_kept_while_rows_arrive_equal_a_fresh_read(run_store):
    from arp.db import runs

    _seed(run_store, 3)
    assert _get("results/summary").json()["companies"] == 3
    assert _get("results", missing=True).json()["total"] == 2
    # later rows: a new field f3, a flagged row, a row that lacks f1 altogether
    run_store.append_result(RUN, {"_key": "c3", "company_id": "c3", "name": "Company 3", "run_id": RUN, "needs_review": True,
                                  "fields": [_field("f1", 1), _field("f2", 2), _field("f3", 3)]})
    run_store.append_result(RUN, {"_key": "c4", "company_id": "c4", "name": "Company 4", "run_id": RUN, "needs_review": False,
                                  "fields": [_field("f2", 2), _field("f3", 3)]})
    kept = (_get("results/summary").json(), _get("results", missing=True).json(), _get("results", needs_review=True).json())

    runs.clear_check_rows_kept()  # a fresh read over the same rows

    assert kept == (_get("results/summary").json(), _get("results", missing=True).json(), _get("results", needs_review=True).json())
    assert [f["field_id"] for f in kept[0]["fields"]] == ["f1", "f2", "f3"]
    assert [f["found"] for f in kept[0]["fields"]] == [4, 3, 2]
    assert kept[0]["companies"] == 5


def test_not_found_matches_a_row_that_lacks_a_field_of_the_run_altogether(run_store):
    _seed(run_store, 2)
    run_store.append_result(RUN, {"_key": "c2", "company_id": "c2", "name": "Company 2", "run_id": RUN, "needs_review": False,
                                  "fields": [_field("f1", 1)]})  # no f2 at all

    body = _get("results", missing=True).json()

    assert [r["company_id"] for r in body["results"]] == ["c0", "c2"] and body["total"] == 2  # c0: f2 has no value; c2: no f2


def test_a_slim_page_shows_what_the_reviewers_decided(run_store):
    """S1-02: a corrected value shows with its new unit and a mark, a rejected one as no value, an approved one is marked."""
    from arp.schemas.review import results_field_key

    _seed(run_store, n=3)
    records = run_store.read_results(RUN)
    decisions = {0: ("correct", {"value": "1,100", "unit": "kt"}), 1: ("reject", None), 2: ("approve", None)}
    for i, (kind, corrected) in decisions.items():
        row = {"item_key": results_field_key(records[i], records[i]["fields"][0]), "decision": kind, "step": "first",
               "decided_at": "2026-12-21T20:00:00Z", "user_id": "a"}
        run_store.append_decision_row(RUN, row | ({"corrected_value": corrected} if corrected else {}))
    first = [r["fields"][0] for r in _get("results", slim=True).json()["results"]]
    assert [(f["value"], f["unit"], f["review_status"]) for f in first] == [("1,100", "kt", "correct"), (None, "t", "reject"), (102, "t", "approve")]
    assert "review_status" not in _get("results", slim=True).json()["results"][0]["fields"][1]  # undecided stays as extracted
    assert _get("results").json()["results"][0]["fields"][0]["value"] == 100  # a full page is the stored row


def test_bad_paging_is_a_422(run_store):
    _seed(run_store)
    for params in ({"offset": -1}, {"limit": -1}, {"limit": 10_001}, {"limit": 10**20}):
        assert _get("results", **params).status_code == 422, params
    assert _get("results", limit=10_000).status_code == 200


def test_a_rejected_conflict_shows_the_accepted_value_without_a_rejected_mark():
    """Review of #816: rejecting the new value of a conflict keeps the accepted one, so the page marks nothing as rejected."""
    from arp.extraction.run_outputs import page_field
    from arp.schemas.review import results_field_key

    record = {"company_id": "c", "issuer_key": "k", "run_id": RUN}
    f = {"field_id": "f", "value": 14, "period_end": "2025-12-31", "route": "review"}
    key = results_field_key(record, f)
    shown = page_field(record, f, {key: {"decision": "reject"}}, {key: {"kind": "conflict", "accepted": {"value": 12}}})
    assert (shown["value"], shown["review_status"]) == (12, "")
