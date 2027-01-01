from __future__ import annotations

import asyncio
import json
import logging
import warnings
from contextlib import nullcontext
from datetime import datetime
from pathlib import Path
from typing import Literal
from uuid import UUID

from anyio import from_thread
from fastapi import APIRouter, Depends, Form, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from arp.api.auth import ROLE_RANK, Principal, current_user, require_role
from arp.api.deps import (
    get_document_content_store,
    get_edgar_source,
    get_flow_store,
    get_identifier_map,
    get_run_store,
    settings_dep,
)
from arp.api.routers import extraction
from arp.api.routers.argus_profiles import profile_store
from arp.api.routers.desk import recent_chats
from arp.argus import assist as assist_cards
from arp.argus.assist import AssistAction
from arp.argus.assist_step_three import draft_fields, profile_advice, read_results
from arp.argus.assist_text import assist_message
from arp.argus.companies import Refused, add_companies, parse_rows, register, reregister, ticker_ciks, with_register_ids
from arp.argus.documents import FlowFile, decide, expected_year, flow_files, passes_check, store_upload
from arp.argus.flows import ArgusFlow, DeskOrigin, FlowSettings, FlowStore, SchemaChoice, SkippedUpload, is_starting
from arp.argus.profiles import ProfileMissing, ProfileStore, resolve_picked
from arp.argus.repeat import RepeatRow, repeat_rows
from arp.argus.rows import FlowRow, flow_rows
from arp.argus.run_list import RunListStatus, run_list
from arp.argus.run_walkthrough import CellFilter, run_walkthrough
from arp.argus.source_view import search_document, source_passages
from arp.argus.start import StartError, start_request
from arp.config import Settings
from arp.core.safe_path import UnsafeIdentifierError
from arp.db import models as db_models
from arp.db.fields import FieldVersionError, SchemaRegistry
from arp.db.runs import RunStore
from arp.db.session import require_dsn, transaction
from arp.discovery.identity_pipeline import enriched_universe
from arp.discovery.pipeline import create_discovery_run
from arp.domains.argus import report_reading
from arp.domains.argus.companies import CompanyList, HeldCompany, company_lists, held_companies, list_members, register_refs
from arp.domains.argus.projects import readiness, rules
from arp.domains.argus.projects.model import ReviewRules
from arp.domains.argus.projects.runs import only_run
from arp.domains.argus.projects.store import Invalid
from arp.domains.transition.public import RULEBOOK_SCHEMA_ID
from arp.extraction.run_rules import RunFieldRules, RunRules
from arp.ingestion.edgar import EdgarDocumentSource
from arp.ingestion.registry import (
    KEPT_NAMES,
    ONLY_DOCUMENTS,
)
from arp.job_runtime.job_manager import JobManager
from arp.job_runtime.jobs import enqueue_new_run, job_alive
from arp.llm.factory import build_llm_client
from arp.research_desk.uploads import registry_entities
from arp.review.context import build_context
from arp.review.items import list_open_items
from arp.schemas.common import CompanyRef, DocType, now_iso
from arp.schemas.datapoints import DataPointSchema, FieldDataType, FieldDefinition
from arp.schemas.discovery import RegisterNote
from arp.schemas.schema_template import NUMERIC
from arp.storage.document_store import DocumentContentStore
from arp.storage.identifier_map import IdentifierMapStore
from arp.storage.xbrl_store import XbrlStore
from arp.universe import load_saved_universe_file
from arp.universe_workbench.availability import availability
from arp.walkthrough.view import build_walkthrough

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/argus", tags=["argus"])

MAX_COMPANIES = 10_000  # per list


class DiscoveryStatus(BaseModel):
    run_id: str
    status: str


with warnings.catch_warnings():
    warnings.filterwarnings("ignore", message='Field name "register"')  # as in RegisterNote

    class FlowRegisterNote(RegisterNote):
        register: Literal["fr", "br", "jp", "kr"] = Field(..., description="fr, br, jp or kr.")
        company_id: str


class ArgusFlowView(ArgusFlow):
    rows: list[FlowRow] = []
    files: list[FlowFile] = []
    expected_year: int  # the reporting year, or the default when nobody set one
    discovery: DiscoveryStatus | None = None
    identity: DiscoveryStatus | None = None  # the flow's identity run, so step 1 can say how it ended
    repeat_rows: list[RepeatRow] = []
    register_notes: list[FlowRegisterNote] = []  # per company, the notes of the last search that included it


class FlowList(BaseModel):
    flows: list[ArgusFlow]


