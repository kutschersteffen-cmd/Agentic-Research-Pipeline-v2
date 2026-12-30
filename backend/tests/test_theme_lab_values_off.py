"""Spec theme-lab-draft-schema, AC-26: a value that is switched off is not asked for. No model call; the company does not fail."""

from __future__ import annotations

import pytest

from arp.config import Settings
from arp.ingestion.registry import DocumentSourceRegistry
from arp.research.rd_exposure import resolver as rd
from arp.research.revenue_exposure import resolver as revenue
from arp.research.taxonomy_schema import field_id_for
from arp.schemas.common import CompanyRef, DocType, SourceDocument
from arp.schemas.thematic import ActivityDefinition
from tests.taxonomy_schema_helpers import released_schema

ACTIVITY = ActivityDefinition(activity_id="act_x", name="Electrolysers", in_scope_description="Makes electrolysers.", out_of_scope_description="", seed_keywords=["electrolyser"])
DOCS = [SourceDocument(company_id="c1", doc_type=DocType.ANNUAL_REPORT_10K, title="10-K", full_text="Revenue from electrolysers was 22% of sales; R&D was 5% of revenue.")]
COMPANY = CompanyRef(company_id="c1", name="Acme")


def without_revenue_and_rd():
    schema = released_schema(ACTIVITY)
    off = {field_id_for(schema, ACTIVITY.activity_id, "revenue"), field_id_for(schema, ACTIVITY.activity_id, "rd")}
    assert off <= {f.field_id for f in schema.fields}
    return schema.model_copy(update={"fields": [f for f in schema.fields if f.field_id not in off]}), off


@pytest.fixture
def asked(monkeypatch):
    """The field ids a resolver asks the model for."""
    calls: list[list[str]] = []

    async def record(company, schema, field_ids, **kw):
        calls.append(list(field_ids))
        raise AssertionError("a field of the schema was asked for")  # the tests below ask for none, or fail on the ids

    monkeypatch.setattr(revenue, "extract_schema_fields", record)
    monkeypatch.setattr(rd, "extract_schema_fields", record)
    return calls


async def test_the_rd_tier_does_not_ask_for_a_value_that_is_off(asked, fake_llm, tmp_path):  # AC-26
    schema, _ = without_revenue_and_rd()
    result, usage = await rd.resolve_rd_intensity(COMPANY, ACTIVITY, schema=schema, documents=DOCS, registry=DocumentSourceRegistry([]), llm=fake_llm({}), settings=Settings(anthropic_api_key="x", runs_dir=tmp_path))
    assert (result.source, usage.input_tokens, asked) == ("unresolved", 0, [])


async def test_the_revenue_tier_does_not_ask_for_a_value_that_is_off(asked, fake_llm, tmp_path):  # AC-26
    schema, off = without_revenue_and_rd()
    ctx = revenue.RevenueResolverContext(catalogue_by_company={}, mappings=[], registry=DocumentSourceRegistry([]), settings=Settings(anthropic_api_key="x", runs_dir=tmp_path), schema=schema)
    with pytest.raises(AssertionError):  # capex and opex are still in the schema, so they are asked for
        await revenue.resolve_company_activity_exposure(COMPANY, ACTIVITY, set(), documents=DOCS, ctx=ctx, llm=fake_llm({}))
    assert len(asked) == 1 and not off & set(asked[0]) and len(asked[0]) == 2
    asked.clear()
    only = schema.model_copy(update={"fields": [f for f in schema.fields if f.field_id not in {field_id_for(schema, ACTIVITY.activity_id, m) for m in ("capex", "opex")}]})
    ctx = revenue.RevenueResolverContext(catalogue_by_company={}, mappings=[], registry=DocumentSourceRegistry([]), settings=ctx.settings, schema=only)
    result, usage = await revenue.resolve_company_activity_exposure(COMPANY, ACTIVITY, set(), documents=DOCS, ctx=ctx, llm=fake_llm({}))
    assert (result.revenue.source, usage.input_tokens, asked) == ("unresolved", 0, [])
