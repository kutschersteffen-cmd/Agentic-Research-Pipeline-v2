"""Stewardship programmes & client streams router: streams, client programs, benchmarks, and preset expectation assessments."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from arp.api.auth import Principal, current_user
from arp.api.deps import get_engagement_store, get_stream_store, settings_dep
from arp.api.routers._stewardship_common import (
    deck_response,
    get_escalation_contexts,
    parse_company_uuid,
    stream_or_404,
)
from arp.api.stewardship_rbac import normalize_actor_id, require_analyst
from arp.config import Settings
from arp.db.models import Company
from arp.db.session import require_dsn, transaction
from arp.schemas.engagement import OLD_STAGES, EscalationStage
from arp.stewardship.benchmark import BenchmarkStore, parse_ishares_holdings
from arp.stewardship.policies import PolicyStore
from arp.stewardship.policy_review import load
from arp.stewardship.process import (
    HOUSE,
    StreamStore,
    build_stream_policy,
    client_escalations,
    flow,
    house_escalations,
    open_exceptions,
    record_decision,
)
from arp.stewardship.program import ProgramParams, approve, build_proposal, monitor, record_run, simulate
from arp.stewardship.stores.programmes_store import PostgresProgrammeStore, UnknownProgramme
from arp.stewardship.tiers import map_tier
from arp.storage.postgres_engagement_store import PostgresEngagementStore as EngagementStore
from arp.storage.stewardship_models import StwProgrammeExpectationModel

router = APIRouter(prefix="/api/stewardship", tags=["stewardship"])


# --- Client streams ----------------------------------------------------------


@router.get("/streams")
def list_streams(streams: StreamStore = Depends(get_stream_store)) -> dict:
    return {
        "streams": [{"stream_id": HOUSE, "name": "House program", "kind": "house"}]
        + [{"stream_id": s["stream_id"], "name": s["name"], "kind": "client"} for s in streams.list()]
    }


class CreateStreamRequest(BaseModel):
    name: str
    vehicle_type: Literal["SMA", "CCF", "ETF"] = "SMA"
    client_policy: dict | None = None


@router.post("/streams")
def create_stream(body: CreateStreamRequest, streams: StreamStore = Depends(get_stream_store)) -> dict:
    if not body.name.strip():
        raise HTTPException(422, "A client stream needs a name")
    policy = body.client_policy or load("examples/client_policy_example.json")
    try:
        stream = streams.create(body.name.strip(), policy, body.vehicle_type)
    except (ValueError, KeyError) as exc:
        raise HTTPException(422, f"Invalid client policy: {exc}") from exc
    return {"stream_id": stream["stream_id"]}


@router.get("/streams/{stream_id}/flow")
def get_flow(
    stream_id: str,
    streams: StreamStore = Depends(get_stream_store),
    engagements: EngagementStore = Depends(get_engagement_store),
    settings: Settings = Depends(settings_dep),
) -> dict:
    if stream_id != HOUSE:
        stream_or_404(streams, stream_id)
    return flow(stream_id, streams, engagements.list_all(), settings.engagement_sla_days)


class PolicyDecisionRequest(BaseModel):
    issue_id: str
    decision: Literal["adopt", "adopt_with_modification", "decline", "defer", "clarify"]
    note: str | None = None
    modification: dict | None = None


@router.post("/streams/{stream_id}/decisions")
def post_decision(
    body: PolicyDecisionRequest,
    stream_id: str,
    streams: StreamStore = Depends(get_stream_store),
    principal: Principal = Depends(current_user),
) -> dict:
    stream = stream_or_404(streams, stream_id)
    try:
        updated = record_decision(
            stream,
            {**body.model_dump(exclude_none=True), "decided_by": principal.name},
            PolicyStore(streams.root).active("house_voting"),
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    streams.save(updated)
    return {"ok": True}


@router.post("/streams/{stream_id}/build")
def post_build(stream_id: str, streams: StreamStore = Depends(get_stream_store)) -> dict:
    stream = stream_or_404(streams, stream_id)
    try:
        updated = build_stream_policy(stream, PolicyStore(streams.root).active("house_voting"))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    streams.save(updated)
    return {"ok": True, "positions_from_client": sum(p["origin"] == "client" for p in updated["built_policy"]["positions"])}


class ExceptionDecisionRequest(BaseModel):
    issue_id: str
    client_step: str
    decision: Literal["adopt", "decline"]
    note: str = ""


@router.post("/streams/{stream_id}/exceptions")
def decide_client_exception(
    stream_id: str,
    body: ExceptionDecisionRequest,
    settings: Settings = Depends(settings_dep),
    streams: StreamStore = Depends(get_stream_store),
    engagements: EngagementStore = Depends(get_engagement_store),
    principal: Principal = Depends(current_user),
) -> dict:
    """The house decides a client's escalation above its own step."""
    stream = stream_or_404(streams, stream_id)
    ctxs = get_escalation_contexts(settings, streams, engagements)
    house = house_escalations(streams.root, ctxs)
    item = next(
        (
            r
            for r in open_exceptions(stream, client_escalations(streams.root, stream_id, ctxs, house))
            if (r["issue_id"], r["recommended"]) == (body.issue_id, body.client_step)
        ),
        None,
    )
    if item is None:
        raise HTTPException(404, "No open exception for this engagement at this step")
    if body.decision == "adopt":
        engagements.set_escalation_stage(
            item["company_id"],
            item["issue_id"],
            EscalationStage(item["recommended"]),
            principal.name,
            f"Adopted from {stream['name']}: {item['reason']} ({item['rule']})",
        )
    row = {
        "issue_id": item["issue_id"],
        "company_id": item["company_id"],
        "theme": item["theme"],
        "house_step": item["house_recommended"],
        "client_step": item["recommended"],
        "decision": body.decision,
        "decided_by": principal.name,
        "note": body.note,
        "decided_at": datetime.now(UTC).isoformat(),
    }
    streams.save({**stream, "exception_decisions": [*stream.get("exception_decisions", []), row]})
    return row


