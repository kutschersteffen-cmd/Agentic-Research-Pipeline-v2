"""Wave-1 Palantir-style domain coverage (Theme Lab, Argus, RFP, Reports), Universal Job Manifests,
and Progressive Capability Discovery (`discover_capabilities`), registered by `container.py::wire()`.

Reads use existing domain stores/tables read-only; mutations go strictly through `action_registry` with
`low` (1-click) and `medium`/`high` (2-click `preview_hash`) enforcement and immutable `ActionReceipt` logs.
"""

from __future__ import annotations

import re
import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

from arp.config import get_settings
from arp.core.auth import Principal
from arp.db.engine import get_engine
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.session import require_dsn
from arp.platform.agent.catalog import catalog
from arp.platform.semantic import action_registry
from arp.platform.semantic.action_registry import ActionDefinition
from arp.platform.semantic.actions import ActionKind
from arp.platform.semantic.ontology import EntityKind

_STANDARD_REPORTS: tuple[dict[str, Any], ...] = (
    {"id": "stewardship", "title": "Stewardship Report", "formats": ["pptx", "docx", "pdf", "xlsx"], "domain": "stewardiq"},
    {"id": "voting-season", "title": "Voting Season Report", "formats": ["pptx", "docx", "pdf", "xlsx"], "domain": "stewardiq"},
    {"id": "company", "title": "Company Fact Sheet / Report", "formats": ["pptx", "docx", "pdf", "xlsx"], "domain": "data_hub"},
    {"id": "project-results", "title": "Argus Project Results Report", "formats": ["pptx", "docx", "pdf", "xlsx"], "domain": "argus"},
)


class WorkspaceReadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workspace: Literal["theme_lab", "argus", "rfp", "reports"]
    section: str | None = Field(default=None, max_length=80)
    query: str | None = Field(default=None, max_length=200)
    limit: int = Field(default=25, ge=1, le=200)


class DiscoverCapabilitiesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(default="", max_length=200)
    domain: str | None = Field(default=None, max_length=60)
    kind: Literal["all", "read", "action", "job"] = "all"
    limit: int = Field(default=15, ge=1, le=100)


def _match_text(needle: str, *haystack: Any) -> bool:
    if not needle:
        return True
    q = needle.casefold().strip()
    joined = " ".join(str(x or "") for x in haystack).casefold()
    if q in joined:
        return True
    words = [w for w in re.findall(r"[a-z0-9_]+", q) if len(w) >= 2]
    return bool(words) and all(w in joined for w in words)


def _score_text(needle: str, *haystack: Any) -> int:
    if not needle.strip():
        return 1
    q = needle.casefold().strip()
    joined = " ".join(str(x or "") for x in haystack).casefold()
    score = 10 if q in joined else 0
    for w in re.findall(r"[a-z0-9_]+", q):
        if len(w) >= 2 and w in joined:
            score += 3
    return score


def _safe_repo_items(dsn: str, namespace: str, limit: int, q: str = "") -> list[dict[str, Any]]:
    try:
        items = JsonDocumentRepo(dsn, namespace).list_items()
    except Exception:  # noqa: BLE001 - optional namespace may not have rows yet
        return []
    out: list[dict[str, Any]] = []
    for doc_id, body in items:
        row = {"id": doc_id, **(body if isinstance(body, dict) else {"value": body})}
        if _match_text(q, doc_id, row.get("name"), row.get("title"), row.get("theme"), row.get("status")):
            out.append(row)
        if len(out) >= limit:
            break
    return out


def _read_theme_lab(dsn: str, section: str | None, q: str, limit: int) -> dict[str, Any]:
    """Read Theme Lab (`rd_lab`) workspaces: taxonomies, emerging themes, research folders, calibration, company risks."""
    from arp.storage.taxonomy_store import TaxonomyStore

    out: dict[str, Any] = {"workspace": "theme_lab", "backend_domain": "rd_lab"}
    want = section or "all"
    if want in ("all", "taxonomies"):
        try:
            taxs = TaxonomyStore(dsn).list_taxonomies()
            out["taxonomies"] = [
                {"taxonomy_id": t.taxonomy_id, "name": t.name, "status": getattr(t, "status", None)}
                for t in taxs if _match_text(q, t.taxonomy_id, t.name)
            ][:limit]
        except Exception:  # noqa: BLE001
            out["taxonomies"] = []
    if want in ("all", "research_folders"):
        out["research_folders"] = _safe_repo_items(dsn, "research_folders", limit, q)
    if want in ("all", "emerging_themes"):
        out["emerging_themes"] = _safe_repo_items(dsn, "emerging_themes", limit, q)
    if want in ("all", "company_risks"):
        out["company_risks"] = _safe_repo_items(dsn, "company_risks", limit, q)
    if want in ("all", "theme_builder"):
        out["theme_builder"] = _safe_repo_items(dsn, "theme_builder", limit, q)
    return out


