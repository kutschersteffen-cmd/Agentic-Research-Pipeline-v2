"""One verdict engine, slice 2 (spec one-verdict-engine, AC-11 to AC-15): `arp db verdict-migrate` reports what the move
does to what is stored and, with --apply, creates drafts only."""

# ruff: noqa: F811 - the fixtures come from the ratings module and are used by name
from __future__ import annotations

import csv
from pathlib import Path

import pytest
from sqlalchemy import func, select, text
from typer.testing import CliRunner

from arp.cli import app
from arp.db.postgres_models import (
    AssessmentHandoffModel,
    AssessmentIssuerScoreModel,
    AssessmentSnapshotModel,
    ScorecardModel,
)
from arp.db.session import transaction
from arp.domains.transition.frameworks import default_scoring
from tests.test_framework_metrics_pg import ANALYST, APPROVER, FW, X, Y, Z, call, fixture_f, make_live
from tests.test_ratings_api_pg import YES_NO, api, facts  # noqa: F401

TABLES = (ScorecardModel, AssessmentSnapshotModel, AssessmentIssuerScoreModel, AssessmentHandoffModel)


COMPOUND = {"reads": "barrier", "field": "any_pillar", "comparator": "eq", "value": "blocks", "action": "cap", "amount": 55, "logic": "AND",
            "conditions": [{"reads": "barrier", "field": "any_pillar", "comparator": "eq", "value": "blocks"},
                           {"reads": "feasibility", "field": "feasibility", "comparator": "lt", "value": 50}]}


def counts(pg) -> list[int]:
    with transaction(pg) as s:
        return [s.scalar(select(func.count()).select_from(t)) for t in TABLES] + [s.scalar(text("SELECT count(*) FROM app_documents"))]


def rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def group(gid: str, *fields: str, normalisation: str = "pct_of_max", weight: float = 100) -> dict:
    return {"id": gid, "name": gid, "weight": weight, "normalisation": normalisation,
            "indicators": [{"id": f, "name": f, "weight": 1, "rule": YES_NO} for f in fields]}


def ratified_scorecard(api, project: str, *groups: dict) -> str:
    base = f"/api/transition-projects/{project}/scorecards"
    card = call(api, ANALYST, "post", base, {"name": "F1 card", "scorecard": {"groups": list(groups)}}).json()
    assert call(api, APPROVER, "post", f"{base}/{card['id']}/versions/1/ratify").status_code == 200
    return card["id"]


def migrate(out: Path, *args: str):
    return CliRunner().invoke(app, ["db", "verdict-migrate", "--out", str(out), *args])


@pytest.fixture
def live_fw(api):
    fw = fixture_f(api)
    make_live(api, fw, default_scoring())
    return fw


def test_a_dry_run_reports_and_writes_nothing(api, live_fw, pg, tmp_path):  # AC-11
    ratified_scorecard(api, live_fw["project_id"], group("ambition", "i1", "i2", weight=50), group("G1", "i1", weight=50))
    before = counts(pg)
    result = migrate(tmp_path)
    assert result.exit_code == 0, result.output
    diff = [r for r in rows(tmp_path / "diff.csv") if r["kind"] == "framework" and r["id"] == live_fw["framework_id"]]
    assert {r["issuer_ref"] for r in diff} == {X, Y, Z}
    assert all(r["old_score"] and (r["old_score"], r["old_grade"]) == (r["new_score"], r["new_grade"]) for r in diff)
    assert {"kind": "framework", "id": live_fw["framework_id"], "item": "G1", "reason": "matches no component"} in rows(tmp_path / "not_carried.csv")
    assert counts(pg) == before


def test_a_group_that_cannot_be_carried_leaves_the_new_result_empty(api, live_fw, tmp_path):  # AC-12
    ratified_scorecard(api, live_fw["project_id"], group("ambition", "i1", "i2", normalisation="peer_min_max"))
    assert migrate(tmp_path).exit_code == 0
    assert {"kind": "framework", "id": live_fw["framework_id"], "item": "ambition", "reason": "peer_min_max is not supported"} in rows(tmp_path / "not_carried.csv")
    diff = [r for r in rows(tmp_path / "diff.csv") if r["id"] == live_fw["framework_id"]]
    assert {r["issuer_ref"] for r in diff} == {X, Y, Z} and all((r["new_score"], r["new_grade"]) == ("", "") for r in diff)


