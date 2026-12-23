"""StewardIQ semantic layer extension tests: portfolio coverage, votes (summary-first + overrides + links),
FIR VOICE external/internal_audit reporting gate, and hybrid policy + document grounding."""
from __future__ import annotations

import re
from typing import Any

import pytest
from fastapi.testclient import TestClient

from arp.api.auth import Principal, current_user
from arp.api.main import app
from arp.domains.stewardiq.semantic import (
    _clip,
    _matches_query,
    _parse_date_bound,
    _snippet,
    _summarize_votes,
)
from arp.platform.semantic import openapi_sdk, registry
from arp.platform.semantic import query_engine as qe
from arp.platform.semantic.ports import CompanyInfo, HoldingRow

AAPL_UUID = "11111111-1111-1111-1111-111111111111"
META_UUID = "22222222-2222-2222-2222-222222222222"
MSFT_UUID = "33333333-3333-3333-3333-333333333333"


class _FakeResolver:
    _INFO = {
        AAPL_UUID: CompanyInfo(AAPL_UUID, "Apple Inc.", "US", "Technology", False),
        META_UUID: CompanyInfo(META_UUID, "Meta Platforms", "US", "Technology", True),
        MSFT_UUID: CompanyInfo(MSFT_UUID, "Microsoft Corp.", "US", "Technology", False),
    }

    def search(self, query: str, kind: str, limit: int):
        return []

    def resolve_refs(self, refs: list[str]) -> dict[str, str | None]:
        return {r: r if r in self._INFO else None for r in refs}

    def describe(self, company_uuids: list[str]) -> dict[str, CompanyInfo]:
        return {c: self._INFO[c] for c in company_uuids if c in self._INFO}

    def restricted(self, company_uuids: list[str]) -> list[str]:
        return sorted(c for c in company_uuids if c in self._INFO and self._INFO[c].is_restricted)

    def bridge_company_keys(self, company_uuids: list[str]) -> dict[str, list[str]]:
        return {}


class _FakeHoldings:
    def portfolio_ids(self) -> list[str]:
        return ["global_core"]

    def holdings(self, portfolio_ids: list[str], as_of: str | None) -> list[HoldingRow]:
        return [
            HoldingRow("global_core", "S1", "2026-12-01", 500.0, AAPL_UUID, {"sector": "Technology"}),
            HoldingRow("global_core", "S2", "2026-12-01", 300.0, META_UUID, {"sector": "Technology"}),
            HoldingRow("global_core", "S3", "2026-12-01", 200.0, MSFT_UUID, {"sector": "Technology"}),
        ]

    def weighted_average(self, holdings, values):
        return None

    def financed_emissions(self, holdings, allowed_tiers):
        return {}


