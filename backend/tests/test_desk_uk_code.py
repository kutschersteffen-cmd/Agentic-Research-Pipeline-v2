"""Spec uk-stewardship-report, slice 1: the report under the UK Stewardship Code as one document."""

from __future__ import annotations

import io
from datetime import timedelta

import pytest
from docx import Document

from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.postgres_models import VoteDecisionModel, VoteItemModel, VoteMeetingModel
from arp.db.session import transaction
from arp.domains.stewardiq.desk.reports import NAMESPACE
from tests.test_desk_engagements import TODAY, call, one  # noqa: F401
from tests.test_desk_reports import APPROVER, _approved, _name, _new, _step, _write
from tests.test_desk_today import _contact, api  # noqa: F401
from tests.test_engagement_list import ANALYST, Y0, desk, x, y  # noqa: F401
from tests.test_stewardiq_war_room import client, db, needs_pg  # noqa: F401

RECORD = {"glance", "ai_use", "principle_3", "principle_4"}
SIGNATURE = {"body": "The board", "approved_on": (TODAY - timedelta(days=1)).isoformat(), "name": "Kim Lee", "role": "Chief Executive"}


def _votes(dsn: str, meeting: str, *votes: tuple[str, bool, str], source: str = "vds") -> None:
    """One meeting of this year with `(vote, against management, proponent)` per item."""
    with transaction(dsn) as session:
        session.add(VoteMeetingModel(meeting_id=meeting, source=source, external_id=meeting, issuer_name="Company V", meeting_date=TODAY))
        session.flush()
        for n, (vote, against, proponent) in enumerate(votes):
            session.add(VoteItemModel(item_id=f"{meeting}-{n}", meeting_id=meeting, external_id=f"{meeting}-{n}", description="An item", proponent=proponent))
            session.flush()
            session.add(VoteDecisionModel(decision_id=f"{meeting}-{n}", item_id=f"{meeting}-{n}", vote=vote, against_management=against))


def _own_votes(dsn: str) -> None:
    _votes(dsn, "m1", ("for", False, "issuer"), ("against", True, "issuer"), ("for", True, "shareholder"))
    _votes(dsn, "m2", ("for", False, "issuer"), ("for", False, "issuer"), ("do_not_vote", False, "issuer"))


def _text(report: dict, key: str) -> str:
    return next(s["text"] for s in report["sections"] if s["key"] == key)


def _part(report: dict, key: str) -> dict:
    return next(p for p in report["code"]["parts"] if p["key"] == key)


def _last_year(api, **texts) -> dict:  # noqa: F811
    report = api("POST", "/reports", 201, json={"kind": "uk_code", "year": Y0 - 1})
    return _approved(api, _write(api, report, sections=[{"key": k, "text": t} for k, t in texts.items()]))


@needs_pg
def test_one_document_with_all_parts(db, api):  # noqa: F811  # AC-1, AC-2, AC-49
    report = _new(api)
    assert [s["key"] for s in report["code"]["sections"]] == ["intro", "a", "b", "c", "d", "e", "p1", "p2", "p3", "p4", "p5", "p6"]
    parts = [key for s in report["code"]["sections"] for key in s["parts"]]
    assert parts == [s["key"] for s in report["sections"]] == [p["key"] for p in report["code"]["parts"]]
    assert (len(parts), report["due"]) == (26, f"{Y0 + 1}-04-30")
    assert [p["section"] for p in report["open_points"]] == [key for key in parts if key not in RECORD]
    assert all(p["question"].endswith("?") for p in report["open_points"])
    assert api("GET", "/reports")[0]["open_points"] == 22
    assert _text(report, "glance") == f"No votes and no engagements are recorded for {Y0}."


