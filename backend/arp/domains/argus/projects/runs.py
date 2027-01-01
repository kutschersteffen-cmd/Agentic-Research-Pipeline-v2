"""Runs a project starts itself: what a start would read and cost, the start, and the worker's automatic runs
(spec argus-project-screens, decisions 5 to 7)."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Literal, NamedTuple
from uuid import UUID

from pydantic import BaseModel, ConfigDict, model_validator
from sqlalchemy import func, select, text

from arp.argus.flows import safe_key
from arp.argus.profiles import ProfileStore, RunParams, effective, resolve, run_params, step_overrides
from arp.argus.start_request import StartRequest
from arp.config import Settings
from arp.db.companies import universe_keys
from arp.db.models import Company, RunCompany, RunError, RunResult
from arp.db.runs import RunStore
from arp.db.session import transaction
from arp.domains.argus.companies import register_refs
from arp.domains.argus.projects import store
from arp.domains.argus.projects.documents import ProjectDocument, documents_of
from arp.domains.argus.projects.model import Project
from arp.domains.argus.projects.readiness import with_not_ready
from arp.domains.argus.projects.results import schema_ref_of
from arp.domains.argus.projects.store import Conflict, Invalid
from arp.domains.argus.projects.themes import companies_to_read, schemas_read_by_themselves
from arp.job_runtime.jobs import runs_with_active_job
from arp.planning.doc_routing import with_same_kinds
from arp.schemas.common import JobStatus, RunManifest
from arp.schemas.datapoints import SchemaRef

Scope = Literal["new", "all", "failed"]
StartRun = Callable[[StartRequest], str]  # starts one run and returns its id

STILL_GOING = "A run of this project is still going."
_GOING = (JobStatus.PENDING, JobStatus.RUNNING)
_ENDED_WELL = (JobStatus.COMPLETED, JobStatus.PARTIALLY_COMPLETED)
_COST_RUNS = 5


class NothingToRun(Conflict):
    """No company of the project has anything to read in the scope asked for."""


class PlanCompany(BaseModel):
    company_id: str
    name: str


class ScopePlan(BaseModel):
    companies: list[PlanCompany]
    documents: int
    expected_cost_usd: float | None


class RunPlan(BaseModel):
    blocked: list[str]
    schema_ref: SchemaRef | None
    cost_limit_usd: float
    cost_per_company_usd: float | None
    scopes: dict[Scope, ScopePlan]


class RunStart(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: Scope
    addon_id: str | None = None
    company_ids: list[str] | None = None

    @model_validator(mode="after")
    def _companies_only_with_all(self) -> RunStart:
        if self.company_ids is not None and self.scope != "all":
            raise ValueError("company_ids goes with the scope all.")
        return self


class StartedRun(BaseModel):
    run_id: str


# --- what the project's runs did -------------------------------------------------------------------------------------


class _Run(NamedTuple):
    """One run by registry company id: whom it was asked to read, and the documents each completed record was read from."""

    started: datetime
    ended: datetime  # its last change of state
    asked: set[str]
    completed: dict[str, set[str]]
    failed_at: dict[str, datetime]  # when it gave up on a company


class _History(NamedTuple):
    manifests: list[RunManifest]  # the project's own runs, newest first; no trial, no dry run
    addon_id: str | None

    @property
    def of_schema(self) -> list[RunManifest]:
        return [m for m in self.manifests if (m.params.get("project_addon") or None) == self.addon_id]


def _history(project_id: str, addon_id: str | None, run_store: RunStore) -> _History:
    return _History([m for m in run_store.extraction_runs()
                     if m.params.get("project_id") == project_id and not m.params.get("workbench_id")], addon_id)


def _read_run(manifest: RunManifest, registry_id: dict[str, str]) -> _Run:
    """`registry_id`: the key a company's runs are filed under, in lower case -> its registry id."""
    with transaction() as session:
        asked = {ref["company_id"].lower(): str(company) for ref, company in session.execute(
            select(RunCompany.ref, RunCompany.company_id).where(RunCompany.run_id == manifest.run_id))}
        rows = session.execute(select(RunResult.result["company_id"].astext, RunResult.result["documents"]).where(
            RunResult.run_id == manifest.run_id)).all()
        failed = session.execute(select(RunError.company_id, func.max(RunError.created_at)).where(
            RunError.run_id == manifest.run_id, RunError.company_id.is_not(None)).group_by(RunError.company_id)).all()
    ids = registry_id | asked
    return _Run(
        started=datetime.fromisoformat(manifest.created_at),
        ended=datetime.fromisoformat(manifest.updated_at),
        asked=set(asked.values()),
        completed={ids[k.lower()]: {d.get("doc_id") for d in documents or []} for k, documents in rows if k and k.lower() in ids},
        failed_at={str(i): at for i, at in failed})