class _FakeStewardship:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def engagements(
        self, company_uuids, *, status, theme, include_commitments, include_votes,
        date_from=None, date_to=None, include_activities=False, include_transitions=False,
        voice_eligible_only=False, limit=200,
    ):
        self.calls.append(("engagements", {
            "company_uuids": company_uuids, "status": status, "theme": theme,
            "date_from": date_from, "date_to": date_to,
            "include_activities": include_activities, "include_transitions": include_transitions,
            "voice_eligible_only": voice_eligible_only, "limit": limit,
        }))
        rows = [
            {
                "engagement_id": "eng_meta_gov", "company_id": META_UUID, "stw_company_id": "stw_meta",
                "company_name": "Meta Platforms", "theme": "Governance", "fir_theme": "Corporate Governance",
                "rationale": "Dual-class voting structure and AI board oversight",
                "status": "open", "severity": "high", "interaction_class": "Engagement", "voice_eligible": True,
                "collaboration_mode": "bilateral", "coalition_role": None,
                "milestone_stage": "M2", "escalation_stage": "E1", "started_at": "2026-02-10T00:00:00+00:00",
                "objectives": [{"objective_id": "obj_1", "description": "Independent AI risk committee",
                                "status": "open", "target_date": "2026-12-31", "milestone_progress_pct": 50.0}],
                "commitments": [], "vote_meetings": [],
                "activities": [{"activity_id": "act_1", "activity_date": "2026-04-15", "type": "meeting",
                                "company_receptiveness": "constructive",
                                "summary": "Board secretary acknowledged dual-class concern; committed to AI charter review."}]
                if include_activities else [],
                "transitions": [{"transition_id": "tr_1", "kind": "milestone", "stage": "M2",
                                 "changed_at": "2026-05-01T00:00:00+00:00", "reason": "Published AI oversight charter"}]
                if include_transitions else [],
            },
        ]
        if company_uuids is not None:
            rows = [r for r in rows if r["company_id"] in set(company_uuids)]
        return rows, []

    def votes(
        self, company_uuids, *, date_from=None, date_to=None, category=None,
        against_management_only=False, overrides_only=False, summary_only=False, limit=200,
    ):
        self.calls.append(("votes", {
            "company_uuids": company_uuids, "category": category,
            "against_management_only": against_management_only, "overrides_only": overrides_only,
            "summary_only": summary_only, "limit": limit,
        }))
        all_rows = [
            {
                "meeting_id": "mtg_meta_2026", "meeting_date": "2026-05-28T00:00:00+00:00", "meeting_type": "AGM",
                "company_id": META_UUID, "stw_company_id": "stw_meta", "issuer_name": "Meta Platforms",
                "item_id": "item_1", "item_number": "4", "description": "Recapitalization: One Share One Vote",
                "categories": ["Governance", "Shareholder Rights"], "proponent": "Shareholder",
                "management_recommendation": "AGAINST", "vote": "FOR", "against_management": True,
                "rationale": "House policy supports equal voting rights and opposes dual-class structures.",
                "policy_direction": "FOR", "final_direction": "FOR", "override_reason": None,
                "linked_objectives": [{"objective_id": "obj_1", "link_type": "escalation", "link_note": "Linked to governance engagement"}],
            },
            {
                "meeting_id": "mtg_aapl_2026", "meeting_date": "2026-03-04T00:00:00+00:00", "meeting_type": "AGM",
                "company_id": AAPL_UUID, "stw_company_id": "stw_aapl", "issuer_name": "Apple Inc.",
                "item_id": "item_2", "item_number": "2", "description": "Advisory Vote on Executive Compensation",
                "categories": ["Compensation"], "proponent": "Management",
                "management_recommendation": "FOR", "vote": "AGAINST", "against_management": True,
                "rationale": "Overrode default FOR due to retention grant structure.",
                "policy_direction": "FOR", "final_direction": "AGAINST",
                "override_reason": "Excessive non-performance-linked retention equity.",
                "linked_objectives": [],
            },
        ]
        rows = all_rows
        if company_uuids is not None:
            rows = [r for r in rows if r["company_id"] in set(company_uuids)]
        if against_management_only:
            rows = [r for r in rows if r["against_management"]]
        if overrides_only:
            rows = [r for r in rows if r["override_reason"]]
        summary = _summarize_votes(rows)
        return {
            "summary": summary, "total_matching": len(rows),
            "truncated": (not summary_only) and len(rows) > limit,
            "rows": [] if summary_only else rows[:limit], "unmapped_keys": [],
        }

    def voice_ledger(
        self, company_uuids, *, audience="external", theme=None, category=None,
        min_level=None, include_assessments=True, limit=200,
    ):
        held = audience == "external"
        return {
            "audience": audience,
            "view": "v_voice_layer_a_external" if held else "v_voice_layer_a_internal_audit",
            "total_matching": 1, "truncated": False,
            "masked_l3_count": 1 if held else 0, "excluded_dialogues_count": 2,
            "rows": [{
                "case_id": "eng_meta_gov", "objective_id": "obj_1", "company_id_canonical": META_UUID,
                "issuer_name": "Meta Platforms", "derived_voice_category": "Governance",
                "reportable_influence_level": None if held else 3,
                "reporting_gate_status": "HELD - PENDING VALIDATION" if held else "INTERNAL AUDIT",
                "latest_assessment": {
                    "assessment_id": "asm_1", "influence_level": None if held else 3,
                    "verifiable_outcomes": "WITHHELD (pending independent VOICE validation)" if held else "AI risk charter published",
                },
            }],
        }

    def policy(self, query=None, *, programme_id=None, sector_code=None, pillar=None, include_documents=True, doc_limit=10):
        return {
            "programmes": [{"programme_id": "gov_tech", "label": "Big Tech Governance", "fir_theme": "Corporate Governance"}],
            "expectations": [{"expectation_id": "exp_1", "programme_id": "gov_tech", "title": "One Share One Vote",
                              "expectation_rule": "Vote FOR recapitalization proposals removing dual-class super-voting shares."}],
            "objective_library": [{"library_code": "GOV-01", "esg_pillar": "G", "esg_theme": "Shareholder Rights",
                                   "default_expectation": "Eliminate unequal voting rights."}],
            "sector_material_risks": [{"sector_risk_id": "sr_1", "sector_code": "Technology", "risk_pillar": "G",
                                       "risk_title": "Dual-class share structures & AI governance", "materiality_level": "high"}],
            "rfp_library_entries": [{"id": 101, "question": "What is our stance on shareholder rights?",
                                     "answer": "We strongly support the one share, one vote principle.",
                                     "source_file": "AM Stewardship Statement", "source_location": "Shareholder Rights",
                                     "approved_on": "2026-01-15", "review_by": "2027-01-15", "stale": False}],
            "document_passages": [{"source": "document_chunk", "doc_id": "policy_2026", "doc_type": "policy",
                                   "heading": "Section 4.2 Dual-Class Shares", "page": 14,
                                   "text": "We consistently vote against unequal voting structures at mega-cap tech issuers.",
                                   "rank": 0.92}] if include_documents else [],
        }

    def open_counts(self, company_uuids, metric_id):
        return {}


