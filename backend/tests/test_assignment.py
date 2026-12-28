"""The company analysis ARP writes on its own (`arp/agent/assignment.py`, spec analyst-assignment), on reads made up here."""
import asyncio
import io

import pytest
from openpyxl import load_workbook

from arp.agent import assignment, audit_trail, known_questions
from arp.agent.answer_export import badges
from arp.agent.answer_files import render_answer
from arp.agent.assignment import AssignmentRequest, AssignmentText, SourcedSentence
from arp.agent.assignment_check import Source, checked, recommends
from arp.agent.assignment_tables import with_analysis_tables
from arp.core.auth import Principal
from arp.domains.data_hub import filing_reads

WHO = Principal(user_id="ana", name="ana", role="analyst")
SECTIONS = ["Summary", "Key figures", "Compared with peers", "Why the figures moved", "Risks the company names", "Since the annual report", "Our votes and engagements", "Sources"]
REVENUE = {"alpha": 100, "b": 90, "c": 120, "d": 50, "e": 200, "f": 900, "g": 105}
KEY = "Revenue, USD million"


class Data:
    """Stands in for `run_read`: one sector of seven companies, a report, two filings, no votes."""

    def __init__(self, *, report=True, figures=True, fails=()):
        self.report, self.figures, self.fails, self.peers = report, figures, fails, None

    def __call__(self, routing, _context, _trust_floor, _who):
        if routing.capability in self.fails:
            return {"status": "failed", "result": None, "error": "the read broke"}
        return {"status": "done", "result": getattr(self, routing.capability)(**routing.args)}

    def query_companies(self, columns, company_ids=None, sectors=None, fiscal_year=None, order="desc", limit=10):
        column = columns[0]
        if not self.figures or column["metric"] != "Revenue" or (fiscal_year not in (None, 2025, 2024)):
            return {"rows": [], "columns": [], "companies_without_value": []}
        if company_ids and len(company_ids) > 1:
            self.peers = company_ids[1:]
        ids = company_ids or [c for c, v in REVENUE.items() if v * 1e6 >= column.get("min", 0) and v * 1e6 <= column.get("max", 1e12)]
        less = 20 if fiscal_year == 2024 else 0
        rows = [{"company_id": c, "company": c.title(), "sector": "Materials", KEY: REVENUE[c] - less, "period_end": f"{fiscal_year or 2025}-12-31"} for c in ids]
        rows.sort(key=lambda r: r[KEY], reverse=order == "desc")
        return {"rows": rows[:limit], "columns": [{"key": KEY, "unit": "USD million"}, *[{"key": "Net income / Revenue, %", "unit": "%"}] * (len(columns) > 1)], "companies_without_value": []}

    def read_annual_report(self, company_ids, section, query=None, limit=5):
        text = "Revenue grew by 20 million on copper prices." if query else "Copper prices may fall.\nWe depend on few customers."
        row = {"company_name": "Alpha", "section": section, "text": text, "form": "10-K", "filed_at": "2026-02-20", "url": "https://www.sec.gov/a.htm"}
        return {"rows": [row] if self.report else [], "notes": []}

    def list_filings(self, company_ids, kinds, filed_from, limit):
        assert "ownership" not in kinds and "other" not in kinds  # twenty of them would hide the events
        self.filed_from = filed_from
        return {"rows": [{"filed_at": "2026-05-01", "form": "8-K", "kind": "event", "about": "results", "url": "https://www.sec.gov/b.htm"}], "notes": []}

    def query_votes(self, company_ids):
        return {"summary": {"total_items": 0}}

    def query_stewardship(self, company_ids):
        return {"rows": []}


class Model:
    """Answers each text with the next entry: a list of (sentence, sources), or an exception."""

    def __init__(self, *answers):
        self.answers, self.prompts = list(answers), []

    async def complete_structured(self, *, system, prompt, output_model):
        self.prompts.append(prompt)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return AssignmentText(sentences=[SourcedSentence(text=t, sources=s) for t, s in answer]), None


MOVED, RISKS, SUMMARY = [("Revenue grew by 20 million on copper prices.", [1])], [("Copper prices may fall.", [1])], [("Revenue rose to 100 USD million.", [1])]


def write(monkeypatch, data, model, **request):
    monkeypatch.setattr(assignment, "run_read", data)
    out = asyncio.run(assignment.write(AssignmentRequest(company_id="alpha", company="Alpha", **request), model, WHO))
    parts = [p.partition("\n") for p in out["narrative"].removeprefix("## ").split("\n\n## ")]
    return out, {title: body for title, _, body in parts}


