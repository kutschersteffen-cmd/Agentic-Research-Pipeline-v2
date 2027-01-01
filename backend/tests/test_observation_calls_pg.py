"""Evidence chain, slice 1 (spec evidence-chain-pilot): the ids of the model calls travel with a value into `observation_calls`."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, select, update

from arp.config import Settings
from arp.db import trace_store
from arp.db.models import FieldObservation, ObservationCall
from arp.db.runs import RunStore
from arp.db.session import transaction
from arp.db.trace_models import ModelCall
from arp.extraction.extractor_agent import ExtractionDraft, FieldDraft, GroupDraft, PeriodValue
from arp.extraction.field_graph import extract_one_field, field_evidence
from arp.extraction.pipeline import create_extraction_run, execute_extraction_run
from arp.extraction.verifier_agent import VerifierOutput
from arp.extraction.vision_check import PageReading
from arp.ingestion.registry import DocumentSourceRegistry
from arp.job_runtime import run_trace
from arp.job_runtime.step_tally import on_company
from arp.platform.cost_tracker import combine_usage
from arp.platform.llm.base import LLMUsage
from arp.platform.trace import get_trace_recorder, register_trace_recorder
from arp.schemas.common import Citation, CompanyRef, JobStatus, ProvenanceInfo, RunManifest
from arp.schemas.datapoints import DataPointSchema, FieldDataType, FieldDefinition
from tests import test_during_extraction as during
from tests import test_object_types as objects
from tests import test_read_again as again
from tests import test_segment_revenue as segments
from tests import test_transition_alignment_plan_extraction as plans
from tests import test_vision_check as vision
from tests.test_computed_fields import _row
from tests.test_doc_routing import _doc, _field, _run, _script
from tests.test_vision_check import pdf_doc  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("pg", "reads_passages")


@pytest.fixture(autouse=True)
def recorder():
    before = get_trace_recorder()
    register_trace_recorder(trace_store.PostgresTraceRecorder())
    yield get_trace_recorder()
    register_trace_recorder(before)


def _calls() -> dict[int, ModelCall]:
    with transaction() as s:
        calls = {c.call_id: c for c in s.scalars(select(ModelCall).order_by(ModelCall.call_id))}
        s.expunge_all()
        return calls


def _links(run_id: str, field_id: str = "f1") -> list[tuple]:
    """(call id, role, model, prompt version, time) of the linked calls of the run's value for the field."""
    link = ObservationCall
    with transaction() as s:
        return [tuple(r) for r in s.execute(
            select(link.call_id, link.role, link.model, link.prompt_version, link.called_at)
            .join(FieldObservation, FieldObservation.id == link.observation_id)
            .where(FieldObservation.run_id == run_id, FieldObservation.field_id == field_id).order_by(link.call_id))]


def _ids(row) -> list[int]:
    return row.provenance.call_ids


def _answered(calls: dict[int, ModelCall], *roles: str) -> list[int]:
    return [i for i, c in calls.items() if c.error is None and c.role in roles]


async def test_a_value_links_its_extractor_and_its_verifier_call(tmp_path, fake_llm):  # AC-1
    run_id, _, _ = await _run(tmp_path, _field(), _doc(), fake_llm, _script())
    calls = _calls()
    assert [c.role for c in calls.values()] == ["extractor", "verifier"]
    assert _links(run_id) == [(c.call_id, c.role, c.model, c.prompt_version, c.created_at) for c in calls.values()]


# --- group calls ---


def _two_fields() -> DataPointSchema:
    return DataPointSchema(schema_id="two", name="Two", fields=[
        FieldDefinition(field_id=f, name="green capex", description="capex", data_type=FieldDataType.NUMBER,
                        extraction_instructions="x", seed_keywords=["capex"]) for f in ("a", "b")])


def _draft() -> ExtractionDraft:
    return _script()["ExtractionDraft"][0]


