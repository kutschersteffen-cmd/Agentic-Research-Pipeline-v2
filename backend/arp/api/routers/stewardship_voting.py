"""Voting recommendation routes (spec stewardiq-stewardos, slice 1): meetings with their items, governance facts and
recommendations, evaluation against the active `voting_guidelines`, sign-off and the audit check. Recommendation
only: nothing here sends a vote anywhere. Reads need a signed-in user, writes `analyst`; approving and rejecting an
override need `approver` and a second person (`check_approval`).

Shadow season (slice 1b): freezing a meeting's recommendations, its dates and readiness, the comparison with filed or
provider votes, the class of each disagreement and the N-PX row coverage."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, model_serializer

from arp.api.auth import Principal, current_user, require_role
from arp.api.deps import get_edgar_source, settings_dep
from arp.api.inbox.records import end_send_back
from arp.config import Settings
from arp.db.session import require_dsn, transaction
from arp.domains.stewardiq import (
    overlay,
    vote_analysis,
    vote_backtest,
    vote_dossier,
    vote_gaps,
    vote_lab,
    vote_report,
    vote_shadow,
    vote_split,
    vote_store,
    vote_workflow,
)
from arp.domains.stewardiq.public import ApprovalRefused
from arp.ingestion.edgar import EdgarDocumentSource
from arp.job_runtime.jobs import enqueue, settings_patch
from arp.stewardship import voting, voting_analysis, voting_backtest, voting_gaps, voting_rules, voting_rules_tests
from arp.stewardship.config_store import PolicyStore, validate_voting_guidelines
from arp.storage.portfolio_store_factory import build_portfolio_store

router = APIRouter(prefix="/api/stewardship/voting", tags=["stewardship"])
POLICY = "voting_guidelines"
MAX_DOSSIER_VERSIONS = 6


class MeetingRow(BaseModel):
    meeting_id: str
    company_uuid: uuid.UUID | None
    company_name: str | None
    meeting_date: datetime | None
    frozen_at: datetime | None
    record_date: date | None
    cutoff_at: datetime | None
    market_tz: str | None
    ready_by: datetime | None
    items: int
    open_items: int
    open_recommendations: int
    against_items: int
    for_items: int
    abstain_items: int


class Benchmark(BaseModel):
    value: float
    median: float
    percentile: int
    peers: int


class Fact(BaseModel):
    fact_id: str
    meeting_id: str
    director_name: str | None
    fact_key: str
    value_num: float | None
    value_bool: bool | None
    value_text: str | None
    fiscal_period: str | None
    document_id: str | None
    page: int | None
    quote: str | None
    grounded: bool
    source: str
    created_by: str
    created_at: datetime


class MeetingFact(Fact):
    benchmark: Benchmark | None = None


_RULE_KEYS = ("rule_id", "level", "result", "value", "limit", "basis", "rationale")


class TraceEntry(BaseModel):
    issue_id: str
    outcome: Literal[
        "fired", "passed", "missing", "skipped", "not_checked", "out_of_scope", "not_applicable", "excepted", "undisclosed", "decided"
    ]
    reason: str
    fact_ids: list[str]
    rule_id: str | None = None  # the rest is set only by a version with rules
    level: str | None = None
    result: str | None = None
    value: str | None = None
    limit: str | None = None
    basis: str | None = None
    rationale: str | None = None

    @model_serializer(mode="wrap")
    def _only_what_the_engine_set(self, handler):
        """An entry of a version without rules shows none of the rule keys, as before."""
        data = handler(self)
        if not self.model_fields_set & set(_RULE_KEYS):
            data = {k: v for k, v in data.items() if k not in _RULE_KEYS}
        return data


class Recommendation(BaseModel):
    rec_id: str
    item_id: str
    meeting_id: str
    policy_version: int
    item_kind: str
    director_name: str | None
    policy_direction: str
    final_direction: str
    status: Literal["evaluated", "refer", "override_requested", "approved"]
    trace: list[TraceEntry]
    evaluated_by: str
    override_by: str | None
    override_reason: str | None
    approved_by: str | None
    approved_at: datetime | None
    created_at: datetime
    updated_at: datetime


class FiledVote(BaseModel):
    vote: str
    vote_label: str | None
    source: str
    shares_voted: float | None
    against_management: bool | None
    decided_by: str | None


class MeetingItem(BaseModel):
    item_id: str
    item_number: str | None
    description: str | None
    kind: str
    director_name: str | None
    management_recommendation: str | None
    recommendation: Recommendation | None
    filed_votes: list[FiledVote]


class MeetingDetail(BaseModel):
    meeting_id: str
    company_id: str | None
    company_uuid: uuid.UUID | None
    company_name: str | None
    isin: str | None
    meeting_date: datetime | None
    meeting_type: str | None
    frozen_at: datetime | None
    record_date: date | None
    cutoff_at: datetime | None
    market_tz: str | None
    ready_by: datetime | None
    items: list[MeetingItem]
    facts: list[MeetingFact]


class LabResult(BaseModel):
    document_id: str
    title: str
    filed_at: date | None
    facts_stored: int
    grounded: int


class EvaluateResult(BaseModel):
    evaluated: int
    unchanged: int
    skipped_approved: int
    skipped_override: int
    policy_version: int


class FactIn(BaseModel):
    fact_key: str
    director_name: str | None = None
    value_num: float | None = None
    value_bool: bool | None = None
    value_text: str | None = None
    fiscal_period: str | None = None
    document_id: str | None = None
    page: int | None = None
    quote: str | None = None


class Document(BaseModel):
    document_id: str
    title: str
    form: str | None
    filed_at: date | None
    source_url: str | None
    text: str


class OverrideIn(BaseModel):
    direction: str
    reason: str


class AuditResult(BaseModel):
    valid: bool
    events: int
    broken_event_ids: list[int]


class FreezeResult(BaseModel):
    meeting_id: str
    frozen_at: datetime
    frozen_by: str
    policy_version: int
    sha256: str
    items: int
    version: int


class FreezeVersion(BaseModel):
    version: int
    frozen_at: datetime
    frozen_by: str
    sha256: str
    change_reason: str | None
    reopened_at: datetime | None


class FreezeDetail(BaseModel):
    meeting_id: str
    frozen_at: datetime
    frozen_by: str
    policy_version: int
    sha256: str
    snapshot: list[dict]
    valid: bool
    version: int
    change_reason: str | None
    reopened_at: datetime | None
    reopened_by: str | None
    versions: list[FreezeVersion]


class ReopenIn(BaseModel):
    reason: str


class DatesIn(BaseModel):
    record_date: date | None = None
    cutoff_at: datetime | None = None
    market_tz: str | None = None


class ReadyCount(BaseModel):
    items: int
    ready: int


class Readiness(BaseModel):
    meetings: int
    items: int
    ready: int
    ready_pct: float | None
    late: int
    automatic: ReadyCount
    specialist: ReadyCount
    target_pct: int


class Disagreement(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    item_id: str
    meeting_id: str
    company_name: str | None
    item_number: str | None
    filed: str
    policy: str
    issue_ids: list[str]
    proposed_class: str | None
    class_: str | None = Field(alias="class")
    proposed_by: str | None
    decided_by: str | None
    class_status: Literal["open", "proposed", "decided"]
    version: int


class CheckResult(BaseModel):
    source: str
    frozen_meetings: int
    reopened_meetings: int
    policy_versions: list[int]
    checked: int
    agreement_pct: float | None
    not_checkable: int
    disagreements: list[Disagreement]
    by_class: dict[str, int]


class DisagreementIn(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    item_id: str
    source: str
    class_: str = Field(alias="class")
    reason: str
    fact_id: str | None = None
    document_id: str | None = None
    page: int | None = None


class DecideIn(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    source: str
    class_: str = Field(alias="class")
    reason: str


class DisagreementRow(BaseModel):
    item_id: str
    source: str
    version: int
    proposed_class: str
    proposed_by: str
    proposed_at: datetime
    reason: str
    fact_id: str | None
    document_id: str | None
    page: int | None
    decided_class: str | None
    decided_by: str | None
    decided_at: datetime | None
    decision_reason: str | None


class NpxFile(BaseModel):
    file: str
    rows: int
    accepted: int
    quarantined: int


class NpxCoverage(BaseModel):
    rows: int
    accepted: int
    quarantined: int
    by_reason: dict[str, int]
    files: list[NpxFile]


class RuleCheck(BaseModel):
    issue_id: str
    parameter: str
    limit: float | None
    fires: bool | None


class CatalogueParameter(BaseModel):
    description: str
    unit: str | None = None


class CatalogueIssue(BaseModel):
    issue_id: str
    category: str
    title: str
    parameters: dict[str, CatalogueParameter] = {}


class Catalogue(BaseModel):
    categories: list[str]
    issues: list[CatalogueIssue]


class PreviewIn(BaseModel):
    content: dict


class RulesContent(BaseModel):
    positions: list[dict]
    rules: list[dict]
    tests: list[dict]


class FactEntry(BaseModel):
    key: str
    type: Literal["number", "bool", "text"]
    level: Literal["company", "director"]
    unit: str | None
    period_field: str | None
    sources: list[str]


class RuleTestResult(BaseModel):
    rule_id: str
    name: str
    expect: str
    got: str
    ok: bool


class Untested(BaseModel):
    rule_id: str
    needs: list[str]


class RulesCheck(BaseModel):
    errors: list[str]
    warnings: list[str]
    tests: list[RuleTestResult]
    untested: list[Untested]


class BacktestIn(BaseModel):
    version: int
    baseline_version: int | None = None
    seasons: list[Annotated[int, Field(ge=1990, le=2100)]]
    vote_source: Literal["npx", "provider"] = "npx"
    provider: str | None = None


class Agreement(BaseModel):
    checked: int
    agreement_pct: float | None


class BacktestSide(BaseModel):
    items: int
    meetings: int
    directions: dict[str, int]
    refer_pct: float | None
    against_pct: float | None
    vs_votes: Agreement
    vs_provider: Agreement | None


class KindCount(BaseModel):
    items: int
    refer: int
    against: int
    changed: int


class BacktestConflict(BaseModel):
    item_id: str
    rule_ids: list[str]


class BacktestBlock(BacktestSide):
    changed: int
    changed_companies: int
    conflicts: list[BacktestConflict]
    by_kind: dict[str, KindCount]
    baseline: BacktestSide | None


class BacktestChange(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    item_id: str
    company: str | None
    season: int
    kind: str
    from_: str | None = Field(alias="from")
    to: str
    rule_ids: list[str]


class DossierQuestion(BaseModel):
    text: str
    kind: str
    director_name: str | None
    company: str | None
    meeting_date: datetime | None


class DossierDecision(BaseModel):
    direction: str
    final_direction: str
    status: str
    reason: str


class DossierOpen(TraceEntry):
    documents: list[str]  # the documents a search for missing facts read


class DossierFact(BaseModel):
    fact_id: str
    fact_key: str
    director_name: str | None
    value: float | bool | str | None
    document_id: str | None
    document: str | None
    page: int | None
    quote: str | None
    grounded: bool


class DossierPeer(BaseModel):
    fact_key: str
    value: float
    median: float
    peers: int
    percentile: int


class DossierPrior(BaseModel):
    meeting_id: str
    meeting_date: datetime | None
    item_id: str
    description: str | None
    votes: list[FiledVote]
    support_pct: float | None


class DossierIssue(BaseModel):
    engagement_id: str
    theme: str | None
    status: str | None
    escalation_stage: str | None


class DossierEngagement(BaseModel):
    issues: list[DossierIssue]
    missed_commitments: int


class DossierVersion(BaseModel):
    version: int
    direction: str
    reason: str
    proposal: str | None
    trace: list[TraceEntry]


class DossierProvider(BaseModel):
    provider: str
    recommendation: str | None  # None: the provider has no recommendation for the item
    file: str


class Dossier(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    item_id: str
    meeting_id: str
    question: DossierQuestion
    decision: DossierDecision | None
    proposal: str | None
    confidence: Literal["low", "medium", "high"] | None
    against: list[TraceEntry]
    for_: list[TraceEntry] = Field(alias="for")
    open: list[DossierOpen]
    facts: list[DossierFact]
    prior_year: DossierPrior | None
    peers: list[DossierPeer]
    engagement: DossierEngagement
    deadline: datetime | None
    versions: list[DossierVersion]  # the versions asked for with `?versions=`, evaluated now
    providers: list[DossierProvider]  # empty without a provider file
    votes: list[FiledVote]  # the votes filed on this item


class AnalysisAnswer(BaseModel):
    question_id: str
    question: str
    status: Literal["answered", "not_found", "error"]
    value: Literal["yes", "no", "not_found"]
    text: str
    document_id: str | None
    document: str | None
    quote: str | None


class Analysis(BaseModel):
    item_id: str
    status: Literal["queued", "running", "done", "failed"] | None  # None: no analysis was started
    started_by: str | None
    queued_at: str | None
    finished_at: str | None
    error: str | None
    model: str | None
    answers: list[AnalysisAnswer]
    questions: int  # 0: nobody wrote questions for this kind of item


class GapResult(BaseModel):
    fact_key: str
    director: str | None
    status: Literal["found", "not_found", "error"]
    documents: list[str]


class GapDocument(BaseModel):
    form: str
    document_id: str | None
    title: str | None
    filed_at: str | None


class Gaps(BaseModel):
    meeting_id: str
    status: Literal["queued", "running", "done", "failed"] | None  # None: no search was started
    started_by: str | None
    queued_at: str | None
    finished_at: str | None
    error: str | None
    results: list[GapResult]
    documents: list[GapDocument]


class Backtest(BaseModel):
    backtest_id: str
    status: Literal["queued", "running", "done", "failed"]
    version: int
    baseline_version: int | None
    years: list[int]
    vote_source: str
    provider: str | None
    created_by: str
    created_at: str
    error: str | None
    seasons: dict[str, BacktestBlock]
    total: BacktestBlock | None
    changes: list[BacktestChange]
    changes_total: int


class PreviewChange(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    item_id: str
    company_name: str | None
    item_number: str | None
    description: str | None
    from_: str = Field(alias="from")
    to: str
    issue_ids: list[str]


class PreviewResult(BaseModel):
    changed: list[PreviewChange]
    unchanged: int


class AuditEvent(BaseModel):
    event_id: int
    rec_id: str
    action: str
    actor: str
    at: datetime
    hash: str


class SignificantVote(BaseModel):
    item_id: str
    company_name: str | None
    meeting_date: date | None
    item_number: str | None
    final_direction: str
    management_recommendation: str | None
    reason: Literal["against_management", "override", "engagement_escalation"]


class SplitMandate(BaseModel):
    mandate_id: str
    label: str


class SplitItem(BaseModel):
    item_id: str
    item_number: str | None
    house: str
    directions: dict[str, str]


class SplitMatrix(BaseModel):
    mandates: list[SplitMandate]
    items: list[SplitItem]


class SplitMandateSummary(SplitMandate):
    voting_overrides: int
    split_items: int


class SplitSummary(BaseModel):
    split_items: int
    mandates: list[SplitMandateSummary]


def _run(settings: Settings, fn, *args, **kwargs):
    """One transaction of the vote store, its refusals mapped to HTTP errors."""
    try:
        with transaction(require_dsn(settings)) as session:
            return fn(session, *args, **kwargs)
    except vote_store.NotFound as e:
        raise HTTPException(404, str(e)) from None
    except vote_store.BadFact as e:
        raise HTTPException(422, str(e)) from None
    except vote_workflow.VoteRefused as e:
        raise HTTPException(e.status, e.message) from None
    except ApprovalRefused as e:
        raise HTTPException(403, str(e)) from None


@router.get("/meetings", response_model=list[MeetingRow])
def list_meetings(status: Literal["open", "all"] = "open", limit: int = 200, company_uuid: uuid.UUID | None = None,
                  since: date | None = None, settings: Settings = Depends(settings_dep)) -> list[dict]:  # fmt: skip
    return _run(settings, vote_store.list_meetings, status, max(1, min(limit, 5000)), company_uuid, since)


@router.get("/meetings/{meeting_id}", response_model=MeetingDetail)
def get_meeting(meeting_id: str, settings: Settings = Depends(settings_dep)) -> dict:
    return _run(settings, vote_store.meeting_detail, meeting_id)


@router.post("/meetings/{meeting_id}/evaluate", response_model=EvaluateResult)
def evaluate_meeting(
    meeting_id: str,
    settings: Settings = Depends(settings_dep),
    principal: Principal = Depends(require_role("analyst")),
) -> dict:
    policies = PolicyStore(require_dsn(settings))
    version = policies.active_version(POLICY)
    content = policies.content(POLICY, version)
    return _run(settings, vote_store.evaluate_meeting, meeting_id, content, version, principal.user_id, principal.role)


@router.post("/meetings/{meeting_id}/facts", response_model=Fact, status_code=201)
def post_fact(
    meeting_id: str, body: FactIn, settings: Settings = Depends(settings_dep),
    principal: Principal = Depends(require_role("analyst")),
) -> dict:  # fmt: skip
    return _run(settings, vote_store.new_fact, meeting_id, body.model_dump(), "manual", principal.user_id)


@router.post("/meetings/{meeting_id}/lab", response_model=LabResult)
async def post_lab(
    meeting_id: str, settings: Settings = Depends(settings_dep), source: EdgarDocumentSource = Depends(get_edgar_source),
    principal: Principal = Depends(require_role("analyst")),
) -> dict:  # fmt: skip
    """The newest DEF 14A on or before the meeting date, read for governance facts (SEC lab)."""
    try:
        return await vote_lab.run(require_dsn(settings), settings, source, meeting_id, principal.user_id)
    except vote_store.NotFound as e:
        raise HTTPException(404, str(e)) from None
    except vote_store.BadFact as e:
        raise HTTPException(422, str(e)) from None
    except vote_workflow.VoteRefused as e:
        raise HTTPException(e.status, e.message) from None


@router.get("/items/{item_id}/dossier", response_model=Dossier)
def get_dossier(
    item_id: str,
    versions: list[int] = Query([], max_length=MAX_DOSSIER_VERSIONS, description="Guideline versions to evaluate the item under, besides the recommendation's own."),
    settings: Settings = Depends(settings_dep),
    _: Principal = Depends(current_user),
) -> dict:
    """What an analyst needs to decide an item: the decision, its reasons, what is open and the context, the item under other
    guideline versions, the providers' recommendations and the votes filed on it."""
    policies = PolicyStore(require_dsn(settings))
    known = {v["version"] for v in policies.versions(POLICY)}
    if unknown := [v for v in versions if v not in known]:
        raise HTTPException(404, f"Unknown version {unknown[0]}")
    return _run(settings, vote_dossier.build, item_id, lambda version: policies.content(POLICY, version), versions)