# --- Client program ----------------------------------------------------------


@router.get("/streams/{stream_id}/program")
def get_program(
    stream_id: str,
    settings: Settings = Depends(settings_dep),
    streams: StreamStore = Depends(get_stream_store),
    engagements: EngagementStore = Depends(get_engagement_store),
) -> dict:
    """The simulation for the saved calibration (the defaults until one is saved)."""
    stream = stream_or_404(streams, stream_id)
    return {
        "saved": stream.get("program"),
        "versions": [
            {
                **v,
                "targets": [
                    {
                        **t,
                        "tier": map_tier(t.get("tier")),
                        "client_step": OLD_STAGES.get(t.get("client_step"), t.get("client_step")),
                    }
                    for t in v.get("targets", [])
                ],
            }
            for v in stream.get("program_versions", [])
        ],
        "runs": stream.get("program_runs", []),
        "simulation": simulate(streams.root, stream, engagements.list_all(), settings.engagement_sla_days),
    }


class ProgramRequest(BaseModel):
    params: ProgramParams


@router.post("/streams/{stream_id}/program/simulate")
def post_program_simulate(
    stream_id: str,
    body: ProgramRequest,
    settings: Settings = Depends(settings_dep),
    streams: StreamStore = Depends(get_stream_store),
    engagements: EngagementStore = Depends(get_engagement_store),
) -> dict:
    stream = stream_or_404(streams, stream_id)
    try:
        return simulate(streams.root, stream, engagements.list_all(), settings.engagement_sla_days, body.params.model_dump())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.put("/streams/{stream_id}/program")
def put_program(
    stream_id: str,
    body: ProgramRequest,
    streams: StreamStore = Depends(get_stream_store),
    principal: Principal = Depends(current_user),
) -> dict:
    stream = stream_or_404(streams, stream_id)
    if body.params.benchmark != "sample":
        try:
            BenchmarkStore(streams.root).get(body.params.benchmark)
        except KeyError as exc:
            raise HTTPException(422, f"Unknown benchmark: {body.params.benchmark}") from exc
    program = {"params": body.params.model_dump(), "updated_by": principal.user_id, "updated_at": datetime.now(UTC).isoformat()}
    streams.save({**stream, "program": program})
    return program


@router.get("/streams/{stream_id}/program/proposal.pptx")
def get_program_proposal(
    stream_id: str,
    background: BackgroundTasks,
    settings: Settings = Depends(settings_dep),
    streams: StreamStore = Depends(get_stream_store),
    engagements: EngagementStore = Depends(get_engagement_store),
) -> FileResponse:
    stream = stream_or_404(streams, stream_id)
    sim = simulate(streams.root, stream, engagements.list_all(), settings.engagement_sla_days)
    return deck_response(build_proposal, sim, f"{stream_id}-program-proposal.pptx", background)


