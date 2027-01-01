"""The checked reading is what a new extraction uses, and what ran or was saved before keeps its own way (spec argus-checked-reading, AC-77 to AC-83)."""

from __future__ import annotations

import re

import pytest

from arp.argus.profiles import (
    ProfileOverrides,
    ProfileSettings,
    ProfileStore,
    resolve,
    resolve_picked,
    standard_settings,
    step_overrides,
    templates,
    value_calls,
)
from arp.config import Settings
from arp.extraction.pipeline import input_settings
from arp.extraction.steps import MODES
from arp.platform.llm.base import LLMUsage


def read_with(profile: ProfileSettings) -> tuple:
    s = step_overrides(profile).apply(MODES[profile.mode].apply(Settings()))
    return s.evidence_reading, s.checked_read_together, s.checked_ask_again, s.has_second_model


NEW = ("checked", "all", False, False)


def test_every_quality_and_every_template_reads_what_code_checked():  # AC-77
    assert read_with(standard_settings()) == NEW
    assert all(read_with(standard_settings().model_copy(update={"mode": mode})) == NEW for mode in MODES)
    assert all(read_with(t.settings) == NEW for t in templates().templates)


def test_the_earlier_reading_stays_one_choice_away_with_its_second_model(pg):  # AC-78
    used, _ = resolve(ProfileStore(pg), "Standard", ProfileOverrides(reading="passages"))
    reading, _, _, second = read_with(used)
    assert (reading, second) == ("passages", True)


def test_a_saved_default_keeps_the_reading_it_names_and_follows_the_app_where_it_names_none(pg):  # AC-79
    store = ProfileStore(pg)
    store.create("Mine", standard_settings().model_copy(update={"reading": "passages"}))
    store.create("Open", standard_settings().model_copy(update={"passages_per_field": 9}))
    store.make_default("Mine")
    assert read_with(resolve_picked(store, None, ProfileOverrides())[0])[0] == "passages"
    store.make_default("Open")
    assert read_with(resolve_picked(store, None, ProfileOverrides())[0]) == NEW


def test_values_read_the_earlier_way_keep_their_hash_and_the_new_way_makes_another():  # AC-80
    before = input_settings(Settings(evidence_reading="passages"))
    assert not {"evidence_reading", "checked_read_together", "checked_ask_again"} & before.keys()
    now = input_settings(Settings())
    assert (now["evidence_reading"], now["checked_read_together"], now["checked_ask_again"]) == ("checked", "all", False)


@pytest.mark.parametrize(("stored", "reading", "again"), [
    ({"evidence_max_chunks": 12}, "passages", True),  # stored before the key existed
    ({"evidence_reading": "passages"}, "passages", True),
    ({"evidence_reading": "checked"}, "checked", True),  # stored before a person could stop asking again
    ({"evidence_reading": "checked", "checked_ask_again": False}, "checked", False),
])
def test_a_resumed_run_reads_on_as_it_began(stored, reading, again):  # AC-81
    from types import SimpleNamespace

    from arp.orchestration.resume import _run_clients

    manifest = SimpleNamespace(run_id="r", run_type="xbrl_fetch", params={}, model_settings=dict)
    store = SimpleNamespace(get_input=lambda _run, _name: stored)
    settings = _run_clients(Settings(), manifest, store, None, None)[0]
    assert (settings.evidence_reading, settings.checked_ask_again) == (reading, again)


def test_the_extractor_may_be_any_model_where_no_second_model_checks_it():  # AC-82
    ProfileSettings(**standard_settings().model_dump() | {"model": "gemini-helium"})
    with pytest.raises(ValueError, match="differ from the verifier"):
        ProfileSettings(**standard_settings().model_dump() | {"model": "gemini-helium", "second_model": True})


@pytest.mark.parametrize(("changed", "calls"), [
    ({}, 1), ({"second_model": "open"}, 1), ({"second_model": True}, 1 + 28), ({"fields_per_call": 10}, 3),
    ({"reading": "passages", "batch_size": 8}, 4 + 28), ({"reading": "passages", "second_model": False}, 28),
])
def test_the_estimate_counts_a_check_only_where_a_second_model_makes_one(changed, calls):  # AC-83
    assert value_calls(Settings(), standard_settings().model_copy(update=changed), 28) == calls


