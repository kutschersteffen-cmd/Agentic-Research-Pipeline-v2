"""Spec outlook-tracker-control: engagement meetings in Outlook against the entries in Aladdin, reminders and escalation."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from uuid import UUID

import pytest

from arp.api.deps import settings_dep
from arp.api.main import app
from arp.config import Settings
from arp.db.company_merge import move_rows
from arp.db.session import transaction
from arp.domains.stewardiq.tracker import page
from arp.domains.stewardiq.tracker.aladdin import Aladdin
from arp.domains.stewardiq.tracker.control import run_check
from arp.domains.stewardiq.tracker.meetings import Meeting, Reminder, next_step
from arp.domains.stewardiq.tracker.outlook import Event, Outlook
from arp.domains.stewardiq.tracker.remote import Remote, RemoteError
from arp.domains.stewardiq.tracker.store import TrackerStore
from tests.test_desk_engagements import call, one  # noqa: F401
from tests.test_desk_standards import APPROVER
from tests.test_desk_today import _contact, _event, _ics, api  # noqa: F401
from tests.test_engagement_list import ANALYST, ISIN_X, VIEWER, desk, x, y  # noqa: F401
from tests.test_stewardiq_war_room import _sql, client, db, needs_pg  # noqa: F401
from tests.tracker_stand_in import StandIn, event, note

URL = "/api/engagement/tracker"
US, LEAD, THEM = "desk@invest.example", "s.lead@invest.example", "ir@company.example"
TEAM = [{"name": "S. Lead", "email": LEAD, "manager_name": "M. Boss", "manager_email": "m.boss@invest.example"}]
ON = datetime.now(UTC).date()
WORKDAY = date(2026, 12, 23)  # a Wednesday
CONNECTED = {
    "outlook_tenant_id": "tenant", "outlook_client_id": "app", "outlook_client_secret": "right", "outlook_mailbox": US,
    "outlook_graph_url": "https://stand.in/v1.0", "outlook_login_url": "https://stand.in",
    "aladdin_url": "https://stand.in", "aladdin_api_key": "key", "aladdin_client_id": "app", "aladdin_client_secret": "right"}


@pytest.fixture
def stand() -> StandIn:
    return StandIn()


@pytest.fixture
def settings(db):  # noqa: F811
    return Settings(postgres_dsn=db, **CONNECTED)


@pytest.fixture
def control(db, stand, settings, api, one, monkeypatch):  # noqa: F811
    """The page's calls, with the two systems behind them; `control.check()` runs a check on a day `later` than today."""
    before = app.dependency_overrides.get(settings_dep)
    base = before() if before else Settings()
    app.dependency_overrides[settings_dep] = lambda: base.model_copy(update=CONNECTED)
    monkeypatch.setattr(page, "Aladdin", lambda s: Aladdin(s, Remote("Aladdin", stand.client())))
    store = TrackerStore(db)

    class Control:
        dsn = db

        def __call__(self, method: str = "GET", path: str = "", status: int = 200, **kwargs):
            return api(method, URL + path, status, **kwargs)

        def check(self, later: int = 0) -> dict:
            run_check(settings, store, Outlook(settings, Remote("Outlook", stand.client())), Aladdin(settings, Remote("Aladdin", stand.client())), ON + timedelta(days=later))
            return self()

        def on(self, **rules) -> None:
            self("PUT", "/settings", json={"version": store.settings().version, "reminders_on": True, "escalate_after": 28, "team": TEAM, **rules}, user=APPROVER)

        def of(self, state: str) -> list[dict]:
            return [m for m in self()["meetings"] if m["state"] == state]

    yield Control()
    if before:
        app.dependency_overrides[settings_dep] = before
    else:
        app.dependency_overrides.pop(settings_dep, None)


@pytest.fixture(autouse=True)
def _every_day_is_a_workday(monkeypatch):
    monkeypatch.setattr("arp.domains.stewardiq.tracker.control.SATURDAY", 8)


