"""voting-rules-engine slice 5: the analyst dossier of an item. `proposal` is a pure function; the dossier is assembled from the
F-meeting of test_stewardship_voting_api."""

# ruff: noqa: F811  (the fixtures are imported from test_stewardship_voting_api and used by name)
from __future__ import annotations

import json
from datetime import date

import pytest
from sqlalchemy import text

from arp.db.session import transaction
from arp.domains.stewardiq import vote_dossier
from arp.stewardship import voting_rules as vr
from tests.test_stewardship_voting_api import (  # noqa: F401
    BASE,
    CU1,
    DSN,
    _as,
    activate_starter,
    db,
    evaluate,
    head_db,
    post_fact,
    seed_facts,
)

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
        "versions",
        "providers",
        "votes",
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
            {"p": json.dumps({"status": "done", "documents": [], "results": {"0": {"fact_key": "climate_metric_in_pay", "director": None, "status": "not_found", "documents": ["Test Corp 10-K"]}}})},
        )
    d = _as("viewer1").get(f"{BASE}/items/M1-3/dossier").json()
    assert d["prior_year"]["item_id"] == "M0-1" and [v["vote"] for v in d["prior_year"]["votes"]] == ["against"]
    assert {e["issue_id"]: e["documents"] for e in d["open"] if e["outcome"] == "missing"}["pay.esg_metrics"] == ["Test Corp 10-K"]
    assert [e["documents"] for e in d["open"] if e["issue_id"] != "pay.esg_metrics"] == [[]] * (len(d["open"]) - 1)  # per fact, not all
    with db.begin() as conn:
        conn.execute(text("DELETE FROM app_documents WHERE namespace = 'vote_gaps'"))
        conn.execute(
            text(
                "DELETE FROM vote_decisions WHERE decision_id = 'D0'; DELETE FROM vote_items WHERE meeting_id = 'M0'; DELETE FROM vote_meetings WHERE meeting_id = 'M0'"
            )
        )


def sql(db, statement, **params):
    with db.begin() as conn:
        conn.execute(text(statement), params)


def meeting_with_items(db, meeting_id, day, *, with_vote=None, company_id=None, source="t"):
    """A meeting of the test company (by `company_uuid`; `company_id` only when given) with a say-on-pay item and an election of Anna Berg."""
    sql(db, "INSERT INTO vote_meetings (meeting_id, source, company_id, company_uuid, issuer_name, meeting_date) VALUES (:m, :s, :c, :u, 'Test Corp', :d)",
        m=meeting_id, s=source, c=company_id, u=CU1, d=f"{day}T00:00:00+00")  # fmt: skip
    for n, description, categories in (
        (1, "Elect Director Anna Berg", ["DIRECTOR ELECTIONS"]),
        (2, "Elect Director Carl Dahl", ["DIRECTOR ELECTIONS"]),
        (3, "Advisory Vote to Ratify Named Executive Officers' Compensation", ["SECTION 14A SAY-ON-PAY VOTES"]),
    ):
        sql(db, "INSERT INTO vote_items (item_id, source, meeting_id, item_number, description, categories, proponent) VALUES (:i, :s, :m, :n, :d, :c, 'issuer')",
            i=f"{meeting_id}-{n}", s=source, m=meeting_id, n=str(n), d=description, c=categories)  # fmt: skip
        if with_vote:
            sql(db, "INSERT INTO vote_decisions (decision_id, source, item_id, vote) VALUES (:d, 'test', :i, :v)", d=f"{meeting_id}-D{n}", i=f"{meeting_id}-{n}", v=with_vote)


@pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set -- opt-in Postgres integration test")
def test_the_dossier_of_a_demo_meeting_that_has_only_a_registry_id(db):
    """The demo pack's meetings have a `company_uuid` and no `company_id`; the same meeting is there twice."""
    seed_facts()
    activate_starter(db)
    evaluate()
    sql(db, "UPDATE vote_meetings SET company_id = NULL WHERE meeting_id = 'M1'")
    meeting_with_items(db, "M0a", "2024-05-14")
    meeting_with_items(db, "M0b", "2024-05-14", with_vote="against", source="vds")  # the same meeting, with the votes
    meeting_with_items(db, "M00", "2023-05-14", with_vote="for")  # older
    meeting_with_items(db, "M2", "2026-05-14", with_vote="for")  # later
    sql(db, "INSERT INTO stw_engagements (engagement_id, source, company_id, company_uuid, theme, status) VALUES ('E1', 't', 'TC1', :u, 'Pay', 'open'), ('E2', 't', 'TC1', :u, 'Old', 'closed')", u=CU1)  # fmt: skip
    d = _as("viewer1").get(f"{BASE}/items/M1-3/dossier").json()
    assert d["question"]["meeting_date"].startswith("2025-05-14") and d["against"]
    assert (d["prior_year"]["meeting_id"], d["prior_year"]["item_id"]) == ("M0b", "M0b-3")
    assert [v["vote"] for v in d["prior_year"]["votes"]] == ["against"]
    assert [e["theme"] for e in d["engagement"]["issues"]] == ["Pay"]  # not the closed one
    director = _as("viewer1").get(f"{BASE}/items/M1-1/dossier").json()
    assert director["prior_year"]["item_id"] == "M0b-1"  # Anna Berg's item, not Carl Dahl's
    dahl = _as("viewer1").get(f"{BASE}/items/M1-2/dossier").json()
    assert dahl["prior_year"]["item_id"] == "M0b-2"


@pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set -- opt-in Postgres integration test")
def test_last_years_support_is_the_newest_grounded_fact(db):
    seed_facts()
    meeting_with_items(db, "M0", "2024-05-14", with_vote="for")
    sql(db, "UPDATE vote_documents SET text = text || ' Support was 80. Support was 70.' WHERE document_id = 'D1'")
    for value in (80, 70):
        assert post_fact("prior_say_on_pay_support_pct", None, value, quote_text=f"Support was {value}.").status_code == 201
    d = _as("viewer1").get(f"{BASE}/items/M1-3/dossier").json()
    assert d["prior_year"]["support_pct"] == 70


@pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set -- opt-in Postgres integration test")
def test_the_draft_version_keeps_its_reasons(db):
    """Version 0 (the bundled draft) has no rules and no result in its trace: a fired check is still against."""
    seed_facts()
    evaluate()
    d = _as("viewer1").get(f"{BASE}/items/M1-1/dossier").json()
    assert d["decision"]["direction"] == "against" and d["proposal"] is None
    assert d["against"] and all(e["outcome"] == "fired" for e in d["against"])


@pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set -- opt-in Postgres integration test")
def test_a_fired_rule_that_refers_is_open_not_against(db):
    seed_facts()
    activate_starter(db)
    evaluate()
    with db.begin() as conn:
        trace = conn.execute(text("SELECT trace FROM vote_recommendations WHERE item_id = 'M1-3'")).scalar()
        for e in trace:
            if e["rule_id"] == "pay.quantum":
                e["result"] = "refer"
        conn.execute(text("UPDATE vote_recommendations SET trace = CAST(:t AS jsonb) WHERE item_id = 'M1-3'"), {"t": json.dumps(trace)})
    d = _as("viewer1").get(f"{BASE}/items/M1-3/dossier").json()
    assert "pay.quantum" not in [e["rule_id"] for e in d["against"]]
    assert "pay.quantum" in [e["rule_id"] for e in d["open"]]


@pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set -- opt-in Postgres integration test")
def test_the_proposal_and_the_confidence_use_the_version_that_made_the_recommendation(db):
    seed_facts()
    activate_starter(db)
    evaluate()
    from arp.stewardship import voting_rules

    asked = []

    def content_of(version):
        asked.append(version)
        assert version == 1, "the dossier read a version other than the one of the recommendation"
        return voting_rules.starter()

    with transaction(db.url.render_as_string(hide_password=False)) as s:
        d = vote_dossier.build(s, "M1-3", content_of)
    assert asked and d["proposal"] in ("for", "against", "refer", None) and d["decision"]["direction"] == "against"


def entry(outcome="fired", basis="proxy statement", **rest):
    return {"outcome": outcome, "basis": basis, "rule_id": "r", "fact_ids": [], "result": "against", **rest}


def test_confidence():
    forms = {"f1": "DEF 14A", "f2": "10-K", "f3": None}
    rule = {"r": {"when": None, "fires_if": None}}
    confidence = lambda entries, opened=(): vote_dossier._confidence(entries, list(opened), rule, forms)  # noqa: E731
    assert confidence([entry()]) == "high"
    assert confidence([entry()], [entry("missing")]) == "low"  # something is open
    assert confidence([entry("undisclosed", "not disclosed")]) == "low"
    assert confidence([entry("passed", "not disclosed", result=None)]) == "low"  # a rule that passes because nothing was found
    assert confidence([entry(basis="other document")]) == "medium"
    assert confidence([entry(basis="computed", fact_ids=["f1", "f3"])]) == "high"  # computed from this year's proxy statement alone
    assert confidence([entry(basis="computed", fact_ids=["f1", "f2"])]) == "medium"
    assert confidence([entry(basis="computed")]) == "medium"  # no fact behind it
    assert confidence([entry(basis="context", fact_ids=["f2"])]) == "medium"  # a sector condition hides the 10-K fact
    assert confidence([entry(basis="context", fact_ids=["f1"])]) == "high"


@pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set -- opt-in Postgres integration test")
def test_every_kind_of_trace_entry_lands_where_it_belongs(db):
    seed_facts()
    activate_starter(db)
    evaluate()
    kept = {"issue_id": "p.x", "rule_id": None, "level": "house", "fact_ids": [], "result": None, "value": None, "limit": None, "basis": "proxy statement", "rationale": None}
    trace = [
        {**kept, "rule_id": "r.passed", "outcome": "passed", "reason": "within the limit"},
        {**kept, "rule_id": "r.fired_for", "outcome": "fired", "result": "for", "reason": "good"},
        {**kept, "rule_id": "r.undisclosed", "outcome": "undisclosed", "result": "against", "basis": "not disclosed", "reason": "not disclosed: x"},
        {**kept, "rule_id": None, "issue_id": "p.y", "outcome": "not_checked", "level": None, "reason": "no rule checks this position"},
        {**kept, "rule_id": None, "issue_id": "engine.decision", "outcome": "decided", "level": None, "reason": "against: r.undisclosed"},
    ]
    sql(db, "UPDATE vote_recommendations SET trace = CAST(:t AS jsonb), final_direction = 'for' WHERE item_id = 'M1-3'", t=json.dumps(trace))
    d = _as("viewer1").get(f"{BASE}/items/M1-3/dossier").json()
    assert [e["rule_id"] for e in d["for"]] == ["r.passed", "r.fired_for"]
    assert [e["rule_id"] for e in d["against"]] == ["r.undisclosed"]
    assert [e["issue_id"] for e in d["open"]] == ["p.y"] and d["open"][0]["documents"] == []
    assert d["decision"]["final_direction"] == "for" and d["decision"]["reason"] == "against: r.undisclosed"
    assert d["confidence"] == "low"


@pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set -- opt-in Postgres integration test")
def test_the_dossier_shows_the_item_under_other_versions_the_providers_and_the_votes_filed(db):
    seed_facts()
    activate_starter(db)
    evaluate()
    stored = _as("viewer1").get(f"{BASE}/items/M1-3/dossier").json()
    assert (stored["versions"], stored["providers"]) == ([], []) and [v["vote"] for v in stored["votes"]] == ["against"]
    d = _as("viewer1").get(f"{BASE}/items/M1-3/dossier?versions=1&versions=0&versions=1").json()
    one, zero = d["versions"]  # in the order asked, each once
    assert (one["version"], zero["version"]) == (1, 0)
    assert one["direction"] == stored["decision"]["direction"] and one["trace"][-1]["reason"] == one["reason"] == stored["decision"]["reason"]
    assert [e["rule_id"] for e in one["trace"] if e["outcome"] == "fired" and e["result"] == "against"] == [e["rule_id"] for e in stored["against"]]
    assert one["proposal"] is not None and one["proposal"] == stored["proposal"]
    assert zero["proposal"] is None and zero["trace"] and zero["direction"] and zero["reason"] == ""  # the draft gives no reason
    again = _as("viewer1").get(f"{BASE}/items/M1-3/dossier").json()
    assert again["decision"] == stored["decision"]  # nothing was stored
    assert _as("viewer1").get(f"{BASE}/items/M1-3/dossier?versions=9").json()["detail"] == "Unknown version 9"
    assert _as("viewer1").get(f"{BASE}/items/M1-3/dossier?versions=0&versions=1&versions=2&versions=3&versions=4&versions=5&versions=6").status_code == 422
    for n, (provider, status, recommendation, item) in enumerate(
        (("iss", "accepted", "against", "M1-3"), ("glass", "accepted", None, "M1-3"), ("iss", "quarantined", "for", "M1-3"), ("iss", "accepted", "for", "M1-4"))
    ):
        sql(db, "INSERT INTO vote_provider_recommendations (file, line, provider, recommendation, item_id, status) VALUES (:f, :l, :p, :r, :i, :s)",
            f=f"{provider}/recs.csv", l=n, p=provider, r=recommendation, i=item, s=status)  # fmt: skip
    providers = _as("viewer1").get(f"{BASE}/items/M1-3/dossier").json()["providers"]
    assert providers == [
        {"provider": "glass", "recommendation": None, "file": "glass/recs.csv"},
        {"provider": "iss", "recommendation": "against", "file": "iss/recs.csv"},
    ]  # the quarantined row and the row of another item are left out
    sql(db, "DELETE FROM vote_provider_recommendations")
    sql(db, "INSERT INTO vote_decisions (decision_id, source, item_id, vote) VALUES ('D3b', 'test', 'M1-3', 'for')")
    sql(db, "INSERT INTO vote_npx_rows (file, line, status, reason, decision_id) VALUES ('npx.csv', 1, 'quarantined', 'duplicate_row', 'D3'), ('npx.csv', 2, 'accepted', NULL, 'D3b')")
    # D3b is an accepted N-PX row: it stays
    again = _as("viewer1").get(f"{BASE}/items/M1-3/dossier").json()
    assert [v["vote"] for v in again["votes"]] == ["for"]  # D3 (against) was quarantined on import
    sql(db, "DELETE FROM vote_npx_rows; DELETE FROM vote_decisions WHERE decision_id = 'D3b'")
