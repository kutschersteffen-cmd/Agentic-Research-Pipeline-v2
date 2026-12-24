"""Spec engagement-desk, slice 6: one letter with its legal check, and letters to many companies from the first text to the replies."""

from __future__ import annotations

import io
import zipfile
from datetime import UTC, datetime, timedelta

import pytest
from docx import Document
from openpyxl import load_workbook

from arp.domains.stewardiq.case_studies.store import CaseStudies
from arp.domains.stewardiq.desk.campaign_facts import NOTHING_PUBLISHED, CompanyFacts, Finding
from arp.domains.stewardiq.desk.campaign_text import FindingEdit, LetterParts, letter_text
from arp.retrieval.registry_factory import get_document_content_store
from arp.stewardship.drafting import pressure_sentences
from tests.test_desk_standards import APPROVER, BY_PERSON, _fact, call  # noqa: F401
from tests.test_engagement_list import ANALYST, MONITOR, VIEWER, Y0, _add, _contact, _held, desk, x, y  # noqa: F401
from tests.test_stewardiq_war_room import _company, _engagement, _sql, client, db, needs_pg  # noqa: F401

DRAFTS = "/api/stewardship/drafts"
OTHER_APPROVER = {"Authorization": "Bearer t_approver2"}
TODAY = datetime.now(UTC).date()
LEGAL_FIRST = "Legal has to read this letter first."
CHECK = {"checked_by": "L. Counsel", "checked_on": TODAY.isoformat(), "note": "Fine as a question"}


def _seated(dsn: str, name: str, isin: str | None, country: str | None) -> str:
    company = _company(dsn, name, isin=isin)
    _sql(dsn, "UPDATE companies SET country = :c WHERE id = :u", c=country, u=company)
    return company


@pytest.fixture
def us(db):  # noqa: F811
    return _seated(db, "US Co", "US0000000001", "US")


# --- one letter ---


@pytest.fixture
def letter(call, client):  # noqa: F811
    """Starts an engagement of a company and writes a letter on it; gives calls on that letter."""

    def write(company: str, by=MONITOR, **more):
        engagement = call("POST", "/engagements", 201, company_uuid=company, purpose="change", goal="G", theme_id="transition",
                          until=f"{Y0 + 1}-06-30", lead="L")["engagement_id"]
        page = call("GET", f"/engagements/{engagement}")
        r = client.post(DRAFTS, headers=by, json={"company_id": page["company_id"], "issue_id": engagement, "text": "We welcome a call.", **more})
        assert r.status_code == 200, r.text

        def run(method: str, path: str = "", status: int = 200, user=MONITOR, **body):
            answer = client.request(method, f"{DRAFTS}/{r.json()['draft_id']}{path}", headers=user, json=body)
            assert answer.status_code == status, answer.text
            return answer.json()

        run.engagement, run.id = engagement, r.json()["draft_id"]
        return run

    return write


@needs_pg
def test_legal_reads_a_letter_to_a_us_company_first(db, letter, us):  # noqa: F811  # AC-87, 88, 89
    one = letter(us)
    assert one("POST", "/approve", 409, APPROVER)["detail"] == LEGAL_FIRST
    one("POST", "/legal-check", 422, **{**CHECK, "note": " "})
    one("POST", "/legal-check", 422, **{**CHECK, "checked_on": (TODAY + timedelta(days=1)).isoformat()})
    assert one("POST", "/legal-check", **CHECK)["legal_check"] == CHECK
    assert one("POST", "/approve", user=APPROVER)["status"] == "approved"
    changed = one("PUT", text="We expect an answer.")
    assert (changed["status"], changed["legal_check"]) == ("draft", None)
    one("POST", "/legal-check", **CHECK)
    assert one("PUT", subject="Another subject")["legal_check"] is None


@needs_pg
@pytest.mark.parametrize(("isin", "country", "needed"), [
    (None, None, True), ("US0000000001", "Ireland", True), (None, "United States", True), ("DE0000000001", None, False), (None, "DE", False)])
