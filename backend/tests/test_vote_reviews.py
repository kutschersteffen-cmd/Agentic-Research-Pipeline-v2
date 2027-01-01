"""proxy-desk slice 1: ratings, fact checks, corrections with their effect and the original filing, on a database at head.
Uses the F-meeting of test_stewardship_voting_api."""

# ruff: noqa: F811  (the fixtures are imported from the other test files and used by name)
from __future__ import annotations

import hashlib
import json
import re

import pytest
from sqlalchemy import text

from arp.config import REPO_ROOT, get_settings
from arp.domains.stewardiq import vote_gaps, vote_original
from arp.domains.stewardiq.vote_demo import load_demo
from arp.platform.storage.document_blob_store import LocalBlobStore
from arp.stewardship import voting
from scripts import demo_pack
from tests.test_stewardship_voting_api import (  # noqa: F401
    BASE,
    DSN,
    _as,
    activate_starter,
    demo_dir,
    evaluate,
    evaluated,
    head_db,
    items,
    meeting_on,
    one,
    seed_facts,
)
from tests.test_stewardship_voting_api import db as voting_db  # noqa: F401
from tests.test_vote_facts import CU1, identifiers_cleared, with_cik  # noqa: F401

pytestmark = pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set -- opt-in Postgres integration test")
REASON = "The filing says something else."


@pytest.fixture
def db(voting_db):
    with voting_db.begin() as conn:
        conn.execute(text("DELETE FROM app_documents WHERE namespace IN ('vote_reviews', 'vote_fact_checks', 'vote_gaps')"))
    return voting_db


def rate(n, direction, user="analyst1", **given):
    return _as(user).put(f"{BASE}/items/M1-{n}/rating", json={"direction": direction, **given})


def reviews() -> dict:
    return _as("viewer1").get(f"{BASE}/meetings/M1/reviews").json()


def corrections() -> list[dict]:
    r = _as("viewer1").get(f"{BASE}/corrections")
    assert r.status_code == 200, r.text
    return r.json()["corrections"]


def direction(n) -> str:
    return items()[f"M1-{n}"]["recommendation"]["policy_direction"]


# --- Ratings -----------------------------------------------------------------------------------------------------


def test_the_same_direction_without_a_cause_confirms(db, evaluated):  # AC-1
    r = rate(1, direction(1))
    assert (r.status_code, r.json()["confirmed"], r.json()["status"]) == (200, True, None)
    assert reviews()["ratings"]["M1-1"]["by"] == "analyst1" and corrections() == []


def test_a_correction_needs_a_cause_its_subject_and_a_reason(db, evaluated):  # AC-2, AC-3, AC-4, AC-18b
    assert direction(1) == "against"
    refused = [
        rate(1, "for"),
        rate(1, "for", cause="judgement", reason=" 123456789 "),
        rate(1, "for", cause="fact_wrong", reason=REASON),
        rate(1, "for", cause="fact_wrong", fact_id="other", reason=REASON),
        rate(1, "for", cause="fact_missing", fact_key="ceo_tweets", reason=REASON),
        rate(1, "for", cause="rule_misfit", rule_id="pay.quantum", reason=REASON),
    ]
    subject = "Name the fact or rule that was wrong"
    assert [r.status_code for r in refused] == [422] * 6
    assert [r.json()["detail"] for r in refused] == ["Say what was wrong", "Write a reason of at least 10 characters", *[subject] * 4]
    ok = rate(1, "for", cause="judgement", reason="1234567890").json()
    assert (ok["confirmed"], ok["status"], ok["cause"], ok["policy_direction"]) == (False, "new", "judgement", "against")
    assert rate(1, "against", cause="rule_misfit", rule_id="board.independence", reason=REASON).json()["confirmed"] is False


def test_who_may_rate_and_what(db):  # AC-5, AC-6
    assert rate(1, "for", user="viewer1").status_code == 403
    r = rate(1, "for")
    assert (r.status_code, r.json()["detail"]) == (409, "Evaluate the meeting first")
    assert rate(99, "for").status_code == 404


