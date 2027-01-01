"""Spec extraction-precision slice 2: GHG table values per year and the `table` cross-source reference."""

import pytest

from arp.checks.climate_math import ghg_values_by_year
from arp.checks.cross_source import Reference
from arp.config import Settings
from arp.extraction.extractor_agent import ExtractionDraft, PeriodValue
from arp.extraction.pipeline import _extract_company, build_references
from arp.extraction.verifier_agent import VerifierOutput
from arp.ingestion.base import DocumentSource
from arp.ingestion.registry import DocumentSourceRegistry
from arp.presets.registry import PRESETS
from arp.schemas.common import Citation, CompanyRef, DocType, SourceDocument, TableCell, TableSpan
from arp.schemas.datapoints import ExtractedField, FieldStatus
from tests.postgres_helpers import pg_dsn  # noqa: F401  (fixture helper used by the `pg` marker)


def _table(rows: dict[str, dict[str, str]], caption: str | None = "GHG emissions (MtCO2e)", unit_note=None):
    """(text, [TableSpan]) with one cell per (row, column), each cell located in `text`."""
    text, cells = "", []
    for row, cols in rows.items():
        for col, cell in cols.items():
            cells.append(TableCell(row_label=row, col_label=col, char_start=len(text), char_end=len(text) + len(cell)))
            text += cell + " "
    return text, TableSpan(table_id="t1", char_start=0, char_end=len(text), caption=caption, unit_note=unit_note, cells=cells)


def _values(rows, **kw):
    text, span = _table(rows, **kw)
    return ghg_values_by_year(text, [span])


def test_unit_from_caption_million_and_row_label():
    assert _values({"Scope 1": {"2024": "2.5"}}, caption="GHG emissions (million metric tons CO2e)") == {"scope1_mt": {2024: 2.5}}  # AC-15d
    assert _values({"Scope 1 (ktCO2e)": {"2024": "2500"}}, caption="GHG emissions") == {"scope1_mt": {2024: 2.5}}  # AC-15e
    assert _values({"Scope 1 ('000 tCO2e)": {"2024": "2500"}}) == {"scope1_mt": {2024: 2.5}}  # AC-15h row label before caption
    assert _values({"Scope 1": {"2024": "2500"}}, caption="GHG emissions", unit_note="tonnes CO2e") == {"scope1_mt": {2024: 0.0025}}


def test_no_unit_named_means_no_value():  # AC-15b
    assert _values({"Scope 1": {"2024": "2.5"}}, caption="GHG emissions") == {}


def test_column_labels_with_one_plain_year_only():  # AC-15f
    rows = {"Scope 1": {"FY": "2.5", "2023/24": "2.4", "FY2022": "2.6", "2023-24": "2.3", "2021-2022": "2.2"}}
    assert _values(rows) == {"scope1_mt": {2022: 2.6}}


def test_market_based_scope2_wins_per_year():  # AC-15g
    rows = {"Scope 2 location-based": {"2023": "1.0", "2024": "1.1"}, "Scope 2 market-based": {"2024": "0.8"}}
    assert _values(rows) == {"scope2_mt": {2023: 1.0, 2024: 0.8}}


def test_scope3_needs_total_row_and_first_table_wins():
    text1, t1 = _table({"Total Scope 3": {"2024": "10"}, "Scope 3": {"2024": "99"}})
    text2, t2 = _table({"Total Scope 3": {"2024": "11"}})
    text = text1 + text2
    shifted = t2.model_copy(update={"cells": [c.model_copy(update={"char_start": c.char_start + len(text1), "char_end": c.char_end + len(text1)}) for c in t2.cells]})
    assert ghg_values_by_year(text, [t1, shifted]) == {"scope3_mt": {2024: 10.0}}


def _field(period_end: str, field_id: str = "tp_h_scope1_emissions") -> ExtractedField:
    return ExtractedField(field_id=field_id, field_name=field_id, value=2.4e6, confidence=0.9, value_state="found",
                          canonical_value=2.4e6, canonical_unit="tCO2e", period_end=period_end, method="extracted")


def _build(fields, table_values):
    return build_references(fields, facts=None, history=None, published={}, company_id="c1", issuer_key="lei:K1", specs={},
                            table_values=table_values)


def test_table_reference_only_for_the_row_year():  # AC-15, AC-16
    refs = _build([_field("2024-12-31"), _field("2023-12-31")], {"scope1_mt": {2024: 2.5}})
    assert refs == {"lei:K1:tp_h_scope1_emissions:2024-12-31": [Reference(source="table", value=2_500_000.0, unit="tCO2e")]}
    assert _build([_field("2024-12-31")], None) == {}
    assert _build([_field("2024-12-31", "tp_h_scope2_emissions")], {"scope1_mt": {2024: 2.5}}) == {}


