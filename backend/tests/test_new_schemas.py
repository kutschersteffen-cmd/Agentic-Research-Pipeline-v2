"""schema-per-extraction slices 3 and 5: the schemas that were only lists in code, and that their field sets stay equal to those lists."""

import asyncio
import json
from pathlib import Path
from typing import get_args

import pytest
from pydantic import ValidationError

from arp.domains.argus.involvement import reading
from arp.domains.argus.involvement import schema as involvement_schema
from arp.domains.argus.involvement.rules import standard_rules
from arp.domains.stewardiq import vote_analysis
from arp.domains.stewardiq.vote_dossier_schema import ANSWERS, build_ballot_schema
from arp.domains.transition.barrier.register_mirror import mirror_from_data_dir
from arp.platform.llm.base import LLMUsage
from arp.research.company_links import LINK_TYPES
from arp.research.reading_schemas import build_company_link_schema, build_company_reading_schema
from arp.schemas.schema_template import open_entries

QUESTIONS = json.loads((Path(__file__).parents[1] / "arp" / "stewardship" / "data" / "vote_dossier_questions.json").read_text(encoding="utf-8"))


def test_every_new_schema_has_no_open_template_entry():  # AC-19
    for build in (involvement_schema.build_involvement_schema, build_company_reading_schema, build_company_link_schema, build_ballot_schema):
        schema = build()
        assert [f.field_id for f in schema.fields if open_entries(f)] == [], schema.schema_id
        assert schema.description.endswith("Template keys drafted by ARP, not yet checked by a person.")  # AC-27


def test_the_rule_book_mirror_has_no_open_template_entry():  # AC-19: the fifth of B
    schema = mirror_from_data_dir(None)
    assert len(schema.fields) == 96 and [f.field_id for f in schema.fields if open_entries(f)] == []
    assert schema.description.startswith("Read-only mirror of rule_book.json v")  # AC-27: not the drafted-by-ARP line


def test_the_involvement_schema_has_a_choice_and_a_share_for_each_activity():  # AC-20
    schema = involvement_schema.build_involvement_schema()
    ids = [a.id for a in standard_rules().activities]
    assert len(schema.fields) == 47 and [f.field_id for f in schema.fields[:-3]] == [x for i in ids for x in (f"inv_{i}", f"inv_{i}_share_pct")]
    assert [f.field_id for f in schema.fields[-3:]] == ["inv_passage_sort", "inv_segment_text", "inv_other_amount"]
    for a in standard_rules().activities:
        field = next(f for f in schema.fields if f.field_id == f"inv_{a.id}")
        assert field.seed_keywords == a.search_words and field.allowed_values == ["stated", "denied", "possible", "unlikely"]


def test_an_activity_added_to_the_rules_has_its_two_fields(monkeypatch):  # AC-21
    rules = standard_rules()
    extra = rules.activities[0].model_copy(update={"id": "zz_test", "name": "Test activity"})
    monkeypatch.setattr(involvement_schema, "standard_rules", lambda: rules.model_copy(update={"activities": [*rules.activities, extra]}))
    ids = [f.field_id for f in involvement_schema.build_involvement_schema().fields]
    assert len(ids) == 49 and {"inv_zz_test", "inv_zz_test_share_pct"} <= set(ids)


def test_the_ballot_schema_has_one_field_per_question():  # AC-22
    schema = build_ballot_schema()
    questions = [q for kind in QUESTIONS.values() for q in kind]
    assert [f.field_id for f in schema.fields] == [q["id"] for q in questions]
    assert len(schema.fields) == 40 and all(f.description == q["question"] and len(f.seed_keywords) >= 3 for f, q in zip(schema.fields, questions, strict=True))
    for f, q in zip(schema.fields, questions, strict=True):  # the words of the id, the name of the kind and "proxy statement"
        assert set(q["id"].split("_")) <= set(f.seed_keywords) and "proxy statement" in f.seed_keywords