def test_a_rating_leaves_the_recommendation_and_the_audit_chain_alone(db, evaluated):  # AC-7
    before, events = items(), _as("analyst1").get(f"{BASE}/audit/events").json()
    assert rate(1, "for", cause="judgement", reason=REASON).status_code == 200
    assert items() == before and _as("analyst1").get(f"{BASE}/audit/events").json() == events


def test_an_earlier_rating_stays_in_the_history(db, evaluated):  # AC-8, AC-9
    rate(1, "for", cause="judgement", reason=REASON)
    assert rate(1, "against", user="approver1").json()["confirmed"] is True
    kept = reviews()["ratings"]["M1-1"]
    assert kept["by"] == "approver1" and [(h["by"], h["cause"]) for h in kept["history"]] == [("analyst1", "judgement")]
    assert _as("analyst1").delete(f"{BASE}/items/M1-1/rating").status_code == 204
    assert reviews()["ratings"] == {} and _as("analyst1").delete(f"{BASE}/items/M1-1/rating").status_code == 404
    rate(1, "against")
    assert [h["by"] for h in reviews()["ratings"]["M1-1"]["history"]] == ["analyst1", "approver1"]


def test_a_rated_item_no_longer_waits(db, evaluated):  # AC-72, AC-72a
    meeting_on(db, "2099-05-14")
    def waiting() -> int:
        count = _as("analyst1").get("/api/waiting").json()["ballots"]
        assert _as("analyst1").get("/api/stewardship/review-queue").json()["ballots"] == count
        return count

    before = waiting()
    assert rate(1, direction(1)).status_code == 200 and waiting() == before - 1
    assert _as("analyst1").delete(f"{BASE}/items/M1-1/rating").status_code == 204 and waiting() == before
    with db.begin() as conn:
        conn.execute(text("UPDATE vote_recommendations SET status = 'override_requested' WHERE item_id = 'M1-1'"))
    assert rate(1, direction(1)).status_code == 200 and waiting() == before


def test_a_fact_check_can_be_set_and_removed(db, evaluated):  # AC-10
    fact = one(db, "SELECT fact_id FROM vote_governance_facts WHERE fact_key = 'mandates' LIMIT 1")
    put = lambda verdict, user="analyst1": _as(user).put(f"{BASE}/facts/{fact}/check", json={"verdict": verdict})  # noqa: E731
    assert put("wrong").status_code == 204 and reviews()["fact_checks"][fact]["verdict"] == "wrong"
    assert put(None).status_code == 204 and reviews()["fact_checks"] == {}
    assert put("right", "viewer1").status_code == 403
    assert _as("analyst1").put(f"{BASE}/facts/nope/check", json={"verdict": "right"}).status_code == 404


def test_only_researched_meetings_are_listed(db):  # AC-16
    listed = lambda: _as("viewer1").get(f"{BASE}/researched-meetings").json()  # noqa: E731
    assert listed() == {"meetings": [], "total_meetings": 0}
    seed_facts()
    evaluate()
    rate(1, "against")
    rate(2, "for", cause="judgement", reason=REASON)
    with db.begin() as conn:
        conn.execute(text("INSERT INTO vote_meetings (meeting_id, source, issuer_name) VALUES ('M2', 'vds', 'No research')"))
    body = listed()
    row = body["meetings"][0]
    assert [m["meeting_id"] for m in body["meetings"]] == ["M1"] and body["total_meetings"] == 1
    assert (row["items"], row["rated"], row["company_name"]) == (7, 2, "Test Corp")
    assert row["for_items"] + row["against_items"] + row["abstain_items"] + row["refer_items"] == 7


def test_the_counts_of_a_meeting_are_those_of_the_final_direction_a_rating_included(db):
    seed_facts()
    evaluate()
    before = _as("viewer1").get(f"{BASE}/researched-meetings").json()["meetings"][0]
    rate(2, "abstain", cause="judgement", reason=REASON)  # the engine does not abstain on item 2
    after = _as("viewer1").get(f"{BASE}/researched-meetings").json()["meetings"][0]
    assert after["abstain_items"] == before["abstain_items"] + 1
    assert after["for_items"] + after["against_items"] + after["abstain_items"] + after["refer_items"] == before["for_items"] + before["against_items"] + before["abstain_items"] + before["refer_items"]


