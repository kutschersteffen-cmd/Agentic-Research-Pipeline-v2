import asyncio

from arp.extraction.extractor_agent import ExtractionDraft, extract_field
from arp.planning.periods import plan_periods, union_planned
from arp.schemas.common import DocType, SourceDocument
from arp.schemas.datapoints import FieldDataType, FieldDefinition


def _doc(title="Annual Report 2024", text="Scope 1 emissions   2024   2023   2022"):
    return SourceDocument(company_id="c", doc_type=DocType.SUSTAINABILITY_REPORT, title=title, full_text=text)


def test_document_with_two_comparatives_plans_three_periods():
    plan = plan_periods(_doc(), fiscal_year_end=None, recorded=set())
    assert plan.planned == ["2024-12-31", "2023-12-31", "2022-12-31"]
    assert plan.current == "2024-12-31"


def test_missing_excludes_recorded():
    plan = plan_periods(_doc(), fiscal_year_end=None, recorded={"2023-12-31"})
    assert plan.missing == ["2024-12-31", "2022-12-31"]


def test_no_year_gives_empty_plan():
    plan = plan_periods(_doc("Report", "no years here"), fiscal_year_end=None, recorded=set())
    assert plan.planned == [] and plan.current is None


def test_april_fye_plan():
    plan = plan_periods(_doc(), fiscal_year_end="04-30", recorded=set())
    assert plan.current == "2024-04-30"


def test_a_report_over_two_calendar_years_is_named_by_the_year_it_ends_in():
    text = "Founded 2005\nIntegrated report 2025-26\nScope 1 emissions   2025-26   2024-25"
    plan = plan_periods(_doc("Steel report", text), fiscal_year_end="03-31", recorded=set())
    assert plan.planned == ["2026-03-31", "2025-03-31"]
    assert plan_periods(_doc("Report 2025/2026", ""), fiscal_year_end="06-30", recorded=set()).current == "2026-06-30"


def test_a_later_year_in_an_outlook_or_a_plan_is_not_the_reports_year():
    for title, fye, text, want in [("Annual Report 2025", "06-30", "Outlook: FY2025-26 guidance", "2025-06-30"),
                                   ("Integrated Report 2025", "03-31", "Year ended March 31, 2025\nMedium-term plan 2025-2026", "2025-03-31"),
                                   ("Annual Report 2025-26", "03-31", "", "2026-03-31"),
                                   ("Annual report", "03-31", "Year ended March 31, 2025\nPlan 2025-26", "2025-03-31"),
                                   ("Annual report", "03-31", "Plan 2026-27\nFor the financial year 2025-26", "2026-03-31")]:
        assert plan_periods(_doc(title, text), fiscal_year_end=fye, recorded=set()).current == want, (title, text)


def test_two_years_in_a_calendar_year_report_change_nothing():
    plan = plan_periods(_doc("Annual Report 2024", "Strategy 2024-25"), fiscal_year_end="12-31", recorded=set())
    assert plan.planned == ["2024-12-31"]
    assert plan_periods(_doc("Annual Report 2024", "Targets 2024-2030"), fiscal_year_end="03-31", recorded=set()).current == "2024-03-31"


def test_union_planned_latest_first():
    a = plan_periods(_doc(), fiscal_year_end=None, recorded=set())
    b = plan_periods(_doc("Report 2023", "FY2022 comparatives"), fiscal_year_end=None, recorded=set())
    docs = [_doc(), _doc("Report 2023", "FY2022 comparatives")]
    for d, p in zip(docs, (a, b), strict=True):
        d.period_plan = p
    assert union_planned(docs) == ["2024-12-31", "2023-12-31", "2022-12-31"]


def test_prompt_lists_planned_periods(fake_llm):
    llm = fake_llm({"ExtractionDraft": [ExtractionDraft(confidence=0.5)]})
    field = FieldDefinition(name="F", description="d", data_type=FieldDataType.NUMBER, extraction_instructions="i")
    asyncio.run(extract_field("Co", field, [], llm, planned_periods=["2024-12-31", "2023-12-31"]))
    assert "2023-12-31" in llm.prompts[0]
