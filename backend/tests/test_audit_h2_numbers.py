"""Audit H2, slice 1 (spec audit-h2-numbers): Argus values, units and exports. AC-5..AC-17."""

from __future__ import annotations

import csv
import io
from datetime import date

import pytest
from fastapi.testclient import TestClient

from arp.api.deps import settings_dep
from arp.api.main import app
from arp.config import Settings
from arp.db.company_list import Point, metrics_of
from arp.extraction import run_outputs
from arp.extraction.adjudicator import _SYSTEM_PROMPT, AdjudicatorOutput
from arp.extraction.aggregator import build_extracted_fields
from arp.extraction.extractor_agent import ExtractionDraft, PeriodValue
from arp.extraction.steps import StepSettings
from arp.extraction.verifier_agent import DisagreementType, VerifierOutput
from arp.normalise.value import typed_value
from arp.schemas.common import Citation, CompanyRef, DocType, SourceDocument
from arp.schemas.datapoints import FieldDataType, FieldDefinition
from arp.schemas.review import ReasonCode, results_field_key
from tests.test_argus_ledger import _field, _run  # the ledger tests' helpers

TEXT = "Acme Corp annual report 2024. Total revenues were $1,234.5 million in fiscal 2024."
DOC = SourceDocument(company_id="c1", doc_type=DocType.ANNUAL_REPORT_10K, title="AR 2024", full_text=TEXT)


