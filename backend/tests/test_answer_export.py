"""Answer export (spec answer-export, slice 1): the answer model, the four files and the `%` rule of the narrative check."""
from __future__ import annotations

import io
import sys
import uuid

import pytest
from docx import Document
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from pptx import Presentation
from pypdf import PdfReader

from arp.agent.answer_export import answer_figures, answer_tables, company_names, format_value, plain_lines, with_earlier_reads
from arp.agent.narrative_check import unverified_numbers
from arp.api.auth import current_user
from arp.api.routers import agent_export
from arp.core.auth import Principal
from arp.core.errors import NotConfigured

HSBC = "a93ff1d7-94cd-4aa1-abf6-f74a4361ce76"
DAX = {
    "question": "Top 10 holdings of the DAX", "route": "code", "narrative": "SAP is the largest holding at 11.77%.",
    "result": {"top10": [{"name": "SAP", "rank": 1, "company_id": "f71d8024-e24e-4e9b-907f-db474168f458",
                          "weight_pct": 11.765069175883152}],
               "portfolio": "DAX", "portfolio_id": "portfolio_dax", "combined_weight_pct": 64.95},
}
QUANT = {"question": "Largest holding per sector", "route": "code", "result": [
    {"sector": "Financials", "largest_holding_company_id": HSBC, "largest_holding_share_of_sector": 0.0894479562067889,
     "sector_weight_pct": 24.090954602182702}]}
THEME = {"question": "Electrolyser makers", "route": "read", "capability": "query_themes", "result": {
    "taxonomy": {"taxonomy_id": "t"}, "activities": [{"activity_id": "a1", "name": "Electrolyser making"}],
    "exposures": [{"company_id": "7c3df530-407b-468c-9459-b0957ddeb6c8", "company_name": "RWE AG", "share": 0.5},
                  {"company_id": "00000000-0000-4000-8000-000000000001", "company_name": "X", "share": 0.25}]}}
BLOCKED = {**DAX, "narrative": "Our engagement caused the company to adopt targets."}


@pytest.fixture
def client(pg):
    app = FastAPI()
    app.include_router(agent_export.router)
    app.dependency_overrides[current_user] = lambda: Principal(user_id="u1", name="Approver", role="approver")
    return TestClient(app)


def _export(client, fmt, body):
    return client.post(f"/api/agent/turns/export/{fmt}", json=body)


@pytest.mark.parametrize(("key", "value", "text"), [
    ("weight_pct", 11.765069175883152, "11.77 %"), ("value", 53242042.0, "53,242,042"),
    ("share", 0.0894479562067889, "0.08945"), ("year", 2024, "2024"), ("count", 141008450, "141,008,450"),
    ("x", None, "—"), ("x", True, "Yes"), ("x", False, "No"), ("x", 0.0, "0"), ("share", 0.5, "0.5"),
    ("weight_pct", None, "—"), ("x", {"a": 1}, "…"), ("x", "text", "text"), ("d", "2026-05-27T00:00:00+00:00", "2026-05-27"), ("d", "2026-05-27T09:30:00Z", "2026-05-27T09:30:00Z"), ("x", -1234.5, "-1,234"),
])
def test_format_value(key, value, text):
    assert format_value(key, value) == text


def test_figures_are_the_summary_or_the_results_own_scalars():
    assert answer_figures(DAX["result"]) == [("portfolio", "Portfolio", "DAX"), ("combined_weight_pct", "Combined Weight Pct", 64.95)]
    assert answer_figures({"summary": {"n": 3, "nested": {}, "gone": None}, "answer_text": "t"}) == [("n", "N", 3)]
    assert answer_figures([{"a": 1}]) == []


