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
from arp.domains.stewardiq.vote_dossier_schema import build_ballot_schema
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
        self.answers, self.asked, self.prompts = answers, [], []

    async def complete_structured(self, *, system, prompt, output_model, **kwargs):
        from arp.stewardship import voting_analysis as va

        for q in va.questions("say_on_pay"):
            if q["question"] in prompt:
                self.asked.append(q["id"])
                self.prompts.append(prompt)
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
    asyncio.run(vote_analysis.run_job(dsn(db), get_settings(), llm, item, build_ballot_schema()))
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
    assert _as("viewer1").get(f"{BASE}/items/M1-6/analysis").json()["questions"] == 0  # AC-70d: the screen has no button then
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
        "item_id": "M1-3", "status": None, "started_by": None, "queued_at": None, "finished_at": None, "error": None, "model": None, "answers": [], "questions": 5,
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


def test_the_excerpt_finds_the_sentence_in_a_document_of_one_line():
    """The demo pack's filings are one line of a million characters."""
    filler = " ".join(f"Filler sentence number {n} about nothing at all." for n in range(30_000))
    line = filler[:600_000] + " The plan allows repricing of options without shareholder approval. " + filler[600_000:]
    assert "\n" not in line and len(line) > 1_000_000
    excerpt = vote_analysis._excerpt(line, "Does the plan allow repricing of options or stock appreciation rights without shareholder approval?", 4_800)
    assert "allows repricing of options without shareholder approval" in excerpt and len(excerpt) <= 4_800


def test_words_every_question_shares_do_not_decide_the_excerpt():
    lorem = "lorem ipsum dolor " * 25  # a piece is about one sentence of this size
    filler = [f"The proxy statement does state topic {n} {lorem}." for n in range(40)]
    peer = f"The peer group is named in the table {lorem}."  # two rare words against three that every piece has
    excerpt = vote_analysis._excerpt(" ".join([*filler, peer]), "Does the proxy statement name the peer group used to set executive pay?", 600)
    assert "peer group is named" in excerpt


def test_the_excerpt_keeps_a_three_letter_word_such_as_say_on_pay():
    lorem = "lorem ipsum dolor " * 25
    filler = [f"Filler piece {n} about {lorem}." for n in range(40)]
    vote = f"Approximately 86% of the votes cast supported our say-on-pay proposal last year {lorem}."
    question = "How was the say-on-pay score?"  # only the three-letter words point at the piece
    assert "say-on-pay proposal" in vote_analysis._excerpt(" ".join([*filler, vote]), question, 600)


def test_short_words_of_a_question_without_a_hyphen_do_not_move_the_excerpt():
    lorem = "lorem ipsum dolor " * 25
    filler = [f"The are old new pay set for {n} {lorem}." for n in range(40)]
    target = f"Our targets come first {lorem}."
    question = "Are the old new pay set for targets?"
    assert "Our targets come first" in vote_analysis._excerpt(" ".join([*filler, target]), question, 600)


def test_a_document_without_a_word_of_the_question_starts_the_excerpt():
    assert vote_analysis._excerpt("Alpha beta gamma. " * 500, "Zzzz qqqq?", 200).startswith("Alpha beta gamma.")
    assert vote_analysis._excerpt("", "Anything at all?", 200) == ""


def test_five_documents_share_the_limit(db):
    seed_facts()
    docs = [{"document_id": f"X{n}", "title": f"Doc {n}", "text": " ".join(f"Sentence {n}-{i} of a long filing." for i in range(5_000))} for n in range(5)]
    llm = Llm({})
    with pytest.raises(RuntimeError):
        asyncio.run(vote_analysis.answer_question(llm, voting_analysis.questions("say_on_pay")[0]["question"], "item", docs))
    assert len(llm.prompts[0]) < vote_analysis.EXCERPT_CHARS + 2_000


@pytest.mark.parametrize("quote", ["", " ", "a", "-"])
def test_a_blank_or_one_letter_quote_is_no_evidence(db, quote):
    seed_facts()
    doc = {"document_id": "D1", "title": "T", "text": "A plan, a table - and more."}
    assert vote_analysis.checked(Answer(value="yes", document_id="D1", quote=quote), [doc])["status"] == "not_found"


def test_a_quote_of_one_word_is_no_evidence():
    doc = {"document_id": "D1", "title": "T", "text": "The pay of the chief executive rose."}
    assert vote_analysis.checked(Answer(value="yes", document_id="D1", quote="pay"), [doc])["status"] == "not_found"
    assert vote_analysis.checked(Answer(value="yes", document_id="D1", quote="pay of the chief"), [doc])["status"] == "answered"


def test_a_contested_election_has_its_own_questions(db):
    seed_facts()
    with pytest.raises(vote_analysis.VoteRefused) as refused:
        vote_analysis._load(dsn(db), "M1-1")
    assert refused.value.message == "No analysis questions for director_election"
    with db.begin() as conn:
        conn.execute(text("INSERT INTO vote_items (item_id, source, meeting_id, item_number, description, categories, proponent) VALUES ('M1-8', 't', 'M1', '8', 'Elect Director Nina Voss', '{\"DIRECTOR ELECTIONS\"}', 'shareholder')"))
    asked = vote_analysis._load(dsn(db), "M1-1")[0]
    assert [q["id"] for q in asked] == [q["id"] for q in voting_analysis.questions("director_election", True)]
    assert asked and all(q["id"].startswith("contest_") for q in asked)


def test_a_quote_may_differ_in_apostrophes_and_hyphens():
    doc = {"document_id": "D1", "title": "T", "text": "The Company\u2019s long\u2011term plan gives awards that vest over three years."}
    got = vote_analysis.checked(Answer(value="yes", document_id="D1", quote="The Company's long-term plan gives awards"), [doc])
    assert got["status"] == "answered"


