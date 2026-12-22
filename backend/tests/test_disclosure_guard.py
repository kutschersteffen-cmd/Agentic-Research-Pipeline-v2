"""Unit & integration tests for the Public Disclosure Language Guard across all 3 surfaces."""

from __future__ import annotations

import io
from datetime import date

import pytest
from docx import Document
from fastapi import HTTPException

from arp.agent.export_docx import DisclosureBlockedError, render_turn_docx
from arp.api.routers.agent import TurnExportRequest
from arp.api.routers.agent_export import export_turn
from arp.compliance.disclosure_guard import (
    PROMPT_GUARD_RULES,
    extract_turn_texts,
    scan_disclosure_text,
    scan_texts,
)
from arp.core.auth import Principal
from arp.domains.stewardiq.agents.drafting_agent import (
    _LETTER_SYSTEM,
    _SUMMARY_SYSTEM,
    _TALKING_POINTS_SYSTEM,
    check_draft_disclosure,
)
from arp.reporting.lint import lint_deck
from arp.rfp.draft import flags_for
from arp.rfp.text import DISCLOSURE_WORDING
from arp.schemas.engagement import (
    MeetingSummaryDraft,
    MeetingTalkingPoints,
    OutreachLetterDraft,
)
from arp.schemas.reporting import Deck, ReportRequest, SlideContent


class TestDisclosureScanner:
    @pytest.mark.parametrize(
        ("text", "expected_rule"),
        [
            ("We coordinated our voting with other investors before the AGM.", "acting_in_concert"),
            ("Gemeinsames Handeln mit anderen Aktionären.", "acting_in_concert"),
            (
                "Following our engagement (alongside broader market and regulatory developments), the issuer revised its pay plan.",
                "sole_or_implied_causality",
            ),
            ("After we engaged with the board, the company published a transition plan.", "sole_or_implied_causality"),
            ("We forced management to appoint an independent chair.", "sole_or_implied_causality"),
            ("Our engagement led to a 20% reduction in emissions.", "sole_or_implied_causality"),
            ("The chair privately told us ahead of the public announcement.", "mnpi_or_confidential"),
            ("Off-the-record board feedback indicated a divestment.", "mnpi_or_confidential"),
            ("We voted in line with our parent on the resolution.", "group_independence_conflict"),
        ],
    )
    def test_block_rules_detected(self, text: str, expected_rule: str) -> None:
        res = scan_disclosure_text(text)
        assert res.has_block is True
        rule_ids = {f.rule_id for f in res.blocked}
        assert expected_rule in rule_ids
        assert all(f.suggestion for f in res.findings)
        payload = res.to_dict()
        assert payload["has_block"] is True
        assert payload["block_count"] >= 1

    @pytest.mark.parametrize(
        ("text", "expected_rule"),
        [
            ("Our stewardship process guarantees outperformance.", "guarantee_or_absolute"),
            ("We always vote against dual-class share structures.", "guarantee_or_absolute"),
            ("We are boycotting the issuer to save the planet.", "activist_or_non_financial"),
            ("Our portfolio delivers proven real-world impact.", "impact_superlative"),
            ("We instructed management to replace the audit committee.", "management_instruction"),
        ],
    )
    def test_warn_rules_detected(self, text: str, expected_rule: str) -> None:
        res = scan_disclosure_text(text)
        assert res.has_block is False
        assert res.has_warn is True
        assert expected_rule in {f.rule_id for f in res.warnings}

    def test_clean_factual_stewardship_prose_passes(self) -> None:
        clean = (
            "We raised board independence and voting-rights alignment during our Q1 2026 engagement with the issuer. "
            "Separately, in Q2 2026 the company publicly announced an independent lead director. "
            "Under our Corporate Governance & Proxy Voting Policy, we generally expect one-share-one-vote structures "
            "and assess each resolution on a case-by-case basis."
        )
        res = scan_disclosure_text(clean)
        assert res.findings == ()
        assert res.has_block is False
        assert res.has_warn is False

    def test_scan_texts_deduplicates_and_orders_block_first(self) -> None:
        res = scan_texts([
            "Our strategy guarantees returns.",
            "Following our engagement, the board acted.",
            "following our engagement, the board acted.",
        ])
        assert len(res.findings) == 2
        assert res.findings[0].severity == "BLOCK"
        assert res.findings[1].severity == "WARN"