@needs_pg
def test_each_meeting_stands_where_it_belongs(control, stand):  # TC-1, TC-2, TC-3, TC-4
    stand.events = [event("a", -5, "Company X, climate", US, THEM), event("b", 4, "Call", US, "jo@companyx.example", "j.doe@x.example"),
                    event("c", 9, "Company X again", US, THEM), event("d", -20, "Company X, first talk", US, THEM), event("e", -3, "Lunch", US, THEM),
                    event("f", -2, "Prepare Company X", US, LEAD), event("g", -4, "Company X", US, THEM, isCancelled=True),
                    event("h", -4, "Company X", US, THEM, sensitivity="private")]
    stand.notes = [note("N1", -18, "Company X: climate plan"), note("N2", -40, "Company X: older")]
    checked = control.check()
    assert [(m["title"], m["state"], m["problem"]) for m in checked["meetings"]] == [
        ("Company X, first talk", "in_tracker", None), ("Company X, climate", "missing", "No e-mail address for S. Lead"),
        ("Lunch", "to_check", "No company recognised"), ("Prepare Company X", "to_check", "Nobody from outside is invited"),
        ("Call", "upcoming", "No company recognised"), ("Company X again", "upcoming", None)]
    first, missing = checked["meetings"][:2]
    assert (first["entry"]["id"], first["entry"]["linked_by"], missing["lead"], missing["company"]) == ("N1", None, "S. Lead", "Company X")
    assert checked["checked_at"] and not checked["checking"] and [c["reading"]["error"] for c in checked["connections"]] == [None, None]
    assert "The text stays in Aladdin" not in str(_sql(control.dsn, "SELECT payload FROM app_documents"))


@needs_pg
def test_one_entry_stands_for_one_meeting(control, stand):  # TC-5
    stand.events = [event("a", -9, "Company X, one", US, THEM), event("b", -4, "Company X, two", US, THEM)]
    stand.notes = [note("N1", -3, "Company X")]
    assert [m["state"] for m in control.check()["meetings"]] == ["missing", "in_tracker"]


@needs_pg
def test_reminders_go_out_after_7_14_and_21_days_then_the_line_manager_is_told(control, stand):  # TC-6, TC-7
    stand.events = [event("a", -6, "Company X, climate", US, THEM)]
    control.on()
    control.check()
    assert stand.mails == []
    for later in range(1, 30):
        control.check(later)
    assert [(m["toRecipients"][0]["emailAddress"]["address"], m["subject"].partition(":")[0]) for m in stand.mails[:3]] == [
        (LEAD, "Reminder 1 of 3"), (LEAD, "Reminder 2 of 3"), (LEAD, "Reminder 3 of 3")]
    [last] = stand.mails[3:]
    assert (last["toRecipients"][0]["emailAddress"]["address"], last["ccRecipients"][0]["emailAddress"]["address"]) == ("m.boss@invest.example", LEAD)
    [m] = control.of("missing")
    assert [(r["step"], r["at"][:10], r["state"]) for r in m["reminders"]] == [
        (n, (ON + timedelta(days=d)).isoformat(), "sent") for n, d in ((1, 1), (2, 8), (3, 15), (4, 22))]
    assert m["next_mail"] is None


@needs_pg
def test_nothing_is_sent_while_it_is_off_or_a_system_cannot_be_read(control, stand):  # TC-8, TC-9
    stand.events = [event("a", -8, "Company X", US, THEM)]
    assert control.check()["reminders_on"] is False and stand.mails == []
    control.on()
    for system, name in (("aladdin", "Aladdin"), ("outlook", "Outlook")):
        stand.down = {system}
        errors = {c["name"]: c["reading"]["error"] for c in control.check()["connections"]}
        assert errors[name] == f"{name} answered with an error (HTTP 500)." and stand.mails == []
    stand.down, stand.refuses = set(), {"mail"}
    [m] = control.check()["meetings"]
    assert [r["state"] for r in m["reminders"]] == ["failed"] and m["next_mail"]["step"] == 1
    stand.refuses = set()
    control.check()
    control.check()
    assert len(stand.mails) == 1