def test_seven_sections_in_order_with_the_texts_word_for_word(monkeypatch):  # AC-1
    data = Data()
    out, said = write(monkeypatch, data, Model(MOVED, RISKS, SUMMARY))
    assert list(said) == SECTIONS
    assert [said[t] for t in ("Summary", "Why the figures moved", "Risks the company names")] == [f"{SUMMARY[0][0]} [Key figures]", f"{MOVED[0][0]} [1]", f"{RISKS[0][0]} [2]"]
    assert said["Sources"].split("\n") == [
        "- [1] 10-K, filed 2026-02-20, Management discussion: “Revenue grew by 20 million on copper prices.” https://www.sec.gov/a.htm",
        "- [2] 10-K, filed 2026-02-20, Risk factors: “Copper prices may fall.” https://www.sec.gov/a.htm"]
    assert said["Key figures"].split("\n")[0] == "- Revenue: 100 USD million in the fiscal year to 2025-12-31, +25.0% on the year before (80)."
    assert (said["Since the annual report"], data.filed_from) == ("- 2026-05-01, 8-K: results", "2026-02-21")
    assert said["Our votes and engagements"] == "ARP holds no votes and no engagements for this company."
    assert (out["status"], out["narrative_unverified"], out["assignment"]["state"]) == ("done", [], "to_approve")


def test_a_figure_no_read_holds_is_left_out_and_named(monkeypatch):  # AC-2
    wrong = [*MOVED, ("Revenue rose 99 %.", [1])]
    model = Model(wrong, wrong, RISKS, SUMMARY)
    out, said = write(monkeypatch, Data(), model)
    assert said["Why the figures moved"] == f"{MOVED[0][0]} [1]" and out["narrative_unverified"] == [99]
    assert "- Revenue rose 99 %." in model.prompts[1]  # it got one more try, with what was wrong


@pytest.mark.parametrize("sources", [[], [40]])
def test_a_sentence_without_a_source_shown_is_left_out(monkeypatch, sources):  # AC-3
    wrong = [("The market is strong.", sources)]
    _, said = write(monkeypatch, Data(), Model(MOVED, wrong, wrong, SUMMARY))
    assert said["Risks the company names"] == assignment.NOT_WRITTEN


def test_without_a_report_the_model_is_asked_only_for_the_summary(monkeypatch):  # AC-4
    model = Model(SUMMARY)
    _, said = write(monkeypatch, Data(report=False), model)
    assert said["Why the figures moved"] == said["Risks the company names"] == "ARP holds no annual report text for this company."
    assert len(model.prompts) == 1


def test_a_management_discussion_without_the_words_is_not_called_missing(monkeypatch):
    class Silent(Data):
        def read_annual_report(self, company_ids, section, query=None, limit=5):
            return {"rows": [], "notes": ["Alpha: no passage holds these words"]} if query else super().read_annual_report(company_ids, section)

    _, said = write(monkeypatch, Silent(), Model(RISKS, SUMMARY))
    assert said["Why the figures moved"] == "The management discussion does not say what moved revenue or profit."


def test_the_figures_stand_when_no_model_answers(monkeypatch):  # AC-5
    out, said = write(monkeypatch, Data(), Model(*[RuntimeError("402")] * 3))
    assert out["status"] == "done" and said["Key figures"].startswith("- Revenue: 100")
    assert {said[t] for t in ("Summary", "Why the figures moved", "Risks the company names")} == {assignment.NOT_WRITTEN}


def test_the_peers_are_the_five_with_the_nearest_revenue(monkeypatch):  # AC-6
    data = Data()
    write(monkeypatch, data, Model(MOVED, RISKS, SUMMARY))
    assert data.peers == ["g", "b", "c", "d", "e"]


def test_named_peers_replace_them(monkeypatch):  # AC-7
    data = Data()
    write(monkeypatch, data, Model(MOVED, RISKS, SUMMARY), peer_ids=["f"])
    assert data.peers == ["f"]


def test_a_company_without_any_figure(monkeypatch):
    _, said = write(monkeypatch, Data(figures=False), Model(MOVED, RISKS, [("Copper prices may fall.", [4])]))
    assert said["Summary"] == "Copper prices may fall. [Risks the company names]"
    assert said["Key figures"] == "ARP holds no figures for this company."
    assert said["Compared with peers"].startswith("ARP holds no sector or no revenue")