def test_which_companies_need_the_check(db, letter, isin, country, needed):  # noqa: F811  # AC-127, 168
    one = letter(_seated(db, "Company Q", isin, country))
    one("POST", "/approve", 409 if needed else 200, APPROVER)


@needs_pg
def test_an_author_does_not_approve(db, letter, us):  # noqa: F811  # AC-90
    letter(us, by=APPROVER)("POST", "/approve", 403, APPROVER)  # also where Legal has to read it


@needs_pg
def test_only_the_letter_that_was_read_is_approved(db, letter, x):  # noqa: F811
    one = letter(x, recipient="Chair")
    one("PUT", recipient="CEO")
    one("POST", "/approve", 409, APPROVER, version=1)
    assert one("POST", "/approve", user=APPROVER, version=2)["status"] == "approved"


@needs_pg
def test_a_sentence_with_pressure_needs_a_reason(db, letter, x):  # noqa: F811
    threat = "Unless you act we will vote against the board."
    one = letter(x, text=f"We welcome a call. {threat}")
    one("POST", "/approve", 422, APPROVER)
    one("PUT", kept={threat: "Agreed with the head of stewardship"})
    one("POST", "/approve", user=APPROVER)


@needs_pg
def test_a_letter_marked_as_sent_is_a_contact(db, call, client, letter, x):  # noqa: F811  # AC-91
    one = letter(x, recipient="Chair of the board", subject="Our question")
    one("POST", "/approve", user=APPROVER)
    one("POST", "/sent", 422, sent_on=(TODAY + timedelta(days=1)).isoformat())
    assert one("POST", "/sent", sent_on=TODAY.isoformat())["status"] == "sent"
    page = call("GET", f"/engagements/{one.engagement}")
    assert page["next_step"] == {"text": "Check for a reply", "due": (TODAY + timedelta(days=60)).isoformat()}
    [contact] = [e for e in page["events"] if e["contact_id"]]
    assert (contact["kind"], contact["title"], contact["at"], page["step"]) == ("letter", "Our question", TODAY.isoformat(), "Contacted")
    assert _causes(db, one.engagement)[-1] == "Our question"
    one("PUT", status=422, text="Changed")


@needs_pg
def test_a_letter_sent_back_waits_for_its_author(db, client, letter, x):  # noqa: F811
    one = letter(x)
    waiting = lambda: [i["ref"] for i in client.get("/api/stewardship/review-queue", headers=APPROVER).json()["items"]]  # noqa: E731
    assert waiting() == [one.id]
    one("POST", "/send-back", 422, APPROVER, reason=" ")
    one("POST", "/send-back", 403, ANALYST, reason="Too long")
    assert one("POST", "/send-back", user=APPROVER, reason="Too long")["sent_back"] == {"reason": "Too long", "by": "approver1"}
    assert waiting() == []
    assert one("PUT", text="Shorter.")["sent_back"] is None
    assert waiting() == [one.id]


@needs_pg
def test_an_old_version_of_a_letter_is_refused(db, letter, x):  # noqa: F811
    one = letter(x)
    assert one("PUT", text="A", version=1)["version"] == 2
    one("PUT", status=409, text="B", version=1)
    assert one("PUT", text="C")["text"] == "C"


@needs_pg
def test_the_file_of_a_letter_says_draft_until_it_is_approved(db, client, letter, x):  # noqa: F811
    one = letter(x, recipient="Chair", subject="Our question")

    def lines() -> list[str]:
        r = client.get(f"{DRAFTS}/{one.id}/file", headers=VIEWER)
        return [p.text for p in Document(io.BytesIO(r.content)).paragraphs]

    assert lines()[:2] == ["Draft", "Chair\nCompany X"]
    one("POST", "/approve", user=APPROVER)
    assert lines()[0] == "Chair\nCompany X" and lines()[-2:] == ["Our question", "We welcome a call."]


