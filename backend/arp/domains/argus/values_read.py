"""Reading some values of a released schema for one company with the Argus extraction (spec theme-lab-values, slice 1)."""

from __future__ import annotations

import asyncio

from arp.config import Settings
from arp.extraction.pipeline import _extract_company
from arp.ingestion.registry import DocumentSourceRegistry
from arp.platform.llm.base import LLMClient, LLMUsage
from arp.schemas.common import CompanyRef, SourceDocument
from arp.schemas.datapoints import DataPointSchema, ExtractedField

GROUP_SIZE = 8  # fields that share one reading call


async def read_values(
    company: CompanyRef, schema: DataPointSchema, field_ids: list[str], *, documents: list[SourceDocument], registry: DocumentSourceRegistry,
    llm: LLMClient, verifier_llm: LLMClient | None, settings: Settings, field_limit: asyncio.Semaphore | None = None,
) -> tuple[list[ExtractedField], LLMUsage, float]:
    """The rows the extraction finds for `field_ids` in the given documents: one model reads, a second checks, code looks for the quote and
    the rules of the schema apply. The settings are changed in a copy. Returns the rows, the usage and the cost in US dollars."""
    wanted = set(field_ids)
    fields = [f for f in schema.fields if f.field_id in wanted]
    types = {f.object_type for f in fields}
    subset = schema.model_copy(update={"fields": fields, "object_types": [t for t in schema.object_types if t.type_id in types]})
    result = await _extract_company(
        company, subset, registry=registry, llm=llm, verifier_llm=verifier_llm, settings=settings.model_copy(update={"extraction_group_size": GROUP_SIZE, "second_model": True}),
        documents=documents, corrections=True, field_limit=field_limit)
    return result.record.fields, result.usage, result.cost_usd
