"""Stewardship lifecycle router: coverage tiers, bilateral picks, universe, and Selection Workbench lifecycle API."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from arp.api.auth import ROLE_RANK, Principal, current_user
from arp.api.deps import get_engagement_store, get_stream_store, settings_dep
from arp.api.routers._stewardship_common import normalize_coalition_role, parse_company_uuid
from arp.api.stewardship_rbac import (
    enforce_four_eyes,
    normalize_actor_id,
    require_analyst,
    requires_four_eyes_for_selection,
)
from arp.config import Settings
from arp.db.models import Company
from arp.db.session import require_dsn, transaction
from arp.stewardship.policies import PolicyStore, coverage_preview
from arp.stewardship.process import StreamStore, confirm_tiers, load_sample, tier_review
from arp.stewardship.stores.programmes_store import (
    CANONICAL_EXIT_CODES,
    PostgresProgrammeStore,
    UnknownProgramme,
)
from arp.stewardship.stores.selection_store import PostgresSelectionStore
from arp.stewardship.tiers import PickStore, TierStore, tier_contexts
from arp.stewardship.universe import HouseUniverseSetting
from arp.storage.postgres_engagement_store import PostgresEngagementStore as EngagementStore
from arp.storage.stewardship_models import StwSelectionReviewModel

router = APIRouter(prefix="/api/stewardship", tags=["stewardship"])


# --- Coverage tiers & bilateral picks ----------------------------------------


class ConfirmTiersRequest(BaseModel):
    issuer_ids: list[str] | None = None


@router.post("/tiers/confirm")
def post_confirm_tiers(
    body: ConfirmTiersRequest,
    streams: StreamStore = Depends(get_stream_store),
    engagements: EngagementStore = Depends(get_engagement_store),
    principal: Principal = Depends(current_user),
) -> dict:
    try:
        confirmed = confirm_tiers(streams.root, engagements.list_all(), principal.name, body.issuer_ids)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"confirmed": confirmed}


@router.get("/tiers")
def get_tiers(
    streams: StreamStore = Depends(get_stream_store),
    engagements: EngagementStore = Depends(get_engagement_store),
) -> dict:
    sample = load_sample()
    review = tier_review(streams.root, sample, engagements.list_all())
    names = {i["issuer_id"]: i["name"] for i in sample["issuers"]}
    picks = [{**p, "name": names.get(p["issuer_id"])} for p in PickStore(streams.root).standing()]
    return {**review, "assignments": list(TierStore(streams.root).latest().values()), "picks": picks}


class BilateralPickRequest(BaseModel):
    issuer_id: str
    reason: str


@router.post("/tiers/bilateral")
def post_bilateral_pick(
    body: BilateralPickRequest,
    streams: StreamStore = Depends(get_stream_store),
    principal: Principal = Depends(current_user),
) -> dict:
    universe = {i["issuer_id"] for i in load_sample(votes=[], alerts=[])["issuers"]}
    try:
        PickStore(streams.root).pick(body.issuer_id, body.reason, principal.name, universe)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"picked": body.issuer_id}


@router.post("/tiers/bilateral/{issuer_id}/withdraw")
def post_bilateral_withdraw(
    issuer_id: str,
    streams: StreamStore = Depends(get_stream_store),
    principal: Principal = Depends(current_user),
) -> dict:
    try:
        PickStore(streams.root).withdraw(issuer_id, principal.name)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"withdrawn": issuer_id}


# --- Universe, decision inputs & coverage studio -----------------------------


class UniverseRequest(BaseModel):
    source: Literal["sample", "portfolio"]


@router.get("/universe")
def get_universe(streams: StreamStore = Depends(get_stream_store)) -> dict:
    sample = load_sample(votes=[], alerts=[])
    return {**HouseUniverseSetting(streams.root).get(), "issuers": len(sample["issuers"]), "note": sample.get("note")}


@router.put("/universe")
def put_universe(
    body: UniverseRequest,
    streams: StreamStore = Depends(get_stream_store),
    principal: Principal = Depends(current_user),
) -> dict:
    try:
        HouseUniverseSetting(streams.root).set(body.source, principal.name)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return get_universe(streams)


@router.get("/decision-inputs")
def decision_inputs() -> dict:
    issuer_ids = {i["issuer_id"] for i in load_sample()["issuers"]}
    return {"in_scope": len(issuer_ids), "published": []}


@router.get("/studio/coverage/inputs")
def coverage_inputs(engagements: EngagementStore = Depends(get_engagement_store)) -> dict:
    return {"contexts": tier_contexts(load_sample(), engagements.list_all())}


class CoveragePreviewRequest(BaseModel):
    graph: dict


@router.post("/studio/coverage/preview")
def post_coverage_preview(
    body: CoveragePreviewRequest,
    streams: StreamStore = Depends(get_stream_store),
    engagements: EngagementStore = Depends(get_engagement_store),
) -> dict:
    try:
        return coverage_preview(
            body.graph,
            PolicyStore(streams.root).active("coverage_rules"),
            load_sample(),
            engagements.list_all(),
        )
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(422, f"The coverage rules do not run: {exc}") from exc


# --- StewardIQ M1/M3: Selection Workbench Lifecycle API ----------------------


class LifecycleActionItem(BaseModel):
    programme_id: str
    action: Literal["INCLUDE", "CONTINUE", "TERMINATE", "DECLINE_MONITOR"]
    tier: Literal["bilateral", "letter", "monitor"] | None = None
    exit_reason_code: str | None = None
    non_selection_rationale: str | None = None
    promoted_expectation_ids: list[str] = Field(default_factory=list)
    citation_ids: list[str] = Field(default_factory=list)
    escalation_step: int | None = None


class StageLifecycleRequest(BaseModel):
    actions: list[LifecycleActionItem]
    review_type: Literal["initial_inclusion", "periodic_continuation", "ad_hoc_trigger", "termination_review"] = "initial_inclusion"
    proposed_tier: Literal["bilateral", "letter", "monitor"] = "letter"
    interaction_class: Literal["Engagement", "Dialogue"] = "Engagement"
    coalition_role: str = "N/A (Individual)"
    exposure_eur_snapshot: float = 0.0
    policy_version: str = "v0"
    rationale_memo: str = ""
    overlay_conflict_flags: list[dict] = Field(default_factory=list)


class RatifyLifecycleRequest(BaseModel):
    actions: list[LifecycleActionItem] | None = None
    proposed_tier: Literal["bilateral", "letter", "monitor"] | None = None
    interaction_class: Literal["Engagement", "Dialogue"] = "Engagement"
    coalition_role: str = "N/A (Individual)"
    rationale_memo: str = ""


class BatchRatifyRequest(BaseModel):
    company_uuids: list[str]


def _validate_actions(actions: list[LifecycleActionItem], default_tier: str) -> bool:
    if not actions:
        raise HTTPException(422, "At least one lifecycle action is required")
    needs_four_eyes = False
    for item in actions:
        if item.action == "TERMINATE" and (not item.exit_reason_code or item.exit_reason_code not in CANONICAL_EXIT_CODES):
            raise HTTPException(
                422,
                f"TERMINATE requires exit_reason_code in {sorted(CANONICAL_EXIT_CODES)}",
            )
        tier = item.tier or default_tier
        if requires_four_eyes_for_selection(action=item.action, tier=tier, escalation_step=item.escalation_step):
            needs_four_eyes = True
    return needs_four_eyes


@router.put("/lifecycle/{company_uuid}/stage")
def put_stage_lifecycle(
    company_uuid: str,
    body: StageLifecycleRequest,
    settings: Settings = Depends(settings_dep),
    principal: Principal = Depends(require_analyst),
) -> dict:
    """Stage a Selection Workbench review dossier before ratification (Rule R1/R7)."""
    from arp.portfolio.monitor import compute_portfolio_monitor

    cuuid = parse_company_uuid(company_uuid)
    actor = normalize_actor_id(principal.user_id)
    role = normalize_coalition_role(body.coalition_role)
    needs_four_eyes = _validate_actions(body.actions, body.proposed_tier)
    dsn = require_dsn(settings)

    with transaction(dsn) as session:
        if session.get(Company, cuuid) is None:
            raise HTTPException(404, f"Unknown company {company_uuid}")
        from arp.storage.stewardship_models import StwClientExceptionModel

        active_client_excs = [
            {
                "exception_id": e.exception_id,
                "client_id": e.client_id,
                "kind": e.kind or e.exception_type,
                "note": e.note or "",
                "detail": dict(e.detail or e.rule_payload or {}),
            }
            for e in session.scalars(
                select(StwClientExceptionModel).where(
                    StwClientExceptionModel.company_uuid == cuuid,
                    StwClientExceptionModel.status.notin_(("closed", "resolved", "rejected")),
                )
            ).all()
        ]

    # Evaluate deterministic overlay conflict flags (Critical Hot-Spot termination / high norm violation / client overlays)
    flags: list[dict] = list(body.overlay_conflict_flags or [])
    has_terminate_or_downgrade = any(a.action == "TERMINATE" for a in body.actions) or body.proposed_tier == "monitor"
    if has_terminate_or_downgrade and active_client_excs:
        for ce in active_client_excs:
            pos = ce["detail"].get("client_position") or ce["note"] or ce["kind"]
            flags.append(
                {
                    "code": "CLIENT_OVERLAY_CONFLICT",
                    "severity": "high",
                    "client_id": ce["client_id"],
                    "exception_id": ce["exception_id"],
                    "kind": ce["kind"],
                    "message": f"Mandate '{ce['client_id']}' carries active client overlay ({pos}); termination/downgrade requires overlay review.",
                }
            )
    try:
        mon = compute_portfolio_monitor(dsn)
        issuer_row = next((r for r in mon.get("issuers", []) if r.get("company_id") == str(cuuid)), None)
    except Exception:
        issuer_row = None

    if issuer_row is not None:
        eur = float(issuer_row.get("aggregated_eur") or 0.0)
        comp = float(issuer_row.get("composite_risk_score") or 0.0)
        norm_sev = float((issuer_row.get("programme_gaps") or {}).get("norm_violations") or 0.0)
        is_hotspot = bool(issuer_row.get("is_critical_hotspot")) or (eur >= 105_000_000.0 and comp >= 72.0)
        for act in body.actions:
            if act.action == "TERMINATE" and act.programme_id == "climate" and is_hotspot:
                flags.append(
                    {
                        "code": "CRITICAL_HOTSPOT_CLIMATE_TERMINATION",
                        "severity": "high",
                        "programme_id": "climate",
                        "message": "Terminating climate engagement on a Critical Hot-Spot (>= EUR 105M & composite risk >= 72).",
                    }
                )
            if act.action == "TERMINATE" and norm_sev >= 4.0:
                flags.append(
                    {
                        "code": "SEVERE_NORM_VIOLATION_OVERLAY",
                        "severity": "high",
                        "programme_id": act.programme_id,
                        "message": "Issuer carries severe norm violation flag; termination requires escalation sign-off.",
                    }
                )

    sel_store = PostgresSelectionStore(dsn)
    review = sel_store.stage_review(
        company_uuid=cuuid,
        analyst_id=actor,
        review_type=body.review_type,
        exposure_eur_snapshot=Decimal(str(round(body.exposure_eur_snapshot, 2))),
        policy_version=body.policy_version,
        proposed_tier=body.proposed_tier,
        interaction_class=body.interaction_class,
        coalition_role=role,
        overlay_conflict_flags=flags,
        rationale_memo=body.rationale_memo,
        four_eyes_required=needs_four_eyes,
        extension_metadata={"actions": [a.model_dump() for a in body.actions]},
    )
    return {**review, "overlay_conflict_flags": flags, "actions": [a.model_dump() for a in body.actions]}


@router.delete("/lifecycle/{company_uuid}/stage")
def delete_stage_lifecycle(
    company_uuid: str,
    settings: Settings = Depends(settings_dep),
    principal: Principal = Depends(require_analyst),
) -> dict:
    """Unstage any pending Selection Workbench draft for a company without mutating live engagements (Feature F23)."""
    cuuid = parse_company_uuid(company_uuid)
    actor = normalize_actor_id(principal.user_id)
    dsn = require_dsn(settings)
    removed = 0
    with transaction(dsn) as session:
        if session.get(Company, cuuid) is None:
            raise HTTPException(404, f"Unknown company {company_uuid}")
        staged_rows = session.scalars(
            select(StwSelectionReviewModel).where(
                StwSelectionReviewModel.company_uuid == cuuid,
                StwSelectionReviewModel.review_status.in_(("Staged", "Pending_Four_Eyes", "Draft")),
            )
        ).all()
        for row in staged_rows:
            session.delete(row)
            removed += 1
    return {"company_uuid": str(cuuid), "unstaged_count": removed, "unstaged_by": actor}


def _promote_included_actions(
    session,
    *,
    cuuid,
    company_name: str,
    actions: list[LifecycleActionItem],
    tier: str,
    role: str,
    actor: str,
    now: datetime,
) -> list[str]:
    from arp.schemas.common import new_id
    from arp.storage.postgres_models import StwEngagementModel, StwObjectiveModel
    from arp.storage.stewardship_models import StwCaseProgrammeModel, StwProgrammeExpectationModel

    promoted_objectives: list[str] = []
    eng = session.scalar(
        select(StwEngagementModel).where(StwEngagementModel.company_uuid == cuuid).limit(1)
    )
    for item in actions:
        if item.action != "INCLUDE":
            continue
        collab_mode = "Individual" if role == "N/A (Individual)" else "Collaborative"
        if eng is None:
            eng = StwEngagementModel(
                engagement_id=new_id("eng"),
                source="app",
                company_uuid=cuuid,
                company_name=company_name,
                theme=item.programme_id,
                status="open",
                case_status="Active",
                coverage_tier=item.tier or tier,
                interaction_class="Engagement",
                collaboration_mode=collab_mode,
                coalition_role=role,
                current_escalation_step=1,
            )
            session.add(eng)
            session.flush()
        else:
            eng.coverage_tier = item.tier or tier
            eng.interaction_class = "Engagement"
            eng.collaboration_mode = collab_mode
            eng.coalition_role = role
        existing_link = session.scalar(
            select(StwCaseProgrammeModel).where(
                StwCaseProgrammeModel.engagement_id == eng.engagement_id,
                StwCaseProgrammeModel.programme_id == item.programme_id,
            )
        )
        if existing_link is None:
            session.add(
                StwCaseProgrammeModel(
                    engagement_id=eng.engagement_id,
                    programme_id=item.programme_id,
                    assigned_by=actor,
                    assigned_at=now,
                )
            )
        exp_ids = list(item.promoted_expectation_ids or [])
        if not exp_ids:
            obj_id = new_id("obj")
            session.add(
                StwObjectiveModel(
                    objective_id=obj_id,
                    source="app",
                    engagement_id=eng.engagement_id,
                    programme_id=item.programme_id,
                    description=f"SMART objective promoted for {item.programme_id} programme",
                    house_expectation=f"Meet house {item.programme_id} stewardship expectation",
                    status="Open",
                    objective_status="Open",
                    started_at=now,
                )
            )
            promoted_objectives.append(obj_id)
            continue
        for eid_exp in exp_ids:
            exp_row = session.get(StwProgrammeExpectationModel, eid_exp)
            obj_id = new_id("obj")
            session.add(
                StwObjectiveModel(
                    objective_id=obj_id,
                    source="app",
                    engagement_id=eng.engagement_id,
                    programme_id=item.programme_id,
                    description=exp_row.title if exp_row else f"Promoted expectation {eid_exp}",
                    house_expectation=exp_row.title if exp_row else eid_exp,
                    ambition_level=exp_row.ambition_level if exp_row else "Operational",
                    status="Open",
                    objective_status="Open",
                    started_at=now,
                    extension_metadata={"promoted_expectation_id": eid_exp},
                )
            )
            promoted_objectives.append(obj_id)
    return promoted_objectives


def _ratify_one_company(
    dsn: str,
    company_uuid_str: str,
    principal: Principal,
    body: RatifyLifecycleRequest | None = None,
) -> dict:
    cuuid = parse_company_uuid(company_uuid_str)
    actor = normalize_actor_id(principal.user_id)
    with transaction(dsn) as session:
        company = session.get(Company, cuuid)
        if company is None:
            raise HTTPException(404, f"Unknown company {company_uuid_str}")
        company_name = company.name
        staged = session.scalar(
            select(StwSelectionReviewModel)
            .where(
                StwSelectionReviewModel.company_uuid == cuuid,
                StwSelectionReviewModel.review_status.in_(("Staged", "Pending_Four_Eyes", "Draft")),
            )
            .order_by(StwSelectionReviewModel.created_at.desc())
            .limit(1)
        )
        staged_id = staged.review_id if staged else None
        staged_analyst = staged.analyst_id if staged else None
        staged_tier = staged.proposed_tier if staged else "letter"
        staged_actions_raw = (staged.extension_metadata or {}).get("actions", []) if staged else []

    if body and body.actions is not None:
        actions = body.actions
        tier = body.proposed_tier or staged_tier
        role = normalize_coalition_role(body.coalition_role)
    elif staged_actions_raw:
        actions = [LifecycleActionItem.model_validate(a) for a in staged_actions_raw]
        tier = (body.proposed_tier if body and body.proposed_tier else None) or staged_tier
        role = normalize_coalition_role(body.coalition_role if body else None)
    else:
        raise HTTPException(422, f"No staged review or actions provided for company {company_uuid_str}")

    needs_four_eyes = _validate_actions(actions, tier)
    validator_id: str | None = None
    if needs_four_eyes:
        if ROLE_RANK[principal.role] < ROLE_RANK["approver"]:
            raise HTTPException(403, "Four-eyes gate: Bilateral inclusions, terminations, and Step 2+ actions require an approver")
        validator_id = enforce_four_eyes(staged_analyst, principal, action="selection ratification") if staged_analyst is not None else actor
    else:
        validator_id = actor if staged_analyst and staged_analyst.strip().lower() != actor else None

    prog_store = PostgresProgrammeStore(dsn)
    events: list[dict] = []
    for item in actions:
        try:
            ev = prog_store.record_lifecycle_event(
                programme_id=item.programme_id,
                action=item.action,
                actor_id=staged_analyst or actor,
                validator_id=validator_id if (staged_analyst and validator_id and staged_analyst.strip().lower() != validator_id) else None,
                company_uuid=cuuid,
                company_name=company_name,
                review_id=staged_id,
                exit_reason_code=item.exit_reason_code,
                non_selection_rationale=item.non_selection_rationale,
                promoted_expectation_ids=item.promoted_expectation_ids,
                citation_ids=item.citation_ids,
                extension_metadata={"tier": item.tier or tier, "coalition_role": role},
            )
            events.append(ev)
        except UnknownProgramme as exc:
            raise HTTPException(404, f"Unknown programme {item.programme_id}") from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    now = datetime.now(UTC)
    with transaction(dsn) as session:
        if staged_id is not None:
            rev = session.get(StwSelectionReviewModel, staged_id)
            if rev is not None:
                rev.review_status = "Ratified"
                rev.ratified_by = actor
                rev.ratified_at = now
        promoted_objectives = _promote_included_actions(
            session,
            cuuid=cuuid,
            company_name=company_name,
            actions=actions,
            tier=tier,
            role=role,
            actor=actor,
            now=now,
        )

    try:
        from arp.api.routers.waiting import invalidate_waiting_cache

        invalidate_waiting_cache()
    except Exception:
        pass

    return {
        "company_uuid": str(cuuid),
        "review_id": staged_id,
        "review_status": "Ratified",
        "four_eyes_required": needs_four_eyes,
        "ratified_by": actor,
        "ratified_at": now.isoformat(),
        "promoted_objective_ids": promoted_objectives,
        "events": events,
    }


@router.post("/lifecycle/{company_uuid}/ratify")
def post_ratify_lifecycle(
    company_uuid: str,
    body: RatifyLifecycleRequest | None = None,
    settings: Settings = Depends(settings_dep),
    principal: Principal = Depends(require_analyst),
) -> dict:
    """Ratify a staged Selection Workbench review (or inline actions) under Tiered Four-Eyes RBAC."""
    return _ratify_one_company(require_dsn(settings), company_uuid, principal, body)


@router.post("/lifecycle/batch-ratify")
def post_batch_ratify_lifecycle(
    body: BatchRatifyRequest,
    settings: Settings = Depends(settings_dep),
    principal: Principal = Depends(require_analyst),
) -> dict:
    """Batch-ratify staged Selection Workbench reviews across multiple companies."""
    if not body.company_uuids:
        raise HTTPException(422, "company_uuids must not be empty")
    dsn = require_dsn(settings)
    results = [_ratify_one_company(dsn, cid, principal) for cid in body.company_uuids]
    return {"ratified_count": len(results), "results": results}


_VALID_LIFECYCLE_QUEUES = frozenset({"all", "inclusion", "continuation", "termination", "drifted", "staged"})


def _resolve_active_policy_evaluator(active_pol: dict | None) -> tuple[str, float, object | None]:
    active_policy_version = "v0"
    bilateral_thresh_eur = 105_000_000.0
    zen_decision = None
    if not active_pol:
        return active_policy_version, bilateral_thresh_eur, zen_decision
    meta = active_pol.get("extension_metadata") or {}
    active_policy_version = str(meta.get("version_label") or f"v{active_pol.get('version', 0)}")
    cfg = active_pol.get("content")
    if not isinstance(cfg, dict):
        return active_policy_version, bilateral_thresh_eur, zen_decision
    if "bilateral_aum_threshold_eur" in cfg:
        bilateral_thresh_eur = float(cfg["bilateral_aum_threshold_eur"])
    elif "aum_threshold_eur_m" in cfg:
        bilateral_thresh_eur = float(cfg["aum_threshold_eur_m"]) * 1_000_000.0
    elif "aum" in cfg:
        bilateral_thresh_eur = float(cfg["aum"]) * 1_000_000.0
    elif isinstance(cfg.get("nodes"), list) and isinstance(cfg.get("edges"), list) and cfg.get("nodes"):
        try:
            import zen

            zen_decision = zen.ZenEngine().create_decision(cfg)
        except Exception:
            zen_decision = None
    return active_policy_version, bilateral_thresh_eur, zen_decision


def _evaluate_recommended_tier(
    zen_decision,
    *,
    eur: float,
    comp_risk: float,
    walk_talk: float,
    max_gap: float,
    bilateral_thresh_eur: float,
) -> str:
    if zen_decision is not None:
        try:
            res = zen_decision.evaluate(
                {
                    "exposure_eur": eur,
                    "aum_eur": eur,
                    "aum_held_eur_m": eur / 1_000_000.0,
                    "composite_risk": comp_risk,
                    "walk_talk_gap": walk_talk,
                    "max_gap": max_gap,
                }
            )
            out_obj = res.get("result") if isinstance(res, dict) else None
            if isinstance(out_obj, dict):
                cand = out_obj.get("tier") or out_obj.get("recommended_tier") or out_obj.get("coverage_tier")
                if isinstance(cand, str) and cand.strip().lower() in ("bilateral", "letter", "monitor"):
                    return cand.strip().lower()
        except Exception:
            pass
    if eur >= bilateral_thresh_eur or (eur >= 25_000_000.0 and comp_risk >= 72.0):
        return "bilateral"
    return "letter" if (eur >= bilateral_thresh_eur * 0.35 or max_gap >= 50.0) else "monitor"


def _load_lifecycle_universe(dsn: str) -> list[dict]:
    """Load canonical issuer universe with EUR exposure, active programmes, staged reviews, and expectation gaps."""
    from sqlalchemy import text as sa_text

    from arp.portfolio.monitor import compute_portfolio_monitor
    from arp.storage.postgres_models import StwEngagementModel
    from arp.storage.stewardship_models import (
        StwCaseProgrammeModel,
        StwProgrammeLifecycleEventModel,
    )

    monitor = compute_portfolio_monitor(dsn)
    by_cid = {row["company_id"]: row for row in monitor["issuers"]}

    company_rows: list[dict] = []
    eng_by_cid: dict[str, list[dict]] = {}
    eng_id_to_cid: dict[str, str] = {}
    active_progs: dict[str, set[str]] = {}
    staged_by_cid: dict[str, dict] = {}
    active_pol: dict | None = None

    with transaction(dsn) as session:
        for co in session.scalars(select(Company).order_by(Company.name)).all():
            company_rows.append({"id": str(co.id), "name": co.name, "sector": co.sector, "country": co.country})
        for e in session.scalars(select(StwEngagementModel)).all():
            if e.company_uuid:
                cid_str = str(e.company_uuid)
                eng_by_cid.setdefault(cid_str, []).append(
                    {
                        "engagement_id": e.engagement_id,
                        "coverage_tier": e.coverage_tier,
                        "current_escalation_step": int(e.current_escalation_step or 1),
                    }
                )
                eng_id_to_cid[e.engagement_id] = cid_str
        for pl in session.scalars(select(StwCaseProgrammeModel)).all():
            cid_str = eng_id_to_cid.get(pl.engagement_id)
            if cid_str:
                active_progs.setdefault(cid_str, set()).add(pl.programme_id)
        for ev in session.scalars(
            select(StwProgrammeLifecycleEventModel).order_by(StwProgrammeLifecycleEventModel.effective_at.asc())
        ).all():
            if not ev.company_uuid:
                continue
            slot = active_progs.setdefault(str(ev.company_uuid), set())
            if ev.action in ("INCLUDE", "CONTINUE"):
                slot.add(ev.programme_id)
            elif ev.action == "TERMINATE":
                slot.discard(ev.programme_id)
        for rev in session.scalars(
            select(StwSelectionReviewModel)
            .where(StwSelectionReviewModel.review_status.in_(("Staged", "Pending_Four_Eyes", "Draft")))
            .order_by(StwSelectionReviewModel.created_at.desc())
        ).all():
            if rev.company_uuid and str(rev.company_uuid) not in staged_by_cid:
                staged_by_cid[str(rev.company_uuid)] = {
                    "review_id": rev.review_id,
                    "proposed_tier": rev.proposed_tier,
                    "review_status": rev.review_status,
                    "four_eyes_required": rev.four_eyes_required,
                    "analyst_id": rev.analyst_id,
                    "rationale_memo": rev.rationale_memo,
                    "actions": (rev.extension_metadata or {}).get("actions", []),
                }
        pol_row = session.execute(
            sa_text(
                "SELECT policy_version_id, version, content, extension_metadata FROM stw_policy_versions "
                "WHERE is_active = TRUE ORDER BY activated_at DESC NULLS LAST LIMIT 1"
            )
        ).mappings().first()
        if pol_row is not None:
            active_pol = dict(pol_row)

    active_policy_version, bilateral_thresh_eur, zen_decision = _resolve_active_policy_evaluator(active_pol)
    candidates: list[dict] = []
    for co in company_rows:
        cid_str = co["id"]
        m = by_cid.get(cid_str, {})
        eur = float(m.get("aggregated_eur") or 0.0)
        em = float(m.get("financed_emissions_ktco2e") or 0.0)
        comp_risk = float(m.get("composite_risk_score") or 0.0)
        walk_talk = float(m.get("walk_talk_gap") or 0.0)
        gaps = m.get("programme_gaps") or {}
        max_gap = max([walk_talk, *[float(v or 0.0) for v in gaps.values()]], default=0.0)
        progs = sorted(active_progs.get(cid_str, set()))
        co_engs = eng_by_cid.get(cid_str, [])
        current_tier = (
            m.get("coverage_tier")
            or (co_engs[0]["coverage_tier"] if co_engs and co_engs[0]["coverage_tier"] else None)
            or ("bilateral" if progs else "monitor")
        )
        esc_step = int(
            m.get("current_escalation_step")
            or (max((int(e["current_escalation_step"] or 1) for e in co_engs), default=1))
        )
        rec_tier = _evaluate_recommended_tier(
            zen_decision,
            eur=eur,
            comp_risk=comp_risk,
            walk_talk=walk_talk,
            max_gap=max_gap,
            bilateral_thresh_eur=bilateral_thresh_eur,
        )
        staged = staged_by_cid.get(cid_str)
        candidates.append(
            {
                "company_uuid": cid_str,
                "company_id": cid_str,
                "issuer_name": co["name"],
                "sector": co["sector"] or "Unclassified",
                "region": co["country"] or "Unclassified",
                "currency": "EUR",
                "policy_version": active_policy_version,
                "exposure_eur": round(eur, 2),
                "aggregated_eur": round(eur, 2),
                "financed_emissions_ktco2e": round(em, 2),
                "waci_tco2e_per_eur_m": m.get("waci_tco2e_per_eur_m"),
                "composite_risk_score": round(comp_risk, 2),
                "walk_talk_gap": round(walk_talk, 2),
                "max_programme_gap": round(max_gap, 2),
                "programme_gaps": gaps,
                "current_tier": str(current_tier).lower(),
                "recommended_tier": rec_tier,
                "is_drifted": rec_tier != str(current_tier).lower(),
                "current_escalation_step": esc_step,
                "active_programmes": progs,
                "staged_review": staged,
                "is_staged": staged is not None,
            }
        )
    candidates.sort(key=lambda c: (-c["exposure_eur"], c["issuer_name"]))
    return candidates


@router.get("/lifecycle/candidates")
def get_lifecycle_candidates(
    queue: str = "all",
    min_eur: float = 0.0,
    min_gap: float = 0.0,
    search: str | None = None,
    settings: Settings = Depends(settings_dep),
    _: Principal = Depends(current_user),
) -> dict:
    """List Selection Workbench candidate issuers across all 6 canonical lifecycle queues in EUR (Features F22, F23)."""
    q = queue.strip().lower()
    if q not in _VALID_LIFECYCLE_QUEUES:
        raise HTTPException(422, f"Unsupported lifecycle queue {queue!r}. Valid: {sorted(_VALID_LIFECYCLE_QUEUES)}")
    dsn = require_dsn(settings)
    universe = _load_lifecycle_universe(dsn)
    active_policy_version = universe[0].get("policy_version", "v0") if universe else "v0"
    min_eur_val = min_eur * 1_000_000.0 if (0 < min_eur < 10_000) else min_eur

    filtered = []
    for c in universe:
        if c["exposure_eur"] < min_eur_val:
            continue
        if c["max_programme_gap"] < min_gap:
            continue
        if q == "inclusion" and (c["active_programmes"] or c["current_tier"] != "monitor"):
            # Include candidates with gaps not yet in bilateral or with 0 active programmes
            if len(c["active_programmes"]) >= 2:
                continue
        elif q == "continuation" and not c["active_programmes"] or q == "termination" and not (c["current_escalation_step"] >= 3 or c["active_programmes"]) or q == "drifted" and not c["is_drifted"] or q == "staged" and not c["is_staged"]:
            continue
        if search and search.strip():
            needle = search.strip().lower()
            hay = f"{c['issuer_name']} {c['sector']} {c['region']} {c['company_uuid']}".lower()
            if needle not in hay:
                continue
        filtered.append(c)

    return {
        "currency": "EUR",
        "queue": q,
        "active_policy_version": active_policy_version,
        "total_universe": len(universe),
        "count": len(filtered),
        "candidates": filtered,
        "items": filtered,
    }


@router.get("/lifecycle/capacity")
def get_lifecycle_capacity(
    max_bilateral_slots: int = 10,
    settings: Settings = Depends(settings_dep),
    _: Principal = Depends(current_user),
) -> dict:
    """Live Bilateral slot budget and financed-emissions coverage delta across staged reviews (Feature F23)."""
    dsn = require_dsn(settings)
    universe = _load_lifecycle_universe(dsn)
    total_em = sum(c["financed_emissions_ktco2e"] for c in universe)
    base_bilat = 0
    proj_bilat = 0
    base_aum = 0.0
    proj_aum = 0.0
    base_em = 0.0
    proj_em = 0.0
    staged_count = 0

    for c in universe:
        was_b = c["current_tier"] == "bilateral"
        if was_b:
            base_bilat += 1
            base_aum += c["exposure_eur"]
            base_em += c["financed_emissions_ktco2e"]
        rev = c.get("staged_review")
        will_b = was_b
        if rev:
            staged_count += 1
            actions = rev.get("actions") or []
            all_term = bool(actions) and all(str(a.get("action", "")).upper() == "TERMINATE" for a in actions)
            will_b = (not all_term) and str(rev.get("proposed_tier") or c["current_tier"]).lower() == "bilateral"
        if will_b:
            proj_bilat += 1
            proj_aum += c["exposure_eur"]
            proj_em += c["financed_emissions_ktco2e"]

    base_em_pct = round((base_em / total_em) * 100.0, 2) if total_em > 0 else 0.0
    proj_em_pct = round((proj_em / total_em) * 100.0, 2) if total_em > 0 else 0.0
    delta_em_pp = round(proj_em_pct - base_em_pct, 2)
    return {
        "currency": "EUR",
        "max_bilateral_slots": max_bilateral_slots,
        "max_slots": max_bilateral_slots,
        "base_bilateral": base_bilat,
        "proj_bilateral": proj_bilat,
        "projected_bilateral": proj_bilat,
        "current_bilateral_slots": base_bilat,
        "projected_bilateral_slots": proj_bilat,
        "delta_bilateral_slots": proj_bilat - base_bilat,
        "remaining_bilateral_slots": max_bilateral_slots - proj_bilat,
        "is_over_capacity": proj_bilat > max_bilateral_slots,
        "over_capacity": proj_bilat > max_bilateral_slots,
        "staged_count": staged_count,
        "current_covered_aum_eur": round(base_aum, 2),
        "projected_covered_aum_eur": round(proj_aum, 2),
        "delta_covered_aum_eur": round(proj_aum - base_aum, 2),
        "current_covered_emissions_ktco2e": round(base_em, 2),
        "projected_covered_emissions_ktco2e": round(proj_em, 2),
        "current_emissions_coverage_pct": base_em_pct,
        "projected_emissions_coverage_pct": proj_em_pct,
        "emissions_delta_pp": delta_em_pp,
    }


@router.get("/lifecycle/{company_uuid}/dossier")
def get_lifecycle_dossier(
    company_uuid: str,
    mandate_id: str | None = None,
    settings: Settings = Depends(settings_dep),
    _: Principal = Depends(current_user),
) -> dict:
    """Full 6-step Selection Workbench dossier for one canonical company UUID (Feature F22)."""
    from arp.storage.stewardship_models import (
        StwClientExceptionModel,
        StwProgrammeAssessmentModel,
        StwProgrammeExpectationModel,
        StwProgrammeLifecycleEventModel,
    )

    cuuid = parse_company_uuid(company_uuid)
    dsn = require_dsn(settings)
    universe = _load_lifecycle_universe(dsn)
    summary = next((c for c in universe if c["company_uuid"] == str(cuuid)), None)
    if summary is None:
        raise HTTPException(404, f"Unknown company {company_uuid}")

    latest_by_exp: dict[str, dict] = {}
    by_prog: dict[str, list[dict]] = {}
    history_rows: list[dict] = []
    client_excs: list[dict] = []

    with transaction(dsn) as session:
        expectations = session.scalars(select(StwProgrammeExpectationModel)).all()
        assessments = session.scalars(
            select(StwProgrammeAssessmentModel)
            .where(StwProgrammeAssessmentModel.company_uuid == cuuid)
            .order_by(StwProgrammeAssessmentModel.assessed_at.desc())
        ).all()
        history = session.scalars(
            select(StwProgrammeLifecycleEventModel)
            .where(StwProgrammeLifecycleEventModel.company_uuid == cuuid)
            .order_by(StwProgrammeLifecycleEventModel.effective_at.desc())
        ).all()
        exc_q = select(StwClientExceptionModel).where(StwClientExceptionModel.company_uuid == cuuid)
        if mandate_id and mandate_id.strip().lower() not in ("", "house", "all"):
            exc_q = exc_q.where(StwClientExceptionModel.client_id == mandate_id.strip())
        for e in session.scalars(exc_q).all():
            det = dict(e.detail or e.rule_payload or {})
            client_excs.append(
                {
                    "exception_id": e.exception_id,
                    "client_id": e.client_id,
                    "kind": e.kind or e.exception_type,
                    "status": e.status,
                    "note": e.note or "",
                    "client_position": det.get("client_position") or e.note or "",
                    "house_position": det.get("house_position") or "",
                    "detail": det,
                }
            )

        for a in assessments:
            if a.expectation_id not in latest_by_exp:
                latest_by_exp[a.expectation_id] = {
                    "assessment_id": a.assessment_id,
                    "expectation_id": a.expectation_id,
                    "status": a.status,
                    "source_kind": a.source_kind,
                    "observed_value": a.observed_value,
                    "assessment_summary": a.assessment_summary,
                    "evidence_summary": a.assessment_summary,
                    "assessed_by": a.assessed_by,
                    "assessed_at": a.assessed_at.isoformat() if a.assessed_at else None,
                }

        for exp in expectations:
            att = latest_by_exp.get(exp.expectation_id)
            by_prog.setdefault(exp.programme_id, []).append(
                {
                    "expectation_id": exp.expectation_id,
                    "programme_id": exp.programme_id,
                    "title": exp.title,
                    "ambition_level": exp.ambition_level,
                    "status": att["status"] if att else "No Data",
                    "source_kind": att["source_kind"] if att else None,
                    "assessment_summary": att["assessment_summary"] if att else None,
                    "evidence_summary": att["evidence_summary"] if att else None,
                    "assessment": att,
                }
            )

        for h in history:
            history_rows.append(
                {
                    "lifecycle_event_id": h.lifecycle_event_id,
                    "programme_id": h.programme_id,
                    "action": h.action,
                    "exit_reason_code": h.exit_reason_code,
                    "actor_id": h.actor_id,
                    "validator_id": h.validator_id,
                    "effective_at": h.effective_at.isoformat() if h.effective_at else None,
                }
            )

    gorules_proposal = {
        "recommended_tier": summary["recommended_tier"],
        "recommended_interaction_class": "Dialogue" if summary["recommended_tier"] == "monitor" else "Engagement",
        "recommended_programmes": summary["active_programmes"] or ["climate"],
        "policy_version": summary.get("policy_version", "v2.4"),
    }
    overlay_flags = list(summary.get("overlay_conflict_flags", []))
    for ce in client_excs:
        overlay_flags.append(
            {
                "code": "CLIENT_OVERLAY_ACTIVE",
                "client_id": ce["client_id"],
                "exception_id": ce["exception_id"],
                "kind": ce["kind"],
                "message": ce["client_position"] or ce["note"] or f"Client overlay for {ce['client_id']}",
            }
        )

    return {
        "currency": "EUR",
        "mandate_id": mandate_id or "house",
        "company_uuid": str(cuuid),
        "issuer": summary,
        "exposure_eur": summary["exposure_eur"],
        "policy_version": gorules_proposal["policy_version"],
        "gorules_proposal": gorules_proposal,
        "gorules_recommendation": gorules_proposal,
        "policy_proposal": gorules_proposal,
        "programme_expectations": by_prog,
        "assessments": list(latest_by_exp.values()),
        "barriers": [],
        "client_exceptions": client_excs,
        "overlay_conflict_flags": overlay_flags,
        "staged_review": summary["staged_review"],
        "lifecycle_history": history_rows,
    }
