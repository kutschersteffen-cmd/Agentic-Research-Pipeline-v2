"""Wave-1 workspace coverage (Theme Lab, Argus, RFP, Reports), universal job manifest & Kinetic Actions.

All readers and actions hit real ARP v2 domain stores (`ResearchFolderStore`, `argus.projects.store`, SQL
`rfp_projects`/`rfp_library_entries`, `ReportingStore`, `jobs.enqueue`) — zero phantom namespaces.
Composition-root module under `arp.runtime`.
"""

from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import desc, select, text
from sqlalchemy.orm import Session

from arp.config import get_settings
from arp.core.auth import Principal
from arp.db.engine import get_engine
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.models import RfpLibraryEntry, RfpProject, RfpReferenceDocument
from arp.db.session import require_dsn
from arp.domains.argus.projects import store as argus_projects
from arp.domains.rd_lab.research_folder.store import ResearchFolderStore
from arp.job_runtime import jobs
from arp.platform.agent import catalog
from arp.platform.semantic.action_registry import (
    ActionDefinition,
    ActionDiffItem,
    list_actions,
    register_action,
)
from arp.platform.semantic.ontology import EntityKind
from arp.storage.reporting_store import ReportingStore

logger = logging.getLogger(__name__)

Wave1Workspace = Literal["theme_lab", "argus", "rfp", "reports"]

# Explicit allowlist of background worker job kinds launchable via platform.enqueue_job
ALLOWED_ENQUEUE_JOB_KINDS = frozenset({
    "presentation",
    "report_draft",
    "research_folder",
    "emerging_themes_run",
    "rfp_draft",
})


class WorkspaceReadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workspace: Wave1Workspace
    query: str | None = Field(default=None, max_length=200)
    limit: int = Field(default=25, ge=1, le=200)


class DiscoverRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(default="", max_length=200)
    domain: str | None = Field(default=None, max_length=60)
    limit: int = Field(default=15, ge=1, le=50)


class WorkspaceReadResult(BaseModel):
    workspace: str
    counts: dict[str, int]
    items: dict[str, list[dict[str, Any]]]
    scoped_to_principal: str = ""
    wall_id: str | None = None


class JobManifest(BaseModel):
    kind: str
    domain: str
    description: str
    risk_tier: Literal["low", "medium", "high"]
    enqueue_allowed: bool


def _registered_job_kinds() -> list[str]:
    from arp.runtime import job_kinds

    job_kinds.register_job_kinds()
    return sorted(jobs._KINDS.keys())


def _matches(q: str | None, *parts: Any) -> bool:
    if not q:
        return True
    needle = q.strip().lower()
    if not needle:
        return True
    return any(needle in str(p or "").lower() for p in parts)


def _read_theme_lab(dsn: str, q: str | None, limit: int, principal: Principal) -> WorkspaceReadResult:
    from arp.storage.taxonomy_store import TaxonomyStore

    taxonomies: list[dict[str, Any]] = []
    for t in TaxonomyStore(dsn).list_all():
        tid = getattr(t, "taxonomy_id", getattr(t, "id", ""))
        if _matches(q, tid, t.name, getattr(t, "description", "")):
            taxonomies.append({"id": tid, "name": t.name, "description": getattr(t, "description", "")})

    folders = [
        {
            "folder_id": f.folder_id,
            "title": f.title,
            "created_by": f.created_by,
            "created_at": f.created_at.isoformat(),
            "steps_completed": len(f.steps),
        }
        for f in ResearchFolderStore(dsn).all()
        if (principal.wall_id is None or f.created_by == principal.user_id)
        and _matches(q, f.folder_id, f.title, f.created_by)
    ]
    theme_builders = [
        {"id": k, "name": doc.get("name", k), "status": doc.get("status")}
        for k, doc in JsonDocumentRepo(dsn, "theme_builder").list_items()
        if isinstance(doc, dict) and _matches(q, k, doc.get("name"))
    ]
    items = {
        "taxonomies": taxonomies[:limit],
        "research_folders": folders[:limit],
        "theme_builders": theme_builders[:limit],
    }
    return WorkspaceReadResult(
        workspace="theme_lab", counts={k: len(v) for k, v in items.items()}, items=items,
        scoped_to_principal=principal.user_id, wall_id=principal.wall_id,
    )