def _read_argus(dsn: str, section: str | None, q: str, limit: int) -> dict[str, Any]:
    """Read Argus projects, extraction schemas/drafts, green bonds, and recent run diagnostics."""
    out: dict[str, Any] = {"workspace": "argus"}
    want = section or "all"
    if want in ("all", "projects"):
        out["projects"] = _safe_repo_items(dsn, "argus_projects", limit, q)
    if want in ("all", "schemas"):
        out["schema_drafts"] = _safe_repo_items(dsn, "schema_drafts", limit, q)
    if want in ("all", "green_bonds"):
        out["green_bonds"] = _safe_repo_items(dsn, "green_bonds", limit, q)
    if want in ("all", "runs"):
        try:
            with get_engine(dsn).connect() as conn:
                rows = conn.execute(
                    text("SELECT run_id, run_type, status, created_at FROM runs ORDER BY created_at DESC LIMIT :lim"),
                    {"lim": limit},
                ).mappings().all()
            out["recent_runs"] = [
                {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in dict(r).items()}
                for r in rows if _match_text(q, r.get("run_id"), r.get("run_type"), r.get("status"))
            ]
        except Exception:  # noqa: BLE001
            out["recent_runs"] = []
    return out


def _read_rfp(dsn: str, section: str | None, q: str, limit: int) -> dict[str, Any]:
    """Read RFP library entries, projects, and draft notes."""
    out: dict[str, Any] = {"workspace": "rfp"}
    want = section or "all"
    if want in ("all", "projects"):
        out["projects"] = _safe_repo_items(dsn, "rfp_projects", limit, q)
    if want in ("all", "library"):
        out["library"] = _safe_repo_items(dsn, "rfp_library", limit, q)
    if want in ("all", "notes"):
        out["notes"] = _safe_repo_items(dsn, "rfp_agent_notes", limit, q)
    return out


def _read_reports(dsn: str, section: str | None, q: str, limit: int) -> dict[str, Any]:
    """Read standard report templates, generated reports, and house-deck presentations."""
    out: dict[str, Any] = {"workspace": "reports"}
    want = section or "all"
    if want in ("all", "standard"):
        out["standard_reports"] = [r for r in _STANDARD_REPORTS if _match_text(q, r["id"], r["title"], r["domain"])]
    if want in ("all", "presentations"):
        out["presentations"] = _safe_repo_items(dsn, "reporting_manifests", limit, q)
    if want in ("all", "deliverables"):
        out["deliverables"] = _safe_repo_items(dsn, "agent_deliverables", limit, q)
    return out


def query_workspace(req: WorkspaceReadRequest, _principal: Principal) -> dict[str, Any]:
    """Read any Wave-1 workspace (`theme_lab`, `argus`, `rfp`, `reports`) with consistent filtering."""
    dsn = require_dsn(get_settings())
    q = req.query or ""
    handlers = {
        "theme_lab": _read_theme_lab,
        "argus": _read_argus,
        "rfp": _read_rfp,
        "reports": _read_reports,
    }
    return handlers[req.workspace](dsn, req.section, q, req.limit)


def list_job_manifests(*, domain: str | None = None) -> list[dict[str, Any]]:
    """Return every registered worker job kind from `arp.job_runtime.jobs` with its domain and risk tier."""
    from arp.job_runtime import jobs as job_runtime

    kinds = getattr(job_runtime, "_KINDS", {}) or {}
    out: list[dict[str, Any]] = []
    for name in sorted(kinds):
        dom = _job_domain(name)
        if domain and dom != domain:
            continue
        out.append({
            "job_kind": name,
            "domain": dom,
            "risk_tier": "medium" if name in {"presentation", "report_draft", "project_calculations"} else "high",
            "approval_policy": "two_click_inspect",
            "trigger_action_id": "platform.enqueue_job",
        })
    return out