@needs_pg
def test_the_older_route_does_not_go_around_legal(db, call, client, letter, us, x):  # noqa: F811
    for company, status in ((us, 409), (x, 200)):
        page = call("GET", f"/engagements/{letter(company).engagement}")
        r = client.post(f"/api/engagement/records/{page['company_id']}/issues/{page['engagement_id']}/log-outreach-sent",
                        headers=MONITOR, json={"summary": "S"})
        assert r.status_code == status, r.text


@needs_pg
def test_the_list_says_what_a_letter_still_needs(db, client, letter, us):  # noqa: F811
    one = letter(us, text="Thank you. Unless the board acts, we will vote against.")
    [draft] = client.get(DRAFTS, headers=VIEWER, params={"issue_id": one.engagement}).json()["drafts"]
    assert (draft["legal"], [p["sentence"] for p in draft["pressure"]]) == ("needed", ["Unless the board acts, we will vote against."])
    assert client.get(DRAFTS, headers=VIEWER, params={"issue_id": "none"}).json() == {"drafts": []}


def test_a_sentence_with_pressure_is_found_at_its_place():
    text = "Dear Chair,\n We ask. We will escalate this! Thanks"
    [found] = pressure_sentences(text)
    assert text[found["start"]:found["end"]] == found["sentence"] == "We will escalate this!"


# --- the words of a letter ---


def test_a_letter_puts_each_finding_under_its_passage():
    findings = [Finding(key="a", passage="t1", expectation="E1.", found="38 %", source="Report, page 2", request="R1."),
                Finding(key="b", passage="t1", expectation="E2.", found=None, source=None, request=None),
                Finding(key="c", passage="t2", expectation="E3.", found=NOTHING_PUBLISHED, source=None, request="R3.")]
    parts = LetterParts(kind="themes", common_text="Dear {company}, {count} points, {held}.", own_text="PS", signed_by="A. Lead",
                        passages=[("t1", "One", "We expect: E1.\nWe expect: E2."), ("t2", "Two", "We expect: E3.")],
                        facts=CompanyFacts(company="X", findings=findings, held_eur=12_340_000), edits={"b": FindingEdit(left_out=True)})
    assert letter_text(parts).split("\n\n") == [
        "Dear X, 2 points, EUR 12.3 million.", "One", "We expect: E2.", "We expect: E1.\nWe found: 38 % (source: Report, page 2)\nWe ask you for this: R1.",
        "Two", f"We expect: E3.\n{NOTHING_PUBLISHED}\nWe ask you for this: R3.", "PS", "Kind regards\nA. Lead"]
    assert "12.3" not in letter_text(parts, with_held=False)


# --- letters to many ---


def _waiting(client, user) -> list[tuple]:  # noqa: F811
    lines = client.get("/api/engagement/desk/today", headers=user).json()["waiting"]
    return [(w["action"], w["engagement_id"] or w["campaign_id"]) for w in lines]


@needs_pg
def test_today_shows_the_letters_that_wait(db, client, desk, letter, letters, us, x):  # noqa: F811
    first, second = letter(us), letter(x)
    assert sorted(_waiting(client, APPROVER)) == sorted([("Record check", first.engagement), ("Read letter", second.engagement)])
    assert _waiting(client, MONITOR) == [("Record check", first.engagement)]  # the author does not read it
    first("POST", "/legal-check", **CHECK)
    second("POST", "/send-back", user=APPROVER, reason="Shorter")
    assert _waiting(client, MONITOR) == [("Read letter", second.engagement)]  # sent back to its author
    _add(desk, x)
    many = letters("themes")
    _recipients(many, x)
    assert _waiting(client, APPROVER) == [("Read letter", first.engagement)]
    many("POST", "/review")
    campaign = many.path.removeprefix("/campaigns/")
    assert sorted(_waiting(client, APPROVER)) == sorted([("Read letter", first.engagement), ("Read letter", campaign)])
    many("POST", "/send-back", user=APPROVER, reason="Shorter")
    assert ("Read letter", campaign) in _waiting(client, MONITOR) and ("Read letter", campaign) not in _waiting(client, APPROVER)


