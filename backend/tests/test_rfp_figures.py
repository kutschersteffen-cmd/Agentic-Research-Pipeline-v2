"""rfp-live-figures slice 2: which figures a question is offered, their values, and how an answer uses them (unit rows)."""

from __future__ import annotations

from datetime import date

import pytest

from arp.domains.stewardiq.rfp_figures import provider, years_of
from arp.domains.stewardiq.vds_load import SOURCE as HOUSE
from arp.domains.stewardiq.vote_labels import FILING_SOURCE as FILING
from tests.test_company_stewardship import _insert
from tests.test_engagement_list import ISIN_X, ISIN_Y
from tests.test_stewardiq_war_room import _company, _engagement, _sql, needs_pg

TODAY = date(2026, 10, 21)
Y = TODAY.year


def _contact(dsn, cid, engagement, kind, day, simulated=False):
    _insert(dsn, "stw_activities", activity_id=cid, engagement_id=engagement, type=kind, occurred_at=f"{day}T00:00:00+00:00",
            extension_metadata='{"contact": {}}')


@pytest.mark.parametrize(("question", "years"), [
    ("What did you do in 2025?", [2025]),
    ("What did you do last year?", [Y - 1]),
    (f"Describe votes in {Y - 3}, {Y - 2}, {Y - 1} and {Y}", [Y - 2, Y - 1, Y]),
    (f"Describe votes from {Y - 3} to {Y}", [Y - 2, Y - 1, Y]),
    (f"Describe votes between {Y - 2} and {Y}", [Y - 2, Y - 1, Y]),
    (f"Describe votes in {Y + 1}", []),
    ("Describe votes", [Y]),
])
def test_ac_27_the_years_a_question_names(question, years):
    assert years_of(question, TODAY) == years


def test_a_question_without_the_words_is_offered_nothing():
    assert provider(TODAY, False)("Where is your registered office?") == []


def _seed(pg):
    """Three open engagements with an answered call in the year at two companies: two on Transition, one on governance."""
    for name, isin in (("Company X", ISIN_X), ("Company Y", ISIN_Y)):
        _company(pg, name, isin=isin)
    for eid, isin, theme in (("e1", ISIN_X, "climate"), ("e2", ISIN_X, "governance"), ("e3", ISIN_Y, "climate")):
        _engagement(pg, eid, f"isin_{isin}", None, theme=theme, status="open", milestone_stage="contacted")
        _contact(pg, f"a_{eid}", eid, "call", f"{Y}-02-10")


def _groups(question, holdings=False, today=TODAY, used=()):
    return {(f.group, f.year): f for f in provider(today, holdings)(question, used)}


@needs_pg
def test_ac_20_21_the_groups_of_a_year(pg):
    _seed(pg)
    by = _groups(f"How many engagements did you hold in {Y}?")
    assert {g for g, _ in by} == {"engagements", "contacts", "commitments", "escalations"}  # no holdings, no votes stored
    eng = by["engagements", Y]
    assert (eng.value, eng.of, eng.as_of, eng.simulated) == ("3", None, TODAY, False)
    assert [(r.label, r.value) for r in eng.rows][0] == ("Companies", "2")
    assert [p.name for p in eng.placeholders][:2] == ["count", "companies"]
    assert [r.value for r in eng.rows[1:]] == ["2", "1"]  # the theme with most engagements first
    assert (by["contacts", Y].value, by["contacts", Y].rows[0]) == ("3", ("Calls", "3")) or by["contacts", Y].rows[0].value == "3"
    assert (by["commitments", Y].value, by["commitments", Y].rows[0].value) == ("0", "0")


@needs_pg
def test_a_target_is_the_of_of_the_headline(pg):
    from arp.domains.stewardiq.desk.desk_settings import DeskSettings, change_settings

    _seed(pg)
    change_settings(pg, DeskSettings(engagement_targets={str(Y): 400}), True)
    eng = _groups("engagement")["engagements", Y]
    assert (eng.value, eng.of) == ("3", "400")
    assert ("target", "400") in [(p.name, p.text) for p in eng.placeholders]