@needs_pg
def test_the_votes_of_our_own_funds(db, api, one, x):  # noqa: F811  # AC-3 to AC-6, AC-49
    _votes(db, "filed", ("for", False, "issuer"), source="npx_urth_demo")
    report = _new(api)
    assert _text(report, "principle_4") == f"No votes are recorded for {Y0}."
    _own_votes(db)
    _contact(api, x, one.id)
    report = api("GET", f"/reports/{report['id']}")
    assert _text(report, "principle_4") == (
        f"In {Y0} we voted at 2 shareholder meetings on 5 items. We voted against management on 2 items (40.0%). We supported 1 of 1 shareholder proposals.")
    assert _text(report, "glance") == f"In {Y0} we voted on 5 items at 2 shareholder meetings and held 1 engagement with 1 company."
    assert _write(api, report, 422, eligible_items=4) == {"detail": "We voted on 5 items, so this cannot be less."}
    entered = _write(api, report, eligible_items=10)
    assert _text(entered, "eligible") == "We voted on 5 of the 10 items we could have voted on (50.0%)."
    assert "eligible" not in [p["section"] for p in entered["open_points"]] and api("GET", "/reports")[0]["open_points"] == 21
    tight = _write(api, entered, eligible_items=5)
    _votes(db, "later", ("for", False, "issuer"))
    assert "eligible" in [p["section"] for p in api("GET", f"/reports/{tight['id']}")["open_points"]]  # never more than 100%
    assert _text(_write(api, tight, eligible_items=None), "eligible") == ""


@needs_pg
def test_what_the_last_report_said_is_kept_or_shown_beside(db, api):  # noqa: F811  # AC-7 to AC-9
    old = _last_year(api, approach="Our approach.", initiatives="Our work.")
    report = _new(api)
    kept = _part(report, "approach")
    assert (_text(report, "approach"), kept["kept"], kept["last"]["source"]) == ("Our approach.", True, old["title"])
    assert (_text(report, "initiatives"), _part(report, "initiatives")["last"]["text"]) == ("", "Our work.")
    assert not next(s for s in report["sections"] if s["key"] == "approach")["from_record"]
    once = _write(api, report, rhythms=[{"key": "initiatives", "rhythm": "on_change"}])
    assert _text(once, "initiatives") == "Our work." and "initiatives" not in [p["section"] for p in once["open_points"]]
    again = _write(api, once, rhythms=[{"key": "initiatives", "rhythm": "yearly"}])
    assert _text(again, "initiatives") == "" and "initiatives" in [p["section"] for p in again["open_points"]]
    changed = _part(_write(api, again, sections=[{"key": "approach", "text": "Our new approach."}]), "approach")
    assert (changed["kept"], changed["same_pct"], [s["text"] for s in changed["segments"] if s["change"] == "added"]) == (False, 67, ["new"])
    assert "no section nope" in _write(api, again, 422, rhythms=[{"key": "nope", "rhythm": "yearly"}])["detail"]


@needs_pg
def test_what_follows_the_record_never_takes_last_years_figures(db, api):  # noqa: F811
    _own_votes(db)
    old = api("POST", "/reports", 201, json={"kind": "uk_code", "year": Y0 - 1})
    _approved(api, _write(api, old, eligible_items=70, sections=[{"key": "glance", "text": "We met Company X."}]))
    report = _new(api)
    assert (_text(report, "eligible"), _part(report, "eligible")["last"]["text"][:9]) == ("", "We voted ")
    refused = _write(api, report, 422, rhythms=[{"key": "eligible", "rhythm": "on_change"}])
    assert refused == {"detail": "Share of all possible votes follows the record, so it is written every year."}
    assert [p["key"] for p in report["code"]["parts"] if p["follows_record"]] == ["glance", "ai_use", "principle_3", "principle_4", "eligible"]


@needs_pg
def test_a_report_approved_before_arp_drafted_can_still_be_read(db, api):  # noqa: F811
    """What later slices add to `code` is not in the reports frozen before them."""
    report = _last_year(api, approach="Our approach.")
    repo = JsonDocumentRepo(db, NAMESPACE)
    stored = repo.get(report["id"])
    added = {"unchecked", "sources", "own_words_pct"}
    stored["frozen"]["code"]["parts"] = [{k: v for k, v in part.items() if k not in added} for part in stored["frozen"]["code"]["parts"]]
    for key in ("drafting", "draft_failed"):
        del stored["frozen"]["code"][key]
    for key in ("drafted", "found"):
        del stored["code"][key]
    del stored["job"]
    repo.put(report["id"], stored)
    assert api("GET", f"/reports/{report['id']}")["code"] == report["code"]
    assert _part(_new(api), "approach")["last"]["text"] == "Our approach."


