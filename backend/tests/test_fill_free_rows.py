"""Spec checked-reading-fill-free-rows: places that stay free among the rows go to the numbers worded most like the field."""

from functools import partial

import pymupdf
import pytest

from arp.config import Settings
from arp.extraction import checked_evidence as ce
from arp.extraction.extractor_agent import ExtractionDraft, PeriodValue
from arp.extraction.field_graph import extract_one_field
from arp.extraction.pipeline import input_settings
from arp.extraction.routing import route
from arp.extraction.shared_reading import answer_model, extract_questions
from arp.schemas.common import Citation, DocType, DocumentChunk, SourceDocument
from arp.schemas.datapoints import FieldDataType, FieldDefinition, FieldQuality, FieldStatus, RouteKind
from tests.test_doc_routing import _doc as reuse_doc
from tests.test_doc_routing import _run_docs, _script

HEAD, CASH, STOCK = "USD million | 2025 | 2024", "Net cash provided by (used in) operating activities | 812 | 790", "Inventories | 455 | 430"
TABLE = [HEAD, CASH, STOCK]
LABEL = "Net cash provided by operating activities"  # word for word a search word of the field
APART = ["See the notes.", "Continued."]  # two lines, so that the rows below do not stand beside the table
COLUMNS = (60, 400, 480)


def _field(name="Operating cash flow", word=LABEL.lower(), data_type=FieldDataType.CURRENCY_AMOUNT, **more) -> FieldDefinition:
    return FieldDefinition(field_id="f", name=name, description="For the year.", data_type=data_type, extraction_instructions="Read it.",
                           seed_keywords=[word], **more)


CASH_FLOW = _field()


def _text_report(lines: list[str]) -> SourceDocument:
    return SourceDocument(company_id="c", doc_type=DocType.ANNUAL_REPORT, title="Report", full_text="\n".join(lines))


@pytest.fixture
def pdf(tmp_path):
    """Makes a one-page PDF report of lines whose cells stand in columns. `sign`: a "$" of its own before each amount of the cash line."""
    def make(lines: list[str], name: str = "a", sign: bool = False, columns: tuple[int, ...] = COLUMNS) -> SourceDocument:
        with pymupdf.open() as document:
            page = document.new_page()
            for i, line in enumerate(lines):
                for x, cell in zip(columns, map(str.strip, line.split("|")), strict=False):
                    page.insert_text((x, 60 + 20 * i), cell, fontsize=10)
                    if sign and cell in ("812", "790"):
                        page.insert_text((x - 15, 60 + 20 * i), "$", fontsize=10)
            document.save(tmp_path / f"{name}.pdf")
            text = page.get_text()
        return SourceDocument(company_id="c", doc_type=DocType.ANNUAL_REPORT, title=name, full_text=text, page_breaks=[0],
                              local_path=str(tmp_path / f"{name}.pdf"))
    return make


def _passage(doc: SourceDocument) -> DocumentChunk:
    return DocumentChunk(chunk_id="p", doc_id=doc.doc_id, company_id="c", doc_type=doc.doc_type, text=doc.full_text, char_start=0,
                         char_end=len(doc.full_text))


def _evidence(docs, *, field=CASH_FLOW, passages=(), year=2025, fill=True) -> ce.CheckedEvidence:
    return ce.checked_evidence(field, list(passages), docs, year, fill_rows=fill)


def _rows(docs, **how) -> list[str]:
    notes = [c.unit_note or "" for c in _evidence(docs, **how).first]
    return [n.split(" | ")[0].removeprefix("number ") for n in notes if n.startswith("number")]


@pytest.fixture(autouse=True)
def _no_embeddings(monkeypatch):
    monkeypatch.setattr(ce, "_by_meaning", lambda queries, texts: ce._by_words(queries[0], texts))


def test_a_free_place_goes_to_the_row_worded_most_like_the_field(pdf):  # AC-1, AC-2, AC-4
    report = pdf(TABLE)
    assert _rows([report]) == ["812", "790"]
    assert _rows([report], fill=False) == []
    assert _evidence([report]).first[0].unit_note.endswith("doubt: label")


