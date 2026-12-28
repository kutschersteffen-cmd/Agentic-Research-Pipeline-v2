"""The Inbox tasks without parts outside StewardIQ: failed runs, proposed write-backs (ontology actions) and what was sent back to its author."""

from __future__ import annotations

from contextlib import suppress
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select

from arp.api.inbox import records
from arp.api.inbox.model import (
    Button,
    Context,
    DecisionIn,
    DecisionOut,
    OpenTask,
    Part,
    PartFact,
    Place,
    Section,
    TaskDetail,
    Workspace,
    for_viewer,
    not_found,
    place_for,
    seal,
    single,
    used_elsewhere,
    words,
)
from arp.api.routers import runs, semantic
from arp.db.models import Company
from arp.db.session import transaction
from arp.orchestration.resume import NotResumable, check_resumable
from arp.platform.semantic.actions import ActionReceipt, ActionStatus
from arp.schemas.common import JobStatus, RunManifest

# --- Failed runs -------------------------------------------------------------------------------------------------

FAILED_DAYS = 7
# The workspace of a run type; one that is not here belongs to Agent ARP. Same grouping as `workspaceOf` in frontend/src/lib/runningNow.ts.
RUN_WORKSPACE: dict[str, Workspace] = {
    **dict.fromkeys(("extraction", "transition_plan", "xbrl_fetch"), "Argus View"),
    **dict.fromkeys(("identity", "discovery"), "Data Hub"),
    **dict.fromkeys(("transition_barrier_refresh", "transition_barrier_derivation"), "Design Studio"),
    **dict.fromkeys(("emerging_themes", "taxonomy_research", "theme", "calibration"), "Theme Lab"),
}


def run_title(run: RunManifest) -> str:
    return run.params.get("schema_name") or run.params.get("theme_name") or words(run.run_type)


def _run_task(ctx: Context, run: RunManifest) -> OpenTask:
    done, of = run.completed_count, run.company_count
    return OpenTask(
        id=f"run:{run.run_id}", title=run_title(run), why=f"The run stopped after {done} of {of} companies" if done else "The run failed",
        workspace=RUN_WORKSPACE.get(run.run_type, "Agent ARP"), since=run.created_at, places=[place_for(ctx.principal, role="analyst")],
        href=f"#/argus/run/{run.run_id}" if run.run_type in ("extraction", "transition_plan") else f"#/argus/runs?run={run.run_id}",
    )


def _failed_runs(ctx: Context) -> list[RunManifest]:
    since, hidden = datetime.now(UTC) - timedelta(days=FAILED_DAYS), records.dismissed(ctx)
    return [
        r for r in ctx.run_store.list_runs()
        if r.status == JobStatus.FAILED and datetime.fromisoformat(r.created_at) >= since
        and hidden.get(r.run_id, {}).get("start") != r.updated_at
    ]


def run_tasks(ctx: Context) -> list[OpenTask]:
    return [_run_task(ctx, r) for r in _failed_runs(ctx)]


def _failed_run(ctx: Context, task: str) -> RunManifest:
    run = next((r for r in _failed_runs(ctx) if task == f"run:{r.run_id}"), None)
    if run is None:
        raise not_found()
    return run


def run_detail(ctx: Context, task: str) -> TaskDetail:
    run = _failed_run(ctx, task)
    return single(_run_task(ctx, run), run_title(run))


def run_part(ctx: Context, task: str, key: str) -> Part:
    run = _failed_run(ctx, task)
    row = _run_task(ctx, run)
    buttons = [Button(verb="dismiss", label="Dismiss")]
    try:
        check_resumable(ctx.run_store, run.run_id)
        buttons.insert(0, Button(verb="retry", label="Try again"))
    except NotResumable:
        pass  # it can only be dismissed
    facts = [PartFact(label="Companies done", value=f"{run.completed_count} of {run.company_count}"), PartFact(label="Failed", value=str(run.failed_count))]
    part = Part(title=row.title, facts=facts if run.company_count else [], sections=[Section(title="Why", lines=[run.error or "ARP stored no reason"])],
                buttons=buttons, href=row.href)  # fmt: skip
    return seal(for_viewer(part, row.places[0]), run.updated_at, workspace=row.workspace)


def decide_run(ctx: Context, req: DecisionIn, part: Part) -> DecisionOut:
    run = _failed_run(ctx, req.task)
    if req.verb == "dismiss":
        records.dismiss(ctx, run.run_id, run.updated_at)
        return DecisionOut(label="Dismissed", reopen=True)
    runs.resume_run_endpoint(run.run_id, use_current_settings=False, settings=ctx.settings, run_store=ctx.run_store)
    return DecisionOut(label="Started again", reopen=False)