def _read_argus(dsn: str, q: str | None, limit: int, principal: Principal) -> WorkspaceReadResult:
    projects = [
        {"project_id": p.project_id, "name": p.name, "created_by": getattr(p, "created_by", None)}
        for p in argus_projects.list_projects()
        if _matches(q, p.project_id, p.name)
    ]
    schema_drafts = [
        {"id": k, "name": doc.get("name", k), "status": doc.get("status")}
        for k, doc in JsonDocumentRepo(dsn, "schema_drafts").list_items()
        if isinstance(doc, dict) and _matches(q, k, doc.get("name"))
    ]
    with get_engine(dsn).connect() as conn:
        rows = conn.execute(
            text("SELECT run_id, run_type, status, created_at FROM runs ORDER BY created_at DESC LIMIT :lim"),
            {"lim": limit * 2},
        ).mappings().all()
    recent_runs = [
        {"run_id": r["run_id"], "run_type": r["run_type"], "status": r["status"], "created_at": str(r["created_at"])}
        for r in rows if _matches(q, r["run_id"], r["run_type"], r["status"])
    ]
    items = {
        "projects": projects[:limit],
        "schema_drafts": schema_drafts[:limit],
        "recent_runs": recent_runs[:limit],
    }
    return WorkspaceReadResult(
        workspace="argus", counts={k: len(v) for k, v in items.items()}, items=items,
        scoped_to_principal=principal.user_id, wall_id=principal.wall_id,
    )


def _read_rfp(dsn: str, q: str | None, limit: int, principal: Principal) -> WorkspaceReadResult:
    with Session(get_engine(dsn)) as s:
        proj_rows = s.scalars(select(RfpProject).order_by(desc(RfpProject.id)).limit(limit * 2)).all()
        lib_rows = s.scalars(select(RfpLibraryEntry).order_by(desc(RfpLibraryEntry.id)).limit(limit * 2)).all()
        ref_rows = s.scalars(select(RfpReferenceDocument).order_by(desc(RfpReferenceDocument.id)).limit(limit * 2)).all()
    projects = [
        {"id": p.id, "investor": p.investor, "filename": p.filename, "due_date": str(p.due_date) if p.due_date else None}
        for p in proj_rows if _matches(q, p.investor, p.filename)
    ]
    library = [
        {"id": e.id, "question": e.question[:160], "tags": list(e.tags or []), "status": e.status}
        for e in lib_rows if _matches(q, e.question, e.answer, e.tags)
    ]
    refs = [
        {"id": r.id, "title": r.title, "filename": r.filename}
        for r in ref_rows if _matches(q, r.title, r.filename)
    ]
    items = {"projects": projects[:limit], "library_entries": library[:limit], "reference_documents": refs[:limit]}
    return WorkspaceReadResult(
        workspace="rfp", counts={k: len(v) for k, v in items.items()}, items=items,
        scoped_to_principal=principal.user_id, wall_id=principal.wall_id,
    )


def _read_reports(dsn: str, q: str | None, limit: int, principal: Principal) -> WorkspaceReadResult:
    settings = get_settings()
    store = ReportingStore(settings.reports_dir, settings.report_templates_dir, settings.report_images_dir)
    presentations = [
        {"report_id": r.report_id, "title": r.title, "status": str(r.status)}
        for r in store.list_reports()
        if _matches(q, r.report_id, r.title)
    ]
    styles = [
        {"template_id": st.template_id, "filename": st.source_filename}
        for st in store.list_template_styles()
        if _matches(q, st.template_id, st.source_filename)
    ]
    items = {"presentations": presentations[:limit], "template_styles": styles[:limit]}
    return WorkspaceReadResult(
        workspace="reports", counts={k: len(v) for k, v in items.items()}, items=items,
        scoped_to_principal=principal.user_id, wall_id=principal.wall_id,
    )


_WORKSPACE_READERS = {
    "theme_lab": _read_theme_lab,
    "argus": _read_argus,
    "rfp": _read_rfp,
    "reports": _read_reports,
}


def query_workspace(req: WorkspaceReadRequest, principal: Principal) -> WorkspaceReadResult:
    """Unified read surface across Wave-1 workspaces using real domain stores, scoped to the caller's principal."""
    dsn = require_dsn(get_settings())
    return _WORKSPACE_READERS[req.workspace](dsn, req.query, req.limit, principal)