def test_an_item_waits_for_confirmation_until_somebody_rates_it_also_as_refer(db):
    seed_facts()
    evaluate()
    row = lambda: _as("viewer1").get(f"{BASE}/researched-meetings").json()["meetings"][0]  # noqa: E731
    before = row()
    assert before["to_confirm"] == before["for_items"] + before["against_items"] + before["abstain_items"] > 0
    rate(2, "refer", cause="judgement", reason=REASON)  # the policy gives item 2 a direction
    assert row()["to_confirm"] == before["to_confirm"] - 1


def test_a_meeting_without_research_can_be_loaded(db, with_cik):  # AC-73
    def loadable(company="") -> list[tuple[str, int]]:
        r = _as("viewer1").get(f"{BASE}/loadable-meetings", params={"company": company})
        return [(m["meeting_id"], m["items"]) for m in r.json()["meetings"]]

    with db.begin() as conn:
        name = conn.scalar(text("SELECT name FROM companies WHERE id = :c"), {"c": CU1})
        conn.execute(text("UPDATE vote_meetings SET isin = 'US0000000001', company_uuid = :c WHERE meeting_id = 'M1'"), {"c": CU1})
        conn.execute(text("INSERT INTO vote_meetings (meeting_id, source, isin, meeting_date, company_uuid) SELECT 'Z-OWN', 'vds', isin, meeting_date, company_uuid FROM vote_meetings WHERE meeting_id = 'M1'"))
        conn.execute(text("INSERT INTO vote_items (item_id, source, meeting_id, description) VALUES ('Z-OWN-1', 'vds', 'Z-OWN', 'x')"))
    assert loadable() == loadable(f" {name[1:4].upper()} ") == [("Z-OWN", 1)]  # once: our own copy, which gets the research
    assert loadable("%") == []
    seed_facts()
    assert loadable() == []
    with db.begin() as conn:
        conn.execute(text("DELETE FROM vote_governance_facts"))
        conn.execute(text("DELETE FROM company_identifiers WHERE scheme = 'CIK'"))
    assert loadable() == []


def test_our_vote_and_the_provider_stand_next_to_the_item(db, evaluated):  # AC-18a
    others = lambda: reviews()["others"]  # noqa: E731
    with db.begin() as conn:
        conn.execute(text("UPDATE vote_meetings SET isin = 'US1' WHERE meeting_id = 'M1'"))
    assert others()["M1-1"] == {"own": None, "earlier": {}, "providers": {}}
    own_vote(db, "OWN", "2025-05-14", "elect  DIRECTOR anna berg", "withhold")
    own_vote(db, "OLD", "2024-05-10", "DIRECTOR: Anna Berg", "for")
    with db.begin() as conn:
        conn.execute(text("INSERT INTO vote_provider_recommendations (file, line, provider, recommendation, item_id, status) VALUES ('f', 1, 'ISS', 'for', 'M1-1', 'matched')"))
    assert others()["M1-1"] == {"own": "withhold", "earlier": {"2024": "for"}, "providers": {"ISS": "for"}}
    assert others()["M1-2"]["own"] is None
    own_vote(db, "TWO", "2025-05-14", "Elect Director Anna Berg", "for")
    assert others()["M1-1"]["own"] is None  # two meetings on that day: not known which


def own_vote(engine, meeting: str, day: str, description: str, vote: str) -> None:
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO vote_meetings (meeting_id, source, isin, meeting_date) VALUES (:m, 'vds', 'US1', :d)"), {"m": meeting, "d": day})
        conn.execute(text("INSERT INTO vote_items (item_id, source, meeting_id, description) VALUES (:m, 'vds', :m, :t)"), {"m": meeting, "t": description})
        conn.execute(text("INSERT INTO vote_decisions (decision_id, source, item_id, vote) VALUES (:m, 'vds', :m, :v)"), {"m": meeting, "v": vote})


