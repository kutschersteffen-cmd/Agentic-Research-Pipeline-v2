"""Spec engagement-desk, slice 5: Today, Log contact, shareholder meetings and the search."""

from __future__ import annotations

import io
from datetime import timedelta

import pytest
from docx import Document
from pypdf import PdfWriter

from arp.domains.stewardiq.desk.meetings import split_questions
from arp.platform.llm.base import LLMUsage
from tests.test_desk_engagements import GOAL, TODAY, UNTIL, call, one  # noqa: F401
from tests.test_engagement_list import ANALYST, MONITOR, VIEWER, Y0, _add, desk, x, y  # noqa: F401
from tests.test_stewardiq_war_room import _sql, client, db, needs_pg  # noqa: F401

DESK = "/api/engagement/desk"
YESTERDAY = (TODAY - timedelta(days=1)).isoformat()


@pytest.fixture
def api(desk, client):  # noqa: F811
    """Calls below the desk as `monitor1` unless another user is named; gives the answer, checked for its status."""

    def run(method: str, path: str, status: int = 200, user=MONITOR, **kwargs):
        r = client.request(method, path if path.startswith("/api") else f"{DESK}{path}", headers=user, **kwargs)
        assert r.status_code == status, r.text
        return r.json()

    return run


def _contact(api, company: str, engagement_id: str, status=201, **more) -> dict:
    body = {"engagement_id": engagement_id, "kind": "call", "date": TODAY.isoformat(), "title": "Talk", "summary": "S", **more}
    return api("POST", f"/api/engagement/companies/{company}/contacts", status, json=body)


def _contacts(api, company: str) -> list[dict]:
    return api("GET", f"/api/stewardship/issuers/{company}/stewardship")["contacts"]


@needs_pg
def test_today_holds_what_is_due_and_only_of_open_engagements(db, api, call, one, x):  # noqa: F811  # AC-74, AC-155
    _contact(api, x, one.id, date=YESTERDAY, promise={"text": "Publish the plan", "due": YESTERDAY}, next_step={"text": "Ask again", "due": YESTERDAY})
    page = api("GET", "/today?scope=team")
    assert [(w["kind"], w["text"], w["action"], w["due"]) for w in page["waiting"]] == [
        ("next_step", "Ask again", "Log contact", YESTERDAY), ("promise", "Publish the plan", "Check", YESTERDAY)]
    assert [p["text"] for p in page["promises"]] == ["Publish the plan"] and page["next"] == []
    assert api("GET", "/today?scope=mine")["waiting"] == []  # S. Lead leads it
    api("GET", "/today?scope=everyone", 422)
    one("POST", "/close", result="not_reached", what_changed="Done", our_part="not_known")
    closed = api("GET", "/today?scope=team")
    assert (closed["waiting"], closed["promises"], closed["planned"]) == ([], [], [])


@needs_pg
def test_today_names_what_is_planned_in_the_next_seven_days(db, api, one, x):  # noqa: F811
    days = [(TODAY + timedelta(days=n)).isoformat() for n in (7, 8, 0)]
    _contact(api, x, one.id, next_step={"text": "Call", "due": days[0]})
    _sql(db, "UPDATE stw_engagements SET planned_meeting_date = :d", d=days[2])
    assert [(p["kind"], p["text"], p["due"]) for p in api("GET", "/today")["planned"]] == [("meeting", GOAL, days[2]), ("next_step", "Call", days[0])]
    _contact(api, x, one.id, next_step={"text": "Call", "due": days[1]})
    assert [p["kind"] for p in api("GET", "/today")["planned"]] == ["meeting"]


@needs_pg
def test_a_contact_ends_the_step_it_was_logged_for(db, api, one, x):  # noqa: F811
    _contact(api, x, one.id, next_step={"text": "Ask again", "due": TODAY.isoformat()})
    _contact(api, x, one.id)
    assert [w["text"] for w in api("GET", "/today")["waiting"]] == ["Ask again"]
    _contact(api, x, one.id, next_step_done=True)
    assert api("GET", "/today")["waiting"] == [] and one()["next_step"] is None


@needs_pg
def test_a_meeting_ends_the_steps_of_its_ticked_themes(db, api, desk, x):  # noqa: F811
    _add(desk, x, themes=["ai", "nature"], lead="L. Lead")
    first = api("POST", "/meetings", 201, json=_meeting(x, next_step={"text": "Ask again", "due": TODAY.isoformat()}))["contacts"]
    _contact(api, x, first[1]["engagement_id"], next_step={"text": "Read the plan", "due": TODAY.isoformat()})
    api("POST", "/meetings", 201, json=_meeting(x, next_step=None, steps_done=["nature"]))
    assert [w["text"] for w in api("GET", "/today")["waiting"]] == ["Ask again"]