class FlowPatch(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    companies_confirmed: bool | None = None
    identity_run_id: str | None = None
    reporting_year: int | None = Field(default=None, ge=1990, le=2100)
    source: Literal["upload", "import", "filings", "filings_web"] | None = None
    step: int | None = Field(default=None, ge=1, le=5)
    schema_choice: SchemaChoice | None = None
    settings: FlowSettings | None = None
    repeat: dict[str, Literal["skip", "run"]] | None = None


class FileDecision(BaseModel):
    keys: list[str] = []
    state: Literal["kept", "removed"] | None = None
    all_that_pass: bool = False
    all: bool = False


class CompanyInput(BaseModel):
    name: str
    ticker: str | None = None
    isin: str | None = None
    lei: str | None = None
    cik: str | None = None


class AddCompanies(BaseModel):
    universe_path: str | None = None
    company: CompanyInput | None = None
    company_ids: list[UUID] = Field(default_factory=list, max_length=MAX_COMPANIES, description="Companies picked from `GET /api/argus/held-companies`.")
    list_id: str | None = Field(default=None, description="An index or a portfolio of `GET /api/argus/company-lists`: all its companies.")


class FindDocuments(BaseModel):
    company_id: str | None = None


MAX_ASSIST_MESSAGE = 500


class AssistIn(BaseModel):
    step: Literal[1, 2, 3, 5]
    message: str | None = None  # step 3: what field to draft; empty asks for profile advice. Other steps ignore it.

    @field_validator("message")
    @classmethod
    def _short_enough(cls, v: str | None) -> str | None:
        v = v.strip() if v else None
        if v and len(v) > MAX_ASSIST_MESSAGE:
            raise ValueError(f"At most {MAX_ASSIST_MESSAGE} characters.")
        return v


class AssistOut(BaseModel):
    message: str
    template: str
    issues: int
    actions: list[AssistAction]
    quick_keys: list[str] = []  # step 5: the open values that only need a yes, by item key


class WalkCell(BaseModel):
    field: str | None
    field_id: str | None
    company_id: str | None
    company: str | None
    period_end: str | None
    seconds: float
    steps: dict[str, float]
    status: Literal["accepted", "needs_you", "rejected", "not_found"]
    cost_usd: float | None  # the field's trace cost; None without a trace or from before step costs
    grouped: bool  # extracted by a group call, so `cost_usd` is the shared call


class WalkCompany(BaseModel):
    company_id: str | None
    company: str | None


class WalkField(BaseModel):
    field_id: str | None
    field: str | None


class RunWalkthroughOut(BaseModel):
    run_id: str
    values: int
    seconds: int
    tokens: int
    cost_usd: float
    disagreed: int
    cells: list[WalkCell]
    reads: dict[str, float | None]  # the step tally's read-node seconds per company; None where it kept none
    matching: int  # cells that pass the filters; `cells` holds at most MAX_CELLS of them
    truncated: bool
    companies: list[WalkCompany]  # every company and field of the run, so the filter lists do not shrink
    fields: list[WalkField]


class PassagePage(BaseModel):
    page: int
    score: float | None
    used: bool
    quote: str


class ItemPassagesOut(BaseModel):
    doc_id: str
    doc_type: str | None
    company_id: str | None
    source_filename: str | None
    title: str | None
    pages: int | None
    used_page: int | None
    passages: list[PassagePage]


class SearchMatch(BaseModel):
    page: int
    offset: int


class ItemSearchOut(BaseModel):
    matches: list[SearchMatch]


class Viewer:
    """Turns a flow into its view: the flow plus step 1's rows, read fresh from the stores."""

    def __init__(
        self, settings: Settings = Depends(settings_dep), run_store: RunStore = Depends(get_run_store),
        content_store: DocumentContentStore = Depends(get_document_content_store),
        idmap: IdentifierMapStore = Depends(get_identifier_map), principal: Principal = Depends(current_user),
    ) -> None:
        self.settings, self.run_store, self.content_store, self.idmap, self.principal = settings, run_store, content_store, idmap, principal

    def __call__(self, flow: ArgusFlow | None, *, count_pages: bool = True) -> ArgusFlowView:
        if flow is None:
            raise HTTPException(404, "Extraction not found")
        with transaction(require_dsn(self.settings)) as session:
            rows = flow_rows(flow, session=session, run_store=self.run_store, content_store=self.content_store,
                             xbrl_store=XbrlStore(self.settings.xbrl_dir), idmap=self.idmap, principal=self.principal,
                             documents_dir=self.settings.documents_dir)
        def status_of(run_id: str | None) -> DiscoveryStatus | None:
            m = self.run_store.load_manifest(run_id) if run_id else None
            return DiscoveryStatus(run_id=m.run_id, status=str(getattr(m.status, "value", m.status))) if m else None

        files = self.files(flow, count_pages)
        view = ArgusFlowView(**flow.model_dump(), rows=rows, files=files, expected_year=expected_year(flow), discovery=status_of(flow.discovery_run_id),
                             identity=status_of(flow.identity_run_id), repeat_rows=self.repeats(flow, files),
                             register_notes=self.register_notes(flow))
        run = self.run_store.load_manifest(flow.run_id) if flow.run_id else None
        if run and str(getattr(run.status, "value", run.status)) not in ("pending", "running"):
            view.step = 5  # the run is over: its results are the flow's furthest step
        return view

    def register_notes(self, flow: ArgusFlow) -> list[FlowRegisterNote]:
        """For each company, the filing register notes of the newest search whose result row includes it."""
        wanted = {c.company_id for c in flow.companies}
        runs = [r for r in (flow.discovery_run_id, *reversed(flow.earlier_discovery_runs)) if r]
        found: dict[str, list[FlowRegisterNote]] = {}
        # shortcut: reads every result row of the flow's searches on each read of the flow, newest first and until each company
        # has a row; keep the notes on the flow when searches pile up
        for run_id in runs:
            for row in self.run_store.read_results(run_id):
                if row.get("company_id") in wanted and row["company_id"] not in found:
                    found[row["company_id"]] = [FlowRegisterNote(company_id=row["company_id"], **n) for n in row.get("register_notes", [])]
            if len(found) == len(wanted):
                break
        return [n for c in flow.companies for n in found.get(c.company_id, [])]

    @property
    def checks_dir(self) -> Path:
        return self.settings.runs_dir / "_flows" / "_checks"

    def repeats(self, flow: ArgusFlow, files: list[FlowFile]) -> list[RepeatRow]:
        if not flow.schema_choice or flow.step < 3:  # not while step 2 polls a discovery run
            return []
        # shortcut: scans every run's results on each read of step 3; add a company -> latest run index if runs pile up
        avail = availability(flow.companies, run_store=self.run_store, content_store=self.content_store,
                             xbrl_store=XbrlStore(self.settings.xbrl_dir), documents_dir=self.settings.documents_dir)
        last = {cid: a.extraction.last_run_id for cid, a in avail.items() if a.extraction.last_run_id}
        return repeat_rows(flow, files, last, run_store=self.run_store, principal=self.principal)

    def files(self, flow: ArgusFlow, count_pages: bool = True) -> list[FlowFile]:
        # Counting the pages of a PDF the parser has not seen costs up to PRE_READ_SECONDS per read, and only step 2
        # shows the count: a flow past step 2 (or a step change itself) must not wait for it.
        return flow_files(flow, documents_dir=self.settings.documents_dir, content_store=self.content_store,
                          checks_dir=self.checks_dir, discovery_state_dir=self.settings.discovery_state_dir,
                          count_pages=count_pages and flow.step <= 2)


@router.post("/flows")
def create_flow(
    principal: Principal = Depends(require_role("analyst")), store: FlowStore = Depends(get_flow_store), view: Viewer = Depends(),
) -> ArgusFlowView:
    return view(store.create(principal))


class DeskField(BaseModel):
    field_id: str
    name: str
    description: str = ""
    type: FieldDataType = FieldDataType.NUMBER
    unit: str | None = None


class FromDesk(BaseModel):
    chat_id: int
    fields: list[DeskField] = Field(min_length=1)


def _scope_companies(scope: list[tuple[str, str]], run_store: RunStore, runs_dir: Path) -> list[CompanyRef]:
    """The companies a desk chat's scope names, in scope order, each once (keys compare case-insensitively).
    A run's companies and a universe file's rows keep their own fields; a company the register knows by key gets
    the register's id and name."""
    entities = registry_entities()

    def known(c: CompanyRef) -> CompanyRef:
        hit = entities.get(c.company_id.upper())
        return c.model_copy(update={"entity_id": hit[0], "name": hit[2]}) if hit else c

    found: dict[str, CompanyRef] = {}
    for kind, ref in scope:
        if kind == "run":
            refs = run_store.load_companies(ref) or []
        elif kind == "universe":
            refs = [known(c) for c in load_saved_universe_file(str(runs_dir / ref), runs_dir)]
        else:
            refs = [known(CompanyRef(company_id=ref, name=ref))]
        for c in refs:
            found.setdefault(c.company_id.upper(), c)
    return list(found.values())


@router.post("/flows/from-desk", status_code=201)
def flow_from_desk(
    req: FromDesk, principal: Principal = Depends(require_role("analyst")), store: FlowStore = Depends(get_flow_store),
    settings: Settings = Depends(settings_dep), view: Viewer = Depends(), run_store: RunStore = Depends(get_run_store),
) -> ArgusFlowView:
    """A Research Desk answer handed over: a new flow at step 3 that holds the chat's companies and a released schema,
    named after the chat, with the fields of that answer. Only the chat's owner can hand it over."""
    dsn = require_dsn(settings)
    with transaction(dsn) as session:
        chat = session.get(db_models.DeskChat, req.chat_id)
        if chat is None or chat.owner_id != principal.user_id:
            raise HTTPException(404, "Chat not found")
        title = chat.title
        scope = [(x.kind, x.ref) for x in session.scalars(
            select(db_models.DeskScope).where(db_models.DeskScope.chat_id == req.chat_id).order_by(db_models.DeskScope.id))]
    companies = _scope_companies(scope, run_store, settings.runs_dir)

    def schema(keep_ids: bool) -> DataPointSchema:
        return DataPointSchema(name=title, fields=[
            FieldDefinition(**({"field_id": f.field_id} if keep_ids else {}), name=f.name, description=f.description, data_type=f.type, unit=f.unit,
                            whose="company", value_kind="actual" if f.type in NUMERIC else None, seed_keywords=[f.name],
                            extraction_instructions=f.description or f"Find {f.name} in the report.")
            for f in req.fields])

    registry = SchemaRegistry(dsn)
    try:
        saved = registry.save(schema(True))
    except FieldVersionError:  # an id the registry already holds with other content: the fields get ids of their own
        saved = registry.save(schema(False))
    released = registry.release(saved.schema_id, saved.version, principal.user_id)
    flow = store.create(principal)

    def start(f: ArgusFlow) -> None:
        f.started_from = "Research Desk"
        f.companies = companies
        f.step = 3
        f.schema_choice = SchemaChoice(schema_id=released.schema_id, version=released.version)
        f.desk_chat = DeskOrigin(chat_id=req.chat_id, title=title, fields=len(req.fields))

    return view(store.update(flow.flow_id, start))


@router.delete("/flows/{flow_id}", status_code=204, dependencies=[Depends(require_role("analyst"))])
def delete_flow(flow_id: str, store: FlowStore = Depends(get_flow_store)) -> None:
    """Undo a hand-over that failed after creating its flow: only an unused draft can go."""
    deleted = store.delete(flow_id, only_empty=True)
    if deleted is None:
        raise HTTPException(404, "Extraction not found")
    if not deleted:
        raise HTTPException(409, "Only an empty draft can be deleted.")


@router.post("/flows/{flow_id}/discard", status_code=204, dependencies=[Depends(require_role("analyst"))])
def discard_flow(flow_id: str, store: FlowStore = Depends(get_flow_store)) -> None:
    """Delete a draft with whatever it holds. Its documents stay on the companies."""
    deleted = store.delete(flow_id, only_empty=False)
    if deleted is None:
        raise HTTPException(404, "Extraction not found")
    if not deleted:
        raise HTTPException(409, "An extraction that has started cannot be deleted.")


@router.get("/flows", dependencies=[Depends(current_user)])
def list_flows(store: FlowStore = Depends(get_flow_store)) -> FlowList:
    return FlowList(flows=store.list())


@router.get("/flows/{flow_id}", dependencies=[Depends(current_user)])
def get_flow(flow_id: str, store: FlowStore = Depends(get_flow_store), view: Viewer = Depends()) -> ArgusFlowView:
    return view(_with_identity_result(store.get(flow_id), store, view))


def _with_identity_result(flow: ArgusFlow | None, store: FlowStore, view: Viewer) -> ArgusFlow | None:
    """Once the flow's identity run has ended, each unmatched company it resolved (and did not flag for review) is
    registered with the identifiers found. Once per run, and never after the extraction has started."""
    run_id = flow.identity_run_id if flow else None
    if not run_id or flow.identity_applied == run_id or flow.run_id or is_starting(flow):
        return flow
    m = view.run_store.load_manifest(run_id)
    if m is None or m.run_type != "identity" or m.status in ("pending", "running"):
        return flow
    found = {c.company_id: c for c in enriched_universe(view.run_store, run_id)}
    with_files = {x.company_id for x in view.files(flow) if x.duplicate_of is None} if found else set()  # before the update holds a connection

    def apply(f: ArgusFlow) -> None:
        if f.identity_applied == run_id or f.run_id or is_starting(f):
            return
        with transaction(require_dsn(view.settings)) as session:
            for i, old in enumerate(f.companies):
                hit = found.get(old.company_id)
                if old.entity_id or hit is None:
                    continue
                ids = {k: v for k in ("website", "cik", "lei", "isin") if (v := getattr(hit, k))}
                try:
                    with session.begin_nested():  # a refused row leaves nothing behind in the register
                        _replace(f, i, reregister(session, f, old, ids, has_files=old.company_id in with_files))
                except Refused:
                    pass  # the row stays unmatched: the user removes it and adds it again
        f.identity_applied = run_id

    return store.update(flow.flow_id, apply)


def _replace(flow: ArgusFlow, index: int, new: CompanyRef) -> None:
    old = flow.companies[index].company_id
    flow.companies[index] = new
    flow.problems.pop(old, None)
    if new.company_id != old:  # only for a row without files, so no file choice is keyed by the old id
        flow.repeat.pop(old, None)


def _rules_kept(flow: ArgusFlow, to: SchemaChoice | None, settings: Settings) -> tuple[dict, dict | None]:
    """The flow's own rules after its schema changed to `to`: another version of the same schema keeps those of the fields it
    still has and can take; another schema has other fields, so nothing is kept."""
    was = flow.schema_choice
    if not (flow.field_rules or flow.review_rules) or not (was and to and to.schema_id and to.version and was.schema_id == to.schema_id):
        return {}, None
    try:
        schema = SchemaRegistry(settings.postgres_dsn).get(to.schema_id, to.version)
    except KeyError:
        return {}, None
    kept: dict = {}
    for field_id, change in flow.field_rules.items():
        try:
            rules.apply_rules(schema, {field_id: change})
        except Invalid:
            continue
        kept[field_id] = change
    ids = {f.field_id for f in schema.fields}
    review = flow.review_rules and flow.review_rules | {"always_review_fields": [i for i in flow.review_rules.get("always_review_fields", []) if i in ids]}
    return kept, review if review and any(review.values()) else None


@router.patch("/flows/{flow_id}", dependencies=[Depends(require_role("analyst"))])
def patch_flow(
    flow_id: str, req: FlowPatch, store: FlowStore = Depends(get_flow_store), settings: Settings = Depends(settings_dep), view: Viewer = Depends(),
) -> ArgusFlowView:
    changes = req.model_dump(exclude_unset=True)
    if req.repeat:
        flow = store.get(flow_id)
        if flow and set(req.repeat) - {c.company_id for c in flow.companies}:
            raise HTTPException(400, "That company is not in this extraction.")

    def apply(f: ArgusFlow) -> None:
        for k, v in changes.items():
            if k == "step":
                if v is not None:
                    f.step = max(f.step, v)  # step is the furthest reached
            elif k in ("schema_choice", "settings"):
                if k == "schema_choice" and f.schema_choice != req.schema_choice:
                    f.field_rules, f.review_rules = _rules_kept(f, req.schema_choice, settings)
                setattr(f, k, getattr(req, k) if v is not None else (FlowSettings() if k == "settings" else None))
            elif k == "repeat":
                f.repeat = v or {}
            elif k == "name":
                f.name = (v or "").strip() or None
            else:
                setattr(f, k, v)

    flow = store.update(flow_id, apply)
    if flow and "reporting_year" in changes:  # a file kept for the old year may fail for the new one
        failing = {x.key for x in view.files(flow) if not x.passes}

        def unkeep(f: ArgusFlow) -> None:
            f.decisions = {k: v for k, v in f.decisions.items() if not (v == "kept" and k in failing)}

        flow = store.update(flow_id, unkeep)
    return view(flow, count_pages="step" not in changes)


class FlowRules(rules.RulesBody):
    review: ReviewRules = ReviewRules()


@router.put("/flows/{flow_id}/rules", dependencies=[Depends(require_role("analyst"))])
def save_flow_rules(
    flow_id: str, body: FlowRules, store: FlowStore = Depends(get_flow_store), settings: Settings = Depends(settings_dep),
    view: Viewer = Depends(),
) -> ArgusFlowView:
    """Replaces the rules this extraction uses instead of its schema's own. The saved schema does not change."""
    flow = store.get(flow_id)
    if flow is None:
        raise HTTPException(404, "Extraction not found")
    if flow.project_id:
        raise HTTPException(409, "This extraction uses its project's rules. Change them in the project.")
    choice = flow.schema_choice
    if choice is None or not choice.schema_id or not choice.version:
        raise HTTPException(409, "Choose a schema first.")
    try:
        schema = SchemaRegistry(settings.postgres_dsn).get(choice.schema_id, choice.version)
        rules.apply_rules(schema, body.fields)
    except KeyError:
        raise HTTPException(400, "That schema version does not exist.") from None
    except Invalid as exc:
        raise HTTPException(400, str(exc)) from exc
    unknown = set(body.review.always_review_fields) - {f.field_id for f in schema.fields}
    if unknown:
        raise HTTPException(400, f"The schema has no field {', '.join(sorted(unknown))}.")
    review = body.review.model_dump(include={"sample_pct", "always_review_fields"})

    def apply(f: ArgusFlow) -> None:
        if f.run_id:
            raise HTTPException(409, "This extraction has started. Make a new one to use other rules.")
        if f.schema_choice != choice:
            raise HTTPException(409, "The schema changed meanwhile. Reload and save again.")
        f.field_rules = {i: c.model_dump(mode="json", exclude_none=False) for i, c in body.fields.items()}
        f.review_rules = review if any(review.values()) else None

    return view(store.update(flow_id, apply))


def _run_rules(flow: ArgusFlow, schema: DataPointSchema) -> RunRules | None:
    """The flow's own rules in full, for the run; None when it uses the schema's."""
    if not flow.field_rules and not flow.review_rules:
        return None
    changed = rules.apply_rules(schema, flow.field_rules)
    return RunRules(review=flow.review_rules, fields={
        f.field_id: RunFieldRules(check_config=f.check_config, auto_accept_min=f.auto_accept_min, rules=f.rules)
        for f in changed.fields if f.field_id in flow.field_rules})


@router.post("/flows/{flow_id}/documents/find", dependencies=[Depends(require_role("analyst"))])
async def find_documents(
    flow_id: str, req: FindDocuments | None = None, store: FlowStore = Depends(get_flow_store),
    settings: Settings = Depends(settings_dep), run_store: RunStore = Depends(get_run_store),
    principal: Principal = Depends(current_user), view: Viewer = Depends(),
) -> ArgusFlowView:
    """One discovery run for the flow's companies (or the one in `company_id`): filings only, or filings plus the
    companies' websites."""
    flow = store.get(flow_id)
    if flow is None:
        raise HTTPException(404, "Extraction not found")
    if flow.source not in ("filings", "filings_web"):
        raise HTTPException(400, "Choose Official filings or Filings + company websites first.")
    if not flow.companies:
        raise HTTPException(400, "Add companies in step 1 first.")
    only = req.company_id if req else None
    if only is not None and only not in {c.company_id for c in flow.companies}:
        raise HTTPException(400, "That company is not in this extraction.")
    if await asyncio.to_thread(job_alive, run_store.dsn, flow.discovery_run_id):
        raise HTTPException(409, "Documents are still being searched for.")
    with transaction(require_dsn(settings)) as session:
        companies = [with_register_ids(session, c) for c in flow.companies if only is None or c.company_id == only]
    run_id = create_discovery_run(companies, flow.doc_types or None, "argus", run_store, web=flow.source == "filings_web",
                                  expected_year=expected_year(flow))
    JobManager(run_store).set_started_by(run_id, principal.user_id, principal.name)
    enqueue_new_run(run_store, run_id, settings)

    def start(f: ArgusFlow) -> None:
        if f.discovery_run_id:
            f.earlier_discovery_runs.append(f.discovery_run_id)
        f.discovery_run_id = run_id

    return view(store.update(flow_id, start))


@router.post("/flows/{flow_id}/assist", dependencies=[Depends(require_role("analyst"))])
async def flow_assist(
    flow_id: str, req: AssistIn, store: FlowStore = Depends(get_flow_store), view: Viewer = Depends(),
    run_store: RunStore = Depends(get_run_store), principal: Principal = Depends(current_user),
    settings: Settings = Depends(settings_dep),
) -> AssistOut:
    """The Ask ARP card of step 1, 2, 3 or 5: the buttons and counts are computed here, the paragraph is the model's
    (steps 1 and 2) or the template (steps 3 and 5), and the template alone when the model cannot answer."""
    flow = store.get(flow_id)
    if flow is None:
        raise HTTPException(404, "Extraction not found")
    if req.step == 3:
        return _out(await _step_three_card(flow, req.message, settings))
    if req.step == 5:
        return _out(_open_values_card(run_store, principal, flow.run_id))
    seen = await run_in_threadpool(view, flow)
    card = assist_cards.step_one(seen.rows) if req.step == 1 else assist_cards.step_two(seen.rows, seen.files)
    return _out(card, await assist_message(settings, card.facts, card.template) if card.issues else card.template)


def _out(card: assist_cards.AssistCard, message: str | None = None) -> AssistOut:
    return AssistOut(message=message or card.template, template=card.template, issues=card.issues, actions=card.actions,
                     quick_keys=card.facts.get("keys", []))


def _open_values_card(run_store: RunStore, principal: Principal, run_id: str | None) -> assist_cards.AssistCard:
    """Step 5's card: how many of a run's open values only need a yes."""
    items = list_open_items(run_store, principal, run_id=run_id) if run_id else []
    values = [i for i in items if i.kind == "value"]
    return assist_cards.step_five([i.payload.get("field") or {} for i in values], [i.item_key for i in values])


async def _step_three_card(flow: ArgusFlow, message: str | None, settings: Settings) -> assist_cards.AssistCard:
    """Step 3: fields drafted from `message`, or advice on the flow's profile when there is none."""
    dsn = require_dsn(settings)
    if not message:
        return await run_in_threadpool(_profile_card, flow, dsn)
    current = await run_in_threadpool(_flow_schema, flow.schema_choice, dsn)
    llm = build_llm_client(settings)  # a missing key is the settings' error, not a failed draft
    try:
        return await draft_fields(message, current, llm)
    except Exception as exc:  # noqa: BLE001 - the model, the stand-in or a parse failed; the analyst can ask again
        logger.warning("step 3 field drafting failed: %s", exc)
        raise HTTPException(502, "Drafting fields failed. Try again.") from exc


def _flow_schema(choice: SchemaChoice | None, dsn: str) -> DataPointSchema:
    """The registry schema the flow chose; a flow with none has a schema with no fields."""
    if choice is None or choice.schema_id is None:
        return DataPointSchema(name="", fields=[])
    return SchemaRegistry(dsn).get(choice.schema_id, choice.version)


def _profile_card(flow: ArgusFlow, dsn: str) -> assist_cards.AssistCard:
    store = ProfileStore(dsn)
    picked = store.get(flow.settings.profile) if flow.settings.profile else None
    return profile_advice(picked or store.default(), store.list(), read_results(dsn))


@router.post("/runs/{run_id}/assist", dependencies=[Depends(require_role("analyst"))])
async def run_assist(
    run_id: str, run_store: RunStore = Depends(get_run_store), principal: Principal = Depends(current_user),
) -> AssistOut:
    """The Ask ARP card of the Review page: step 5's card for this run's open values."""
    if await run_in_threadpool(run_store.load_manifest, run_id) is None:
        raise HTTPException(404, "Run not found")
    return _out(await run_in_threadpool(_open_values_card, run_store, principal, run_id))


def _item_bundle(run_store: RunStore, run_id: str, item_key: str, principal: Principal, settings: Settings, content_store: DocumentContentStore) -> dict:
    bundle = build_context(run_store, run_id, item_key, principal, settings=settings, content_store=content_store)
    if bundle is None:
        raise HTTPException(404, "Review item not found")
    return bundle


@router.get("/runs", dependencies=[Depends(current_user)])
def list_argus_runs(
    status: RunListStatus | None = None, limit: int = Query(50, ge=1, le=200), cursor: int = Query(0, ge=0),
    project: str | None = None, run_store: RunStore = Depends(get_run_store),
) -> dict:
    """Extraction runs and batches, newest first. A batch row sums its sub-runs' counts and lists them as `children`.
    `project` keeps only the runs of that Argus project. `cursor` is the `next_cursor` of the page before."""
    rows = run_list(run_store.list_runs("extraction"), status, project=project)
    end = cursor + limit
    return {"runs": rows[cursor:end], "next_cursor": end if end < len(rows) else None}


class OverviewChat(BaseModel):
    chat_id: int
    title: str
    updated_at: datetime
    turns: int


class ArgusOverview(BaseModel):
    runs: list[dict]
    flows: list[ArgusFlow]
    recent_chats: list[OverviewChat]
    profile: dict[str, str]


@router.get("/overview")
def argus_overview(
    user: Principal = Depends(current_user), run_store: RunStore = Depends(get_run_store),
    flows: FlowStore = Depends(get_flow_store), profiles: ProfileStore = Depends(profile_store),
) -> ArgusOverview:
    """What the Argus Overview shows in one call. Review items are left out: listing them reads every run's files."""
    chats = recent_chats(user, 5) if ROLE_RANK[user.role] >= ROLE_RANK["analyst"] else []
    return ArgusOverview(
        runs=run_list(run_store.list_runs("extraction"), None), flows=flows.list(),
        recent_chats=[OverviewChat(chat_id=c["id"], title=c["title"], updated_at=c["updated_at"], turns=c["turns"]) for c in chats],
        profile={"name": profiles.default().name},
    )


@router.get("/runs/{run_id}/walkthrough")
async def run_wide_walkthrough(
    run_id: str, company: str | None = None, field: str | None = None,
    status: Literal["accepted", "needs_you", "rejected", "not_found"] | None = None, min_cost: float | None = Query(None, ge=0),
    run_store: RunStore = Depends(get_run_store),
) -> RunWalkthroughOut:
    """The whole run on one page: values, time, tokens, cost, how many values the second model disagreed on, and
    the seconds each value spent. The filters narrow `cells` only (at most 2,000); the tiles stay whole-run figures."""
    walk = await run_in_threadpool(run_walkthrough, run_store, run_id, CellFilter(company, field, status, min_cost))
    if walk is None:
        raise HTTPException(404, "Run not found")
    return RunWalkthroughOut(**walk)


@router.get("/runs/{run_id}/items/{item_key}/passages")
async def item_passages(
    run_id: str, item_key: str, run_store: RunStore = Depends(get_run_store), principal: Principal = Depends(current_user),
    settings: Settings = Depends(settings_dep), content_store: DocumentContentStore = Depends(get_document_content_store),
) -> ItemPassagesOut:
    """The full-page source viewer's list: the document one open value was read from and the pages the run found
    passages on, best first, with the page the value was read from marked `used`."""
    def read() -> dict | None:
        bundle = _item_bundle(run_store, run_id, item_key, principal, settings, content_store)
        item = bundle["item"]["payload"]
        try:
            walk = build_walkthrough(run_store, content_store, settings, run_id=run_id, company_id=item.get("company_id") or "",
                                     item=item.get("field_id") or "", period_end=item.get("period_end"), basis=None)["passages"]
        except (LookupError, ValueError):
            walk = []  # a run with no trace still has its cited page
        return source_passages(bundle, walk, content_store)

    found = await run_in_threadpool(read)
    if found is None:
        raise HTTPException(404, "This value has no stored document")
    return ItemPassagesOut(**found)


@router.get("/runs/{run_id}/items/{item_key}/search")
async def item_search(
    run_id: str, item_key: str, doc_id: str, q: str, run_store: RunStore = Depends(get_run_store),
    principal: Principal = Depends(current_user), settings: Settings = Depends(settings_dep),
    content_store: DocumentContentStore = Depends(get_document_content_store),
) -> ItemSearchOut:
    """Every match of a word in one of the value's documents, as (page, offset in the page)."""
    def read() -> list[dict] | None:
        return search_document(_item_bundle(run_store, run_id, item_key, principal, settings, content_store), doc_id, q, content_store)

    matches = await run_in_threadpool(read)
    if matches is None:
        raise HTTPException(404, "Document not found for this value")
    return ItemSearchOut(matches=[SearchMatch(**m) for m in matches])


@router.post("/flows/{flow_id}/documents/upload", dependencies=[Depends(require_role("analyst"))])
async def upload_flow_document(
    flow_id: str, file: UploadFile, company_id: str = Form(...), doc_type: DocType = Form(...),
    store: FlowStore = Depends(get_flow_store), settings: Settings = Depends(settings_dep), view: Viewer = Depends(),
) -> ArgusFlowView:
    flow = store.get(flow_id)
    if flow is None:
        raise HTTPException(404, "Extraction not found")
    if company_id not in {c.company_id for c in flow.companies}:
        raise HTTPException(400, "That company is not in this extraction.")
    if (file.filename or "").startswith("."):  # the file list skips dot files, so the upload would vanish
        raise HTTPException(400, "File names cannot start with a dot.")
    data = await file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(413, f"File is larger than the {settings.max_upload_bytes // 1_000_000} MB upload limit.")
    try:
        path, duplicate_of = store_upload(settings.documents_dir, company_id, doc_type.value, file.filename or "", data)
    except UnsafeIdentifierError as exc:
        raise HTTPException(400, str(exc)) from exc
    key = f"{company_id}/{path.parent.name}/{path.name}"
    await asyncio.to_thread(report_reading.queue, path, settings)
    company = next(c for c in flow.companies if c.company_id == company_id)
    passes = await asyncio.to_thread(passes_check, flow, company, path, view.checks_dir)  # parses the PDF

    def apply(f: ArgusFlow) -> None:
        f.source = f.source or "upload"
        if not duplicate_of or f.decisions.get(key) == "removed":  # a new file, or one removed here and uploaded again
            if passes:
                f.decisions[key] = "kept"
            else:
                f.decisions.pop(key, None)  # not decided: the user sees why it fails
            return
        if passes and key not in f.decisions:  # already on file from another extraction: the user just chose it
            f.decisions[key] = "kept"
        skipped = SkippedUpload(company_id=company_id, filename=file.filename or "", duplicate_of=duplicate_of)
        if all((x.company_id, x.filename) != (company_id, skipped.filename) for x in f.skipped_uploads):  # one row per key
            f.skipped_uploads.append(skipped)

    return view(store.update(flow_id, apply))


@router.post("/flows/{flow_id}/files", dependencies=[Depends(require_role("analyst"))])
def decide_files(
    flow_id: str, req: FileDecision, store: FlowStore = Depends(get_flow_store), view: Viewer = Depends(),
) -> ArgusFlowView:
    """Keep or remove files in this flow only; the files themselves stay on the company."""
    flow = store.get(flow_id)
    if flow is None:
        raise HTTPException(404, "Extraction not found")
    if not req.all_that_pass and req.state is None:
        raise HTTPException(400, "Say kept or removed.")
    files = view.files(flow)
    return view(store.update(flow_id, lambda f: decide(f, files, keys=req.keys, state=req.state,
                                                        all_that_pass=req.all_that_pass, every=req.all)))


def _claim_start(store: FlowStore, flow: ArgusFlow) -> None:
    """Marks the flow as starting, unless another Start did or its companies are no longer those of `flow`."""
    def claim(f: ArgusFlow) -> None:  # under the flow's lock: a second Start meanwhile gets a 409
        if is_starting(f):
            raise HTTPException(409, "This extraction is already starting.")
        if f.companies != flow.companies:  # the run's request was built from the list read above
            raise HTTPException(409, "The companies changed while the extraction was starting. Press Start again.")
        f.starting, f.starting_at = True, now_iso()

    store.update(flow.flow_id, claim)


@router.post("/flows/{flow_id}/start")
async def start_flow(
    flow_id: str, store: FlowStore = Depends(get_flow_store), settings: Settings = Depends(settings_dep),
    run_store: RunStore = Depends(get_run_store),
    principal: Principal = Depends(require_role("analyst")), view: Viewer = Depends(),
) -> ArgusFlowView:
    """Starts the flow's run through the same path as `/api/extraction/start`, reading only the kept files."""
    flow = store.get(flow_id)
    if flow is None:
        raise HTTPException(404, "Extraction not found")
    m = run_store.load_manifest(flow.run_id) if flow.run_id else None
    if m and m.status in ("pending", "running"):
        raise HTTPException(409, "This extraction is already running.")
    files = view.files(flow)
    schema = None
    if flow.schema_choice and flow.schema_choice.kind == "schema":
        choice = flow.schema_choice
        if choice.pinned and (not choice.schema_id or not choice.version):
            raise HTTPException(400, "A pinned selection needs a schema ID and version.")
        registry_s = SchemaRegistry(settings.postgres_dsn)
        try:
            schema = registry_s.get(choice.schema_id, choice.version)
            newest = schema.version if choice.pinned else registry_s.get(choice.schema_id).version
        except KeyError:
            raise HTTPException(400, "That schema version does not exist.") from None
        if schema.version != newest:  # a run saves its schema: an older body would be stored as a new version
            raise HTTPException(400, f"Pick the newest version of {schema.name}.")
    try:
        chosen = resolve_picked(ProfileStore(require_dsn(settings)), flow.settings.profile, flow.settings.overrides)
    except ProfileMissing:
        raise HTTPException(400, f"The settings profile {flow.settings.profile} no longer exists. Choose another in step 3.") from None
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    try:
        by_reference = bool(flow.schema_choice and (
            flow.schema_choice.pinned or flow.schema_choice.schema_id == RULEBOOK_SCHEMA_ID))
        body, only = start_request(flow, files, view.repeats(flow, files), schema, chosen, by_reference=by_reference)
    except StartError as exc:
        raise HTTPException(400, str(exc)) from exc
    if flow.project_id and body.get("profile_params"):  # the project as it was when the flow was made; the not-ready fields as they are now
        review = await asyncio.to_thread(readiness.with_not_ready, flow.project_review, flow.project_id, flow.project_addon, run_store, schema)
        body["profile_params"]["project"] = {"project_id": flow.project_id, "project_rev": flow.project_rev,
                                             "project_review": review, "project_addon": flow.project_addon}

    if schema and not flow.project_id:
        body["run_rules"] = _run_rules(flow, schema)

    with only_run(flow.project_id, flow.project_addon, run_store) if flow.project_id else nullcontext():
        _claim_start(store, flow)
        try:
            started = await extraction.start_with_files(  # the kept files are in the run's folder before its job is queued
                extraction.StartRequest(**body), settings, run_store, principal,
                {ONLY_DOCUMENTS: {k: sorted(v) for k, v in only.items()}, KEPT_NAMES: json.dumps(kept_names(files))})
        except BaseException:
            store.update(flow_id, lambda f: setattr(f, "starting", False))
            raise

    def apply(f: ArgusFlow) -> None:
        f.run_id, f.step, f.starting = started["run_id"], max(f.step, 4), False
        f.reporting_year = expected_year(f)  # kept with the run: the ledger files values without a period under it

    flow = store.update(flow_id, apply)  # first: if a write below fails, the flow still points at its run
    return view(flow)


def kept_names(files: list[FlowFile]) -> dict[str, str]:
    """Content key -> file name of the kept files: the run's error names a file it could not read."""
    return {f.content_key: f.filename for f in files if f.state == "kept" and f.content_key}


def _add(flow_id: str, rows: list[dict], ticker_problems: dict[int, str], store: FlowStore, settings: Settings,
         view: Viewer, started_from: Literal["Saved universe", "Upload", "Typed"] = "Typed") -> ArgusFlowView:
    _unstarted(store.get(flow_id))
    if len(rows) > MAX_COMPANIES:
        raise HTTPException(400, f"At most {MAX_COMPANIES} companies per list.")
    with transaction(require_dsn(settings)) as session:
        registered = [(register(session, r), ticker_problems.get(i)) for i, r in enumerate(rows)]
    companies = [c for c, _ in registered if c is not None]

    def apply(f: ArgusFlow) -> None:
        _unstarted(f)
        if not f.companies:
            f.started_from = started_from
        add_companies(f, companies)
        f.companies_confirmed = False  # a changed list is confirmed again
        f.problems.update({c.company_id: why for c, why in registered if c is not None and why and not c.entity_id})

    return view(store.update(flow_id, apply))


def _unstarted(flow: ArgusFlow | None, company_id: str | None = None) -> ArgusFlow:
    """The flow, if its company list may still change and holds `company_id` (when one is given)."""
    if flow is None:
        raise HTTPException(404, "Extraction not found")
    if flow.run_id or is_starting(flow):
        raise HTTPException(409, "Companies cannot be changed once the extraction has started.")
    if company_id is not None and company_id not in {c.company_id for c in flow.companies}:
        raise HTTPException(400, "That company is not in this extraction.")
    return flow


@router.put("/flows/{flow_id}/companies/{company_id}", dependencies=[Depends(require_role("analyst"))])
def edit_company(
    flow_id: str, company_id: str, req: CompanyInput, store: FlowStore = Depends(get_flow_store),
    settings: Settings = Depends(settings_dep), edgar: EdgarDocumentSource = Depends(get_edgar_source), view: Viewer = Depends(),
) -> ArgusFlowView:
    """Registers the row again with the form's values and replaces it in place."""
    current = _unstarted(store.get(flow_id), company_id)
    has_files = any(x.company_id == company_id and x.duplicate_of is None for x in view.files(current))  # before the update holds a connection
    changes = req.model_dump()
    # on the app's event loop: the shared SEC source has one lock, and a loop of this thread's own could wait on it for ever
    ticker_problem = from_thread.run(ticker_ciks, [changes], edgar).get(0)

    def apply(f: ArgusFlow) -> None:
        _unstarted(f, company_id)
        index = next(i for i, c in enumerate(f.companies) if c.company_id == company_id)
        try:
            with transaction(require_dsn(settings)) as session:
                new = reregister(session, f, f.companies[index], changes, has_files=has_files)
        except Refused as exc:
            raise HTTPException(exc.status, exc.detail) from exc
        _replace(f, index, new)
        f.companies_confirmed = False
        if ticker_problem and not new.entity_id:
            f.problems[new.company_id] = ticker_problem

    return view(store.update(flow_id, apply))


@router.delete("/flows/{flow_id}/companies/{company_id}", dependencies=[Depends(require_role("analyst"))])
def remove_company(
    flow_id: str, company_id: str, store: FlowStore = Depends(get_flow_store), view: Viewer = Depends(),
) -> ArgusFlowView:
    """Drops the row and its file choices in this flow. The documents stay on the company."""
    gone = {f.key for f in view.files(_unstarted(store.get(flow_id), company_id)) if f.company_id == company_id}

    def apply(f: ArgusFlow) -> None:
        _unstarted(f, company_id)
        f.companies = [c for c in f.companies if c.company_id != company_id]
        f.companies_confirmed = False
        f.decisions = {k: v for k, v in f.decisions.items() if k not in gone}
        f.skipped_uploads = [s for s in f.skipped_uploads if s.company_id != company_id]
        f.repeat.pop(company_id, None)
        f.problems.pop(company_id, None)

    return view(store.update(flow_id, apply))


@router.post("/flows/{flow_id}/companies/upload", dependencies=[Depends(require_role("analyst"))])
async def upload_companies(
    flow_id: str, file: UploadFile, store: FlowStore = Depends(get_flow_store), settings: Settings = Depends(settings_dep),
    edgar: EdgarDocumentSource = Depends(get_edgar_source), view: Viewer = Depends(),
) -> ArgusFlowView:
    data = await file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(413, f"File is larger than the {settings.max_upload_bytes // 1_000_000} MB upload limit.")
    try:
        rows = parse_rows(file.filename or "", data)
    except (ValueError, UnicodeDecodeError) as exc:  # JSONDecodeError is a ValueError
        raise HTTPException(400, f"Could not read the list: {exc}") from exc
    return _add(flow_id, rows, await ticker_ciks(rows, edgar), store, settings, view, "Upload")


@router.get("/held-companies", dependencies=[Depends(current_user)])
def list_held_companies(settings: Settings = Depends(settings_dep)) -> list[HeldCompany]:
    """The companies step 1 offers: those in at least one portfolio."""
    with transaction(require_dsn(settings)) as session:
        return held_companies(session)


@router.get("/company-lists", dependencies=[Depends(current_user)])
def list_company_lists(settings: Settings = Depends(settings_dep)) -> list[CompanyList]:
    """The indices and portfolios whose companies step 1 can add together."""
    with transaction(require_dsn(settings)) as session:
        return company_lists(session)


def _add_held(flow_id: str, req: AddCompanies, store: FlowStore, settings: Settings, view: Viewer) -> ArgusFlowView:
    """Adds companies the user picked from the portfolios, or a whole index or portfolio. They are in the register already, so none needs matching."""
    _unstarted(store.get(flow_id))
    with transaction(require_dsn(settings)) as session:
        ids = req.company_ids
        if req.list_id:
            ids = list_members(session, req.list_id)
            if not ids:
                raise HTTPException(400, "That index or portfolio has no companies.")
        elif not {c.id for c in held_companies(session)}.issuperset(ids):
            raise HTTPException(400, "Pick companies that are in a portfolio.")
        companies = register_refs(session, ids)

    def apply(f: ArgusFlow) -> None:
        _unstarted(f)
        if not f.companies:
            f.started_from = "Portfolios"
        add_companies(f, companies)
        f.companies_confirmed = False

    return view(store.update(flow_id, apply))


@router.post("/flows/{flow_id}/companies", dependencies=[Depends(require_role("analyst"))])
def add_flow_companies(
    flow_id: str, req: AddCompanies, store: FlowStore = Depends(get_flow_store), settings: Settings = Depends(settings_dep),
    edgar: EdgarDocumentSource = Depends(get_edgar_source), view: Viewer = Depends(),
) -> ArgusFlowView:
    if req.company_ids or req.list_id:
        return _add_held(flow_id, req, store, settings, view)
    rows: list[dict] = []
    if req.company:
        rows.append(req.company.model_dump(exclude_none=True))
    if req.universe_path:
        try:
            path = Path(req.universe_path).resolve()
        except (OSError, ValueError) as exc:  # ValueError: NUL byte in the path
            raise HTTPException(400, "Universe file must be a saved universe.") from exc
        if not path.is_relative_to((settings.runs_dir / "_universes").resolve()) or not path.is_file():
            raise HTTPException(400, "Universe file must be a saved universe.")
        try:
            rows += parse_rows(path.name, path.read_bytes())
        except (ValueError, UnicodeDecodeError) as exc:
            raise HTTPException(400, f"Could not read the universe file: {exc}") from exc
    if not rows:
        raise HTTPException(400, "Provide a company or a saved universe.")
    return _add(flow_id, rows, from_thread.run(ticker_ciks, rows, edgar), store, settings, view,  # as edit_company
                "Saved universe" if req.universe_path else "Typed")
