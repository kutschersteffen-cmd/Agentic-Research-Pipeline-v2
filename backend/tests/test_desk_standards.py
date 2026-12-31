"""Spec engagement-desk, slice 4: guidelines, expectations and which company meets them, themes and settings."""

from __future__ import annotations

import io
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

import pytest
from docx import Document

from arp.db import models as m
from arp.db.companies import merge
from arp.db.session import transaction
from arp.domains.stewardiq.desk.expectation_results import is_due, meets, result_of
from arp.domains.stewardiq.desk.expectations import FactRule, ManualCheck, RecordedCheck, StoredExpectation
from arp.domains.stewardiq.desk.voting_guidelines import _guideline, _without_ids, theme_of_issue
from arp.stewardship.config_store import PolicyStore
from tests.test_company_stewardship import BASE as COMPANIES
from tests.test_engagement_list import ANALYST, MONITOR, VIEWER, Y0, _add, _contact, _held, desk, x, y  # noqa: F401
from tests.test_stewardiq_war_room import _company, _engagement, _sql, client, db, needs_pg  # noqa: F401

DESK = "/api/engagement/desk"
APPROVER = {"Authorization": "Bearer t_approver1"}
TODAY = datetime.now(UTC).date()
AT_LEAST_50 = {"fact": "women_board", "op": "at_least", "value": 50}
BY_PERSON = {"who": "Lead", "every": "year"}


@pytest.fixture
def call(desk, client):  # noqa: F811
    """Calls below `/api/engagement/desk` as `monitor1` unless another user is named; the answer, checked for its status."""

    def run(method: str, path: str, status: int = 200, user=MONITOR, **body):
        r = client.request(method, f"{DESK}{path}", headers=user, **({"json": body} if body else {}))
        assert r.status_code == status, r.text
        return r.json() if r.content else None

    return run


def _fact(dsn: str, company: str, value, *, field="women_board", kind="number", unit="%", status="approved", basis="", year=2025) -> None:
    number = value if isinstance(value, int | float) and not isinstance(value, bool) else None
    with transaction(dsn) as s:
        if s.get(m.Field, field) is None:
            s.add(m.Field(field_id=field, kind=m.FieldKind.EXTRACTED))
            s.add(m.FieldDefinition(field_id=field, version=1, name="Women on the board", data_type=kind, unit=unit, definition={}))
        same = dict(company_id=UUID(company), field_id=field, period_end=date(year, 12, 31), basis=basis, value=value,
                    canonical_value=number, canonical_unit=unit if number is not None else None)
        obs = m.FieldObservation(**same, field_version=1, source_kind=m.SourceKind.EXTRACTION, value_state=m.ValueState.FOUND, unit=unit)
        s.add(obs)
        s.flush()
        s.add(m.CompanyFact(**same, status=m.FactStatus(status), observation_id=obs.id))


def _meeting(dsn: str, meeting: str, company: str, day: str, trace: str) -> None:
    """A meeting whose items the shipped house policy checked with this trace."""
    _sql(dsn, "INSERT INTO vote_meetings (source, meeting_id, company_id, company_uuid, meeting_date) VALUES ('test', :m, :s, :c, :d)",
         m=meeting, s=f"stw_{company}", c=company, d=day)
    _sql(dsn, "INSERT INTO vote_items (source, item_id, meeting_id) VALUES ('test', :m, :m)", m=meeting)
    _sql(dsn, """INSERT INTO vote_recommendations (rec_id, item_id, meeting_id, policy_version, item_kind, policy_direction, final_direction,
                     status, trace, evaluated_by, created_at, updated_at)
                 VALUES (:m, :m, :m, 0, 'other', 'FOR', 'FOR', 'proposed', CAST(:t AS jsonb), 'test', now(), now())""", m=meeting, t=trace)


def _expect(call, **more) -> dict:
    return call("POST", "/expectations", 201, **{"text": "Half of the board are women", "theme_id": "corporate_governance", **more})


def _companies(call, expectation: dict) -> dict[str, dict]:
    return {c["company_uuid"]: c for c in call("GET", f"/expectations/{expectation['id']}/companies")}


def _one(call, expectation: dict) -> dict:
    return next(e for e in call("GET", "/guidelines")["expectations"] if e["id"] == expectation["id"])


# --- guidelines and expectations ---


def test_a_bracket_with_the_id_of_a_position_leaves_the_guideline_text():  # ten-small-ux-findings AC-45
    ids = {"stewardship.engagement_escalation"}
    assert _without_ids("A vote follows only via the escalation ladder (stewardship.engagement_escalation).", ids) == "A vote follows only via the escalation ladder."
    assert _without_ids("Vote against (see gov.unknown) if late (30 days) (gov.unknown).", ids) == "Vote against (see gov.unknown) if late (30 days) (gov.unknown)."