@pytest.fixture
def inbox(client):  # noqa: F811
    yield client
    get_document_content_store.cache_clear()  # the Inbox opens it on a database that is dropped after this module


@needs_pg
def test_today_shows_a_letter_that_was_sent_back_in_the_inbox_to_its_author(inbox, client, letter, x):  # noqa: F811
    one = letter(x)
    task = f"steward:outreach_draft:{one.id}"
    part = inbox.get("/api/inbox/part", headers=APPROVER, params={"task": task}).json()
    r = inbox.post("/api/inbox/decisions", headers=APPROVER, json={"task": task, "key": "-", "verb": "send_back", "etag": part["etag"], "reason": "Shorter"})
    assert r.status_code == 200, r.text
    assert _waiting(client, APPROVER) == [] and _waiting(client, MONITOR) == [("Read letter", one.engagement)]
    one("PUT", text="We welcome a short call.")
    assert _waiting(client, APPROVER) == [("Read letter", one.engagement)] and _waiting(client, MONITOR) == []


def _vote(dsn: str, item: str, company: str, year: int, reason: str, source="test", against=True) -> None:
    _sql(dsn, """INSERT INTO vote_meetings (source, meeting_id, company_uuid, meeting_date) VALUES (:s, :m, :c, :d)
                 ON CONFLICT DO NOTHING""", s=source, m=f"m_{company}_{source}", c=company, d=f"{year}-05-12T00:00:00+00:00")
    _sql(dsn, "INSERT INTO vote_items (source, item_id, meeting_id, item_number, description) VALUES (:s, :i, :m, '1', 'Elect A')",
         s=source, i=item, m=f"m_{company}_{source}")
    _sql(dsn, """INSERT INTO vote_decisions (source, decision_id, item_id, vote, against_management, rationale)
                 VALUES (:s, :i, :i, 'AGAINST', :a, :r)""", s=source, i=item, a=against, r=reason)


@pytest.fixture
def letters(call):  # noqa: F811
    """Starts a campaign; gives calls on it that keep the version."""

    def start(kind: str, year: int = Y0):
        path = f"/campaigns/{call('POST', '/campaigns', 201, name='First letters', kind=kind, year=year)['id']}"

        def run(method: str = "GET", sub: str = "", status: int = 200, user=MONITOR, **body):
            if method != "GET" and sub not in ("/send-back", "/sent", "/reply", "/remind"):
                body = {"version": call("GET", path)["version"], **body}
            return call(method, f"{path}{sub}", status, user, **body)

        run.path = path
        run.text = lambda company, user=MONITOR: call("GET", f"{path}/letters/{company}", 200, user)["text"]
        return run

    return start


def _causes(dsn: str, engagement: str) -> list[str]:
    """Why each stored version of the case study was kept; read without the page, which would store a missing one."""
    return [v["cause"] for v in (CaseStudies(dsn, None).version_repo.get(engagement) or {"versions": []})["versions"]]


def _of(page: dict, company: str) -> dict:
    return next(letter for letter in page["letters"] if letter["company_uuid"] == company)


def _recipients(run, *companies: str) -> dict:
    return run("PUT", letters=[{"company_uuid": c, "recipient": "Chair", "ticked": True} for c in companies])


def _approved(run) -> dict:
    page = run("POST", "/review")
    parts = ["common", *(p["key"] for p in page["passages"] if p["text"]), *(letter["company_uuid"] for letter in page["letters"] if letter["to_read"])]
    run("POST", "/read", user=APPROVER, parts=parts)
    return run("POST", "/approve", user=APPROVER)