@needs_pg
def test_a_meeting_with_an_entry_or_without_an_engagement_gets_no_mail(control, stand):  # TC-10, TC-14
    stand.events = [event("a", -8, "Company X, climate", US, THEM), event("b", -30, "Company X, tour", US, THEM)]
    control.check()
    old, new = control.of("missing")
    control("POST", f"/meetings/{old['id']}/dismiss", json={"reason": "A site visit"})
    stand.notes = [note("N7", -200, "Something else")]
    control("POST", f"/meetings/{new['id']}/link", 404, json={"entry_id": "N8"})
    control("POST", f"/meetings/{new['id']}/link", json={"entry_id": "N7"})
    control("POST", f"/meetings/{new['id']}/dismiss", 409, json={"reason": "Late"})
    control.on()
    checked = control.check()
    assert stand.mails == [] and {m["title"]: (m["state"], (m["entry"] or {}).get("id")) for m in checked["meetings"]} == {
        "Company X, climate": ("in_tracker", "N7"), "Company X, tour": ("dismissed", None)}
    assert control.of("dismissed")[0]["dismissed"]["reason"] == "A site visit"
    control("POST", f"/meetings/{old['id']}/reopen")
    assert [m["id"] for m in control.of("missing")] == [old["id"]]


@needs_pg
def test_an_entry_is_created_in_aladdin_once(control, stand, api, one, x):  # noqa: F811  # TC-11, TC-12, TC-13
    stand.events = [event("a", -5, "Climate call with Company X", US, LEAD, THEM), event("b", 5, "Company X", US, THEM)]
    stand.notes = [note("N1", -50, "Company X: before", entities=[{"issuer": "XCO"}])]
    _contact(api, x, one.id, date=(ON - timedelta(days=5)).isoformat(), summary="They will publish the plan.")
    ahead = control.check()["meetings"][1]
    [m] = control.of("missing")
    assert control("GET", f"/meetings/{m['id']}/draft") == {"subject": "Climate call with Company X", "text": "They will publish the plan.", "company_code": ISIN_X}
    stand.refuses = {"create"}
    failed = control("POST", f"/meetings/{m['id']}/entry", 502, json={"subject": "S", "text": "T"})
    assert failed == {"detail": "Aladdin does not allow this app to do that (HTTP 403)."}
    stand.refuses = set()
    control("POST", f"/meetings/{m['id']}/entry", 403, json={"subject": "S", "text": "T"}, user=VIEWER)
    control("POST", f"/meetings/{m['id']}/entry", 201, json={"subject": "Climate call", "text": "They will publish the plan."})
    control("POST", f"/meetings/{m['id']}/entry", 409, json={"subject": "S", "text": "T"})
    control("POST", f"/meetings/{ahead['id']}/entry", 409, json={"subject": "S", "text": "T"})
    sent = stand.notes[1:]
    assert [(n["subject"], n["note"], n["entities"]) for n in sent] == [("Climate call", "They will publish the plan.", [{"assetId": ISIN_X}])]
    [done] = control.of("in_tracker")
    assert (done["entry"]["id"], done["entry"]["linked_by"]) == ("N-2", "monitor1")
    assert stand.scopes[-1].endswith("ResearchNote%3Awrite")


@needs_pg
def test_a_lost_answer_of_aladdin_makes_no_second_entry(control, stand):  # TC-30
    stand.events = [event("a", -5, "Company X, climate", US, THEM)]
    control.check()
    [m] = control.of("missing")
    path, body = f"/meetings/{m['id']}/entry", {"subject": "S", "text": "T"}
    stand.lost = {"create"}
    failed = control("POST", path, 502, json=body)
    assert failed["detail"].endswith("The entry may be in Aladdin already. Look there first.")
    stand.lost = set()
    assert control.of("missing")[0]["create_unsure"] is True
    control("POST", path, 409, json=body)
    assert len(stand.notes) == 1
    stand.notes = []  # a person looked: it is not there
    control("POST", path, 201, json={**body, "looked": True})
    [done] = control.of("in_tracker")
    assert len(stand.notes) == 1 and done["create_unsure"] is False