@router.post("/items/{item_id}/analysis", status_code=202)
def post_analysis(item_id: str, settings: Settings = Depends(settings_dep), principal: Principal = Depends(require_role("analyst"))) -> dict:
    """Have the model answer the questions of the item's kind from the company's documents (job `vote_analysis`)."""
    dsn = require_dsn(settings)
    try:
        voting_analysis.queue(dsn, item_id, vote_analysis.check_request(dsn, item_id), principal.user_id)
    except vote_store.NotFound as e:
        raise HTTPException(404, str(e)) from None
    except vote_workflow.VoteRefused as e:
        raise HTTPException(e.status, e.message) from None
    except voting_analysis.AlreadyRunning:
        raise HTTPException(409, "An analysis is already running") from None
    try:
        enqueue(dsn, "vote_analysis", {"item_id": item_id, "settings": settings_patch(settings)})
    except Exception:  # no job: nothing would ever end the analysis
        voting_analysis.fail(dsn, item_id, "The analysis could not be started")
        raise
    return {"item_id": item_id, "status": "queued"}


@router.get("/items/{item_id}/analysis", response_model=Analysis)
def get_analysis(item_id: str, settings: Settings = Depends(settings_dep), _: Principal = Depends(current_user)) -> dict:
    """The last analysis of the item, with the model that wrote it and when, and the number of questions there are for such an item."""
    _, asked = _run(settings, vote_analysis.questions_of, item_id)
    doc = voting_analysis.get(require_dsn(settings), item_id) or {"answers": []}
    return {"item_id": item_id, **{k: doc.get(k) for k in ("status", "started_by", "queued_at", "finished_at", "error", "model")}, "answers": doc["answers"], "questions": len(asked)}