# --- What a run stores when no second model runs: the same runs as in the named modules, under the default ---


@pytest.fixture
def recorder():
    from arp.db import trace_store
    from arp.platform.trace import get_trace_recorder, register_trace_recorder

    before = get_trace_recorder()
    register_trace_recorder(trace_store.PostgresTraceRecorder())
    yield
    register_trace_recorder(before)


def _settings(tmp_path, **more) -> Settings:
    return Settings(anthropic_api_key="unused", gemini_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache",
                    documents_dir=tmp_path / "docs", discovery_state_dir=tmp_path / "disc", schema_registry_dir=tmp_path / "schemas", **more)


async def test_a_run_stores_the_extractor_s_call_and_no_second_model_s(pg, recorder, run_store, tmp_path):  # AC-77
    from sqlalchemy import select

    from arp.db.session import transaction
    from arp.db.trace_models import ModelCall
    from tests.test_run_trace_pg import _answers, _run_extraction

    class _Reader:
        """Quotes the document the prompt shows, as a model does."""

        async def complete_structured(self, *, prompt, **_):
            draft = _answers("c1")[0]
            draft.values[0].citations[0].doc_id = re.search(r"doc_id=([^\s,\]]+)", prompt)[1]
            return draft, LLMUsage(model="m")

    run_id = await _run_extraction(run_store, _settings(tmp_path), _Reader(), companies=("c1",))
    with transaction() as s:
        assert [c.role for c in s.scalars(select(ModelCall).where(ModelCall.run_id == run_id))] == ["extractor"]
    (row,) = run_store.read_results(run_id)[0]["fields"]
    assert (row["value"], row["grounded"]) == (120.0, True)


async def test_a_resumed_run_asks_only_for_the_field_that_failed(pg, recorder, run_store, tmp_path):  # AC-81
    from arp.ingestion.registry import DocumentSourceRegistry
    from arp.orchestration.resume import resume_run
    from arp.schemas.common import CompanyRef, JobStatus
    from tests import test_run_checkpoints_pg as base

    settings, model = _settings(tmp_path, max_concurrent_llm_calls=1, checked_read_together="single"), base._Model()
    refs, registry = [CompanyRef(company_id=c, name=f"Company {c}") for c in ("c1", "c2")], DocumentSourceRegistry([base._Docs()])
    run_id = base.create_extraction_run(base._schema(), refs, settings, run_store, trial=True)
    await base.execute_extraction_run(run_id, base._schema(), refs, llm=model, registry=registry, settings=settings, run_store=run_store)
    assert run_store.load_manifest(run_id).status == JobStatus.PARTIALLY_COMPLETED
    model.broken, model.extractor_prompts = False, []
    await resume_run(run_id, settings=settings, run_store=run_store, registry=registry, llm=model, verifier_llm=model)
    assert run_store.load_manifest(run_id).status == JobStatus.COMPLETED
    assert ["water_use" in p for p in model.extractor_prompts] == [True]


async def test_a_tagged_value_needs_no_model_and_an_untagged_one_only_the_extractor(pg, tmp_path, fake_llm):  # AC-77
    from tests.test_tagged_first import _facts, _field, _run

    for tags, method, calls in ((["us-gaap:Revenues"], "tagged", []), ([], "extracted", ["ExtractionDraft"])):
        (row,), llm, verifier = await _run(tmp_path, fake_llm, _field(tags), _facts(2024, "2024-12-31"))
        assert (row.method, llm.calls, verifier.calls) == (method, calls, [])


def test_the_advice_of_step_three_names_the_reading(pg):  # AC-77
    from arp.argus.assist_step_three import profile_advice

    def advice(**changed) -> str:
        profile = ProfileStore(pg).get("Standard")
        return profile_advice(profile.model_copy(update={"settings": profile.settings.model_copy(update=changed)}), [], {}).template

    assert "reads checked numbers and sentences" in advice()
    assert "reads up to 12 passages per field" in advice(reading="passages")
