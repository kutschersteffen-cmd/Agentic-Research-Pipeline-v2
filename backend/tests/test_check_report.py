"""schema-workbench slice 4, pure part: `check_report` counts a trial run's result rows per field (AC-81 to AC-85, AC-87,
AC-108, AC-127, AC-130)."""

from __future__ import annotations

from arp.extraction.check_report import check_report, compare_reference, flat_rows, totals, with_baseline
from arp.schemas.datapoints import FieldDataType, FieldDefinition

F = FieldDefinition(field_id="f", name="F", description="d", data_type=FieldDataType.NUMBER, extraction_instructions="i")
F2 = F.model_copy(update={"field_id": "f2", "name": "F2"})
PAGE = [{"grounded": True, "page": 4}]


def _row(state="found", citations=PAGE, checks=(), route=None, reasons=(), field_id="f"):
    return {"field_id": field_id, "value_state": state, "citations": citations, "route": route,
            "route_reasons": list(reasons), "checks": [{"outcome": o} for o in checks]}


def _rec(company, *rows):
    return {"company_id": company, "fields": list(rows)}


def test_counts_found_cited_and_uncertain():  # AC-81
    rows = [_rec("c1", _row()),
            _rec("c2", _row(citations=[{"grounded": False, "page": 4}], route="review", reasons=["below_auto_accept_min"])),
            _rec("c3", _row("not_found", citations=[]))]
    (f,) = check_report(rows, [F])
    assert (f["sample"], f["found"], f["cited"], f["rule_broken"], f["uncertain"]) == (3, 2, 1, 0, 1)


def test_a_company_counts_once_however_many_rows():  # AC-82
    (f,) = check_report([_rec("c1", _row(checks=["fail"]), _row(checks=["fail"]))], [F])
    assert (f["sample"], f["found"], f["rule_broken"]) == (1, 1, 1)


def test_sheet_citation_counts_and_zero_is_found():
    (f,) = check_report([_rec("c1", _row("zero", citations=[{"grounded": True, "sheet": "S1"}]))], [F])
    assert (f["found"], f["cited"]) == (1, 1)


def test_warnings_for_few_finds_and_missing_pages():  # AC-83, AC-84, AC-85
    def run(found, cited, total=10):
        rows = [_rec(f"c{i}", _row(citations=PAGE if i < cited else [])) for i in range(found)]
        rows += [_rec(f"n{i}", _row("not_found", citations=[])) for i in range(total - found)]
        return check_report(rows, [F])[0]["warnings"]

    assert run(4, 4) == ["Found in 4 of 10 companies (fewer than 5)."]
    assert run(10, 7) == ["Only 7 of 10 found values are cited with a page."]
    assert run(0, 0) == ["Found in 0 of 10 companies (fewer than 5)."]
    assert run(10, 8) == []


def test_sample_is_per_field():  # AC-127
    f1, f2 = check_report([_rec("c1", _row()), _rec("c2", _row(), _row(field_id="f2"))], [F, F2])
    assert (f1["sample"], f2["sample"]) == (2, 1)


def test_review_routes_of_a_new_version_say_nothing_about_the_field():  # AC-108, AC-130
    for reasons in (["unreleased_version"], ["unreleased_version", "first_audit_pending"]):
        (f,) = check_report([_rec("c1", _row(route="review", reasons=reasons))], [F])
        assert f["uncertain"] == 0


def test_totals_and_baseline():
    report = check_report([_rec("c1", _row(), _row(field_id="f2"))], [F, F2])
    assert totals(report) == {"found": 2, "cited": 2, "rule_broken": 0, "uncertain": 0}
    base = check_report([_rec("c1", _row("not_found", citations=[]))], [F])
    fields = with_baseline(report, base)
    assert fields[0]["baseline"] == {"sample": 1, "found": 0, "cited": 0, "rule_broken": 0, "uncertain": 0}
    assert fields[1]["baseline"] is None  # the baseline version has no f2
    assert with_baseline(report, None)[0]["baseline"] is None


def _case(company, value, period_end=None):
    return {"company_id": company, "field_id": "f", "period_end": period_end, "value": value}


def _flat(company, value, period_end=None):
    return {"company_id": company, "field_id": "f", "period_end": period_end, "value": value}


def test_reference_cases_against_version_and_baseline():  # AC-94
    cases = [_case("e1", 41), _case("u1", 5), _case("u9", 3)]
    got = compare_reference(cases, ["e1", "u1"], [_flat("e1", 38)], [_flat("e1", 41.0)])
    assert (got["cases"], got["matched_version"], got["matched_baseline"]) == (2, 0, 1)
    assert got["differences"] == [
        {"company_id": "e1", "field_id": "f", "expected": 41, "version_value": 38, "baseline_value": 41.0},
        {"company_id": "u1", "field_id": "f", "expected": 5, "version_value": None, "baseline_value": None}]


def test_reference_cases_without_a_baseline():  # AC-95, AC-95b
    cases = [_case("e1", 41), _case("u1", 5)]
    got = compare_reference(cases, ["e1", "u1"], [_flat("e1", 38)], None)
    assert got["matched_baseline"] is None and [d["company_id"] for d in got["differences"]] == ["e1", "u1"]
    assert all(d["baseline_value"] is None for d in got["differences"])
    assert compare_reference([_case("e1", 41)], ["e1"], [_flat("e1", 41)], None)["differences"] == []


def test_a_baseline_that_differs_is_a_difference_too():  # AC-110
    got = compare_reference([_case("e1", 41)], ["e1"], [_flat("e1", 41)], [_flat("e1", 40)])
    assert (got["matched_version"], got["matched_baseline"], len(got["differences"])) == (1, 0, 1)


def test_a_case_with_a_period_only_matches_that_period():
    rows = [_flat("e1", 1, "2023-12-31"), _flat("e1", 2, "2024-12-31")]
    got = compare_reference([_case("e1", 2, "2024-12-31"), _case("e1", 1)], ["e1"], rows, None)
    assert got["matched_version"] == 2  # without a period, the first row of the field counts


def test_flat_rows_use_the_registry_id_of_the_run_company():
    rows = flat_rows([_rec("NUE", _row()), _rec("x", _row())], {"NUE": "uuid-1"})
    assert [r["company_id"] for r in rows] == ["uuid-1", "x"]