@needs_pg
def test_letters_after_votes_name_the_exact_reasons(db, call, letters, x, y):  # noqa: F811  # AC-92
    independence, buyback = "1.1.9 The board is not independent enough.", "4.3.5 The size of the buyback is too large."
    _vote(db, "v1", x, Y0 - 1, independence)
    _vote(db, "v2", x, Y0 - 1, buyback)
    _vote(db, "v3", y, Y0 - 1, "Fine", against=False)
    _vote(db, "v4", y, Y0 - 1, "", source="npx_urth_demo")  # the votes of another investor
    run = letters("votes", Y0 - 1)
    page = run()
    [mine] = page["letters"]
    assert (mine["company_uuid"], mine["ticked"], mine["reasons"]) == (x, True, [independence, buyback])
    assert len(mine["keys"]) == 2 == len(page["passages"]) and all(p["text"] for p in page["passages"])
    assert "Elect A" in run.text(x) and buyback in run.text(x)
    run("GET", f"/letters/{y}", 404)
    call("POST", "/campaigns", 422, name="N", kind="votes", year=2001)


@needs_pg
def test_a_guideline_that_says_how_we_decide_is_no_demand(db, letters, x):  # noqa: F811
    _vote(db, "v1", x, Y0 - 1, "Something no guideline covers")
    _sql(db, "UPDATE vote_items SET description = 'Approve the merger', categories = '{}'")
    text = letters("votes", Y0 - 1).text(x)
    assert "How we decide: Transactions are judged case by case." in text and "Speak with us" in text
    assert "We expect" not in text and "Meet this" not in text


@needs_pg
def test_letters_on_themes_tick_who_had_no_contact(db, call, desk, letters, x, y):  # noqa: F811  # AC-93, 94, 128
    _add(desk, x)
    _add(desk, y, version=1)
    _engagement(db, "e1", "c1", x, theme="ai", status="open")
    _contact(db, "a1", "e1", "call", TODAY.isoformat())
    run = letters("themes")
    page = run()
    assert (_of(page, x)["ticked"], _of(page, y)["ticked"], _of(page, y)["state"]) == (False, True, "recipient_missing")
    assert run("POST", "/review", 409)["detail"] == "Some letters are not ready."
    call("POST", "/campaigns", 422, name="N", kind="themes", year=2001)


@needs_pg
def test_a_theme_letter_says_what_falls_short(db, call, desk, letters, x, y):  # noqa: F811  # AC-167
    _add(desk, x)
    _add(desk, y, version=1)
    _fact(db, x, 38)
    call("POST", "/expectations", 201, text="Half of the energy is renewable", theme_id="transition", objective="{company} publishes a plan",
         rule={"fact": "women_board", "op": "at_least", "value": 50})
    call("POST", "/expectations", 201, text="A person looks at this", theme_id="transition", manual=BY_PERSON)
    run = letters("themes")
    page = run()
    low, none = ({f["expectation"]: f for f in _of(page, c)["findings"]} for c in (x, y))
    rule, by_person, shipped = "Half of the energy is renewable", "A person looks at this", next(k for k in low if "2030" in k)
    assert (low[rule]["found"], low[rule]["request"]) == ("38 %", "Company X publishes a plan")
    assert (none[rule]["found"], none[rule]["request"]) == (NOTHING_PUBLISHED, "Company Y publishes a plan")
    assert low[shipped]["found"] is None and low[by_person]["found"] is None  # nobody looked, so the letter claims nothing
    _fact(db, y, 60, field="women_board2")
    assert "38 %" in run.text(x) and "38 %" not in run.text(y)