@needs_pg
def test_an_entry_whose_answer_was_lost_is_found_by_the_next_check(control, stand):  # TC-30
    stand.events, stand.lost = [event("a", -5, "Company X, climate", US, THEM)], {"create"}
    control.check()
    [m] = control.of("missing")
    control("POST", f"/meetings/{m['id']}/entry", 502, json={"subject": "S", "text": "T"})
    assert [m["state"] for m in control.check()["meetings"]] == ["in_tracker"]
    control("POST", f"/meetings/{m['id']}/entry", 409, json={"subject": "S", "text": "T", "looked": True})
    assert len(stand.notes) == 1


@needs_pg
def test_a_mail_whose_answer_was_lost_is_not_sent_again(control, stand):  # TC-31
    stand.events, stand.lost = [event("a", -8, "Company X", US, THEM)], {"mail"}
    control.on()
    for _ in range(3):
        control.check()
    assert len(stand.mails) == 1 and [r["state"] for r in control.of("missing")[0]["reminders"]] == ["sending"]


@needs_pg
def test_a_new_lead_gets_the_reminders_before_their_line_manager_is_told(control, stand):  # TC-32
    stand.events = [event("a", -6, "Company X, climate", US, THEM)]
    new = {"name": "N. New", "email": "n.new@invest.example", "manager_name": "O. Other", "manager_email": "o.other@invest.example"}
    control.on(team=[*TEAM, new])
    for later in range(20):
        control.check(later)
    [m] = control.of("missing")
    control("POST", f"/meetings/{m['id']}/assign", json={"lead": "N. New"})
    for later in range(20, 50):
        if later == 34:
            stand.lost = {"mail"}  # the third one: nobody knows whether it arrived
        control.check(later)
        stand.lost = set()
    to = [m["toRecipients"][0]["emailAddress"]["address"] for m in stand.mails]
    assert to == [LEAD] * 3 + ["n.new@invest.example"] * 3 + ["o.other@invest.example"]
    assert "(2 reminders sent to N. New)" in stand.mails[-1]["body"]["content"]


@needs_pg
def test_one_lead_gets_one_mail_about_all_their_meetings(control, stand):  # TC-33
    stand.events = [event("a", -8, "Company X, one", US, THEM), event("b", -9, "Company X, two", US, THEM)]
    control.on()
    control.check()
    [mail] = stand.mails
    assert mail["subject"] == "Reminder: 2 engagements are not in Aladdin"
    assert all(title in mail["body"]["content"] for title in ("Company X, one", "Company X, two"))
    assert [len(m["reminders"]) for m in control.of("missing")] == [1, 1]


@needs_pg
def test_a_code_is_never_taken_from_a_note_about_another_company(control, stand):  # TC-34
    _sql(control.dsn, "UPDATE stw_engagements SET company_uuid = (SELECT id FROM companies WHERE name = 'Company X')")
    _sql(control.dsn, f"DELETE FROM company_identifiers WHERE value = '{ISIN_X}'")
    stand.events = [event("a", -5, "Company X, climate", US, THEM)]
    stand.notes = [note("N1", -50, "Peer review against Company X", entities=[{"issuer": "OTHERCO"}])]
    control.check()
    [m] = control.of("missing")
    assert control("GET", f"/meetings/{m['id']}/draft")["company_code"] is None
    control("POST", f"/meetings/{m['id']}/entry", 422, json={"subject": "S", "text": "T"})
    stand.notes.append(note("N2", -51, "Company X: before", entities=[{"issuer": "XCO"}]))
    control.check()
    assert control("GET", f"/meetings/{m['id']}/draft")["company_code"] == "XCO"


@needs_pg
def test_a_past_meeting_made_private_or_cancelled_goes(control, stand):  # TC-35
    stand.events = [event("a", -8, "Company X, one", US, THEM), event("b", -8, "Company X, two", US, THEM)]
    control.check()
    control.on()
    stand.events = [event("a", -8, "Company X, one", US, THEM, sensitivity="private"), event("b", -8, "Company X, two", US, THEM, isCancelled=True)]
    assert control.check()["meetings"] == [] and stand.mails == []