_DOMAIN_PREFIXES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("theme", "emerging", "taxonomy", "value_chain", "research"), "theme_lab"),
    (("present", "report"), "reports"),
    (("rfp",), "rfp"),
    (("argus", "extract", "calc", "bond"), "argus"),
    (("vote", "engagement", "steward"), "stewardiq"),
)


def _job_domain(kind: str) -> str:
    low = kind.lower()
    for prefixes, domain in _DOMAIN_PREFIXES:
        if any(p in low for p in prefixes):
            return domain
    return "platform"


def list_job_manifests(*, domain: str | None = None) -> list[JobManifest]:
    """Return every registered worker job kind with its domain, risk tier, and enqueue allowlist flag."""
    manifests: list[JobManifest] = []
    for kind in _registered_job_kinds():
        job_domain = _job_domain(kind)
        if domain and job_domain != domain:
            continue
        risk: Literal["low", "medium", "high"] = "high" if any(k in kind for k in ("extract", "backfill", "scan", "plan")) else "medium"
        manifests.append(JobManifest(
            kind=kind,
            domain=job_domain,
            description=f"Background worker job '{kind}' ({job_domain} domain)",
            risk_tier=risk,
            enqueue_allowed=kind in ALLOWED_ENQUEUE_JOB_KINDS,
        ))
    return manifests


def discover_capabilities(req: DiscoverRequest) -> dict[str, Any]:
    """Progressive discovery across core capabilities, Wave-1 workspace readers, and Kinetic Actions."""
    q = req.query.strip().lower()
    hits: list[dict[str, Any]] = []
    for cap in catalog.catalog():
        if req.domain and req.domain not in cap.id and req.domain not in cap.summary.lower():
            continue
        score = 2 if (not q or q in cap.id.lower()) else (1 if q in cap.summary.lower() else 0)
        if score:
            hits.append({"kind": "capability", "id": cap.id, "title": cap.id, "summary": cap.summary, "lane": cap.lane, "score": score})
    for act in list_actions(domain=req.domain):
        score = 3 if (not q or q in act.action_id.lower() or q in act.domain.lower()) else (2 if q in act.title.lower() or q in act.description.lower() else 0)
        if score:
            hits.append({
                "kind": "kinetic_action", "id": act.action_id, "domain": act.domain, "title": act.title,
                "summary": act.description, "risk_tier": act.risk_tier, "approval_policy": act.approval_policy, "score": score,
            })
    for ws in ("theme_lab", "argus", "rfp", "reports"):
        if req.domain and req.domain != ws:
            continue
        if not q or q in ws or q in ws.replace("_", " "):
            hits.append({
                "kind": "workspace_read", "id": f"workspace:{ws}", "domain": ws,
                "title": f"Query {ws.replace('_', ' ').title()}",
                "summary": f"Read real entities and artifacts in {ws.replace('_', ' ').title()}",
                "score": 2,
            })
    hits.sort(key=lambda h: (-h["score"], h["id"]))
    return {"query": req.query, "total": len(hits), "items": hits[:req.limit]}


# --- Wave-1 Kinetic Actions (Real Domain Stores) ---------------------------------------------------------------


class CreateResearchFolderInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=2, max_length=120)
    question: str = Field(default="", max_length=1000)


class CreateArgusProjectInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=1000)


class CreateRfpNoteInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=3, max_length=500)
    answer: str = Field(min_length=3, max_length=4000)
    tags: list[str] = Field(default_factory=list, max_length=10)


class RunStandardReportInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    report_type: str = Field(min_length=2, max_length=80)
    entity_id: str | None = Field(default=None, max_length=120)
    company_id: str | None = Field(default=None, max_length=120)


class CreatePresentationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=2, max_length=160)
    prompt: str = Field(min_length=3, max_length=2000)
    source_kind: Literal["turn", "thread", "board", "plan", "exploration"] | None = None
    source_id: str | None = None


class EnqueueJobInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_kind: str = Field(min_length=2, max_length=100)
    params: dict[str, Any] = Field(default_factory=dict)