@router.post("/streams/{stream_id}/program/approve")
def post_program_approve(
    stream_id: str,
    settings: Settings = Depends(settings_dep),
    streams: StreamStore = Depends(get_stream_store),
    engagements: EngagementStore = Depends(get_engagement_store),
    principal: Principal = Depends(current_user),
) -> dict:
    stream = stream_or_404(streams, stream_id)
    try:
        stream = approve(streams.root, stream, engagements.list_all(), settings.engagement_sla_days, principal.user_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    streams.save(stream)
    return stream["program_versions"][-1]


def _shim_callable(name: str, default):
    import sys

    shim = sys.modules.get("arp.api.routers.stewardship")
    return getattr(shim, name, default) if shim is not None else default


@router.get("/streams/{stream_id}/program/monitor")
def get_program_monitor(
    stream_id: str,
    settings: Settings = Depends(settings_dep),
    streams: StreamStore = Depends(get_stream_store),
    engagements: EngagementStore = Depends(get_engagement_store),
) -> dict:
    stream = stream_or_404(streams, stream_id)
    monitor_fn = _shim_callable("monitor", monitor)
    return monitor_fn(streams.root, stream, engagements.list_all(), settings.engagement_sla_days)


@router.post("/streams/{stream_id}/program/runs")
def post_program_run(
    stream_id: str,
    principal: Principal = Depends(current_user),
    settings: Settings = Depends(settings_dep),
    streams: StreamStore = Depends(get_stream_store),
    engagements: EngagementStore = Depends(get_engagement_store),
) -> dict:
    stream = stream_or_404(streams, stream_id)
    monitor_fn = _shim_callable("monitor", monitor)
    record_run_fn = _shim_callable("record_run", record_run)
    try:
        stream = record_run_fn(
            stream, monitor_fn(streams.root, stream, engagements.list_all(), settings.engagement_sla_days), principal.name
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    streams.save(stream)
    return stream["program_runs"][-1]


# --- Benchmarks --------------------------------------------------------------


@router.get("/benchmarks")
def list_benchmarks(streams: StreamStore = Depends(get_stream_store)) -> dict:
    return {"benchmarks": BenchmarkStore(streams.root).list()}


class BenchmarkUpload(BaseModel):
    text: str


@router.post("/benchmarks")
def upload_benchmark(
    body: BenchmarkUpload,
    streams: StreamStore = Depends(get_stream_store),
    principal: Principal = Depends(current_user),
) -> dict:
    if len(body.text) > 5_000_000:
        raise HTTPException(413, "File too large for a holdings export")
    parse_fn = _shim_callable("parse_ishares_holdings", parse_ishares_holdings)
    try:
        record = BenchmarkStore(streams.root).save(parse_fn(body.text), principal.name)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {k: v for k, v in record.items() if k != "constituents"} | {"constituents": len(record["constituents"])}


# --- StewardIQ M1/M3: Multi-Source Preset Expectation Assessments ------------


class ProgrammeAssessmentRequest(BaseModel):
    expectation_id: str
    status: Literal["Met", "Partial", "Gap", "Broken", "No Data"]
    source_kind: str = "EXTRACTION"
    observed_value: str | None = None
    assessment_summary: str | None = None
    extraction_run_id: str | None = None
    source_document_id: str | None = None
    citation_ids: list[str] = Field(default_factory=list)


@router.post("/issuers/{company_uuid}/programmes/{programme_id}/assessments")
def post_programme_assessment(
    company_uuid: str,
    programme_id: str,
    body: ProgrammeAssessmentRequest,
    settings: Settings = Depends(settings_dep),
    principal: Principal = Depends(require_analyst),
) -> dict:
    """Record a multi-source preset expectation assessment (normalizes lowercase source_kind to canonical uppercase)."""
    cuuid = parse_company_uuid(company_uuid)
    actor = normalize_actor_id(principal.user_id)
    dsn = require_dsn(settings)
    with transaction(dsn) as session:
        if session.get(Company, cuuid) is None:
            raise HTTPException(404, f"Unknown company {company_uuid}")
        exp = session.get(StwProgrammeExpectationModel, body.expectation_id)
        if exp is None or exp.programme_id != programme_id:
            raise HTTPException(404, f"Unknown expectation {body.expectation_id!r} for programme {programme_id!r}")
    store = PostgresProgrammeStore(dsn)
    try:
        return store.record_assessment(
            company_uuid=cuuid,
            expectation_id=body.expectation_id,
            status=body.status,
            source_kind=body.source_kind,
            assessed_by=actor,
            observed_value=body.observed_value,
            assessment_summary=body.assessment_summary,
            extraction_run_id=body.extraction_run_id,
            source_document_id=body.source_document_id,
            citation_ids=body.citation_ids,
        )
    except UnknownProgramme as exc:
        raise HTTPException(404, f"Unknown programme {programme_id}") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
