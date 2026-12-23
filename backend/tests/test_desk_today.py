"""Spec engagement-desk, slice 5: Today, Log contact, shareholder meetings and the search."""

from __future__ import annotations

import io
from datetime import timedelta
from types import SimpleNamespace

import pytest
from docx import Document
from pypdf import PdfWriter

from arp.db.session import transaction
from arp.domains.stewardiq.desk.calendars import match, read_ics
from arp.domains.stewardiq.desk.engagements import open_engagements
from arp.domains.stewardiq.desk.meetings import split_questions
from arp.domains.stewardiq.desk.today_lines import lines_of
from arp.domains.stewardiq.desk.today_meetings import Talk, expected_vote, talk_lines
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
        return r.json() if r.content else None

    return run


def _contact(api, company: str, engagement_id: str, status=201, **more) -> dict:
    body = {"engagement_id": engagement_id, "kind": "call", "date": TODAY.isoformat(), "title": "Talk", "summary": "S", **more}
    return api("POST", f"/api/engagement/companies/{company}/contacts", status, json=body)


def _contacts(api, company: str) -> list[dict]:
    return api("GET", f"/api/stewardship/issuers/{company}/stewardship")["contacts"]


def _day(n: int) -> str:
    return (TODAY + timedelta(days=n)).isoformat()


def _of(page: dict, category: str) -> list[dict]:
    return [w for w in page["waiting"] if w["category"] == category]


@needs_pg
def test_today_holds_what_is_due_and_only_of_open_engagements(db, api, call, one, x):  # noqa: F811  # AC-74, AC-155
    _contact(api, x, one.id, date=YESTERDAY, promise={"text": "Publish the plan", "due": YESTERDAY}, next_step={"text": "Ask again", "due": YESTERDAY})
    page = api("GET", "/today?scope=team")
    assert {(w["category"], w["kind"], w["text"], w["action"], w["due"], w["days"]) for w in page["waiting"]} == {
        ("missed", "next_step", "Ask again", "Log contact", YESTERDAY, 1), ("missed", "promise", "Publish the plan", "Check", YESTERDAY, 1)}
    assert {w["note"] for w in page["waiting"]} == {f"Last contact {YESTERDAY}"} and page["next"] == []
    assert api("GET", "/today?scope=mine")["waiting"] == []  # S. Lead leads it
    api("GET", "/today?scope=everyone", 422)
    one("POST", "/close", result="not_reached", what_changed="Done", our_part="not_known")
    assert api("GET", "/today?scope=team")["waiting"] == []


@needs_pg
def test_what_comes_in_90_days_is_approaching_and_what_is_due_today_is_not_late(db, api, one, x):  # noqa: F811  # TC-2, TC-3
    for n in (0, 90, 91):
        _contact(api, x, one.id, promise={"text": f"P{n}", "due": _day(n)})
    found = _of(api("GET", "/today"), "approaching")
    assert [(w["text"], w["days"], w["action"], w["note"]) for w in found] == [
        ("P0", 0, "Check", "No meeting planned before"), ("P90", 90, "Prepare", "No meeting planned before")]
    _sql(db, "UPDATE stw_engagements SET planned_meeting_date = :d", d=_day(5))
    page = api("GET", "/today")
    assert [w["note"] for w in _of(page, "approaching")] == ["No meeting planned before", f"Meeting planned on {_day(5)}"]
    assert [(w["kind"], w["text"], w["days"], w["action"]) for w in _of(page, "meetings")] == [("meeting", GOAL, 5, "Prepare")]


@needs_pg
def test_a_goal_whose_date_has_passed_is_missed(db, api, one, x):  # noqa: F811  # TC-4
    _sql(db, "UPDATE stw_objectives SET target_date = :d", d=_day(-3))
    one("POST", "/escalate", step="letter_to_chair", reason="Late")
    [goal] = _of(api("GET", "/today"), "missed")
    assert (goal["kind"], goal["text"], goal["days"], goal["note"]) == ("goal", GOAL, 3, "Escalated: Letter to the chair · No contact yet")


@needs_pg
def test_an_engagement_without_movement_or_plan_is_stalled(db, api, one, x):  # noqa: F811  # TC-5, TC-6
    def moved(n: int) -> None:
        for table, column in (("stw_engagements", "started_at"), ("stw_objectives", "started_at"), ("stw_transitions", "changed_at")):
            _sql(db, f"UPDATE {table} SET {column} = :d", d=_day(-n))

    moved(179)
    assert api("GET", "/today")["waiting"] == []
    moved(180)
    [still] = api("GET", "/today")["waiting"]
    assert (still["category"], still["days"], still["due"], still["note"]) == ("stalled", 180, None, "Goal set · No contact yet")
    settings = api("GET", "/settings")
    api("PUT", "/settings", json={**settings, "stalled_days": 200})
    assert api("GET", "/today")["waiting"] == []
    api("PUT", "/settings", json={**settings, "version": settings["version"] + 1})
    _sql(db, "UPDATE stw_engagements SET planned_meeting_date = :d", d=_day(40))
    assert api("GET", "/today")["waiting"] == []