@router.post("/meetings/{meeting_id}/gaps", status_code=202)
def post_gaps(meeting_id: str, settings: Settings = Depends(settings_dep), principal: Principal = Depends(require_role("analyst"))) -> dict:
    """Start a search for the missing facts of the meeting in its other filings (job `vote_gap_fill`)."""
    return start_gap_search(meeting_id, settings, principal)


def start_gap_search(meeting_id: str, settings: Settings, principal: Principal, again: tuple[str, str | None] | None = None) -> dict:
    """Queue the search; `again` is a (fact key, director) it reads even when no rule misses it."""
    dsn = require_dsn(settings)
    try:
        vote_gaps.check_request(dsn, meeting_id)
        voting_gaps.queue(dsn, meeting_id, principal.user_id)
    except vote_store.NotFound as e:
        raise HTTPException(404, str(e)) from None
    except vote_workflow.VoteRefused as e:
        raise HTTPException(e.status, e.message) from None
    except voting_gaps.AlreadyRunning:
        raise HTTPException(409, "A search is already running") from None
    try:
        enqueue(dsn, "vote_gap_fill", {"meeting_id": meeting_id, "actor": principal.user_id, "role": principal.role, "again": again, "settings": settings_patch(settings)})
    except Exception:  # no job: nothing would ever end the search
        voting_gaps.fail(dsn, meeting_id, "The search could not be started")
        raise
    return {"meeting_id": meeting_id, "status": "queued"}