@needs_pg
def test_every_domain_of_the_team_is_ours(control, stand):  # TC-36
    stand.events = [event("a", -8, "Prepare Company X", US, "a.b@invest-europe.example")]
    control.on(team=[*TEAM, {"name": "A. B", "email": "c.d@invest-europe.example"}])
    assert [m["state"] for m in control.check()["meetings"]] == ["to_check"] and stand.mails == []


@needs_pg
def test_a_person_says_which_company_it_was_and_who_leads(control, stand, y):  # noqa: F811  # TC-15
    stand.events = [event("a", -5, "Call on independence", US, THEM)]
    control.check()
    [m] = control.of("to_check")
    control("POST", f"/meetings/{m['id']}/assign", 404, json={"company_uuid": "00000000-0000-0000-0000-000000000000"})
    control("POST", f"/meetings/{m['id']}/assign", json={"company_uuid": y})
    [m] = control.of("missing")
    assert (m["company_uuid"], m["problem"]) == (y, "No engagement lead known")
    control.on()
    control("POST", f"/meetings/{m['id']}/assign", json={"lead": "S. Lead"})
    [m] = control.of("missing")
    assert (m["problem"], m["next_mail"]["to"]) == (None, LEAD)


@needs_pg
def test_the_calendar_is_followed(control, stand):  # TC-16
    stand.events = [event("a", 3, "Company X, one", US, THEM), event("b", -8, "Company X, two", US, THEM), event("c", 6, "Company X, three", US, THEM)]
    control.on()
    control.check()
    assert len(stand.mails) == 1
    stand.events = [event("c", 12, "Company X, moved", US, THEM)]  # one called off, one taken out after it was held
    assert [(m["title"], m["state"]) for m in control.check()["meetings"]] == [("Company X, two", "missing"), ("Company X, moved", "upcoming")]
    stand.events = [event("b", -1, "Company X, two", US, THEM)]
    control.check()
    [m] = control.of("missing")
    assert m["reminders"] == [] and len(stand.mails) == 1


@needs_pg
def test_only_an_approver_changes_who_gets_mail(control, api):  # noqa: F811  # TC-17
    body = {"version": 0, "reminders_on": True, "escalate_after": 28, "team": TEAM}
    control("PUT", "/settings", 403, json=body, user=ANALYST)
    for wrong in ({"team": [{"name": "A", "email": "a@b.example, c@d.example"}]}, {"team": TEAM * 2}, {"escalate_after": 21}):
        control("PUT", "/settings", 422, json={**body, **wrong}, user=APPROVER)
    assert control("PUT", "/settings", json=body, user=APPROVER)["version"] == 1
    control("PUT", "/settings", 409, json=body, user=APPROVER)


@needs_pg
def test_without_the_connections_the_page_says_what_is_missing(client, api, desk):  # noqa: F811  # TC-18
    empty = api("GET", URL)
    assert {c["name"]: c["needs"] for c in empty["connections"]} == {
        "Outlook": ["ARP_OUTLOOK_TENANT_ID", "ARP_OUTLOOK_CLIENT_ID", "ARP_OUTLOOK_CLIENT_SECRET", "ARP_OUTLOOK_MAILBOX"],
        "Aladdin": ["ARP_ALADDIN_URL", "ARP_ALADDIN_API_KEY"]}
    assert empty["meetings"] == []
    api("POST", f"{URL}/check", 503)


@needs_pg
def test_check_now_queues_one_check(control, db):  # noqa: F811  # TC-19
    assert control("POST", "/check", 202)["checking"] is True
    control("POST", "/check", 202)
    assert _sql(db, "SELECT count(*) AS n FROM jobs WHERE kind = 'tracker_check'") == 1


