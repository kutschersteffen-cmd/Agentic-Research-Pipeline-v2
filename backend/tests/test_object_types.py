"""Slice 4 of the spec page-reading-fact-vocabulary: object types, read by two models, one row per fact."""

import json

import pytest
from pydantic import ValidationError

from arp.config import Settings
from arp.extraction.object_reading import (
    MAX_BLOCKS,
    Answers,
    FactDraft,
    ObjectDraft,
    ObjectQuestion,
    ObjectReading,
    ObjectSecondReading,
    feature,
    read_objects,
)
from arp.extraction.object_rows import slug_of
from arp.extraction.page_evidence import _page as _page_chunk
from arp.extraction.pipeline import _extract_company
from arp.ingestion.registry import DocumentSourceRegistry
from arp.schemas.common import CompanyRef, DocType, SourceDocument
from arp.schemas.datapoints import CheckConfig, DataPointSchema, FieldDefinition, FieldQuality, FieldStatus
from arp.schemas.object_types import DISTINGUISH, ObjectType
from arp.schemas.review import period_key
from tests.pdf_fixtures import FILLER, make_pdf
from tests.test_extraction_pipeline import _FixedDocSource
from tests.test_langchain_client_retry import _message, _streamed, _streaming_client

COMPANY = CompanyRef(company_id="c1", name="Acme Cement AG", ticker="ACME", isic_code="2394")
EMISSIONS = ObjectType(
    type_id="emissions", name="Emissions", description="The group or a named part of it.", standard_refs=["ESRS E1-6"],
    search_queries=["Scope 1 emissions"], counter_queries=["does not report emissions"])
METRIC = ObjectType(type_id="pay_metric", name="Pay metric", description="One performance measure.",
                    search_queries=["performance measure of the bonus plan"])
GROSS, NET, SITE = "Gross Scope 1 emissions of the group 61.3 Mt CO2e", "Net Scope 1 emissions of the group 55.0 Mt CO2e", "Lengfurt site emitted 0.8 Mt CO2e"
QUANTIFIED_A, QUANTIFIED_B = "Metric A has a stated target of ten points", "Metric B has a stated target of five points"


def _spec(field_id: str, object_type: str | None = "emissions", data_type="number", unit=None, **kw) -> FieldDefinition:
    return FieldDefinition(field_id=field_id, name=kw.pop("name", "Scope emissions"), description=field_id, data_type=data_type, unit=unit,
                           extraction_instructions="As printed.", object_type=object_type, status=FieldStatus.RELEASED, required=False, **kw)


SCOPE1 = _spec("fc_scope1_t", unit="tCO2e",
               distinguish={"level": ["group", "site"], "net": ["gross", "net"], "gas": ["co2", "co2e"]})
SCOPE3 = _spec("fc_scope3_t", unit="tCO2e")
QUANTIFIED = _spec("fp_metric_quantified", "pay_metric", "boolean", name="Metric quantified")


def _schema(*fields, types=(EMISSIONS,), **kw) -> DataPointSchema:
    return DataPointSchema(schema_id="sch_objects", name="Objects", fields=list(fields), object_types=list(types), **kw)


def _document(pages: list[str], doc_id="r1", paged=True, **kw) -> SourceDocument:
    return SourceDocument(
        doc_id=doc_id, company_id="c1", doc_type=DocType.SUSTAINABILITY_REPORT, title="Acme Cement AG Sustainability Report 2025", full_text="".join(pages),
        content_key=doc_id, page_breaks=[sum(map(len, pages[:i])) for i in range(len(pages))] if paged else [], **kw)


def _page(*sentences: str) -> str:
    body = "\n".join([FILLER] * 5)  # around the sentences, so that the passage holding them starts on their page
    return f"{body}\n" + "\n".join(f"{s}." for s in sentences) + f"\n{body}\n"


REPORT = _document([_page("Contents"), _page(GROSS, NET), _page("Scope 1 emissions in 2025 and 2024", SITE, "Scope 1 emissions 2024 were 60 Mt CO2e")])


def _fact(value, quote, field_id="fc_scope1_t", unit="Mt CO2e", year=2025, page=2, **answers) -> FactDraft:
    return FactDraft(field_id=field_id, value=value, unit=unit, year=year, page=page, quote=quote, answers=Answers(**answers))


def _gross(value=61.3, quote=GROSS, **kw) -> FactDraft:
    return _fact(value, quote, **{"level": "group", "net": "gross", "gas": "co2e", **kw})


def _net(value=55.0, quote=NET, **kw) -> FactDraft:
    return _gross(value, quote, **{"net": "net", **kw})


def _object(*facts, name="Group", same_as=None) -> ObjectDraft:
    return ObjectDraft(name=name, same_as=same_as, facts=list(facts))


def _script(first, second=None) -> dict:
    """The answers of both models; the second reading is the first one again unless given."""
    second = first if second is None else second
    return {"ObjectReading": [ObjectReading(objects=first)], "ObjectSecondReading": [ObjectSecondReading(objects=second)]}


class _Models:
    """Answers by reading: `answer(output model name, prompt)` gives the objects or raises."""

    def __init__(self, answer):
        self.answer, self.calls, self.prompts = answer, [], []

    async def complete_structured(self, *, output_model, prompt, **_):
        from arp.platform.llm.base import LLMUsage

        self.calls.append(output_model.__name__)
        self.prompts.append(prompt)
        named = {"named_on": "page 2: Group"} if "named_on" in output_model.model_fields else {}
        return output_model(objects=self.answer(output_model.__name__, prompt), **named), LLMUsage(model=output_model.__name__)


