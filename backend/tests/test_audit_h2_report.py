"""Audit H2, slice 3 (spec audit-h2-numbers): `arp db audit-h2-report` lists suspect stored values and the rating changes,
and writes nothing to the database. AC-33, AC-34."""

from __future__ import annotations

import csv

from sqlalchemy import func, select
from typer.testing import CliRunner

from arp.cli import app
from arp.db import models as m
from arp.db.session import transaction
from arp.domains.transition import ratings
from tests import test_ratings_api_pg as base
from tests.test_audit_h2_ratings import RANK, company, one, put
from tests.test_audit_h2_ratings import two_companies as _two
from tests.transition_alignment_helpers import publish

api, facts = base.api, base.facts
two_facts = _two


def _read(path):
    with open(path, newline="", encoding="utf8") as f:
        return list(csv.DictReader(f))


def _counts(pg) -> tuple:
    with transaction(pg) as s:
        return tuple(s.scalar(select(func.count()).select_from(t)) for t in (m.CompanyFact, m.FieldObservation)) + (
            s.scalar(select(func.sum(m.CompanyFact.canonical_value))),)


def test_report_lists_suspect_values_and_changes_nothing(facts, pg, run_store, tmp_path):  # AC-33
    facts("A", "f_a", True)
    cid = company(pg, "A")
    publish(pg, run_store, [(cid, "f_num", None, 12500, "MTCO2e", "P2", 1)], canonical_value=1.25e10, canonical_unit="tCO2e",
            scale_applied=1e6)
    publish(pg, run_store, [(cid, "f_none", None, 1234500000.0, "USD million", "P2", 2)], canonical_value=1.2345e15,
            canonical_unit="USD", scale_applied=1e6, method="adjudicated")
    publish(pg, run_store, [(cid, "f_pct", None, 5, "%", "P2", 3)], canonical_value=5, method="extracted")
    before = _counts(pg)
    out = CliRunner().invoke(app, ["db", "audit-h2-report", "--out", str(tmp_path)])
    assert out.exit_code == 0, out.output
    rows = _read(tmp_path / "suspect_values.csv")
    assert [(r["kind"], r["company"], r["field_id"], r["unit"]) for r in rows] == [
        ("E02_ambiguous_unit", "Co A", "f_num", "MTCO2e"), ("A01_double_scale", "Co A", "f_none", "USD million")]
    assert float(rows[1]["canonical_value"]) == 1.2345e15
    assert _counts(pg) == before


def test_report_lists_the_rating_results_that_change(api, two_facts, facts, pg, tmp_path):  # AC-34
    pg_, rs = two_facts
    facts("Cc", "f_a", True)
    put(pg_, rs, "A", "f_num", 2.0, canonical=2e9)
    put(pg_, rs, "B", "f_num", 1500, canonical=1.5e9)
    put(pg_, rs, "Cc", "f_num", 1.0, canonical=1.0)  # same order either way: not listed
    rid = api.as_(base.ANALYST).post("/api/ratings", json={"name": "R", "definition": one("f_num", RANK)}).json()["scorecard_id"]
    ratings.ratify(rid, 1, "approver")
    out = CliRunner().invoke(app, ["db", "audit-h2-report", "--out", str(tmp_path)])
    assert out.exit_code == 0, out.output
    rows = _read(tmp_path / "rating_diff.csv")
    assert [(r["company"], r["old_letter"], r["new_letter"]) for r in rows] == [("Co A", "BBB", "AAA"), ("Co B", "AAA", "BBB")]
    assert "Co Cc" not in {r["company"] for r in rows}