@needs_pg
def test_today_names_what_is_missing_and_what_comes(control, stand, api, one):  # noqa: F811  # TC-20
    stand.events = [event("a", -5, "Company X, climate", US, THEM), event("b", 4, "Company X again", US, THEM), event("c", -5, "Lunch", US, THEM)]
    control.check()
    lines = [w for w in api("GET", "/today")["waiting"] if w["category"] == "meetings"]
    assert [(w["kind"], w["text"], w["note"], w["days"], w["action"]) for w in lines] == [
        ("not_in_tracker", "Company X, climate", "Not in Aladdin yet", 5, "Open"), ("meeting", "Company X again", None, 4, "Prepare")]


@needs_pg
def test_a_settled_meeting_does_not_come_back_from_a_loaded_file(control, stand, api, one):  # noqa: F811  # TC-37
    stand.events = [event("a", -5, "Company X, climate", US, THEM)]
    control.check()
    [m] = control.of("missing")
    api("POST", "/calendar", files={"file": ("a.ics", _ics(_event("a", -5, "Company X")))})
    control("POST", f"/meetings/{m['id']}/dismiss", json={"reason": "A site visit"})
    assert [w for w in api("GET", "/today")["waiting"] if w["category"] == "meetings"] == []


# --- the two connections


@needs_pg
@pytest.mark.parametrize("wrong", [{"publishTime": "12/18/2026"}, {"publishTime": None}, {"id": None}, {"id": {"value": 1}}])
def test_an_entry_that_cannot_be_read_is_not_stored(control, stand, monkeypatch, wrong):  # TC-38
    stand.events = [event("a", -8, "Company X", US, THEM)]
    control.on()
    good = note("N1", -1, "Company X")
    monkeypatch.setattr(Aladdin, "_call", lambda *_: {"researchNotes": [good, {**good, **wrong}]})
    errors = {c["name"]: c["reading"]["error"] for c in control.check()["connections"]}
    assert errors["Aladdin"].startswith("Aladdin sent an entry without an id or with a date")
    assert TrackerStore(control.dsn).entries() == [] and stand.mails == []


@needs_pg
def test_a_calendar_entry_that_cannot_be_read_is_not_stored(control, stand, monkeypatch):  # TC-38
    wrong = {**event("a", -8, "Company X", US, THEM), "start": {"dateTime": "12/18/2026 13:00"}}
    monkeypatch.setattr(Outlook, "_call", lambda *_, **__: {"value": [wrong]})
    page_now = control.check()
    assert "Outlook sent a calendar entry without an id or a time." in [c["reading"]["error"] for c in page_now["connections"]]
    assert page_now["meetings"] == []


def test_a_number_as_id_is_an_id(stand):  # TC-38
    stand.notes = [note(20417, 0, "Some", entities=[{"assetId": 7}])]
    [entry] = _aladdin(stand).entries(ON, ON)
    assert (entry.id, entry.codes[0].value) == ("20417", "7")


@needs_pg
def test_a_meeting_moves_with_its_merged_company(control, stand, db, x, y):  # noqa: F811  # TC-39
    stand.events = [event("a", -5, "Call on independence", US, THEM)]
    control.check()
    [m] = control.of("to_check")
    control("POST", f"/meetings/{m['id']}/assign", json={"company_uuid": y})
    with transaction(db) as session:
        move_rows(session, UUID(x), UUID(y))
    assert [m["company_uuid"] for m in control.of("missing")] == [x]


def _aladdin(stand: StandIn, **more) -> Aladdin:
    return Aladdin(Settings(**{**CONNECTED, **more}), Remote("Aladdin", stand.client()))


def test_the_calendar_is_read_page_by_page(stand):  # TC-21
    stand.events = [event(str(n), n, f"M{n}", US) for n in range(5)]
    outlook = Outlook(Settings(**CONNECTED), Remote("Outlook", stand.client()))
    assert [e.title for e in outlook.events(ON, ON + timedelta(days=9)).events] == [f"M{n}" for n in range(5)]
    assert {r.headers["authorization"] for r in stand.requests} == {"Bearer t"} and stand.scopes == ["https%3A%2F%2Fstand.in%2F.default"]


