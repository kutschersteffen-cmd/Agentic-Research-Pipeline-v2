"""The check report of a trial run (spec schema-workbench, slice 4): per field, in how many of the run's companies
the field was found, cited with a page, broke a rule or is uncertain. No model call; it only counts result rows."""

from __future__ import annotations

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
