"""Tests for the zero-LLM AM Stewardship Statement Q&A library builder and live external-safe StewardIQ RFP bridge."""
from __future__ import annotations

from datetime import date

import pytest

from arp.platform.semantic import registry
from arp.rfp.draft import DRAFTED, Cited, DraftOut, Entry, FactCheck, draft_answer
from arp.rfp.stewardship_bridge import LIVE_STEWARDSHIP_DOC_ID, is_stewardship_question, live_stewardship_refdoc
from arp.rfp.stewardship_library import (
    AM_SOURCE_FILE,
    AM_STEWARDSHIP_STATEMENT_SECTIONS,
    build_section_qa_pairs,
    headline_to_question,
)


class _FakeStewardshipSource:
    def __init__(self) -> None:
        self.voice_audiences: list[str] = []

    def engagements(
        self, company_uuids, *, status, theme, include_commitments, include_votes,
        date_from=None, date_to=None, include_activities=False, include_transitions=False,
        voice_eligible_only=False, limit=200,
    ):
        assert voice_eligible_only is True
        return [
            {"engagement_id": "e1", "company_name": "Meta Platforms Inc.", "fir_theme": "Corporate Governance",
             "status": "open", "milestone_stage": "M2"},
        ], []

    def votes(
        self, company_uuids, *, date_from=None, date_to=None, category=None,
        against_management_only=False, overrides_only=False, summary_only=False, limit=200,
    ):
        assert summary_only is True
        return {
            "summary": {
                "total_items": 42, "meetings_count": 6, "for_count": 28, "against_count": 14, "abstain_count": 0,
                "against_management_count": 11, "override_count": 2, "linked_to_engagement_count": 4,
                "by_category": {"Governance": 20, "Compensation": 12},
            },
            "total_matching": 42, "truncated": False, "rows": [], "unmapped_keys": [],
        }

    def voice_ledger(
        self, company_uuids, *, audience="external", theme=None, category=None,
        min_level=None, include_assessments=True, limit=200,
    ):
        self.voice_audiences.append(audience)
        return {
            "audience": audience, "view": "v_voice_layer_a_external",
            "total_matching": 1, "truncated": False, "masked_l3_count": 1, "excluded_dialogues_count": 3,
            "rows": [{
                "issuer_name": "Meta Platforms Inc.", "derived_voice_category": "Governance",
                "reportable_influence_level": None, "reporting_gate_status": "HELD - PENDING VALIDATION",
                "latest_assessment": {"verifiable_outcomes": "WITHHELD (pending independent VOICE validation)"},
            }],
        }

    def policy(self, *args, **kwargs):
        return {}

    def open_counts(self, company_uuids, metric_id):
        return {}


class _StubLLM:
    def __init__(self, out):
        self.out = out
        self.prompts: list[str] = []

    async def complete_structured(self, *, system: str, prompt: str, output_model):
        self.prompts.append(prompt)
        return self.out, {}


def test_headline_to_question_and_am_stewardship_statement_qa_pairs():
    assert headline_to_question("Our Stewardship Approach") == "What is our Stewardship Approach?"
    assert headline_to_question("Exercising Voting Rights") == "What is our approach to exercising Voting Rights?"
    assert headline_to_question("Corporate Governance: Executive Remuneration") == (
        "What is our stance on Executive Remuneration (Corporate Governance)?"
    )

    pairs = build_section_qa_pairs(
        AM_STEWARDSHIP_STATEMENT_SECTIONS,
        approved_on=date(2026, 1, 15),
        review_by=date(2027, 1, 15),
    )
    assert len(pairs) == 25
    assert all(p["source_file"] == AM_SOURCE_FILE for p in pairs)
    assert all(p["status"] == "active" for p in pairs)
    assert all(p["question"].strip() for p in pairs)  # the AM library has imperative questions too ("Please describe ...")
    joined = " ".join(p["answer"] for p in pairs)
    assert "proxy voting guidelines" in joined
    assert "artificial intelligence" in joined
    assert "ISS" in joined and "IVOX Glass Lewis" in joined