def _job_domain(name: str) -> str:
    if any(k in name for k in ("theme", "research_folder", "company_risk", "watch")):
        return "theme_lab"
    if any(k in name for k in ("extract", "schema", "argus", "calculation", "calibration", "green_bond", "involvement", "report_search")):
        return "argus"
    if any(k in name for k in ("vote", "steward", "tracker", "desk")):
        return "stewardiq"
    if any(k in name for k in ("barrier", "transition")):
        return "transition"
    if any(k in name for k in ("report", "presentation", "refine")):
        return "reports"
    if "rfp" in name:
        return "rfp"
    return "platform"


def discover_capabilities(req: DiscoverCapabilitiesRequest) -> dict[str, Any]:
    """Progressive capability discovery across core reads, Wave-1 workspace reads, Kinetic Actions, and worker jobs."""
    entries: list[dict[str, Any]] = []
    if req.kind in ("all", "read"):
        for c in catalog():
            if req.domain and c.domain != req.domain:
                continue
            score = _score_text(req.query, c.id, c.summary, c.domain, c.lane)
            if score > 0:
                entries.append({
                    "kind": "read" if c.effect == "read" else "plan_step",
                    "id": c.id,
                    "domain": c.domain,
                    "lane": c.lane,
                    "summary": c.summary,
                    "score": score,
                })
        for ws, desc in (
            ("theme_lab", "Theme Lab: taxonomies, emerging themes, research folders, theme builder, company risks"),
            ("argus", "Argus: projects, schema drafts/trials, green bonds, extraction run diagnostics"),
            ("rfp", "RFP: projects, questionnaire library, draft notes and exports"),
            ("reports", "Reports: standard reports catalog, presentations, deliverable artifacts"),
        ):
            if req.domain and req.domain not in (ws, "rd_lab"):
                continue
            score = _score_text(req.query, ws, desc, "query_workspace")
            if score > 0:
                entries.append({
                    "kind": "workspace_read",
                    "id": f"workspace:{ws}",
                    "domain": ws,
                    "lane": "semantic",
                    "summary": desc,
                    "score": score,
                })
    if req.kind in ("all", "action"):
        for item in action_registry.list_action_definitions(domain=req.domain):
            score = _score_text(req.query, item.action_id, item.title, item.description, item.domain)
            if score > 0:
                entries.append({
                    "kind": "action",
                    "id": item.action_id,
                    "domain": item.domain,
                    "risk_tier": item.risk_tier,
                    "approval_policy": item.approval_policy,
                    "summary": item.description,
                    "score": score,
                })
    if req.kind in ("all", "job"):
        for j in list_job_manifests(domain=req.domain):
            score = _score_text(req.query, j["job_kind"], j["domain"])
            if score > 0:
                entries.append({
                    "kind": "job",
                    "id": j["job_kind"],
                    "domain": j["domain"],
                    "risk_tier": j["risk_tier"],
                    "approval_policy": j["approval_policy"],
                    "summary": f"Background worker job `{j['job_kind']}` ({j['domain']})",
                    "score": score,
                })
    entries.sort(key=lambda e: (-e["score"], e["kind"], e["id"]))
    return {"query": req.query, "total": len(entries), "items": entries[: req.limit]}


# --- Wave-1 Kinetic Action Input Models & Handlers -------------------------------------------------------------