@router.get("/meetings/{meeting_id}/gaps", response_model=Gaps)
def get_gaps(meeting_id: str, settings: Settings = Depends(settings_dep), _: Principal = Depends(current_user)) -> dict:
    """The log of the searches for the meeting's missing facts."""
    _run(settings, vote_store._meeting, meeting_id)
    doc = voting_gaps.get(require_dsn(settings), meeting_id) or {"results": {}, "documents": []}
    return {"meeting_id": meeting_id, **{k: doc.get(k) for k in ("status", "started_by", "queued_at", "finished_at", "error")},
            "results": list(doc["results"].values()), "documents": doc["documents"]}  # fmt: skip


@router.get("/documents/{document_id}", response_model=Document)
def get_document(document_id: str, settings: Settings = Depends(settings_dep)) -> dict:
    return _run(settings, vote_store.get_document, document_id)


def _act(settings: Settings, rec_id: str, action: str, principal: Principal, **args) -> dict:
    return _run(settings, vote_store.act, rec_id, action, principal.user_id, principal.role, principal.approves_own, **args)


@router.post("/recommendations/{rec_id}/override", response_model=Recommendation)
def post_override(rec_id: str, body: OverrideIn, settings: Settings = Depends(settings_dep),
                  principal: Principal = Depends(require_role("analyst"))) -> dict:  # fmt: skip
    out = _act(settings, rec_id, "override", principal, direction=body.direction, reason=body.reason)
    end_send_back(settings.postgres_dsn, f"steward:vote_override:{rec_id}")
    return out