@needs_pg
def test_what_a_letter_still_needs(db, desk, letters, us, x):  # noqa: F811  # AC-95
    _add(desk, us)
    _add(desk, x, themes=("individual",), version=1, individual_theme="Dam safety")
    run = letters("themes")
    page = _recipients(run, us, x)
    assert (_of(page, us)["state"], _of(page, x)["state"], _of(page, x)["reasons"]) == ("legal", "own_text", ["Dam safety"])
    page = run("PUT", letters=[{"company_uuid": x, "own_text": "Please tell us about the dam."}])
    assert (_of(page, x)["state"], _of(page, x)["to_read"]) == ("ready", True)
    page = run("POST", "/legal-check", company_uuid=us, **CHECK)
    assert (_of(page, us)["state"], _of(page, us)["legal_check"]) == ("ready", CHECK)
    page = run("PUT", common_text="Dear {company},")
    assert (_of(page, us)["state"], _of(page, us)["legal_check"]) == ("legal", None)
    run("PUT", status=422, letters=[{"company_uuid": us, "findings": [{"key": "none", "left_out": True}]}])
    run("PUT", status=422, passages=[{"key": "none", "text": "T"}])


@needs_pg
def test_leaving_out_the_only_finding_needs_own_words(db, desk, letters, x):  # noqa: F811
    _add(desk, x)
    run = letters("themes")
    [finding] = _of(_recipients(run, x), x)["findings"]
    page = run("PUT", letters=[{"company_uuid": x, "findings": [{"key": finding["key"], "left_out": True}]}])
    assert (_of(page, x)["state"], _of(page, x)["findings"][0]["left_out"]) == ("own_text", True)
    page = run("PUT", letters=[{"company_uuid": x, "findings": [{"key": finding["key"], "left_out": False, "found": "No target"}]}])
    assert (_of(page, x)["state"], _of(page, x)["findings"][0]["found"], _of(page, x)["findings"][0]["changed"]) == ("ready", "No target", True)
    page = run("PUT", letters=[{"company_uuid": x, "findings": [{"key": finding["key"], "found": None}]}])
    assert not _of(page, x)["to_read"]


@needs_pg
def test_every_text_is_read_before_the_approval(db, desk, letters, x, y):  # noqa: F811  # AC-96, 97
    _add(desk, x, themes=("transition", "ai"))
    _add(desk, y, version=1)
    run = letters("themes")
    _recipients(run, x, y)
    run("POST", "/read", 409, APPROVER, parts=["common"])
    run("POST", "/review")
    run("POST", "/read", 403, ANALYST, parts=["common"])
    run("POST", "/read", user=APPROVER, parts=["common", "transition"])
    assert run("POST", "/approve", 409, APPROVER)["detail"] == "Read every text first."
    run("POST", "/approve", 403)
    run("POST", "/read", user=APPROVER, parts=["ai"])
    assert run("POST", "/approve", user=APPROVER)["state"] == "approved"
    page = run("PUT", passages=[{"key": "ai", "text": "Other words"}])
    assert (page["state"], page["common_read_by"]) == ("draft", "approver1")
    assert {p["key"]: p["read_by"] for p in page["passages"]} == {"transition": "approver1", "ai": None}


@needs_pg
def test_letters_about_votes_open_when_their_company_is_gone(db, letters, x):  # noqa: F811
    _vote(db, "i1", x, Y0 - 1, "Board")
    run, gone = letters("votes", Y0 - 1), "00000000-0000-0000-0000-0000000000aa"
    _sql(db, f"UPDATE app_documents SET payload = replace(payload::text, '{x}', '{gone}')::jsonb WHERE namespace LIKE '%campaign%'")
    assert run()["letters"] == []
    run("GET", f"/letters/{gone}", 404)
    run("PUT", status=422, letters=[{"company_uuid": gone, "recipient": "C"}])