def _unread(documents: list[ProjectDocument], run: _Run, company_id: str) -> bool:
    """A document came after the run started, and the run did not read it all the same: a run registers what it finds. A run
    that failed on the company stored no list of what it read, so there only a document from after the failure (or the run's end) counts."""
    read = run.completed.get(company_id, set())
    since = run.started if company_id in run.completed else run.failed_at.get(company_id, run.ended)
    return any(d.first_seen_at > since and d.doc_id not in read for d in documents)


# --- the plan --------------------------------------------------------------------------------------------------------


class _Work(NamedTuple):
    """Everything a start decides on: names and documents of the project's companies, and its runs, newest first."""

    names: dict[str, str]
    documents: dict[str, list[ProjectDocument]]
    history: _History
    runs: list[_Run]

    @property
    def all(self) -> list[str]:
        return [i for i in self.names if self.documents.get(i)]

    def new(self) -> list[str]:
        return [i for i in self.all if (last := next((r for r in self.runs if i in r.completed), None)) is None
                or _unread(self.documents[i], last, i)]

    def new_since_asked(self) -> list[str]:
        """Those of `new` the newest run that included them could not have read: a company that failed is not repeated."""
        return [i for i in self.new() if (last := next((r for r in self.runs if i in r.asked), None)) is None
                or _unread(self.documents[i], last, i)]

    def failed(self) -> list[str]:
        ended = [r for m, r in zip(self.history.of_schema, self.runs, strict=True) if m.status not in _GOING]
        return [i for i in self.names if i in ended[0].asked and i not in ended[0].completed] if ended else []


def _work(project: Project, addon_id: str | None, run_store: RunStore) -> _Work:
    asked = companies_to_read(project, addon_id)
    keys = [UUID(i) for i in asked]
    with transaction() as session:
        found = dict(session.execute(select(Company.id, Company.name).where(Company.id.in_(keys))).all())
        filed = universe_keys(session, list(found))
    documents: dict[str, list[ProjectDocument]] = {}
    for d in documents_of(asked, project.document_kinds):
        documents.setdefault(d.company_id, []).append(d)
    history = _history(project.project_id, addon_id, run_store)
    registry_id = {safe_key(key).lower(): str(i) for i, key in filed.items()}
    return _Work({str(k): found[k] for k in keys if k in found}, documents, history,
                 [_read_run(m, registry_id) for m in history.of_schema])


ReadingState = Literal["no_report", "not_read", "read"]


def reading_states(project: Project, run_store: RunStore) -> dict[str, tuple[str, ReadingState]]:
    """Registry id -> name and state of each company the project's main schema is read for."""
    work = _work(project, None, run_store)
    read = {i for r in work.runs for i in r.completed}

    def state(company_id: str) -> ReadingState:
        if not work.documents.get(company_id):
            return "no_report"
        return "read" if company_id in read else "not_read"

    return {i: (name, state(i)) for i, name in work.names.items()}


def _blocked(project: Project) -> list[str]:
    return [*([] if project.universe else ["Choose companies first."]), *([] if project.schema_ref else ["Copy a schema first."])]


def _cost_per_company(manifests: list[RunManifest]) -> float | None:
    counted = [m for m in manifests if m.status in _ENDED_WELL and m.estimated_cost_usd > 0 and m.completed_count > 0][:_COST_RUNS]
    if not counted:
        return None
    return sum(m.estimated_cost_usd for m in counted) / sum(m.completed_count for m in counted)


def _scope(ids: list[str], work: _Work, per_company: float | None) -> ScopePlan:
    return ScopePlan(
        companies=[PlanCompany(company_id=i, name=work.names[i]) for i in ids], documents=sum(len(work.documents.get(i, [])) for i in ids),
        expected_cost_usd=None if per_company is None else per_company * len(ids))


