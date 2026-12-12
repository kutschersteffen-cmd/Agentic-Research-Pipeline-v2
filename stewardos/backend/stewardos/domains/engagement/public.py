"""Engagement domain public facade.

Covers:
1. Target company selection & prioritization (with sector/status/score filters)
2. Engagement prep briefing generation (staged & citation-verified)
3. Outreach drafting & post-call documentation co-pilot (staged & human-commit)
4. Engagement milestone FSM & company KPI performance tracking
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from stewardos.core.auth import Principal
from stewardos.core.errors import NotFoundError
from stewardos.core.types import (
    ActorRole,
    AudienceScope,
    EngagementStage,
    InteractionType,
    StagedActionType,
)
from stewardos.domains.engagement.doc_copilot import extract_commitments_from_notes
from stewardos.domains.engagement.fsm import (
    ALLOWED_ENGAGEMENT_TRANSITIONS,
    validate_engagement_transition,
)
from stewardos.domains.engagement.selector import SelectionCandidate, score_engagement_targets
from stewardos.domains.engagement.universes import (
    evaluate_universe_rules,
    list_saved_universes,
    merge_saved_universes,
    save_thematic_universe,
)
from stewardos.domains.governance.public import (
    search_context_chunks,
    stage_action,
    write_audit_log,
)
from stewardos.domains.ontology.public import (
    get_issuer_aum_map,
    get_issuer_or_raise,
    get_issuer_value_chain_links,
)
from stewardos.domains.semantic.public import get_issuer_kpis
from stewardos.platform.db.models import (
    CompanyKPIObservation,
    Engagement,
    EngagementCommitment,
    EngagementInteraction,
    Issuer,
    ProxyMeeting,
    ProxyResolution,
    VoteRecommendation,
)

__all__ = [
    "evaluate_universe_rules",
    "list_saved_universes",
    "merge_saved_universes",
    "save_thematic_universe",
]


def select_target_companies(
    session: Session,
    only_unengaged: bool = False,
    sector: str | None = None,
    min_score: float = 0.0,
) -> list[dict]:
    """Deterministic target selection ranking issuers for engagement priority."""
    stmt = select(Issuer)
    if sector:
        stmt = stmt.where(Issuer.sector == sector)
    issuers = session.scalars(stmt).all()
    aum_map = get_issuer_aum_map(session)

    kpi_rows = session.scalars(
        select(CompanyKPIObservation).order_by(CompanyKPIObservation.period_end)
    ).all()
    latest_kpis: dict[tuple[str, str], float] = {}
    for row in kpi_rows:
        latest_kpis[(row.issuer_id, row.kpi_code)] = row.value_numeric

    res_rows = session.execute(
        select(ProxyMeeting.issuer_id, ProxyResolution.id)
        .join(ProxyResolution, ProxyResolution.meeting_id == ProxyMeeting.id)
        .where(ProxyResolution.is_contentious.is_(True))
    ).all()
    contentious_counts: dict[str, int] = {}
    for iid, _rid in res_rows:
        contentious_counts[iid] = contentious_counts.get(iid, 0) + 1

    active_eng_issuers = set(
        session.scalars(
            select(Engagement.issuer_id).where(Engagement.stage != EngagementStage.CLOSED.value)
        ).all()
    )

    candidates: list[SelectionCandidate] = []
    for iss in issuers:
        has_eng = iss.id in active_eng_issuers
        if only_unengaged and has_eng:
            continue
        candidates.append(
            SelectionCandidate(
                issuer_id=iss.id,
                issuer_name=iss.name,
                ticker=iss.ticker,
                sector=iss.sector,
                consolidated_aum_usd=aum_map.get(iss.id, 0.0),
                carbon_intensity=latest_kpis.get((iss.id, "carbon_intensity_tco2e_per_musd"), 50.0),
                transition_plan_score=latest_kpis.get((iss.id, "transition_plan_score"), 50.0),
                contentious_resolutions_count=contentious_counts.get(iss.id, 0),
                has_active_engagement=has_eng,
            )
        )

    ranked = score_engagement_targets(candidates)
    return [
        {
            "issuer_id": r.issuer_id,
            "issuer_name": r.issuer_name,
            "ticker": r.ticker,
            "sector": r.sector,
            "consolidated_aum_usd": r.consolidated_aum_usd,
            "priority_score": r.priority_score,
            "recommended_tier": r.recommended_tier,
            "drivers": list(r.drivers),
            "has_active_engagement": r.has_active_engagement,
        }
        for r in ranked
        if r.priority_score >= min_score
    ]


def create_engagement(
    session: Session,
    *,
    principal: Principal,
    issuer_id: str,
    theme: str,
    objective: str,
    priority_tier: str = "TIER_1",
) -> dict:
    """Human-only creation of a new active Engagement from a selected target company."""
    principal.require_human("create_engagement")
    principal.require_roles(
        ActorRole.ANALYST,
        ActorRole.HEAD_OF_STEWARDSHIP,
        action_name="create_engagement",
    )
    issuer = get_issuer_or_raise(session, issuer_id)
    today = date.today()
    eng = Engagement(
        issuer_id=issuer.id,
        theme=theme.strip(),
        objective=objective.strip(),
        stage=EngagementStage.STAGE_1_OBJECTIVE_SET.value,
        lead_analyst=principal.actor_id,
        priority_tier=priority_tier,
        opened_date=today,
        last_activity_date=today,
        escalation_triggered=False,
    )
    session.add(eng)
    session.flush()

    write_audit_log(
        session,
        action_name="CREATE_ENGAGEMENT",
        entity_type="Engagement",
        entity_id=eng.id,
        principal=principal,
        before_state=None,
        after_state={"issuer_id": issuer.id, "theme": eng.theme, "stage": eng.stage},
    )
    return {"engagement_id": eng.id, "issuer_id": issuer.id, "stage": eng.stage}


def list_engagements(session: Session, issuer_id: str | None = None) -> list[dict]:
    stmt = select(Engagement).order_by(Engagement.last_activity_date.desc())
    if issuer_id:
        stmt = stmt.where(Engagement.issuer_id == issuer_id)
    engagements = session.scalars(stmt).all()
    issuers = {i.id: i for i in session.scalars(select(Issuer)).all()}

    out: list[dict] = []
    for eng in engagements:
        interactions = session.scalars(
            select(EngagementInteraction)
            .where(EngagementInteraction.engagement_id == eng.id)
            .order_by(EngagementInteraction.interaction_date.desc())
        ).all()
        commitments = session.scalars(
            select(EngagementCommitment)
            .where(EngagementCommitment.engagement_id == eng.id)
            .order_by(EngagementCommitment.due_date)
        ).all()
        kpis = get_issuer_kpis(session, eng.issuer_id)
        iss = issuers.get(eng.issuer_id)
        curr_stage = EngagementStage(eng.stage)

        # Pull historical & current voting record from the central ledger for this issuer
        vote_rows = session.execute(
            select(ProxyMeeting, ProxyResolution, VoteRecommendation)
            .join(ProxyResolution, ProxyResolution.meeting_id == ProxyMeeting.id)
            .outerjoin(VoteRecommendation, VoteRecommendation.resolution_id == ProxyResolution.id)
            .where(ProxyMeeting.issuer_id == eng.issuer_id)
            .order_by(ProxyMeeting.fiscal_year.desc(), ProxyResolution.ballot_number)
        ).all()
        historical_votes = [
            {
                "fiscal_year": m.fiscal_year,
                "meeting_date": m.meeting_date.isoformat(),
                "meeting_status": m.status,
                "ballot_number": r.ballot_number,
                "title": r.title,
                "category": r.category,
                "proponent": r.proponent,
                "management_rec": r.management_rec,
                "final_direction": rec.final_direction if rec else "UNSET",
                "status": rec.status if rec else "PENDING",
                "triggered_rules": rec.triggered_rule_ids_json if rec else [],
            }
            for m, r, rec in vote_rows
        ]

        out.append(
            {
                "engagement_id": eng.id,
                "issuer_id": eng.issuer_id,
                "issuer_name": iss.name if iss else eng.issuer_id,
                "ticker": iss.ticker if iss else "",
                "sector": iss.sector if iss else "",
                "theme": eng.theme,
                "thematic_program": eng.thematic_program,
                "selection_rationale": eng.selection_rationale,
                "objective": eng.objective,
                "stage": eng.stage,
                "allowed_next_stages": sorted(s.value for s in ALLOWED_ENGAGEMENT_TRANSITIONS[curr_stage]),
                "lead_analyst": eng.lead_analyst,
                "priority_tier": eng.priority_tier,
                "opened_date": eng.opened_date.isoformat(),
                "last_activity_date": eng.last_activity_date.isoformat(),
                "next_scheduled_date": eng.next_scheduled_date.isoformat() if eng.next_scheduled_date else None,
                "next_scheduled_agenda": eng.next_scheduled_agenda,
                "escalation_triggered": eng.escalation_triggered,
                "kpi_series": kpis["series"],
                "historical_votes": historical_votes,
                "interactions": [
                    {
                        "id": ix.id,
                        "interaction_type": ix.interaction_type,
                        "interaction_date": ix.interaction_date.isoformat(),
                        "counterparties": ix.counterparties,
                        "summary": ix.summary,
                        "cited_chunk_ids": ix.cited_chunk_ids_json,
                        "recorded_by": ix.recorded_by,
                    }
                    for ix in interactions
                ],
                "commitments": [
                    {
                        "id": cm.id,
                        "description": cm.description,
                        "company_owner": cm.company_owner,
                        "due_date": cm.due_date.isoformat(),
                        "status": cm.status,
                        "linked_kpi_code": cm.linked_kpi_code,
                        "target_value": cm.target_value,
                        "latest_kpi_value": (
                            kpis["latest"][cm.linked_kpi_code]["value"]
                            if cm.linked_kpi_code and cm.linked_kpi_code in kpis["latest"]
                            else None
                        ),
                    }
                    for cm in commitments
                ],
            }
        )
    return out


def advance_engagement_stage(
    session: Session,
    *,
    principal: Principal,
    engagement_id: str,
    target_stage: EngagementStage,
    note: str = "",
) -> dict:
    """Human-only milestone transition with FSM validation + immutable audit log."""
    principal.require_human("advance_engagement_stage")
    principal.require_roles(
        ActorRole.ANALYST,
        ActorRole.HEAD_OF_STEWARDSHIP,
        action_name="advance_engagement_stage",
    )
    eng = session.get(Engagement, engagement_id)
    if eng is None:
        raise NotFoundError(f"Engagement '{engagement_id}' not found.")

    curr = EngagementStage(eng.stage)
    validate_engagement_transition(curr, target_stage)

    before = {"stage": eng.stage, "escalation_triggered": eng.escalation_triggered}
    eng.stage = target_stage.value
    eng.last_activity_date = date.today()
    if target_stage == EngagementStage.ESCALATED:
        eng.escalation_triggered = True
    session.flush()

    write_audit_log(
        session,
        action_name="ENGAGEMENT_STAGE_TRANSITION",
        entity_type="Engagement",
        entity_id=eng.id,
        principal=principal,
        before_state=before,
        after_state={
            "stage": eng.stage,
            "escalation_triggered": eng.escalation_triggered,
            "note": note,
        },
    )
    return {
        "engagement_id": eng.id,
        "stage": eng.stage,
        "escalation_triggered": eng.escalation_triggered,
    }


def stage_call_documentation_extraction(
    session: Session,
    *,
    principal: Principal,
    engagement_id: str,
    interaction_type: InteractionType,
    counterparties: str,
    raw_notes: str,
    audience_scope: AudienceScope = AudienceScope.PUBLIC_STEWARDSHIP,
) -> dict:
    """Post-call Documentation Co-Pilot: extract commitments and stage for analyst verification."""
    eng = session.get(Engagement, engagement_id)
    if eng is None:
        raise NotFoundError(f"Engagement '{engagement_id}' not found.")
    issuer = get_issuer_or_raise(session, eng.issuer_id)

    extracted = extract_commitments_from_notes(raw_notes)
    chunks = search_context_chunks(
        session, principal=principal, query=eng.theme, issuer_id=issuer.id, limit=2
    )
    cited_ids = [c["chunk_id"] for c in chunks]

    payload = {
        "engagement_id": eng.id,
        "issuer_id": issuer.id,
        "issuer_name": issuer.name,
        "interaction_type": interaction_type.value,
        "counterparties": counterparties,
        "summary": raw_notes.strip()[:600],
        "extracted_commitments": [asdict(c) for c in extracted],
    }
    return stage_action(
        session,
        principal=principal,
        action_type=StagedActionType.ENGAGEMENT_DOC_EXTRACTION,
        issuer_id=issuer.id,
        audience_scope=audience_scope,
        payload=payload,
        cited_chunk_ids=cited_ids,
    )


def log_engagement_interaction(
    session: Session,
    *,
    principal: Principal,
    engagement_id: str,
    interaction_type: InteractionType,
    counterparties: str,
    summary: str,
    auto_extract_commitments: bool = True,
) -> dict:
    """Human-only commit of a verified call/outreach interaction + extracted commitments."""
    principal.require_human("log_engagement_interaction")
    principal.require_roles(
        ActorRole.ANALYST,
        ActorRole.HEAD_OF_STEWARDSHIP,
        action_name="log_engagement_interaction",
    )
    eng = session.get(Engagement, engagement_id)
    if eng is None:
        raise NotFoundError(f"Engagement '{engagement_id}' not found.")

    today = date.today()
    ix = EngagementInteraction(
        engagement_id=eng.id,
        interaction_type=interaction_type.value,
        interaction_date=today,
        counterparties=counterparties.strip(),
        summary=summary.strip(),
        cited_chunk_ids_json=[],
        recorded_by=principal.actor_id,
    )
    session.add(ix)
    eng.last_activity_date = today

    created_commitments: list[dict] = []
    if auto_extract_commitments:
        for cm in extract_commitments_from_notes(summary):
            row = EngagementCommitment(
                engagement_id=eng.id,
                description=cm.description,
                company_owner=cm.company_owner,
                due_date=date.fromisoformat(cm.due_date),
                status="OPEN",
                linked_kpi_code=cm.linked_kpi_code,
                target_value=cm.target_value,
            )
            session.add(row)
            session.flush()
            created_commitments.append(
                {
                    "id": row.id,
                    "description": row.description,
                    "company_owner": row.company_owner,
                    "due_date": row.due_date.isoformat(),
                    "linked_kpi_code": row.linked_kpi_code,
                    "target_value": row.target_value,
                }
            )
    session.flush()

    write_audit_log(
        session,
        action_name="LOG_ENGAGEMENT_INTERACTION",
        entity_type="EngagementInteraction",
        entity_id=ix.id,
        principal=principal,
        before_state=None,
        after_state={
            "engagement_id": eng.id,
            "interaction_type": ix.interaction_type,
            "commitments_extracted": len(created_commitments),
        },
    )
    return {
        "interaction_id": ix.id,
        "engagement_id": eng.id,
        "commitments_created": created_commitments,
    }


def generate_gap_driven_briefing_and_outreach(
    session: Session,
    *,
    principal: Principal,
    issuer_id: str,
    stage_briefing: bool = False,
    stage_outreach: bool = False,
    audience_scope: AudienceScope = AudienceScope.PUBLIC_STEWARDSHIP,
) -> dict:
    """Synthesize a gap-driven engagement briefing from the central company ledger + derive outreach."""
    issuer = get_issuer_or_raise(session, issuer_id)
    kpis = get_issuer_kpis(session, issuer_id)
    vc_links = get_issuer_value_chain_links(session, issuer_id)
    engagements = list_engagements(session, issuer_id=issuer_id)
    chunks = search_context_chunks(
        session,
        principal=principal,
        query="transition governance compensation board emissions commitment",
        issuer_id=issuer_id,
        limit=5,
    )
    cited_ids = [c["chunk_id"] for c in chunks]

    # Compute deterministic performance gaps & follow-up agenda from central ledger
    gaps: list[dict] = []
    latest = kpis["latest"]
    if "transition_plan_score" in latest and latest["transition_plan_score"]["value"] < 60:
        val = latest["transition_plan_score"]["value"]
        gaps.append(
            {
                "area": "Transition Plan Alignment",
                "current": f"{val}/100",
                "benchmark_or_target": ">= 60/100",
                "follow_up": "Request audited medium-term decarbonization capex milestones and Scope 3 roadmap.",
            }
        )
    if "carbon_intensity_tco2e_per_musd" in latest:
        ci = latest["carbon_intensity_tco2e_per_musd"]
        if ci["peer_median"] and ci["value"] > ci["peer_median"]:
            gaps.append(
                {
                    "area": "Carbon Intensity vs Peers",
                    "current": f"{ci['value']} tCO2e/$M",
                    "benchmark_or_target": f"Peer median {ci['peer_median']:.1f} tCO2e/$M",
                    "follow_up": "Probe operational abatement levers and annual intensity reduction targets.",
                }
            )
    if "ceo_pay_vs_peer_ratio" in latest and latest["ceo_pay_vs_peer_ratio"]["value"] > 2.5:
        pr = latest["ceo_pay_vs_peer_ratio"]["value"]
        gaps.append(
            {
                "area": "Executive Remuneration Alignment",
                "current": f"{pr}x peer median",
                "benchmark_or_target": "<= 2.5x House Policy cap",
                "follow_up": "Discuss tying LTIP vesting to verified transition and governance KPIs.",
            }
        )

    # Missed/open commitments & contentious votes from ledger
    missed_commitments: list[str] = []
    against_votes: list[str] = []
    selection_reasons: list[str] = []
    for e in engagements:
        selection_reasons.append(f"[{e['thematic_program']}] {e['selection_rationale']}")
        for c in e["commitments"]:
            if c["status"] in {"MISSED", "OPEN"}:
                missed_commitments.append(f"{c['description']} (Owner: {c['company_owner']}, Due: {c['due_date']})")
        for v in e.get("historical_votes", []):
            if v["final_direction"] == "AGAINST" and v["proponent"] == "MANAGEMENT":
                rules_str = ", ".join(v["triggered_rules"]) or "Policy"
                against_votes.append(
                    f"FY{v['fiscal_year']} #{v['ballot_number']} {v['title']} (Rules: {rules_str})"
                )

    if missed_commitments:
        gaps.append(
            {
                "area": "Open / Missed Management Commitments",
                "current": f"{len(missed_commitments)} unresolved item(s)",
                "benchmark_or_target": "Full delivery on prior commitments",
                "follow_up": missed_commitments[0],
            }
        )

    gap_bullets = "\n".join(
        f"- {g['area']}: currently {g['current']} vs {g['benchmark_or_target']} — {g['follow_up']}"
        for g in gaps
    ) or "- Confirm annual progress on disclosed governance and sustainability targets."

    vote_line = (
        f"In recent proxy ballots we recommended AGAINST management on {len(against_votes)} item(s), "
        f"including: {against_votes[0]}."
        if against_votes
        else "Our recent proxy votes have been aligned with management subject to ongoing milestone delivery."
    )

    lead_reason = selection_reasons[0] if selection_reasons else issuer.sector
    derived_outreach = {
        "interaction_type": InteractionType.OUTREACH_LETTER.value,
        "subject": f"Stewardship Follow-Up & Performance Gaps — {issuer.name} ({issuer.ticker})",
        "body": (
            f"Dear {issuer.name} Investor Relations & Board Secretariat,\n\n"
            f"Following our ongoing stewardship review ({lead_reason}), "
            f"we would like to schedule a focused dialogue on the following priority performance gaps:\n\n"
            f"{gap_bullets}\n\n"
            f"{vote_line}\n\n"
            f"We welcome a call ahead of the upcoming AGM cycle to review concrete milestones and KPIs.\n\n"
            f"Kind regards,\nInvestment Stewardship Team"
        ),
    }

    briefing = {
        "issuer_id": issuer.id,
        "issuer_name": issuer.name,
        "ticker": issuer.ticker,
        "semantic_query_id": kpis["query_id"],
        "selection_rationale": selection_reasons or [f"Material holding in {issuer.sector}."],
        "value_chain_footprint": vc_links,
        "historical_engagement_summary": [
            {
                "engagement_id": e["engagement_id"],
                "thematic_program": e["thematic_program"],
                "stage": e["stage"],
                "interactions_count": len(e["interactions"]),
                "commitments_count": len(e["commitments"]),
            }
            for e in engagements
        ],
        "historical_against_votes": against_votes[:6],
        "performance_gaps": gaps,
        "derived_outreach": derived_outreach,
        "cited_chunk_ids": cited_ids,
    }

    staged_b = (
        stage_action(
            session,
            principal=principal,
            action_type=StagedActionType.ENGAGEMENT_PREP_BRIEFING,
            issuer_id=issuer.id,
            audience_scope=audience_scope,
            payload=briefing,
            cited_chunk_ids=cited_ids,
        )
        if stage_briefing
        else None
    )
    staged_o = (
        stage_action(
            session,
            principal=principal,
            action_type=StagedActionType.ENGAGEMENT_OUTREACH_DRAFT,
            issuer_id=issuer.id,
            audience_scope=audience_scope,
            payload=derived_outreach,
            cited_chunk_ids=cited_ids,
        )
        if stage_outreach
        else None
    )
    return {
        "briefing": briefing,
        "staged_briefing": staged_b,
        "staged_outreach": staged_o,
    }


def stage_engagement_prep_briefing(
    session: Session,
    *,
    principal: Principal,
    issuer_id: str,
    audience_scope: AudienceScope = AudienceScope.PUBLIC_STEWARDSHIP,
) -> dict:
    """Assemble a citation-verified Engagement Prep Briefing and place it in staged_actions."""
    issuer = get_issuer_or_raise(session, issuer_id)
    kpis = get_issuer_kpis(session, issuer_id)
    vc_links = get_issuer_value_chain_links(session, issuer_id)
    engagements = list_engagements(session, issuer_id=issuer_id)
    chunks = search_context_chunks(
        session,
        principal=principal,
        query="transition governance compensation board emissions commitment",
        issuer_id=issuer_id,
        limit=5,
    )
    cited_ids = [c["chunk_id"] for c in chunks]

    payload = {
        "issuer_id": issuer.id,
        "issuer_name": issuer.name,
        "ticker": issuer.ticker,
        "semantic_query_id": kpis["query_id"],
        "key_metrics": kpis["latest"],
        "value_chain_footprint": vc_links,
        "active_engagements": [
            {"engagement_id": e["engagement_id"], "theme": e["theme"], "stage": e["stage"]}
            for e in engagements
        ],
        "discussion_agenda": [
            f"Review progress on {e['theme']} ({e['stage']})" for e in engagements
        ]
        or [f"Establish baseline stewardship objectives with {issuer.name} IR/Board"],
        "source_excerpts": [
            {"chunk_id": c["chunk_id"], "doc_type": c["doc_type"], "page_ref": c["page_ref"]}
            for c in chunks
        ],
    }

    return stage_action(
        session,
        principal=principal,
        action_type=StagedActionType.ENGAGEMENT_PREP_BRIEFING,
        issuer_id=issuer_id,
        audience_scope=audience_scope,
        payload=payload,
        cited_chunk_ids=cited_ids,
    )


def flag_stalled_engagements(session: Session, idle_days: int = 180) -> int:
    """System-level FSM transition to mark long-idle engagements STALLED with audit trail."""
    system_actor = Principal(
        actor_id="system:stewardos-worker",
        role=ActorRole.AGENT,
        allowed_scopes=frozenset({AudienceScope.PUBLIC_STEWARDSHIP}),
    )
    flagged = 0
    for eng in session.scalars(select(Engagement)).all():
        curr = EngagementStage(eng.stage)
        if EngagementStage.STALLED not in ALLOWED_ENGAGEMENT_TRANSITIONS[curr]:
            continue
        if (date.today() - eng.last_activity_date).days >= idle_days:
            before = {"stage": eng.stage}
            eng.stage = EngagementStage.STALLED.value
            write_audit_log(
                session,
                action_name="WORKER_FLAG_STALLED",
                entity_type="Engagement",
                entity_id=eng.id,
                principal=system_actor,
                before_state=before,
                after_state={"stage": eng.stage, "idle_days": idle_days},
            )
            flagged += 1
    session.flush()
    return flagged


def stage_outreach_draft(
    session: Session,
    *,
    principal: Principal,
    issuer_id: str,
    interaction_type: InteractionType,
    topic: str,
    audience_scope: AudienceScope = AudienceScope.PUBLIC_STEWARDSHIP,
) -> dict:
    """Draft a governed outreach letter/email into staged_actions for analyst review."""
    issuer = get_issuer_or_raise(session, issuer_id)
    chunks = search_context_chunks(
        session, principal=principal, query=topic, issuer_id=issuer_id, limit=3
    )
    cited_ids = [c["chunk_id"] for c in chunks]

    payload = {
        "issuer_id": issuer.id,
        "issuer_name": issuer.name,
        "interaction_type": interaction_type.value,
        "subject": f"Active Ownership Dialogue: {topic} — {issuer.name} ({issuer.ticker})",
        "draft_body": (
            f"Dear {issuer.name} Investor Relations & Board Secretariat,\n\n"
            f"As long-term institutional stewards of {issuer.name}, we are writing regarding "
            f"{topic}. Based on our review of your recent SEC disclosures, we would welcome a "
            f"focused discussion on measurable milestones and governance oversight.\n\n"
            f"Kind regards,\nInvestment Stewardship Team"
        ),
        "cited_sources": [c["chunk_id"] for c in chunks],
    }
    return stage_action(
        session,
        principal=principal,
        action_type=StagedActionType.ENGAGEMENT_OUTREACH_DRAFT,
        issuer_id=issuer_id,
        audience_scope=audience_scope,
        payload=payload,
        cited_chunk_ids=cited_ids,
    )