class TestRfpSurface:
    def test_flags_for_adds_disclosure_wording_flag(self) -> None:
        today = date(2026, 6, 1)
        flagged = flags_for(
            "Following our engagement, the company updated its board structure.",
            [date(2027, 1, 1)],
            today,
        )
        assert DISCLOSURE_WORDING in flagged

    def test_flags_for_omits_disclosure_wording_on_clean_answer(self) -> None:
        today = date(2026, 6, 1)
        clean = flags_for(
            "The firm exercises voting rights independently under its Corporate Governance & Proxy Voting Policy.",
            [date(2027, 1, 1)],
            today,
        )
        assert DISCLOSURE_WORDING not in clean


class TestAgentExportSurface:
    def test_extract_turn_texts_collects_narrative_and_table_cells(self) -> None:
        texts = extract_turn_texts({
            "narrative": "Summary note",
            "result": {"answer_text": "Answer body", "rows": [{"note": "Row text"}]},
        })
        assert "Summary note" in texts
        assert "Answer body" in texts
        assert "Row text" in texts

    def test_render_turn_docx_blocks_on_block_wording_and_allows_override(self) -> None:
        payload = {
            "question": "Big Tech governance update",
            "route": "code",
            "narrative": "Following our engagement, the company introduced an independent chair.",
        }
        with pytest.raises(DisclosureBlockedError) as exc_info:
            render_turn_docx(payload)
        assert exc_info.value.scan.has_block is True

        raw = render_turn_docx(payload, allow_blocked=True)
        doc = Document(io.BytesIO(raw))
        all_text = "\n".join(p.text for p in doc.paragraphs)
        assert "Disclosure Language Review Notice" in all_text

    def test_render_turn_docx_adds_footer_notice_on_warn(self) -> None:
        raw = render_turn_docx({
            "question": "Governance brief",
            "route": "code",
            "narrative": "Our process delivers real-world impact across holdings.",
        })
        doc = Document(io.BytesIO(raw))
        all_text = "\n".join(p.text for p in doc.paragraphs)
        assert "Disclosure Language Review Notice" in all_text
        assert "real-world impact" in all_text

    def test_export_turn_docx_endpoint_returns_422_on_block(self) -> None:
        principal = Principal(user_id="tester", name="Tester", role="analyst")
        blocked_req = TurnExportRequest(
            question="Governance update",
            route="code",
            narrative="We coordinated our voting with other investors before the AGM.",
        )
        with pytest.raises(HTTPException) as exc_info:
            export_turn("docx", blocked_req, principal)
        assert exc_info.value.status_code == 422
        assert exc_info.value.detail["scan"]["has_block"] is True

        ok_req = TurnExportRequest(
            question="Governance update",
            route="code",
            narrative="We coordinated our voting with other investors before the AGM.",
            allow_blocked=True,
        )
        ok = export_turn("docx", ok_req, principal)
        assert ok.media_type == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


class TestPresentationAndDraftingSurfaces:
    def test_reporting_lint_flags_disclosure_wording_on_slides(self) -> None:
        deck = Deck(
            title="Stewardship Review",
            slides=[
                SlideContent(
                    index=0,
                    layout="title",
                    headline="Stewardship Review",
                    slots={"title": "Stewardship Review", "subtitle": "Q2 2026"},
                ),
                SlideContent(
                    index=1,
                    layout="bullet_list",
                    headline="Following our engagement, the issuer changed its board",
                    slots={
                        "bullets": [
                            "We always vote against dual-class shares.",
                            "Separately, the issuer published its 2026 proxy statement.",
                        ]
                    },
                ),
            ],
        )
        req = ReportRequest(title="Stewardship Review", qualitative_notes="")
        findings = [f for f in lint_deck(deck, req) if f.rule == "disclosure_wording"]
        assert len(findings) == 2
        assert any("BLOCK" in f.message for f in findings)
        assert any("WARN" in f.message for f in findings)

    def test_stewardiq_drafting_prompts_and_checker(self) -> None:
        assert PROMPT_GUARD_RULES in _LETTER_SYSTEM
        assert PROMPT_GUARD_RULES in _TALKING_POINTS_SYSTEM
        assert PROMPT_GUARD_RULES in _SUMMARY_SYSTEM

        letter = OutreachLetterDraft(
            subject="Board independence",
            body="We instructed management to split the Chair and CEO roles.",
            recommended_recipient="Chair of the Board",
        )
        assert check_draft_disclosure(letter).has_warn is True

        tp = MeetingTalkingPoints(
            objectives=["Discuss board refreshment"],
            points=["Following our engagement, please confirm your timeline."],
        )
        assert check_draft_disclosure(tp).has_block is True

        summary = MeetingSummaryDraft(
            summary="Management shared off-the-record board feedback on divestments.",
            commitments_identified=["Publish report by Q4"],
            follow_up_actions=["Review public filing"],
        )
        assert check_draft_disclosure(summary).has_block is True