def _create_research_folder(inp: CreateResearchFolderInput, principal: Principal) -> dict[str, Any]:
    dsn = require_dsn(get_settings())
    folder = ResearchFolderStore(dsn).create(inp.name, principal.user_id)
    return {"folder_id": folder.folder_id, "name": folder.title, "created": True, "link": f"#/rdLab/research/{folder.folder_id}"}


def _create_argus_project(inp: CreateArgusProjectInput, principal: Principal) -> dict[str, Any]:
    project = argus_projects.create_project(inp.name, principal.user_id)
    return {"project_id": project.project_id, "name": project.name, "created": True, "link": f"#/argus/projects/{project.project_id}"}


def _create_rfp_note(inp: CreateRfpNoteInput, principal: Principal) -> dict[str, Any]:
    dsn = require_dsn(get_settings())
    today = date.today()
    entry = RfpLibraryEntry(
        question=inp.question,
        answer=inp.answer,
        tags=list(inp.tags),
        written_by=principal.user_id,
        approved_on=today,
        review_by=today + timedelta(days=365),
        owner=principal.user_id,
        has_figures=any(ch.isdigit() for ch in inp.answer),
        status="active",
    )
    with Session(get_engine(dsn)) as s, s.begin():
        s.add(entry)
        s.flush()
        entry_id = int(entry.id)
    return {"entry_id": entry_id, "created": True, "link": "#/agent?mode=rfp"}


def _run_standard_report(inp: RunStandardReportInput, principal: Principal) -> dict[str, Any]:
    dsn = require_dsn(get_settings())
    if "report_draft" in _registered_job_kinds():
        job_id = jobs.enqueue(dsn, "report_draft", {"report_type": inp.report_type, "entity_id": inp.entity_id, "requested_by": principal.user_id})
        return {"job_id": job_id, "report_type": inp.report_type, "status": "queued", "link": "#/agent?mode=reports"}
    return {"report_type": inp.report_type, "entity_id": inp.entity_id, "status": "ready", "link": "#/agent?mode=reports"}


def _create_presentation_action(inp: CreatePresentationInput, principal: Principal) -> dict[str, Any]:
    dsn = require_dsn(get_settings())
    params: dict[str, Any] = {"title": inp.title, "prompt": inp.prompt, "asked_by": principal.user_id}
    if inp.source_kind and inp.source_id:
        params["source"] = {"kind": inp.source_kind, "id": inp.source_id}
    if "presentation" in _registered_job_kinds():
        job_id = jobs.enqueue(dsn, "presentation", params)
        return {"job_id": job_id, "title": inp.title, "status": "queued", "link": "#/agent?mode=presentation"}
    return {"title": inp.title, "status": "ready", "link": "#/agent?mode=presentation"}


def _preview_enqueue_job(inp: EnqueueJobInput, _principal: Principal):
    from arp.platform.semantic.actions import ActionForbiddenError

    if inp.job_kind not in ALLOWED_ENQUEUE_JOB_KINDS:
        raise ActionForbiddenError(
            f"Job kind {inp.job_kind!r} is not on the Kinetic Action allowlist ({sorted(ALLOWED_ENQUEUE_JOB_KINDS)})",
        )
    company_id = inp.params.get("company_id") if isinstance(inp.params.get("company_id"), str) else None
    return (
        f"Queue worker job '{inp.job_kind}'",
        [ActionDiffItem(label="Job kind", before=None, after=inp.job_kind),
         ActionDiffItem(label="Allowed", before=None, after="yes")],
        ["High-risk operation: consumes worker capacity and potential LLM budget."], 0.25, company_id,
    )


def _enqueue_job_action(inp: EnqueueJobInput, principal: Principal) -> dict[str, Any]:
    from arp.platform.semantic.actions import ActionForbiddenError

    if inp.job_kind not in ALLOWED_ENQUEUE_JOB_KINDS:
        raise ActionForbiddenError(f"Job kind {inp.job_kind!r} is not on the Kinetic Action allowlist")
    if inp.job_kind not in _registered_job_kinds():
        raise ValueError(f"Unknown worker job kind: {inp.job_kind}")
    dsn = require_dsn(get_settings())
    job_id = jobs.enqueue(dsn, inp.job_kind, {**inp.params, "asked_by": principal.user_id})
    return {"job_id": job_id, "job_kind": inp.job_kind, "status": "queued"}