def test_nested_figures_are_figures_and_a_comparison_has_a_row_per_read():
    def plan(company: str, walk: float) -> dict:
        return {"company": company, "company_id": "X", "figures": {"walk_share_pct": walk}, "older_runs": [], "answer_text": "t"}

    assert answer_figures(plan("RWE", 38.2)) == [("walk_share_pct", "Walk Share Pct", 38.2), ("company", "Company", "RWE")]
    compared = with_earlier_reads({"capability": "query_transition_plan", "result": plan("BASF", 32.4),
                                   "earlier_reads": [{"capability": "query_transition_plan", "result": plan("RWE", 38.2)}]})
    assert answer_tables(compared["result"], {}) == [("Query Transition Plan Figures", [
        {"company": "RWE", "walk_share_pct": 38.2}, {"company": "BASF", "walk_share_pct": 32.4}])]


def test_figures_stop_at_eight():
    figures = answer_figures({f"k{i}": i for i in range(10)})
    assert [(k, label) for k, label, _ in figures] == [(f"k{i}", f"K{i}") for i in range(8)]


def test_every_list_of_rows_is_a_table():
    tables = answer_tables(THEME["result"], {})
    assert [t for t, _ in tables] == ["Activities", "Exposures"]
    assert list(tables[1][1][0]) == ["company_name", "share"]


def test_company_ids_become_names_and_unknown_ids_stay():
    [(title, rows)] = answer_tables(QUANT["result"], {HSBC: "HSBC HOLDINGS PLC"})
    assert title == "Result"
    assert list(rows[0]) == ["sector", "largest_holding_company", "largest_holding_share_of_sector", "sector_weight_pct"]
    assert rows[0]["largest_holding_company"] == "HSBC HOLDINGS PLC"
    unknown = "00000000-0000-4000-8000-000000000002"
    [(_, rows)] = answer_tables([{"company_id": unknown, "x": 1}], {})
    assert rows == [{"company": unknown, "x": 1}]


VOTE = {"meeting_id": "m1", "meeting_date": "2026-05-14", "meeting_type": "AGM", "company_id": HSBC, "stw_company_id": HSBC,
        "issuer_name": "HSBC", "item_id": "i1", "item_number": "3", "description": "Elect X", "vote": "AGAINST",
        "management_recommendation": "FOR", "categories": ["CAPITAL STRUCTURE", "BOARD"], "provenance": {"as_of": "2026-11-02"}}


def test_a_table_leads_with_the_date_and_a_vote_with_who_what_and_how_and_ends_with_ids():  # S2-01: Word cut both
    [(_, rows)] = answer_tables([VOTE], {HSBC: "HSBC HOLDINGS PLC"})
    cols = list(rows[0])
    assert cols[:6] == ["meeting_date", "issuer_name", "description", "vote", "management_recommendation", "company"]
    assert cols[-2:] == ["meeting_id", "item_id"] and "provenance" not in cols and rows[0]["company"] == "HSBC HOLDINGS PLC"
    facts = {"field_id": "revenue", "company_id": HSBC, "basis": "reported", "value": 5.0, "unit": "EUR", "period_end": "2025-12-31",
             "tier": "accepted", "stored_field_id": "r", "citations": ["c1"]}
    [(_, rows)] = answer_tables([facts], {HSBC: "HSBC HOLDINGS PLC"})
    assert list(rows[0])[:5] == ["period_end", "field_id", "company", "value", "unit"] and list(rows[0])[-2:] == ["stored_field_id", "citations"]


def test_a_reopened_facts_table_keeps_the_metric_the_company_and_the_value_in_the_first_six():  # review of #814: JSONB order
    keys = ["tier", "unit", "basis", "value", "source", "field_id", "citations", "company_id", "period_end", "valid_from"]
    facts = dict.fromkeys(keys, "x") | {"company_id": HSBC}
    first_six = list(answer_tables([facts], {HSBC: "HSBC"})[0][1][0])[:6]
    assert {"period_end", "field_id", "company", "value", "unit"} <= set(first_six)


def test_a_provider_field_id_is_shown_without_the_dropped_word():
    assert format_value("field_id", "prov:strata_jrc:revenue") == "prov:jrc:revenue"