def test_preset_tags():  # AC-10, as amended: only tc_rnd_total is tagged, us-gaap only
    rev = {f.field_id: f for f in PRESETS["sch_green_lowcarbon"]().fields}
    cap = {f.field_id: f for f in PRESETS["sch_transition_capex"]().fields}
    assert rev["revenue_total"].xbrl_tags == [] and rev["revenue_total"].version == 6  # 6: the template keys, the reading of "m" as million, the review against reports and the fact text moved it up one version each
    assert cap["tc_rnd_total"].xbrl_tags[0] == "us-gaap:ResearchAndDevelopmentExpense" and cap["tc_rnd_total"].version == 5
    assert all(t.startswith("us-gaap:") for t in cap["tc_rnd_total"].xbrl_tags)
    assert cap["tc_capex_total"].xbrl_tags == [] and cap["tc_capex_total"].version == 4


@pytest.mark.parametrize("caption, row, cell, expected", [
    ("GHG emissions (MTCO2e)", "Scope 1", "2500000", 2.5),  # US metric tons, not megatonnes
    ("GHG emissions (Mio. t CO2e)", "Scope 1", "2.5", 2.5),
    ("GHG emissions (mn tCO2e)", "Scope 1", "2.5", 2.5),
    ("GHG emissions (Tsd. t CO2e)", "Scope 1", "2500", 2.5),
    ("GHG emissions", "Scope 1", "2.5", None),
    ("insgesamt CO2e (t)", "Scope 1", "2500000", 2.5),
    ("GHG emissions (mt)", "Scope 1", "2.5", None),  # a lone lower-case mt names no unit
])
def test_unit_terms_are_bounded_and_case_aware(caption, row, cell, expected):
    got = _values({row: {"2024": cell}}, caption=caption)
    assert (got["scope1_mt"][2024] if got else None) == expected


def test_ambiguous_separators_and_intensity_captions_are_skipped():
    assert _values({"Scope 1 (ktCO2e)": {"2024": "2,500"}}) == {}  # 2500 or 2.5: not guessed
    assert _values({"Scope 1": {"2024": "812.345"}}, caption="GHG emissions (tCO2e)") == {}
    assert _values({"Scope 1 (ktCO2e)": {"2024": "12500"}}) == {"scope1_mt": {2024: 12.5}}
    assert _values({"Scope 1": {"2024": "120"}}, caption="GHG emissions intensity (tCO2e per EUR million revenue)") == {}
    assert _values({"Scope 1": {"2024": "2.5"}}, caption="GHG emissions 2023/2024 (MtCO2e)") == {"scope1_mt": {2024: 2.5}}


def test_ambiguous_columns_and_intensity_unit_notes():  # AC-15i, AC-15j, AC-15k
    assert _values({"Scope 1": {"2024": "1,234", "2023": "812.345"}}, caption="GHG emissions (ktCO2e)") == {}
    assert _values({"Scope 1": {"2024": "2.5"}}, unit_note="tCO2e per EUR million revenue") == {}
    assert _values({"Scope 1": {"2024": "2.5"}}, caption="GHG intensity (MtCO2e)") == {}
    assert _values({"Scope 1": {"2024": "1,234.5"}}, caption="GHG emissions (ktCO2e)") == {"scope1_mt": {2024: 1.2345}}


def test_intensity_rows_and_change_columns_are_skipped():
    rows = {"Scope 1 intensity (tCO2e per EUR million revenue)": {"2024": "120"}, "Scope 1": {"% change 2024": "-3", "2024": "2.5"}}
    assert _values(rows) == {"scope1_mt": {2024: 2.5}}


pytestmark_pg = pytest.mark.usefixtures("pg")


class _Docs(DocumentSource):
    name = "fixed"

    def __init__(self, docs):
        self._docs = docs

    async def fetch(self, company, doc_types=None):
        return self._docs


def _doc(value_cell: str, said: str) -> SourceDocument:
    sentence = f"Our scope 1 emissions were {said} tCO2e in 2024. "
    text, span = _table({"Scope 1": {"2024": value_cell}})
    return SourceDocument(company_id="c1", doc_type=DocType.SUSTAINABILITY_REPORT, title="Report 2024",
                          full_text=sentence + text, table_spans=[span.model_copy(update={"cells": [
                              c.model_copy(update={"char_start": c.char_start + len(sentence), "char_end": c.char_end + len(sentence)})
                              for c in span.cells]})])