@pytest.fixture
def wired_stewardship(monkeypatch):
    fake = _FakeStewardship()
    existing = dict(registry._adapters or {})
    existing.update({
        "EntityResolver": _FakeResolver(),
        "HoldingsSource": _FakeHoldings(),
        "StewardshipSource": fake,
    })
    monkeypatch.setattr(registry, "_adapters", existing)
    return fake


def _principal(*roles: str) -> Principal:
    return Principal(user_id="u1", name="Alice", role="analyst", roles=frozenset(roles))


def test_portfolio_scoped_engagements_compute_coverage_and_enforce_holdings_grant(wired_stewardship):
    with pytest.raises(qe.SemanticAccessError, match="holdings_reader"):
        qe.query_stewardship(qe.QueryStewardshipRequest(portfolio_id="global_core"), _principal())

    res = qe.query_stewardship(
        qe.QueryStewardshipRequest(
            portfolio_id="global_core", include_activities=True, include_transitions=True,
            voice_eligible_only=True, date_from="2026-01-01", date_to="2026-12-31",
        ),
        _principal("holdings_reader"),
    )
    assert len(res.rows) == 1
    assert res.rows[0].activities[0]["company_receptiveness"] == "constructive"
    assert res.rows[0].transitions[0]["stage"] == "M2"
    assert res.portfolio_coverage is not None
    assert res.portfolio_coverage.total_company_count == 3
    assert res.portfolio_coverage.engaged_company_count == 1
    assert res.portfolio_coverage.engaged_weight_pct == 30.0
    assert [c["company_name"] for c in res.portfolio_coverage.unengaged_top_companies] == [
        "Apple Inc.", "Microsoft Corp.",
    ]
    assert META_UUID in res.provenance.restricted_issuers


