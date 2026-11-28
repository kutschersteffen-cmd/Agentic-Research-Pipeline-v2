"""Tests for StewardIQ M1B Postgres stores, Rule R3 zero-JSONL invariant, and engagement/ fold shims."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

import pytest

from arp.config import Settings
from arp.db.models import Company, CompanyIdentifier
from arp.db.session import transaction
from arp.engagement import (
    drafting_agent as legacy_drafting,
)
from arp.engagement import (
    orchestrator as legacy_orchestrator,
)
from arp.engagement import (
    reporting_agent as legacy_reporting,
)
from arp.engagement import (
    research_agent as legacy_research,
)
from arp.engagement import (
    tracking_agent as legacy_tracking,
)
from arp.engagement import (
    triggers as legacy_triggers,
)
from arp.stewardship.agents import (
    drafting_agent,
    orchestrator,
    reporting_agent,
    research_agent,
    tracking_agent,
    triggers,
)
from arp.stewardship.notes import NoteLog
from arp.stewardship.policies import PolicyStore
from arp.stewardship.programmes import BUILT_IN, ProgrammeLog
from arp.stewardship.stores import (
    PostgresOverlayStore,
    PostgresProgrammeStore,
    PostgresSelectionStore,
    PostgresVoiceStore,
)
from arp.stewardship.tiers import PickStore, TierStore
from arp.stewardship.trigger_store import TriggerStore
from arp.stewardship.worklist import SelectionLog, cycle_of
from arp.storage.engagement_store_factory import build_engagement_store
from arp.storage.postgres_engagement_store import PostgresEngagementStore
from arp.storage.postgres_models import StwEngagementModel, StwObjectiveModel

pytestmark = pytest.mark.usefixtures("pg")


def _seed_company(dsn: str, legacy_key: str, name: str, isin: str) -> uuid.UUID:
    cid = uuid.uuid4()
    with transaction(dsn) as s:
        s.add(Company(id=cid, name=name))
        s.flush()
        s.add(CompanyIdentifier(company_id=cid, scheme="ISIN", value=isin))
        s.add(CompanyIdentifier(company_id=cid, scheme="INTERNAL", value=legacy_key))
    return cid


def test_zero_jsonl_files_written_across_all_stewardship_stores(pg, tmp_path):
    today = datetime.now(UTC).date()
    q = cycle_of(today)

    progs = ProgrammeLog(tmp_path)
    assert len(progs.programmes()) == 6
    assert {p["programme_id"] for p in progs.programmes()} == set(BUILT_IN)
    progs.create("Water Transition", "alice")
    progs.change("climate", {"C1": "Co 1"}, ["C1"], [], [], None, "alice")
    progs.confirm("climate", "bob")
    progs.change("climate", {"C1": "Co 1"}, [], [], ["C1"], "objectives met", "bob")

    tiers = TierStore(tmp_path)
    tiers.confirm({"issuer_id": "C1", "name": "Co 1", "tier": "bilateral", "rule": "top_weight"}, "alice")
    picks = PickStore(tmp_path)
    picks.pick("C1", "strategic priority", "alice", {"C1"})
    picks.withdraw("C1", "alice")

    notes = NoteLog(tmp_path)
    notes.add("C1", "Reviewed capex disclosure", "alice", "house")

    trig = TriggerStore(tmp_path)
    t_row = trig.record_run(
        "2026-10",
        [{"issuer_id": "C1", "company": "Co 1", "rule": "r1", "type": "climate", "theme": "climate", "severity": "high", "reason": "gap"}],
    )[0]
    trig.transition(t_row.trigger_id, "acknowledged", "alice", "triage")

    sel = SelectionLog(tmp_path)
    sel.change(q, today, {"C1": "Co 1"}, ["C1"], [], "alice", 0)
    sel.confirm(q, today, "alice", 0)

    pols = PolicyStore(tmp_path)
    v1 = pols.save("priority_weights", pols.active("priority_weights"), "copy", "alice", {})
    pols.activate("priority_weights", v1, "bob")

    # Rule R3: zero files created anywhere under tmp_path
    assert list(tmp_path.rglob("*")) == []


def test_canonical_company_uuid_resolution_in_stores(pg, tmp_path):
    cuuid = _seed_company(pg, "isin_DE0007037129", "RWE AG", "DE0007037129")

    NoteLog(tmp_path).add("isin_DE0007037129", "Checked coal phase-out plan", "alice", "house")
    assert len(NoteLog(tmp_path).notes("isin_DE0007037129")) == 1
    assert len(NoteLog(tmp_path).notes(str(cuuid))) == 1

    prog_store = PostgresProgrammeStore(pg)
    ev = prog_store.record_lifecycle_event(
        programme_id="climate",
        action="INCLUDE",
        actor_id="alice",
        legacy_issuer_id="isin_DE0007037129",
        company_name="RWE AG",
    )
    assert ev["company_uuid"] == str(cuuid)


def test_model_actor_rejected_across_stores(pg, tmp_path):
    today = datetime.now(UTC).date()
    q = cycle_of(today)
    with pytest.raises(ValueError, match="model"):
        ProgrammeLog(tmp_path).create("Custom", "model")
    with pytest.raises(ValueError, match="model"):
        NoteLog(tmp_path).add("C1", "hi", "MODEL", "house")
    with pytest.raises(ValueError, match="model"):
        TierStore(tmp_path).confirm({"issuer_id": "C1", "tier": "letter"}, " Model ")
    with pytest.raises(ValueError, match="model"):
        SelectionLog(tmp_path).change(q, today, {"C1": "C1"}, ["C1"], [], "model", 0)


def test_voice_and_overlay_stores_round_trip(pg):
    from arp.storage.postgres_models import StwCompanyModel

    cuuid = _seed_company(pg, "c_voice", "Voice Corp", "DE0000000001")
    with transaction(pg) as s:
        s.add(StwCompanyModel(company_id="c_voice", name="Voice Corp", sector="Utilities"))
        s.flush()
        s.add(
            StwEngagementModel(
                engagement_id="eng_1",
                company_id="c_voice",
                company_uuid=cuuid,
                theme="climate_transition",
                status="open",
                interaction_class="Engagement",
                collaboration_mode="Individual",
                coalition_role="N/A (Individual)",
            )
        )
        s.flush()
        s.add(
            StwObjectiveModel(
                objective_id="obj_1",
                engagement_id="eng_1",
                description="Set 2030 Scope 1+2 SBTi target",
                status="open",
            )
        )

    voice = PostgresVoiceStore(pg)
    a = voice.create_assessment(
        objective_id="obj_1",
        engagement_id="eng_1",
        assessment_date=date(2026, 11, 1),
        assessed_by="analyst_a",
        investor_described_outputs="3 meetings with CFO",
        verifiable_outcomes="Board adopted SBTi commitment",
        external_confounders="EU ETS carbon price increase",
        supporting_artifact_ref="doc:rwe_2026_ar",
        influence_level=4,
        influence_rationale="Direct board presentation cited in AGM transcript",
    )
    assert a["validation_required"] is True
    assert a["validation_status"] == "Pending Review"
    with pytest.raises(ValueError, match="Four-eyes"):
        voice.validate_assessment(assessment_id=a["assessment_id"], decision="Approved", validator_name="Analyst_A")
    validated = voice.validate_assessment(
        assessment_id=a["assessment_id"],
        decision="Approved",
        validator_name="approver_b",
        validator_comment="Verified against AGM minutes",
    )
    assert validated["validation_status"] == "Approved"
    assert validated["validator_name"] == "approver_b"

    overlay = PostgresOverlayStore(pg)
    exc = overlay.create_exception(
        client_id="nordic_swf",
        company_uuid=cuuid,
        engagement_id="eng_1",
        exception_type="escalation_override",
        house_step="Step 2",
        client_step="Step 3",
        decision="adopt",
        decided_by="approver_b",
    )
    assert len(overlay.list_exceptions("nordic_swf")) == 1
    assert exc["client_id"] == "nordic_swf"

    sel = PostgresSelectionStore(pg)
    staged = sel.stage_review(company_uuid=cuuid, analyst_id="analyst_a", proposed_tier="bilateral", four_eyes_required=True)
    assert sel.get_latest_review(cuuid)["review_id"] == staged["review_id"]


def test_engagement_store_factory_retires_file_fallback(pg):
    from types import SimpleNamespace

    store = build_engagement_store(Settings(postgres_dsn=pg))
    assert isinstance(store, PostgresEngagementStore)
    legacy_store = build_engagement_store(SimpleNamespace(engagement_store="file", postgres_dsn=pg))
    assert isinstance(legacy_store, PostgresEngagementStore)


def test_engagement_shims_preserve_symbol_identity():
    assert legacy_orchestrator.decide_next_action is orchestrator.decide_next_action
    assert legacy_orchestrator.is_stalled is orchestrator.is_stalled
    assert legacy_triggers.run_trigger_screen is triggers.run_trigger_screen
    assert legacy_research.research_company_issue is research_agent.research_company_issue
    assert legacy_drafting.draft_outreach_letter is drafting_agent.draft_outreach_letter
    assert legacy_tracking.log_commitment_verified is tracking_agent.log_commitment_verified
    assert legacy_reporting.compile_report is reporting_agent.compile_report