async def _group_run(tmp_path, fake_llm, group: list) -> str:
    settings = Settings(anthropic_api_key="unused", runs_dir=tmp_path / "r", documents_dir=tmp_path / "d", cache_dir=tmp_path / "c",
                        discovery_state_dir=tmp_path / "x", extraction_group_size=2)
    store, company = RunStore(settings.postgres_dsn, settings.runs_dir), CompanyRef(company_id="c1", name="Acme Corp")
    llm = fake_llm({"GroupDraft": group, "ExtractionDraft": [_draft(), _draft()],
                    "VerifierOutput": [VerifierOutput(agrees=True, confidence=0.9, notes="ok")] * 2})
    run_id = create_extraction_run(_two_fields(), [company], settings, store, trial=True)
    await execute_extraction_run(run_id, _two_fields(), [company], llm=llm, settings=settings, run_store=store,
                                 registry=DocumentSourceRegistry([plans._Docs([_doc()])]))
    return run_id


def _group_answer(*field_ids: str) -> GroupDraft:
    return GroupDraft(fields=[FieldDraft(field_id=f, draft=_draft()) for f in field_ids])


async def test_a_failed_group_call_is_no_link(tmp_path, fake_llm):  # AC-2
    run_id = await _group_run(tmp_path, fake_llm, [])  # nothing scripted: the group call raises
    (failed,) = [c for c in _calls().values() if c.error]
    linked = {f: [row[0] for row in _links(run_id, f)] for f in ("a", "b")}
    assert failed.field_ids == ["a", "b"] and all(len(ids) == 2 and failed.call_id not in ids for ids in linked.values())


async def test_a_group_call_is_linked_to_the_fields_it_answered(tmp_path, fake_llm):  # AC-3
    run_id = await _group_run(tmp_path, fake_llm, [_group_answer("a", "b")])
    (group,) = [c.call_id for c in _calls().values() if len(c.field_ids) == 2]
    assert [[row[:2] for row in _links(run_id, f)][0] for f in ("a", "b")] == [(group, "extractor")] * 2


async def test_a_field_the_group_answer_left_out_links_its_own_call(tmp_path, fake_llm):  # AC-4
    run_id = await _group_run(tmp_path, fake_llm, [_group_answer("a")])
    (group,) = [c.call_id for c in _calls().values() if len(c.field_ids) == 2]
    a, b = ([row[0] for row in _links(run_id, f) if row[1] == "extractor"] for f in ("a", "b"))
    assert a == [group] and len(b) == 1 and b != a


# --- readings that are replaced, parts of a reading, plans and segments ---


@pytest.mark.parametrize("second, stands", [(4.2, [1]), (2.4, [2])])
async def test_only_the_reading_that_stands_keeps_its_calls(tmp_path, monkeypatch, second, stands):  # AC-5
    def read(value, call_id):
        return [_row("B", value, during.P24).model_copy(update={"provenance": ProvenanceInfo(call_ids=[call_id])})]

    rows, _, _ = await during._extract(tmp_path, monkeypatch, [during._a(), during._b()], {
        "A": [[_row("A", 3.9, during.P24)]], "B": [read(4.2, 1), read(second, 2)]})
    assert [_ids(r) for r in rows["B"]] == [stands]


@contextmanager
def _recorded(run_store):
    """Model calls made inside are stored, as in a run."""
    run_store.save_manifest(RunManifest(run_id="r1", run_type="extraction", created_at=datetime.now(UTC).isoformat()))
    with run_trace.attempt(run_store, "r1"), on_company("c1"):
        yield


class _ByAnswer:
    """The stand-in's calls are the extractor's, except the answers only the second reader gives."""

    def __init__(self, llm):
        self.readers = {role: run_trace.recording(llm, role, "m") for role in ("extractor", "verifier")}

    async def complete_structured(self, *, output_model, **options):
        role = "verifier" if output_model.__name__.startswith(("ObjectSecond", "Second")) else "extractor"
        return await self.readers[role].complete_structured(output_model=output_model, **options)