def test_rows_beside_a_complete_search_word_stay_first(pdf):  # AC-5, AC-8
    full = [*APART, f"{LABEL} | 640 | 615"]
    assert _rows([pdf([*TABLE, *full])]) == ["640", "615", "812", "790"]
    assert _rows([pdf([HEAD, CASH.replace("812", "640"), STOCK, *full], "b")]) == ["640", "615", "790"]


def _with_full_lines(count: int) -> list[str]:
    return [*TABLE, *APART, *(f"{LABEL} | {1101 + 37 * i:,}" for i in range(count))]


def test_only_free_places_are_filled(pdf):  # AC-6, AC-7
    full = pdf(_with_full_lines(25))
    assert len(_rows([full])) == ce.ROWS
    assert _evidence([full]) == _evidence([full], fill=False)
    rows = _rows([pdf(_with_full_lines(19), "b")])
    assert (len(rows), rows[-1]) == (20, "812")


def test_a_currency_sign_does_not_hide_the_row(pdf):  # AC-9
    assert _rows([pdf(TABLE, sign=True)]) == ["812", "790"]


def test_the_rest_of_the_evidence_stays(pdf):  # AC-10, AC-21
    report = pdf(TABLE)
    filled, today = (_evidence([report], passages=[_passage(report)], fill=fill) for fill in (True, False))
    assert today.first and filled.first[2:] == today.first
    assert filled.rest == today.rest


def test_text_fields_and_reports_without_pages_are_not_filled(pdf):  # AC-11, AC-23
    for report, field in ((pdf(TABLE), _field(data_type=FieldDataType.STRING)), (_text_report(TABLE), CASH_FLOW)):
        both = partial(_evidence, [report], field=field, passages=[_passage(report)])
        assert both().first and both() == both(fill=False)


def test_the_setting_is_off_and_counts_only_for_the_checked_reading():  # AC-3, AC-12, AC-14, AC-15
    assert Settings().checked_fill_rows is False
    assert input_settings(Settings(evidence_reading="checked", checked_fill_rows=True))["checked_fill_rows"] is True
    assert "checked_fill_rows" not in input_settings(Settings(evidence_reading="checked"))
    assert input_settings(Settings(evidence_reading="passages", checked_fill_rows=True)) == input_settings(Settings(evidence_reading="passages"))


@pytest.mark.usefixtures("pg")
async def test_a_value_read_without_filling_is_not_reused(fake_llm, tmp_path):  # AC-13
    await _run_docs(tmp_path, [reuse_doc()], fake_llm, _script(), evidence_reading="checked")
    _, same, _ = await _run_docs(tmp_path, [reuse_doc()], fake_llm, _script(), evidence_reading="checked")
    assert same["reused_from_run"]
    _, row, llm = await _run_docs(tmp_path, [reuse_doc()], fake_llm, _script(), evidence_reading="checked", checked_fill_rows=True)
    assert llm.calls and row["reused_from_run"] is None


def test_nearness_comes_before_the_order_of_the_reports(pdf):  # AC-16
    further = pdf([HEAD, "Net cash provided by (used in) all operating activities | 700 | 690", STOCK])
    assert _rows([further, pdf(TABLE, "b")]) == ["812", "790", "700", "690"]


@pytest.mark.parametrize(("label", "rows"), [("Cash provided", ["812", "790"]), ("Cash flow from sales of land", [])])
def test_half_of_the_wording_is_enough(pdf, label, rows):  # AC-17, AC-18
    assert _rows([pdf([HEAD, f"{label} | 812 | 790", STOCK])]) == rows


@pytest.mark.parametrize(("year", "rows"), [(2025, ["812", "790"]), (None, ["790", "812"])])
def test_the_fiscal_year_comes_first(pdf, year, rows):  # AC-19, AC-20
    swapped = ["USD million | 2024 | 2025", "Net cash provided by (used in) operating activities | 790 | 812", STOCK]
    assert _rows([pdf(swapped)], year=year) == rows