def run_plan(project: Project, addon_id: str | None, settings: Settings, run_store: RunStore) -> RunPlan:
    work = _work(project, addon_id, run_store)
    per_company = _cost_per_company(work.history.manifests)
    ids: dict[Scope, list[str]] = {"new": work.new(), "all": work.all, "failed": work.failed()}
    return RunPlan(
        blocked=_blocked(project), schema_ref=schema_ref_of(project, addon_id), cost_per_company_usd=per_company,
        cost_limit_usd=effective(ProfileStore(settings.postgres_dsn).default().settings, project.settings).cost_limit_usd,
        scopes={scope: _scope(companies, work, per_company) for scope, companies in ids.items()})


# --- the start -------------------------------------------------------------------------------------------------------


@contextmanager
def _one_start_at_a_time(project_id: str) -> Iterator[None]:
    """Held from the check to the started run, so two starts at once give one run."""
    with transaction() as session:
        if not session.scalar(text("SELECT pg_try_advisory_xact_lock(hashtext(:k))"), {"k": f"project_run:{project_id}"}):
            raise Conflict(STILL_GOING)
        yield


@contextmanager
def only_run(project_id: str, addon_id: str | None, run_store: RunStore, resumed: str | None = None) -> Iterator[None]:
    """Around whatever starts or resumes (`resumed`) a run of the project: refused while another one over the same schema
    is going, so no company is read and paid for twice."""
    with _one_start_at_a_time(project_id):
        others = [m for m in _history(project_id, addon_id, run_store).of_schema if m.run_id != resumed]
        if any(m.status in _GOING for m in others) or runs_with_active_job(run_store.dsn, [m.run_id for m in others]):
            raise Conflict(STILL_GOING)
        yield


def _request(project: Project, ref: SchemaRef, addon_id: str | None, ids: list[str], settings: Settings, run_store: RunStore) -> StartRequest:
    profiles = ProfileStore(settings.postgres_dsn)
    try:
        used, label = resolve(profiles, profiles.default().name, project.settings)
    except ValueError as exc:
        raise Invalid(str(exc)) from exc
    with transaction() as session:
        companies = register_refs(session, [UUID(i) for i in ids])
    params = RunParams(**run_params(used, label), project={
        "project_id": project.project_id, "project_rev": project.rev, "project_addon": addon_id,
        "project_review": with_not_ready(project.review.model_dump(), project.project_id, addon_id, run_store),
        "document_kinds": [str(k) for k in with_same_kinds(project.document_kinds)] or None})
    return StartRequest(profile="custom", schema_ref=ref, companies=companies, mode=used.mode, step_settings=step_overrides(used), profile_params=params)


def _start(project_id: str, addon_id: str | None, pick: Callable[[_Work], list[str]], settings: Settings, run_store: RunStore, start: StartRun) -> str:
    """Starts one run over the companies `pick` chooses, on the project's companies as its sources give them now."""
    project = store.refresh_universe(project_id)
    ref = schema_ref_of(project, addon_id)
    if blocked := _blocked(project):
        raise Conflict(blocked[0])
    with only_run(project_id, addon_id, run_store):
        ids = pick(_work(project, addon_id, run_store))
        if not ids:
            raise NothingToRun("No company to run.")
        return start(_request(project, ref, addon_id, ids, settings, run_store))


def start_run(project_id: str, req: RunStart, settings: Settings, run_store: RunStore, start: StartRun) -> StartedRun:
    def pick(work: _Work) -> list[str]:
        if req.scope == "new":
            return work.new()
        if req.scope == "failed":
            return work.failed()
        if req.company_ids is None:
            return work.all
        if outside := [i for i in req.company_ids if i not in work.all]:
            raise Invalid(f"Not a company of this project with a document: {', '.join(outside)}.")
        return [i for i in work.all if i in req.company_ids]

    return StartedRun(run_id=_start(project_id, req.addon_id, pick, settings, run_store, start))


def refresh_or_run(project: Project, settings: Settings, run_store: RunStore, start: StartRun) -> str | None:
    """The worker's hourly turn for one project: its lists are looked up again, and with `auto_run` companies with a new
    report are read. The id of the run it started, if any: one schema an hour."""
    if any(s.kind == "list" for s in project.setup.sources):
        project = store.refresh_universe(project.project_id)
    if not project.setup.auto_run:
        return None
    for addon_id in schemas_read_by_themselves(project):
        try:
            return _start(project.project_id, addon_id, _Work.new_since_asked, settings, run_store, start)
        except Conflict:  # blocked, a run is going, or nothing is new: the next hour looks again
            continue
    return None
