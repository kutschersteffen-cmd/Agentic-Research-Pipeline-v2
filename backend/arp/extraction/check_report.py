"""The check report of a trial run (spec schema-workbench, slice 4): per field, in how many of the run's companies
the field was found, cited with a page, broke a rule or is uncertain. No model call; it only counts result rows."""

from __future__ import annotations

from arp.core.review_state import same_value
from arp.schemas.datapoints import FieldDefinition

COUNTS = ("found", "cited", "rule_broken", "uncertain")
MIN_FOUND = 5  # warn below this many companies; a threshold only warns, it never blocks a release
CITED_SHARE = (4, 5)  # warn when fewer than 4/5 of the found values are cited with a page
_SAYS_NOTHING = {"unreleased_version", "first_audit_pending"}  # a trial of a new version routes every row to review with these


def _found(row: dict) -> bool:
    return row.get("value_state") in ("found", "zero")


def _cited(row: dict) -> bool:
    return _found(row) and any(c.get("grounded") and (c.get("page") or c.get("sheet")) for c in row.get("citations", []))


def _broken(row: dict) -> bool:
    return any(c.get("outcome") == "fail" for c in row.get("checks", []))


def _uncertain(row: dict) -> bool:
    return row.get("route") == "review" and any(r not in _SAYS_NOTHING for r in row.get("route_reasons", []))


_TESTS = {"found": _found, "cited": _cited, "rule_broken": _broken, "uncertain": _uncertain}


def _warnings(sample: int, found: int, cited: int) -> list[str]:
    out = []
    if found < MIN_FOUND:
        out.append(f"Found in {found} of {sample} companies (fewer than {MIN_FOUND}).")
    if found and cited * CITED_SHARE[1] < found * CITED_SHARE[0]:
        out.append(f"Only {cited} of {found} found values are cited with a page.")
    return out


def check_report(rows: list[dict], fields: list[FieldDefinition]) -> list[dict]:
    """One entry per field in schema order. `rows` are a run's stored results, one record per company, each with
    its `fields`; every count is of companies, a company counted once however many rows it has for the field."""
    per_field: dict[str, dict[str, set[str]]] = {f.field_id: {"sample": set(), **{k: set() for k in COUNTS}} for f in fields}
    for record in rows:
        for row in record.get("fields", []):
            seen = per_field.get(row.get("field_id"))
            if seen is None:
                continue
            seen["sample"].add(record["company_id"])
            for name, test in _TESTS.items():
                if test(row):
                    seen[name].add(record["company_id"])
    report = []
    for f in fields:
        n = {k: len(v) for k, v in per_field[f.field_id].items()}
        report.append({"field_id": f.field_id, "name": f.name, **n, "warnings": _warnings(n["sample"], n["found"], n["cited"])})
    return report


def totals(report: list[dict]) -> dict[str, int]:
    return {k: sum(f[k] for f in report) for k in COUNTS}


def with_baseline(report: list[dict], baseline: list[dict] | None) -> list[dict]:
    """Each field with the baseline run's `sample` and four counts for the same field; null without a baseline run or
    for a field the baseline version does not have."""
    by_id = {f["field_id"]: f for f in baseline or []}
    return [{**f, "baseline": {k: by_id[f["field_id"]][k] for k in ("sample", *COUNTS)} if f["field_id"] in by_id else None}
            for f in report]


def _first_value(rows: list[dict], case: dict) -> tuple[bool, object]:
    """(found a row, its value) for the case's company and field, and its period when the case names one."""
    for r in rows:
        if r["company_id"] == case["company_id"] and r["field_id"] == case["field_id"] and case.get("period_end") in (None, r.get("period_end")):
            return True, r.get("value")
    return False, None


def _matches(case: dict, rows: list[dict]) -> tuple[bool, object]:
    seen, value = _first_value(rows, case)
    return seen and same_value(case["expected"], value), value if seen else None


def compare_reference(cases: list[dict], companies: list[str], version_rows: list[dict], baseline_rows: list[dict] | None) -> dict:
    """Reference cases of the trial's companies against what the version, and its baseline when there is one, extracted.
    Rows are flat `{company_id, field_id, period_end, value}`, company ids being registry ids; a case is
    `{company_id, field_id, period_end, expected}`. A case is a difference when the version misses it or, with a baseline,
    when the baseline does."""
    chosen = [{**c, "expected": c["value"]} for c in cases if c["company_id"] in companies]
    matched_v = matched_b = 0
    differences = []
    for c in chosen:
        ok_v, v = _matches(c, version_rows)
        ok_b, b = _matches(c, baseline_rows) if baseline_rows is not None else (True, None)
        matched_v += ok_v
        matched_b += ok_b and baseline_rows is not None
        if not (ok_v and ok_b):
            differences.append({"company_id": c["company_id"], "field_id": c["field_id"], "expected": c["expected"],
                                "version_value": v, "baseline_value": b})
    return {"cases": len(chosen), "matched_version": matched_v, "matched_baseline": None if baseline_rows is None else matched_b,
            "differences": differences}


def flat_rows(records: list[dict], registry_ids: dict[str, str]) -> list[dict]:
    """A run's result records as flat rows keyed by registry company id (`registry_ids`: run company key -> id)."""
    return [{"company_id": registry_ids.get(rec["company_id"], rec["company_id"]), "field_id": f["field_id"],
             "period_end": f.get("period_end"), "value": f.get("value")}
            for rec in records for f in rec.get("fields", [])]
