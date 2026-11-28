"""Stewardship policies router: versioned GoRules/house policies, Four-Eyes activation, voting preview & policy simulator."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from arp.api.auth import Principal, current_user
from arp.api.deps import get_stream_store, settings_dep
from arp.api.routers._stewardship_common import stream_or_404
from arp.api.stewardship_rbac import normalize_actor_id, require_analyst, require_approver
from arp.config import Settings
from arp.stewardship.policies import PolicyStore, voting_preview
from arp.stewardship.policy_review import load
from arp.stewardship.process import HOUSE, StreamStore, client_store, load_sample

router = APIRouter(prefix="/api/stewardship", tags=["stewardship"])


_RETIRED_TIER_KEYS = (
    "priority_bilateral",
    "scaled_baseline",
    "systemic",
    "thematic_collaborative",
)


def _validate_policy_graph_payload(graph_payload: dict) -> None:
    import json

    if not isinstance(graph_payload, dict):
        raise HTTPException(422, "graph_json must be a JSON object")
    if not isinstance(graph_payload.get("nodes"), list) or not isinstance(graph_payload.get("edges"), list):
        raise HTTPException(422, "GoRules JDM graph_json must contain list 'nodes' and 'edges'")
    serialized = json.dumps(graph_payload).lower()
    for retired in _RETIRED_TIER_KEYS:
        if retired in serialized:
            raise HTTPException(422, f"Retired tier key {retired!r} is forbidden; use bilateral, letter, or monitor")


class StagePolicyDraftRequest(BaseModel):
    policy_id: str = "coverage_rules"
    version: str | None = None
    domain: str = "coverage"
    graph_json: dict | None = None
    graph: dict | None = None
    note: str = ""


@router.post("/policies/stage-draft")
def post_stage_policy_draft(
    body: StagePolicyDraftRequest,
    settings: Settings = Depends(settings_dep),
    principal: Principal = Depends(require_analyst),
) -> dict:
    """Persist an unactivated GoRules/stewardship policy draft in Postgres (zero .jsonl writes, Rule R3)."""
    from datetime import UTC, datetime

    from sqlalchemy import func, select

    from arp.db.session import require_dsn, transaction
    from arp.schemas.common import new_id
    from arp.storage.stewardship_models import StwPolicyVersionModel

    actor = normalize_actor_id(principal.user_id)
    if body.graph_json is None and body.graph is None:
        graph_payload: dict = {"nodes": [], "edges": []}
    else:
        graph_payload = body.graph_json if body.graph_json is not None else body.graph  # type: ignore[assignment]
        _validate_policy_graph_payload(graph_payload)

    dsn = require_dsn(settings)
    with transaction(dsn) as session:
        max_ver = session.scalar(
            select(func.max(StwPolicyVersionModel.version)).where(
                StwPolicyVersionModel.policy_id == body.policy_id,
                StwPolicyVersionModel.scope == HOUSE,
            )
        )
        next_ver = 1 if max_ver is None else int(max_ver) + 1
        version_label = body.version or f"v{next_ver}"
        row_id = new_id("pol")
        now = datetime.now(UTC)
        session.add(
            StwPolicyVersionModel(
                policy_version_id=row_id,
                source="app",
                policy_id=body.policy_id,
                scope=HOUSE,
                version=next_ver,
                content=graph_payload,
                note=body.note or f"Staged draft {version_label} ({body.domain})",
                saved_by=actor,
                saved_at=now,
                is_active=False,
                activated_by=None,
                activated_at=None,
                extension_metadata={"version_label": version_label, "domain": body.domain, "status": "staged_draft"},
            )
        )
    return {
        "id": row_id,
        "draft_id": row_id,
        "policy_version_id": row_id,
        "policy_id": body.policy_id,
        "version": version_label,
        "version_number": next_ver,
        "version_label": version_label,
        "domain": body.domain,
        "is_active": False,
        "status": "staged_draft",
        "saved_by": actor,
        "activated_by": None,
        "saved_at": now.isoformat(),
    }


@router.get("/policies/active")
def get_active_policy(
    policy_id: str | None = None,
    settings: Settings = Depends(settings_dep),
    _: Principal = Depends(current_user),
) -> dict:
    """Return the currently active stewardship policy version from Postgres (Feature F27)."""
    from sqlalchemy import select

    from arp.db.session import require_dsn, transaction
    from arp.storage.stewardship_models import StwPolicyVersionModel

    dsn = require_dsn(settings)
    with transaction(dsn) as session:
        stmt = select(StwPolicyVersionModel).where(StwPolicyVersionModel.is_active.is_(True))
        if policy_id:
            stmt = stmt.where(StwPolicyVersionModel.policy_id == policy_id)
        stmt = stmt.order_by(StwPolicyVersionModel.activated_at.desc(), StwPolicyVersionModel.version.desc()).limit(1)
        row = session.scalar(stmt)
        if row is None:
            return {
                "policy_version_id": None,
                "policy_id": policy_id or "coverage_rules",
                "version": "v0",
                "version_number": 0,
                "version_label": "v0",
                "status": "bundled_default",
                "is_active": True,
                "content": {"bilateral_aum_threshold_eur": 105_000_000},
                "saved_by": "system",
                "activated_by": None,
            }
        vlabel = (row.extension_metadata or {}).get("version_label", f"v{row.version}")
        return {
            "policy_version_id": row.policy_version_id,
            "policy_id": row.policy_id,
            "version": vlabel,
            "version_number": row.version,
            "version_label": vlabel,
            "status": "active",
            "is_active": row.is_active,
            "content": row.content,
            "graph_json": row.content,
            "saved_by": row.saved_by,
            "activated_by": row.activated_by,
            "activated_at": row.activated_at.isoformat() if row.activated_at else None,
        }


@router.get("/policies/versions")
def get_policy_versions_list(
    policy_id: str | None = None,
    settings: Settings = Depends(settings_dep),
    _: Principal = Depends(current_user),
) -> dict:
    """Return version history of all stewardship policies stored in Postgres (Feature F27)."""
    from sqlalchemy import select

    from arp.db.session import require_dsn, transaction
    from arp.storage.stewardship_models import StwPolicyVersionModel

    dsn = require_dsn(settings)
    with transaction(dsn) as session:
        stmt = select(StwPolicyVersionModel)
        if policy_id:
            stmt = stmt.where(StwPolicyVersionModel.policy_id == policy_id)
        rows = session.scalars(
            stmt.order_by(StwPolicyVersionModel.saved_at.desc(), StwPolicyVersionModel.version.desc())
        ).all()
        items = [
            {
                "policy_version_id": r.policy_version_id,
                "policy_id": r.policy_id,
                "scope": r.scope,
                "version": (r.extension_metadata or {}).get("version_label", f"v{r.version}"),
                "version_number": r.version,
                "version_label": (r.extension_metadata or {}).get("version_label", f"v{r.version}"),
                "is_active": r.is_active,
                "status": "active" if r.is_active else "staged_draft",
                "saved_by": r.saved_by,
                "saved_at": r.saved_at.isoformat() if r.saved_at else None,
                "activated_by": r.activated_by,
                "activated_at": r.activated_at.isoformat() if r.activated_at else None,
                "note": r.note,
            }
            for r in rows
        ]
    return {"count": len(items), "versions": items, "items": items}


def _store(streams: StreamStore, stream: str, policy_id: str) -> PolicyStore:
    """The house store, or a client stream's store (``?stream=<id>``)."""
    if stream == HOUSE:
        store = PolicyStore(streams.root)
    else:
        stream_or_404(streams, stream)
        store = client_store(streams.root, stream)
    try:
        store.versions(policy_id)
    except KeyError as exc:
        raise HTTPException(404, "Unknown policy") from exc
    return store


