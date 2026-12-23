"""Research Desk: the companies a question names, and one answer per company (spec research-desk-company-table)."""

from __future__ import annotations

import json

import pytest

from arp.config import get_settings
from arp.research_desk.check import DeskAnswer
from arp.research_desk.companies import KnownCompany, named_companies
from arp.research_desk.rows import CompanyRow, joined_answer
from tests.test_desk_api import env  # noqa: F401 -- the fixture

KNOWN = [KnownCompany(i, n, r) for i, n, r in [
    ("RWE", "RWE AG", 1), ("EOAN", "E.ON SE", 1), ("TKA", "thyssenkrupp AG", 1), ("HEI", "Heidelberg Materials AG", 1),
    ("SIE", "Siemens AG", 1), ("ENR", "Siemens Energy AG", 1), ("GHS", "Green Hydrogen Systems A/S", 1), ("SHEL", "Shell plc", 1),
    ("NOREP", "Duke Realty Corp", 0), ("ENI", "ENI SPA", 0), ("TIM", "TIM SA", 0), ("NXT", "NEXT PLC", 0), ("TGT", "TARGET CORP", 0), ("EH2", "Electric Hydrogen Co", 1), ("DUK", "Duke Energy Corporation", 1), ("GOOG", "Alphabet Inc. Class C", 0)]]


@pytest.mark.parametrize(("question", "ids"), [
    ("By which year do RWE, E.ON, thyssenkrupp and Heidelberg Materials stop using coal?", ["RWE", "EOAN", "TKA", "HEI"]),
    ("Has Heidelberg a coal exit year?", ["HEI"]),  # the beginning of the name of a company with a report
    ("What does Siemens Energy plan?", ["ENR"]),  # not also Siemens
    ("What does Duke say about coal?", ["DUK"]),  # Duke Realty has no report, so "Duke" is not it
    ("What does Duke Realty say?", ["NOREP"]),
    ("What did Alphabet's report say?", ["GOOG"]),
    ("Green capex share and what the shell of a building costs", []),
    ("Which companies plan green hydrogen projects?", []),  # a beginning made of ordinary words
    ("What does Green Hydrogen Systems plan?", ["GHS"]),
    ("Who builds an electric hydrogen plant?", []),
    ("What does Electric Hydrogen build?", ["EH2"]),
    ("Next year's capex plans?", []),  # a sentence starts with a capital anyway
    ("What does Next plan?", ["NXT"]),
    ("What is each company's Net Zero Target?", []),
    ("Welche Unternehmen haben ein Target für 2030?", []),
    ("Compare RWE and Eni on coal", ["RWE", "ENI"]),  # the registry stores ENI
    ("Has Tim or TIM a target?", ["TIM"]),
])
def test_the_question_names_its_companies(question, ids):
    found = named_companies(question, KNOWN)
    assert ([c.company_id for c in found.companies], found.ambiguous) == (ids, [])


def test_a_name_two_companies_share_is_asked_back():
    found = named_companies("What is the net zero target of Siemens and RWE?", KNOWN)
    assert [c.company_id for c in found.companies] == ["RWE"]
    assert [(a.term, [c.company_id for c in a.companies]) for a in found.ambiguous] == [("Siemens", ["SIE", "ENR"])]


def test_question_scope_names_companies_or_takes_all_with_a_report(env):  # noqa: F811
    acme = env.folder.parent / "documents" / "acme" / "other"
    acme.mkdir(parents=True)
    (acme / "acme-2025.txt").write_text("Acme plans to stop using coal in 2038.\n")
    (env.folder.parent / "documents" / "empty").mkdir()
    scope = lambda q: env.client.post("/api/desk/question-scope", json={"question": q}).json()  # noqa: E731
    everyone = scope("Which companies name a coal exit year?")
    assert (everyone["named"], everyone["total"]) == (False, 2)
    assert [c["company_id"] for c in everyone["companies"]] == ["acme", "beta"]  # `empty` has no report
    named = scope("What does Acme plan?")  # a folder without a registry name goes by its key
    assert (named["named"], named["companies"], named["total"]) == (True, [{"company_id": "acme", "name": "acme"}], 1)


def _two_companies(env, *names):  # noqa: F811
    docs = env.folder.parent / "documents"
    for name in names:
        (docs / name).mkdir(parents=True, exist_ok=True)
    cid = env.client.post("/api/desk/chats", json={}).json()["id"]
    items = [{"kind": "company", "ref": n} for n in ("beta", *names)]
    assert env.client.put(f"/api/desk/chats/{cid}/scope", json={"items": items}).status_code == 200
    return cid