@needs_pg
def test_ac_28_an_earlier_year_is_of_its_last_day(pg):
    _company(pg, "Company X", isin=ISIN_X)
    _engagement(pg, "e1", f"isin_{ISIN_X}", None, theme="climate", status="open", milestone_stage="contacted")
    _contact(pg, "a1", "e1", "call", f"{Y - 1}-02-10")
    by = _groups(f"engagement in {Y - 1}")
    assert by["engagements", Y - 1].as_of == date(Y - 1, 12, 31)
    assert ("engagements", Y) not in by and ("commitments", Y - 1) not in by  # commitments exist for the current year only


@needs_pg
def test_ac_31_overdue_commitments(pg):
    _company(pg, "Company X", isin=ISIN_X), _company(pg, "Company Y", isin=ISIN_Y)
    for eid, isin, status in (("o1", ISIN_X, "open"), ("o2", ISIN_Y, "stalled"), ("c1", ISIN_X, "closed")):
        _engagement(pg, eid, f"isin_{isin}", None, theme="climate", status=status, milestone_stage="contacted")
    for cid, eid, due, status in (("k1", "o1", "2026-10-20", "open"), ("k2", "o2", "2026-10-20", "open"), ("k3", "o1", "2026-10-21", "open"),
                                  ("k4", "o1", "2026-10-01", "verified"), ("k5", "c1", "2026-10-20", "open")):
        _insert(pg, "stw_commitments", commitment_id=cid, engagement_id=eid, text="t", target_date=due, status=status)
    commitments = _groups("commitment")["commitments", Y]
    assert (commitments.value, commitments.rows[0].label, commitments.rows[0].value) == ("2", "Companies", "2")


@needs_pg
def test_ac_32_escalations_by_stage(pg):
    _company(pg, "Company X", isin=ISIN_X)
    for eid, status, stage in (("o1", "open", "private_engagement"), ("o2", "open", "written_escalation_to_board"),
                               ("o3", "stalled", "vote_against_management"), ("c1", "closed", "file_or_cofile_resolution")):
        _engagement(pg, eid, f"isin_{ISIN_X}", None, theme="climate", status=status, milestone_stage="contacted", escalation_stage=stage)
    esc = _groups("escalation")["escalations", Y]
    assert esc.value == "2"
    assert [(r.label, r.value) for r in esc.rows] == [("Written Escalation to Board", "1"), ("Vote Against Management", "1")]
    assert [p.name for p in esc.placeholders] == ["count", "stage_2", "stage_4"]
    assert ("escalations", Y - 1) not in _groups(f"escalations in {Y - 1} and {Y}")


@needs_pg
def test_ac_33_34_votes_are_our_own_to_the_day(pg):
    _insert(pg, "vote_meetings", meeting_id="m1", source=HOUSE, meeting_date=f"{Y}-03-01T00:00:00+00:00")
    _insert(pg, "vote_meetings", meeting_id="m2", source=HOUSE, meeting_date=f"{Y}-12-30T00:00:00+00:00")
    _insert(pg, "vote_meetings", meeting_id="m3", source=FILING, meeting_date=f"{Y}-03-01T00:00:00+00:00")
    assert ("votes", Y) not in _groups("vote")  # nothing decided yet
    for item, meeting in (("i1", "m1"), ("i2", "m1"), ("i3", "m1"), ("i4", "m1"), ("i5", "m1"), ("i6", "m2"), ("i7", "m3")):
        _insert(pg, "vote_items", item_id=item, meeting_id=meeting)
    for item, against in (("i1", False), ("i2", False), ("i3", False), ("i4", True), ("i6", False), ("i7", True)):
        _insert(pg, "vote_decisions", decision_id=f"d_{item}", item_id=item, vote="against" if against else "for", against_management=against)  # i5: undecided
    votes = _groups("How did you vote?")["votes", Y]
    assert [(r.label, r.value) for r in votes.rows] == [("Meetings", "1"), ("Against management", "1"), ("Share against management", "25.0%")]
    assert votes.value == "4"


# --- drafting, through the API ---------------------------------------------------------------------------------------

from arp.db.session import transaction  # noqa: E402
from arp.domains.stewardiq.desk.desk_settings import DeskSettings, change_settings  # noqa: E402
from arp.rfp.draft import Cited, DraftOut, FactCheck  # noqa: E402
from tests.test_rfp_api import FIRM, Standin, _entries, _import, env  # noqa: E402, F401  (env is a fixture)
from tests.test_rfp_chain import one_question, put_answer  # noqa: E402