async def _run(llm, schema, *documents, company=COMPANY, traces=None, verifier_llm=None, **settings):
    settings = Settings(**{"evidence_profile": "fulltext", **settings})
    documents = list(documents or [REPORT])
    result = await _extract_company(
        company, schema, registry=DocumentSourceRegistry([_FixedDocSource(documents)]), llm=llm, verifier_llm=verifier_llm or llm, settings=settings,
        documents=documents, traces=traces,
        qualities={(f.field_id, f.version): FieldQuality(field_id=f.field_id, version=f.version, first_audit_passed=True) for f in schema.fields})
    return result.record.fields


def _reasons(row) -> list[str]:
    return [str(r) for r in row.review_reasons]


# --- The schema ---


@pytest.mark.parametrize("build, named", [
    (lambda: _schema(SCOPE1, types=(EMISSIONS, METRIC)), "pay_metric"),
    (lambda: _schema(SCOPE1, types=(EMISSIONS, EMISSIONS)), "emissions"),
    (lambda: _schema(_spec("f", "x")), "f: names unknown object type x"),
    (lambda: _schema(_spec("f", xbrl_tags=["us-gaap:Revenues"])), "f: .*xbrl_tags"),
    (lambda: _schema(_spec("f", planned_field_id="g")), "f: .*planned_field_id"),
    (lambda: _schema(_spec("f", check_config=CheckConfig(part_of="g"))), "f: .*part_of"),
    (lambda: _schema(_spec("f", distinguish={"colour": ["red"]})), "f: .*colour"),
    (lambda: _schema(_spec("f", distinguish={"net": ["red"]})), "f: .*net.*red"),
    (lambda: _schema(_spec("f", distinguish={"net": []})), "f: .*net"),
    (lambda: _schema(_spec("f", distinguish={"per": ["t CO2"]})), "f: .*per"),
])
def test_a_schema_with_a_wrong_object_type_is_refused(build, named):  # AC-31
    with pytest.raises(ValidationError, match=named):
        build()


def test_free_rate_ids_and_range_checks_are_accepted():
    f = _spec("f", distinguish={"per": ["t_cementitious"]}, check_config=CheckConfig(min_value=0, max_value=100))
    assert _schema(f).fields[0].distinguish == {"per": ["t_cementitious"]}


def test_unset_object_types_stay_out_of_the_dump():  # AC-32
    schema = DataPointSchema(name="s", fields=[_spec("f", None)])
    assert "object_types" not in schema.model_dump()
    assert not {"object_type", "distinguish"} & schema.model_dump()["fields"][0].keys()


@pytest.mark.parametrize("name, slug", [
    ("Lengfurt Plant", "lengfurt-plant"), ("  Zürich (CH) ", "zurich-ch"), ("x" * 60, "x" * 60)])
def test_a_slug_is_the_name_in_lower_case_ascii(name, slug):
    assert slug_of(name, None, []) == slug


def test_long_and_empty_names_end_in_a_hash():  # AC-41b
    a, b = slug_of("Plant " * 14 + "north1", None, []), slug_of("Plant " * 14 + "north2", None, [])
    assert (len(a), len(b)) == (60, 60) and a != b
    assert slug_of("東京", None, []) != slug_of("大阪", None, []) and len(slug_of("東京", None, [])) == 9


# --- Two readings, one row per fact ---

pytestmark = pytest.mark.usefixtures("pg", "reads_passages")


async def test_each_distinction_is_a_row_of_its_own(fake_llm):  # AC-33, AC-35
    llm = fake_llm(_script([_object(_gross(), _net())]))
    gross, net = await _run(llm, _schema(SCOPE1))
    assert llm.calls == ["ObjectReading", "ObjectSecondReading"]
    assert gross.basis == "object:emissions:group:level=group:net=gross:gas=co2e"
    assert net.basis == "object:emissions:group:level=group:net=net:gas=co2e"
    assert (gross.canonical_value, net.canonical_value) == (pytest.approx(61_300_000), pytest.approx(55_000_000))
    assert (gross.object_type, gross.object_name, gross.period_end, gross.confidence) == ("emissions", "Group", "2025-12-31", 1.0)
    assert {"level=group", "net=gross", "gas=co2e"} <= set(gross.qualifiers) and "period_assumed" not in gross.qualifiers
    assert (gross.citations[0].page, gross.grounded, gross.route) == (2, True, "auto_accept")
    assert gross.verifier_notes == net.verifier_notes == "Both readings agree."
    assert period_key(gross) == "2025-12-31|object|emissions|group|level=group|net=gross|gas=co2e"


async def test_another_objects_figure_is_no_comparative(fake_llm):  # AC-35a
    site = _fact(0.8, SITE, year=2024, page=3, level="site", net="gross", gas="co2e")
    before = _gross(60, "Scope 1 emissions 2024 were 60 Mt CO2e", year=2024, page=3)
    rows = await _run(fake_llm(_script([_object(_gross(), before), _object(site, name="Lengfurt")])), _schema(SCOPE1))
    assert [(r.period_end, r.route) for r in rows] == [
        ("2025-12-31", "auto_accept"), ("2024-12-31", "auto_accept"), ("2024-12-31", "auto_accept")]


async def test_one_model_for_both_roles_confirms_nothing(fake_llm):  # AC-35b
    llm = fake_llm(_script([_object(_gross(), _net())]))
    rows = await _run(llm, _schema(SCOPE1), llm_model="m", llm_verifier_model="m")
    assert llm.calls == ["ObjectReading"]
    assert [_reasons(r) for r in rows] == [["unverified_list_item"]] * 2 and rows[0].confidence == 0.5


async def test_the_same_quote_confirms_a_number_under_another_name(fake_llm):  # AC-36
    rows = await _run(fake_llm(_script([_object(_gross(), _net())], [_object(_gross(), _net(), name="Acme group")])), _schema(SCOPE1))
    assert [(r.verifier_notes, r.object_name) for r in rows] == [("Both readings agree.", "Group")] * 2