def test_the_shipped_house_policy_keeps_its_ids_and_standards_shows_the_text_without_them():  # ten-small-ux-findings AC-44, AC-76
    import json
    from pathlib import Path

    import arp.stewardship

    draft = json.loads((Path(arp.stewardship.__file__).parent / "data" / "house_voting_policy_draft.json").read_text(encoding="utf-8"))
    ids = {p["issue_id"] for p in draft["positions"]}
    nature = next(p for p in draft["positions"] if p["rationale"].startswith("Nature laggards"))
    assert nature["rationale"].endswith("(stewardship.engagement_escalation).")  # the stored policy stays as it is
    shown = _guideline(nature, [], {}, ids).text
    assert shown.endswith("only via the escalation ladder.") and "stewardship.engagement_escalation" not in shown


@needs_pg
def test_an_empty_database_starts_with_seven_expectations(db, call):  # noqa: F811  # AC-66
    shipped = call("GET", "/guidelines")["expectations"]
    assert len(shipped) == 7 and all(e["theme_id"] and e["rule"] is e["manual"] is e["not_met"] is e["checked_with"] is None for e in shipped)
    call("POST", f"/expectations/{shipped[0]['id']}/remove", 204, version=1)
    assert len(call("GET", "/guidelines")["expectations"]) == 6


@needs_pg
def test_voting_guidelines_have_the_theme_of_their_issue(db, call):  # noqa: F811  # AC-124
    page = call("GET", "/guidelines", user=VIEWER)
    themes = {g["id"]: g["theme_id"] for g in page["voting"]}
    facts = {g["id"]: g["checked_with"] for g in page["voting"]}
    assert (facts["board.attendance"], facts["climate.targets"]) == ("attendance_pct", None)
    assert len(themes) == len(PolicyStore(db).content("voting_guidelines", 0)["positions"])
    for part, theme in (("climate.", "transition"), ("nature.", "nature"), ("audit.", None)):
        assert {t for i, t in themes.items() if i.startswith(part)} == {theme}
    assert (page["held"], page["policy"]["version"], {g["not_met"] for g in page["voting"]}) == (None, 0, {None})


def test_the_more_exact_issue_wins():
    assert [theme_of_issue(i) for i in ("gov.tax_transparency", "gov.controversy_accountability", "gov.other", "general.x")] == [
        "financial_matters", "norm_violations", "corporate_governance", None]


@needs_pg
def test_not_met_counts_held_companies_objected_to_at_their_newest_checked_meeting(db, call, x, y):  # noqa: F811
    _held(db, x, 1)
    issue = call("GET", "/guidelines")["voting"][0]["id"]
    trace = '[{{"issue_id": "{}", "outcome": "{}", "result": "against"}}]'
    for meeting, company, day, outcome in (("m1", x, "2024-05-01", "fired"), ("m2", x, "2025-05-01", "passed"), ("m3", y, "2025-05-01", "fired")):
        _sql(db, "INSERT INTO stw_companies (source, company_id, name) VALUES ('test', :c, :c) ON CONFLICT DO NOTHING", c=f"stw_{company}")
        _meeting(db, meeting, company, day, trace.format(issue, outcome))
    shown = lambda: next(g["not_met"] for g in call("GET", "/guidelines")["voting"] if g["id"] == issue)  # noqa: E731
    assert shown() == 0
    _held(db, y, 1)
    assert shown() == 1


@needs_pg
def test_every_edit_is_a_version(db, call):  # noqa: F811  # AC-68
    e = _expect(call)
    e = call("PUT", f"/expectations/{e['id']}", text="Second", version=1)
    call("PUT", f"/expectations/{e['id']}", 409, text="Late", version=1)
    e = call("PUT", f"/expectations/{e['id']}", user=ANALYST, text="Third", version=2, what_changed="Shorter")
    assert [(v["version"], v["text"], v["what_changed"], v["by"]) for v in e["versions"]] == [
        (1, "Half of the board are women", "First version", "monitor1"), (2, "Second", "Text, Theme", "monitor1"), (3, "Third", "Shorter", "analyst1")]


@needs_pg
def test_a_voting_guideline_cannot_be_changed_here(db, call):  # noqa: F811  # AC-69
    voting = call("GET", "/guidelines")["voting"][0]["id"]
    call("PUT", f"/expectations/{voting}", 404, text="Mine", version=1)