@needs_pg
def test_a_change_can_answer_with_the_changed_letters_only(db, call, desk, letters, us, x, y):  # noqa: F811
    """Taken into what the page had before, the answer gives the whole campaign as it is now."""
    for n, company in enumerate((us, x, y)):
        _add(desk, company, version=n)
    run = letters("themes")
    page = run("PUT", common_text="Dear {company}", letters=[{"company_uuid": c, "recipient": "Chair", "own_text": "Hello."} for c in (us, x, y)])

    def change(method: str, sub: str, companies: list[str], user=MONITOR, **body) -> None:
        nonlocal page
        answer = run(method, f"{sub}?changed_only=true", user=user, **body)
        assert sorted(letter["company_uuid"] for letter in answer["letters"]) == sorted(companies)
        now = {letter["company_uuid"]: letter for letter in answer["letters"]}
        page = answer | {"letters": [now.get(letter["company_uuid"], letter) for letter in page["letters"]]}
        whole = run(user=user)
        assert page | {"letters": sorted(page["letters"], key=str)} == whole | {"letters": sorted(whole["letters"], key=str)}

    change("PUT", "", [x], letters=[{"company_uuid": x, "recipient": "Board"}])
    change("PUT", "", [], name="Second letters")
    change("PUT", "", [us, x, y], passages=[{"key": page["passages"][0]["key"], "text": "We expect a plan."}])
    change("POST", "/legal-check", [us], company_uuid=us, checked_by="Legal", checked_on=f"{Y0}-01-05", note="Fine")
    change("POST", "/review", [us, x, y])
    change("POST", "/read", [y], APPROVER, parts=["common", y])
    change("PUT", "", [us, x, y], letters=[{"company_uuid": x, "recipient": "Chair"}])  # back to draft: all follow the record again


@needs_pg
def test_an_approver_who_changed_a_text_does_not_approve(db, desk, letters, x):  # noqa: F811
    _add(desk, x)
    run = letters("themes")
    _recipients(run, x)
    run("PUT", user=APPROVER, common_text="Dear all,")
    page = run("POST", "/review")
    assert page["may_approve"] is False
    run("POST", "/read", 403, APPROVER, parts=["common"])
    run("POST", "/read", user=OTHER_APPROVER, parts=["common", "transition"])
    run("POST", "/approve", 403, APPROVER)
    run("POST", "/approve", user=OTHER_APPROVER)


@needs_pg
def test_the_reader_approves_the_facts_that_were_read(db, call, desk, letters, x):  # noqa: F811
    _add(desk, x)
    _fact(db, x, 38)
    rule = {"fact": "women_board", "op": "at_least", "value": 50}
    call("POST", "/expectations", 201, text="Half", theme_id="transition", objective="O", rule=rule)
    run = letters("themes")
    _recipients(run, x)
    run("POST", "/review")
    before = run.text(x)
    _sql(db, "UPDATE company_facts SET value = '45', canonical_value = 45")
    assert run.text(x) == before and "38 %" in before
    run("POST", "/send-back", 422, APPROVER, reason=" ")  # AC-147
    page = run("POST", "/send-back", user=APPROVER, reason="Too harsh")
    assert (page["state"], page["send_back_reason"]) == ("draft", "Too harsh") and "45 %" in run.text(x)
    run("POST", "/send-back", 409, APPROVER, reason="Again")