async def test_equal_numbers_of_different_objects_do_not_confirm_each_other(fake_llm):  # AC-36a
    weight = _spec("fp_metric_weight_pct", "pay_metric", "percentage", "%", name="Metric weight")
    ebit, roce, cash = (f"The performance measure {name} has a weight of 25 %" for name in ("EBIT", "ROCE", "Free cash flow"))
    report = _document([_page("Contents"), _page("Performance measure of the bonus plan", ebit, roce, cash)])

    def metric(name, quote):
        return _object(_fact(25, quote, weight.field_id, "%"), name=name)

    first, second = [metric("EBIT", ebit), metric("ROCE", roce)], [metric("ROCE", roce), metric("Free cash flow", cash)]
    rows = await _run(fake_llm(_script(first, second)), _schema(weight, types=(METRIC,)), report)
    assert [(r.object_name, r.value, r.route, r.verifier_notes) for r in rows] == [
        ("EBIT", 25, "review", "Only the first reading found this."),
        ("ROCE", 25, "auto_accept", "Both readings agree."),
        ("Free cash flow", 25, "review", "Only the second reading found this.")]


async def test_another_answer_for_the_same_value_is_a_conflict(fake_llm):  # AC-37
    gross, net = await _run(fake_llm(_script([_object(_gross(), _net())], [_object(_gross(net="net"), _net())])), _schema(SCOPE1))
    assert _reasons(gross) == ["unverified_list_item"] and gross.verifier_notes == "Only the first reading found this."
    assert net.canonical_value == pytest.approx(55_000_000) and _reasons(net) == ["conflict"] and net.route == "review"
    assert [(a.value, a.source) for a in net.alternatives] == [(61.3, "verifier")]


async def test_a_number_printed_once_is_one_row_under_two_spellings_of_a_name(fake_llm):
    open_, long = _fact(55.0, NET), "the efficiency of its network infrastructure in Brazil"  # open_: nothing about level, net or gas
    first = [_object(open_, name=f"Plant's grid and {long}"), _object(_net(), name=f"Plant’s grid and {long}")]
    rows = await _run(fake_llm(_script(first, first)), _schema(SCOPE1))
    assert [(r.value, r.object_name, _reasons(r)) for r in rows] == [(55.0, f"Plant’s grid and {long}", [])]  # the row that says what it stands for


async def test_a_name_with_one_more_word_is_another_object_with_the_same_printed_number(fake_llm):
    objects = [_object(_net(), name="Wind"), _object(_net(), name="Wind (subsidiary)")]
    rows = await _run(fake_llm(_script(objects, objects)), _schema(SCOPE1))
    assert [r.object_name for r in rows] == ["Wind", "Wind (subsidiary)"]


async def test_a_number_given_as_text_is_found_on_its_page_like_a_number(fake_llm):
    report = _document([_page("Contents"), _page("Scope 1 emissions of the sites", "2024 : 0.7 Mt", "2025: 0.8 Mt")])
    (row,) = await _run(fake_llm(_script([_object(_gross("0.8", "2025: 0.8 Mt", level="site"), name="Lengfurt")])), _schema(SCOPE1), report)
    assert (row.value, row.citations[0].page, "not_grounded" in _reasons(row)) == (0.8, 2, False)


def _two_tables(first_names, second_names, quotes):
    """The same line in two tables: 0.7 on page 2, 0.8 on page 3."""
    pages = [(0.7, 2, quotes[0]), (0.8, 3, quotes[1])]
    return [[_object(_gross(value, quote, page=page, level="site"), name=name) for name, (value, page, quote) in zip(names, pages, strict=True)]
            for names in (first_names, second_names)]


async def test_the_same_line_of_two_tables_takes_the_name_that_tells_them_apart(fake_llm):
    report = _document([_page("Contents"), _page("Scope 1 emissions of the sites 0.7 Mt"), _page("Scope 1 emissions of the sites 0.8 Mt")])
    first, second = _two_tables(["Sites", "Sites"], ["Sites bond A", "Sites bond B"], ["emissions of the sites 0.7 Mt", "emissions of the sites 0.8 Mt"])
    rows = await _run(fake_llm(_script(first, second)), _schema(SCOPE1), report)
    assert sorted((r.value, r.object_name, bool(r.alternatives)) for r in rows) == [(0.7, "Sites", False), (0.8, "Sites bond B", False)]


async def test_a_value_of_both_readings_points_at_the_quote_that_is_on_the_page(fake_llm):
    first, second = _object(_gross(quote="61.3 in words of no page", gas=None)), _object(_gross())
    (row,) = await _run(fake_llm(_script([first], [second])), _schema(SCOPE1))
    assert (row.value, row.citations[0].page, "not_grounded" in _reasons(row)) == (61.3, 2, False)


async def test_the_two_tables_stay_apart_when_a_reading_left_a_distinction_open_in_one(fake_llm):
    report = _document([_page("Contents"), _page("Scope 1 emissions of the sites 0.7 Mt"), _page("Scope 1 emissions of the sites 0.8 Mt")])
    first, second = _two_tables(["Sites", "Sites"], ["Sites", "Sites bond B"], ["emissions of the sites 0.7 Mt", "emissions of the sites 0.8 Mt"])
    first[0].facts[0].answers.gas = None
    rows = await _run(fake_llm(_script(first, second)), _schema(SCOPE1), report)
    assert sorted((r.value, r.object_name) for r in rows) == [(0.7, "Sites"), (0.8, "Sites bond B")]