@router.post("/recommendations/{rec_id}/reject-override", response_model=Recommendation)
def post_reject_override(rec_id: str, settings: Settings = Depends(settings_dep),
                         principal: Principal = Depends(require_role("analyst"))) -> dict:  # fmt: skip
    return _act(settings, rec_id, "reject_override", principal)


@router.post("/recommendations/{rec_id}/approve", response_model=Recommendation)
def post_approve(rec_id: str, settings: Settings = Depends(settings_dep),
                 principal: Principal = Depends(require_role("analyst"))) -> dict:  # fmt: skip
    return _act(settings, rec_id, "approve", principal)


@router.get("/audit/verify", response_model=AuditResult)
def get_audit_verify(settings: Settings = Depends(settings_dep), _: Principal = Depends(current_user)) -> dict:
    return _run(settings, vote_store.verify_audit)


# --- Shadow season (slice 1b) ------------------------------------------------------------------------------------


@router.post("/meetings/{meeting_id}/freeze", response_model=FreezeResult, status_code=201)
def post_freeze(meeting_id: str, settings: Settings = Depends(settings_dep), principal: Principal = Depends(require_role("analyst"))) -> dict:
    return _run(settings, vote_shadow.freeze, meeting_id, principal.user_id)


@router.get("/meetings/{meeting_id}/freeze", response_model=FreezeDetail)
def get_freeze(meeting_id: str, settings: Settings = Depends(settings_dep), _: Principal = Depends(current_user)) -> dict:
    return _run(settings, vote_shadow.get_freeze, meeting_id)