def test_the_choices_of_the_readers_without_a_number_equal_the_schema():  # AC-23, AC-24, AC-50
    link = build_company_link_schema().fields[0]
    assert (link.field_id, tuple(link.allowed_values)) == ("cl_link_type", LINK_TYPES)
    assert list(ANSWERS) == vote_analysis.Answer.model_json_schema()["properties"]["value"]["enum"]
    fields = {f.field_id: f for f in involvement_schema.build_involvement_schema().fields}
    assert fields["inv_passage_sort"].allowed_values == list(get_args(reading.SortLine.model_fields["sort"].annotation))
    assert fields["inv_oil"].allowed_values == list(get_args(reading.FitLine.model_fields["answer"].annotation))


def test_the_company_reading_schema_has_thirteen_fields_in_groups():  # AC-25
    schema = build_company_reading_schema()
    assert [f.field_id for f in schema.fields] == [
        "cr_share_low_pct", "cr_share_high_pct", "cr_fossil_power_pct", "cr_business_name", "cr_business_revenue", "cr_business_match", "cr_calculation",
        "cr_risk_title", "cr_risk", "cr_risk_management", "cr_opportunity_title", "cr_opportunity", "cr_opportunity_management"]
    assert all(f.group for f in schema.fields)
    low = next(f for f in schema.fields if f.field_id == "cr_share_low_pct")
    assert (low.whose, low.value_kind, low.check_config.min_value, low.check_config.max_value, low.check_config.le_of) == ("part", "actual", 0.0, 100.0, ["cr_share_high_pct"])
    assert low.measured_against == "total revenue"
    assert next(f for f in schema.fields if f.field_id == "cr_business_match").allowed_values == ["fully", "partly", "no"]


def test_a_ballot_question_is_asked_with_the_text_of_its_field():  # AC-47
    schema = build_ballot_schema()
    schema.fields[0].does_not_count = "ZZ-TEST-TEXT"
    sent = []

    class Llm:
        async def complete_structured(self, *, system, prompt, output_model, **_):
            sent.append(prompt)
            return output_model(value="not_found", text="", document_id=None, quote=None), LLMUsage()

    from arp.domains.argus.public import question_lines

    docs = [{"document_id": "d", "title": "t", "text": "x"}]
    asyncio.run(vote_analysis.answer_question(Llm(), "Q?", "item", docs, question_lines(schema, [schema.fields[0].field_id])))
    assert "ZZ-TEST-TEXT" in sent[0]


# --- slice 5: transition research and the news readers ------------------------------------------------------------------


def test_the_research_schema_has_the_fields_of_the_three_agents():  # AC-37
    from arp.domains.transition import research
    from arp.domains.transition.research_schema import build_transition_research_schema

    schema = build_transition_research_schema()
    assert [f.field_id for f in schema.fields] == [f"tr_{kind}_{key}" for kind, keys in research.FIELDS.items() for key in keys]
    fields = {f.field_id: f for f in schema.fields}
    assert fields["tr_barrier_rating"].allowed_values == ["H", "M", "L"]
    assert fields["tr_benchmark_low_carbon_capex_pct"].value_kind == "target"
    for kind, types in research._TYPES.items():
        for key, adapter in types.items():
            if choices := fields[f"tr_{kind}_{key}"].allowed_values:
                assert all(adapter.validate_python(c) == c for c in choices)  # the reader keeps exactly these values
                with pytest.raises(ValidationError):
                    adapter.validate_python("zz-not-a-choice")


def test_the_news_schemas_have_the_fields_of_their_readers():  # AC-38, AC-39, AC-50
    from arp.emerging_themes.extraction import _TagDraft
    from arp.portfolio.news.classifier import _ClassificationOutput
    from arp.schemas.news_schemas import build_controversy_schema, build_relevance_schema, build_topic_tags_schema

    tags = {f.field_id: f for f in build_topic_tags_schema().fields}
    assert list(tags) == ["nt_label", "nt_claim", "nt_entity_names", "nt_action_type", "nt_materiality", "nt_contradiction"]
    for field_id, key in (("nt_action_type", "action_type"), ("nt_materiality", "materiality_category"), ("nt_contradiction", "contradiction_type")):
        assert tags[field_id].allowed_values == [m.value for m in _TagDraft.model_fields[key].annotation]
    controversy = {f.field_id: f for f in build_controversy_schema().fields}
    assert list(controversy) == ["nc_relevant", "nc_category", "nc_severity", "nc_rationale"]
    for field_id, key in (("nc_category", "category"), ("nc_severity", "severity")):
        assert controversy[field_id].allowed_values == list(get_args(_ClassificationOutput.model_fields[key].annotation))
    assert [f.field_id for f in build_relevance_schema().fields] == ["nr_relevant", "nr_rationale"]