@needs_pg
def test_no_reply_and_a_missing_check_wait_without_a_date(db, api, one, x):  # noqa: F811
    _contact(api, x, one.id, kind="letter", date=(TODAY - timedelta(days=61)).isoformat())
    one("POST", "/joint", investors=[{"name": "Fund A", "role": "supports"}], our_role="lead")
    assert [(w["action"], w["due"]) for w in api("GET", "/today")["waiting"]] == [("Decide", None), ("Record check", None)]


@needs_pg
def test_nothing_waits_then_the_next_of_the_list_and_the_first_steps_without_one(db, api, desk, x, y):  # noqa: F811  # AC-75, AC-76
    first = api("GET", "/today")
    assert (first["waiting"], first["next"]) == ([], [])
    assert first["setup"] == {"holdings": False, "guidelines": True, "first_contact": False}
    assert api("GET", "/today", user=ANALYST)["setup"]["holdings"] is None
    _add(desk, x)
    page = api("GET", "/today?scope=team")
    assert (page["waiting"], page["next"], page["setup"]) == ([], [{"company_uuid": x, "company": "Company X", "themes": ["transition"]}], None)
    started = api("POST", "/engagements", 201, json={"company_uuid": x, "purpose": "change", "goal": "G", "theme_id": "ai", "until": UNTIL, "lead": "L"})
    _contact(api, x, started["engagement_id"])
    assert api("GET", "/today")["next"] == []


@needs_pg
def test_search_finds_companies_people_and_every_text_of_a_contact(db, api, one, x):  # noqa: F811  # AC-85, AC-126
    _contact(api, x, one.id, notes="They named the Kiln budget.", with_whom="Dr. 100%_Sure")
    hit = api("GET", "/search?q=kiln budget")
    assert [(c["title"], c["company_uuid"], c["date"]) for c in hit["contacts"]] == [("Talk", x, TODAY.isoformat())] and hit["companies"] == []
    assert api("GET", "/search?q=company x")["companies"] == [{"company_uuid": x, "name": "Company X"}]
    assert api("GET", "/search", params={"q": "100%_s"})["people"] == [{"name": "Dr. 100%_Sure", "company_uuid": x, "company": "Company X"}]
    assert api("GET", "/search", params={"q": "%_"})["contacts"] == []
    for short in ("k", " k ", ""):
        api("GET", "/search", 422, params={"q": short})


class _Model:
    """Answers with what the test put in."""

    def __init__(self, **answer) -> None:
        self.answer = answer

    async def complete_structured(self, *, output_model, **_):
        return output_model.model_validate(self.answer), LLMUsage()


@pytest.fixture
def model(monkeypatch):
    def use(**answer):
        monkeypatch.setattr("arp.api.routers.engagement_desk_today.get_llm_client", lambda: _Model(**answer))

    return use


@needs_pg
def test_only_proposals_with_their_words_in_the_notes_are_kept(db, api, model, x):  # noqa: F811  # AC-78
    due = {"name": "promise_due", "value": "2027-03-25", "passage": "on 25 March"}
    model(fields=[
        {"name": "promise", "value": "Publish a target", "passage": "will publish a target"}, due,
        {"name": "summary", "value": "S", "passage": "will  publish\na target"},
        {"name": "next_step", "value": "Call", "passage": "call them in May"}, {"name": "next_step_due", "value": "2027-05-01", "passage": "on 25 March"}])
    body = {"company_uuid": x, "notes": "They will publish a target on 25 March."}
    assert [f["name"] for f in api("POST", "/notes/read", json=body)["fields"]] == ["promise", "promise_due", "summary"]
    model(fields=[{"name": "promise", "value": "Publish", "passage": "will publish a target"}, {**due, "value": "next spring"}])
    assert [f["name"] for f in api("POST", "/notes/read", json=body)["fields"]] == ["promise"]
    api("POST", "/notes/read", 403, user=VIEWER, json=body)
    assert api("GET", "/model") == {"ready": True}