def test_the_remark_stands_in_every_prompt(monkeypatch):  # AC-10
    model = Model(MOVED, RISKS, SUMMARY)
    write(monkeypatch, Data(), model, remark="Say more about copper")
    assert len(model.prompts) == 3 and all("Say more about copper" in p for p in model.prompts)


@pytest.mark.parametrize("question, company, peers", [
    ("Company analysis of Nucor", "nucor", []), ("Please write a full company analysis of Nucor vs. Steel Dynamics and Cleveland-Cliffs", "nucor", ["steel dynamics", "cleveland cliffs"]),
    ("Unternehmensanalyse Nucor gegen Steel Dynamics", "nucor", ["steel dynamics"]), ("Analysiere Nucor", "nucor", []), ("Firmenanalyse Nucor", "nucor", []), ("Analyse von Nucor bitte", "nucor", []), ("Analyze Nucor.", "nucor", []),
])
def test_the_words_that_start_it(monkeypatch, question, company, peers):
    monkeypatch.setattr(known_questions, "_company", lambda name, _question: name)
    found = known_questions._ANALYSIS.fullmatch(known_questions._plain(question))
    routing = known_questions._assignment(found, question)
    assert (routing.route, routing.args) == ("assignment", {"company": company, "peers": peers})


def test_a_german_question_gets_a_german_analysis(monkeypatch):
    model = Model([("Der Umsatz stieg um 20 Mio.", [1])], [("Die Kupferpreise können fallen.", [1])], [("Der Umsatz stieg auf 100 Mio. USD.", [1])])
    out, said = write(monkeypatch, Data(), model, language="German")
    assert list(said) == ["Zusammenfassung", "Kennzahlen", "Vergleich mit Wettbewerbern", "Warum sich die Zahlen bewegt haben", "Risiken, die das Unternehmen nennt",
                          "Seit dem Geschäftsbericht", "Unsere Abstimmungen und Engagements", "Quellen"]
    assert said["Kennzahlen"].split("\n")[:2] == ["- Umsatz: 100 Mio. USD im Geschäftsjahr bis 31.12.2025, +25,0 % zum Vorjahr (80).",
                                                  "- Operatives Ergebnis: ARP hat keinen Wert für das neueste Geschäftsjahr."]
    assert said["Vergleich mit Wettbewerbern"].endswith("Verglichen mit den Unternehmen des Sektors Materials mit dem nächsten Umsatz.")
    assert said["Seit dem Geschäftsbericht"] == "- 01.05.2026, 8-K: Ergebnisse"
    assert said["Zusammenfassung"] == "Der Umsatz stieg auf 100 Mio. USD. [Kennzahlen]" and out["narrative_unverified"] == []
    assert all("Write in German." in p for p in model.prompts)


@pytest.mark.parametrize("report, figures", [(False, True), (True, False), (False, False)])
def test_every_fixed_sentence_has_a_german_one(monkeypatch, report, figures):
    _, said = write(monkeypatch, Data(report=report, figures=figures), Model(*[RuntimeError("402")] * 3), language="German")
    assert not any(word in body for body in said.values() for word in ("ARP holds", "ARP could", "Peers", "No "))


@pytest.mark.parametrize("question, language", [("Unternehmensanalyse Nucor", "German"), ("Company analysis of Nucor", "English"), ("Company analysis of Nucor in German", "German"),
                                                ("Firmenanalyse Nucor", "German"), ("Analyse von Nucor bitte", "German"), ("Analyse Nucor", "English")])
def test_the_language_is_that_of_the_question(monkeypatch, question, language):
    monkeypatch.setattr(assignment, "company_id", lambda name: name)
    monkeypatch.setattr(assignment, "_name", lambda cid: cid)
    assert assignment.resolve({"company": "nucor"}, question).language == language


def test_every_event_of_an_8k_has_german_words():
    assert set(filing_reads._ITEMS.values()) <= set(assignment._GERMAN)


def rows(*texts, company="Alpha"):
    return [{"company_name": company, "section": "management_discussion", "text": t, "form": "10-K", "filed_at": "2026-02-20", "url": "https://www.sec.gov/a.htm"} for t in texts]