@router.get("/policies/{policy_id}")
def get_policy(policy_id: str, stream: str = HOUSE, streams: StreamStore = Depends(get_stream_store)) -> dict:
    store = _store(streams, stream, policy_id)
    active = store.active_version(policy_id)
    return {
        "policy_id": policy_id,
        "active_version": active,
        "active": store.content(policy_id, active),
        "versions": store.versions(policy_id),
        "activations": store.activations(policy_id),
    }


@router.get("/policies/{policy_id}/versions/{version}")
def get_policy_version(
    policy_id: str, version: int, stream: str = HOUSE, streams: StreamStore = Depends(get_stream_store)
) -> dict:
    try:
        return _store(streams, stream, policy_id).content(policy_id, version)
    except KeyError as exc:
        raise HTTPException(404, "Unknown version") from exc


class SavePolicyRequest(BaseModel):
    content: dict
    note: str = ""


@router.post("/policies/{policy_id}/versions")
def save_policy_version(
    policy_id: str,
    body: SavePolicyRequest,
    stream: str = HOUSE,
    streams: StreamStore = Depends(get_stream_store),
    principal: Principal = Depends(current_user),
) -> dict:
    store = _store(streams, stream, policy_id)
    actor = normalize_actor_id(principal.user_id)
    try:
        version = store.save(policy_id, body.content, body.note, actor, load_sample())
    except (ValueError, KeyError) as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"version": version}