@needs_pg
def test_a_kept_text_names_no_company_that_took_back_its_yes(db, api, one, x):  # noqa: F811
    _name(db, one.id, "named", released="named")
    _last_year(api, approach="We met Company X.")
    _name(db, one.id, "anonymous", released="anonymous")
    assert "A text names Company X, but its case study is shown without its name." in [p["question"] for p in _new(api)["open_points"]]


@needs_pg
def test_the_governing_body_signs_once(db, api, client):  # noqa: F811  # AC-10, AC-11, AC-14, AC-48, AC-50
    def sign(report, status=200, user=APPROVER, **more):
        return api("POST", f"/reports/{report['id']}/sign", status, user=user, json={"version": report["version"], **SIGNATURE, **more})

    draft = _write(api, _new(api), eligible_items=10, rhythms=[{"key": "initiatives", "rhythm": "on_change"}])
    assert sign(draft, 409)["detail"] == "Only an approved report is signed."
    assert sign(_approved(api, _new(api, "annual")), 422)["detail"] == "Only the UK Stewardship Code report is signed."
    report = _approved(api, draft)
    assert api("GET", "/reports")[0]["signed"] is False
    sign(report, 403, user=ANALYST)
    assert sign(report, 422, approved_on=(TODAY + timedelta(days=1)).isoformat())["detail"] == "The day of approval cannot be in the future."
    sign(report, 422, role="Analyst")
    signed = sign(report)
    assert signed["code"]["signature"] == SIGNATURE and signed["sections"] == report["sections"]
    assert sign(signed, 409)["detail"] == "This report is signed."
    data = client.get(f"/api/engagement/desk/reports/{signed['id']}/file?format=docx", headers=ANALYST).content
    lines = [(p.text, p.style.name) for p in Document(io.BytesIO(data)).paragraphs]
    assert [t for t, style in lines if style == "Heading 1"][:12] == [s["title"] for s in signed["code"]["sections"]]
    assert ("How we voted", "Heading 2") in lines and any(t.endswith("signed by Kim Lee, Chief Executive.") for t, _ in lines)
    copy = api("POST", f"/reports/{signed['id']}/new-version", 201)
    assert (copy["code"]["signature"], copy["code"]["eligible_items"], _part(copy, "initiatives")["rhythm"]) == (None, 10, "on_change")


@needs_pg
def test_the_other_kinds_have_no_parts(db, api):  # noqa: F811  # AC-12
    report = _new(api, "annual")
    assert (report["code"], report["due"], api("GET", "/reports")[0]["signed"]) == (None, None, None)
    assert _write(api, report, 422, eligible_items=5) == {"detail": "Only the UK Stewardship Code report has these fields."}


@needs_pg
@pytest.mark.parametrize("state", ["in_review", "approved"])
def test_a_report_from_before_the_parts_stays_as_it_was(db, api, state):  # noqa: F811  # AC-13
    report = _step(api, _write(api, _new(api), sections=[{"key": p["section"], "text": "We did."} for p in _new(api)["open_points"]]), "review")
    repo = JsonDocumentRepo(db, NAMESPACE)
    stored = repo.get(report["id"])
    six = {f"principle_{n}": f"Text {n}." for n in range(1, 7)}
    del stored["code"], stored["frozen"]["code"]
    repo.put(report["id"], {**stored, "year": Y0 - 1, "state": state, "approved_at": f"{Y0}-01-02T00:00:00Z", "texts": six, "frozen": {**stored["frozen"], "texts": six}})
    old = api("GET", f"/reports/{report['id']}")
    assert (old["code"], [s["text"] for s in old["sections"]]) == (None, list(six.values()))
    assert old["sections"][2]["title"] == "Principle 3: Engagement"
    if state == "approved":
        refused = api("POST", f"/reports/{report['id']}/sign", 422, user=APPROVER, json={"version": old["version"], **SIGNATURE})
        assert refused["detail"] == "This report was approved before reports were signed."
        assert _part(_new(api), "principle_1")["last"]["text"] == "Text 1."
    else:
        back = api("POST", f"/reports/{report['id']}/send-back", json={"reason": "Now in parts"})
        assert (_text(back, "principle_1"), len(back["sections"])) == ("Text 1.", 26)