def test_a_list_of_scalars_is_joined_and_a_dict_is_still_dotted():  # S2-06
    assert format_value("categories", ["A", "B"]) == "A, B" and format_value("categories", []) == "—"
    assert format_value("x", [{"a": 1}]) == "…"


def test_excel_shows_a_list_cell_joined(client):  # S2-06
    wb = load_workbook(io.BytesIO(_export(client, "xlsx", {"question": "q", "result": [VOTE]}).content))
    sheet = wb["Result"]
    header = [c.value for c in sheet[1]]
    assert sheet.cell(row=2, column=header.index("categories") + 1).value == "CAPITAL STRUCTURE, BOARD"
    assert "provenance" not in header


def test_plain_lines_drop_heading_hashes_table_pipes_and_dashes():  # S2-05
    text = "## Bottom line\n- point **one**\n| a | b |\n|---|---|\n| 1 | 2 |\nDone."
    assert plain_lines(text) == ["Bottom line", "• point one", "a  ·  b", "1  ·  2", "Done."]


def test_pptx_continues_a_long_narrative_on_more_slides(client):  # S2-05: the deck stopped after 12 lines
    narrative = "\n".join(f"- point {i}" for i in range(1, 19)) + "\nLAST SENTENCE"
    prs = Presentation(io.BytesIO(_export(client, "pptx", {"question": "q", "narrative": narrative, "result": {}}).content))
    titles = [s.shapes.title.text for s in prs.slides]
    text = "\n".join(sh.text_frame.text for s in prs.slides for sh in s.shapes if sh.has_text_frame)
    assert titles == ["q", "Key figures", "Key figures (2)"] and "LAST SENTENCE" in text and "• point 1\n" in text and "- point" not in text


def test_a_ticker_in_a_company_column_is_not_looked_up():
    result = [{"company_id": "NUE", "x": 1}]
    assert company_names(result) == {}  # no UUID, so no database is opened
    assert answer_tables(result, {})[0][1][0]["company"] == "NUE"


@pytest.mark.parametrize(("narrative", "payload", "expected"), [
    ("In Financials the largest holding is 8.94% of the sector.", [{"share": 0.0894479562067889}], []),
    ("It is 8.94 of the sector.", [{"share": 0.0894479562067889}], [8.94]),
    ("SAP is 11.77%.", {"weight_pct": 11.765069175883152}, []),
    ("It is 8.94 % of it.", [{"share": 0.0894479562067889}], []),
    ("It is 9.5% of it.", [{"share": 0.0894479562067889}], [9.5]),
])
def test_narrative_check_percent_rule(narrative, payload, expected):
    assert unverified_numbers(narrative, payload) == expected


def test_xlsx_holds_figures_narrative_and_every_table(client):
    res = _export(client, "xlsx", DAX)
    assert res.status_code == 200 and 'filename="arp-answer.xlsx"' in res.headers["content-disposition"]
    wb = load_workbook(io.BytesIO(res.content))
    assert wb.sheetnames == ["Answer", "Top10"]
    answer, top = wb["Answer"], wb["Top10"]
    assert answer["A1"].value == "Top 10 holdings of the DAX" and answer["A2"].value.startswith("Exported 20")
    assert (answer["A4"].value, answer["A5"].value, answer["B5"].value) == ("Portfolio", "Combined Weight Pct", 64.95)
    assert [c.value for c in top[1]] == ["name", "rank", "weight_pct"] and top["A1"].font.bold and top.freeze_panes == "A2"
    assert [c.value for c in top[2]][:2] == ["SAP", 1] and top["C2"].number_format == "#,##0.00"
    assert top["C2"].value == pytest.approx(11.765069175883152, rel=1e-15)  # openpyxl writes 16 significant digits


def test_xlsx_keeps_strings_text_and_sheet_names_unique(client):
    body = {"question": "q", "result": {f"t{i}": [{"x": "=1+1" if i == 1 else {"a": 1}}] for i in (1, 2)}
            | {"t1x": [{"y": 1}], "t1 x": [{"y": 2}]}}
    wb = load_workbook(io.BytesIO(_export(client, "xlsx", body).content))
    assert wb["T1"]["A2"].value == "=1+1" and wb["T1"]["A2"].data_type == "s" and wb["T2"]["A2"].value == "…"
    assert len(set(wb.sheetnames)) == len(wb.sheetnames) == 5