def test_each_news_reader_sends_the_text_of_its_schema():  # AC-47
    from arp.discovery.site_finder import SearchResult
    from arp.emerging_themes.extraction import tag_mention
    from arp.portfolio.news.classifier import classify_article
    from arp.research.rd_exposure.news_scoring import score_news_mentions
    from arp.schemas.emerging_themes import RawMention
    from arp.schemas.news_schemas import build_controversy_schema, build_relevance_schema, build_topic_tags_schema
    from arp.schemas.portfolio import NewsItem
    from arp.schemas.thematic import ActivityDefinition
    from tests.test_schema_readers import Scripted

    def marked(schema):
        schema.fields[0].does_not_count = "ZZ-TEST-TEXT"
        return schema

    mention = RawMention(source_type="gdelt", title="T", text="Body text.", url="u")
    llm = Scripted({"_TagDraftList": [{"tags": []}], "_ClassificationOutput": [{"relevant": False}], "_AssessmentList": [{"assessments": []}]})
    asyncio.run(tag_mention(mention, llm, marked(build_topic_tags_schema())))
    asyncio.run(classify_article(NewsItem(company_id="c", headline="H", excerpt="E", published_at="2025-01-01"), llm, marked(build_controversy_schema())))
    activity = ActivityDefinition(name="A", in_scope_description="a", out_of_scope_description="b")
    asyncio.run(score_news_mentions("X", activity, [SearchResult(url="u", title="T", snippet="S")], llm, marked(build_relevance_schema())))
    assert len(llm.sent) == 3 and all("ZZ-TEST-TEXT" in system for _, system, _ in llm.sent)


def test_the_seeded_capex_schema_has_no_open_template_entry_and_a_new_version():
    from arp.db.semantic_seed import CAPEX_FIELDS, build_capex_schema

    schema = build_capex_schema()
    assert [f.field_id for f in schema.fields] == [f[0] for f in CAPEX_FIELDS]
    assert [f.field_id for f in schema.fields if open_entries(f)] == []
    assert {f.version for f in schema.fields} == {2}  # the migration seeded v1, and a released field may not change under its number


class _BenchmarkLLM:
    """A stand-in model that answers the benchmark question with one number and the quote that carries it."""

    def __init__(self, *answers: float):
        self.answers, self.prompts = list(answers), []

    async def complete_structured(self, *, system, prompt, output_model):
        from arp.domains.transition.research import TransitionResearchDraft

        self.prompts.append(prompt)
        return TransitionResearchDraft(values={"low_carbon_capex_pct": self.answers.pop(0)}, quotes={"low_carbon_capex_pct": "capex share 120"}), None


def _draft_benchmark(llm, schema):
    from arp.domains.transition.research import draft

    target = {"sector": "steel"}
    return asyncio.run(draft("benchmark", target, [("S1", "The capex share 120 of the sector.")], schema=schema, llm=llm, fuzzy_threshold=0.8))


def test_a_research_value_over_its_limit_is_asked_again_and_then_left_out():  # AC-53
    from arp.domains.transition.research_schema import build_transition_research_schema

    llm = _BenchmarkLLM(120, 120)
    result = _draft_benchmark(llm, build_transition_research_schema())
    assert len(llm.prompts) == 2 and "Your last answer broke these rules" in llm.prompts[1]
    assert result["value"] == {} and result["ungrounded"] == ["low_carbon_capex_pct"]
    assert [(x["field_id"], x["rule"], x["level"]) for x in result["findings"]] == [("tr_benchmark_low_carbon_capex_pct", "range", 1)]


def test_a_research_value_within_a_wider_limit_is_asked_once():  # AC-55
    from arp.domains.transition.research_schema import build_transition_research_schema

    schema = build_transition_research_schema()
    for f in schema.fields:
        if f.field_id == "tr_benchmark_low_carbon_capex_pct":
            f.check_config.max_value = 200.0
    llm = _BenchmarkLLM(120)
    result = _draft_benchmark(llm, schema)
    assert len(llm.prompts) == 1 and result["findings"] == [] and result["value"] == {"low_carbon_capex_pct": 120}