Q_ENG = f"How many engagements did you conduct in {Y}?"
D_ENG = f"We held {{{{engagements.{Y}.count}}}} engagements; our target is {{{{engagements.{Y}.target}}}}."
DAY = "Figures as of 21 October 2026."


def _target(pg, target=400):
    change_settings(pg, DeskSettings(engagement_targets={str(Y): target}), True)


def _approve(env, who, q, flags=None):  # noqa: F811
    return env.as_(who).post(f"/api/rfp/projects/{q['project_id']}/questions/{q['id']}/approve", json={"confirmed_flags": flags or []})


@needs_pg
def test_ac_20_21_the_code_writes_the_numbers_and_the_day(env, pg):  # noqa: F811
    _seed(pg), _target(pg)
    q = one_question(env, Q_ENG, DraftOut(answer=D_ENG))
    assert (q["status"], q["answer"]) == ("drafted", f"We held 3 engagements; our target is 400. {DAY}")
    [src] = q["sources"]
    assert (src["kind"], src["figure"], src["year"], src["value"], src["of"], src["as_of"], src["quote"]) == (
        "figure", "engagements", Y, "3", "400", TODAY.isoformat(), "")
    assert [r["value"] for r in src["rows"]] == ["2", "2", "1"] and src["rows"][0]["label"] == "Companies"
    assert q["flags"] == ["check figure"]


@needs_pg
def test_ac_22_23_a_number_the_model_types_or_an_unknown_placeholder_fails(env, pg):  # noqa: F811
    _seed(pg)
    for draft in ("We held 3 engagements.", f"We held {{{{engagements.{Y}.unknown}}}} engagements.", f"We held {{{{votes.{Y}.count}}}}."):
        q = one_question(env, Q_ENG, DraftOut(answer=draft))
        assert (q["status"], q["answer"], q["sources"]) == ("no source", "", [])


@needs_pg
def test_ac_68_the_year_of_a_figure_may_be_written(env, pg):  # noqa: F811
    _seed(pg)
    q = one_question(env, "How many engagements did you conduct?", DraftOut(answer=f"In {Y} we held {{{{engagements.{Y}.count}}}} engagements."))
    assert (q["status"], q["answer"]) == ("drafted", f"In {Y} we held 3 engagements. {DAY}")


@needs_pg
def test_ac_26_a_question_without_the_words_shows_no_placeholder(env, pg):  # noqa: F811
    _seed(pg), _import(pg and __import__("pathlib").Path("/tmp/t"))
    one_question(env, "Please describe your firm.", DraftOut(use_entry=_entries()[0].id))
    assert all("{{" not in p for p in env.llm.shown)


@needs_pg
def test_the_model_sees_the_figures_under_their_placeholders(env, pg):  # noqa: F811
    _seed(pg), _target(pg)
    one_question(env, Q_ENG, DraftOut(answer=D_ENG))
    shown = env.llm.shown[0]
    assert f"{{{{engagements.{Y}.count}}}} = 3" in shown and f"{{{{engagements.{Y}.target}}}} = 400" in shown
    assert shown.rsplit("RFP question: ", 1)[1] == Q_ENG


@needs_pg
def test_ac_25_66_approving_a_figure_answer_never_changes_the_library(env, pg):  # noqa: F811
    _seed(pg), _target(pg)
    q = one_question(env, Q_ENG, DraftOut(answer=D_ENG))
    before = len(env.as_("bob").get("/api/rfp/library").json())
    r = _approve(env, "bob", q, ["check figure"])
    assert r.status_code == 200, r.text
    assert len(env.as_("bob").get("/api/rfp/library").json()) == before
    q2 = put_answer(env, q | {"project_id": q["project_id"]}, "Edited.")
    assert q2["flags"] == [] and _approve(env, "carol", q, []).status_code == 200
    assert len(env.as_("bob").get("/api/rfp/library").json()) == before


@needs_pg
def test_ac_35_69_79_simulated_figures_are_a_flag_that_an_edit_keeps(env, pg):  # noqa: F811
    _seed(pg), _target(pg)
    _sql(pg, "UPDATE stw_engagements SET source = 'war_room_demo' WHERE engagement_id = 'e1'")
    q = one_question(env, Q_ENG, DraftOut(answer=D_ENG))
    assert q["flags"] == ["check figure", "simulated figures"]
    assert q["sources"][0]["simulated"] is True
    r = _approve(env, "bob", q, ["check figure"])
    assert (r.status_code, "simulated figures" in r.json()["detail"]) == (409, True)
    assert put_answer(env, q, f"We held many engagements. {DAY}")["flags"] == ["check figure", "simulated figures"]