def test_query_votes_summary_first_and_override_filtering(wired_stewardship):
    summary_res = qe.query_votes(
        qe.QueryVotesRequest(portfolio_id="global_core", summary_only=True),
        _principal("holdings_reader"),
    )
    assert summary_res.rows == []
    assert summary_res.total_matching == 2
    assert summary_res.truncated is False
    assert summary_res.summary.against_management_count == 2
    assert summary_res.summary.override_count == 1
    assert summary_res.summary.linked_to_engagement_count == 1

    override_res = qe.query_votes(
        qe.QueryVotesRequest(company_ids=[AAPL_UUID, META_UUID], overrides_only=True),
        _principal(),
    )
    assert len(override_res.rows) == 1
    assert override_res.rows[0].issuer_name == "Apple Inc."
    assert override_res.rows[0].override_reason == "Excessive non-performance-linked retention equity."


def test_query_voice_ledger_enforces_external_masking_vs_internal_audit(wired_stewardship):
    ext = qe.query_voice_ledger(qe.QueryVoiceLedgerRequest(audience="external"), _principal())
    assert ext.view == "v_voice_layer_a_external"
    assert ext.masked_l3_count == 1
    assert ext.rows[0]["reportable_influence_level"] is None
    assert "WITHHELD" in ext.rows[0]["latest_assessment"]["verifiable_outcomes"]

    audit = qe.query_voice_ledger(qe.QueryVoiceLedgerRequest(audience="internal_audit"), _principal())
    assert audit.view == "v_voice_layer_a_internal_audit"
    assert audit.masked_l3_count == 0
    assert audit.rows[0]["reportable_influence_level"] == 3


def test_query_stewardship_policy_returns_hybrid_structured_and_document_passages(wired_stewardship):
    res = qe.query_stewardship_policy(
        qe.QueryStewardshipPolicyRequest(query="dual-class governance", sector_code="Technology", include_documents=True),
        _principal(),
    )
    assert res.programmes[0]["programme_id"] == "gov_tech"
    assert res.expectations[0]["title"] == "One Share One Vote"
    assert res.sector_material_risks[0]["sector_code"] == "Technology"
    assert res.rfp_library_entries[0]["source_file"] == "AM Stewardship Statement"
    assert res.document_passages[0]["doc_id"] == "policy_2026"
    assert res.document_passages[0]["page"] == 14


def test_semantic_routes_and_am_sdk_expose_new_stewardiq_primitives(wired_stewardship):
    app.dependency_overrides[current_user] = lambda: _principal("holdings_reader")
    try:
        client = TestClient(app)
        assert client.post("/api/semantic/query/votes", json={"summary_only": True}).status_code == 200
        assert client.post("/api/semantic/query/voice-ledger", json={"audience": "external"}).status_code == 200
        r_pol = client.post("/api/semantic/query/stewardship-policy", json={"query": "dual-class"})
        assert r_pol.status_code == 200
        assert len(r_pol.json()["document_passages"]) == 1
    finally:
        app.dependency_overrides.pop(current_user, None)

    sdk = openapi_sdk.build_artifacts(app.openapi())["am_sdk"]
    for op in ("def query_votes(", "def query_voice_ledger(", "def query_stewardship_policy("):
        assert op in sdk


def test_stewardship_semantic_pure_helpers():
    assert _clip("short", 10) == "short"
    assert _clip("a" * 20, 10) == "aaaaaaaaa…"
    assert _parse_date_bound("2026-05-01").isoformat().startswith("2026-05-01T00:00:00")
    assert _parse_date_bound("2026-05-01", end_of_day=True).isoformat().startswith("2026-05-01T23:59:59")
    assert _matches_query("dual class", "Dual-class share structure") is True
    assert _matches_query("dual climate", "Dual-class share structure") is False
    assert "dual-class" in _snippet("Intro text. Our policy opposes dual-class voting shares at tech firms.", "dual-class")