def test_the_documents_of_a_meeting_with_only_a_registry_id(db):
    """A demo meeting has no company id: its documents are the ones its facts were read from; the proxy statement of this meeting
    comes first, a filing after the meeting is left out."""
    seed_facts()
    with db.begin() as conn:
        conn.execute(text("UPDATE vote_meetings SET company_id = NULL WHERE meeting_id = 'M1'"))
        for n in range(6):  # newer than D1, of the same company but not read for this meeting
            conn.execute(text("INSERT INTO vote_documents (document_id, company_id, title, form, filed_at, sha256, text) VALUES (:i, 'TC1', :t, '10-K', :d, 'x', 'Other filing.')"),
                         {"i": f"N{n}", "t": f"Other {n}", "d": f"2025-04-0{n + 1}"})  # fmt: skip
        conn.execute(text("UPDATE vote_documents SET filed_at = '2025-03-01' WHERE document_id = 'D1'"))
        conn.execute(text("INSERT INTO vote_documents (document_id, company_id, title, form, filed_at, sha256, text) VALUES ('LATE', 'TC1', 'After', 'DEF 14A', '2025-06-01', 'x', 'Too late.')"))
        conn.execute(text("UPDATE vote_governance_facts SET document_id = 'LATE' WHERE fact_key = 'attendance_pct'"))
    assert vote_analysis.check_request(dsn(db), "M1-3") == "M1"
    llm = Llm({})
    analyse(db, llm)
    prompt = llm.prompts[0]
    assert "[document D1]" in prompt and "Too late." not in prompt and "Other filing." not in prompt  # D1 read for the meeting, no company id to find the rest
    sql_ids = [d["document_id"] for d in _documents_of(db)]
    assert sql_ids == ["D1"]


def _documents_of(db):
    from arp.db.session import transaction

    with transaction(dsn(db)) as s:
        meeting = vote_analysis.vote_store._meeting(s, "M1")
        return vote_analysis._documents(s, meeting)


def test_the_proxy_statement_of_the_meeting_comes_before_newer_filings(db):
    seed_facts()
    with db.begin() as conn:
        for n in range(6):
            conn.execute(text("INSERT INTO vote_documents (document_id, company_id, title, form, filed_at, sha256, text) VALUES (:i, 'TC1', :t, '10-K', :d, 'x', 'Other filing.')"),
                         {"i": f"N{n}", "t": f"Other {n}", "d": f"2025-04-0{n + 1}"})  # fmt: skip
        conn.execute(text("UPDATE vote_documents SET filed_at = '2025-03-01' WHERE document_id = 'D1'"))
        conn.execute(text("INSERT INTO vote_documents (document_id, company_id, title, form, filed_at, sha256, text) VALUES ('LATE', 'TC1', 'After', '10-K', '2025-06-01', 'x', 'Too late.')"))
    ids = [d["document_id"] for d in _documents_of(db)]
    assert ids[0] == "D1" and "LATE" not in ids and len(ids) == vote_analysis.MAX_DOCUMENTS


def test_a_failed_analysis_keeps_the_answers_with_their_own_model_and_time(db):
    seed_facts()
    first = analyse(db, Llm({"pay_peer_group": Answer(value="yes", text="Peers.", document_id="D1", quote=QUOTE)}))
    assert first["status"] == "done" and first["model"]
    second = analyse(db, Llm({}))
    assert second["status"] == "failed" and second["error"] == vote_analysis.NO_MODEL
    assert (second["answers"], second["model"], second["finished_at"]) == (first["answers"], first["model"], first["finished_at"])
    queued = voting_analysis.queue(dsn(db), "M1-3", "M1", "analyst1") or voting_analysis.get(dsn(db), "M1-3")
    assert (queued["status"], queued["answers"], queued["model"]) == ("queued", first["answers"], first["model"])


def test_answers_the_model_gives_in_a_wrong_shape_are_not_a_missing_model(db):
    seed_facts()

    class Odd(Llm):
        async def complete_structured(self, *, system, prompt, output_model, **kwargs):
            output_model.model_validate({"value": "maybe"})  # a pydantic error, as a model answer that is no Answer gives

    log = analyse(db, Odd({}))
    assert (log["status"], log["error"]) == ("failed", vote_analysis.BAD_ANSWERS)


def test_a_crash_in_the_job_ends_the_analysis_not_running(db, monkeypatch):
    from arp.job_runtime.jobs import join_in_process_jobs
    from arp.runtime import job_handlers

    seed_facts()

    async def crash(*args, **kwargs):
        raise RuntimeError("worker crashed")

    monkeypatch.setattr(job_handlers, "build_llm_client", lambda settings: Llm({}))
    monkeypatch.setattr(job_handlers.vote_analysis_job, "run_job", crash)
    assert _as("analyst1").post(f"{BASE}/items/M1-3/analysis").status_code == 202
    join_in_process_jobs()
    log = _as("viewer1").get(f"{BASE}/items/M1-3/analysis").json()
    assert (log["status"], log["error"]) == ("failed", "RuntimeError: worker crashed")
    job_handlers.vote_analysis_gave_up({"item_id": "M1-3", "settings": {}}, "interrupted")  # a lost worker ends it too
    assert _as("viewer1").get(f"{BASE}/items/M1-3/analysis").json()["status"] == "failed"


def test_a_case_file_without_cases_is_refused(tmp_path):
    from typer.testing import CliRunner

    from arp.cli.voting import voting_app

    cases = tmp_path / "cases.json"
    cases.write_text('{"cases": []}')
    result = CliRunner().invoke(voting_app, ["analysis-golden", "--cases", str(cases)])
    assert result.exit_code == 1 and "no cases" in result.output