def test_xlsx_theme_has_a_sheet_per_table(client):
    wb = load_workbook(io.BytesIO(_export(client, "xlsx", THEME).content))
    assert wb.sheetnames == ["Answer", "Activities", "Exposures"] and wb["Exposures"]["A3"].value == "X"


def test_pptx_has_title_figures_and_a_table_slide(client):
    res = _export(client, "pptx", DAX)
    assert res.status_code == 200
    prs = Presentation(io.BytesIO(res.content))
    assert (prs.slide_width, prs.slide_height) == (12192000, 6858000)
    first, figures, table = prs.slides
    assert first.shapes.title.text == "Top 10 holdings of the DAX" and first.placeholders[1].text.startswith("ARP answer · 20")
    text = "\n".join(s.text_frame.text for s in figures.shapes if s.has_text_frame)
    assert figures.shapes.title.text == "Key figures" and "Combined Weight Pct: 64.95 %" in text
    assert "SAP is the largest holding at 11.77%." in text
    grid = next(s.table for s in table.shapes if s.has_table)
    assert table.shapes.title.text == "Top10"
    assert [c.text for c in grid.rows[0].cells] == ["name", "rank", "weight_pct"]
    assert [c.text for c in grid.rows[1].cells] == ["SAP", "1", "11.77 %"]


def test_pptx_shows_twelve_rows_and_says_so(client):
    rows = [{"name": f"n{i}", "rank": i} for i in range(15)]
    prs = Presentation(io.BytesIO(_export(client, "pptx", {"question": "q", "result": {"top10": rows}}).content))
    assert len(prs.slides) == 2  # no figures and no narrative, so no `Key figures`
    grid = next(s.table for s in prs.slides[1].shapes if s.has_table)
    assert len(grid.rows) == 13
    assert any(s.has_text_frame and s.text_frame.text == "Showing first 12 of 15 rows." for s in prs.slides[1].shapes)


def test_tables_are_capped_at_five_in_word_and_deck_not_in_excel(client):
    body = {"question": "q", "result": {f"t{i}": [{"x": i}] for i in range(1, 7)}}
    assert len(Document(io.BytesIO(_export(client, "docx", body).content)).tables) == 5
    assert len(Presentation(io.BytesIO(_export(client, "pptx", body).content)).slides) == 6
    assert len(load_workbook(io.BytesIO(_export(client, "xlsx", body).content)).sheetnames) == 7


def test_docx_formats_figures_and_tables(client):
    doc = Document(io.BytesIO(_export(client, "docx", DAX).content))
    strip, data = doc.tables
    assert [c.text for c in strip.rows[0].cells] == ["Portfolio", "Combined Weight Pct"]
    assert [c.text for c in strip.rows[1].cells] == ["DAX", "64.95 %"]
    assert [c.text for c in data.rows[0].cells] == ["Name", "Rank", "Weight Pct"]
    assert [c.text for c in data.rows[1].cells] == ["SAP", "1", "11.77 %"]


def test_docx_lists_each_table_under_its_title(client):
    doc = Document(io.BytesIO(_export(client, "docx", THEME).content))
    assert len(doc.tables) == 2
    body = doc.element.body
    before_second = doc.tables[1]._tbl.getprevious()
    assert before_second.xpath("string(.)") == "Exposures" and body is not None


@pytest.mark.parametrize("fmt", ["xlsx", "pptx", "pdf", "docx"])
def test_disclosure_guard_blocks_every_format(client, fmt):
    res = _export(client, fmt, BLOCKED)
    assert res.status_code == 422 and res.json()["detail"]["message"].startswith("Public disclosure language guard blocked export:")


def test_unknown_format_is_rejected(client):
    assert _export(client, "csv", DAX).status_code == 422