@router.post("/meetings/{meeting_id}/reopen", response_model=FreezeDetail)
def post_reopen(meeting_id: str, body: ReopenIn, settings: Settings = Depends(settings_dep),
                principal: Principal = Depends(require_role("analyst"))) -> dict:  # fmt: skip
    return _run(settings, vote_shadow.reopen, meeting_id, body.reason, principal.user_id)


@router.put("/meetings/{meeting_id}/dates", response_model=MeetingDetail)
def put_dates(meeting_id: str, body: DatesIn, settings: Settings = Depends(settings_dep),
              _: Principal = Depends(require_role("analyst"))) -> dict:  # fmt: skip
    return _run(settings, vote_shadow.set_dates, meeting_id, body.record_date, body.cutoff_at, body.market_tz)


@router.get("/readiness", response_model=Readiness)
def get_readiness(settings: Settings = Depends(settings_dep), _: Principal = Depends(current_user)) -> dict:
    return _run(settings, vote_shadow.readiness)


@router.get("/check", response_model=CheckResult)
def get_check(meeting_id: str | None = None, source: str = vote_shadow.NPX, settings: Settings = Depends(settings_dep),
              _: Principal = Depends(current_user)) -> dict:  # fmt: skip
    return _run(settings, vote_shadow.check, meeting_id, source)