def test_apply_creates_one_draft_and_a_second_run_none(api, live_fw, pg, tmp_path):  # AC-13
    ratified_scorecard(api, live_fw["project_id"], group("ambition", "i1", "i2", weight=50), group("G1", "i1", weight=50))
    live_before = call(api, ANALYST, "get", f"{FW}/{live_fw['framework_id']}?version=1").json()
    assert migrate(tmp_path, "--apply", "--author", "analyst1").exit_code == 0
    draft = call(api, ANALYST, "get", f"{FW}/{live_fw['framework_id']}?version=2").json()
    assert (draft["version"], draft["status"], draft["author"]) == (2, "draft", "analyst1")
    ambition = next(c for c in draft["scoring"]["components"] if c["id"] == "ambition")
    assert [(x["field_id"], x["weight"], x["missing_policy"], x["rule"]) for x in ambition["metrics"]] == [
        ("i1", 1, "score_0", YES_NO), ("i2", 1, "score_0", YES_NO)]
    assert call(api, ANALYST, "get", f"{FW}/{live_fw['framework_id']}?version=1").json() == live_before
    assert migrate(tmp_path, "--apply", "--author", "analyst1").exit_code == 0
    assert call(api, ANALYST, "get", f"{FW}/{live_fw['framework_id']}").json()["version"] == 2


def test_apply_without_an_author_exits_2_and_changes_nothing(api, live_fw, pg, tmp_path):  # AC-13b
    ratified_scorecard(api, live_fw["project_id"], group("ambition", "i1", "i2"))
    before = counts(pg)
    result = migrate(tmp_path / "out", "--apply")
    assert result.exit_code == 2
    assert counts(pg) == before and not (tmp_path / "out").exists()


def rating_body() -> dict:
    return {"name": "F1 rating", "definition": {"groups": [{"id": "G1", "weight": 100, "normalisation": "pct_of_max", "indicators": [
        {"id": "f_bool", "weight": 1, "rule": YES_NO, "missing_policy": "reweight"},
        {"id": "f_pct", "weight": 1, "missing_policy": "reweight", "rule": {"type": "scale", "bands": [
            {"op": ">=", "value": 50, "score": 3}, {"op": ">", "value": 0, "score": 1}]}}]}]}}


def test_a_format_1_rating_gets_a_format_2_draft_with_the_same_results(api, facts, tmp_path):  # AC-14
    facts("X", "f_pct", 50)
    facts("X", "f_bool", True)
    facts("Y", "f_pct", 31)
    facts("Y", "f_bool", False)
    rid = call(api, ANALYST, "post", "/api/ratings", rating_body()).json()["scorecard_id"]
    assert call(api, APPROVER, "post", f"/api/ratings/{rid}/versions/1/ratify").status_code == 200
    assert migrate(tmp_path).exit_code == 0
    diff = [r for r in rows(tmp_path / "diff.csv") if r["kind"] == "rating"]
    assert len(diff) == 2 and all(r["old_score"] and (r["old_score"], r["old_grade"]) == (r["new_score"], r["new_grade"]) for r in diff)
    assert len(call(api, ANALYST, "get", f"/api/ratings/{rid}").json()["versions"]) == 1
    assert migrate(tmp_path, "--apply", "--author", "analyst1").exit_code == 0
    stored = call(api, ANALYST, "get", f"/api/ratings/{rid}").json()["versions"]
    assert [v["status"] for v in stored] == ["ratified", "draft"] and "pillars" in stored[1]["definition"]
    old = {c["company"]: (c["score"], c["letter"]) for c in call(api, ANALYST, "get", f"/api/ratings/{rid}/versions/1/results").json()["companies"]}
    new = {c["company"]: (c["score"], c["letter"]) for c in call(api, ANALYST, "get", f"/api/ratings/{rid}/versions/2/results").json()["companies"]}
    assert new == old
    assert migrate(tmp_path, "--apply", "--author", "analyst1").exit_code == 0
    assert len(call(api, ANALYST, "get", f"/api/ratings/{rid}").json()["versions"]) == 2