def test_pptx_without_the_reporting_extra_says_so(client, monkeypatch):
    monkeypatch.setitem(sys.modules, "pptx", None)
    with pytest.raises(NotConfigured, match="PowerPoint export needs the reporting extra: pip install 'arp\\[reporting\\]'"):
        _export(client, "pptx", DAX)


def test_pdf_without_chromium_raises_not_configured(client, monkeypatch):
    from arp.reporting import browser

    def unavailable(html):
        raise browser.BrowserUnavailable("x")

    monkeypatch.setattr(browser, "print_a4_pdf", unavailable)
    with pytest.raises(browser.BrowserUnavailable, match="x"):
        _export(client, "pdf", DAX)


def _page_text(pdf: bytes) -> tuple[PdfReader, str]:
    reader = PdfReader(io.BytesIO(pdf))
    return reader, " ".join(" ".join(p.extract_text().split()) for p in reader.pages)


def test_pdf_is_a_selectable_a4_page(client):
    res = _export(client, "pdf", DAX)
    assert res.status_code == 200 and res.headers["content-type"] == "application/pdf"
    reader, text = _page_text(res.content)
    assert [round(float(x)) for x in reader.pages[0].mediabox[2:]] == [595, 842]
    for wanted in ("Top 10 holdings of the DAX", "Combined Weight Pct", "64.95 %", "SAP", "11.77 %"):
        assert wanted in text.replace("\xa0", " ")


def test_company_names_come_from_the_database(client, pg):
    from arp.db.models import Company
    from arp.db.session import transaction

    with transaction() as session:
        session.add(Company(id=uuid.UUID(HSBC), name="HSBC HOLDINGS PLC"))
    assert company_names(QUANT["result"]) == {HSBC: "HSBC HOLDINGS PLC"}
    sheet = load_workbook(io.BytesIO(_export(client, "xlsx", QUANT).content))["Result"]
    assert [c.value for c in sheet[2]][:2] == ["Financials", "HSBC HOLDINGS PLC"]
    doc = Document(io.BytesIO(_export(client, "docx", QUANT).content))
    assert [c.text for c in doc.tables[0].rows[1].cells][1:3] == ["HSBC HOLDINGS PLC", "0.08945"]
    assert "HSBC HOLDINGS PLC" in _page_text(_export(client, "pdf", QUANT).content)[1]


def test_an_id_column_never_replaces_a_name_column_that_is_there():
    [(_, rows)] = answer_tables([{"largest_holding_company": "HSBC", "largest_holding_company_id": HSBC, "w": 1}], {HSBC: "X"})
    assert rows == [{"largest_holding_company": "HSBC", "w": 1}]
    [(_, rows)] = answer_tables([{"company": "HSBC", "company_id": HSBC}], {})
    assert rows == [{"company": "HSBC"}]


def test_excel_shows_a_fraction_with_its_digits(client):
    body = {"question": "q", "result": [{"share": 0.0894479562067889, "value": 1234.5, "zero": 0.0}]}
    sheet = load_workbook(io.BytesIO(_export(client, "xlsx", body).content))["Result"]
    assert [sheet.cell(row=2, column=c).number_format for c in (1, 2, 3)] == ["General", "#,##0.00", "#,##0.00"]


def test_control_characters_do_not_break_the_files(client):
    body = {"question": "Bad\x01q", "narrative": "n\x0cn", "reason": "r\x01", "result": [{"name": "Bad\x01name\x0cff", "v": 1}]}
    for fmt in ("docx", "pptx", "xlsx", "pdf"):
        assert _export(client, fmt, body).status_code == 200, fmt
    assert Document(io.BytesIO(_export(client, "docx", body).content)).tables[0].rows[1].cells[0].text == "Badnameff"


# --- a turn that read more than once (spec one-ask-loop, AC-9, AC-40) ---------------------------------------------------