def _shareholder_meeting(db, company: str, day: str, items: int = 2) -> None:  # noqa: F811
    _sql(db, "INSERT INTO vote_meetings (meeting_id, source, company_uuid, meeting_date) VALUES ('m1', 'filing', :c, :d)", c=company, d=f"{day}T10:00:00+00:00")
    for n in range(items):
        _sql(db, "INSERT INTO vote_items (item_id, meeting_id, source, item_number, description, categories) VALUES (:i, 'm1', 'filing', :n, 'Item', '{}')", i=f"i{n}", n=str(n))


@needs_pg
def test_a_shareholder_meeting_counts_with_an_open_engagement(db, api, one, x):  # noqa: F811  # TC-7
    _shareholder_meeting(db, x, _day(20))
    [meeting] = _of(api("GET", "/today"), "shareholder_meetings")
    assert (meeting["text"], meeting["days"], meeting["meeting_id"], meeting["note"], meeting["action"]) == (
        "Shareholder meeting, 1 open engagement", 20, "m1", "No vote recommended yet", "Open vote")
    one("POST", "/close", result="not_reached", what_changed="Done", our_part="not_known")
    assert api("GET", "/today")["waiting"] == []


@pytest.mark.parametrize(("counts", "step", "text"), [
    ({"for": 12, "against": 2}, "recommend_vote_against", "Recommended: 12 for, 2 against"),
    ({"for": 14}, "recommend_vote_against", "Recommended: 14 for · A vote against was planned here"),
    ({"for": 13, "open": 1}, "recommend_vote_against", "Recommended: 13 for, 1 open"),
    ({"for": 14}, "letter_to_chair", "Recommended: 14 for"),
])
def test_a_vote_that_goes_against_the_engagement_is_named(counts, step, text):  # TC-8
    meeting = {"for": 0, "against": 0, "abstain": 0, "open": 0, "not_evaluated": 0, "items": 14, **counts}
    assert expected_vote(meeting, [SimpleNamespace(escalation=[SimpleNamespace(step=step)])]) == text


def _ics(*events: str) -> bytes:
    return "\r\n".join(["BEGIN:VCALENDAR", *(f"BEGIN:VEVENT\r\n{e}\r\nEND:VEVENT" for e in events), "END:VCALENDAR"]).encode()


def _event(uid: str, n: int, title: str, more: str = "") -> str:
    return f"UID:{uid}\r\nDTSTART;TZID=Europe/Berlin:{(TODAY + timedelta(days=n)):%Y%m%d}T100000\r\nSUMMARY:{title}{more}"


@needs_pg
def test_a_calendar_shows_meetings_without_an_entry(db, api, one, x):  # noqa: F811  # TC-9, TC-10, TC-11
    def load(*events: str) -> dict:
        return api("POST", "/calendar", files={"file": ("team.ics", _ics(*events))})

    loaded = load(_event("a", -5, "Company X\\, climate"), _event("b", 3, "Call", '\r\nATTENDEE;CN="J. Doe (Company X)":mailto:j@x.example'),
                  _event("c", -5, "Dentist"), _event("d", -61, "Company X"), _event("e", -2, "Company X", "\r\nSTATUS:CANCELLED"))
    assert (loaded["events_read"], loaded["kept"], loaded["file_name"]) == (4, 2, "team.ics")
    page = api("GET", "/today")
    assert [(m["kind"], m["text"], m["days"], m["action"], m["engagement_id"]) for m in _of(page, "meetings")] == [
        ("unlogged", "Company X, climate", 5, "Log contact", one.id), ("meeting", "Call", 3, "Prepare", one.id)]
    assert "Dentist" not in str(_sql(db, "SELECT payload FROM app_documents WHERE namespace = 'engagement_calendars'"))
    assert page["calendar"] == loaded and api("GET", "/today", user=ANALYST)["calendar"] is None
    assert api("GET", "/today?scope=mine", user=ANALYST)["waiting"] == []
    _contact(api, x, one.id, date=_day(-4))
    assert [m["text"] for m in _of(api("GET", "/today"), "meetings")] == ["Call"]


@needs_pg
def test_a_dismissed_meeting_does_not_come_back(db, api, one, x):  # noqa: F811  # TC-12
    file = {"file": ("team.ics", _ics(_event("a", -5, "Company X")))}
    api("POST", "/calendar", files=file)
    [meeting] = _of(api("GET", "/today"), "meetings")
    path = f"/api/engagement/desk/calendar/events/{meeting['event_id']}/dismiss"
    assert api("POST", path, 403, user=VIEWER)
    api("POST", path, 204)
    assert api("POST", "/calendar", files=file)["kept"] == 0 and _of(api("GET", "/today"), "meetings") == []
    api("POST", path, 404)
    assert api("POST", "/calendar", 422, files={"file": ("a.ics", b"no calendar")}) == {"detail": "This is not a calendar file (.ics)."}