# --- Corrections and their effect --------------------------------------------------------------------------------


def test_a_judgement_has_no_known_effect_and_cannot_go_to_argus(db, evaluated):  # AC-12, AC-13
    rate(1, "for", cause="judgement", reason=REASON)
    [c] = corrections()
    assert (c["would_change"], c["changes"], c["now"], c["company_name"]) == (None, [], "against", "Test Corp")
    r = _as("analyst1").post(f"{BASE}/corrections/M1-1/send")
    assert (r.status_code, r.json()["detail"]) == (422, "Only a fact can go back to Argus")


def test_a_rule_that_does_not_fit_counts_the_items_it_decides(db):
    seed_facts()
    activate_starter(db)
    evaluate()
    trace = {t["rule_id"]: t["outcome"] for t in items()["M1-2"]["recommendation"]["trace"] if t.get("rule_id")}
    assert trace["board.overboarding.non_executive"] == "fired" and trace["board.attendance"] == "fired"
    rate(2, "for", cause="rule_misfit", rule_id="board.attendance", reason=REASON)
    assert corrections()[0]["would_change"] == 0  # the other rule still says against


def test_a_missing_yes_no_fact_shows_what_it_would_change(db, monkeypatch):  # AC-11
    """One rule on `lead_independent_director`: absent refers, true passes, false is against."""
    seed_facts()
    content = _one_rule_policy()
    monkeypatch.setattr("arp.api.routers.stewardship_voting_reviews.PolicyStore", lambda _dsn: _Store(content))
    evaluate()
    rate(2, "for", cause="fact_missing", fact_key="lead_independent_director", reason=REASON)
    [c] = corrections()
    assert c["would_change"] == len(c["changes"]) == 2
    assert {"from": "refer", "to": "for"}.items() <= next(x for x in c["changes"] if x["item_id"] == "M1-2").items()
    rate(2, "abstain", cause="fact_missing", fact_key="lead_independent_director", reason=REASON)
    assert corrections()[0]["would_change"] is None  # neither value gives abstain


def test_a_wrong_yes_no_fact_is_turned_around_for_itself_only(db, monkeypatch):
    seed_facts()
    monkeypatch.setattr("arp.api.routers.stewardship_voting_reviews.PolicyStore", lambda _dsn: _Store(_one_rule_policy("independent")))
    evaluate()
    fact = one(db, "SELECT fact_id FROM vote_governance_facts WHERE fact_key = 'independent' AND director_name = 'Carl Dahl'")
    rate(2, "for", cause="fact_wrong", fact_id=fact, reason=REASON)
    assert [(x["item_id"], x["from"], x["to"]) for x in corrections()[0]["changes"]] == [("M1-2", "for", "against")]


class _Store:
    def __init__(self, content):
        self.content = content

    def active(self, _policy):
        return self.content


def _one_rule_policy(key="lead_independent_director") -> dict:
    """Every director election: against when `key` is false, for otherwise."""
    rule = {"issue_id": "board.x", "kinds": ["director_election"], "roles": [], "markets": [], "sectors": [], "valid_from": None, "valid_to": None,
            "when": None, "on_missing": "refer", "overrides": [], "rationale": "r"}  # fmt: skip
    return {
        "positions": [{"issue_id": "board.x", "action": "against", "vote_target": "director_election", "parameters": {}, "rationale": "r"}],
        "rules": [
            {**rule, "rule_id": "x", "level": "house", "result": "against", "fires_if": {"fact": key, "op": "==", "value": False}},
            {**rule, "rule_id": "y", "level": "default", "result": "for", "fires_if": None},
        ],
    }  # fmt: skip


def test_a_refused_search_leaves_the_correction_new(db, evaluated):  # AC-14
    fact = one(db, "SELECT fact_id FROM vote_governance_facts WHERE fact_key = 'mandates' AND director_name = 'Carl Dahl'")
    rate(2, "for", cause="fact_wrong", fact_id=fact, reason=REASON)
    r = _as("analyst1").post(f"{BASE}/corrections/M1-2/send")
    assert (r.status_code, r.json()["detail"]) == (409, "The active guidelines have no rules")
    assert corrections()[0]["status"] == "new"
    assert one(db, f"SELECT grounded FROM vote_governance_facts WHERE fact_id = '{fact}'") is True