TWO_READS = {
    "question": "Scope 1 and engagements?", "route": "read", "capability": "query_stewardship", "narrative": "Both read.",
    "result": {"rows": [{"company_name": "RWE AG", "theme": "Coal phase-out"}]},
    "earlier_reads": [{"capability": "query_facts", "result": {"rows": [{"field_id": "scope1", "value": v} for v in (1, 2, 3)]}}],
}


def test_excel_has_a_sheet_for_each_read_of_the_turn(client):  # AC-9
    res = _export(client, "xlsx", TWO_READS)
    assert res.status_code == 200
    book = load_workbook(io.BytesIO(res.content))
    assert book.sheetnames == ["Answer", "Query Facts Rows", "Query Stewardship Rows"]
    assert book["Query Facts Rows"].max_row == 4 and book["Query Stewardship Rows"]["A2"].value == "RWE AG"


def test_word_and_deck_show_the_tables_of_every_read(client):
    text = "\n".join(p.text for p in Document(io.BytesIO(_export(client, "docx", TWO_READS).content)).paragraphs)
    assert "Query Facts Rows" in text and "Query Stewardship Rows" in text
    slides = Presentation(io.BytesIO(_export(client, "pptx", TWO_READS).content)).slides
    assert any("Query Facts Rows" in "".join(s.text_frame.text for s in slide.shapes if s.has_text_frame) for slide in slides)


def test_the_disclosure_guard_reads_the_earlier_reads_too(client):  # AC-40
    body = {**TWO_READS, "earlier_reads": [{"capability": "query_facts", "result": {"rows": [
        {"note": "Following our engagement, the board adopted a sunset clause."}]}}]}
    for fmt in ("docx", "xlsx", "pptx", "pdf"):
        res = _export(client, fmt, body)
        assert res.status_code == 422 and "Following our engagement" in str(res.json()["detail"]["scan"])


def test_a_markdown_table_in_the_answer_is_a_table_in_word_and_pdf_html(client):
    from arp.agent.answer_export import _markdown_html

    text = "**2 of 3 votes** name it.\n\n## Comparison\n\n| Company | With <reason> |\n| --- | --- |\n| Acme | 3 | 9 |\n| Bee |\n\n- done"
    got = _export(client, "docx", {"question": "Q", "route": "read", "narrative": text, "result": {}})
    assert got.status_code == 200
    doc = Document(io.BytesIO(got.content))
    cells = [[[c.text for c in row.cells] for row in table.rows] for table in doc.tables]
    assert [["Company", "With <reason>"], ["Acme", "3"], ["Bee", ""]] in cells
    assert not any("|" in p.text for p in doc.paragraphs)
    html = _markdown_html(text)
    assert '<table class="data"><thead><tr><th>Company</th><th class="n">With &lt;reason&gt;</th></tr></thead><tr><td>Acme</td><td class="n">3</td></tr><tr><td>Bee</td><td class="n"></td></tr></table><ul>' in html


def test_an_answer_about_one_vote_reason_exports_its_own_counts_and_titles():
    from arp.agent.answer_export import clean_question
    from arp.agent.export_docx import render_turn_docx

    count = {"votes": 161, "against_management": 92, "with_published_reason": 65, "items": 47}
    result = {"summary": {"total_items": 47, "for_count": 0, "reason": {"reason": "independence", **count}},
              "rows": [{"meeting_date": "2026-05-27T00:00:00+00:00", "issuer_name": "Acme Inc.", "company_id": HSBC, "vote": "against"}]}
    assert [(label, value) for _, label, value in answer_figures(result)] == [
        ("Votes", 161), ("Against Management", 92), ("With A Reason", 65), ("Naming This Reason", 47)]
    [(title, [row])] = answer_tables(result, {HSBC: "Acme"})
    assert title == "Votes naming this reason" and row["vote"] == "against"
    doc = Document(io.BytesIO(render_turn_docx({"question": "Q", "result": {**result, "rows": [{**result["rows"][0], "company_id": "x"}]}})))
    assert [[c.text for c in r.cells] for r in doc.tables[-1].rows] == [
        ["Meeting Date", "Issuer Name", "Description", "Vote"], ["2026-05-27", "Acme Inc.", "—", "Against"]]
    assert clean_question({"question": "Erstelle eine Executive Summary unserer Stimmen bei Acme"})[0] == "Executive Summary unserer Stimmen bei Acme"