@pytest.mark.parametrize(("name", "lines", "rows"), [
    ("Scope 1 emissions", ["Scope 2 GHG emissions | 5,120 | 5,340", "Scope 1 GHG emissions | 7,210 | 7,450"], ["7,210", "7,450"]),  # AC-22
    ("Category 1 emissions", ["Category 15 GHG emissions | 5,120 | 5,340"], []),  # AC-26
    ("Scope 1 CO₂ emissions", ["Scope 1 own GHG and CO2 emissions | 7,210 | 7,450"], ["7,210", "7,450"]),
    ("Scope 1 CO2 emissions", ["Scope 1 GHG emissions | 7,210 | 7,450"], ["7,210", "7,450"]),  # the 2 of CO2 does not count
])
def test_a_number_in_the_name_has_to_stand_in_the_row(pdf, name, lines, rows):
    field = _field(name, name.lower(), FieldDataType.NUMBER, unit="tCO2e")
    assert _rows([pdf(["tCO2e | 2025 | 2024", *lines])], field=field) == rows


@pytest.mark.usefixtures("pg")
async def test_a_value_from_a_filled_row_goes_to_a_person(fake_llm, pdf):  # AC-24, AC-25
    report = pdf(TABLE)
    line = next(c.text for c in _evidence([report]).first if "812" in c.text)
    quote = line[line.index("Net cash"):line.index("812") + 3]
    draft = ExtractionDraft(confidence=0.95, values=[PeriodValue(value=812, raw_value_text="812", unit="USD million", citations=[
        Citation(doc_id=report.doc_id, doc_type=report.doc_type, quote=quote, page=1)])])
    llm = fake_llm({"ExtractionDraft": [draft]})
    field = CASH_FLOW.model_copy(update={"status": FieldStatus.RELEASED})
    rows, _, _ = await extract_one_field(
        "Acme", field, documents=[report], documents_by_id={report.doc_id: report}, llm=llm, verifier_llm=llm,
        settings=Settings(evidence_reading="checked", checked_fill_rows=True, hybrid_retrieval_enabled=False),
        fuzzy_threshold=0.9, confidence_review_threshold=0.6, planned_periods=["2025-12-31"])
    assert llm.calls == ["ExtractionDraft"] and rows[0].value == 812
    assert "Neither the row nor the headings of 812 name what is asked for" in rows[0].verifier_notes
    where = route(rows[0], FieldQuality(field_id="f", version=field.version, first_audit_passed=True), field)
    assert where.kind == RouteKind.REVIEW and "check_failed" in where.reasons


@pytest.mark.parametrize("names", [("Total current liabilities", "Total current assets"), ("Total current assets", "Total current liabilities")])
async def test_fields_read_in_one_call_keep_their_own_notes(pdf, fake_llm, names):
    """A call sends a block that two fields bring once, with the first field's note."""
    report = pdf([HEAD, "Total current assets | 9,812 | 8,400"])
    asked = [(f, _evidence([report], field=f).first) for f in (_field(n, n.lower()).model_copy(update={"field_id": n.split()[-1]}) for n in names)]
    nothing = {"values": [], "conflicting_sources": False, "confidence": 0}
    answer = answer_model([f for f, _ in asked]).model_validate({"fields": {f.field_id: nothing for f, _ in asked}})
    llm = fake_llm({"GroupDraft": [answer]})
    await extract_questions("C", asked, llm)
    prompt = llm.prompts[0]
    for field, _ in asked:
        blocks = prompt.split(f"### field_id: {field.field_id}\n")[1].split("Evidence blocks for this field: ")[1].split("\n")[0].split(", ")
        notes = [line for line in prompt.splitlines() if line.split(" ")[0] in blocks and "unit_note=number" in line]
        assert len(notes) == 2
        assert all(("doubt: label" in note) == (field.field_id == "liabilities") for note in notes)


YEARS, GASES = "USD million | | 2025 | 2024", "tCO2e | | 2025 | 2024"
SCOPE_1 = _field("Scope 1 emissions", "scope 1 emissions", FieldDataType.NUMBER, unit="tCO2e")
DIRECT = SCOPE_1.model_copy(update={"seed_keywords": ["scope 1 emissions", "direct greenhouse gas emissions"]})
SCOPE_2 = _field("Scope 2 emissions", "scope 2 emissions", FieldDataType.NUMBER, unit="tCO2e")
CASH_LINE = CASH.split(" | ")[0]