@needs_pg
def test_ac_36_a_failure_while_the_figures_are_read_leaves_the_run_going(env, pg, monkeypatch):  # noqa: F811
    _seed(pg)

    def broken(self, year):
        raise RuntimeError("the desk is down")

    monkeypatch.setattr("arp.domains.stewardiq.rfp_figures._Run._year", broken)
    q = one_question(env, Q_ENG, DraftOut(answer="We held engagements.", citations=[Cited(entry_id=0, quote="x")]))
    assert q["status"] == "no source"  # drafted without figures; the run ended `done` (one_question asserts it)


# --- the Inbox, the chat box ------------------------------------------------------------------------------------------

from tests.test_inbox_rfp import _decide, _part  # noqa: E402


def _ref(q):
    return {"task": f"rfp:{q['project_id']}", "key": str(q["id"])}


def _status_of(env, q):  # noqa: F811
    return next(x for x in env.as_("bob").get(f"/api/rfp/projects/{q['project_id']}").json()["questions"] if x["id"] == q["id"])


@needs_pg
def test_ac_72_the_inbox_names_a_figure_by_its_chip_and_day_without_an_empty_quote(env, pg):  # noqa: F811
    _seed(pg), _target(pg)
    q = one_question(env, Q_ENG, DraftOut(answer=D_ENG))
    part = _part(env, "bob", **_ref(q))
    assert {"title": "Source", "lines": ["Engagements 3 of 400, as of 21 October 2026"]} in part["sections"]
    assert part["quotes"] == []


@needs_pg
def test_ac_71_reopen_in_the_inbox_gives_the_earlier_status_and_touches_no_library_entry(env, pg):  # noqa: F811
    _seed(pg), _target(pg)
    q = one_question(env, Q_ENG, DraftOut(answer=D_ENG))
    library = len(env.as_("bob").get("/api/rfp/library").json())
    out = _decide(env, "bob", "approve", _ref(q)).json()
    assert env.as_("bob").post("/api/inbox/reopen", json={**_ref(q), "at": out["at"]}).status_code == 204
    assert _status_of(env, q)["status"] == "drafted"
    assert len(env.as_("bob").get("/api/rfp/library").json()) == library


@needs_pg
def test_ac_78_only_the_approver_takes_the_approval_back_in_the_inbox(env, pg):  # noqa: F811
    _seed(pg), _target(pg)
    q = one_question(env, Q_ENG, DraftOut(answer=D_ENG))
    answer = put_answer(env, q, q["answer"])["answer"]  # bob's own save; alice saves it again below
    env.as_("alice").put(f"/api/rfp/projects/{q['project_id']}/questions/{q['id']}", json={"answer": answer})
    out = _decide(env, "bob", "approve", _ref(q)).json()
    assert _status_of(env, q)["sources"][0]["figure"] == "engagements"
    env.as_("alice").put(f"/api/rfp/projects/{q['project_id']}/questions/{q['id']}", json={"answer": answer})  # Reopen
    assert _approve(env, "carol", q, ["check figure"]).status_code == 200
    r = env.as_("bob").post("/api/inbox/reopen", json={**_ref(q), "at": out["at"]})
    assert r.status_code == 409
    assert _status_of(env, q)["status"] == "approved"


@needs_pg
def test_ac_70_a_rewrite_brings_todays_figures_and_the_turn_logs_the_old_ones_for_undo(env, pg):  # noqa: F811
    import asyncio
    from datetime import date as _date

    from arp.db import models as m
    from arp.refine import turns
    from arp.refine.rfp_ops import apply_rfp_ops

    _seed(pg), _target(pg)
    q = one_question(env, Q_ENG, DraftOut(answer=D_ENG))
    _engagement(pg, "e4", f"isin_{ISIN_Y}", None, theme="climate", status="open", milestone_stage="contacted")
    _contact(pg, "a_e4", "e4", "call", f"{Y}-03-10")
    tid = turns.start_turn("rfp", str(q["project_id"]), "alice", "make Q1 shorter")
    out = asyncio.run(apply_rfp_ops(tid, q["project_id"], [{"op": "rewrite", "question_ids": [q["id"]]}], _Same(DraftOut(answer=D_ENG)),
                                    today=_date(2026, 10, 21)))
    assert out["changed"] == [q["id"]]
    now = _status_of(env, q)
    assert now["answer"].startswith("We held 4 engagements") and now["sources"][0]["value"] == "4"
    before = out["before"][str(q["id"])]  # what `Undo this change` puts back
    assert before["answer"].startswith("We held 3 engagements") and before["sources"][0]["value"] == "3"
    with transaction() as s:
        assert s.get(m.RfpQuestion, q["id"]).sources[0]["value"] == "4"