@pytest.fixture
def report():
    """A German answer about one reason, with its chart."""
    chart = {"heading": "Vergleich", "kind": "bar", "columns": ["Unternehmen", "Gegen das Management", "Stimmen", "Davon begründet", "Mangelnde Unabhängigkeit"],
             "rows": [["Acme", 5, 9, 4, 3], ["Bee", 2, 8, 2, 0]], "plotted": [3, 4]}
    reason = {"votes": 17, "against_management": 7, "with_published_reason": 6, "items": 3}
    long = "Dagegen. " * 100
    return {"question": "Erstelle eine Executive Summary unserer Stimmen zur Unabhängigkeit", "route": "read", "capability": "query_votes",
            "reason": "A common question, answered from the stored data without a model.",
            "narrative": "**3 von 6**\n\n## Vergleich\n\n| Unternehmen | Davon begründet |\n| --- | --- |\n| Acme | 4 |\n\n## Unsere Regel\n\n- Regel eins",
            "result": {"summary": {"reason": reason}, "report": {"language": "de", "charts": [chart]}, "rows": [
                {"meeting_date": "2026-05-27T00:00:00+00:00", "issuer_name": "Acme", "description": "Elect A", "vote": "withhold", "management_recommendation": "for", "rationale": long}]}}


def test_a_german_answer_has_german_words_and_its_chart_in_word(client, report):
    doc = Document(io.BytesIO(_export(client, "docx", report).content))
    text = [p.text for p in doc.paragraphs]
    assert text[0].strip().startswith("ARP v2 Research- und Stewardship-Bericht") and "■ Zahlen geprüft    " in text
    assert "Weg: read · Funktion: query_votes · Grund: Eine häufige Frage, ohne Modell aus den gespeicherten Daten beantwortet." in text
    assert len(doc.inline_shapes) == 2 and "■ Davon begründet    ■ Mangelnde Unabhängigkeit    " in text
    assert [c.text for c in doc.tables[0].rows[0].cells] == ["Stimmen", "Gegen das Management", "Davon begründet", "Nennen diesen Grund"]
    assert [[c.text for c in r.cells] for r in doc.tables[-1].rows] == [["Datum", "Unternehmen", "Vorschlag", "Stimme"], ["2026-05-27", "Acme", "Elect A", "Stimme verweigert"]]


def test_excel_has_the_chart_with_its_table_and_the_reasons_in_full(client, report):
    wb = load_workbook(io.BytesIO(_export(client, "xlsx", report).content))
    assert wb.sheetnames == ["Antwort", "Vergleich", "Stimmen mit diesem Grund"]
    assert [c.value for c in wb["Vergleich"][2]] == ["Acme", 5, 9, 4, 3] and len(wb["Vergleich"]._charts) == 1
    assert not any("Vergleich" in str(c.value) or "Davon begründet  ·" in str(c.value) for c in wb["Antwort"]["A"])  # it has its own sheet
    votes = [[c.value for c in row] for row in wb["Stimmen mit diesem Grund"]]
    assert votes[0] == ["Datum", "Unternehmen", "Vorschlag", "Empfehlung des Managements", "Stimme", "Begründung"]
    assert votes[1][3:5] == ["Dafür", "Stimme verweigert"] and len(votes[1][5]) == 900


def test_the_deck_has_a_chart_that_can_be_edited(client, report):
    slides = Presentation(io.BytesIO(_export(client, "pptx", report).content)).slides
    assert [s.shapes.title.text for s in slides][1:] == ["Kennzahlen", "Vergleich", "Stimmen mit diesem Grund"]
    [chart] = [s.chart for s in slides[2].shapes if s.has_chart]
    assert [(p.name, list(p.values)) for p in chart.plots[0].series] == [("Davon begründet", [4, 2]), ("Mangelnde Unabhängigkeit", [3, 0])]