async def test_every_value_of_an_object_type_links_all_calls_of_its_reading(run_store):  # AC-6
    failed = []

    def answer(_reading, _prompt):
        if not failed:
            failed.append(True)
            raise RuntimeError("the whole evidence at once fails: each half is read")
        return [objects._object(objects._gross(), objects._net())]

    with _recorded(run_store):
        rows = await objects._run(_ByAnswer(objects._Models(answer)), objects._schema(objects.SCOPE1, objects.SCOPE3))
    answered = _answered(_calls(), "extractor", "verifier")
    assert len(_calls()) == len(answered) + 1 and _answered(_calls(), "extractor")[1:]  # two halves stand
    assert len(rows) >= 3 and all(_ids(r) == answered for r in rows)  # also the field nobody found a value for


async def test_a_later_question_about_an_object_is_linked_too(run_store):
    llm = again._Readers([again._wind(again._avoided("financed"))], [], lambda _reader, _question: None)
    with _recorded(run_store):
        (row,) = await objects._run(_ByAnswer(llm), objects._schema(again.SHARED), again.IMPACT)
    calls = _calls()
    assert "SecondReadAgain" in llm.asked and len(calls) == len(_ids(row)) > 2
    assert {c.field_ids[0] for c in calls.values()} == {again.SHARED.field_id}


async def test_the_reading_of_a_transition_plan_is_recorded_and_linked(tmp_path, run_store, fake_llm):  # AC-7
    with _recorded(run_store):
        rows, _ = await plans._extract(tmp_path, lambda script: _WithCalls(fake_llm(script)), plans._script(plans._plan(plans._a1())))
    (plan_call,) = [c.call_id for c in _calls().values() if "ta_action_text" in c.field_ids]
    assert [_ids(r) for r in rows if (r.basis or "").startswith("action:")] and all(
        _ids(r) == [plan_call] for r in rows if (r.basis or "").startswith("action:"))


async def test_the_readings_of_the_segments_are_recorded_and_linked(tmp_path, run_store, fake_llm):  # AC-7
    with _recorded(run_store):
        rows, _ = await segments._rows(tmp_path, lambda script: _WithCalls(fake_llm(script)),
                                       {"AmountsDraft": [segments.amounts()], "ClassifyDraft": [segments.GRID_ONLY]})
    amounts, classes = _answered(_calls(), "extractor")
    assert all(_ids(r) == [amounts] for r in segments.of(rows, "seg_revenue_external"))
    assert {tuple(_ids(r)) for r in segments.of(rows, "seg_nace_share_pct")} == {(classes,)}


class _WithCalls:
    """A scripted client whose calls are recorded; it still shows what it was asked."""

    def __init__(self, llm):
        self.llm, self.recording = llm, run_trace.recording(llm, "extractor", "m")
        self.complete_structured = self.recording.complete_structured

    def __getattr__(self, name):
        return getattr(self.llm, name)


async def test_a_page_check_belongs_to_the_value_it_looked_at(run_store, fake_llm, pdf_doc):  # AC-22  # noqa: F811
    settings = Settings(hybrid_retrieval_enabled=False, vision_fallback_enabled=True)
    chunk = next(c for c in field_evidence(vision._field(), [pdf_doc], settings) if "Spills" in c.text)

    def value(number, period, quote):
        return PeriodValue(value=number, raw_value_text=str(number), period_text=period, citations=[
            Citation(doc_id=pdf_doc.doc_id, doc_type=pdf_doc.doc_type, quote=quote, passage_id=chunk.chunk_id)])

    llm = _ByAnswer(fake_llm({
        "ExtractionDraft": [ExtractionDraft(values=[value(7, "FY2024", "Spills total seven"), value(7, "FY2023", "Spills: 7 incidents")],
                                            confidence=0.9)],
        "VerifierOutput": [VerifierOutput(agrees=True, confidence=0.9, notes="ok")], "PageReading": [PageReading(found=True, figure_text="7")]}))
    with _recorded(run_store):
        rows, _, _ = await extract_one_field(
            "Acme", vision._field(), documents=[pdf_doc], documents_by_id={pdf_doc.doc_id: pdf_doc}, llm=llm, settings=settings,
            fuzzy_threshold=0.92, confidence_review_threshold=0.6)
    (page_check,) = _answered(_calls(), "vision")
    checked, other = rows
    assert page_check in _ids(checked) and _ids(other) == [i for i in _ids(checked) if i != page_check]
    assert _answered(_calls(), "extractor")[0] in _ids(other)


