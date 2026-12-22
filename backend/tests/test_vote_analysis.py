"""voting-rules-engine slice 5: the model's analysis of an item. The model is replaced by a stand-in. Uses the F-meeting of
test_stewardship_voting_api (its document D1 holds the quotes of F-facts)."""

# ruff: noqa: F811  (the fixtures are imported from test_stewardship_voting_api and used by name)
from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import text

from arp.config import get_settings
from arp.domains.stewardiq import vote_analysis
from arp.domains.stewardiq.vote_analysis import Answer
from arp.stewardship import voting_analysis
from tests.test_stewardship_voting_api import (  # noqa: F401
    BASE,
    DSN,
    _as,
    activate_starter,
    db,
    evaluate,
    head_db,
    items,
    seed_facts,
)

pytestmark = pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set -- opt-in Postgres integration test")
QUOTE = "Test Corp ceo_pay_peer_percentile: 95."  # a sentence of document D1


class Llm:
    """Stands in for the model: an answer per question id (by the question text in the prompt); a question without one fails."""

    def __init__(self, answers):
        self.answers, self.asked = answers, []

    async def complete_structured(self, *, system, prompt, output_model, **kwargs):
        from arp.stewardship import voting_analysis as va

        for q in va.questions("say_on_pay"):
            if q["question"] in prompt:
                self.asked.append(q["id"])
                if q["id"] not in self.answers:
                    raise RuntimeError("no model")
                return self.answers[q["id"]], None
        raise AssertionError("an unknown question")


def dsn(db) -> str:
    return db.url.render_as_string(hide_password=False)


@pytest.fixture(autouse=True)
def analyses_cleared(db):
    """The `db` fixture does not clear the analyses."""
    with db.begin() as conn:
        conn.execute(text("DELETE FROM app_documents WHERE namespace = 'vote_analyses'"))
    yield
    with db.begin() as conn:
        conn.execute(text("DELETE FROM app_documents WHERE namespace = 'vote_analyses'"))


def analyse(db, llm, item="M1-3"):
    voting_analysis.queue(dsn(db), item, "M1", "analyst1")
    asyncio.run(vote_analysis.run_job(dsn(db), get_settings(), llm, item))
    return voting_analysis.get(dsn(db), item)


def test_an_answer_needs_a_quote_that_is_in_the_document(db):  # AC-61
    seed_facts()
    llm = Llm({"pay_performance_link": Answer(value="yes", text="Pay follows targets.", document_id="D1", quote=QUOTE),
               "pay_peer_group": Answer(value="no", text="No peers.", document_id="D1", quote="Pay is set against a peer group of 40 banks."),
               "pay_discretion": Answer(value="yes", text="x", document_id="D9", quote=QUOTE),
               "pay_one_off": Answer(value="not_found"),
               "pay_prior_dissent": Answer(value="yes", text="x", document_id="D1", quote=None)})  # fmt: skip
    log = analyse(db, llm)
    got = {a["question_id"]: a for a in log["answers"]}
    assert log["status"] == "done" and log["model"] == get_settings().llm_model and len(got) == 5
    first = got["pay_performance_link"]
    assert (first["status"], first["value"], first["document_id"], first["document"], first["quote"]) == (
        "answered",
        "yes",
        "D1",
        "Test Corp 2025 Proxy Statement",
        QUOTE,
    )
    assert [got[k]["status"] for k in ("pay_peer_group", "pay_discretion", "pay_one_off", "pay_prior_dissent")] == [
        "not_found"
    ] * 4
    assert got["pay_peer_group"]["quote"] is None and got["pay_peer_group"]["value"] == "not_found"


def test_a_quote_may_differ_in_white_space_and_case(db):
    seed_facts()
    quote = "test corp   ceo_pay_peer_percentile:\n95."
    log = analyse(
        db, Llm({k["id"]: Answer(value="yes", document_id="D1", quote=quote) for k in voting_analysis.questions("say_on_pay")})
    )
    assert {a["status"] for a in log["answers"]} == {"answered"}


def test_an_analysis_does_not_change_the_recommendation(db):  # AC-62
    seed_facts()
    activate_starter(db)
    evaluate()
    before = items()["M1-3"]["recommendation"]
    analyse(db, Llm({"pay_performance_link": Answer(value="yes", text="x", document_id="D1", quote=QUOTE)}))
    assert items()["M1-3"]["recommendation"] == before


def test_an_analysis_where_no_question_could_be_answered_fails(db):
    seed_facts()
    log = analyse(db, Llm({}))
    assert (log["status"], log["error"]) == ("failed", vote_analysis.NO_MODEL)


def test_the_route_refuses_what_an_item_cannot_have(db):  # AC-65
    seed_facts()
    r = _as("analyst1").post(f"{BASE}/items/M1-6/analysis")
    assert (r.status_code, r.json()["detail"]) == (422, "No analysis questions for other")
    assert _as("viewer1").post(f"{BASE}/items/M1-3/analysis").status_code == 403
    assert _as("analyst1").post(f"{BASE}/items/NOPE/analysis").status_code == 404
    with db.begin() as conn:
        conn.execute(text("DELETE FROM vote_governance_facts; DELETE FROM vote_documents"))
    r = _as("analyst1").post(f"{BASE}/items/M1-3/analysis")
    assert (r.status_code, r.json()["detail"]) == (422, "No document for this meeting")
    voting_analysis.queue(dsn(db), "M1-3", "M1", "analyst1")
    assert _as("viewer1").get(f"{BASE}/items/M1-3/analysis").json()["status"] == "queued"


def test_the_route_starts_an_analysis_and_shows_it(db, monkeypatch):  # AC-64a (the backend part)
    from arp.job_runtime.jobs import join_in_process_jobs
    from arp.runtime import job_handlers

    seed_facts()
    assert _as("viewer1").get(f"{BASE}/items/M1-3/analysis").json() == {
        "item_id": "M1-3", "status": None, "started_by": None, "queued_at": None, "finished_at": None, "error": None, "model": None, "answers": [],
    }  # fmt: skip
    monkeypatch.setattr(job_handlers, "build_llm_client", lambda settings: Llm({}))
    r = _as("analyst1").post(f"{BASE}/items/M1-3/analysis")
    assert (r.status_code, r.json()) == (202, {"item_id": "M1-3", "status": "queued"})
    join_in_process_jobs()
    log = _as("viewer1").get(f"{BASE}/items/M1-3/analysis").json()
    assert (log["status"], log["error"], log["started_by"]) == ("failed", vote_analysis.NO_MODEL, "analyst1")
    monkeypatch.setattr(
        job_handlers,
        "build_llm_client",
        lambda settings: Llm({"pay_peer_group": Answer(value="yes", text="Peers named.", document_id="D1", quote=QUOTE)}),
    )
    assert _as("analyst1").post(f"{BASE}/items/M1-3/analysis").status_code == 202
    join_in_process_jobs()
    log = _as("viewer1").get(f"{BASE}/items/M1-3/analysis").json()
    assert log["status"] == "done" and [a["status"] for a in log["answers"]].count("answered") == 1
    assert _as("viewer1").get(f"{BASE}/items/NOPE/analysis").status_code == 404


def test_the_excerpt_keeps_the_paragraphs_that_share_words_with_the_question():
    paragraphs = [f"Filler paragraph number {n} about nothing." for n in range(50)] + [
        "The plan adds shares and dilution is 4 percent of shares outstanding."
    ]
    excerpt = vote_analysis._excerpt("\n\n".join(paragraphs), "Does the plan state the dilution of shares outstanding?", 200)
    assert "dilution is 4 percent" in excerpt and len(excerpt) <= 260