async def test_a_number_its_page_prints_twice_is_kept_apart_by_the_page_both_readings_name(fake_llm):
    report = _document([_page("Contents"), _page("Scope 1 emissions of the sites 0.7 Mt"), _page("Scope 1 emissions 0.8 Mt", "In the chart 0.8 Mt")])
    first, second = _two_tables(["Sites", "Sites"], ["Sites", "Sites"], ["emissions of the sites 0.7 Mt", "0.8"])
    rows = await _run(fake_llm(_script(first, second)), _schema(SCOPE1), report)
    assert sorted((r.value, r.object_name, "not_grounded" in _reasons(r)) for r in rows) == [(0.7, "Sites", False), (0.8, "Sites (page 3)", True)]


@pytest.mark.parametrize("paged", [True, False])
async def test_a_yes_of_another_object_confirms_nothing(fake_llm, paged):  # AC-37a, AC-37c
    report = _document([_page("Contents"), _page("The bonus plan has a performance measure", QUANTIFIED_A),
                        _page("The bonus plan has a performance measure", QUANTIFIED_B)], paged=paged)
    a = _object(_fact(True, QUANTIFIED_A, "fp_metric_quantified", None), name="Metric A")
    b = _object(_fact(True, QUANTIFIED_B, "fp_metric_quantified", None, page=3), name="Metric B")
    rows = await _run(fake_llm(_script([a], [b])), _schema(QUANTIFIED, types=(METRIC,)), report)
    assert [(r.object_name, r.value, r.grounded, _reasons(r)) for r in rows] == [
        ("Metric A", True, True, ["unverified_list_item"]), ("Metric B", True, True, ["unverified_list_item"])]


async def test_a_yes_from_the_same_quote_is_confirmed_under_another_name(fake_llm):
    report = _document([_page("Contents"), _page("The bonus plan has a performance measure", QUANTIFIED_A)])
    fact = _fact("yes", QUANTIFIED_A, "fp_metric_quantified", None)
    (row,) = await _run(fake_llm(_script([_object(fact, name="Metric A")], [_object(fact, name="A")])),
                        _schema(QUANTIFIED, types=(METRIC,)), report)
    assert (row.value, row.verifier_notes) == (True, "Both readings agree.")


async def test_a_failed_second_reading_confirms_nothing():  # AC-37b
    def answer(reading, _prompt):
        if reading == "ObjectSecondReading":
            raise RuntimeError("provider error")
        return [_object(_gross(), _net())]

    llm = _Models(answer)
    rows = await _run(llm, _schema(SCOPE1))
    assert [_reasons(r) for r in rows] == [["unverified_list_item"]] * 2


async def test_an_ambiguous_dollar_is_compared_as_printed(fake_llm):  # AC-37d
    pay = _spec("fp_exec_total_pay", data_type="currency_amount", unit="USD", name="Total pay")
    quote = "Scope 1 emissions aside, total pay was $ 1,200,000"
    report = _document([_page("Contents"), _page(quote)])
    fact = _fact(1_200_000, quote, "fp_exec_total_pay", "$")
    (same,) = await _run(fake_llm(_script([_object(fact)])), _schema(pay), report)
    assert same.verifier_notes.startswith("Both readings agree.") and _reasons(same) == ["check_failed"] and same.route == "review"
    (differs,) = await _run(fake_llm(_script([_object(fact)], [_object(fact.model_copy(update={"value": 1_300_000.0}))])), _schema(pay), report)
    assert "conflict" in _reasons(differs) and differs.value == 1_200_000


async def test_a_fact_of_the_second_reading_alone_is_a_row_in_review(fake_llm):  # AC-38
    gross, net = await _run(fake_llm(_script([_object(_gross())], [_object(_gross(), _net())])), _schema(SCOPE1))
    assert gross.route == "auto_accept"
    assert (net.route, net.verifier_notes, _reasons(net)) == ("review", "Only the second reading found this.", ["unverified_list_item"])


async def test_a_quote_with_another_number_does_not_ground_the_value(fake_llm):  # AC-39
    (row,) = await _run(fake_llm(_script([_object(_gross(16.3))])), _schema(SCOPE1))
    assert not row.grounded and "not_grounded" in _reasons(row) and row.route == "review"


async def test_a_quote_that_is_nowhere_stays_visible(fake_llm):
    (row,) = await _run(fake_llm(_script([_object(_gross(quote="Gross emissions came to 61.3 in total"))])), _schema(SCOPE1))
    assert not row.grounded and row.citations[0].quote == "Gross emissions came to 61.3 in total" and row.citations[0].page is None


async def test_the_quote_decides_between_two_documents_with_the_same_page(fake_llm):  # AC-39a
    pages = [_page(f"Scope 1 emissions, part {i}") for i in range(4)]
    first = _document([*pages, _page("Scope 1 emissions of an associate")], "r1")
    second = _document([*pages, _page(GROSS)], "r2")
    (row,) = await _run(fake_llm(_script([_object(_gross(page=5))])), _schema(SCOPE1), first, second)
    assert (row.citations[0].doc_id, row.citations[0].page, row.grounded) == ("r2", 5, True)


@pytest.mark.parametrize("answer", [None, "netto"])
async def test_an_open_distinction_goes_to_review(fake_llm, answer):  # AC-40
    (row,) = await _run(fake_llm(_script([_object(_gross(net=answer))])), _schema(SCOPE1))
    assert row.basis == "object:emissions:group:level=group:gas=co2e" and _reasons(row) == ["check_failed"]
    assert "The report does not say: net." in row.verifier_notes