class _FakeRewriteLLM:
    def __init__(self, response_text: str | Exception) -> None:
        self.response_text = response_text
        self.calls: list[dict] = []

    async def complete_structured(self, *, system: str, prompt: str, output_model):
        from arp.platform.llm.base import LLMUsage

        self.calls.append({"system": system, "prompt": prompt, "output_model": output_model})
        if isinstance(self.response_text, Exception):
            raise self.response_text
        return output_model(narrative=self.response_text), LLMUsage(
            input_tokens=120, output_tokens=60, model="claude-sonnet-4-5"
        )


class TestQuantLoopDisclosureAutoRewrite:
    def test_quant_system_embeds_disclosure_rules(self) -> None:
        from arp.agent.quant_loop import QUANT_SYSTEM

        assert PROMPT_GUARD_RULES in QUANT_SYSTEM

    @pytest.mark.asyncio
    async def test_clean_narrative_skips_llm(self) -> None:
        from arp.agent.quant_loop import _maybe_rewrite_disclosure
        from arp.config import Settings

        settings = Settings()
        llm = _FakeRewriteLLM("unused")
        end = {
            "status": "done",
            "final_artifact_id": "a1",
            "narrative": "We raised board independence in Q1 2026. Separately, the company appointed a lead director.",
            "narrative_unverified": [],
        }
        out, cost = await _maybe_rewrite_disclosure(settings, end, {"a1": {"payload_json": []}}, 0.01, 1.0, llm)
        assert out == end
        assert cost == 0.0
        assert llm.calls == []

    @pytest.mark.asyncio
    async def test_blocked_narrative_is_rewritten_and_numbers_reverified(self) -> None:
        from arp.agent.quant_loop import NarrativeRewrite, _maybe_rewrite_disclosure
        from arp.config import Settings

        settings = Settings()
        safe = (
            "We raised dual-class voting during our 2026 meeting and cast 18 against votes. "
            "Separately, in 2026 the company announced a governance review."
        )
        llm = _FakeRewriteLLM(safe)
        end = {
            "status": "done",
            "final_artifact_id": "a1",
            "narrative": "Following our engagement, the company announced a governance review after 18 against votes.",
            "narrative_unverified": [],
        }
        artifacts = {"a1": {"payload_json": {"against_votes": 18}}}
        out, cost = await _maybe_rewrite_disclosure(settings, end, artifacts, 0.01, 1.0, llm)

        assert len(llm.calls) == 1
        assert llm.calls[0]["output_model"] is NarrativeRewrite
        assert "Following our engagement" in llm.calls[0]["prompt"]
        assert out["narrative"] == safe
        assert out["narrative_unverified"] == []
        assert out["disclosure_rewritten"] is True
        assert cost > 0.0

    @pytest.mark.asyncio
    async def test_rewrite_rejects_still_blocked_output_and_handles_errors(self) -> None:
        from arp.agent.quant_loop import _maybe_rewrite_disclosure
        from arp.config import Settings

        settings = Settings()
        orig = {
            "status": "done",
            "final_artifact_id": "a1",
            "narrative": "Following our engagement, the board acted.",
            "narrative_unverified": [],
        }
        still_bad = _FakeRewriteLLM("After we engaged with the board, the board acted.")
        out, cost = await _maybe_rewrite_disclosure(settings, orig, {"a1": {"payload_json": {}}}, 0.01, 1.0, still_bad)
        assert out["narrative"] == orig["narrative"]
        assert "disclosure_rewritten" not in out
        assert cost > 0.0

        failing = _FakeRewriteLLM(RuntimeError("upstream timeout"))
        out2, cost2 = await _maybe_rewrite_disclosure(settings, orig, {"a1": {"payload_json": {}}}, 0.01, 1.0, failing)
        assert out2 == orig
        assert cost2 == 0.0

    @pytest.mark.asyncio
    async def test_rewrite_respects_budget_cap_and_standins(self, tmp_path) -> None:
        from arp.agent.quant_loop import _maybe_rewrite_disclosure
        from arp.config import Settings

        orig = {
            "status": "done",
            "final_artifact_id": "a1",
            "narrative": "Following our engagement, the board acted.",
            "narrative_unverified": [],
        }
        llm = _FakeRewriteLLM("Safe rewrite.")
        # Cost cap already reached
        out, cost = await _maybe_rewrite_disclosure(Settings(), orig, {}, 1.0, 1.0, llm)
        assert out == orig and cost == 0.0 and llm.calls == []
        # Stand-ins mode active
        out2, cost2 = await _maybe_rewrite_disclosure(Settings(standins_dir=tmp_path), orig, {}, 0.0, 1.0, llm)
        assert out2 == orig and cost2 == 0.0 and llm.calls == []