class CreateResearchFolderInput(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    question: str = Field(min_length=3, max_length=1000)
    tags: list[str] = Field(default_factory=list, max_length=10)


class CreateArgusProjectInput(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=1000)
    schema_id: str | None = Field(default=None, max_length=120)


class CreateRfpNoteInput(BaseModel):
    project_id: str = Field(min_length=1, max_length=120)
    question_ref: str = Field(min_length=1, max_length=200)
    draft_answer: str = Field(min_length=3, max_length=4000)


class RunStandardReportInput(BaseModel):
    report: Literal["stewardship", "voting-season", "company", "project-results"]
    fmt: Literal["pptx", "docx", "pdf", "xlsx"] = "pdf"
    company_id: str | None = Field(default=None, max_length=200)
    project_id: str | None = Field(default=None, max_length=200)


class CreatePresentationActionInput(BaseModel):
    prompt: str = Field(min_length=3, max_length=4000)
    source_kind: Literal["brief", "turn", "thread", "board", "exploration", "plan", "ask"] = "brief"
    source_id: str | None = Field(default=None, max_length=120)
    max_slides: int | None = Field(default=None, ge=3, le=25)
    theme: Literal["light", "dark"] = "dark"


class EnqueueJobInput(BaseModel):
    job_kind: str = Field(min_length=1, max_length=80)
    params: dict[str, Any] = Field(default_factory=dict)
    run_id: str | None = Field(default=None, max_length=120)


def _create_research_folder(req: CreateResearchFolderInput, who: Principal) -> dict[str, Any]:
    dsn = require_dsn(get_settings())
    folder_id = f"rf_{uuid.uuid4().hex[:12]}"
    record = {
        "folder_id": folder_id,
        "name": req.name,
        "question": req.question,
        "tags": req.tags,
        "created_by": who.user_id,
        "status": "open",
    }
    JsonDocumentRepo(dsn, "research_folders").put(folder_id, record)
    return {"folder_id": folder_id, "link": f"#/rdLab/research/{folder_id}", "created": True}


def _create_argus_project(req: CreateArgusProjectInput, who: Principal) -> dict[str, Any]:
    dsn = require_dsn(get_settings())
    project_id = f"proj_{uuid.uuid4().hex[:12]}"
    record = {
        "project_id": project_id,
        "name": req.name,
        "description": req.description,
        "schema_id": req.schema_id,
        "created_by": who.user_id,
        "status": "draft",
    }
    JsonDocumentRepo(dsn, "argus_projects").put(project_id, record)
    return {"project_id": project_id, "link": f"#/argus/projects/{project_id}", "created": True}


def _create_rfp_note(req: CreateRfpNoteInput, who: Principal) -> dict[str, Any]:
    dsn = require_dsn(get_settings())
    note_id = f"rfpn_{uuid.uuid4().hex[:12]}"
    record = {
        "note_id": note_id,
        "project_id": req.project_id,
        "question_ref": req.question_ref,
        "draft_answer": req.draft_answer,
        "created_by": who.user_id,
    }
    JsonDocumentRepo(dsn, "rfp_agent_notes").put(note_id, record)
    return {"note_id": note_id, "project_id": req.project_id, "link": "#/agent/rfp", "saved": True}


def _run_standard_report(req: RunStandardReportInput, who: Principal) -> dict[str, Any]:
    dsn = require_dsn(get_settings())
    req_id = f"stdrep_{uuid.uuid4().hex[:12]}"
    record = {
        "request_id": req_id,
        "report": req.report,
        "format": req.fmt,
        "company_id": req.company_id,
        "project_id": req.project_id,
        "requested_by": who.user_id,
        "download_endpoint": f"/api/reports/standard/{req.report}",
    }
    JsonDocumentRepo(dsn, "agent_deliverables").put(req_id, record)
    return {**record, "link": "#/agent/reports"}


def _create_presentation_action(req: CreatePresentationActionInput, who: Principal) -> dict[str, Any]:
    dsn = require_dsn(get_settings())
    req_id = f"pres_{uuid.uuid4().hex[:12]}"
    record = {
        "request_id": req_id,
        "prompt": req.prompt,
        "source_kind": req.source_kind,
        "source_id": req.source_id,
        "max_slides": req.max_slides,
        "theme": req.theme,
        "created_by": who.user_id,
        "endpoint": "/api/agent/presentations",
    }
    JsonDocumentRepo(dsn, "agent_deliverables").put(req_id, record)
    return {**record, "link": "#/agent?mode=presentation"}


def _enqueue_job_action(req: EnqueueJobInput, who: Principal) -> dict[str, Any]:
    from arp.job_runtime import jobs as job_runtime

    kinds = getattr(job_runtime, "_KINDS", {}) or {}
    if req.job_kind not in kinds:
        raise ValueError(f"unknown worker job_kind: {req.job_kind}")
    dsn = require_dsn(get_settings())
    job_id = job_runtime.enqueue(
        dsn,
        req.job_kind,
        run_id=req.run_id,
        params=dict(req.params),
        asked_by=who.user_id,
    )
    return {"job_id": job_id, "job_kind": req.job_kind, "status": "queued"}


def register_wave1_actions() -> None:
    """Register Wave-1 declarative kinetic actions (Theme Lab, Argus, RFP, Reports, Universal Job Launcher)."""
    defs = (
        ActionDefinition(
            action_id="theme_lab.create_research_folder",
            domain="theme_lab",
            title="Create Theme Lab research folder",
            description="Creates a new Theme Lab research folder and initial research brief.",
            risk_tier="low",
            target_entity_kind=EntityKind.THEME,
            input_model=CreateResearchFolderInput,
            preview_fn=lambda r, _u: {
                "target_entity_id": r.name,
                "summary": f"Create research folder '{r.name}' in Theme Lab.",
                "changes": [
                    {"label": "Folder name", "before": None, "after": r.name},
                    {"label": "Question", "before": None, "after": r.question},
                ],
            },
            execute_fn=_create_research_folder,
            audit_kind=ActionKind.PROPOSE_TAXONOMY_EDIT,
        ),
        ActionDefinition(
            action_id="argus.create_project",
            domain="argus",
            title="Create Argus project",
            description="Creates a draft Argus extraction project with optional schema.",
            risk_tier="low",
            target_entity_kind=EntityKind.RUN,
            input_model=CreateArgusProjectInput,
            preview_fn=lambda r, _u: {
                "target_entity_id": r.name,
                "summary": f"Create draft Argus project '{r.name}'.",
                "changes": [
                    {"label": "Project name", "before": None, "after": r.name},
                    {"label": "Schema", "before": None, "after": r.schema_id or "Not set"},
                ],
            },
            execute_fn=_create_argus_project,
            audit_kind=ActionKind.PROPOSE_REVIEW_RESOLUTION,
        ),
        ActionDefinition(
            action_id="rfp.create_draft_note",
            domain="rfp",
            title="Save RFP draft answer",
            description="Saves an agent-drafted RFP answer note linked to a questionnaire item.",
            risk_tier="low",
            target_entity_kind=EntityKind.DOCUMENT,
            input_model=CreateRfpNoteInput,
            preview_fn=lambda r, _u: {
                "target_entity_id": r.project_id,
                "summary": f"Save draft RFP answer for '{r.question_ref}'.",
                "changes": [{"label": r.question_ref, "before": None, "after": r.draft_answer[:200]}],
            },
            execute_fn=_create_rfp_note,
            audit_kind=ActionKind.PROPOSE_REVIEW_RESOLUTION,
        ),
        ActionDefinition(
            action_id="reports.run_standard_report",
            domain="reports",
            title="Generate Standard Report",
            description="Prepares a standard ARP report (stewardship, voting-season, company, or project-results) in PPTX/DOCX/PDF/XLSX.",
            risk_tier="low",
            target_entity_kind=EntityKind.DOCUMENT,
            input_model=RunStandardReportInput,
            preview_fn=lambda r, _u: {
                "target_entity_id": r.report,
                "company_id": r.company_id,
                "summary": f"Generate '{r.report}' report as {r.fmt.upper()}.",
                "changes": [
                    {"label": "Report template", "before": None, "after": r.report},
                    {"label": "Format", "before": None, "after": r.fmt.upper()},
                ],
            },
            execute_fn=_run_standard_report,
            audit_kind=ActionKind.PROPOSE_REVIEW_RESOLUTION,
        ),
        ActionDefinition(
            action_id="reports.create_presentation",
            domain="reports",
            title="Launch House-Deck Presentation",
            description="Seeds a Present house deck from a brief, chat turn, thread, board, exploration, or plan.",
            risk_tier="low",
            target_entity_kind=EntityKind.DOCUMENT,
            input_model=CreatePresentationActionInput,
            preview_fn=lambda r, _u: {
                "target_entity_id": r.source_id or "brief",
                "summary": f"Create house deck from {r.source_kind} ({r.theme} theme).",
                "changes": [
                    {"label": "Source", "before": None, "after": f"{r.source_kind}:{r.source_id or 'brief'}"},
                    {"label": "Brief", "before": None, "after": r.prompt[:180]},
                ],
            },
            execute_fn=_create_presentation_action,
            audit_kind=ActionKind.PROPOSE_REVIEW_RESOLUTION,
        ),
        ActionDefinition(
            action_id="platform.enqueue_job",
            domain="platform",
            title="Queue background worker job",
            description="Queues any registered ARP worker job (`arp worker run`) after 2-click inspection of job kind and parameters.",
            risk_tier="high",
            target_entity_kind=EntityKind.RUN,
            input_model=EnqueueJobInput,
            preview_fn=lambda r, _u: {
                "target_entity_id": r.run_id or r.job_kind,
                "summary": f"Queue background job `{r.job_kind}`.",
                "changes": [
                    {"label": "Job kind", "before": None, "after": r.job_kind},
                    {"label": "Run ID", "before": None, "after": r.run_id or "(new)"},
                ],
                "warnings": ["Background jobs consume worker slots and may incur LLM costs."],
            },
            execute_fn=_enqueue_job_action,
            audit_kind=ActionKind.PROPOSE_REVIEW_RESOLUTION,
        ),
    )
    for d in defs:
        action_registry.register_action_definition(d)