class ActivateRequest(BaseModel):
    version: int | str | None = None


@router.post("/policies/{policy_id}/activate")
def activate_policy_version(
    policy_id: str,
    body: ActivateRequest | None = None,
    stream: str = HOUSE,
    settings: Settings = Depends(settings_dep),
    streams: StreamStore = Depends(get_stream_store),
    principal: Principal = Depends(require_approver),
) -> dict:
    """Approver Four-Eyes activation of a saved policy version or staged draft (Rules R1 & R2)."""
    from datetime import UTC, datetime

    from sqlalchemy import select

    from arp.api.stewardship_rbac import enforce_four_eyes
    from arp.db.session import require_dsn, transaction
    from arp.storage.stewardship_models import StwPolicyVersionModel

    actor = normalize_actor_id(principal.user_id)

    # First check if policy_id matches a staged Postgres policy_version_id (e.g. pol_...)
    dsn = require_dsn(settings)
    with transaction(dsn) as session:
        draft_row = session.get(StwPolicyVersionModel, policy_id)
        if draft_row is None and body and body.version is not None:
            if isinstance(body.version, int) or (isinstance(body.version, str) and body.version.isdigit()):
                draft_row = session.scalar(
                    select(StwPolicyVersionModel).where(
                        StwPolicyVersionModel.policy_id == policy_id,
                        StwPolicyVersionModel.scope == stream,
                        StwPolicyVersionModel.version == int(body.version),
                    )
                )
            if draft_row is None:
                candidates = session.scalars(
                    select(StwPolicyVersionModel).where(
                        StwPolicyVersionModel.policy_id == policy_id,
                        StwPolicyVersionModel.scope == stream,
                    )
                ).all()
                draft_row = next(
                    (
                        r
                        for r in candidates
                        if (r.extension_metadata or {}).get("version_label") == str(body.version)
                    ),
                    None,
                )
        if draft_row is not None:
            enforce_four_eyes(draft_row.saved_by, principal, action="policy activation")
            now = datetime.now(UTC)
            siblings = session.scalars(
                select(StwPolicyVersionModel).where(
                    StwPolicyVersionModel.policy_id == draft_row.policy_id,
                    StwPolicyVersionModel.scope == draft_row.scope,
                )
            ).all()
            for s in siblings:
                s.is_active = s.policy_version_id == draft_row.policy_version_id
            draft_row.activated_by = actor
            draft_row.activated_at = now
            draft_row.activation_history = [
                *(draft_row.activation_history or []),
                {"version": draft_row.version, "approved_by": actor, "approved_at": now.isoformat()},
            ]
            vlabel = (draft_row.extension_metadata or {}).get("version_label", f"v{draft_row.version}")
            return {
                "policy_version_id": draft_row.policy_version_id,
                "policy_id": draft_row.policy_id,
                "version": vlabel,
                "version_number": draft_row.version,
                "is_active": True,
                "status": "active",
                "activated_by": actor,
                "activated_at": now.isoformat(),
            }

    store = _store(streams, stream, policy_id)
    if body is None or body.version is None:
        raise HTTPException(422, "version is required")
    try:
        ver_int = int(body.version)
    except ValueError as exc:
        raise HTTPException(422, f"Unknown policy version {body.version!r}") from exc
    try:
        return store.activate(policy_id, ver_int, actor)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        msg = str(exc)
        if "Four-eyes" in msg:
            raise HTTPException(403, msg) from exc
        raise HTTPException(422, msg) from exc


@router.get("/catalogue")
def get_catalogue() -> dict:
    return load("policy_issue_catalogue.json")


class VotingPreviewRequest(BaseModel):
    policy: dict


@router.post("/studio/voting/preview")
def post_voting_preview(body: VotingPreviewRequest, streams: StreamStore = Depends(get_stream_store)) -> dict:
    try:
        return voting_preview(body.policy, PolicyStore(streams.root).active("house_voting"), load_sample())
    except (ValueError, KeyError, RuntimeError) as exc:
        raise HTTPException(422, f"The voting policy does not run: {exc}") from exc


