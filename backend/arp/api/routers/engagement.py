from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, StringConstraints

from arp.api.auth import Principal, current_user
from arp.api.deps import get_engagement_store, settings_dep
from arp.config import Settings
from arp.db import company_view as view
from arp.db.models import Company
from arp.db.session import require_dsn, transaction
from arp.domains.stewardiq import war_room
from arp.domains.stewardiq.agents.reporting_agent import compile_report
from arp.domains.stewardiq.agents.triggers import (
    ControversySignal,
    StaticControversySource,
    run_trigger_screen,
    scan_for_stalled_issues,
)
from arp.domains.stewardiq.desk.engagements import open_on_named_theme
from arp.schemas.common import CompanyRef
from arp.schemas.engagement import Contact, EscalationStage, IssueSeverity, IssueStatus, TriggerSource
from arp.storage.postgres_engagement_store import PostgresEngagementStore as EngagementStore

router = APIRouter(prefix="/api/engagement", tags=["engagement"])


def _get_record_or_404(store: EngagementStore, company_id: str):
    record = store.get(company_id)
    if record is None:
        raise HTTPException(404, "Engagement record not found")
    return record


def _get_issue_or_404(record, issue_id: str):
    for issue in record.issues:
        if issue.issue_id == issue_id:
            return issue
    raise HTTPException(404, "Issue not found")


@router.get("/records")
def list_records(store: EngagementStore = Depends(get_engagement_store)) -> dict:
    return {"records": [r.model_dump(mode="json") for r in store.list_all()]}


class CreateRecordRequest(BaseModel):
    company_id: str
    name: str
    sector: str | None = None


@router.post("/records")
def create_record(req: CreateRecordRequest, store: EngagementStore = Depends(get_engagement_store)) -> dict:
    return store.get_or_create(req.company_id, req.name, req.sector).model_dump(mode="json")


@router.get("/records/{company_id}")
def get_record(company_id: str, store: EngagementStore = Depends(get_engagement_store)) -> dict:
    return _get_record_or_404(store, company_id).model_dump(mode="json")


def _valid_email(email: str) -> bool:
    """No spaces, one `@` with text before it, and a dotted domain after it (spec B14). No dependency."""
    local, at, domain = email.partition("@")
    return (
        bool(at) and bool(local) and "@" not in domain and not any(ch.isspace() for ch in email)
        and "." in domain and not domain.startswith(".") and not domain.endswith(".")
    )


@router.post("/records/{company_id}/contacts")
def add_contact(company_id: str, contact: Contact, store: EngagementStore = Depends(get_engagement_store)) -> dict:
    # Checked here, not on the stored model, so records already holding a bad address still load.
    if contact.email and not _valid_email(contact.email):
        raise HTTPException(422, "Enter a valid email address, or leave it empty.")
    return store.add_contact(company_id, contact).model_dump(mode="json")


class OpenIssueRequest(BaseModel):
    theme: str
    severity: IssueSeverity = IssueSeverity.MEDIUM
    source_detail: str = ""
    sector: str | None = None


@router.post("/records/{company_id}/issues")
def open_issue(company_id: str, req: OpenIssueRequest, name: str, store: EngagementStore = Depends(get_engagement_store)) -> dict:
    record, issue = store.open_issue(
        company_id, name, theme=req.theme, severity=req.severity, source=TriggerSource.ANALYST_RAISED, source_detail=req.source_detail, sector=req.sector
    )
    return {"record": record.model_dump(mode="json"), "issue_id": issue.issue_id}


class StartEngagementRequest(BaseModel):
    theme: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    reason: str = ""
    severity: IssueSeverity = IssueSeverity.MEDIUM


class StartedEngagement(BaseModel):
    engagement_id: str


@dataclass(frozen=True)
class RegistryCompany:
    registry_id: UUID
    name: str
    sector: str | None
    stewardship_id: str  # the stewardship company that stands for it, stored or not yet


def registry_company(settings: Settings, ref: str) -> RegistryCompany:
    """The registry company behind any ref the ledger takes; 404 for an unknown one."""
    with transaction(require_dsn(settings)) as session:
        registry_id = view.resolve_ref(session, ref)
        if registry_id is None:
            raise HTTPException(404, "Company not found")
        company = session.get(Company, registry_id)
        return RegistryCompany(registry_id, company.name, company.sector, war_room.stewardship_company_id(session, registry_id))


def open_engagement(store: EngagementStore, company: RegistryCompany, req: StartEngagementRequest) -> str:
    _, issue = store.open_issue(
        company.stewardship_id, company.name, theme=req.theme, severity=req.severity, source=TriggerSource.ANALYST_RAISED,
        source_detail=req.reason.strip(), sector=company.sector, company_uuid=company.registry_id)
    return issue.issue_id


@router.post("/companies/{ref}/issues", status_code=201)
def start_engagement(
    ref: str, req: StartEngagementRequest, settings: Settings = Depends(settings_dep), store: EngagementStore = Depends(get_engagement_store),
) -> StartedEngagement:
    """Starts an engagement with a registry company (any ref the ledger takes) from its company page; one per desk theme."""
    company = registry_company(settings, ref)
    with store.lock(company.stewardship_id) as session:
        if open_on_named_theme(session, str(company.registry_id), req.theme):
            raise HTTPException(409, f"There is already an open engagement on {req.theme}.")
        return StartedEngagement(engagement_id=open_engagement(store, company, req))


class EscalateRequest(BaseModel):
    stage: EscalationStage
    reason: str = ""


@router.post("/records/{company_id}/issues/{issue_id}/escalate")
def escalate_issue(
    company_id: str,
    issue_id: str,
    req: EscalateRequest,
    store: EngagementStore = Depends(get_engagement_store),
    principal: Principal = Depends(current_user),
) -> dict:
    """The non-negotiable escalation-lever human checkpoint -- this is the
    only code path that can move an issue's escalation_stage."""
    issue = _get_issue_or_404(_get_record_or_404(store, company_id), issue_id)
    if issue.status in (IssueStatus.RESOLVED, IssueStatus.CLOSED):
        raise HTTPException(409, "A resolved or closed issue cannot be escalated.")
    return store.set_escalation_stage(company_id, issue_id, req.stage, principal.name, req.reason).model_dump(mode="json")


class TriggerScanRequest(BaseModel):
    companies: list[CompanyRef]
    signals: list[ControversySignal]


@router.post("/trigger-scan")
async def trigger_scan(req: TriggerScanRequest, store: EngagementStore = Depends(get_engagement_store)) -> dict:
    """Runs the trigger & detection layer against a caller-supplied
    controversy signal set (no real data-provider integration is wired up
    yet -- see docs/ENGAGEMENT_VOTING_ARCHITECTURE.md #8) plus an SLA sweep
    over existing issues."""
    source = StaticControversySource(req.signals)
    events = await run_trigger_screen(req.companies, source, store)
    settings = settings_dep()
    events += scan_for_stalled_issues(store, settings.engagement_sla_days)
    listed = {c.company_id for c in req.companies}
    unlisted = [s.company_id for s in req.signals if s.company_id not in listed]
    return {
        "events": [e.model_dump(mode="json") for e in events],
        "unlisted_signals": {"count": len(unlisted), "company_ids": sorted(set(unlisted))},
    }


@router.get("/report")
def report(period_label: str, store: EngagementStore = Depends(get_engagement_store)) -> dict:
    """Reporting Agent: compiles a stewardship report for `period_label`."""
    return compile_report(store.list_all(), period_label).model_dump(mode="json")