class _Same:
    """The model: the same draft every time, and a check that finds nothing."""

    def __init__(self, draft):
        self.draft = draft

    async def complete_structured(self, *, output_model, **_):
        from arp.platform.llm.base import LLMUsage

        return (FactCheck() if output_model is FactCheck else self.draft), LLMUsage()


# --- holdings and the settings -------------------------------------------------------------------------------------------

from tests.test_desk_figures import _emits  # noqa: E402
from tests.test_engagement_list import _held  # noqa: E402


@needs_pg
def test_ac_29_30_the_share_of_financed_emissions_is_offered_with_the_holdings_right_only(pg):
    x, y = _company(pg, "Company X", isin=ISIN_X), _company(pg, "Company Y", isin=ISIN_Y)
    for company, value in ((x, 1_000_000), (y, 3_000_000)):
        _held(pg, company, value, "2024-12-31")
    _emits(pg, x, 10), _emits(pg, y, 10)
    _engagement(pg, "e1", f"isin_{ISIN_X}", None, theme="climate", status="open", milestone_stage="contacted")
    _contact(pg, "a1", "e1", "call", f"{Y}-02-10")
    question = f"What share of financed emissions do your engagements cover in {Y}?"
    assert ("emissions", Y) not in _groups(question, holdings=False)
    share = _groups(question, holdings=True)["emissions", Y]
    assert (share.value, share.as_of, share.simulated, share.placeholders[0].name) == ("25.0%", date(2024, 12, 31), False, "share")


@needs_pg
def test_ac_79_simulated_engagements_do_not_make_the_share_simulated(pg):
    x = _company(pg, "Company X", isin=ISIN_X)
    _held(pg, x, 1_000_000, "2024-12-31"), _emits(pg, x, 10)
    _engagement(pg, "e1", f"isin_{ISIN_X}", None, theme="climate", status="open", milestone_stage="contacted")
    _contact(pg, "a1", "e1", "call", f"{Y}-02-10")
    _sql(pg, "UPDATE stw_engagements SET source = 'war_room_demo'")
    _sql(pg, "UPDATE stw_activities SET source = 'war_room_demo'")
    by = _groups(f"engagement and financed emissions in {Y}", holdings=True)
    assert (by["engagements", Y].simulated, by["contacts", Y].simulated, by["emissions", Y].simulated) == (True, True, True)  # Transition counts as covering
    _sql(pg, "UPDATE stw_engagements SET theme = 'governance'")  # no longer a Transition engagement: the share is of real holdings alone
    by = _groups(f"engagement and financed emissions in {Y}", holdings=True)
    assert (by["engagements", Y].simulated, by["emissions", Y].simulated) == (True, False)


@needs_pg
def test_ac_37_38_75_the_targets_of_the_settings(pg):
    from fastapi.testclient import TestClient

    from arp.api.main import app

    client = TestClient(app, client=("127.0.0.1", 5000))
    url = "/api/engagement/desk/settings"
    put = lambda body: client.put(url, json=body)  # noqa: E731
    first = put({"version": 0, "engagement_targets": {str(Y): 400, str(Y - 1): 300}})
    assert (first.status_code, first.json()["engagement_targets"]) == (200, {str(Y): 400, str(Y - 1): 300})
    again = put({"version": first.json()["version"], "no_reply_days": 70})  # without the key: the stored map stays
    assert (again.status_code, again.json()["engagement_targets"]) == (200, {str(Y): 400, str(Y - 1): 300})
    version = again.json()["version"]
    assert put({"version": version, "engagement_targets": {str(Y): 0}}).status_code == 422
    assert put({"version": version, "engagement_targets": {"26": 400}}).status_code == 422
    assert put({"version": version, "engagement_targets": {str(Y - 1): 300}}).json()["engagement_targets"] == {str(Y - 1): 300}  # AC-74
