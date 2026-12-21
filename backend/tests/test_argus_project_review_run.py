"""A project's rules inside a run: its schema's checks and its review rules after routing (spec argus-projects,
slice 2: AC-32, AC-34, AC-35, AC-37, AC-40). The extractor is a stand-in that answers a fixed value per field."""

from __future__ import annotations

import pytest

from arp.config import Settings
from arp.db.fields import SchemaRegistry
from arp.db.runs import RunStore
from arp.extraction import pipeline
from arp.extraction.pipeline import create_extraction_run, execute_extraction_run
from arp.ingestion.base import DocumentSource
from arp.ingestion.registry import DocumentSourceRegistry
from arp.schemas.common import CompanyRef, DocType, SourceDocument
from arp.schemas.datapoints import (
    CheckConfig,
    DataPointSchema,
    DerivedRule,
    ExtractedField,
    FieldDataType,
    FieldDefinition,
    ValueState,
)

COMPANY = CompanyRef(company_id="c1", name="Acme Corp", ticker="ACME", fiscal_year_end="12-31")


class _Docs(DocumentSource):
    name = "fixed"

    async def fetch(self, company, doc_types=None):
        return [SourceDocument(company_id=company.company_id, doc_type=DocType.ANNUAL_REPORT_10K, title="AR", full_text="Acme Corp.")]


def _field(field_id: str, data_type=FieldDataType.NUMBER, **extra) -> FieldDefinition:
    return FieldDefinition(field_id=field_id, name=field_id, description="d", data_type=data_type, extraction_instructions="i",
                           seed_keywords=["k"], **extra)


@pytest.fixture
def answers(monkeypatch):
    """field_id -> value the stand-in extractor returns, with confidence 0.99 and grounded."""
    given: dict[str, object] = {}

    async def _stub(company_name, field, **_):
        row = ExtractedField(field_id=field.field_id, field_name=field.name, value=given[field.field_id], confidence=0.99,
                             grounded=True, value_state=ValueState.FOUND, period_end="2025-12-31")
        return [row], False, []

    monkeypatch.setattr(pipeline, "extract_one_field", _stub)
    return given


async def _run(pg, tmp_path, schema: DataPointSchema, params: dict | None = None) -> list[dict]:
    settings = Settings(anthropic_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache", postgres_dsn=pg)
    run_store = RunStore(pg, settings.runs_dir)
    registry = SchemaRegistry()
    saved = registry.save(schema)
    registry.release(saved.schema_id, saved.version)
    for f in saved.fields:
        registry.record_first_audit(f.field_id, f.version, "auditor")
    run_id = create_extraction_run(schema, [COMPANY], settings, run_store, extra_params=params)
    await execute_extraction_run(run_id, schema, [COMPANY], llm=None, registry=DocumentSourceRegistry([_Docs()]),
                                 settings=settings, run_store=run_store)
    (row,) = run_store.read_results(run_id)
    return {f["field_id"]: f for f in row["fields"]}


def _schema(prefix: str = "esg", max_value: float = 100) -> DataPointSchema:
    """A project's schema copy; field ids are global, so each schema in a test gets its own prefix."""
    return DataPointSchema(schema_id=f"{prefix}__s", name="s", fields=[
        _field(f"{prefix}__f1", check_config=CheckConfig(min_value=0, max_value=max_value)), _field(f"{prefix}__f2"),
        _field(f"{prefix}__b1", FieldDataType.BOOLEAN), _field(f"{prefix}__b2", FieldDataType.BOOLEAN),
        _field(f"{prefix}__d", FieldDataType.BOOLEAN, derived_rule=DerivedRule(all_of=[f"{prefix}__b1", f"{prefix}__b2"]))])


def _answers(answers: dict, prefix: str = "esg", f1: float = 5) -> None:
    answers.update({f"{prefix}__f1": f1, f"{prefix}__f2": 1, f"{prefix}__b1": True, f"{prefix}__b2": True})


def _route(f: dict) -> tuple[str, tuple[str, ...]]:
    return f["route"], tuple(f["route_reasons"])


async def test_a_lower_max_in_the_projects_schema_sends_the_value_to_review(pg, tmp_path, answers):  # AC-32
    for prefix in ("src", "esg"):
        _answers(answers, prefix, f1=90)
    assert _route((await _run(pg, tmp_path, _schema("src", max_value=100)))["src__f1"]) == ("auto_accept", ())
    route, reasons = _route((await _run(pg, tmp_path, _schema("esg", max_value=80)))["esg__f1"])
    assert route == "review" and "check:plausibility.range" in reasons


async def test_sample_100_sends_found_values_to_review_and_sample_0_changes_nothing(pg, tmp_path, answers):  # AC-34, AC-35
    for prefix in ("a", "b"):
        _answers(answers, prefix)
    sampled = await _run(pg, tmp_path, _schema("a"), {"project_review": {"sample_pct": 100, "always_review_fields": []}})
    assert {_route(f) for f in sampled.values()} == {("review", ("project_sample",))}
    plain = await _run(pg, tmp_path, _schema("b"), {"project_review": {"sample_pct": 0, "always_review_fields": []}})
    assert {_route(f) for f in plain.values()} == {("auto_accept", ())}


async def test_always_review_field_is_reviewed_and_the_derived_field_stays_accepted(pg, tmp_path, answers):  # AC-37
    _answers(answers)
    rows = await _run(pg, tmp_path, _schema(), {"project_review": {"sample_pct": 0, "always_review_fields": ["esg__b1"]}})
    assert _route(rows["esg__b1"]) == ("review", ("project_always_review",))
    assert {_route(rows[i]) for i in ("esg__f1", "esg__f2", "esg__b2", "esg__d")} == {("auto_accept", ())}


async def test_a_run_without_project_review_params_routes_as_before(pg, tmp_path, answers):  # AC-41
    _answers(answers)
    assert {_route(f) for f in (await _run(pg, tmp_path, _schema())).values()} == {("auto_accept", ())}