def test_a_figure_counts_only_when_the_named_passage_holds_it():
    shown = [Source(r["text"], [{"rows": [r]}], passage=r) for r in rows("Our plants are safe.", "Interest rose 7 %.")]
    assert (checked("Revenue fell 7 % because plants are safe.", [1], shown, "Alpha").why, checked("Interest rose 7 %. [2]", [2], shown, "Alpha").why) == ("figure", None)


def test_a_sentence_without_a_name_speaks_of_the_company_of_the_analysis():
    found = {"columns": [{"key": KEY, "unit": "USD million"}], "rows": [{"company": "Nucor Corp", KEY: 30734}, {"company": "Kinder Morgan Inc", KEY: 17540}]}
    shown = [Source("Compared with peers", [found], title="Compared with peers")]
    said = ["Revenue was 17,540 USD million.", "Revenue was 30,734 USD million.", "Kinder Morgan had revenue of 17,540 USD million."]
    assert [checked(s, [1], shown, "Nucor Corporation").why for s in said] == ["figure", None, None]


@pytest.mark.parametrize("text", [
    "Investors should buy the stock.", "We recommend buying the shares.", "The stock is a clear buy.", "The shares are undervalued.", "Analysts rate it a sell.",
    "Investors should reduce their position.", "Buy.", "Wir empfehlen, die Aktie zu kaufen.", "Kaufen.", "Anleger sollten die Aktie halten.", "Die Aktie ist ein klarer Kauf.", "Das Kursziel liegt höher.",
    "We would buy the shares.", "Now is a good time to buy Nucor.", "Buying Nucor makes sense at this level.", "We rate Nucor overweight.", "The stock offers an attractive entry point.", "We should buy Nucor.",
    "Wir würden die Aktie kaufen.", "Jetzt ist ein guter Zeitpunkt, Nucor zu kaufen.", "Ein Kauf der Aktie lohnt sich.", "Die Aktie bietet einen attraktiven Einstieg."])
def test_advice_to_trade_is_left_out(text):
    assert recommends(text, "Nucor Corporation")


@pytest.mark.parametrize("text", [
    "The company plans to sell its steel unit.", "It bought back shares for 2 billion.", "Customers could buy less steel.", "Large shareholders could sell their shares.", "The board recommends a dividend.",
    "The company must reduce its emissions.", "We hold the largest market share in rebar.", "Das Unternehmen will Aktien zurückkaufen.", "Kunden könnten weniger Stahl kaufen.", "The company may sell shares to fund the plant.",
    "The company is a buyer of scrap.", "Der Verkauf der Sparte ist abgeschlossen.",
    "The company says we must buy scrap at higher prices.", "We must sell more steel to cover costs.", "Nucor should sell more steel next year.", "We would buy back shares only with free cash.", "Wir müssen Schrott teurer kaufen."])
def test_what_a_company_does_is_no_advice(text):
    assert not recommends(text, "Nucor Corporation")


@pytest.mark.parametrize("company, text, advice", [
    ("The Boeing Company", "The company says we must sell the unit to cut debt.", False), ("The Boeing Company", "We should sell Boeing.", True),
    ("NUCOR CORP", "We would buy Nucor.", True), ("General Motors Company", "We must sell general parts.", False), ("American Express Company", "We would buy American Express Company.", True)])
def test_a_company_name_means_its_share(company, text, advice):
    assert recommends(text, company) is advice


@pytest.mark.parametrize("fails, sections", [
    (["query_votes"], ["Our votes and engagements"]), (["query_stewardship"], ["Our votes and engagements"]), (["list_filings"], ["Since the annual report"]),
    (["query_companies"], ["Key figures", "Compared with peers"]), (["read_annual_report"], ["Why the figures moved", "Risks the company names", "Since the annual report"]),
])
def test_a_read_that_fails_is_not_told_as_missing_data(monkeypatch, fails, sections):
    _, said = write(monkeypatch, Data(fails=fails), Model(*[RuntimeError("402")] * 3))
    assert [t for t, body in said.items() if assignment.NOT_READ in body] == sections
    assert not any("ARP holds no" in said[t] for t in sections)