@needs_pg
def test_without_a_model_the_notes_are_not_read(db, api, x, monkeypatch):  # noqa: F811
    from arp.core.errors import NotConfigured

    def none():
        raise NotConfigured("ARP_ANTHROPIC_API_KEY is not set")

    monkeypatch.setattr("arp.api.routers.engagement_desk_today.get_llm_client", none)
    assert api("GET", "/model") == {"ready": False}
    assert api("POST", "/notes/read", 503, json={"company_uuid": x, "notes": "N"}) == {"detail": "No model is set up."}


@needs_pg
def test_a_meeting_is_read_with_its_passages(db, api, model, x):  # noqa: F811
    model(
        summary={"text": "We asked.", "passage": "never said"}, themes=[{"theme_id": "ai", "passage": "an AI model"}, {"theme_id": "nature", "passage": "forests"}],
        question_themes=[{"index": 0, "theme_id": "ai"}, {"index": 5, "theme_id": "ai"}],
        answers=[{"index": 0, "answer": "Audit", "passage": "Audit does"}, {"index": 1, "answer": "X", "passage": "Who checks it?"}])
    read = api("POST", "/meetings/read", json={"company_uuid": x, "questions": ["Who checks it?", "Why?"], "statement": "You use an AI model.", "answers": "Audit does."})
    assert read["summary"] is None and [t["theme_id"] for t in read["themes"]] == ["ai"]
    assert [q["index"] for q in read["question_themes"]] == [0] and [a["index"] for a in read["answers"]] == [0]


@pytest.mark.parametrize(("text", "questions"), [
    ("1. A?\n2. B?\n3. C?", ["A?", "B?", "C?"]),
    ("1. A? 2. B?", ["A?", "B?"]),
    ("Our questions\n\n1) When will six\n   members be independent?\n2) Who?\n\nThank you. Why not v2.0 now?", ["When will six members be independent?", "Who?", "Why not v2.0 now?"]),
    ("- Costs?\n• Dates", ["Costs?", "Dates"]),
    ("Good morning. When? And who pays €1.5m?", ["When?", "And who pays €1.5m?"]),
    ("We have no question.", []),
    ("Will you set targets, e.g. for Scope 3 emissions?", ["Will you set targets, e.g. for Scope 3 emissions?"]),
    ("Dear Mr. Smith, will you set a target? why not?", ["Dear Mr. Smith, will you set a target?", "why not?"]),
    ("We thank you. Wie hoch ist der Anteil bis zum 31. Dezember 2027?", ["Wie hoch ist der Anteil bis zum 31. Dezember 2027?"]),
])
def test_questions_are_split_by_rule(text, questions):
    assert split_questions(text) == questions


@needs_pg
def test_the_text_of_a_file(db, api):  # noqa: F811  # AC-82
    word, scan = io.BytesIO(), io.BytesIO()
    document = Document()
    document.add_paragraph("Who checks it?", style="List Number")
    document.save(word)
    writer = PdfWriter()
    writer.add_blank_page(200, 200)
    writer.write(scan)

    def upload(name: str, data: bytes, status=200):
        return api("POST", "/meetings/text", status, files={"file": (name, data)})

    assert upload("q.txt", "Größe?".encode())["text"] == "Größe?"
    assert "Who checks it?" in upload("q.docx", word.getvalue())["text"]
    for name, data in (("scan.pdf", scan.getvalue()), ("broken.docx", b"no"), ("picture.png", b"no"), ("empty.txt", b"  ")):
        assert upload(name, data, 422) == {"detail": "This file has no readable text. Paste the text instead."}
    assert api("POST", "/meetings/questions", json={"text": "1. A?\n2. B?"}) == {"questions": ["A?", "B?"]}


def _meeting(company: str, **more) -> dict:
    questions = [{"question": "A?", "theme_id": "ai", "answer": "Yes"}, {"question": "B?", "theme_id": "ai"}, {"question": "C?", "theme_id": "nature"}]
    return {"company_uuid": company, "date": TODAY.isoformat(), "summary": "We asked.", "statement": "Ladies and gentlemen",
            "questions": questions, "themes": ["ai", "nature"], "next_step": {"text": "Write", "due": YESTERDAY}, **more}