@needs_pg
def test_sending_opens_an_engagement_and_follows_the_reply(db, call, client, desk, letters, x, y):  # noqa: F811  # AC-98, 99, 146
    _add(desk, x, themes=("transition", "ai"), lead="A. Lead")
    _add(desk, y, version=1)
    run = letters("themes")
    _recipients(run, x, y)
    run("POST", "/sent", 409, sent_on=TODAY.isoformat())
    _approved(run)
    run("POST", "/sent", 422, sent_on=(TODAY + timedelta(days=1)).isoformat())
    page = run("POST", "/sent", sent_on=TODAY.isoformat())
    assert (page["state"], page["sent_on"], {letter["reply"] for letter in page["letters"]}) == ("sent", TODAY.isoformat(), {"waiting"})
    mine = [e for e in call("GET", "/engagements")["engagements"] if e["company_uuid"] == x]
    assert {(e["theme_id"], e["goal"], e["lead"], e["purpose"], e["step"]) for e in mine} == {
        ("transition", None, "A. Lead", "change", "Contacted"), ("ai", None, "A. Lead", "change", "Contacted")}
    listed = next(c for c in desk("GET", f"/{Y0}").json()["companies"] if c["company_uuid"] == x)
    assert (listed["state"], listed["contacts"][str(Y0)]) == ("written", 1)  # one letter on two themes is one contact
    assert all(_causes(db, e["engagement_id"])[-1] == page["subject"] for e in mine)
    run("PUT", status=409, common_text="Late")
    run("POST", "/sent", 409, sent_on=TODAY.isoformat())

    _contact(db, "a1", mine[0]["engagement_id"], "email", TODAY.isoformat(), '{"answered": true}')
    assert (_of(run(), x)["reply"], _of(run(), x)["replied_on"]) == ("answered", TODAY.isoformat())
    [row] = call("GET", "/campaigns")["campaigns"]
    assert (row["state"], row["letters"], row["answered"]) == ("sent", 2, 1)
    again = call("GET", f"/campaigns/{run('POST', '/remind', 201)['id']}")
    assert (again["state"], [(c["company_uuid"], c["ticked"], c["recipient"]) for c in again["letters"]]) == ("draft", [(y, True, "Chair")])
    assert _of(run("POST", "/reply", company_uuid=y, reply="address_not_valid"), y)["reply"] == "address_not_valid"
    run("POST", "/remind", 409)


@needs_pg
def test_letters_after_votes_go_to_the_theme_of_the_guideline(db, call, letters, x):  # noqa: F811
    _vote(db, "v1", x, Y0 - 1, "1.1.9 The board is not independent enough.")
    run = letters("votes", Y0 - 1)
    _recipients(run, x)
    _approved(run)
    run("POST", "/sent", sent_on=TODAY.isoformat())
    assert [e["theme_id"] for e in call("GET", "/engagements")["engagements"]] == ["corporate_governance"]


@needs_pg
def test_what_we_hold_is_only_for_those_who_may_see_it(db, call, client, desk, letters, x, y):  # noqa: F811  # AC-145
    _add(desk, x)
    run = letters("themes")
    _recipients(run, x)
    run("PUT", common_text="We hold {held} of {company}.")
    run("POST", "/review", 422, ANALYST)
    run("POST", "/review", 422)  # nothing is held today
    _held(db, x, 12_340_000)
    run("POST", "/review")
    assert "EUR 12.3 million" in run.text(x) and "12.3" not in run.text(x, ANALYST)
    assert client.get(f"/api/engagement/desk{run.path}/file", headers=ANALYST).status_code == 403


@needs_pg
def test_one_file_per_company_names_only_that_company(db, client, desk, letters, x, y):  # noqa: F811  # AC-100
    _add(desk, x)
    _add(desk, y, version=1)
    run = letters("themes")
    _recipients(run, x, y)

    def file(**params):
        r = client.get(f"/api/engagement/desk{run.path}/file", headers=VIEWER, params=params)
        assert r.status_code == 200, r.text
        return io.BytesIO(r.content)

    archive = zipfile.ZipFile(file(format="docx"))
    texts = ["\n".join(p.text for p in Document(io.BytesIO(archive.read(n))).paragraphs) for n in archive.namelist()]
    assert archive.namelist() == ["001 Company X.docx", "002 Company Y.docx"]
    assert ["Company X" in t for t in texts] == [True, False] and ["Company Y" in t for t in texts] == [False, True]
    assert all(t.startswith("Draft") for t in texts)
    together = "\n".join(p.text for p in Document(file(format="docx", each="false")).paragraphs)
    assert "Company X" in together and "Company Y" in together
    rows = list(load_workbook(file(format="xlsx")).active.values)
    assert [r[0] for r in rows] == ["Company", "Company X", "Company Y"] and rows[1][3] == "Ready"