@needs_pg
def test_a_rule_must_fit_its_fact(db, call, x):  # noqa: F811
    _fact(db, x, 40)
    _fact(db, x, True, field="target", kind="boolean", unit=None)
    assert [(f["fact"], f["unit"], f["type"], f["companies"]) for f in call("GET", "/facts") if f["companies"]] == [
        ("target", None, "yes_no", 1), ("women_board", "%", "number", 1)]
    for rule in ({"fact": "nothing", "op": "exists"}, {**AT_LEAST_50, "value": "many"}, {**AT_LEAST_50, "value": True},
                 {"fact": "target", "op": "at_least", "value": 1}, {"fact": "women_board", "op": "at_least"}, {**AT_LEAST_50, "op": "exists"}):
        call("POST", "/expectations", 422, text="T", rule=rule)
    call("POST", "/expectations", 422, text="T", rule=AT_LEAST_50, manual=BY_PERSON)
    assert _expect(call, rule={"fact": "target", "op": "is", "value": True})["checked_with"] == "Women on the board"


# --- which company meets it ---


@needs_pg
def test_a_limit_judges_only_values_in_its_unit(db, call, x, y):  # noqa: F811
    for company, unit in ((x, "EUR"), (y, "USD")):
        _held(db, company, 1)
        _fact(db, company, 100, field="capex", unit=unit)
    rule = {"fact": "capex", "op": "at_least", "value": 150}
    fact = next(f for f in call("GET", "/facts") if f["fact"] == "capex")
    assert (fact["unit"], fact["units"]) == (None, ["EUR", "USD"])
    call("POST", "/expectations", 422, text="T", rule=rule)
    call("POST", "/expectations/try", 422, rule={**rule, "unit": "GBP"})
    e = _expect(call, rule={**rule, "unit": "EUR"})
    found = _companies(call, e)
    assert [(found[c]["result"], found[c]["value"], found[c]["unit"]) for c in (x, y)] == [("not_met", 100, "EUR"), ("not_checked", 100, "USD")]
    check = {"result": "met", "found": "170 in EUR", "checked_on": TODAY.isoformat()}
    call("POST", f"/expectations/{e['id']}/checks", 409, company_uuid=x, **check)
    call("POST", f"/expectations/{e['id']}/checks", 201, company_uuid=y, **check)
    assert [_companies(call, e)[y][k] for k in ("result", "value", "unit")] == ["met", "170 in EUR", None]


@needs_pg
def test_a_value_without_a_unit_has_the_one_of_its_fact(db, call, x):  # noqa: F811
    _held(db, x, 1)
    _fact(db, x, 60)
    _sql(db, "UPDATE company_facts SET canonical_unit = NULL")
    e = _expect(call, rule=AT_LEAST_50)
    assert (e["rule"]["unit"], _companies(call, e)[x]["result"], _companies(call, e)[x]["unit"]) == ("%", "met", "%")


@needs_pg
def test_trying_a_rule_counts_our_companies(db, call, x, y):  # noqa: F811  # AC-67
    z = _company(db, "Company Z", isin="DE000TEST0003")
    for company in (x, y, z):
        _held(db, company, 1)
    _fact(db, _company(db, "Not held", isin=None), 10)
    before = call("POST", "/expectations/try", rule=AT_LEAST_50)
    _fact(db, x, 40)
    _fact(db, y, 60)
    after = call("POST", "/expectations/try", rule=AT_LEAST_50)
    assert [after[k] - before[k] for k in ("not_met", "met", "not_checked")] == [1, 1, -2]
    assert {(e["name"], e["result"], e["value"]) for e in after["examples"]} == {
        ("Company X", "not_met", 40), ("Company Y", "met", 60), ("Company Z", "not_checked", None)}
    assert set(call("POST", "/expectations/try", user=ANALYST, rule=AT_LEAST_50).values()) == {None}


@needs_pg
def test_only_a_published_value_of_the_whole_company_counts(db, call, x, y):  # noqa: F811
    _held(db, x, 1)
    _held(db, y, 1)
    _fact(db, x, 60, year=2024)
    _fact(db, x, 40, year=2025)
    _fact(db, x, 90, year=2026, status="pending_review")
    _fact(db, y, 10, basis="segment:Steel")
    found = _companies(call, _expect(call, rule=AT_LEAST_50))
    assert [(found[c]["result"], found[c]["value"], found[c]["unit"]) for c in (x, y)] == [("not_met", 40, "%"), ("not_checked", None, None)]


