"""Model per role: a run can name an adjudicator, vision, gate and summary model; the manifest keeps them for a resume."""

import asyncio

from fastapi.testclient import TestClient

from arp.api.deps import settings_dep
from arp.api.main import app
from arp.config import Settings
from arp.extraction.adjudicator import AdjudicatorOutput
from arp.extraction.extractor_agent import ExtractionDraft, PeriodValue
from arp.extraction.field_graph import extract_one_field
from arp.extraction.model_roles import effective_models
from arp.extraction.pipeline import create_extraction_run, input_settings
from arp.extraction.steps import StepSettings
from arp.extraction.verifier_agent import DisagreementType, VerifierOutput
from arp.schemas.common import Citation, CompanyRef, DocType, RunManifest, SourceDocument
from arp.schemas.datapoints import DataPointSchema, FieldDataType, FieldDefinition

_DOC = SourceDocument(company_id="c1", doc_type=DocType.ANNUAL_REPORT_10K, title="Report",
                      full_text="Acme Corp annual report 2024. Total revenues were $383,285 million in fiscal 2024.")
_FIELD = FieldDefinition(name="revenue", description="Total revenue.", data_type=FieldDataType.CURRENCY_AMOUNT, unit="USD millions",
                         extraction_instructions="Total revenue.", seed_keywords=["revenues"])
_DRAFT = ExtractionDraft(values=[PeriodValue(value=383285.0, raw_value_text="383,285", unit_text="USD million", period_text="fiscal 2024",
                                             citations=[Citation(doc_id=_DOC.doc_id, doc_type=_DOC.doc_type, quote="Total revenues were $383,285 million")])],
                         confidence=0.9)
_DISAGREES = VerifierOutput(agrees=False, corrected_value=1.0, confidence=0.8, notes="n", disagreement_type=DisagreementType.VALUE)
_UNSETTLED = AdjudicatorOutput(settled=False, value=None, citations=[], notes="cannot tell")


async def _run(fake_llm, **clients):
    extractor, verifier = fake_llm({"ExtractionDraft": [_DRAFT]}), fake_llm({"VerifierOutput": [_DISAGREES], "AdjudicatorOutput": [_UNSETTLED]})
    adjudicator = fake_llm({"AdjudicatorOutput": [_UNSETTLED]})
    await extract_one_field(
        "Acme Corp", _FIELD, documents=[_DOC], documents_by_id={_DOC.doc_id: _DOC}, llm=extractor, verifier_llm=verifier,
        fuzzy_threshold=0.92, confidence_review_threshold=0.5, **({"adjudicator_llm": adjudicator} if clients else {}),
    )
    return verifier, adjudicator


def test_adjudicator_runs_on_its_own_client(fake_llm):
    verifier, adjudicator = asyncio.run(_run(fake_llm, adjudicator=True))
    assert verifier.calls == ["VerifierOutput"] and adjudicator.calls == ["AdjudicatorOutput"]


def test_adjudicator_runs_on_the_verifier_client_unless_named(fake_llm):
    verifier, adjudicator = asyncio.run(_run(fake_llm))
    assert verifier.calls == ["VerifierOutput", "AdjudicatorOutput"] and adjudicator.calls == []


def test_step_settings_apply_the_four_new_roles():
    s = StepSettings(adjudicator_model="a", vision_model="v", evidence_gate_model="g", tree_summary_model="s").apply(Settings())
    assert (s.adjudicator_model, s.vision_model, s.evidence_gate_model, s.tree_summary_model) == ("a", "v", "g", "s")


def test_unnamed_adjudicator_and_vision_follow_the_verifier():
    s = Settings(llm_verifier_model="ver")
    assert effective_models(s) == {"extractor": s.llm_model, "verifier": "ver", "adjudicator": "ver", "vision": "ver",
                                   "gate": s.evidence_gate_model, "summary": s.tree_summary_model}
    assert effective_models(s.model_copy(update={"adjudicator_model": "opus"}))["adjudicator"] == "opus"


def test_input_hash_changes_only_when_a_role_model_is_named():
    base = Settings()
    assert input_settings(base) == input_settings(base.model_copy(update={"vision_model": "v"}))  # vision check is off
    assert input_settings(base) != input_settings(base.model_copy(update={"adjudicator_model": "opus"}))
    assert input_settings(base) == input_settings(base.model_copy(update={"adjudicator_model": base.llm_verifier_model}))  # as a resume restates it


def test_manifest_models_put_a_resume_on_the_same_models():
    m = RunManifest(run_id="r", run_type="extraction", model="a", verifier_model="b",
                    params={"models": {"extractor": "a", "adjudicator": "opus", "vision": ""}})
    assert m.model_settings() == {"llm_model": "a", "llm_verifier_model": "b", "adjudicator_model": "opus"}
    assert RunManifest(run_id="r", run_type="extraction").model_settings() == {}  # a manifest from before the roles


def test_a_new_run_records_the_model_of_every_role(run_store, pg):
    schema = DataPointSchema.model_validate({"schema_id": "s", "name": "s", "fields": []})
    settings = Settings(postgres_dsn=pg, adjudicator_model="claude-opus-5-5")
    run_id = create_extraction_run(schema, [CompanyRef(company_id="c1", name="Acme")], settings, run_store, trial=True)
    models = run_store.load_manifest(run_id).models
    assert set(models) == {"extractor", "verifier", "adjudicator", "vision", "gate", "summary"}
    assert models["adjudicator"] == "claude-opus-5-5" and models["vision"] == settings.llm_verifier_model


def test_model_roles_endpoint():
    app.dependency_overrides[settings_dep] = lambda: Settings()
    try:
        roles = TestClient(app).get("/api/argus/model-roles").json()
    finally:
        app.dependency_overrides.pop(settings_dep, None)
    assert [r["role"] for r in roles] == ["extractor", "verifier", "adjudicator", "vision", "gate", "summary"]
    assert {r["role"]: r["independent_of"] for r in roles}["verifier"] == ["extractor"]
    assert {"role", "stage", "setting", "default", "inputs", "independent_of", "note"} == set(roles[0])