class _FakeExecResult:
    def __init__(self, cols, data):
        self._cols, self._data = cols, data

    def keys(self):
        return self._cols

    def fetchall(self):
        return self._data

    def all(self):
        return self._data

    def scalar(self):
        return self._data

    def __iter__(self):
        return iter(self._data)


def _make_fake_stewardship_session():
    from datetime import UTC, date, datetime
    from decimal import Decimal
    from types import SimpleNamespace

    now = datetime(2026, 6, 15, 12, 0, tzinfo=UTC)
    table_map = {
        "stw_engagements": [SimpleNamespace(
            engagement_id="e1", company_id="stw_meta", theme="Governance", fir_theme="Corporate Governance",
            rationale="Dual-class oversight", status="open", severity="high", interaction_class="Engagement",
            voice_eligible=True, collaboration_mode="Individual", coalition_role=None,
            milestone_stage="M2", escalation_stage="E1", started_at=now,
        )],
        "stw_objectives": [SimpleNamespace(
            objective_id="o1", engagement_id="e1", description="AI risk committee", status="open",
            target_date="2026-12-31", esg_theme="Governance", current_milestone="M2",
            milestone_progress_pct=Decimal("50.00"), outcome=None,
        )],
        "stw_commitments": [SimpleNamespace(
            commitment_id="c1", engagement_id="e1", text="Publish charter", status="open",
            target_date="2026-09-30", evidence="Proxy p.18",
        )],
        "stw_activities": [SimpleNamespace(
            activity_id="a1", engagement_id="e1", objective_id="o1", occurred_at=now, activity_date=date(2026, 4, 20),
            type="meeting", channel="1-on-1 Meeting", company_counterparty_level="Lead Independent Director",
            company_receptiveness="High - Constructive", e6_interaction_type="informational", summary="Constructive call",
        )],
        "stw_transitions": [SimpleNamespace(
            transition_id="t1", engagement_id="e1", kind="milestone", stage="M2",
            changed_at=now, decided_by="alice", reason="Charter draft",
        )],
        "vote_meetings": [SimpleNamespace(
            meeting_id="m1", company_id="stw_meta", company_uuid=META_UUID,
            issuer_name="Meta Platforms", meeting_date=now, meeting_type="AGM", source="vds",
        )],
        "vote_items": [SimpleNamespace(
            item_id="i1", meeting_id="m1", item_number="4", description="One Share One Vote",
            categories=["Governance"], proponent="Shareholder", management_recommendation="AGAINST",
        )],
        "vote_decisions": [SimpleNamespace(
            item_id="i1", vote="FOR", against_management=True, rationale="Equal voting rights",
        )],
        "vote_recommendations": [SimpleNamespace(
            item_id="i1", policy_direction="FOR", final_direction="AGAINST", override_reason="Override",
        )],
        "stw_objective_vote_links": [SimpleNamespace(
            objective_id="o1", vote_item_id="i1", link_type="conditional_warning", link_note="Linked",
        )],
        "stw_evidence_assessments": [SimpleNamespace(
            assessment_id="asm1", objective_id="o1", assessment_date=date(2026, 6, 1), influence_level=3,
            validation_status="Pending Review", validator_name=None,
            verifiable_outcomes="Draft charter", influence_rationale="Aligned",
        )],
        "stw_programmes": [SimpleNamespace(
            programme_id="p1", label="Big Tech Gov", description="Governance", fir_theme="Governance",
        )],
        "stw_programme_expectations": [SimpleNamespace(
            expectation_id="exp1", programme_id="p1", library_code="L1", title="One Share One Vote",
            expectation_rule="Support equal voting rights", ambition_level="Strategic", linked_field_id=None,
        )],
        "stw_objective_library": [SimpleNamespace(
            library_code="L1", esg_pillar="Governance", esg_theme="Rights",
            default_ambition="Strategic", default_expectation="Equal voting",
        )],
        "stw_sector_material_risks": [SimpleNamespace(
            sector_risk_id="sr1", sector_code="Technology", risk_pillar="Governance",
            risk_title="Dual-class shares", materiality_level="High", rationale="Control", policy_version="2026",
        )],
        "rfp_library_entries": [SimpleNamespace(
            id=1, question="Stance on dual-class?", answer="One share one vote.", tags=["governance"],
            source_file="AM Stewardship Statement", source_location="S4",
            approved_on=date(2026, 1, 1), review_by=date(2027, 1, 1),
        )],
        "vote_documents": [SimpleNamespace(
            document_id="vd1", title="Proxy Policy", form="POLICY", text="Policy opposes dual-class shares.",
        )],
    }
    chunk = SimpleNamespace(chunk_id="ch1", doc_id="d1", doc_type="policy", page=4, text="Dual-class policy text")

    class _FakeSession:
        def execute(self, stmt):
            sql = str(stmt)
            if "stw_companies" in sql:
                return _FakeExecResult(["company_id", "name", "company_uuid"], [("stw_meta", "Meta Platforms", META_UUID)])
            if "v_voice_layer_a_" in sql:
                return _FakeExecResult(
                    ["case_id", "company_id", "objective_id", "esg_theme", "derived_voice_category",
                     "reportable_influence_level", "reporting_gate_status"],
                    [("e1", META_UUID, "o1", "Governance", "Governance", None, "HELD - PENDING VALIDATION")],
                )
            if "NOT voice_eligible" in sql:
                return _FakeExecResult(["count"], 2)
            if "document_chunks" in sql:
                return _FakeExecResult(["chunk", "heading", "rank"], [(chunk, "Dual-Class", 0.9)])
            return self.scalars(stmt)

        def scalars(self, stmt):
            sql = str(stmt)
            for tbl, val in table_map.items():
                if re.search(r"FROM (\w+)", sql).group(1) == tbl:  # the table read, not the one of a subquery
                    return _FakeExecResult([], val)
            return _FakeExecResult([], [])

    return _FakeSession()


