"""Spec engagement-desk, slice 7: every engagement has a case study, and every change of it is a version that stays."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from arp.schemas.engagement import CorrespondenceEntry, CorrespondenceType
from arp.storage.postgres_engagement_store import PostgresEngagementStore
from tests.case_study_helpers import inputs_x, issue_x
from tests.test_case_studies import content_of
from tests.test_desk_engagements import GOAL, TODAY, UNTIL, call, one  # noqa: F401
from tests.test_engagement_list import ANALYST, VIEWER, desk, x, y  # noqa: F401
from tests.test_stewardiq_war_room import _sql, client, db, needs_pg  # noqa: F401

CONTACT = {"kind": "call", "date": TODAY.isoformat(), "title": "Call with IR", "summary": "They plan a target. More follows."}


@pytest.fixture
def study(client, x, one):  # noqa: F811
    """Calls on the case study of the started engagement; `log` stores a contact."""

    class Study:
        id = one.id

        def __call__(self, path: str, method: str = "GET", status: int = 200, user=ANALYST, **body):
            r = client.request(method, f"/api/engagement/desk/case-studies/{one.id}{path}", headers=user, **({"json": body} if body else {}))
            assert r.status_code == status, r.text
            return r.json()

        def causes(self) -> list[tuple[int, str]]:
            return [(v["version"], v["cause"]) for v in self("/versions")]

        def log(self, **more) -> None:
            r = client.post(f"/api/engagement/companies/{x}/contacts", headers=ANALYST, json={"engagement_id": one.id, **CONTACT, **more})
            assert r.status_code == 201, r.text

        def page(self, status: int = 200, **body) -> dict:
            url = f"/api/stewardship/case-studies/{one()['company_id']}/{one.id}"
            r = client.put(url, headers=ANALYST, json=body) if body else client.get(url, headers=VIEWER)
            assert r.status_code == status, r.text
            return r.json()

    return Study()


@needs_pg
def test_a_contact_adds_a_version_and_the_older_one_stays(study):  # AC-104, 105, 129
    assert study.causes() == [(1, "Goal set")]
    first = study("/versions/1")
    assert GOAL in first["named"]["goal"] and first["at"][:10] == TODAY.isoformat()
    study.log()
    assert study.causes() == [(1, "Goal set"), (2, "Call with IR")]
    assert study("/versions/1") == first
    calls = [e for e in study("/versions/2")["named"]["timeline"] if e["text"] == "Call"]
    assert [(e["date"], e["detail"]) for e in calls] == [(TODAY.isoformat(), "They plan a target.")]


@needs_pg
def test_a_contact_makes_its_version_without_a_read(db, study):  # noqa: F811
    study.log(title="Talk")
    stored = _sql(db, "SELECT payload FROM app_documents WHERE namespace = 'engagement_case_versions'")
    assert [v["cause"] for v in stored["versions"]] == ["Goal set", "Talk"]


@needs_pg
def test_every_change_on_the_desk_that_shows_adds_one(study, one):  # noqa: F811
    one("PUT", "/goal", goal="A better goal", until=UNTIL, reason="Agreed")
    study.log(promise={"text": "Publish it"})
    promise = one()["promises"][0]["commitment_id"]
    one("POST", f"/promises/{promise}/check", kept="yes", evidence="Report")
    one("POST", "/close", result="reached", what_changed="It is published.", evidence="Report", our_part="not_known")
    one("POST", "/reopen", reason="More to do")
    one("POST", "/hand-over", lead="Another")  # nothing of it stands in the case study
    assert [cause for _, cause in study.causes()] == [
        "Goal set", "Goal changed", "Call with IR", "Promise kept", "Closed: Reached", "Opened again"]


@needs_pg
def test_a_change_past_the_desk_gets_its_version_at_the_next_read(db, client, study, one):  # noqa: F811
    entry = CorrespondenceEntry(date=datetime.now(UTC).isoformat(), type=CorrespondenceType.LETTER, summary="Sent.", logged_by="a")
    PostgresEngagementStore(db).add_correspondence(one()["company_id"], study.id, entry)
    [row] = client.get("/api/stewardship/case-studies", headers=VIEWER).json()
    assert (row["version"], row["updated"], row["naming"]) == (2, TODAY.isoformat(), "anonymous")
    stored = _sql(db, "SELECT payload FROM app_documents WHERE namespace = 'engagement_case_versions'")
    assert len(stored["versions"]) == 1  # the list itself stores nothing
    study.page()
    assert study.causes() == [(1, "Goal set"), (2, "Letter")]
    assert client.get("/api/stewardship/case-studies", headers=VIEWER).json()[0]["version"] == 2


@needs_pg
def test_an_engagement_without_versions_starts_with_number_one(db, client, study):  # noqa: F811
    _sql(db, "DELETE FROM app_documents WHERE namespace = 'engagement_case_versions'")
    assert client.get("/api/stewardship/case-studies", headers=VIEWER).json()[0]["version"] == 1
    assert study.causes() == [(1, "Goal set")]


@needs_pg
def test_own_sentences_stay_and_the_page_asks_when_the_record_changed(study, one):  # noqa: F811  # AC-106
    study.page(version=0, texts={"reason": "Emissions had no target.", "goal": "A target that counts."})
    study.log()
    page = study.page()
    assert page["named"]["content"]["reason"] == "Emissions had no target."
    assert "Call" in [e["text"] for e in page["named"]["content"]["timeline"]]
    assert page["outdated"] == {}
    one("PUT", "/goal", goal="A better goal", until=UNTIL, reason="Agreed")
    assert study.page()["outdated"] == {"goal": TODAY.isoformat()}
    kept = study.page(version=1, texts={"goal": "A target that counts."})
    assert kept["outdated"] == {} and kept["named"]["content"]["goal"] == "A target that counts."
    assert [cause for _, cause in study.causes()] == ["Goal set", "Text changed", "Call with IR"]  # the shown goal never changed


@needs_pg
def test_the_answer_about_the_name_is_stored(study):  # AC-154
    assert study.page()["naming"] == "anonymous"
    study("/naming", "PUT", naming="named")
    assert study.page()["naming"] == "named"
    study("/naming", "PUT", 422, naming="maybe")
    study("/naming", "PUT", 403, user=VIEWER, naming="anonymous")


@needs_pg
def test_unknown_engagements_and_versions(client, study):  # noqa: F811
    study("/versions/2", status=404)
    unknown = "/api/engagement/desk/case-studies/nope"
    assert client.get(f"{unknown}/versions", headers=VIEWER).status_code == 404
    assert client.put(f"{unknown}/naming", headers=ANALYST, json={"naming": "named"}).status_code == 404


@pytest.mark.parametrize(("summary", "named", "anonymous"), [
    ("Met Erika Muster. She agreed.", "Met Chair.", "Met Chair."),
    ("Met Dr. No about it. Fine.", "Met Dr. No about it.", "Met Dr. No about it."),
    ("Ms Muster agreed. Fine.", "", ""),  # a name that cannot be replaced: the sentence is left out
    ("Alpha Steel AG agreed.\nFine.", "Alpha Steel AG agreed.", "the company agreed."),
    ("The Alpha plan is ready.", "The Alpha plan is ready.", ""),
])
def test_the_timeline_says_the_first_sentence_without_names(summary, named, anonymous):
    entry = CorrespondenceEntry(date="2025-04-10", type=CorrespondenceType.CALL, summary=summary)
    inp = inputs_x(issue_x(correspondence=[entry]))
    for is_anonymous, expected in ((False, named), (True, anonymous)):
        version = content_of(inp, anonymous=is_anonymous)
        [shown] = [e for e in version.content["timeline"] if e["text"] == "Call"]
        assert shown["detail"] == expected
        assert not [p for p in version.problems if p["part"].startswith("timeline")]


@needs_pg
def test_a_meeting_makes_one_version_on_each_of_its_engagements(db, study, one, client, x):  # noqa: F811
    questions = [{"question": "Who checks?", "theme_id": theme} for theme in (one()["theme_id"], "nature")]
    body = {"company_uuid": x, "date": TODAY.isoformat(), "summary": "We asked.", "questions": questions, "themes": [q["theme_id"] for q in questions]}
    r = client.post("/api/engagement/desk/meetings", headers=ANALYST, json=body)
    assert r.status_code == 201, r.text
    causes = {c["engagement_id"]: [v["cause"] for v in _sql(
        db, "SELECT payload FROM app_documents WHERE namespace = 'engagement_case_versions' AND doc_key = :i", i=c["engagement_id"])["versions"]]
        for c in r.json()["contacts"]}
    assert sorted(causes.values()) == [["Goal set", "Shareholder meeting"], ["Shareholder meeting"]]

    contact = next(c["contact_id"] for c in r.json()["contacts"] if c["engagement_id"] == one.id)
    r = client.post(f"/api/engagement/companies/{x}/contacts/{contact}/answers", headers=ANALYST, json={"answers": [{"index": 0, "answer": "The auditor"}]})
    assert r.status_code == 200, r.text
    assert study.causes()[2:] == [(3, "Answers added")]


@needs_pg
def test_what_comes_next_starts_with_our_next_step(study):  # noqa: F811
    study.log(next_step={"text": "Call them again", "due": UNTIL}, promise={"text": "Publish it"})
    page = study.page()["named"]
    assert page["content"]["next_step"] == f"Call them again (target date {UNTIL})\nPublish it"
    assert "next_step" not in [p["part"] for p in page["problems"]]


@needs_pg
def test_a_contact_is_stored_once_when_its_version_fails(study, monkeypatch):  # noqa: F811
    from arp.domains.stewardiq.case_studies.store import CaseStudies

    def fail(*_args):
        raise RuntimeError("no version")

    with monkeypatch.context() as broken:
        broken.setattr(CaseStudies, "_keep_version", fail)
        study.log()  # 201 all the same
    assert study.causes() == [(1, "Goal set"), (2, "Call with IR")]


@needs_pg
def test_a_first_version_is_named_after_what_was_stored_last(db, study, one):  # noqa: F811
    study.log()
    _sql(db, "DELETE FROM app_documents WHERE namespace = 'engagement_case_versions'")
    assert study.causes() == [(1, "Call with IR")]  # though a contact has a day and the goal has a time