def reopen_run(ctx: Context, logged: records.Logged) -> None:
    run_id = logged.row.task.removeprefix("run:")
    if logged.row.label != "Dismissed" or run_id not in records.dismissed(ctx):
        raise used_elsewhere(logged.row.workspace)
    records.undismiss(ctx, run_id)


# --- Ontology actions --------------------------------------------------------------------------------------------

_ACTIONS = 500


def _company_names(actions: list[ActionReceipt]) -> dict[str, str]:
    """The stored names behind the actions' companies: the name in a payload is only what its proposer wrote."""
    ids = set()
    for a in actions:
        with suppress(ValueError):
            ids.add(UUID(a.company_id or ""))
    if not ids:
        return {}
    with transaction() as s:
        return {str(i): name for i, name in s.execute(select(Company.id, Company.name).where(Company.id.in_(ids)))}


def _action_task(ctx: Context, a: ActionReceipt, names: dict[str, str]) -> OpenTask:
    kind = words(a.action_kind.value.removeprefix("propose_"))
    return OpenTask(
        id=f"action:{a.action_id}", title=f"{kind}: {names.get(a.company_id or '') or a.company_id or a.target_entity_id}", why=a.rationale, workspace="Data Hub",
        href="#/dataHub", since=a.proposed_at, places=[place_for(ctx.principal, authors=[a.proposed_by])],
    )


def action_tasks(ctx: Context) -> list[OpenTask]:
    found = semantic.list_ontology_actions(status=ActionStatus.PENDING_APPROVAL, company_id=None, action_kind=None, limit=_ACTIONS)
    names = _company_names(found)
    return [_action_task(ctx, a, names) for a in found]


def _action(task: str) -> ActionReceipt:
    found = semantic.get_ontology_action(task.removeprefix("action:"))
    if found.status != ActionStatus.PENDING_APPROVAL:
        raise not_found()
    return found


def action_detail(ctx: Context, task: str) -> TaskDetail:
    action = _action(task)
    row = _action_task(ctx, action, _company_names([action]))
    return single(row, row.title)


def action_part(ctx: Context, task: str, key: str) -> Part:
    a = _action(task)
    row = _action_task(ctx, a, _company_names([a]))
    facts = [PartFact(label="Proposed by", value=a.proposed_by), PartFact(label=words(a.target_entity_kind.value), value=a.target_entity_id)]
    changes = [f"{words(k)}: {words(v) if k == 'change' else v}" for k, v in a.payload.items() if isinstance(v, (str, int, float))]
    sections = [Section(title="What changes", lines=changes)] if changes else []
    part = Part(title=row.title, facts=facts, sections=[*sections, Section(title="Why", lines=[a.rationale])], href=row.href,
                buttons=[Button(verb="approve", label="Approve"), Button(verb="reject", label="Reject")])  # fmt: skip
    return seal(for_viewer(part, row.places[0]), workspace=row.workspace)


def decide_action(ctx: Context, req: DecisionIn, part: Part) -> DecisionOut:
    route = semantic.approve_ontology_action if req.verb == "approve" else semantic.reject_ontology_action
    done = route(req.task.removeprefix("action:"), semantic.act.ActionDecisionRequest(note=req.reason.strip() or None), ctx.principal)
    if done.status == ActionStatus.FAILED:
        return DecisionOut(label=f"Approved, but not carried out: {done.execution_error}", reopen=False)
    return DecisionOut(label="Approved" if req.verb == "approve" else "Rejected", reopen=False)


def reopen_action(ctx: Context, logged: records.Logged) -> None:
    raise used_elsewhere(logged.row.workspace)  # it was carried out at once


# --- Sent back parts, for the person who has to do them again ----------------------------------------------------


def returned_task(r: records.Returned) -> OpenTask:
    return OpenTask(id=r.id, title=f"Sent back: {r.title}", why=r.reason, workspace=r.workspace, href=r.href, since=r.at, places=[Place()])


def returned_part(r: records.Returned) -> Part:
    facts = [PartFact(label="Sent back by", value=r.by)]
    part = Part(title=r.title, facts=facts, sections=[Section(title="Why", lines=[r.reason])], href=r.href, buttons=[Button(verb="got_it", label="Got it")])
    return seal(part, r.at)
