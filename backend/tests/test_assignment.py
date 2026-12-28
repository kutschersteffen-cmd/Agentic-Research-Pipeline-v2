"""The company analysis ARP writes on its own (`arp/agent/assignment.py`, spec analyst-assignment), on reads made up here."""
import asyncio

import pytest

from arp.agent import assignment, known_questions
from arp.agent.assignment import AssignmentRequest, AssignmentText, SourcedSentence
from arp.core.auth import Principal
from arp.domains.data_hub import filing_reads

WHO = Principal(user_id="ana", name="ana", role="analyst")
SECTIONS = ["Summary", "Key figures", "Compared with peers", "Why the figures moved", "Risks the company names", "Since the annual report", "Our votes and engagements"]
REVENUE = {"alpha": 100, "b": 90, "c": 120, "d": 50, "e": 200, "f": 900, "g": 105}
KEY = "Revenue, USD million"


class Data:
    """Stands in for `run_read`: one sector of seven companies, a report, two filings, no votes."""

    def __init__(self, *, report=True, figures=True):
        self.report, self.figures, self.peers = report, figures, None

    def __call__(self, routing, _context, _trust_floor, _who):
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
        return {"rows": rows[:limit], "columns": [{"key": KEY, "unit": "USD million"}], "companies_without_value": []}

    def read_annual_report(self, company_ids, section, query=None, limit=5):
        text = "Revenue grew by 20 million on copper prices." if query else "Copper prices may fall.\nWe depend on few customers."
        row = {"company_name": "Alpha", "section": section, "text": text, "form": "10-K", "filed_at": "2026-02-20", "url": "https://www.sec.gov/a.htm"}
        return {"rows": [row] if self.report else [], "notes": []}

    def list_filings(self, company_ids, filed_from, limit):
        self.filed_from = filed_from
        return {"rows": [{"filed_at": "2026-05-01", "form": "8-K", "kind": "event", "about": "results"}, {"filed_at": "2026-04-01", "form": "4", "kind": "other", "about": ""}], "notes": []}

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
    assert [said[t] for t in ("Summary", "Why the figures moved", "Risks the company names")] == [SUMMARY[0][0], MOVED[0][0], RISKS[0][0]]
    assert said["Key figures"].split("\n")[0] == "- Revenue: 100 USD million in the fiscal year to 2025-12-31, +25.0% on the year before (80)."
    assert (said["Since the annual report"], data.filed_from) == ("- 2026-05-01, 8-K: results", "2026-02-21")
    assert said["Our votes and engagements"] == "ARP holds no votes and no engagements for this company."
    assert (out["status"], out["narrative_unverified"], out["assignment"]["state"]) == ("done", [], "to_approve")


def test_a_figure_no_read_holds_is_left_out_and_named(monkeypatch):  # AC-2
    wrong = [*MOVED, ("Revenue rose 99 %.", [1])]
    model = Model(wrong, wrong, RISKS, SUMMARY)
    out, said = write(monkeypatch, Data(), model)
    assert said["Why the figures moved"] == MOVED[0][0] and out["narrative_unverified"] == [99]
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
    assert said["Key figures"] == "ARP holds no figures for this company."
    assert said["Compared with peers"].startswith("ARP holds no sector or no revenue")


def test_the_remark_stands_in_every_prompt(monkeypatch):  # AC-10
    model = Model(MOVED, RISKS, SUMMARY)
    write(monkeypatch, Data(), model, remark="Say more about copper")
    assert len(model.prompts) == 3 and all("Say more about copper" in p for p in model.prompts)


@pytest.mark.parametrize("question, company, peers", [
    ("Company analysis of Nucor", "nucor", []), ("Please write a full company analysis of Nucor vs. Steel Dynamics and Cleveland-Cliffs", "nucor", ["steel dynamics", "cleveland cliffs"]),
    ("Unternehmensanalyse Nucor gegen Steel Dynamics", "nucor", ["steel dynamics"]), ("Analysiere Nucor", "nucor", []), ("Analyze Nucor.", "nucor", []),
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
                          "Seit dem Geschäftsbericht", "Unsere Abstimmungen und Engagements"]
    assert said["Kennzahlen"].split("\n")[:2] == ["- Umsatz: 100 Mio. USD im Geschäftsjahr bis 31.12.2025, +25,0 % zum Vorjahr (80).",
                                                  "- Operatives Ergebnis: ARP hat keinen Wert für das neueste Geschäftsjahr."]
    assert said["Vergleich mit Wettbewerbern"].endswith("Verglichen mit den Unternehmen des Sektors Materials mit dem nächsten Umsatz.")
    assert said["Seit dem Geschäftsbericht"] == "- 01.05.2026, 8-K: Ergebnisse"
    assert said["Zusammenfassung"] == "Der Umsatz stieg auf 100 Mio. USD." and out["narrative_unverified"] == []
    assert all("Write in German." in p for p in model.prompts)


@pytest.mark.parametrize("report, figures", [(False, True), (True, False), (False, False)])
def test_every_fixed_sentence_has_a_german_one(monkeypatch, report, figures):
    _, said = write(monkeypatch, Data(report=report, figures=figures), Model(*[RuntimeError("402")] * 3), language="German")
    assert not any(word in body for body in said.values() for word in ("ARP holds", "ARP could", "Peers", "No "))


@pytest.mark.parametrize("question, language", [("Unternehmensanalyse Nucor", "German"), ("Company analysis of Nucor", "English"), ("Company analysis of Nucor in German", "German")])
def test_the_language_is_that_of_the_question(monkeypatch, question, language):
    monkeypatch.setattr(assignment, "company_id", lambda name: name)
    monkeypatch.setattr(assignment, "_name", lambda cid: cid)
    assert assignment.resolve({"company": "nucor"}, question).language == language


def test_every_event_of_an_8k_has_german_words():
    assert set(filing_reads._ITEMS.values()) <= set(assignment._GERMAN)