@pytest.mark.parametrize(("key", "director"), [("attendance_pct", "Carl Dahl"), ("independent", "Carl Dahl"), ("board_independence_pct", None)])
def test_a_wrong_fact_is_read_again_once(db, with_cik, monkeypatch, key, director):  # AC-15; no rule misses the last two
    seed_facts()
    activate_starter(db)
    evaluate()
    queued = []
    monkeypatch.setattr("arp.api.routers.stewardship_voting.enqueue", lambda _dsn, _kind, params: queued.append(params))
    fact = one(db, f"SELECT fact_id FROM vote_governance_facts WHERE fact_key = '{key}' AND coalesce(director_name, 'None') = '{director}'")
    rate(2, "for", cause="fact_wrong", fact_id=fact, reason=REASON)
    r = _as("analyst1").post(f"{BASE}/corrections/M1-2/send")
    assert (r.status_code, r.json()["status"]) == (202, "sent_to_argus")
    assert one(db, f"SELECT grounded FROM vote_governance_facts WHERE fact_id = '{fact}'") is False
    assert tuple(queued[0]["again"]) == (key, director)
    asked = vote_gaps.wanted(get_settings().postgres_dsn, "M1", tuple(queued[0]["again"]))
    assert asked[0] == (key, director) and len(asked) == len(set(asked))
    again = _as("analyst1").post(f"{BASE}/corrections/M1-2/send")
    assert (again.status_code, again.json()["detail"]) == (409, "Already used")


def test_a_missing_fact_is_asked_for_only_where_a_filing_can_state_it(db, with_cik, monkeypatch):
    seed_facts()
    activate_starter(db)
    evaluate()
    queued = []
    monkeypatch.setattr("arp.api.routers.stewardship_voting.enqueue", lambda _dsn, _kind, params: queued.append(params))
    rate(2, "for", cause="fact_missing", fact_key="ungc_fail", reason=REASON)
    r = _as("analyst1").post(f"{BASE}/corrections/M1-2/send")
    assert (r.status_code, r.json()["detail"], corrections()[0]["status"]) == (422, "No filing states this fact", "new")
    rate(2, "for", cause="fact_missing", fact_key="audit_fees", director_name="Carl Dahl", reason=REASON)
    assert _as("analyst1").post(f"{BASE}/corrections/M1-2/send").status_code == 202
    assert tuple(queued[0]["again"]) == ("audit_fees", None)
    r = rate(6, "for", cause="fact_missing", fact_key="independent", reason=REASON)
    assert (r.status_code, r.json()["detail"]) == (422, "This fact belongs to one director. Report it on that director's item")


# --- The original filing -----------------------------------------------------------------------------------------

FILING = b"""<?xml version="1.0"?><html><head><title>T</title><style>p{background:url(http://x.test/a)}</style>
<script>alert(1)</script></head><body onload="x()"><p>One &gt; zero</p><hr style="page-break-after:always"/>
<div style="page-break-before: always"><p>Anna&#160;Berg attended <b>96</b> %<!-- c > d --> of meetings &amp; more.</p></div>
<p style="page-break-before:always">Three <img src="http://x.test/i.png"><a href="http://x.test">l</a><a href="#t" title="a > b">m</a></p>
<p style="break-before:page">Four</p></body></html>"""


def test_the_filing_is_safe_and_split_into_pages():  # AC-17
    html, pages = vote_original.page_html(FILING)
    marked = vote_original.with_quote(html, "Berg attended 96% of meetings & more")
    assert pages == 4 and all(html.count(f'id="page-{n}"') == 1 for n in range(1, 5)) and 'id="page-5"' not in html
    assert not any(bad in marked for bad in ("<script", "x.test", "onload", "<!-- c"))
    assert marked.count('<mark id="quote">') == 1 and "<b><mark>96</mark></b>" in marked and "&amp; more</mark>." in marked
    assert vote_original.with_quote(html, "not in it") == vote_original.with_quote(html, None) == html