# --- a value taken over from an earlier run ---


@pytest.mark.parametrize("calls_deleted", [False, True])
async def test_a_value_taken_over_keeps_its_links(tmp_path, fake_llm, calls_deleted):  # AC-9, AC-10
    first, _, _ = await _run(tmp_path, _field(), _doc(), fake_llm, _script())
    before = _links(first)
    if calls_deleted:
        with transaction() as s:
            s.execute(delete(ModelCall))
    second, row, llm = await _run(tmp_path, _field(), _doc(), fake_llm, {})
    assert llm.calls == [] and row["reused_from_run"] == first
    assert len(before) == 2 and _links(second) == before


async def test_a_call_nobody_knows_is_left_out(tmp_path, fake_llm):
    await _run(tmp_path, _field(), _doc(), fake_llm, _script())
    with transaction() as s:
        s.execute(delete(ObservationCall))
        s.execute(delete(ModelCall))
    second, _, _ = await _run(tmp_path, _field(), _doc(), fake_llm, {})
    assert _links(second) == []


async def test_a_trace_that_cannot_be_written_costs_only_the_links(tmp_path, fake_llm, recorder, monkeypatch):  # AC-11
    def boom(*_):
        raise RuntimeError("database away")

    monkeypatch.setattr(recorder, "record_call", boom)
    run_id, row, _ = await _run(tmp_path, _field(), _doc(), fake_llm, _script())
    with transaction() as s:
        assert s.scalar(select(FieldObservation.value).where(FieldObservation.run_id == run_id)) == 120.0
    assert RunStore(Settings().postgres_dsn, tmp_path / "r").load_manifest(run_id).status == JobStatus.COMPLETED
    assert row["provenance"]["call_ids"] == [] and _links(run_id) == []


async def test_the_links_outlive_the_calls(tmp_path, fake_llm):  # AC-12
    run_id, _, _ = await _run(tmp_path, _field(), _doc(), fake_llm, _script())
    before = _links(run_id)
    with transaction() as s:
        s.execute(update(ModelCall).values(created_at=datetime.now(UTC) - timedelta(days=366)))
    assert trace_store.delete_expired_calls(365) == 2
    assert _calls() == {} and _links(run_id) == before and len(before) == 2


async def test_the_links_change_nothing_a_run_reports(tmp_path, fake_llm, recorder, monkeypatch):  # AC-20
    def outcome(run_id, row, llm):
        manifest = RunStore(Settings().postgres_dsn, tmp_path / "r").load_manifest(run_id)
        return row["value"], row["route"], llm.calls, manifest.estimated_cost_usd

    linked = outcome(*await _run(tmp_path, _field(), _doc(), fake_llm, _script()))
    monkeypatch.setattr(recorder, "record_call", lambda _call: None)  # no ids, as before this change
    other = outcome(*await _run(tmp_path, _field().model_copy(update={"field_id": "f2"}), _doc(), fake_llm, _script()))
    assert linked == other and linked[0] == 120.0


def test_summed_usages_name_every_call():
    total = combine_usage(LLMUsage(call_ids=[3]), LLMUsage(call_ids=[1, 3], cached=True), LLMUsage())
    assert total.call_ids == [1, 3]