@pytest.fixture
def ledger_env(tmp_path, pg):
    settings = Settings(anthropic_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache")
    app.dependency_overrides[settings_dep] = lambda: settings
    from arp.storage.run_store import RunStore

    yield TestClient(app), RunStore(pg, tmp_path / "runs")
    app.dependency_overrides.pop(settings_dep, None)


def _cite(quote: str) -> list[Citation]:
    return [Citation(doc_id=DOC.doc_id, doc_type=DOC.doc_type, quote=quote)]


def test_adjudicated_value_is_scaled_once():  # AC-5
    field = FieldDefinition(name="revenue_usd", description="Total revenue.", data_type=FieldDataType.CURRENCY_AMOUNT,
                            unit="USD", extraction_instructions="Total revenue.", seed_keywords=["revenues"])
    draft = ExtractionDraft(values=[PeriodValue(value=383.285, raw_value_text="383.285", unit_text="USD million",
                                                period_text="fiscal 2024", citations=_cite("Acme Corp annual report 2024"))],
                            confidence=0.9)
    verifier = VerifierOutput(agrees=False, corrected_value=383285.0, confidence=0.8, notes="x",
                              disagreement_type=DisagreementType.VALUE)
    adjudicated = AdjudicatorOutput(settled=True, value=1234.5, raw_value_text="$1,234.5 million", unit_text="USD million",
                                    citations=_cite("Total revenues were $1,234.5 million"), notes="the table states millions")
    (f,) = build_extracted_fields(field, draft, verifier, {DOC.doc_id: DOC}, 0.92, 0.5, adjudicator=adjudicated)
    assert (f.method, f.canonical_value, f.canonical_unit) == ("adjudicated", 1234500000.0, "USD")


def test_adjudicated_value_far_from_the_extractors_goes_to_review():  # AC-5b
    field = FieldDefinition(name="revenue_usd", description="Total revenue.", data_type=FieldDataType.CURRENCY_AMOUNT,
                            unit="USD", extraction_instructions="Total revenue.", seed_keywords=["revenues"])
    draft = ExtractionDraft(values=[PeriodValue(value=1234.5, raw_value_text="$1,234.5 million", unit_text="USD million",
                                                period_text="fiscal 2024", citations=_cite("Acme Corp annual report 2024"))],
                            confidence=0.9)
    verifier = VerifierOutput(agrees=False, corrected_value=1300.0, confidence=0.8, notes="x",
                              disagreement_type=DisagreementType.VALUE)
    already_scaled = AdjudicatorOutput(settled=True, value=1234500000.0, raw_value_text="$1,234.5 million",
                                       unit_text="USD million", citations=_cite("Total revenues were $1,234.5 million"), notes="x")
    (f,) = build_extracted_fields(field, draft, verifier, {DOC.doc_id: DOC}, 0.92, 0.5, adjudicator=already_scaled)
    assert ReasonCode.CHECK_FAILED in f.review_reasons and f.route != "auto_accept"


def test_adjudicator_prompt_asks_for_the_number_as_printed():  # AC-6
    assert "as printed" in _SYSTEM_PROMPT and "in the field's unit" not in _SYSTEM_PROMPT


def _typed(unit_text: str, unit: str = "tCO2e", value: float = 12500):
    field = FieldDefinition(name="Scope 1", description="f", data_type=FieldDataType.NUMBER, unit=unit, extraction_instructions="f")
    return typed_value(field, PeriodValue(value=value, raw_value_text=f"{value:,}", unit_text=unit_text, period_text="FY2025"),
                       fiscal_year_end="12-31", decimal="point")


@pytest.mark.parametrize("unit_text", ["MTCO2e", "mtCO2e", "MT", "mt"])
def test_megatonne_spelled_in_the_wrong_case_goes_to_review(unit_text):  # AC-7
    tv = _typed(unit_text)
    assert tv.canonical_value is None and tv.reasons == [ReasonCode.CHECK_FAILED]
    assert any("ambiguous unit" in n and unit_text in n for n in tv.notes)


def test_megatonnes_stay_megatonnes():  # AC-8, AC-8b, AC-9
    assert _typed("MtCO2e").canonical_value == 12500000000.0
    assert _typed("Mt", unit="t", value=12).canonical_value == 12000000.0
    assert _typed("metric tons CO2e").canonical_value == 12500.0


def _record(decision: dict | None, route: str = "review"):
    rec = {"company_id": "c1", "name": "Acme", "issuer_key": "lei:X", "needs_review": True, "fields": [
        {"field_id": "scope1", "field_name": "Scope 1", "value": 12.0, "unit": "thousand tCO2e", "canonical_value": 12000.0,
         "canonical_unit": "tCO2e", "period_end": "2024-12-31", "route": route, "confidence": 0.9, "grounded": True}]}
    key = results_field_key(rec, rec["fields"][0])

    class Store:
        def read_results(self, run_id): return [rec]
        def read_review_queue(self, run_id): return [{"item_key": key}]
        def read_decisions(self, run_id): return [{"item_key": key}]

    return Store(), {key: decision} if decision else {}


def _csv_row(store, monkeypatch, decided) -> dict:
    monkeypatch.setattr(run_outputs, "effective_decisions", lambda s, r: decided)
    return next(csv.DictReader(io.StringIO(run_outputs.extraction_csv(store, "r1"))))


def test_export_shows_a_correction_with_its_unit_and_period(monkeypatch):  # AC-10, AC-11
    store, decided = _record({"decision": "correct", "corrected_value": {"value": 12500, "unit": "tCO2e", "period_end": "2023-12-31"}})
    row = _csv_row(store, monkeypatch, decided)
    assert (row["value"], row["unit"], row["period_end"], row["canonical_value"]) == ("12500", "tCO2e", "2023-12-31", "")
    from openpyxl import load_workbook

    sheet = load_workbook(io.BytesIO(run_outputs.extraction_xlsx(store, "r1")))["Values"]
    assert [c.value for c in sheet[2]][2:5] == ["2023-12-31", 12500, "tCO2e"]


def test_export_of_an_approved_value_is_unchanged(monkeypatch):  # AC-12
    store, decided = _record({"decision": "approve"})
    row = _csv_row(store, monkeypatch, decided)
    assert (row["value"], row["unit"], row["canonical_value"], row["canonical_unit"], row["period_end"]) == (
        "12.0", "thousand tCO2e", "12000.0", "tCO2e", "2024-12-31")


def test_ledger_keeps_the_latest_period_of_a_year_in_one_run(ledger_env):  # AC-13
    client, store = ledger_env
    half = _field(480.0, 2024) | {"period_end": "2024-06-30"}
    _run(store, "r", "2026-11-01T00:00:00+00:00", [_field(1000.0, 2024), half])
    [row] = client.get("/api/argus/ledger/rwe").json()["rows"]
    assert row["values"] == {"2024": 1000.0}


def test_ledger_skips_list_items(ledger_env):  # AC-14
    client, store = ledger_env
    _run(store, "r", "2026-11-01T00:00:00+00:00", [_field(50.0, 2024), _field(5.0, 2024) | {"basis": "region:UK"}])
    [row] = client.get("/api/argus/ledger/rwe").json()["rows"]
    assert row["values"] == {"2024": 50.0}


def _pt(metric: str, year: int, value: float, unit: str = "USD million") -> Point:
    return Point(f"prov:strata_x:{metric}", date(year, 12, 31), "", value, unit)


def test_capex_share_needs_the_same_year_and_unit():  # AC-15, AC-16, AC-16b
    other_year = metrics_of([_pt("revenue", 2024, 1000), _pt("capex", 2023, 100), _pt("rnd", 2023, 50)], None)
    assert (other_year.capex_pct, other_year.rnd_pct) == (None, None)
    same_year = metrics_of([_pt("revenue", 2024, 1000), _pt("capex", 2024, 100), _pt("rnd", 2024, 50)], None)
    assert (same_year.capex_pct, same_year.rnd_pct) == (10.0, 5.0)
    other_unit = metrics_of([_pt("revenue", 2024, 1000), _pt("capex", 2024, 100, "EUR million")], None)
    assert other_unit.capex_pct is None


async def test_retry_of_a_company_in_a_cost_stopped_run_keeps_its_failure(pg, tmp_path, monkeypatch):  # AC-17
    from arp.db.runs import RunStore
    from arp.job_runtime.batch_runner import run_company_batch
    from arp.job_runtime.job_manager import JobManager
    from arp.orchestration import resume
    from arp.runtime import job_kinds

    store = RunStore(pg, tmp_path / "runs")
    jm = JobManager(store)
    companies = [CompanyRef(company_id="c1", name="A"), CompanyRef(company_id="c2", name="B")]
    run_id = jm.create_run("extraction", {"cost_limit_usd": 1.0}, 2, companies=companies).run_id
    store.put_input(run_id, "step_settings", StepSettings.effective(Settings()).model_dump(mode="json"))
    store.append_result(run_id, {"_key": "c1", "company_id": "c1", "name": "A", "fields": []})
    store.append_error(run_id, {"key": "c2", "error": "timeout"})
    jm.record_progress(run_id, completed_delta=1, failed_delta=1, cost_delta_usd=1.5)  # spend is over the limit
    jm.stop_for_cost(run_id)
    jm.finish_run(run_id)

    async def worker(company):
        raise AssertionError("the run is over its limit: no company starts")

    async def fake_execute(rid, manifest, comps, *a, **k):  # what a resume does, minus the model clients
        await run_company_batch(rid, comps, run_store=store, worker=worker, result_to_json=lambda r: r, concurrency=1)
        return rid

    monkeypatch.setattr(resume, "_execute", fake_execute)
    monkeypatch.setattr(resume, "_run_clients", lambda s, m, rs, a, b: (s, None, None))
    monkeypatch.setattr(job_kinds, "_run_store", lambda s: store)
    errors = [r for r in store.read_errors(run_id) if r["key"] == "c2"]
    await job_kinds._run_job({"mode": "resume", "settings": {}, "review_after": False, "_run_id": run_id, "_attempt": 1,
                              "company_ids": ["c2"], "restore_errors": errors})
    assert [r["key"] for r in store.read_errors(run_id)] == ["c2"]
    from arp.api.routers import extraction

    assert [c["status"] for c in extraction.get_run_companies(run_id, store)["companies"] if c["company_id"] == "c2"] == ["failed"]