async def test_two_values_of_one_reading_are_one_row(fake_llm):  # AC-41
    rows = await _run(fake_llm(_script([_object(_gross(), _gross(), _gross(55.0, NET))], [_object(_gross())])), _schema(SCOPE1))
    assert len(rows) == 1 and rows[0].value == 61.3 and _reasons(rows[0]) == ["conflict"]
    assert [(a.value, a.source) for a in rows[0].alternatives] == [(55.0, "extractor")]


async def test_two_readings_with_different_values_are_one_row(fake_llm):  # AC-41a
    (row,) = await _run(fake_llm(_script([_object(_gross())], [_object(_gross(60.3))])), _schema(SCOPE1))
    assert (row.value, [a.value for a in row.alternatives], row.verifier_notes) == (61.3, [60.3], "The readings differ.")
    assert "conflict" in _reasons(row) and row.conflicting_sources


async def test_a_fact_without_a_year_takes_the_latest_planned_period(fake_llm):  # AC-42
    (row,) = await _run(fake_llm(_script([_object(_gross(year=None))])), _schema(SCOPE1))
    assert row.period_end == "2025-12-31" and "period_assumed" in row.qualifiers


async def test_an_undated_type_ignores_a_year(fake_llm):
    undated = EMISSIONS.model_copy(update={"dated": False})
    (row,) = await _run(fake_llm(_script([_object(_gross(year=2030))])), _schema(SCOPE1, types=(undated,)))
    assert row.period_end == "2025-12-31" and "period_assumed" not in row.qualifiers


async def test_facts_of_other_fields_and_without_a_value_are_dropped(fake_llm):
    facts = [_gross(), _gross(None), _gross(field_id="fc_unknown")]
    rows = await _run(fake_llm(_script([_object(*facts)])), _schema(SCOPE1))
    assert len(rows) == 1


async def test_a_quote_with_an_excluded_keyword_goes_to_review(fake_llm):
    llm = fake_llm(_script([_object(_gross(), _net())]))
    gross, net = await _run(llm, _schema(SCOPE1.model_copy(update={"exclusion_keywords": ["net"]})))
    assert "Never take the value from a sentence or table row that contains: net." in llm.prompts[0]
    assert (_reasons(gross), _reasons(net)) == ([], ["cites_excluded_keyword"])


async def test_a_rule_that_applies_during_extraction_is_named_and_starts_no_reading_of_the_field_alone(fake_llm):
    llm = fake_llm(_script([_object(_gross())]))
    strict = SCOPE1.model_copy(update={"check_config": CheckConfig(max_value=50), "during_extraction": ["range"]})
    [row] = await _run(llm, _schema(strict))
    assert "Rules this answer must keep:" in llm.prompts[0]
    assert llm.calls == ["ObjectReading", "ObjectSecondReading"] and _reasons(row) == ["check_failed"]


async def test_the_other_fields_of_the_schema_run_as_before(fake_llm):
    from arp.extraction.extractor_agent import ExtractionDraft
    from arp.extraction.verifier_agent import VerifierOutput

    plain = _spec("f_plain", None, seed_keywords=["Lengfurt"])
    llm = fake_llm({**_script([_object(_gross())]), "ExtractionDraft": [ExtractionDraft(confidence=0.9)],
                    "VerifierOutput": [VerifierOutput(agrees=True, confidence=0.9, notes="ok")]})
    rows = await _run(llm, _schema(plain, SCOPE1))
    assert [(r.field_id, r.object_type) for r in rows] == [("f_plain", None), ("fc_scope1_t", "emissions")]
    assert sorted(llm.calls) == ["ExtractionDraft", "ObjectReading", "ObjectSecondReading", "VerifierOutput"]


# --- Evidence and failures ---


def _blocks(prompt: str) -> int:
    return sum(line.startswith("[page=") for line in prompt.splitlines())


def _long_report() -> SourceDocument:
    """14 pages about Scope 1; the sentence with the gross figure is on page 1, the one with Scope 3 on page 14."""
    pages = [_page(f"Scope 1 emissions, part {i}") for i in range(14)]
    pages[0], pages[13] = _page(GROSS), _page("Scope 1 emissions aside, Scope 3 emissions were 12 Mt CO2e")
    return _document(pages)


async def test_a_failed_call_is_read_in_halves():  # AC-45
    def answer(_reading, prompt):
        if _blocks(prompt) == 14:
            raise RuntimeError("answer never fit")
        return [_object(*([_gross(page=1)] if GROSS in prompt else [_fact(12, "Scope 3 emissions were 12 Mt CO2e", "fc_scope3_t", page=14)]))]

    llm = _Models(answer)
    rows = await _run(llm, _schema(SCOPE1, SCOPE3), _long_report())
    assert [_blocks(p) for p in llm.prompts] == [14, 7, 7] * 2
    assert [(r.field_id, r.value, r.verifier_notes) for r in rows] == [
        ("fc_scope1_t", 61.3, "Both readings agree."), ("fc_scope3_t", 12, "Both readings agree.")]


async def test_a_claude_answer_cut_at_the_token_limit_is_read_in_halves(tmp_path):
    whole = ObjectReading(objects=[_object(_gross(), _net())]).model_dump(mode="json")
    halves = [ObjectReading(objects=[_object(f)]).model_dump(mode="json") for f in (_gross(), _net())]
    cut = json.dumps(whole).index(json.dumps(NET)) - 40  # inside the second fact: what came before validates on its own
    client, sent = _streaming_client(tmp_path, [
        _streamed(_message("t0", whole), cut), *(_streamed(_message("t", h)) for h in halves), _streamed(_message("t3", whole))])
    rows = await _run(client, _schema(SCOPE1))
    assert len(sent) == 4
    assert [(r.value, r.confidence) for r in rows] == [(61.3, 1.0), (55.0, 1.0)]