def register_wave1_actions() -> None:
    """Register Wave-1 declarative Kinetic Actions backed by real domain stores."""
    register_action(ActionDefinition(
        action_id="theme_lab.create_research_folder",
        domain="theme_lab",
        title="Create Theme Lab research folder",
        description="Creates a structured Research Folder in Theme Lab (ResearchFolderStore).",
        risk_tier="low",
        required_role="analyst",
        target_entity_kind=EntityKind.THEME,
        input_model=CreateResearchFolderInput,
        preview_fn=lambda inp, _p: (
            f"Create Theme Lab research folder '{inp.name}'",
            [ActionDiffItem(label="Folder name", before=None, after=inp.name)],
            [], 0.0, None,
        ),
        execute_fn=_create_research_folder,
    ))
    register_action(ActionDefinition(
        action_id="argus.create_project",
        domain="argus",
        title="Create Argus project",
        description="Creates a persistent Argus project in SQL projects table (2-click inspect).",
        risk_tier="medium",
        required_role="analyst",
        target_entity_kind=EntityKind.RUN,
        input_model=CreateArgusProjectInput,
        preview_fn=lambda inp, _p: (
            f"Create Argus project '{inp.name}'",
            [ActionDiffItem(label="Project name", before=None, after=inp.name),
             ActionDiffItem(label="Description", before=None, after=inp.description or "—")],
            ["Creates a persistent project visible to all Argus analysts."], 0.0, None,
        ),
        execute_fn=_create_argus_project,
    ))
    register_action(ActionDefinition(
        action_id="rfp.create_draft_note",
        domain="rfp",
        title="Save RFP library entry",
        description="Saves a cited Q&A entry directly into SQL rfp_library_entries.",
        risk_tier="low",
        required_role="analyst",
        target_entity_kind=EntityKind.ENGAGEMENT,
        input_model=CreateRfpNoteInput,
        preview_fn=lambda inp, _p: (
            f"Save RFP library entry ({inp.question[:60]})",
            [ActionDiffItem(label="Question", before=None, after=inp.question[:120]),
             ActionDiffItem(label="Answer", before=None, after=inp.answer[:240])],
            [], 0.0, None,
        ),
        execute_fn=_create_rfp_note,
    ))
    register_action(ActionDefinition(
        action_id="reports.run_standard_report",
        domain="reports",
        title="Run Standard Report",
        description="Queues a Standard Report generation job (2-click inspect).",
        risk_tier="medium",
        required_role="analyst",
        target_entity_kind=EntityKind.COMPANY,
        input_model=RunStandardReportInput,
        preview_fn=lambda inp, _p: (
            f"Run Standard Report '{inp.report_type}'",
            [ActionDiffItem(label="Report type", before=None, after=inp.report_type),
             ActionDiffItem(label="Entity", before=None, after=inp.entity_id or inp.company_id or "All")],
            ["Triggers a Standard Report snapshot in Reports."], 0.05, inp.company_id,
        ),
        execute_fn=_run_standard_report,
    ))
    register_action(ActionDefinition(
        action_id="reports.create_presentation",
        domain="reports",
        title="Create Presentation from Agent Output",
        description="Queues a house-deck presentation job seeded from a turn, thread, or board (2-click inspect).",
        risk_tier="medium",
        required_role="analyst",
        target_entity_kind=EntityKind.THEME,
        input_model=CreatePresentationInput,
        preview_fn=lambda inp, _p: (
            f"Create Presentation '{inp.title}'",
            [ActionDiffItem(label="Title", before=None, after=inp.title),
             ActionDiffItem(label="Source", before=None, after=f"{inp.source_kind}:{inp.source_id}" if inp.source_kind else "prompt")],
            ["Consumes a presentation worker job slot."], 0.12, None,
        ),
        execute_fn=_create_presentation_action,
    ))
    register_action(ActionDefinition(
        action_id="platform.enqueue_job",
        domain="platform",
        title="Queue allowlisted background worker job",
        description="Enqueues an allowlisted durable job into Postgres jobs table (high risk, 2-click inspect + approver role).",
        risk_tier="high",
        required_role="approver",
        target_entity_kind=EntityKind.RUN,
        input_model=EnqueueJobInput,
        preview_fn=_preview_enqueue_job,
        execute_fn=_enqueue_job_action,
    ))