def test_the_trail_finds_every_figure_and_works_out_the_change_again(monkeypatch):
    log: list = []
    monkeypatch.setattr(assignment, "run_read", Data())
    for language, change in (("English", "Revenue, change on the year before, %"), ("German", "Umsatz, Veränderung zum Vorjahr, %")):
        log.clear()
        model = Model(MOVED, RISKS, [("Alpha: 100 USD million.", [1])])
        out = asyncio.run(assignment.write(AssignmentRequest(company_id="alpha", company="Alpha", language=language), model, WHO, log=log))
        question = "Company analysis of Alpha" if language == "English" else "Unternehmensanalyse Alpha"
        turn = {**out, "turn_id": "t", "question": question, "standalone_question": question, "reason": "", "route": "assignment"}
        trail = audit_trail.build(turn, log, user_id="ana", context={}, trust_floor="accepted")
        [step] = [s for s in trail.steps if any(t.figures and t.figures[0].expression for t in s.tables)]
        assert [(f.label, f.agrees, f.shown) for f in step.tables[0].figures] == [(change, True, pytest.approx(25))]
        assert len(trail.numbers) >= 6 and {n.found for n in trail.numbers} != {None}
        assert [n for n in trail.numbers if n.found is None and ("Revenue: " in n.sentence or "Umsatz: " in n.sentence or "Alpha: 100" in n.sentence or "copper" in n.sentence)] == []


@pytest.mark.parametrize("language, titles", [("English", ["Key figures", "Compared with peers", "Since the annual report"]), ("German", ["Kennzahlen", "Vergleich mit Wettbewerbern", "Seit dem Geschäftsbericht"])])
def test_the_files_have_one_table_per_part_of_the_analysis(monkeypatch, language, titles):
    out, _ = write(monkeypatch, Data(), Model(MOVED, RISKS, SUMMARY), language=language)
    paper = with_analysis_tables({**out, "question": "x"}, passages=False)["result"]
    assert list(paper) == titles and list(paper[titles[0]][0]) == ["figure", "value", "unit", "fiscal_year_to"]
    assert paper[titles[0]][0]["unit"] == ("USD million" if language == "English" else "Mio. USD") and list(paper[titles[1]][0])[1] == ("Revenue, USD million" if language == "English" else "Umsatz, Mio. USD")
    workbook = load_workbook(io.BytesIO(render_answer("xlsx", {**out, "question": "Analysis", "route": "assignment"})))
    assert workbook.sheetnames[1:] == [*titles[:2], "Annual report" if language == "English" else "Geschäftsbericht", titles[2]]


def test_rows_already_named_for_a_reader_still_make_a_file():
    payload = {"question": "x", "assignment": {"language": "English"}, "capability": "query_companies", "result": {"rows": [{"Company": "Alpha", "Fiscal year to": "2025-12-31"}]}}
    assert with_analysis_tables(payload, passages=False)["result"] == {"Compared with peers": [{"Company": "Alpha", "Fiscal year to": "2025-12-31"}]}


def test_a_german_file_writes_votes_and_dates_in_german():
    vote = {"meeting_date": "2026-05-14T00:00:00+00:00", "issuer_name": "Alpha", "description": "Pay", "vote": "against", "management_recommendation": "for", "rationale": None}
    payload = {"question": "Unternehmensanalyse Alpha", "assignment": {"language": "German"}, "capability": "query_votes", "result": {"rows": [vote]}}
    (row,) = with_analysis_tables(payload, passages=False)["result"]["Abstimmungen"]
    assert [row["meeting_date"], row["vote"], row["management_recommendation"]] == ["14.05.2026", "Dagegen", "Dafür"]


def test_the_sources_name_where_the_figures_come_from_and_never_strata(monkeypatch):
    table = {"method": "x", "columns": ["company", "value 1", "value 1 source"], "rows": [["Alpha", 1, "strata_jrc"], ["B", 2, "sec_company_facts"]]}
    work = assignment._Work(AssignmentRequest(company_id="a", company="Alpha"), WHO, "accepted", None, print, log=[{"kind": "read", "capability": "query_companies", "workings": [table]}])
    assert assignment._sources(work) == "- Key figures and comparison: values stored in ARP from: EU JRC R&D Scoreboard, SEC company facts."


def test_a_number_that_was_left_out_is_not_called_unchecked():
    payload = {"narrative": "x", "narrative_unverified": [99], "assignment": {"language": "English"}, "question": "x"}
    assert badges(payload) == ["Figures left out: 99"]
    payload["narrative_unverified"] = [7.5, 17540.0]
    assert badges(payload) == ["Figures left out: 7.5, 17540"]
    payload["assignment"] = {"language": "German"}
    assert badges(payload) == ["Weggelassene Zahlen: 7,5; 17540"]