async def test_a_half_without_an_answer_marks_the_fields_without_a_fact():  # AC-45a
    def answer(_reading, prompt):
        if _blocks(prompt) == 14 or GROSS not in prompt:
            raise RuntimeError("answer never fit")
        return [_object(_gross(page=1))]

    scope1, scope3 = await _run(_Models(answer), _schema(SCOPE1, SCOPE3), _long_report())
    assert scope1.value == 61.3
    assert (scope3.value_state, scope3.not_found_reason, _reasons(scope3), scope3.route) == (
        "not_found", "extraction_failed", ["extraction_failed"], "review")


async def test_a_failed_first_reading_has_no_second_one():  # AC-45b
    def answer(_reading, _prompt):
        raise RuntimeError("provider error")

    llm = _Models(answer)
    rows = await _run(llm, _schema(SCOPE1, SCOPE3), _long_report())
    assert llm.calls == ["ObjectReading"] * 3
    assert [(r.not_found_reason, r.route) for r in rows] == [("extraction_failed", "review")] * 2


async def test_pages_with_images_whatever_the_reading_setting(fake_llm, tmp_path):  # AC-45e
    pages = [_page("Contents"), _page(GROSS)]
    report = _document(pages, local_path=str(make_pdf(tmp_path / "r.pdf", pages, n_pages=2)))
    html = _document([_page("Scope 1 emissions by site, web page")], "h1", paged=False)
    llm = fake_llm(_script([_object(_gross())]))
    await _run(llm, _schema(SCOPE1), report, html, evidence_reading="passages")
    assert "[page=2 | doc_type=sustainability_report | image=1]" in llm.prompts[0]
    assert pages[1] in llm.prompts[0] and "web page" in llm.prompts[0]
    assert [len(i) for i in llm.images] == [1, 1] and llm.prompts[0] == llm.prompts[1]


async def test_a_page_the_search_misses_is_read_for_its_unit_and_word(fake_llm):
    table = "Rejets, Scope emissions 61.3 Mt CO2e, 60 en 2024, 59 en 2023"
    pages = [_page("Scope 1 emissions"), *[_page("Contents")] * 3, _page(table)]
    llm = fake_llm(_script([_object(_gross(quote=table, page=5))]))
    worded = EMISSIONS.model_copy(update={"max_pages": 1, "page_units": ["CO2"], "page_words": ["rejet"]})
    (row,) = await _run(llm, _schema(SCOPE1, types=(worded,)), _document(pages))
    assert table in llm.prompts[0] and row.citations[0].page == 5 and _reasons(row) == []


async def test_a_long_document_is_read_in_parts():
    llm = _Models(lambda name, prompt: [])
    question = ObjectQuestion("Acme", EMISSIONS, [SCOPE1], [])
    doc = _document([_page(f"Page {n}") for n in range(1, MAX_BLOCKS + 3)])
    reading = await read_objects(question, [_page_chunk(doc, n) for n in range(1, MAX_BLOCKS + 3)], llm)
    assert [_blocks(p) for p in llm.prompts] == [MAX_BLOCKS, 2] and len(reading.usages) == 2


async def test_no_page_no_call(fake_llm):  # AC-46
    traces: dict = {}
    rows = await _run(fake_llm({}), _schema(SCOPE1, SCOPE3), _document([_page("Dividend policy")]), traces=traces)
    assert [(r.value_state, r.not_found_reason, r.object_type) for r in rows] == [("not_found", "no_passage", None)] * 2
    assert traces["fields"]["fc_scope1_t"]["skipped"] == "no_evidence"


async def test_only_the_document_types_of_the_type_are_searched(fake_llm):
    ten_k = EMISSIONS.model_copy(update={"doc_types": [DocType.ANNUAL_REPORT_10K]})
    (row,) = await _run(fake_llm({}), _schema(SCOPE1, types=(ten_k,)))
    assert row.not_found_reason == "no_passage"


async def test_a_type_that_does_not_apply_is_not_read(fake_llm):  # AC-47
    from arp.schemas.datapoints import ApplicabilityRules

    cement = SCOPE1.model_copy(update={"applicability_rules": ApplicabilityRules(sector_codes=["2394"])})
    (row,) = await _run(fake_llm({}), _schema(cement), company=COMPANY.model_copy(update={"isic_code": "3510"}))
    assert row.value_state == "not_applicable"


async def test_the_walkthrough_shows_both_readings(fake_llm):
    traces: dict = {}
    await _run(fake_llm(_script([_object(_gross())])), _schema(SCOPE1), traces=traces)
    entry = traces["fields"]["fc_scope1_t"]
    assert entry["extractor"]["answer"]["objects"][0]["name"] == "Group" and entry["verifier"]["blind"]
    assert {p["page_start"] for p in entry["passages"]} == {2, 3}


# --- An empty list (spec argus-checked-reading) ---


async def _calls_and_values(answers: dict, **settings) -> tuple[list[str], list]:
    llm = _Models(lambda reading, _prompt: answers[reading])
    rows = await _run(llm, _schema(SCOPE1), **{"evidence_reading": "checked", "second_model": False, **settings})
    return llm.calls, [r.value for r in rows]


async def test_an_empty_list_is_asked_for_once_more_page_by_page():  # AC-52
    calls, values = await _calls_and_values({"ObjectReading": [], "ObjectPagesReading": [_object(_gross())]})
    assert calls == ["ObjectReading", "ObjectPagesReading"]
    assert values == [61.3]


async def test_a_second_empty_list_ends_the_reading():  # AC-53
    assert await _calls_and_values({"ObjectReading": [], "ObjectPagesReading": []}) == (["ObjectReading", "ObjectPagesReading"], [None])


async def test_a_list_with_an_object_is_not_asked_for_again():  # AC-54
    assert await _calls_and_values({"ObjectReading": [_object(_gross())]}) == (["ObjectReading"], [61.3])