@router.post("/disagreements", response_model=DisagreementRow, status_code=201)
def post_disagreement(body: DisagreementIn, settings: Settings = Depends(settings_dep),
                      principal: Principal = Depends(require_role("analyst"))) -> dict:  # fmt: skip
    evidence = {"fact_id": body.fact_id, "document_id": body.document_id, "page": body.page}
    return _run(settings, vote_shadow.propose_class, body.item_id, body.source, body.class_, body.reason, evidence, principal.user_id)


@router.post("/disagreements/{item_id}/decide", response_model=DisagreementRow)
def post_decide(item_id: str, body: DecideIn, settings: Settings = Depends(settings_dep),
                principal: Principal = Depends(require_role("analyst"))) -> dict:  # fmt: skip
    return _run(settings, vote_shadow.decide_class, item_id, body.source, body.class_, body.reason, principal.user_id, principal.role, principal.approves_own)


@router.get("/npx-coverage", response_model=NpxCoverage)
def get_npx_coverage(settings: Settings = Depends(settings_dep), _: Principal = Depends(current_user)) -> dict:
    return _run(settings, vote_shadow.npx_coverage)


# --- Policy checks, exports (slice 4) ----------------------------------------------------------------------------


@router.get("/rule-check", response_model=RuleCheck)
def get_rule_check(issue_id: str, value: float, settings: Settings = Depends(settings_dep),
                   _: Principal = Depends(current_user)) -> dict:  # fmt: skip
    try:
        return vote_report.rule_check(PolicyStore(require_dsn(settings)).active(POLICY)["positions"], issue_id, value)
    except vote_report.UnknownCheck as e:
        raise HTTPException(422, str(e)) from None


@router.get("/catalogue", response_model=Catalogue)
def get_catalogue(_: Principal = Depends(current_user)) -> dict:
    return vote_report.catalogue()


@router.post("/preview", response_model=PreviewResult, response_model_by_alias=True)
def post_preview(body: PreviewIn, settings: Settings = Depends(settings_dep),
                 _: Principal = Depends(require_role("analyst"))) -> dict:  # fmt: skip
    try:
        validate_voting_guidelines(body.content)
    except (ValueError, KeyError, TypeError) as e:
        raise HTTPException(422, str(e)) from None
    return _run(settings, vote_report.preview, PolicyStore(require_dsn(settings)).active(POLICY), body.content)


@router.get("/rules/starter", response_model=RulesContent)
def get_rules_starter(settings: Settings = Depends(settings_dep), _: Principal = Depends(current_user)) -> dict:
    """The active positions with the bundled starter rules and their tests."""
    return voting_rules.starter(PolicyStore(require_dsn(settings)).active(POLICY)["positions"])


@router.get("/rules/facts", response_model=list[FactEntry])
def get_rules_facts(_: Principal = Depends(current_user)) -> list[dict]:
    """The fact catalogue a rule may read, without the extraction prompts."""
    return [{k: v for k, v in e.items() if k != "prompt"} for e in voting.CATALOGUE.values()]


@router.post("/rules/check", response_model=RulesCheck)
def post_rules_check(body: PreviewIn, _: Principal = Depends(require_role("analyst"))) -> dict:
    """Errors and warnings of the rules in a version's content, and its tests run: 200 even with errors (no tests then)."""
    checked = voting_rules.check(body.content)
    ran = [] if checked.errors else voting_rules_tests.run_tests(body.content)
    left = [] if checked.errors else voting_rules_tests.untested(body.content, ran)
    return {**checked, "tests": ran, "untested": left}


