"""`RunStore.read_check_rows`: the result rows reduced for the check readers, built in SQL and kept per process."""

from __future__ import annotations

import pytest

from arp.schemas.common import RunManifest
from arp.storage.run_store import RunStore


def _row(**o):
    return {
        "issuer_key": "I", "name": "Acme", "company_id": "C", "page_text": "x" * 100,
        "fields": [
            {
                "field_id": "rev", "period_end": "2024", "basis": "region:EU", "value": 1,
                "checks": [
                    {"check_id": "sum", "outcome": "fail", "severity": "block", "detail": "off by 3", "layer": 2},
                    {"check_id": "range", "outcome": "pass", "severity": "warn", "detail": ""},
                ],
                "provenance": {"field_version": 3, "extractor_model": "m1", "prompt": "long"},
                "citations": [{"doc_type": "annual_report", "text": "t"}, {"doc_type": "other"}],
            },
            {"field_id": "ebit", "checks": None, "provenance": None, "citations": []},
        ],
        **o,
    }


@pytest.fixture
def rs(tmp_path, pg):
    return RunStore(pg, tmp_path / "runs")


@pytest.fixture
def r1(rs, request):
    """A run of its own per test: the database is shared between tests."""
    run_id = f"r-{request.node.name}"
    rs.save_manifest(RunManifest(run_id=run_id, run_type="extraction"))
    return run_id


def test_a_row_is_reduced_to_what_the_check_readers_use(rs, r1):
    rs.append_result(r1, _row())

    [row] = rs.read_check_rows(r1)

    assert row["issuer_key"] == "I" and row["name"] == "Acme" and row["company_id"] == "C" and "page_text" not in row
    rev, ebit = row["fields"]
    assert (rev["field_id"], rev["period_end"], rev["basis"]) == ("rev", "2024", "region:EU") and "value" not in rev
    assert [c["check_id"] for c in rev["checks"]] == ["sum"]  # failed checks only, as stored
    assert rev["checks"][0]["severity"] == "block" and rev["checks"][0]["detail"] == "off by 3"
    assert rev["provenance"] == {"field_version": 3, "extractor_model": "m1"}
    assert rev["citations"] == [{"doc_type": "annual_report"}]  # the first citation only
    assert ebit["checks"] == [] and ebit["citations"] == [] and ebit["period_end"] is None


def test_a_row_without_issuer_key_or_fields_keeps_the_old_defaults(rs, r1):
    rs.append_result(r1, {"company_id": "C"})

    [row] = rs.read_check_rows(r1)

    assert row["issuer_key"] == "" and row["fields"] == []


def test_the_kept_copy_follows_new_rows_and_never_leaks_between_runs(rs, r1):
    r2 = r1 + "-other"
    rs.save_manifest(RunManifest(run_id=r2, run_type="extraction"))
    rs.append_result(r1, _row())
    assert len(rs.read_check_rows(r1)) == 1
    assert rs.read_check_rows(r1) is rs.read_check_rows(r1)  # unchanged: the same kept list

    rs.append_result(r1, _row(issuer_key="J"))

    assert [r["issuer_key"] for r in rs.read_check_rows(r1)] == ["I", "J"]
    assert rs.read_check_rows(r2) == []