def test_a_stored_assessment_is_exported_and_its_live_grade_listed(api, live_fw, tmp_path):  # AC-15
    project = live_fw["project_id"]
    card = ratified_scorecard(api, project, group("ambition", "i1", "i2"))
    run = call(api, ANALYST, "post", f"/api/transition-projects/{project}/assessments").json()
    aid = run["assessment_id"]
    assert len(run["companies"]) == 3
    sent = call(api, ANALYST, "post", f"/api/transition-projects/{project}/assessments/{aid}/handoff/stewardship-grades", {"issuer_ids": [X]})
    assert sent.status_code == 201
    assert migrate(tmp_path).exit_code == 0
    export = call(api, ANALYST, "get", f"/api/transition-projects/{project}/assessments/{aid}/export.csv").text
    assert (tmp_path / "assessments" / f"{aid}.csv").read_text(encoding="utf-8") == export
    live = next(r for r in rows(tmp_path / "live_grades.csv") if r["issuer_ref"] == X)
    assert live["source_id"] == card and live["grade"] in "ABCDEF" and live["grade"]


def test_an_open_version_and_an_unscored_setting_are_listed_and_skipped(api, live_fw, tmp_path):
    ratified_scorecard(api, live_fw["project_id"], group("ambition", "i1", "i2"))
    draft = call(api, ANALYST, "post", f"{FW}/{live_fw['framework_id']}/versions").json()
    assert call(api, ANALYST, "put", f"{FW}/{live_fw['framework_id']}/versions/{draft['version']}",
                {"scoring": {**draft["scoring"], "rules": [COMPOUND]}}).status_code == 200
    assert migrate(tmp_path, "--apply", "--author", "analyst1").exit_code == 0
    listed = rows(tmp_path / "not_carried.csv")
    assert {"kind": "framework", "id": live_fw["framework_id"], "item": "v2", "reason": "open version"} in listed
    assert any(r["reason"] == "setting not scored" and r["item"] == "v2 compound rule conditions" for r in listed)
    assert call(api, ANALYST, "get", f"{FW}/{live_fw['framework_id']}").json()["version"] == 2


def make_rating(api, facts, weight: float = 1) -> str:
    facts("X", "f_pct", 50)
    facts("X", "f_bool", True)
    body = rating_body()
    body["definition"]["groups"][0]["indicators"][0]["weight"] = weight
    rid = call(api, ANALYST, "post", "/api/ratings", body).json()["scorecard_id"]
    assert call(api, APPROVER, "post", f"/api/ratings/{rid}/versions/1/ratify").status_code == 200
    return rid


def test_a_rating_with_a_fractional_indicator_weight_is_listed_and_apply_finishes(api, facts, live_fw, tmp_path):
    rid = make_rating(api, facts, weight=0.5)
    assert migrate(tmp_path).exit_code == 0
    listed = [r for r in rows(tmp_path / "not_carried.csv") if r["id"] == rid]
    assert listed and listed[0]["reason"] == "weights not whole"
    assert migrate(tmp_path, "--apply", "--author", "analyst1").exit_code == 0
    assert len(call(api, ANALYST, "get", f"/api/ratings/{rid}").json()["versions"]) == 1


def test_a_rating_with_an_open_draft_gets_no_second_draft(api, facts, tmp_path):
    rid = make_rating(api, facts)
    assert call(api, ANALYST, "post", f"/api/ratings/{rid}/versions").status_code == 201
    assert migrate(tmp_path, "--apply", "--author", "analyst1").exit_code == 0
    assert [v["status"] for v in call(api, ANALYST, "get", f"/api/ratings/{rid}").json()["versions"]] == ["ratified", "draft"]
    assert any(r["id"] == rid and r["reason"] == "open version" for r in rows(tmp_path / "not_carried.csv"))


def test_apply_names_the_components_that_still_have_no_metrics(api, live_fw, tmp_path):
    ratified_scorecard(api, live_fw["project_id"], group("ambition", "i1", "i2"))
    result = migrate(tmp_path, "--apply", "--author", "analyst1")
    assert result.exit_code == 0
    assert f"Before {live_fw['framework_id']} can be submitted, remove these components or give them metrics" in result.output
    assert "Then set the weights" in result.output