def test_what_a_filing_could_still_load_is_neutral():
    page = """<html><head><style>p{background:u\\rl(http://x.test/a)} q{background:image-set('http://x.test/b' 1x)}</style></head>
      <body><img lowsrc="http://x.test/c"><p style="background:URL (http://x.test/d)">Company\u2019s board</p></body></html>"""
    html, _ = vote_original.page_html(page.encode())
    assert "Company\u2019s board" in html  # UTF-8 without a declaration
    assert "lowsrc" not in html and not re.search(r"(url|image-set)\s*\(", html, re.I)
    assert re.search(r"<head>\s*<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'", html)


def test_original_route(db, evaluated):  # AC-17, AC-18
    url = f"{BASE}/documents/D1/original"
    missing = _as("viewer1").get(url)
    assert (missing.status_code, missing.json()["detail"]) == (404, "The original document is not stored")
    digest = hashlib.sha256(FILING).hexdigest()
    LocalBlobStore(get_settings().blob_store_dir).put(digest, FILING)
    with db.begin() as conn:
        conn.execute(text("UPDATE vote_documents SET sha256 = :h WHERE document_id = 'D1'"), {"h": digest})
        conn.execute(text("UPDATE vote_governance_facts SET quote = 'attended 96 %' WHERE fact_key = 'attendance_pct' AND director_name = 'Anna Berg'"))
    fact = one(db, "SELECT fact_id FROM vote_governance_facts WHERE quote = 'attended 96 %'")
    r = _as("viewer1").get(url, params={"fact_id": fact})
    assert (r.status_code, r.headers["X-Page-Count"], r.headers["Content-Security-Policy"]) == (200, "4", "sandbox")
    assert '<mark id="quote">attended </mark>' in r.text or '<mark id="quote">attended</mark>' in r.text
    assert _as("viewer1").get(url, params={"fact_id": "nope"}).status_code == 404


def test_the_demo_import_stores_the_filings_whose_pages_the_facts_name():
    """Both ways to break a page (before, after) give the page number stored with each fact."""
    assert demo_pack._store_proxy_statements(get_settings()) == 2
    folder = REPO_ROOT / "data" / "voting" / "proxy_2026"
    blobs, facts = LocalBlobStore(get_settings().blob_store_dir), json.loads((folder / "facts.json").read_text())
    for file in ("nucor-def14a-2026.htm", "kmi-def14a-2026.htm"):
        html, pages = vote_original.page_html(blobs.get(hashlib.sha256((folder / "documents" / file).read_bytes()).hexdigest()))
        assert pages > 60
        for fact in [f for f in facts if f["file"] == file][::10]:
            before, mark, _ = vote_original.with_quote(html, fact["quote"]).partition('<mark id="quote">')
            assert mark and re.findall(r'id="page-(\d+)"', before)[-1] == str(fact["page"])


def test_load_demo_keeps_the_original(db, tmp_path):
    with db.begin() as conn:
        conn.execute(text("UPDATE vote_meetings SET isin = 'US0000000001' WHERE meeting_id = 'M1'"))
    load_demo(demo_dir(tmp_path), get_settings().postgres_dsn)
    document = one(db, "SELECT document_id FROM vote_documents WHERE title = 'Test Corp DEF 14A'")
    r = _as("viewer1").get(f"{BASE}/documents/{document}/original")
    assert r.status_code == 200 and "Proxy   statement" in r.text and "x()" not in r.text


def test_every_fact_has_a_word_on_screen():  # AC-36
    """The Proxy Desk shows facts in words; a key without one would appear as text and could not be reported as missing."""
    source = (REPO_ROOT / "frontend/src/features/stewardiq/proxybeacon/reviews.ts").read_text()
    words = source.split("export const FACT", 1)[1].split("};", 1)[0]
    assert set(re.findall(r'(\w+): "', words)) == set(voting.CATALOGUE)