def test_live_stewardship_refdoc_enforces_external_audience(monkeypatch):
    fake = _FakeStewardshipSource()
    existing = dict(registry._adapters or {})
    existing["StewardshipSource"] = fake
    monkeypatch.setattr(registry, "_adapters", existing)

    assert is_stewardship_question("What is our stance on Big Tech governance and how have we voted?") is True
    assert is_stewardship_question("What is your disaster recovery RTO for fund accounting?") is False
    assert live_stewardship_refdoc("What is your disaster recovery RTO?", today=date(2026, 12, 17)) is None

    doc = live_stewardship_refdoc(
        "What is our stance on Big Tech governance and how have we voted historically?",
        today=date(2026, 12, 17),
    )
    assert doc is not None
    assert doc.id == LIVE_STEWARDSHIP_DOC_ID
    assert fake.voice_audiences == ["external"]
    assert "42 ballot items across 6 meetings" in doc.source.full_text
    assert "WITHHELD (pending independent VOICE validation)" in doc.source.full_text


@pytest.mark.asyncio
async def test_draft_answer_combines_am_library_and_live_stewardiq_evidence(monkeypatch):
    fake = _FakeStewardshipSource()
    existing = dict(registry._adapters or {})
    existing["StewardshipSource"] = fake
    monkeypatch.setattr(registry, "_adapters", existing)

    pairs = build_section_qa_pairs(
        AM_STEWARDSHIP_STATEMENT_SECTIONS,
        approved_on=date(2026, 1, 15),
        review_by=date(2027, 1, 15),
    )
    entries = [
        Entry(id=i + 1, question=p["question"], answer=p["answer"], review_by=p["review_by"])
        for i, p in enumerate(pairs)
    ]
    advisor_entry = next(e for e in entries if "proxy voting service providers" in e.answer)

    drafter = _StubLLM(DraftOut(
        answer=(
            "All voting decisions are made by AM according to our proxy voting guidelines, and we cast 42 ballot items across 6 meetings."
        ),
        base_entry_id=advisor_entry.id,
        citations=[
            Cited(entry_id=advisor_entry.id, quote="All voting decisions are made by AM according to our proxy voting guidelines"),
            Cited(document_id=LIVE_STEWARDSHIP_DOC_ID, quote="42 ballot items across 6 meetings"),
        ],
    ))
    verifier = _StubLLM(FactCheck(unsupported=[], unanswered=[]))

    draft = await draft_answer(
        "Do you use proxy advisors, and how have we voted historically?",
        entries, drafter, verifier, today=date(2026, 12, 17), include_live_stewardship=True,
    )
    assert draft.status == DRAFTED
    assert "proxy voting guidelines" in draft.answer
    assert "42 ballot items across 6 meetings" in draft.answer
    assert any(s.get("entry_id") == advisor_entry.id for s in draft.sources)
    assert any(s.get("document_id") == LIVE_STEWARDSHIP_DOC_ID for s in draft.sources)
    assert fake.voice_audiences == ["external"]


def test_sync_stewardship_library_route_returns_counts(monkeypatch):
    from arp.api.routers import rfp as rfp_router

    monkeypatch.setattr(rfp_router, "seed_am_stewardship_library", lambda: {"inserted": 25, "skipped": 0, "total": 25})
    out = rfp_router.sync_stewardship_library()
    assert out.model_dump() == {"inserted": 25, "skipped": 0, "total": 25}


@pytest.mark.asyncio
async def test_rfp_job_handler_forwards_include_live_stewardship(monkeypatch):
    from arp.runtime import job_handlers

    calls: list[tuple[str, bool]] = []

    async def fake_autofill(_pid, _llm, _ver, _settings=None, *, include_live_stewardship=False):
        calls.append(("autofill", include_live_stewardship))

    monkeypatch.setattr(job_handlers, "build_llm_client", lambda _s: object())
    monkeypatch.setattr(job_handlers, "build_verifier_llm_client", lambda _s: object())
    monkeypatch.setattr(job_handlers.rfp_store, "autofill", fake_autofill)
    monkeypatch.setattr(job_handlers.rfp_store, "set_run_status", lambda *_a, **_kw: None)
    monkeypatch.setattr(job_handlers, "JobManager", lambda _rs: type("JM", (), {"finish_run": lambda *_: None})())

    await job_handlers._rfp(
        {"_run_id": "r1", "project_id": 7, "redetect": False, "include_live_stewardship": True},
        settings=object(),
        run_store=object(),
    )
    assert calls == [("autofill", True)]