# --- StewardIQ M1/M3: Policy Simulator (EUR deterministic) -------------------


class PolicySimulateRequest(BaseModel):
    bilateral_aum_threshold_eur: float = Field(default=105_000_000.0, ge=0.0)
    stalled_sla_days: int = Field(default=90, ge=1, le=730)
    walk_talk_gap_trigger: float = Field(default=15.0, ge=0.0, le=100.0)
    auto_flag_chair_vote_step_3: bool = True
    hard_capex_alignment_gate: bool = False


@router.post("/policies/simulate")
def post_policies_simulate(
    body: PolicySimulateRequest,
    settings: Settings = Depends(settings_dep),
) -> dict:
    """Deterministic EUR policy simulation returning capacity, escalation, and voting impact KPIs."""
    from arp.api.routers.stewardship_lifecycle import _load_lifecycle_universe
    from arp.db.session import require_dsn

    dsn = require_dsn(settings)
    universe = _load_lifecycle_universe(dsn)
    threshold_eur = float(body.bilateral_aum_threshold_eur)

    base_dist = {"bilateral": 0, "letter": 0, "monitor": 0}
    sim_dist = {"bilateral": 0, "letter": 0, "monitor": 0}
    tiers_flipped = 0
    new_triggers = 0
    ballots_flipped = 0
    simulated_rows: list[dict] = []

    for row in universe:
        eur = float(row.get("exposure_eur") or 0.0)
        comp_risk = float(row.get("composite_risk_score") or 0.0)
        wt_gap = float(row.get("walk_talk_gap") or 0.0)
        esc_step = int(row.get("current_escalation_step") or 1)
        base_tier = str(row.get("current_tier") or "monitor").lower()
        if base_tier not in base_dist:
            base_tier = "monitor"
        base_dist[base_tier] += 1

        capex_gate = bool(body.hard_capex_alignment_gate and comp_risk >= 65.0)
        if eur >= threshold_eur or capex_gate:
            sim_tier = "bilateral"
        elif eur >= threshold_eur * 0.25 or wt_gap >= body.walk_talk_gap_trigger or comp_risk >= 55.0:
            sim_tier = "letter"
        else:
            sim_tier = "monitor"
        sim_dist[sim_tier] += 1

        flipped = sim_tier != base_tier
        if flipped:
            tiers_flipped += 1
        triggered = wt_gap >= body.walk_talk_gap_trigger or body.stalled_sla_days <= 60
        if triggered:
            new_triggers += 1
        chair_flag = bool(body.auto_flag_chair_vote_step_3 and (esc_step >= 3 or sim_tier == "bilateral"))
        if chair_flag:
            ballots_flipped += 1

        simulated_rows.append(
            {
                "company_uuid": row["company_uuid"],
                "issuer_id": row["company_uuid"],
                "company": row["issuer_name"],
                "aum_eur": round(eur, 2),
                "current_tier": base_tier,
                "proposed_tier": sim_tier,
                "flipped": flipped,
                "chair_vote_flagged": chair_flag,
            }
        )

    base_hours = base_dist["bilateral"] * 40 + base_dist["letter"] * 8 + base_dist["monitor"] * 2
    sim_hours = sim_dist["bilateral"] * 40 + sim_dist["letter"] * 8 + sim_dist["monitor"] * 2
    hours_delta = sim_hours - base_hours

    return {
        "currency": "EUR",
        "params": body.model_dump(),
        "base_distribution": base_dist,
        "sim_distribution": sim_dist,
        "distribution": {"base": base_dist, "sim": sim_dist},
        "kpis": {
            "in_scope_issuers": len(universe),
            "tiers_flipped": tiers_flipped,
            "new_triggers": new_triggers,
            "ballots_flipped": ballots_flipped,
            "team_capacity_hours_delta": hours_delta,
            "bilateral_count": sim_dist["bilateral"],
            "letter_count": sim_dist["letter"],
            "monitor_count": sim_dist["monitor"],
            "chair_vote_flags": ballots_flipped,
            "stalled_sla_days": body.stalled_sla_days,
            "bilateral_aum_threshold_eur": round(body.bilateral_aum_threshold_eur, 2),
        },
        "issuers": simulated_rows,
        "affected_issuers": simulated_rows,
        "deltas": [r for r in simulated_rows if r["flipped"]],
    }