@pytest.mark.parametrize("field, lines, rows", [  # spec fill-free-rows-fixes
    pytest.param(CASH_FLOW, [YEARS, f"{CASH_LINE} | US$ | 812 | 790"], ["812", "790"], id="AC-1 a currency column"),
    pytest.param(SCOPE_1, [GASES, "Scope 1 GHG emissions | tCO2e | 7,210 | 7,450"], ["7,210", "7,450"], id="AC-2 a unit column"),
    pytest.param(DIRECT, [GASES, "Scope 2 greenhouse gas emissions | | 5,120 | 5,340", "Scope 1 greenhouse gas emissions | | 7,210 | 7,450"],
                 ["7,210", "7,450"], id="AC-3 a phrase without a number"),
    pytest.param(SCOPE_1, [GASES, "Scope 2 GHG emissions 1 | | 5,120 | 5,340"], [], id="AC-4 a footnote"),
    pytest.param(SCOPE_1, [GASES, "Scope 1 and 2 GHG emissions | | 7,210 | 7,450"], ["7,210", "7,450"], id="AC-5 a sum"),
    pytest.param(CASH_FLOW, ["USD million | Note | Group | Parent", f"{CASH_LINE} | 5 | 5,021 | 790"], ["5,021", "790"], id="AC-6 a note like the amount"),
    pytest.param(CASH_FLOW, ["USD million | Note | 2025 | 2024", f"{CASH_LINE} | 5 | 812 | 790"], ["812", "790", "5"], id="AC-7 a note"),
    pytest.param(_field("Members on the board", "members on the supervisory board", FieldDataType.NUMBER),
                 ["Number | | 2025 | 2024", "Members of the supervisory board | | 12 | 11"], ["12", "11"], id="AC-8 small numbers"),
    pytest.param(_field("R&D expenses", "r&d expenses"), [YEARS, "Interest expenses | | 91 | 88.5", "Personnel expenses | | 455 | 430"], [], id="AC-9 R&D"),
    pytest.param(_field("Total liabilities", "total liabilities"), [YEARS, "Total assets | | 9,812 | 8,400"], [], id="AC-10 one common word"),
    pytest.param(_field("Cost of debt", "cost of debt"), [YEARS, "Cost of sales | | 9,812 | 8,400"], [], id="one common word and a short one"),
    pytest.param(SCOPE_1, [GASES, "Scope 1 GHG emissions, without Scope 3 | | 7,210 | 7,450"], ["7,210", "7,450", "3"], id="its own scope beside another"),
    pytest.param(DIRECT, [GASES, "Scope 2 | Greenhouse gas emissions | 5,120 | 5,340"], [], id="AC-11 the scope in a column of its own"),
    pytest.param(DIRECT, [GASES, "Scope-2 greenhouse gas emissions | | 5,120 | 5,340"], [], id="AC-13 a hyphen"),
    pytest.param(SCOPE_2, [GASES, "Scope 1 and 2 GHG emissions | | 7,210 | 7,450"], [], id="AC-14 a sum is not Scope 2"),
    pytest.param(SCOPE_1, [GASES, "GHG emissions | | 7,210 | 7,450"], [], id="AC-15 no scope named"),
    pytest.param(_field("Share of renewable power", "share of renewable power used", FieldDataType.PERCENTAGE),
                 ["% | | 2025 | 2024", "Share of renewable electric power used | | 45% | 41%", "Renewable power used in all of the plants | | 812 | 790"],
                 ["45%", "41%", "812", "790"], id="AC-16 small percentages"),
    pytest.param(_field("Scope 1 emissions of ships", "emissions of all ships in the fleet", FieldDataType.NUMBER, unit="tCO2e"),
                 ["Ships | | 2025 | 2024", "Emissions of all our ships in the fleet | | 12 tCO2e | 11 tCO2e", "Emissions of ships in the whole fleet and planes | | 812 | 790"],
                 ["12", "11", "812", "790"], id="AC-17 small numbers with a unit"),
])
def test_what_takes_a_free_place(pdf, field, lines, rows):
    assert _rows([pdf(lines, columns=(60, 330, 400, 480))], field=field) == rows


def test_a_scope_in_brackets_is_another_scope(pdf):  # AC-12 of fill-free-rows-fixes
    assert _rows([pdf(["tCO2e | 2025 | 2024", "Greenhouse gas emissions (Scope 2) | 5,120 | 5,340"])], field=DIRECT) == ["2)"]