def _backtest_out(doc: dict, with_changes: bool) -> dict:
    result = doc.get("result") or {"seasons": {}, "total": None, "changes": [], "changes_total": 0}
    keys = ("backtest_id", "status", "version", "baseline_version", "vote_source", "provider", "created_by", "created_at", "error")
    out = {**{k: doc[k] for k in keys}, "years": doc["seasons"], **result}
    return out if with_changes else {**out, "changes": []}


@router.post("/backtests", status_code=202)
def post_backtest(body: BacktestIn, settings: Settings = Depends(settings_dep), principal: Principal = Depends(require_role("analyst"))) -> dict:
    return start_backtest(body, settings, principal)


def start_backtest(body: BacktestIn, settings: Settings, principal: Principal) -> dict:
    dsn = require_dsn(settings)
    try:
        vote_backtest.check_request(dsn, body.model_dump())
    except vote_store.NotFound as e:
        raise HTTPException(404, str(e)) from None
    except vote_backtest.BadBacktest as e:
        raise HTTPException(422, str(e)) from None
    backtest_id = voting_backtest.create(dsn, body.model_dump(), principal.user_id)
    try:
        enqueue(dsn, "vote_backtest", {"backtest_id": backtest_id, "settings": settings_patch(settings)})
    except Exception:  # no job: nothing would ever end the backtest
        voting_backtest.fail(dsn, backtest_id, "The backtest could not be started")
        raise
    return {"backtest_id": backtest_id}


@router.get("/backtests", response_model=list[Backtest])
def list_backtests(version: int | None = None, settings: Settings = Depends(settings_dep), _: Principal = Depends(current_user)) -> list[dict]:
    return [_backtest_out(d, False) for d in voting_backtest.listed(require_dsn(settings), version)]


@router.get("/backtests/{backtest_id}", response_model=Backtest)
def get_backtest(backtest_id: str, settings: Settings = Depends(settings_dep), _: Principal = Depends(current_user)) -> dict:
    doc = voting_backtest.get(require_dsn(settings), backtest_id)
    if doc is None:
        raise HTTPException(404, f"Unknown backtest {backtest_id}")
    return _backtest_out(doc, True)


@router.get("/audit/events", response_model=list[AuditEvent])
def get_audit_events(limit: int = 50, settings: Settings = Depends(settings_dep), _: Principal = Depends(current_user)) -> list[dict]:
    return _run(settings, vote_report.audit_events, max(1, min(limit, 500)))


@router.get("/providers", response_model=list[str])
def get_providers(settings: Settings = Depends(settings_dep), _: Principal = Depends(current_user)) -> list[str]:
    return _run(settings, vote_report.providers)


@router.get("/export.csv")
def get_export_csv(meeting_id: str, settings: Settings = Depends(settings_dep), _: Principal = Depends(current_user)) -> Response:
    return Response(_run(settings, vote_report.export_csv, meeting_id), media_type="text/csv")


@router.get("/significant-votes.json", response_model=list[SignificantVote])
def get_significant_votes(year: int | None = None, settings: Settings = Depends(settings_dep), _: Principal = Depends(current_user)) -> list[dict]:
    return _run(settings, vote_report.significant_votes, year)


# --- Split voting per client mandate (slice 5) -------------------------------------------------------------------


@router.get("/meetings/{meeting_id}/split", response_model=SplitMatrix)
def get_split(meeting_id: str, settings: Settings = Depends(settings_dep), _: Principal = Depends(current_user)) -> dict:
    return _run(settings, vote_split.split, overlay.client_mandates(build_portfolio_store(settings)), meeting_id)


@router.get("/split-summary", response_model=SplitSummary)
def get_split_summary(settings: Settings = Depends(settings_dep), _: Principal = Depends(current_user)) -> dict:
    return _run(settings, vote_split.split_summary, overlay.client_mandates(build_portfolio_store(settings)))


@router.get("/export-split.csv")
def get_export_split_csv(meeting_id: str, settings: Settings = Depends(settings_dep), _: Principal = Depends(current_user)) -> Response:
    mandates = overlay.client_mandates(build_portfolio_store(settings))
    return Response(_run(settings, vote_split.export_csv, mandates, meeting_id), media_type="text/csv")