async def _run(tmp_path, fake_llm, extracted: float, cell: str):
    said = f"{extracted:,.0f}"
    doc = _doc(cell, said)
    quote = f"scope 1 emissions were {said} tCO2e"
    draft = ExtractionDraft(values=[PeriodValue(
        value=extracted, raw_value_text=f"{said} tCO2e", unit_text="tCO2e", period_text="2024",
        citations=[Citation(doc_id=doc.doc_id, doc_type=doc.doc_type, quote=quote)])], confidence=0.9)
    verifier = VerifierOutput(agrees=True, corrected_value=None, confidence=0.9, notes="ok")
    field = next(f for f in PRESETS["transition_plan_indicators"]().fields if f.field_id == "tp_h_scope1_emissions")
    schema = PRESETS["transition_plan_indicators"]().model_copy(
        update={"fields": [field.model_copy(update={"status": FieldStatus.RELEASED})], "release_flag": True})
    settings = Settings(anthropic_api_key="unused", runs_dir=tmp_path / "runs", schema_registry_dir=tmp_path / "schemas",
                        documents_dir=tmp_path / "docs", cache_dir=tmp_path / "cache", discovery_state_dir=tmp_path / "disc")
    result = await _extract_company(
        CompanyRef(company_id="c1", name="Acme", ticker="ACME"), schema, registry=DocumentSourceRegistry([_Docs([doc])]),
        llm=fake_llm({"ExtractionDraft": [draft]}), verifier_llm=fake_llm({"VerifierOutput": [verifier]}),
        settings=settings, trial=True)
    (f,) = result.record.fields
    return f


@pytest.mark.usefixtures("pg")
async def test_table_disagreement_fails_cross_source(tmp_path, fake_llm):  # AC-13
    f = await _run(tmp_path, fake_llm, 2_400_000.0, "2.5")
    results = [c for c in f.checks if c.check_id == "cross_source"]
    assert [c.outcome for c in results] == ["fail"] and "table 2.5e+06 vs extracted 2.4e+06" in results[0].detail
    assert any("check_failed" in str(r) for r in f.review_reasons)


@pytest.mark.usefixtures("pg")
async def test_table_agreement_passes_cross_source(tmp_path, fake_llm):  # AC-14
    f = await _run(tmp_path, fake_llm, 2_500_000.0, "2.5")
    assert [c.outcome for c in f.checks if c.check_id == "cross_source"] == ["pass"]
    assert not any(n.startswith("cross_source:") for n in (f.verifier_notes or "").split("\n"))



@pytest.mark.usefixtures("pg")
async def test_rnd_total_takes_the_tagged_fact_without_a_model_call(tmp_path, fake_llm):  # AC-11, AC-12
    from tests.test_tagged_first import _Docs as _TextDocs
    from tests.test_tagged_first import _FakeXbrl, _settings

    row = {"start": "2024-01-01", "end": "2024-12-31", "val": 1_234_000_000, "fy": 2024, "fp": "FY", "form": "10-K",
           "filed": "2025-02-01", "accn": "0001-24-000001"}
    facts = {"facts": {"us-gaap": {"ResearchAndDevelopmentExpense": {"units": {"USD": [row]}}}}}
    schema = PRESETS["sch_transition_capex"]()
    field = next(f for f in schema.fields if f.field_id == "tc_rnd_total").model_copy(update={"status": FieldStatus.RELEASED})
    schema = schema.model_copy(update={"fields": [field], "release_flag": True})
    doc = SourceDocument(company_id="c1", doc_type=DocType.ANNUAL_REPORT_10K, title="Annual report 2024", full_text="Acme annual report 2024.")
    company = CompanyRef(company_id="c1", name="Acme", ticker="ACME", cik="0000000001", isic_code="241")

    llm = fake_llm({})  # no scripted answer: a model call raises, which is how the test sees one

    async def run(xbrl_facts):
        res = await _extract_company(company, schema, registry=DocumentSourceRegistry([_TextDocs([doc])]), llm=llm, verifier_llm=fake_llm({}),
                                     settings=_settings(tmp_path), xbrl_source=_FakeXbrl(xbrl_facts), trial=True)
        return res.record.fields

    (f,) = await run(facts)
    assert (f.method, f.value, f.unit) == ("tagged", 1_234_000_000.0, "USD") and llm.calls == []
    with pytest.raises(AssertionError):  # no fact for the year: the model path runs
        await run({"facts": {}})
    assert llm.calls == ["ExtractionDraft"]