@needs_pg
def test_a_meeting_is_one_contact_per_theme(db, api, desk, x):  # noqa: F811  # AC-81, 83, 84
    _add(desk, x, themes=["ai"], lead="L. Lead")
    first = api("POST", "/engagements", 201, json={"company_uuid": x, "purpose": "change", "goal": "G", "theme_id": "ai", "until": UNTIL, "lead": "L"})
    saved = api("POST", "/meetings", 201, json=_meeting(x, add_to_list={"themes": ["nature"], "reason": "Raised at the meeting"}))["contacts"]
    assert [s["theme_id"] for s in saved] == ["ai", "nature"] and saved[0]["engagement_id"] == first["engagement_id"]
    by_id = {c["contact_id"]: c for c in _contacts(api, x)}
    ai, nature = (by_id[s["contact_id"]] for s in saved)
    assert (ai["kind"], len(ai["points"]), ai["answered"], ai["sent_text"]) == ("shareholder_meeting", 2, True, "Ladies and gentlemen")
    assert (nature["kind"], len(nature["points"]), nature["answered"]) == ("shareholder_meeting", 1, False)
    started = api("GET", f"/engagements/{saved[1]['engagement_id']}")
    assert (started["goal"], started["purpose"], started["lead"], started["step"], started["next_step"]) == (None, "change", "L. Lead", "Contacted", None)
    assert len(api("GET", "/today")["waiting"]) == 1  # the next step waits once
    lst = desk("GET", f"/{Y0}").json()
    assert (lst["companies"][0]["themes"], lst["history"][0]["reason"]) == (["ai", "nature"], "Raised at the meeting")
    assert lst["companies"][0]["contacts"][str(Y0)] == 1  # one meeting, however many themes

    at = f"/api/engagement/companies/{x}/contacts/{nature['contact_id']}/answers"
    api("POST", at, 409, json={"answers": [{"index": 1, "answer": "No such question"}]})
    api("POST", at, json={"answers": [{"index": 0, "answer": "In May"}]})
    api("POST", at, 409, json={"answers": [{"index": 0, "answer": "In June"}]})
    now = next(c for c in _contacts(api, x) if c["contact_id"] == nature["contact_id"])
    assert (now["answered"], now["points"], now["step_after"]) == (True, [{"question": "C?", "answer": "In May"}], "Acknowledged")
    assert api("GET", f"/engagements/{saved[1]['engagement_id']}")["step"] == "Acknowledged"


@needs_pg
def test_a_refused_meeting_stores_nothing(db, api, desk, x):  # noqa: F811
    _add(desk, x, themes=["ai"])
    api("POST", "/meetings", 422, json=_meeting(x, themes=["ai"]))  # a question on a theme that is not named
    api("POST", "/meetings", 422, json=_meeting(x, add_to_list={"themes": ["transition"], "reason": "R"}))
    api("POST", "/meetings", 422, json=_meeting(x, date=(TODAY + timedelta(days=1)).isoformat()))
    api("POST", "/meetings", 422, json=_meeting(x, themes=["ai", "nature", "individual"], add_to_list={"themes": ["individual"], "reason": "R"}))
    api("POST", "/meetings", 422, json=_meeting(x, date=f"{Y0 - 1}-05-01", add_to_list={"themes": ["nature"], "reason": "R"}))  # last year's meeting
    assert _contacts(api, x) == [] and api("GET", "/engagements")["engagements"] == []


@needs_pg
def test_a_meeting_never_starts_a_list(db, api, x):  # noqa: F811
    api("POST", "/meetings", 409, json=_meeting(x, add_to_list={"themes": ["nature"], "reason": "R"}))
    assert _contacts(api, x) == []


@needs_pg
def test_an_answer_belongs_to_a_contact_of_this_company(db, api, call, one, x, y):  # noqa: F811
    contact = _contact(api, x, one.id, kind="letter", points=[{"question": "A?"}])["contact_id"]
    body = {"answers": [{"index": 0, "answer": "Yes"}]}
    api("POST", f"/api/engagement/companies/{y}/contacts/{contact}/answers", 404, json=body)
    api("POST", f"/api/engagement/companies/{x}/contacts/unknown/answers", 404, json=body)
    one("POST", "/close", result="not_reached", what_changed="Done", our_part="not_known")
    api("POST", f"/api/engagement/companies/{x}/contacts/{contact}/answers", 409, json=body)


@needs_pg
def test_the_older_routes_take_the_open_engagement_on_a_theme(db, api, one, x):  # noqa: F811
    assert "already an open engagement" in api("POST", f"/api/engagement/companies/{x}/issues", 409, json={"theme": "Transition"})["detail"]
    set_on = api("POST", f"/api/engagement/companies/{x}/objectives", 201, json={"theme": "transition", "description": "D", "target_date": UNTIL})
    assert set_on["engagement_id"] == one.id