async def test_the_reading_by_passages_asks_no_further_time():  # AC-55
    calls, values = await _calls_and_values({"ObjectReading": [], "ObjectSecondReading": []}, evidence_reading="passages")
    assert "ObjectPagesReading" not in calls and values == [None]


@pytest.mark.parametrize(("chosen", "both"), [(None, False), (True, True), (False, False), ("open", False)])
async def test_one_model_reads_a_list_unless_a_second_one_is_switched_on(chosen, both):  # AC-84 of argus-checked-reading
    first, second = (_Models(lambda *_: [_object(_gross())]) for _ in range(2))
    row, = await _run(first, _schema(SCOPE1), verifier_llm=second, evidence_reading="checked", second_model=chosen)
    assert (row.value, row.review_reasons) == (61.3, [])
    assert (first.calls, second.calls) == ((["ObjectReading"], ["ObjectSecondReading"]) if both else ([], ["ObjectReading"]))


@pytest.mark.parametrize("wrong", [{"quote": "Gross Scope 1 emissions of the group 99.9 Mt"}, {"answers": {}}, {"unit": "apples"}])
async def test_a_row_read_once_that_fails_a_check_waits_for_a_person(wrong):  # AC-85 of argus-checked-reading
    llm = _Models(lambda *_: [_object(_gross().model_copy(update={**wrong, **({"answers": Answers()} if "answers" in wrong else {})}))])
    row, = await _run(llm, _schema(SCOPE1), evidence_reading="checked")
    assert row.review_reasons and "unverified_list_item" not in row.review_reasons


@pytest.mark.parametrize(("title", "year"), [("Acme Cement AG Sustainability Report 2025", "2025-12-31"), ("Acme Cement AG", None)])
async def test_a_guessed_report_year_is_left_out(title, year):  # AC-86 of argus-checked-reading
    undated = EMISSIONS.model_copy(update={"dated": False})
    llm = _Models(lambda *_: [_object(_gross().model_copy(update={"year": None}))])
    document = _document([_page(f"Bonds of 2016 and 2019.\n{GROSS}")]).model_copy(update={"title": title})
    row, = await _run(llm, _schema(SCOPE1, types=(undated,)), document, evidence_reading="checked")
    assert (row.period_end, row.review_reasons) == (year, [])


@pytest.mark.parametrize(("shares", "free"), [((60, 40), True), ((60, 41), True), ((94, 23), False)])
async def test_shares_of_a_portfolio_over_100_percent_wait_for_a_person(shares, free):  # AC-88 of argus-checked-reading
    spec = _spec("share", "region", "percentage", "%", distinguish={"level": ["bond", "portfolio"]})
    lines = [f"Country {name} holds {share}% of the proceeds" for name, share in zip("AB", shares, strict=True)]
    objects = [ObjectDraft(name=f"Country {name}", facts=[_fact(share, line, field_id="share", unit="%", year=None, level="portfolio")])
               for name, share, line in zip("AB", shares, lines, strict=True)]
    region = ObjectType(type_id="region", name="Region", description="One country.", search_queries=["proceeds"], dated=False)
    rows = await _run(_Models(lambda *_: objects), _schema(spec, types=(region,)), _document([_page("\n".join(lines))]), evidence_reading="checked")
    assert [not r.review_reasons for r in rows] == [free, free], [(r.review_reasons, r.verifier_notes) for r in rows]


@pytest.mark.parametrize(("rows", "totals"), [
    ((("Wind A", 20), ("Wind B", 31), ("All wind", 51), ("Solar", 40), ("Everything", 91)), {"All wind", "Everything"}),
    ((("Everything", 91), ("Wind", 51), ("Solar", 40)), {"Everything"}),
    ((("Wind", 51), ("Subtotal wind", 51), ("Solar", 0)), {"Subtotal wind"}),
    ((("Wind", 51), ("Solar", 0), ("Hydro", 51)), set()),
    ((("Total", 51),), set()),
])
async def test_a_total_beside_its_parts_waits_for_a_person_and_the_parts_do_not(rows, totals):  # AC-89 of argus-checked-reading
    spec = _spec("power", "project", "number", "MW", distinguish={"level": ["bond", "portfolio"]})
    lines = [f"{name} has {value} MW" for name, value in rows]
    objects = [ObjectDraft(name=name, facts=[_fact(value, line, field_id="power", unit="MW", year=None, level="portfolio" if name in totals else "bond")])
               for (name, value), line in zip(rows, lines, strict=True)]
    project = ObjectType(type_id="project", name="Project", description="One project.", search_queries=["MW"], dated=False)
    found = await _run(_Models(lambda *_: objects), _schema(spec, types=(project,)), _document([_page("\n".join(lines))]), evidence_reading="checked")
    assert len(found) == len(rows) and {r.object_name for r in found if r.review_reasons} == totals, [(r.object_name, r.verifier_notes) for r in found]


@pytest.mark.parametrize(("quote", "value", "unit", "values"), [
    ("Gross Scope 1 emissions of the group 99.9 Mt", 99.9, "Mt CO2e", [61.3, 99.9]),  # another line
    (None, 99.9, "Mt CO2e", [61.3]),  # the same line read twice
    ("Gross Scope 1 emissions of the group 61.3 Mt again", 61.3, "Mt CO2e", [61.3]),  # the same number on another line
])
async def test_two_lines_of_one_name_with_other_numbers_are_two_rows_for_a_person(quote, value, unit, values):  # AC-87 of argus-checked-reading
    first = _gross()
    second = first.model_copy(update={"value": value, "unit": unit, "quote": quote or first.quote})
    document = _document([_page(f"{GROSS}\n{quote or ''}")])
    rows = await _run(_Models(lambda *_: [_object(first), _object(second)]), _schema(SCOPE1), document, evidence_reading="checked")
    assert [r.value for r in rows] == values
    assert len({r.basis for r in rows}) == len(values) and {r.object_name for r in rows} == {rows[0].object_name}
    assert ["conflict" in r.review_reasons for r in rows] == [value != 61.3] * len(values)