@needs_pg
def test_what_a_person_found_counts_where_no_value_is_published(db, call, x, y):  # noqa: F811  # AC-164
    _held(db, x, 2_000_000)
    e = _expect(call, manual=BY_PERSON)
    check = {"company_uuid": x, "result": "not_met", "found": "Two of nine", "checked_on": TODAY.isoformat()}
    e = call("POST", f"/expectations/{e['id']}/checks", 201, **check)
    assert (e["checked_with"], e["not_met"], e["with_value"], e["version"]) == ("Checked by a person", 1, 1, 1)
    row = _companies(call, e)[x]
    assert [row[k] for k in ("result", "value", "checked_by", "checked_on", "held_eur")] == ["not_met", "Two of nine", "monitor1", TODAY.isoformat(), 2_000_000]
    call("POST", f"/expectations/{e['id']}/checks", 422, **{**check, "checked_on": (TODAY + timedelta(days=2)).isoformat()})
    call("POST", f"/expectations/{e['id']}/checks", 404, **{**check, "company_uuid": "00000000-0000-0000-0000-000000000000"})
    call("POST", f"/expectations/{_expect(call)['id']}/checks", 409, **check)
    _fact(db, x, 40)
    call("POST", f"/expectations/{_expect(call, rule=AT_LEAST_50)['id']}/checks", 409, **check)
    with transaction(db) as session:
        merge(session, UUID(y), UUID(x))
    assert _companies(call, e)[y]["value"] == "Two of nine"


@needs_pg
def test_a_result_of_a_person_ends_when_something_else_is_asked(db, call, x):  # noqa: F811
    _held(db, x, 1)
    e = _expect(call, manual=BY_PERSON)
    path, asked = f"/expectations/{e['id']}", {"text": e["text"], "manual": BY_PERSON}
    check = {"company_uuid": x, "result": "met", "found": "Page 3", "checked_on": TODAY.isoformat()}
    call("POST", f"{path}/checks", 201, **check)
    assert call("PUT", path, **asked, objective="Other", version=1)["with_value"] == 1
    assert call("PUT", path, **{**asked, "text": "Another question"}, version=2)["with_value"] is None
    assert call("POST", f"{path}/checks", 201, **check)["with_value"] == 1
    _fact(db, _company(db, "Not held", isin=None), 10)
    assert call("PUT", path, text="Another question", rule=AT_LEAST_50, version=3)["with_value"] == 0


@needs_pg
def test_an_expectation_for_some_sectors_leaves_the_others_out(db, call, x):  # noqa: F811  # AC-165
    other = _company(db, "Company B", sector="Financials", isin="DE000TEST0009")
    for company in (x, other):
        _held(db, company, 1)
        _fact(db, company, 40)
    e = _expect(call, rule=AT_LEAST_50, sectors=["Power & Utilities"])
    assert (set(_companies(call, e)), e["not_met"]) == ({x}, 1)


@needs_pg
def test_who_is_held_stays_with_who_may_see_it(db, call, x):  # noqa: F811
    _held(db, x, 1)
    _fact(db, x, 40)
    e = _expect(call, rule=AT_LEAST_50)
    assert e["not_met"] == 1
    call("GET", f"/expectations/{e['id']}/companies", 403, user=ANALYST)
    seen = next(g for g in call("GET", "/guidelines", user=ANALYST)["expectations"] if g["id"] == e["id"])
    assert (seen["not_met"], seen["with_value"], seen["checked_with"]) == (None, None, "Women on the board")
    call("POST", "/expectations", 403, user=VIEWER, text="T")


@pytest.mark.parametrize(("op", "limit", "value", "met"), [
    ("at_least", 50, 50, True), ("at_least", 50, 49.9, False), ("at_most", 50, 50, True), ("at_most", 50, 51, False), ("at_least", 50, "many", False),
    ("is", "Yes", " yes ", True), ("is", 3, 3.0, True), ("is", 1, True, False), ("is", False, False, True), ("exists", None, "x", True)])
def test_when_a_value_meets_a_rule(op, limit, value, met):
    assert meets(FactRule(fact="f", op=op, value=limit), value) is met


def test_a_result_of_a_person_holds_until_it_is_due():
    check = RecordedCheck(company_uuid="c", result="met", found="F", checked_on=date(2025, 8, 31), by="A", at="2025-08-31")
    assert [is_due(check, "half_year", d) for d in (date(2026, 2, 28), date(2026, 3, 1))] == [False, True]
    assert [is_due(check, "year", d) for d in (date(2026, 8, 30), date(2026, 8, 31))] == [False, True]
    e = StoredExpectation(id="e", text="T", manual=ManualCheck(who="Lead", every="year"), checks=[check])
    assert [result_of(e, "c", None, d).result for d in (date(2026, 8, 30), date(2026, 8, 31))] == ["met", "not_checked"]