def test_without_the_reporting_extra_word_keeps_the_table(client, report, monkeypatch):
    monkeypatch.setitem(sys.modules, "vl_convert", None)
    got = _export(client, "docx", report)
    assert got.status_code == 200
    doc = Document(io.BytesIO(got.content))
    assert len(doc.inline_shapes) == 1 and any(t.rows[0].cells[0].text == "Unternehmen" for t in doc.tables)


def _word(client, body) -> str:
    doc = Document(io.BytesIO(_export(client, "docx", body).content))
    return "\n".join([p.text for p in doc.paragraphs] + [c.text for t in doc.tables for row in t.rows for c in row.cells])


PLAN = {"route": "plan", "checked": False, "narrative": "Two steps. Each one builds on the steps before.\n\nNobody has approved this plan yet.", "result": {"steps": [
    {"step": 1, "task": "Find the documents", "settings": "Companies: RWE, E.ON. Document types: annual report", "state": "Planned"},
    {"step": 2, "task": "Extract the values", "settings": "Schema: Emissions", "state": "Planned"}]}}


def test_a_plan_is_written_in_the_language_of_its_question(client):  # spec agent-exports, AC-15
    german = _word(client, {**PLAN, "question": "Wie hoch sind die Emissionen von RWE und E.ON?"})
    for text in ("Zwei Schritte. Jeder baut auf den vorherigen auf.", "Diesen Plan hat noch niemand freigegeben.", "Schritte", "Aufgabe", "Einstellungen", "Stand",
                 "Dokumente finden", "Werte extrahieren", "Unternehmen: RWE, E.ON. Dokumentarten: annual report", "Geplant"):
        assert text in german
    assert not any(word in german for word in ("Nobody", "Planned", "Extract", "Companies"))
    english = _word(client, {**PLAN, "question": "Emissions of RWE and E.ON"})
    assert "Nobody has approved this plan yet." in english and "Planned" in english and "Companies: RWE, E.ON." in english


@pytest.mark.parametrize(("said", "german"), [
    ("**Not accepted.** A person discarded this result.", "**Nicht angenommen.** Eine Person hat dieses Ergebnis verworfen."),
    ("One step.", "Ein Schritt."), ("Approved by ada.", "Freigegeben von ada."), ("The plan was stopped.", "Der Plan wurde gestoppt."),
    ("ARP changed the steps as you asked: “only RWE”. Please check them again.", "ARP hat die Schritte wie gewünscht geändert: „only RWE“. Bitte prüfe sie noch einmal."),
    ("Approved. Step 1 of 3 is running. You can leave this page, the plan goes on.", "Freigegeben. Schritt 1 von 3 läuft."),
    ("Step 2 of 3 waits for your review.", "Schritt 2 von 3 wartet auf deine Prüfung."), ("The plan is done. Each step links to its result.", "Der Plan ist fertig."),
    ("The plan stopped at step 2. The finished steps are kept.", "Der Plan hat bei Schritt 2 angehalten. Die fertigen Schritte bleiben erhalten."),
    ("A sentence of a person.", "A sentence of a person."),
])
def test_the_line_above_a_plan_in_german(said, german):
    from arp.agent.answer_words import in_question_language

    assert in_question_language({"question": "Wie hoch ist das Gewicht?", "checked": False, "narrative": said})["narrative"] == german


def test_an_unaccepted_calculation_says_so_in_german(client):  # spec agent-exports, AC-15
    note = "**Not accepted.** ARP wrote its own code for this result, and nobody has reviewed it."
    text = _word(client, {"question": "Wie hoch ist das Gewicht?", "route": "code", "checked": False, "narrative": f"{note}\n\nEs sind 4,2 %.", "result": {"average": 4.2}})
    assert "Nicht angenommen." in text and "Es sind 4,2 %." in text
    assert "Not accepted" not in text and "Zahlen geprüft" not in text