def test_postgres_stewardship_source_coverage(monkeypatch):
    from contextlib import contextmanager

    from arp.domains.stewardiq import semantic as stw_sem

    session = _make_fake_stewardship_session()

    @contextmanager
    def _fake_tx(_dsn=None):
        yield session

    monkeypatch.setattr(stw_sem, "transaction", _fake_tx)
    src = stw_sem.PostgresStewardshipSource("postgresql://fake")

    rows, unmapped = src.engagements(
        [META_UUID], status="open", theme="Governance", include_commitments=True, include_votes=True,
        date_from="2026-01-01", date_to="2026-12-31", include_activities=True, include_transitions=True,
        voice_eligible_only=True, limit=50,
    )
    assert len(rows) == 1 and not unmapped and rows[0]["activities"][0]["activity_id"] == "a1"

    votes_res = src.votes(
        [META_UUID], date_from="2026-01-01", date_to="2026-12-31", category="Governance",
        against_management_only=True, overrides_only=True, summary_only=False, limit=10,
    )
    assert votes_res["summary"]["override_count"] == 1 and votes_res["rows"][0]["linked_objectives"][0]["objective_id"] == "o1"
    assert src.votes(["99999999-9999-9999-9999-999999999999"])["total_matching"] == 0

    vl = src.voice_ledger([META_UUID], audience="external", theme="Governance", category="Governance")
    assert vl["masked_l3_count"] == 1 and "WITHHELD" in vl["rows"][0]["latest_assessment"]["verifiable_outcomes"]

    pol = src.policy("dual-class", programme_id="p1", sector_code="Technology", pillar="Governance", include_documents=True)
    assert len(pol["rfp_library_entries"]) == 1 and len(pol["document_passages"]) == 2