def test_every_company_gets_its_own_passages_call_and_row(env):  # noqa: F811
    acme = env.folder.parent / "documents" / "acme" / "other"
    acme.mkdir(parents=True)
    (acme / "acme-2025.txt").write_text("Capex of Acme was EUR 5 million.\n" * 200)  # more hits than one shared ranking holds
    out = env.wait(env.ask(_two_companies(env, "acme", "nofiles")))
    assert out["status"] == "done", out["error"]
    rows = out["answer"]["companies"]
    assert [(r["company_id"], r["status"]) for r in rows] == [("beta", "answered"), ("acme", "answered"), ("nofiles", "no_report")]
    assert (rows[0]["answer"], rows[0]["to_check"], rows[0]["source"]) == ("Group capex was EUR 3,100 million.", False, 1)
    assert rows[1]["to_check"] is True  # the stand-in's quote is beta's: it does not count for Acme
    assert [r["sentences"] for r in rows] == [[1], [2], []]
    written = next(s for s in out["stages"] if s["name"] == "write")["detail"]["companies"]
    assert [(r["company_id"], r["status"]) for r in written] == [(r["company_id"], r["status"]) for r in rows]
    assert {s["company_id"] for s in out["sources"]} == {"beta", "acme"}
    assert [s["n"] for s in out["sources"]] == list(range(1, len(out["sources"]) + 1))
    prompts = [c["prompt"] for c in env.model_calls("DeskAnswer")]
    assert len(prompts) == 2 and sum("Company: beta" in p and "Acme" not in p for p in prompts) == 1


def test_a_report_that_cannot_be_read_costs_its_own_row_only(env):  # noqa: F811
    bad = env.folder.parent / "documents" / "bad" / "other"
    bad.mkdir(parents=True)
    (bad / "bad-2025.txt").write_text("  \n")
    rows = env.wait(env.ask(_two_companies(env, "bad")))["answer"]["companies"]
    assert [(r["company_id"], r["status"]) for r in rows] == [("beta", "answered"), ("bad", "unreadable")]


def test_a_question_never_waits_for_the_vectors_of_a_new_report(env, monkeypatch):  # noqa: F811
    monkeypatch.setenv("ARP_EVIDENCE_PROFILE", "lean")
    get_settings.cache_clear()
    embedded = []
    monkeypatch.setattr("arp.retrieval.index._vectors", lambda _dsn, doc, chunks, _s: (embedded.append(doc.title) or [], 0))
    monkeypatch.setattr("arp.retrieval.index._embed_missing", lambda _dsn, doc: embedded.append(doc.title))
    acme = env.folder.parent / "documents" / "acme" / "other"
    acme.mkdir(parents=True)
    env.wait(env.ask(env.chat()))  # beta's report is indexed now, Acme's is not
    (acme / "acme-2025.txt").write_text("Capex of Acme was EUR 5 million.\n")
    out = env.wait(env.ask(_two_companies(env, "acme")))
    assert [(r["company_id"], r["status"]) for r in out["answer"]["companies"]] == [("beta", "answered"), ("acme", "answered")]
    assert "acme" in {s["company_id"] for s in out["sources"]}  # found by its words
    assert embedded == []


def test_a_question_never_starts_docling_for_a_new_pdf(env, monkeypatch):  # noqa: F811
    from arp.ingestion.local_files import cached_parse, parse_file_to_text_with_pages
    from arp.retrieval.content_store_factory import content_store_for
    from tests.pdf_fixtures import make_pdf

    acme = env.folder.parent / "documents" / "acme" / "other"
    acme.mkdir(parents=True)
    pdf = make_pdf(acme / "acme-2025.pdf", ["Annual report", "Capex of Acme was EUR 5 million."], n_pages=2)
    docling = []
    monkeypatch.setattr("arp.ingestion.local_files._extract_pdf_text_local",
                        lambda path, _s: docling.append(path.name) or ("Capex table of Acme: | 2025 | 5 |", [0], []))
    acme_sources = lambda: [(s["text"], s["page"]) for s in env.wait(env.ask(_two_companies(env, "acme")))["sources"] if s["company_id"] == "acme"]  # noqa: E731
    [(text, page)] = acme_sources()
    assert ("Capex of Acme was EUR 5 million." in text, page, docling) == (True, 1, [])
    # once an extraction has parsed the report, the next question reads that parse, and only that one
    cached_parse(content_store_for(get_settings()), pdf, parse_file_to_text_with_pages)
    assert acme_sources() == [("Capex table of Acme: | 2025 | 5 |", 1)]
    assert docling == ["acme-2025.pdf"]


def test_nothing_found_is_a_row_without_an_answer(env):  # noqa: F811
    env.answer({"output": {"found": False, "sentences": [{"text": "The report names capex only.", "citations": []}]}})
    out = env.wait(env.ask(env.chat()))
    [row] = out["answer"]["companies"]
    assert (row["status"], row["answer"], row["to_check"], row["sentences"]) == ("not_found", None, False, [1])


