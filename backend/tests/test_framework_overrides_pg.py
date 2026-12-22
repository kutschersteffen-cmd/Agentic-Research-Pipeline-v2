"""One verdict engine, slice 3 (spec one-verdict-engine, AC-16 to AC-21b, AC-35): saved runs of a framework take
overrides (four eyes) and hand a cohort to a StewardIQ programme. X, Y, Z are issuers of the StewardIQ worklist."""

# ruff: noqa: F811 - the fixtures come from the ratings module and are used by name
from __future__ import annotations

import csv
import io

import pytest

from arp.config import get_settings
from arp.domains.transition.framework_assessments import CSV_HEADER
from arp.domains.transition.handoffs import live_grades
from arp.stewardship.programmes import ProgrammeLog
from tests.test_framework_metrics_pg import ANALYST, APPROVER, FW, call, fixture_f, make_live, metric, scoring
from tests.test_ratings_api_pg import api  # noqa: F401

APPROVER_TWO = APPROVER.model_copy(update={"user_id": "approver2", "name": "approver2"})
OLD_HEADER = ["issuer_ref", "company", "sector", "region", "credibility", "feasibility", "blocked_share_pct", "regulation", "technology",
              "demand", "economics", "final_score", "capped", "grade", "stewardiq_grade", "conclusion", "provisional"]


pytestmark = pytest.mark.usefixtures("sample_house_universe")


@pytest.fixture
def run(api, pg):
    """Run R: framework S (ambition = i1, i2) live, companies X (C), Y (A), Z (A), one saved run."""
    x, y, z = (r["issuer_id"] for r in api.get("/api/stewardship/worklist").json()["rows"][:3])
    fw = fixture_f(api, refs=(x, y, z))
    make_live(api, fw, scoring(metric("i1"), metric("i2")))
    made = call(api, ANALYST, "post", f"{FW}/{fw['framework_id']}/assessments")
    assert made.status_code == 201, made.text
    return {"fw": fw, "id": made.json()["assessment_id"], "X": x, "Y": y, "Z": z, "url": f"{FW}/{fw['framework_id']}/assessments/{made.json()['assessment_id']}"}


def company(api, run, ref: str, user=ANALYST) -> dict:
    return next(c for c in call(api, user, "get", run["url"]).json()["companies"] if c["issuer_ref"] == ref)


def propose(api, run, ref: str, grade: str = "B", user=ANALYST, **extra):
    return call(api, user, "post", run["url"] + "/overrides", {"issuer_ref": ref, "grade": grade, "rationale": "r", **extra})


def override_of(api, run, ref: str) -> dict:
    return company(api, run, ref)["overrides"][-1]


def test_a_proposal_changes_no_grade(api, run):  # AC-16
    res = propose(api, run, run["X"])
    assert res.status_code == 201 and res.json()["status"] == "proposed" and res.json()["issuer_ref"] == run["X"]
    x = company(api, run, run["X"])
    assert (x["grade"], x["computed_grade"], x["override_status"]) == ("C", "C", "proposed")


def test_a_ratified_override_sets_the_grade_everywhere(api, run):  # AC-17, AC-20
    propose(api, run, run["X"])
    oid = override_of(api, run, run["X"])["override_id"]
    ratified = call(api, APPROVER, "post", f"{run['url']}/overrides/{oid}/ratify")
    assert ratified.status_code == 200 and ratified.json()["status"] == "ratified"
    x = company(api, run, run["X"])
    assert (x["grade"], x["computed_grade"], x["stewardiq_grade"], x["override_status"]) == ("B", "C", "B", "ratified")
    table = list(csv.DictReader(io.StringIO(call(api, ANALYST, "get", run["url"] + "/export.csv").text)))
    row = next(r for r in table if r["issuer_ref"] == run["X"])
    assert (row["grade"], row["override_status"]) == ("B", "ratified")
    sent = call(api, ANALYST, "post", run["url"] + "/handoff", {"issuer_refs": None}).json()["sent"]
    assert sent[run["X"]] == "B" and live_grades()[run["X"]] == "B"


def test_the_proposer_cannot_ratify_even_as_an_approver(api, run):  # AC-18
    propose(api, run, run["X"], user=APPROVER)
    oid = override_of(api, run, run["X"])["override_id"]
    res = call(api, APPROVER, "post", f"{run['url']}/overrides/{oid}/ratify")
    assert (res.status_code, res.json()["detail"]) == (403, "four-eyes: the proposer cannot ratify their own override")
    assert call(api, ANALYST, "post", f"{run['url']}/overrides/{oid}/ratify").status_code == 403  # an analyst is no approver


def test_a_grade_off_the_scale_and_a_blank_rationale_are_refused(api, run):  # AC-19, AC-19b
    bad = propose(api, run, run["X"], grade="Z")
    assert (bad.status_code, bad.json()["detail"]) == (422, "Grade Z is not on this framework's scale.")
    assert call(api, ANALYST, "post", run["url"] + "/overrides", {"issuer_ref": run["X"], "grade": "B", "rationale": "  "}).status_code == 422
    assert company(api, run, run["X"])["overrides"] == []


def test_unknown_company_unknown_override_and_a_second_ratify(api, run):
    missing = propose(api, run, "nobody")
    assert (missing.status_code, missing.json()["detail"]) == (404, f"nobody is not in assessment {run['id']}.")
    assert call(api, APPROVER, "post", f"{run['url']}/overrides/ovr_none/ratify").status_code == 404
    propose(api, run, run["X"])
    oid = override_of(api, run, run["X"])["override_id"]
    assert call(api, APPROVER, "post", f"{run['url']}/overrides/{oid}/ratify").status_code == 200
    again = call(api, APPROVER_TWO, "post", f"{run['url']}/overrides/{oid}/ratify")
    assert (again.status_code, again.json()["detail"]) == (409, "This override is ratified.")


def test_a_new_proposal_supersedes_the_open_one(api, run):
    propose(api, run, run["X"], "B")
    propose(api, run, run["X"], "A")
    assert [o["status"] for o in company(api, run, run["X"])["overrides"]] == ["superseded", "proposed"]


def test_a_programme_push_adds_proposed_members_and_the_runs_asks(api, run):  # AC-21, AC-21b
    res = call(api, ANALYST, "post", run["url"] + "/programme", {"issuer_refs": [run["X"]], "programme_name": "Laggards"})
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["handoff_id"].startswith("hof_") and [m["issuer_id"] for m in body["members"]] == [run["X"]]
    assert body["issuer_ids"] == [run["X"]] and body["asks"][run["X"]] == [{"kind": "indicator", "indicator_id": "i2", "text": "Is i2?"}]
    memberships = ProgrammeLog(get_settings().postgres_dsn).memberships()[run["X"]]
    assert [(m["name"], m["status"]) for m in memberships] == [("Laggards", "proposed")]
    assert call(api, ANALYST, "post", run["url"] + "/programme", {"issuer_refs": [], "programme_name": "Laggards"}).status_code == 422


def test_without_an_override_the_csv_and_the_handoff_are_as_before(api, run):  # AC-35
    text = call(api, ANALYST, "get", run["url"] + "/export.csv").text
    lines = list(csv.reader(io.StringIO(text)))
    assert lines[0][:-1] == OLD_HEADER and lines[0] == CSV_HEADER
    assert {row[-1] for row in lines[1:]} == {""}
    assert call(api, ANALYST, "post", run["url"] + "/handoff", {"issuer_refs": None}).json()["sent"][run["X"]] == "C"