@needs_pg
def test_preparing_names_what_the_company_does_not_meet(db, call, client, x):  # noqa: F811
    _fact(db, x, 40)
    _expect(call, rule=AT_LEAST_50)
    started = call("POST", "/engagements", 201, company_uuid=x, purpose="change", goal="G", theme_id="corporate_governance", until=f"{Y0 + 1}-06-30", lead="L")
    page = call("GET", f"/engagements/{started['engagement_id']}")
    assert page["not_met"] == [{"text": "Half of the board are women", "value": 40, "unit": "%", "source": None}]
    brief = client.get(f"{DESK}/engagements/{started['engagement_id']}/brief", headers=VIEWER)
    words = "\n".join(p.text for p in Document(io.BytesIO(brief.content)).paragraphs)
    assert "Half of the board are women" in words and "40 %" in words


# --- themes and settings ---


@needs_pg
def test_a_renamed_theme_has_its_new_name_everywhere(db, desk, call, client, x):  # noqa: F811  # AC-71
    _engagement(db, "e1", "c1", x, theme="Transition", status="open")
    _add(desk, x)
    before = call("GET", "/themes")
    mine = next(t for t in before["themes"] if t["id"] == "transition")
    assert (before["version"], mine["pillar"], mine["companies"]) == (0, "E", 1) and mine["guidelines"] > 1
    change = {"name": "Climate transition", "covers": "Emissions", "pillar": "E"}
    call("PUT", "/themes/transition", **change, version=0)
    call("PUT", "/themes/transition", 409, **change, version=0)
    call("PUT", "/themes/nature", 422, **change, version=1)
    call("PUT", "/themes/unknown", 422, **change, version=1)
    call("PUT", "/themes/nature", 422, name="Water, forests", covers="Land", pillar="E", version=1)
    page = call("GET", "/engagements/e1")
    assert (page["theme_id"], page["theme"]) == ("transition", "Climate transition")
    again = call("POST", "/engagements", 409, company_uuid=x, purpose="change", goal="G", theme_id="transition", until=f"{Y0 + 1}-06-30", lead="L")
    assert again["detail"] == "There is already an open engagement on Climate transition."
    company = client.get(f"{COMPANIES}/{x}/stewardship", headers=VIEWER).json()
    assert ([p["label"] for p in company["programmes"]], company["engagements"][0]["desk_theme"]) == (["Climate transition"], "Climate transition")
    for word in ("Climate transition", "Transition"):
        file = {"file": ("f.csv", f"ISIN;Theme\nDE000TEST0001;{word}".encode())}
        assert desk("POST", f"/{Y0}/check", files=file).json()["entries"][0]["themes"] == ["transition"]


@needs_pg
def test_when_a_letter_counts_as_unanswered_is_a_setting(db, call, x):  # noqa: F811  # AC-72, 125
    started = call("POST", "/engagements", 201, company_uuid=x, purpose="change", goal="G", theme_id="ai", until=f"{Y0 + 1}-06-30", lead="L")["engagement_id"]
    _contact(db, "a1", started, "letter", (TODAY - timedelta(days=31)).isoformat())
    settings = call("GET", "/settings")
    assert settings == {"version": 0, "no_reply_days": 60, "stalled_days": 180, "second_reader_reports": True, "our_names": []}
    assert call("GET", f"/engagements/{started}")["no_reply_days"] is None
    call("PUT", "/settings", 422, **{**settings, "no_reply_days": 6})
    assert call("PUT", "/settings", **{**settings, "no_reply_days": 30})["version"] == 1
    assert call("GET", f"/engagements/{started}")["no_reply_days"] == 31
    call("PUT", "/settings", 409, **settings)


@needs_pg
def test_only_an_approver_changes_who_reads_reports(db, call):  # noqa: F811  # AC-166
    _sql(db, """INSERT INTO app_documents (namespace, doc_key, payload) VALUES ('engagement_settings', 'settings', '{"target_paths": {"version": 3}}')""")
    off = {"version": 0, "no_reply_days": 60, "stalled_days": 180, "second_reader_reports": False, "our_names": []}
    call("PUT", "/settings", 403, user=ANALYST, **off)
    assert call("PUT", "/settings", user=APPROVER, **off) == {**off, "version": 1}
    call("PUT", "/settings", user=ANALYST, **{**off, "version": 1, "no_reply_days": 45})
    assert _sql(db, "SELECT payload -> 'target_paths' ->> 'version' FROM app_documents WHERE namespace = 'engagement_settings'") == "3"
