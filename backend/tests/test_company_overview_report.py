"""The fact sheet's Overview sections (spec company-page, slice 4: AC-63): the figures, and every format says the same."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest

from arp.api.company_overview_inputs import votes
from arp.api.routers.standard_reports import _render
from arp.reporting.standard import company, fact_sheet, fact_sheet_files
from arp.reporting.standard.company_overview import (
    Overview,
    fact_sections,
    figure_sections,
    money_num,
)
from arp.reporting.standard.content import cell_text, display, prepare, with_closing
from arp.reporting.standard.release_check import check

METRICS = {
    "revenue": {2021: (469_822.0, "USD million"), 2022: (513_983.0, "USD million"), 2024: (637_959.0, "USD million"), 2025: (716_924.0, "USD million")},
    "operating_income": {2024: (68_593.0, "USD million"), 2025: (79_975.0, "USD million")},
    "capex": {2025: (131_819.0, "USD million")},
    "net_debt": {2025: (-18_431.0, "USD million")},
    "free_cash_flow": {2025: (7_695.0, "USD million")},
}
FULL = Overview(
    metrics=METRICS, rating=("Climate transition", "BB"), glance=[("Industry", "Broadline Retail"), ("Ticker", None)],
    stewardship=[("Last engagement", "3 Dec 2026"), ("Last AGM", None)], plan_rating="C", indicators=12,
    risks=[("Regulation", 7), ("Market", 4), ("Other", 3), ("Supply chain", 2), ("Cyber", 2), ("People", 1)],
    holders=[("Tech leaders", 5.374), ("World", None)])


def _rows(sections, heading: str) -> list[tuple[str, ...]]:
    table = next(s.table for s in sections if s.heading == heading)
    return [table.columns, *(tuple(cell_text(c) for c in row) for row in table.rows)]


def test_key_figures():
    assert _rows(figure_sections(FULL), "Key figures")[1:] == [
        ("Revenue", "716.9 USD bn", "FY2025", "–"),
        ("Revenue growth a year", "11.1 %", "2021–2025", "–"),
        ("Operating income", "80.0 USD bn", "FY2025", "11.2 %"),
        ("Capex", "131.8 USD bn", "FY2025", "18.4 %"),
        ("Net cash", "18.4 USD bn", "FY2025", "–"),
        ("Rating: Climate transition", "BB", "–", "–"),
    ]


def test_financials_leave_out_the_shared_currency_and_growth_over_a_gap():
    rows = {r[0]: r[1:] for r in _rows(figure_sections(FULL), "Financials")}
    assert rows["USD"] == ("FY2021", "FY2022", "FY2024", "FY2025")
    assert rows["Growth"] == ("–", "9.4 %", "–", "12.4 %")
    assert rows["Operating margin"] == ("–", "–", "10.8 %", "11.2 %")
    assert rows["Free cash flow"][-1] == "7.70 bn" and rows["Net debt (minus: net cash)"][-1] == "-18.4 bn"
    assert "R&D" not in rows


def test_growth_stays_when_no_two_years_follow_each_other():
    gap = Overview(metrics={"revenue": {2022: (100.0, "USD million"), 2024: (120.0, "USD million")}})
    assert _rows(figure_sections(gap), "Financials")[2] == ("Growth", "–", "–")


def test_two_currencies_stay_in_the_cells_and_share_no_percentage():
    mixed = Overview(metrics={"revenue": {2025: (500.0, "EUR million")}, "capex": {2025: (50.0, "USD million")}, "rnd": {2025: (3.0, "points")}})
    assert _rows(figure_sections(mixed), "Financials") == [
        ("Figure", "FY2025"), ("Revenue", "500 EUR m"), ("Capex", "50 USD m"), ("R&D", "3.0 points")]
    assert _rows(figure_sections(mixed), "Key figures")[5] == ("R&D", "3.0 points", "FY2025", "–")


def test_net_debt_of_zero_or_more_is_not_called_cash():
    debt = Overview(metrics={"revenue": {2025: (0.0, "USD million")}, "net_debt": {2025: (20.0, "USD million")}})
    assert _rows(figure_sections(debt), "Key figures")[5][:2] == ("Net debt", "20 USD m")


def test_side_sections():
    sections = fact_sections(FULL)
    assert _rows(sections, "Stewardship")[1:] == [("Last engagement", "3 Dec 2026")]
    assert _rows(sections, "Transition")[1:] == [("Plan rating", "C"), ("Stored indicators", "12")]
    assert [r[0] for r in _rows(sections, "Main risks")[1:]] == ["Regulation", "Market", "Other", "Supply chain", "Cyber"]
    assert _rows(sections, "Held in")[1:] == [("Tech leaders", "5.37 %"), ("World", "–")]


def test_a_company_with_nothing_stored_gains_no_section():
    assert figure_sections(Overview(metrics={})) == [] and fact_sections(Overview(metrics={})) == []


def test_votes_count_what_the_meetings_hold():
    item = {"item_number": "2", "description": "Pay", "vote": "AGAINST", "against_management": True, "rationale": "Too high"}
    meetings = [{"meeting_id": "a", "meeting_date": "2026-05-20T00:00:00+00:00", "items": [item, item | {"vote": None, "against_management": False}]},
                {"meeting_id": "b", "meeting_date": None, "items": []}]
    figures, against = votes(meetings, "Test Co")
    assert (figures.meetings, figures.items, figures.voted, figures.against_management, figures.against_pct) == (1, 2, 1, 1, 50.0)
    assert [(v.company, v.meeting_date, v.rationale) for v in against] == [("Test Co", date(2026, 5, 20), "Too high")]
    assert votes([], "Test Co")[0].against_pct == 0.0


@pytest.mark.parametrize("fmt", ["pptx", "docx", "pdf", "xlsx"])
def test_every_format_says_what_the_data_says(fmt):
    inputs = company.CompanyInputs(name="Test Co", country="US", sector="Retail", metrics=METRICS, segment_year=None, segments=[], votes=None,
                                   vote_lines=[], engagements=[], sources=[], in_review=0, simulated=0, overview=FULL)
    content = with_closing(prepare(company.build(inputs, date(2026, 12, 22)), fmt))
    assert check(_render(fmt, content), fmt, content) == []


AXES = ("operating_segment", "geography", "product_company")
NAMES = {"operating_segment": ["North America Segment", "AWS"], "geography": ["UNITED STATES", "Non-US", "EMEA"], "product_company": ["Online Stores"]}


def _inputs(segments: list[company.Segment], overview: Overview, name: str = "Test Co") -> company.CompanyInputs:
    return company.CompanyInputs(name=name, country="US", sector="Retail", metrics=METRICS, segment_year=2025, segments=segments, votes=None,
                                 vote_lines=[], engagements=[], sources=[("SEC XBRL", 9), ("SEC XBRL", 2)], in_review=1, simulated=0, overview=overview)


def _segments(names: dict[str, list[str]]) -> list[company.Segment]:
    return [company.Segment(axis, n, 128_725.0, "USD million", 18.0) for axis in reversed(AXES) for n in names[axis]]


def test_the_fact_sheet_has_the_names_and_the_order_of_the_page():
    content = fact_sheet.build(_inputs(_segments(NAMES), replace(FULL, glance=[("Ticker", "TST")])), date(2026, 12, 22))
    assert content.subtitle == "Fact sheet · TST · Retail · United States"
    assert [s.heading for s in content.sections] == ["Key figures", "By segment, FY2025", "By region, FY2025", "By product line, FY2025", "Financials", "At a glance",
                                                     "Stewardship", "Transition", "Main risks", "Held in", "Sources", "Not shown"]
    assert [r[0] for r in _rows(content.sections, "By segment, FY2025")] == ["Name", "North America", "AWS"]
    assert _rows(content.sections, "By region, FY2025")[1:] == [
        ("United States", "128.7 USD bn", "18.0 %"), ("Rest of the world", "128.7 USD bn", "18.0 %"), ("EMEA", "128.7 USD bn", "18.0 %")]


def test_whole_millions_have_no_decimal():
    assert [display(money_num((v, "USD million"), "x", billions=False)) for v in (623.0, 62.5)] == ["623 USD m", "62.5 USD m"]


@pytest.mark.parametrize("source", ["Annual report, p. 5", "A long title of the annual report " * 3 + ", p. 5"])
@pytest.mark.parametrize("fmt", ["pptx", "docx", "pdf"])
def test_the_fact_sheet_is_one_page_with_everything_a_company_can_have(fmt, source):
    names = {axis: [f"A rather long name of part {i}" for i in range(12)] for axis in AXES}
    five = {y: (12_345.6, "USD million") for y in range(2021, 2026)}
    full = replace(FULL, description=("The company makes long, low-carbon sentences about what it does for its customers. " * 6, source), metrics=dict.fromkeys(("revenue", "operating_income", "capex", "rnd", "free_cash_flow", "net_debt"), five),
                   glance=[("Industry", "Semiconductors & Semiconductor Equipment"), ("Sector", "Consumer Discretionary"), ("Country", "United Kingdom"),
                           ("Employees", "1,576,000"), ("Ticker", "TEST"), ("ISIN", "US0231351067"), ("Latest report", "Annual report FY2025")],
                   stewardship=[("Last engagement", "3 Dec 2026"), ("Last AGM", "20 May 2026"), ("Votes there", "8 of 17 against management, from the fund filing")],
                   holders=[(f"MSCI World (public ETF holdings, 2026-11-02) {i}", 1.0) for i in range(30)])
    content = with_closing(prepare(fact_sheet.build(_inputs(_segments(names), full, name="A <very> long & name " * 5), date(2026, 12, 22)), fmt))
    data = _render(fmt, content)
    assert fact_sheet_files.check(data, fmt, content) == []
    text, shown = fact_sheet.page_of(content).about[0].lines
    assert text.startswith("The company makes long, low-carbon sentences") and text.endswith("…") and shown == f"Source: {source}."
    other = replace(content, sections=content.sections[1:])
    assert [m.reason for m in fact_sheet_files.check(data, fmt, other)] == ["different"]
