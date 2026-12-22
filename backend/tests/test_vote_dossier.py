"""voting-rules-engine slice 5: the analyst dossier of an item. `proposal` is a pure function; the dossier is assembled from the
F-meeting of test_stewardship_voting_api."""

# ruff: noqa: F811  (the fixtures are imported from test_stewardship_voting_api and used by name)
from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import text

from arp.stewardship import voting_rules as vr
from tests.test_stewardship_voting_api import BASE, DSN, _as, activate_starter, db, evaluate, head_db, seed_facts  # noqa: F401

CONTEXT = vr.MeetingContext(market="US", sector="Financials", meeting_date=date(2025, 5, 14))


def content(kind, rules):
    positions = [{"issue_id": "p.x", "action": "for", "vote_target": kind, "parameters": {}, "rationale": "r"}]
    return {
        "positions": positions,
        "rules": [{"issue_id": "p.x", "level": "house", "kinds": [kind], "result": "against", **r} for r in rules],
    }


def default(kind):
    return {
        "rule_id": f"default.{kind}",
        "level": "default",
        "kinds": [kind],
        "result": "for",
    }


def test_the_proposal_leaves_out_what_is_missing():  # AC-59
    tenure = {"rule_id": "audit.tenure", "fires_if": {"fact": "auditor_tenure_years", "op": ">", "value": 10}}
    rules = content("auditor_ratification", [tenure, default("auditor_ratification")])
    item = vr.Item("Ratify KPMG LLP as Auditors")
    result = vr.evaluate_item(rules, item, [], CONTEXT)
    assert result.evaluation.direction == "refer"
    assert vr.proposal(rules, item, [], CONTEXT) == "for"
    fired = [{"fact_id": "f", "director_name": None, "fact_key": "auditor_tenure_years", "grounded": True, "fiscal_period": None,
              "value_num": 12, "value_bool": None, "value_text": None}]  # fmt: skip
    assert vr.proposal(rules, item, fired, CONTEXT) == "against"


def test_no_proposal_for_a_merger_a_contested_election_or_without_a_default_rule():  # AC-60
    merger = content("merger_acquisition", [default("merger_acquisition")])
    assert vr.proposal(merger, vr.Item("Approve the Merger with Acme"), [], CONTEXT) is None
    election = content("director_election", [default("director_election")])
    contested = vr.MeetingContext(market="US", meeting_date=date(2025, 5, 14), contested=True)
    assert vr.proposal(election, vr.Item("Elect Director Anna Berg", ["DIRECTOR ELECTIONS"], "issuer"), [], CONTEXT) == "for"
    assert vr.proposal(election, vr.Item("Elect Director Anna Berg", ["DIRECTOR ELECTIONS"], "issuer"), [], contested) is None
    assert vr.proposal(content("auditor_ratification", []), vr.Item("Ratify KPMG LLP as Auditors"), [], CONTEXT) is None
    assert vr.proposal({"positions": []}, vr.Item("Ratify KPMG LLP as Auditors"), [], CONTEXT) is None


@pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set -- opt-in Postgres integration test")
def test_the_dossier_of_an_evaluated_item(db):  # AC-58
    seed_facts()
    activate_starter(db)
    evaluate()
    d = _as("viewer1").get(f"{BASE}/items/M1-3/dossier").json()
    assert d["decision"]["direction"] == "against" and d["confidence"] == "low"
    quantum = next(e for e in d["against"] if e["rule_id"] == "pay.quantum")
    assert (quantum["value"], quantum["limit"]) == ("95", "90")
    assert d["open"] and all(e["outcome"] in ("missing", "not_checked") and e["documents"] == [] for e in d["open"])
    assert (
        d["question"]["kind"] == "say_on_pay"
        and d["question"]["company"] == "Test Corp"
        and d["engagement"] == {"issues": [], "missed_commitments": 0}
    )
    assert (
        {f["fact_key"] for f in d["facts"]} == {"ceo_pay_peer_percentile"}
        and d["facts"][0]["quote"]
        and d["facts"][0]["document"] == "Test Corp 2025 Proxy Statement"
    )
    assert d["prior_year"] is None and d["deadline"] is None and "pay.quantum" in d["decision"]["reason"]
    assert set(d) == {
        "item_id",
        "meeting_id",
        "question",
        "decision",
        "proposal",
        "confidence",
        "against",
        "for",
        "open",
        "facts",
        "prior_year",
        "peers",
        "engagement",
        "deadline",
    }


@pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set -- opt-in Postgres integration test")
def test_the_dossier_of_an_unevaluated_or_unknown_item(db):
    seed_facts()
    d = _as("viewer1").get(f"{BASE}/items/M1-3/dossier").json()
    assert (d["decision"], d["proposal"], d["confidence"], d["against"], d["open"]) == (None, None, None, [], [])
    r = _as("viewer1").get(f"{BASE}/items/NOPE/dossier")
    assert (r.status_code, r.json()["detail"]) == (404, "Unknown item NOPE")


@pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set -- opt-in Postgres integration test")
def test_the_dossier_shows_last_years_votes_and_the_documents_a_search_read(db):
    seed_facts()
    activate_starter(db)
    evaluate()
    with db.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO vote_meetings (meeting_id, source, company_id, issuer_name, meeting_date) VALUES ('M0', 't', 'TC1', 'Test Corp', '2024-05-14T00:00:00+00')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO vote_items (item_id, source, meeting_id, item_number, description, categories, proponent) VALUES ('M0-1', 't', 'M0', '1', 'Advisory Vote to Ratify Named Executive Officers'' Compensation', '{\"SECTION 14A SAY-ON-PAY VOTES\"}', 'issuer')"
            )
        )
        conn.execute(
            text("INSERT INTO vote_decisions (decision_id, source, item_id, vote) VALUES ('D0', 'test', 'M0-1', 'against')")
        )
        conn.execute(
            text(
                "INSERT INTO app_documents (namespace, doc_key, payload, version) VALUES ('vote_gaps', 'M1', CAST(:p AS jsonb), 1)"
            ),
            {"p": '{"status": "done", "results": {}, "documents": [{"form": "10-K", "title": "Test Corp 10-K"}]}'},
        )
    d = _as("viewer1").get(f"{BASE}/items/M1-3/dossier").json()
    assert d["prior_year"]["item_id"] == "M0-1" and [v["vote"] for v in d["prior_year"]["votes"]] == ["against"]
    assert d["open"][0]["documents"] == ["Test Corp 10-K"]
    with db.begin() as conn:
        conn.execute(text("DELETE FROM app_documents WHERE namespace = 'vote_gaps'"))
        conn.execute(
            text(
                "DELETE FROM vote_decisions WHERE decision_id = 'D0'; DELETE FROM vote_items WHERE meeting_id = 'M0'; DELETE FROM vote_meetings WHERE meeting_id = 'M0'"
            )
        )