@needs_pg
def test_mine_knows_the_engagement_a_colleague_leads(db, api, one, x):  # noqa: F811  # TC-14
    api("POST", "/calendar", files={"file": ("a.ics", _ics(_event("a", 3, "Company X")))})
    _sql(db, "UPDATE stw_engagements SET planned_meeting_date = :d", d=_day(3))
    for scope in ("mine", "team"):
        [m] = _of(api("GET", f"/today?scope={scope}"), "meetings")  # planned and in the calendar is one meeting
        assert (m["action"], m["engagement_id"], m["note"]) == ("Prepare", one.id, None)


@needs_pg
def test_mine_prefers_my_own_engagement_with_the_company(db, api, call, one, x):  # noqa: F811  # TC-19
    me = api("GET", "/api/me")["name"]
    own = call("POST", status=201, company_uuid=x, purpose="change", goal=GOAL, theme_id="corporate_governance", until=UNTIL, lead=me)["engagement_id"]
    api("POST", "/calendar", files={"file": ("a.ics", _ics(_event("a", 3, "Company X")))})
    assert [m["engagement_id"] for m in _of(api("GET", "/today?scope=mine"), "meetings")] == [own]


@pytest.mark.parametrize(("day", "contact", "shown"), [(0, -1, ["meeting"]), (0, 0, []), (-1, -2, []), (-1, -3, ["unlogged"])])
def test_a_meeting_of_today_ends_with_an_entry_of_today(day, contact, shown):  # TC-20
    lines = talk_lines([Talk("c", "Company X", _day(day), "Call", None, "e")], {"c": {_day(contact)}}, TODAY)
    assert [w.kind for w in lines] == shown


@needs_pg
def test_what_a_colleague_dismissed_stays_away(db, api, one, x):  # noqa: F811  # TC-16
    file = {"file": ("team.ics", _ics(_event("a", -5, "Company X")))}
    api("POST", "/calendar", files=file)
    api("POST", f"/calendar/events/{_of(api('GET', '/today'), 'meetings')[0]['event_id']}/dismiss", 204)
    assert api("POST", "/calendar", files=file, user=ANALYST)["kept"] == 0


@needs_pg
def test_a_goal_ahead_does_not_hide_a_stall_and_a_delivered_one_is_not_late(db, api, one, x):  # noqa: F811  # TC-17, TC-18
    for table, column in (("stw_engagements", "started_at"), ("stw_objectives", "started_at"), ("stw_transitions", "changed_at")):
        _sql(db, f"UPDATE {table} SET {column} = :d", d=_day(-400))
    _sql(db, "UPDATE stw_objectives SET target_date = :d", d=_day(45))
    assert [w["category"] for w in api("GET", "/today")["waiting"]] == ["approaching", "stalled"]
    [e] = _open_engagements(db)
    late = e.model_copy(update={"goal_due": _day(-3)})
    assert [w.category for w in lines_of(late, TODAY, 500, [])] == ["missed"]
    assert list(lines_of(late.model_copy(update={"step": "Delivered"}), TODAY, 500, [])) == []


def _open_engagements(db) -> list:  # noqa: F811
    with transaction(db) as session:
        return open_engagements(session)


def test_private_events_and_quoted_time_zones():  # TC-15
    zone = f'UID:1\r\nDTSTART;TZID="(UTC+01:00) Amsterdam, Berlin":{TODAY:%Y%m%d}T100000\r\nSUMMARY:RWE: call'
    assert [e.title for e in read_ics(_ics(zone, _event("2", 1, "RWE", "\r\nCLASS:PRIVATE"), _event("3", 1, "RWE", "\r\nCLASS:CONFIDENTIAL")))] == ["RWE: call"]


@pytest.mark.parametrize(("title", "found"), [
    ("Accenture, reporting", "a"), ("Siemens climate call", "s"), ("SIEMENS ENERGY pre-AGM", "e"), ("Simensa", None), ("Engie/E.ON sync", "o"), ("Lunch", None)])
def test_an_event_belongs_to_the_company_it_names(title, found):  # TC-13
    companies = {"s": "SIEMENS N AG", "e": "Siemens Energy AG", "o": "E.ON SE", "a": "ACCENTURE PLC CLASS A"}
    events = read_ics(_ics(f"UID:1\r\nDTSTART:{TODAY:%Y%m%d}T090000Z\r\nSUMMARY:{title[:4]}\r\n {title[4:]}\r\nBEGIN:VALARM\r\nSUMMARY:Siemens\r\nEND:VALARM"))
    assert [e.company_uuid for e in match(events, companies, TODAY)] == ([found] if found else [])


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