def test_a_failed_model_call_costs_its_own_row_only(env, monkeypatch):  # noqa: F811
    from arp.standins import StandInLLMClient

    real = StandInLLMClient.complete_structured

    async def fail_for_acme(self, **kw):
        if "Company: acme" in kw["prompt"]:
            raise ValueError("boom")
        return await real(self, **kw)

    monkeypatch.setattr(StandInLLMClient, "complete_structured", fail_for_acme)
    acme = env.folder.parent / "documents" / "acme" / "other"
    acme.mkdir(parents=True)
    (acme / "acme-2025.txt").write_text("Capex of Acme was EUR 5 million.\n")
    out = env.wait(env.ask(_two_companies(env, "acme")))
    rows = out["answer"]["companies"]
    assert (out["status"], [r["status"] for r in rows], rows[1]["error"]) == (
        "done", ["answered", "failed"], "The model call failed: boom")


def test_registry_doubles_count_once(monkeypatch, tmp_path):
    from arp.research_desk import companies

    monkeypatch.setenv("ARP_DOCUMENTS_DIR", str(tmp_path))
    get_settings.cache_clear()
    monkeypatch.setattr(companies, "company_names", lambda: {
        "G1": "Alphabet Inc. Class A", "G2": "Alphabet Inc. Class C", "S1": "SIEMENS N AG", "S2": "SIEMENS LTD", "S3": "Siemens AG"})
    for company_id, text in (("G1", "a stub"), ("G2", "the whole report"), ("g2", "")):  # an empty folder of the same key
        (tmp_path / company_id / "10-K").mkdir(parents=True)
        if text:
            (tmp_path / company_id / "10-K" / "10k.txt").write_text(text)
    assert [c.company_id for c in companies.known_companies()] == ["G2", "S2", "S1"]  # two Siemens companies, no report
    get_settings.cache_clear()


def _row(company, text):
    row = CompanyRow(company, company, sources=[{"n": 1, "text": "Capex 1900 of 3100."}])
    row.take(DeskAnswer.model_validate({
        "sentences": [{"text": text, "citations": [{"source": 1, "quote": "Capex 1900 of 3100."}], "calculation": "c1"}],
        "calculations": [{"id": "c1", "label": "Share", "expression": "1900 / 3100 * 100", "unit": "%"}]}))
    return row


def test_calculation_ids_stay_out_of_the_text_and_apart_between_companies():
    answer = joined_answer([_row("a", "The share is 61.3% (c1)."), _row("b", "It is 61.3% [calculation c1].")])
    assert [s["text"] for s in answer["sentences"]] == ["The share is 61.3%.", "It is 61.3%."]
    assert [(s["n"], s["status"], s["calculation"]) for s in answer["sentences"]] == [(1, "calculated", "1.c1"), (2, "calculated", "2.c1")]
    assert [c["id"] for c in answer["calculations"]] == ["1.c1", "2.c1"]
    assert json.dumps(answer)  # it is stored as JSON


def test_a_row_shows_the_page_of_its_own_sentence():
    row = CompanyRow("a", "A", sources=[{"n": 1, "text": "Capex was EUR 5 million."}])
    row.take(DeskAnswer.model_validate({"found": True, "sentences": [
        {"text": "A exits coal in 2038.", "citations": [{"source": 1, "quote": "coal exit 2038"}]},
        {"text": "Capex was EUR 5 million.", "citations": [{"source": 1, "quote": "Capex was EUR 5 million."}]}]}))
    assert (row.as_dict()["to_check"], row.as_dict()["source"]) == (True, None)


def test_a_company_is_told_only_its_own_earlier_answer(env):  # noqa: F811
    acme = env.folder.parent / "documents" / "acme" / "other"
    acme.mkdir(parents=True)
    (acme / "acme-2025.txt").write_text("Capex of Acme was EUR 5 million.\n")
    cid = _two_companies(env, "acme")
    first = env.wait(env.ask(cid))
    assert [r["sentences"] for r in first["answer"]["companies"]] == [[1], [2]]
    env.wait(env.ask(cid, "And the capex the year before?"))
    prompts = [c["prompt"] for c in env.model_calls("DeskAnswer")][-2:]
    text = first["answer"]["sentences"][0]["text"]
    assert [p.split("Sources:")[0].count(text) for p in prompts] == [1, 1]


def test_only_unreadable_reports_are_not_called_missing(env):  # noqa: F811
    bad = env.folder.parent / "documents" / "bad" / "other"
    bad.mkdir(parents=True)
    (bad / "bad-2025.txt").write_text("  \n")
    cid = env.chat("bad")
    assert env.wait(env.ask(cid))["answer"]["sentences"][0]["text"] == "The reports in this chat's scope could not be read."