async def test_the_second_line_of_a_name_is_not_the_row_of_the_object_named_with_a_2():  # AC-87 of argus-checked-reading
    first = _gross()
    quotes = ["Gross Scope 1 emissions of the group 99.9 Mt", "Gross Scope 1 emissions of Group 2 7.0 Mt"]
    others = [first.model_copy(update={"value": v, "quote": q}) for v, q in zip([99.9, 7.0], quotes, strict=True)]
    drafts = [_object(first, name="Group"), _object(others[0], name="Group"), _object(others[1], name="Group 2")]
    rows = await _run(_Models(lambda *_: drafts), _schema(SCOPE1), _document([_page("\n".join([GROSS, *quotes]))]), evidence_reading="checked")
    assert sorted(r.value for r in rows) == [7.0, 61.3, 99.9] and len({r.basis for r in rows}) == 3



async def test_a_total_waits_also_where_it_stands_for_something_else_than_its_parts():  # AC-89 of argus-checked-reading
    spec = _spec("power", "project", "number", "MW", distinguish={"share": ["financed", "whole_project"]})
    lines = ["Wind has 20 MW", "Solar has 31 MW", "Total 51 MW"]
    objects = [ObjectDraft(name=name, facts=[_fact(value, line, field_id="power", unit="MW", year=None, share=share)])
               for name, value, share, line in zip(("Wind", "Solar", "Total"), (20, 31, 51), ("financed", "financed", "whole_project"), lines, strict=True)]
    project = ObjectType(type_id="project", name="Project", description="One project.", search_queries=["MW"], dated=False)
    found = await _run(_Models(lambda *_: objects), _schema(spec, types=(project,)), _document([_page("\n".join(lines))]), evidence_reading="checked")
    assert [r.object_name for r in found if r.review_reasons] == ["Total"]


async def test_a_failed_second_question_is_no_silent_report():
    def answer(reading, _prompt):
        if reading == "ObjectPagesReading":
            raise RuntimeError("no answer")
        return []

    row, = await _run(_Models(answer), _schema(SCOPE1), evidence_reading="checked", second_model=False, traces=(traces := {}))
    assert (row.value, traces["fields"]["fc_scope1_t"]["not_found_reason"]) == (None, "extraction_failed")


PROCEEDS = ObjectType(type_id="use", name="Use", description="One project.", search_queries=["Total allocated proceeds"], dated=True)
PROJECT = "Halifax Retrofit, dual-fuel methanol 26 EUR 500m bond due March 2032"


async def _amount(*pages: str, unit=None, header="Total allocated\nproceeds"):
    spec = _spec("gbf_use_amount", "use", "currency_amount", name="Amount used", check_config=CheckConfig(unit_texts={"m": "million"}))
    draft = _fact(26, PROJECT, "gbf_use_amount", unit, page=1)
    llm = _Models(lambda *_: [_object(draft, name="Halifax Retrofit")])
    (row,) = [r for r in await _run(llm, _schema(spec, types=(PROCEEDS,)), _document([_page(f"{header}\n{PROJECT}"), *pages])) if r.value is not None]
    return row


async def test_an_amount_without_a_currency_takes_it_from_the_same_label_on_another_page():  # AC-57
    row = await _amount(_page("Total allocated proceeds (USDm) 3,461"), _page("Unallocated proceeds of 2025 (USDm) 973"))
    assert (row.canonical_value, row.canonical_unit, row.unit) == (26e6, "USD", "USDm")
    assert "check_failed" in _reasons(row)  # the amount is filled in, a person confirms it
    assert 'USDm stands at "Total allocated proceeds" elsewhere in the report' in row.verifier_notes


@pytest.mark.parametrize("other", [
    "Total eligible green loans (USDm) 3,461",  # another label
    "Total allocated proceeds (USDm) 3,461. Net proceeds of the bonds (EURm) 973",  # two units in one report
    "Total allocated proceeds 3,461"])
async def test_an_amount_whose_currency_stays_open_waits_for_a_person(other):  # AC-58
    row = await _amount(_page(other))
    assert row.canonical_value is None and "check_failed" in _reasons(row)


@pytest.mark.parametrize("header", [
    "Total allocated proceeds in € million", "Total allocated proceeds [EURm]", "Total allocated proceeds (thousands of euros)",
    "Total allocated proceeds (%)", "Total allocated proceeds\nAll amounts in thousands"])
async def test_a_page_with_a_unit_of_its_own_takes_none_from_another(header):  # AC-58
    assert (await _amount(_page("Total allocated proceeds (USDm) 3,461"), header=header)).canonical_value is None


async def test_a_printed_currency_wins_over_the_one_of_another_page():  # AC-59
    assert (await _amount(_page("Total allocated proceeds (USDm) 3,461"), unit="EUR m")).canonical_unit == "EUR"


def test_the_distinctions_are_asked_in_the_order_the_answer_has_them():
    """A model that writes keys in the order of the schema cannot go back to one it has passed."""
    asked = feature(_spec("x", distinguish={"effect": ["avoided"], "span": ["year", "total"], "level": ["portfolio"], "timing": ["measured"]}))
    assert "Distinctions: level: portfolio; timing: measured; effect: avoided; span: year, total" in asked
    assert list(Answers.model_fields) == list(DISTINGUISH)