def test_a_cut_answer_is_read_again_in_halves(stand):  # TC-22
    stand.cap = 10
    stand.notes = [note(f"N{n}", -n, "Some") for n in range(37)]
    assert len(_aladdin(stand).entries(ON - timedelta(days=60), ON)) == 37
    stand.cap, stand.notes = 100, [note(f"N{n}", 0, "Some") for n in range(120)]
    with pytest.raises(RemoteError, match="ARP_ALADDIN_FILTER"):
        _aladdin(stand).entries(ON, ON)


def test_requests_look_as_blackrock_describes_them(stand):  # TC-23
    from arp.domains.stewardiq.tracker.aladdin import Code, NewEntry
    from arp.domains.stewardiq.tracker.outlook import Person

    stand.notes = [note("N1", -1, "A", customFields={"meeting_day": {"fieldDate": "2026-12-01"}})]
    notes = _aladdin(stand, aladdin_date_field="meeting_day", aladdin_filter=['note.note_category:"Engagement"'], aladdin_template_id="T1",
                     aladdin_permission_groups=["ESG"], aladdin_category="Engagement")
    [entry] = notes.entries(ON - timedelta(days=5), ON)
    assert (entry.day, entry.day_of_meeting) == ("2026-12-01", True)
    asked = stand.requests[-1]
    assert asked.headers["vnd.com.blackrock.api-key"] == "key" and asked.headers["vnd.com.blackrock.request-id"] and asked.headers["vnd.com.blackrock.origin-timestamp"]
    new = NewEntry(subject="S", text="T", day=WORKDAY, code=Code(kind="assetId", value="X1"), topics=["Climate"], others=[Person(name="J. Doe", email="j@x.example")])
    notes.create(new)
    assert {k: v for k, v in stand.notes[-1].items() if k not in ("id", "publishTime")} == {
        "subject": "S", "note": "T", "keywords": ["Climate"], "entities": [{"assetId": "X1"}], "selectedPermissionGroups": ["ESG"], "noteCategory": "Engagement",
        "templateId": "T1", "templateVersion": 1, "customFields": {"meeting_day": {"fieldDate": "2026-12-23"}}}
    engagements, stand.notes = _aladdin(stand, aladdin_api="engagements"), []
    engagements.create(new)
    assert {k: v for k, v in stand.notes[-1].items() if k not in ("id", "publishTime")} == {
        "subject": "S", "internalNote": "T", "engagementDate": "2026-12-23", "entity": {"assetId": "X1"}, "state": "STATE_PUBLISH",
        "engagementTopics": [{"engagementTopic": "Climate"}], "internalAttendees": [], "externalAttendees": ["J. Doe"], "selectedPermissionGroups": []}
    assert [e.day_of_meeting for e in engagements.entries(WORKDAY, WORKDAY)] == [True]


def test_errors_name_no_secret_and_no_answer(stand):  # TC-24
    with pytest.raises(RemoteError) as refused:
        _aladdin(stand, aladdin_client_secret="wrong").entries(ON, ON)
    assert str(refused.value) == "Aladdin refused the sign-in (HTTP 401)."
    stand.down = {"aladdin"}
    with pytest.raises(RemoteError) as down:
        _aladdin(stand).entries(ON, ON)
    assert "secret detail" not in str(down.value)


def test_a_control_that_starts_late_still_sends_three_reminders():  # TC-7
    held = Event(id="a", day="2026-10-01", start="", end="", title="", people=[])
    sent = [Reminder(step=n, at=f"2026-12-{d}T08:00:00", to="", lead=LEAD, state="sent") for n, d in ((1, "01"), (2, "08"), (3, "15"))]
    assert [next_step(Meeting(event=held, reminders=sent[:n]), 28, LEAD) for n in range(4)] == [
        (1, date(2026, 10, 8)), (2, date(2026, 12, 8)), (3, date(2026, 12, 15)), (4, date(2026, 12, 22))]


