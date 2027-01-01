"""Handlers of the job kinds that start the pipelines the API used to run from a closure (spec postgres-job-engine,
slice 2). Each rebuilds what the closure captured from its params, the stored run and `restore_settings`: it runs in
`arp worker run`, not in the request. Registered by `arp.runtime.job_kinds`."""

from __future__ import annotations

import asyncio
import contextvars
import logging
import threading
from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path, PurePath
from uuid import UUID

from arp.agent import assignment, audit_chain, audit_trail, turn_run
from arp.agent import router as agent_turns
from arp.agent.explorations import ExplorationStore
from arp.agent.presentation.gather import PresentationIn, gather
from arp.agent.presentation.sources import load_source
from arp.agent.skills import Skill, skills
from arp.agents.calibration_agent import execute_calibration_run
from arp.agents.taxonomy_researcher import execute_taxonomy_research_run
from arp.argus.profiles import ProfileSettings
from arp.argus_bench.profile_test import INTERRUPTED as PROFILE_TEST_INTERRUPTED
from arp.argus_bench.profile_test import ProfileTestStore, run_profile_test
from arp.config import Settings, get_settings
from arp.core.auth import Principal
from arp.core.errors import NotConfigured
from arp.db import models as m
from arp.db.fields import SchemaRegistry
from arp.db.runs import RunStore
from arp.db.session import require_dsn, transaction
from arp.discovery.site_finder import SearchUnreachable, build_web_search_client
from arp.domains.argus import report_reading
from arp.domains.argus.calculations import step as calculation_step
from arp.domains.argus.green_bonds import report_search
from arp.domains.argus.involvement import collect as involvement
from arp.domains.argus.projects import analysis, calibration
from arp.domains.data_hub import public as data_hub
from arp.domains.data_hub.public import library_intake
from arp.domains.rd_lab import theme_graph
from arp.domains.rd_lab.company_risks import run as company_risks_run
from arp.domains.rd_lab.research_folder import run as research_run
from arp.domains.rd_lab.research_folder import watch_run
from arp.domains.rd_lab.theme_builder import proposals as theme_proposals
from arp.domains.rd_lab.theme_builder.store import BuilderStore
from arp.domains.stewardiq import vote_analysis as vote_analysis_job
from arp.domains.stewardiq import vote_backtest as vote_backtest_job
from arp.domains.stewardiq import vote_compare
from arp.domains.stewardiq import vote_filings as vote_filings_job
from arp.domains.stewardiq import vote_gaps as vote_gaps_job
from arp.domains.stewardiq.desk.report_draft import write_draft
from arp.domains.stewardiq.tracker.control import run_check
from arp.domains.stewardiq.tracker.store import TrackerStore
from arp.domains.transition.barrier.derivation import run_derivation
from arp.domains.transition.barrier.refresh.pipeline import execute_refresh_run
from arp.emerging_themes.pipeline import execute_emerging_themes_run
from arp.emerging_themes.scheduler import default_sources
from arp.extraction.schema_drafts import fail_if_running, run_draft
from arp.extraction.schema_drafts import sweep as drafts_sweep
from arp.ingestion.edgar import EdgarDocumentSource
from arp.ingestion.xbrl import XbrlFactSource
from arp.job_runtime.job_manager import JobManager
from arp.job_runtime.jobs import restore_settings, traceback_tail
from arp.llm.factory import build_llm_client, build_verifier_llm_client
from arp.orchestration.plan_planner import PlanRejected, check_sources, current_planner_context, draft_plan, unknown_schemas
from arp.orchestration.plan_store import PlanStore
from arp.orchestration.resume import NotResumable
from arp.platform.llm.base import LLMClient
from arp.platform.storage.document_blob_store import blob_store_for
from arp.platform.storage.indexing_config import IndexingConfig
from arp.refine.agent import run_turn
from arp.refine.turns import finish_turn
from arp.reporting.service import ReportingService
from arp.research.authority_taxonomy import run as authority_run
from arp.research.indirect_exposure.factory import resolve_indirect_exposure_model
from arp.research.meaning_search import MeaningUnavailable
from arp.research.pipeline import execute_theme_run
from arp.research_desk import uploads
from arp.research_desk.turn import run_turn as run_turn_desk
from arp.retrieval.content_store_factory import content_store_for
from arp.retrieval.registry_factory import _xbrl_source, build_registry
from arp.rfp import store as rfp_store
from arp.run_review.agent import review_run
from arp.run_review.store import ReviewStore
from arp.runtime.extraction_kinds import schema_for
from arp.runtime.schedulers import get_signal_store, get_topic_store, get_web_search_client
from arp.schemas.common import CompanyRef, now_iso
from arp.schemas.reporting import PresentationOrigin, ReportStatus
from arp.schemas.thematic import ThemeDefinition
from arp.stewardship import voting_analysis, voting_backtest, voting_gaps
from arp.storage.reporting_store import ReportingStore
from arp.storage.taxonomy_store import TaxonomyStore
from arp.themes.research import (
    ResearchRecord,
    ResearchStore,
    merge_proposals,
    propose_sources,
    read_sources,
    write_note,
)

logger = logging.getLogger(__name__)

Body = Callable[[dict, Settings, RunStore], Awaitable[None]]


def run_store_for(settings: Settings) -> RunStore:
    return RunStore(require_dsn(settings), settings.runs_dir)


def _reporting_store(settings: Settings) -> ReportingStore:
    return ReportingStore(settings.reports_dir, settings.report_templates_dir, settings.report_images_dir)


def _taxonomy_store(settings: Settings) -> TaxonomyStore:
    return TaxonomyStore(settings.postgres_dsn)


def registry_for(settings: Settings):
    return build_registry(settings, content_store_for(settings))


def mark_run_failed(run_store: RunStore, run_id: str, exc: BaseException) -> None:
    """A crash before the run finished would leave it "running" forever: the run fails, with its traceback as an event."""
    try:  # a refused resume, or vectors that cannot be worked out, say why in their own words (arp.orchestration.resume, arp.research.meaning_search)
        JobManager(run_store).finish_run(run_id, error=str(exc) if isinstance(exc, NotResumable | MeaningUnavailable) else f"{type(exc).__name__}: {exc}")
    except Exception:  # noqa: BLE001 - the run's own error is the one to raise
        logger.exception("could not mark run %s failed", run_id)
    try:
        run_store.append_event(run_id, {"type": "run_failed", "at": datetime.now(UTC).isoformat(), "traceback": traceback_tail(exc)})
    except Exception:  # noqa: BLE001 - the run's own error is the one to raise
        logger.exception("could not record run_failed event for run %s", run_id)


async def _in_run(params: dict, body: Body) -> None:
    """The run's job: `body` with the settings the request ran under; a body that raises marks the run failed."""
    settings = restore_settings(params.get("settings") or {})
    run_store = run_store_for(settings)
    try:
        await body(params, settings, run_store)
    except Exception as exc:
        mark_run_failed(run_store, params["_run_id"], exc)
        raise


def handler(body: Body) -> Callable[[dict], Awaitable[None]]:
    async def run(params: dict) -> None:
        await _in_run(params, body)

    return run


async def _taxonomy_research(params: dict, settings: Settings, run_store: RunStore) -> None:
    await execute_taxonomy_research_run(
        params["_run_id"], llm=build_llm_client(settings), search_client=get_web_search_client(), settings=settings,
        taxonomy_store=_taxonomy_store(settings), run_store=run_store, taxonomy_ids=params.get("taxonomy_ids"),
    )


async def _risk_theme(params: dict, settings: Settings, run_store: RunStore) -> None:
    """Kind `risk_theme_run`: not resumable (`create_risk_theme_run` stores no extraction schema), so one attempt."""
    run_id = params["_run_id"]
    stored_theme = run_store.get_input(run_id, "theme")
    if stored_theme is None:
        raise LookupError(f"Run {run_id} has no stored theme; start a new run.")
    theme = ThemeDefinition.model_validate(stored_theme)
    await execute_theme_run(
        run_id, theme, run_store.load_companies(run_id), llm=build_llm_client(settings),
        verifier_llm=build_verifier_llm_client(settings), registry=registry_for(settings), settings=settings,
        run_store=run_store,
    )


def mark_report_failed(store, report_id: str, error: str) -> None:
    manifest = store.load_manifest(report_id)
    if manifest is not None and manifest.status != ReportStatus.FAILED:
        manifest.status, manifest.error = ReportStatus.FAILED, error
        store.save_manifest(manifest)


async def _presentation(params: dict, settings: Settings, run_store: RunStore) -> None:
    run_id, report_id = params["_run_id"], params["report_id"]
    store, llm = _reporting_store(settings), build_llm_client(settings)
    body = PresentationIn.model_validate(params["body"])
    origin = PresentationOrigin.model_validate(params["origin"])
    try:
        user = Principal.model_validate(params["user"])
        source = load_source(body.source.kind, body.source.id, require_dsn(settings), user.user_id) if body.source else None
        request, usage = await gather(body, source, llm, user)
        await ReportingService(store).create_and_plan(request, llm, report_id=report_id, presentation=origin)
        done = store.load_manifest(report_id)
        done.input_tokens += usage.input_tokens
        done.output_tokens += usage.output_tokens
        store.save_manifest(done)
    except Exception as exc:  # noqa: BLE001 -- persisted on the report and its run, for the Agent screen to show
        logger.warning("Presentation %s failed: %s", report_id, exc)
        mark_report_failed(store, report_id, str(exc))
        JobManager(run_store).finish_run(run_id, error=str(exc))
        return
    JobManager(run_store).finish_run(run_id)


def presentation_gave_up(params: dict, error: str) -> None:
    """After a timeout or the last lost worker: the report fails as the closure's `except` failed it, unless the handler had
    already finished it (the worker died before it marked the job done)."""
    store = _reporting_store(restore_settings(params.get("settings") or {}))
    manifest = store.load_manifest(params["report_id"])
    if manifest is None or manifest.status in (ReportStatus.PENDING, ReportStatus.PLANNING, ReportStatus.RENDERING):
        mark_report_failed(store, params["report_id"], error)


def _research_store(settings: Settings) -> ResearchStore:
    return ResearchStore(settings.runs_dir / "_dossiers" / "research")


async def _dossier_research(params: dict, settings: Settings, run_store: RunStore) -> None:
    run_id, dossier_id = params["_run_id"], params["dossier_id"]
    store = _research_store(settings)
    taxonomy = _taxonomy_store(settings).get(params["taxonomy_id"], params["taxonomy_version"])
    llm = build_llm_client(settings)
    if params["action"] == "propose":
        finish = await _propose(run_id, taxonomy, settings, llm)
    else:
        finish = await _write_note(run_id, dossier_id, taxonomy, settings, llm, store)
    store.update(dossier_id, finish[0])
    JobManager(run_store).finish_run(run_id, error=finish[1])


async def _propose(run_id, taxonomy, settings, llm):
    proposed, error, unreachable = None, None, False
    try:
        proposed = await propose_sources(taxonomy, build_web_search_client(settings.discovery_user_agent), llm)
    except Exception as exc:  # noqa: BLE001 - recorded on the round and the run
        error, unreachable = f"{type(exc).__name__}: {exc}", isinstance(exc, SearchUnreachable)

    def finish(record: ResearchRecord) -> None:
        r = record.latest
        if r is None or r.proposal_run_id != run_id:
            return
        r.search_unreachable = unreachable
        if proposed is None:
            r.plan_status = "proposal_failed"
        else:
            merge_proposals(r, proposed)

    return finish, error


async def _write_note(run_id, dossier_id, taxonomy, settings, llm, store):
    r = store.get(dossier_id).latest
    error, unread = None, []
    try:
        docs, unread = await read_sources([(s, store.file_path(dossier_id, s)) for s in r.sources],
                                          settings.discovery_user_agent)
        if not docs:
            error = "no approved source could be read"
        else:
            sections, dropped = await write_note(taxonomy, docs, llm)
    except Exception as exc:  # noqa: BLE001 - recorded on the note and the run
        error = f"{type(exc).__name__}: {exc}"

    def finish(rec: ResearchRecord) -> None:
        note = rec.latest.note if rec.latest and rec.latest.note_run_id == run_id else None
        if note is None:
            return
        if error:
            note.status, note.error = "write_failed", error
        else:
            note.status, note.sections, note.dropped_items, note.written_at, note.error = "written", sections, dropped, now_iso(), None
        note.unread_sources = unread

    return finish, error


async def _rfp(params: dict, settings: Settings, run_store: RunStore) -> None:
    """Kind `rfp_detect` (a new project: find the questions, then draft) and `rfp_draft` (`redetect`: find them first)."""
    run_id, project_id = params["_run_id"], params["project_id"]
    holdings = bool(params.get("holdings", False))  # the person who started the run may see holdings
    llm, verifier = build_llm_client(settings), build_verifier_llm_client(settings)
    if params.get("redetect", True):
        with transaction() as s:  # the original is fetched here, after the project row lock is released
            project = s.get(m.RfpProject, project_id)
            filename, key = project.filename, project.content_key
        try:
            data = blob_store_for(IndexingConfig.from_settings(settings)).get(key)
        except Exception:
            rfp_store.set_run_status(project_id, "failed")
            raise
        await rfp_store.detect_and_fill(
            project_id, data, PurePath(filename).suffix.lower(), llm, verifier, settings,
            holdings=holdings, only_new=bool(params.get("only_new")), notes=rfp_store.RunNotes(run_store, run_id),
        )
    else:
        try:
            await rfp_store.autofill(project_id, llm, verifier, settings, holdings=holdings,
                                     notes=rfp_store.RunNotes(run_store, run_id))
            rfp_store.set_run_status(project_id, "done")
        except Exception:
            rfp_store.set_run_status(project_id, "failed")
            raise
    JobManager(run_store).finish_run(run_id)


async def _report_draft(params: dict, settings: Settings, run_store: RunStore) -> None:
    await write_draft(require_dsn(settings), params["report_id"], params["_run_id"], build_llm_client(settings), build_verifier_llm_client(settings),
                      settings, holdings=bool(params.get("holdings")))
    JobManager(run_store).finish_run(params["_run_id"])


async def _refine_turn(params: dict, settings: Settings, run_store: RunStore) -> None:
    await run_turn(
        params["turn_id"], params["kind"], params["doc_id"], params["message"], params["history"],
        build_llm_client(settings), _reporting_store(settings), today=rfp_store.today(), verifier=build_verifier_llm_client(settings),
        holdings=bool(params.get("holdings", False)),
    )
    JobManager(run_store).finish_run(params["_run_id"])


def refine_turn_gave_up(params: dict, error: str) -> None:
    finish_turn(params["turn_id"], "failed", error="interrupted")  # a timeout and a lost worker read the same


async def _authority_taxonomy(params: dict, settings: Settings, run_store: RunStore) -> None:
    run_id, llm = params["_run_id"], build_llm_client(settings)
    if params["stage"] == "discover":
        await authority_run.discover(run_id, run_store=run_store, search_client=get_web_search_client(), llm=llm,
                                     user_agent=settings.discovery_user_agent)
        return
    model = resolve_indirect_exposure_model(settings) if authority_run.load_state(run_id, run_store).value_chain else None
    await authority_run.extract(run_id, run_store=run_store, llm=llm, settings=settings,
                                user_agent=settings.discovery_user_agent, value_chain_model=model)


async def _calibration(params: dict, settings: Settings, run_store: RunStore) -> None:
    await execute_calibration_run(params["_run_id"], registry=registry_for(settings), run_store=run_store)


async def _emerging_themes(params: dict, settings: Settings, run_store: RunStore) -> None:
    await execute_emerging_themes_run(
        params["_run_id"], [CompanyRef.model_validate(c) for c in params["companies"]], llm=build_llm_client(settings),
        sources=default_sources(settings), settings=settings, run_store=run_store, topic_store=get_topic_store(),
        xbrl_source=_xbrl_source(settings) if settings.xbrl_facts_enabled else None, signal_store=get_signal_store(),
        fetch=params["fetch"],
    )


async def _transition_refresh(params: dict, settings: Settings, run_store: RunStore) -> None:
    await execute_refresh_run(params["_run_id"], settings=settings, run_store=run_store)


async def _barrier_derivation(params: dict, settings: Settings, run_store: RunStore) -> None:
    await run_derivation(
        run_store, params["_run_id"], settings, llms=lambda: (build_llm_client(settings), build_verifier_llm_client(settings)),
    )


risk_theme_run = handler(_risk_theme)
taxonomy_research_run = handler(_taxonomy_research)
presentation = handler(_presentation)
dossier_research = handler(_dossier_research)
rfp = handler(_rfp)
report_draft = handler(_report_draft)
refine_turn = handler(_refine_turn)
authority_taxonomy = handler(_authority_taxonomy)
calibration_run = handler(_calibration)
emerging_themes_run = handler(_emerging_themes)
transition_refresh_run = handler(_transition_refresh)
barrier_derivation = handler(_barrier_derivation)


# --- slice 3: the kinds that used to be closures of the API process and daemon threads. Each ends the row it owns on its own
# (they never raise); `*_gave_up` is the kind's `on_fail`, called after a timeout or the last lost worker. -----------


async def _in_daemon_thread(fn, /, *args, **kwargs):
    """`fn(*args, **kwargs)` on a thread of its own and its result awaited. Not `asyncio.to_thread`: that thread belongs to
    the loop's shared executor, which a long plan would hold and which keeps the process alive after SIGTERM until it ends.
    The thread gets a copy of the job's context, so what it does still counts for the job and its person."""
    loop = asyncio.get_running_loop()
    done = loop.create_future()

    def settle(result, error) -> None:
        if not done.cancelled():
            (done.set_exception(error) if error else done.set_result(result))

    def go() -> None:
        try:
            result, error = fn(*args, **kwargs), None
        except BaseException as exc:  # noqa: BLE001 - handed to the awaiting task
            result, error = None, exc
        with suppress(RuntimeError):  # the loop is closed: nobody waits for this any more
            loop.call_soon_threadsafe(settle, result, error)

    threading.Thread(target=contextvars.copy_context().run, args=(go,), name="plan-run", daemon=True).start()
    return await done


async def plan_run(params: dict) -> None:
    """Kind `plan_run`: runs the plan up to its next review gate or end (`scan` or the API queued it). A plan that is no
    longer active (cancelled, or ended meanwhile) is left as it is. A lost lease stops the plan before its next step and
    leaves it `running` for attempt 2."""
    from arp.orchestration import plan_worker
    from arp.orchestration.plan_executor import PlanNotRunnable, run_plan

    plan_id, stop = params["plan_id"], threading.Event()
    try:
        store = plan_worker.plan_store()
        if store.get(plan_id)["status"] not in ("running", "awaiting_review"):
            return  # cancelled or ended since it was queued: nothing to run, and no runtime to build
        steps, reviewed = plan_worker.build_runtime(get_settings())
        await _in_daemon_thread(run_plan, plan_id, store, steps, reviewed, return_at_gate=True, active_only=True, stop=stop)
    except PlanNotRunnable:
        return
    except asyncio.CancelledError:
        stop.set()
        raise
    except Exception as exc:
        # `run_plan` fails the plan itself when a step breaks; this is anything else (no runtime, database away). The
        # job fails too (re-raised), and the plan fails here so `scan` does not queue it again and again.
        plan_run_gave_up(params, f"{type(exc).__name__}: {exc}")
        raise


def plan_run_gave_up(params: dict, error: str) -> None:
    """Kind `plan_run`, after the last lost worker or an error outside the steps: the plan fails, so `scan` does not
    queue it again and again. Resume runs it from where it stopped."""
    from arp.orchestration import plan_worker

    store = plan_worker.plan_store()
    if store.claim(params["plan_id"], {"running", "awaiting_review"}, "failed"):
        store.set_status(params["plan_id"], "failed", error=error)


def _steps_outside_skill(steps: list[dict], skill: Skill | None) -> list[str]:
    if skill is None or skill.advisory:
        return []
    return [f"step {s['kind']} is not allowed by skill {skill.id}" for s in steps if s["kind"] not in skill.capabilities]


async def _draft_plan_turn(question: str, llm: LLMClient, store: PlanStore, skill: Skill | None) -> dict:
    """Drafts a plan; with a skill, the planner sees its instructions and a step the skill does not list is an error."""
    context = await asyncio.to_thread(current_planner_context)
    if skill:
        context += skill.prompt_block()
    try:
        plan_id = await draft_plan(question, llm, store, context,
                                   check=lambda steps: [*check_sources(steps), *unknown_schemas(steps),
                                                         *_steps_outside_skill(steps, skill)])
    except PlanRejected as exc:
        return agent_turns.failed(str(exc))
    except NotConfigured:
        raise
    except Exception as exc:  # noqa: BLE001 - a model error is a failed turn
        return agent_turns.failed(f"the planner model failed: {exc}")
    return {"status": "draft", "plan_id": plan_id}


def _drop_stopped(outcome: dict, dsn: str, user_id: str) -> None:
    """What a turn made after its asker stopped it must not wait for a review."""
    if outcome.get("exploration_id"):
        ExplorationStore(dsn).discard(outcome["exploration_id"], user_id)
    if outcome.get("plan_id"):
        PlanStore(dsn).set_status(outcome["plan_id"], "cancelled")


async def agent_turn(params: dict) -> None:
    """Kind `agent_turn`: runs a `code`, `plan` or `assignment` turn and writes its outcome into the stored turn.
    A handler that raises ends its own turn: `on_fail` runs only on a timeout or a give-up."""
    try:
        settings = restore_settings(params["settings"])
        principal = Principal.model_validate(params["principal"])
        skill = next((s for s in skills() if s.id == params["skill"]), None) if params["skill"] else None
        if skill is not None and params.get("skill_advisory"):
            skill = replace(skill, advisory=True)
        dsn = require_dsn(settings)
        store = agent_turns.TurnStore(dsn)
        log: list[dict] = []  # what a company analysis did, for its audit trail
        try:
            if params["route"] == "code":
                outcome = await turn_run.run_code(params["question"], ExplorationStore(dsn), settings, principal,
                                                  max_turns=params["max_turns"], skill=skill)
            elif params["route"] == "assignment":
                outcome = await assignment.write(assignment.AssignmentRequest.model_validate(params["assignment"]), build_llm_client(settings), principal,
                                                 trust_floor=params["trust_floor"], on_step=lambda steps: store.finish(params["turn_id"], {"steps": steps}), log=log)
            else:
                outcome = await _draft_plan_turn(params["question"], build_llm_client(settings), PlanStore(dsn), skill)
        except NotConfigured as exc:
            outcome = agent_turns.failed(str(exc))
        kept = store.finish(params["turn_id"], outcome)
        if not kept:
            _drop_stopped(outcome, dsn, principal.user_id)
        elif outcome.get("exploration_id") or log:
            _keep_audit_trail(params, dsn, settings, principal, log)
    except Exception as exc:
        agent_turns.TurnStore(require_dsn(get_settings())).finish(params["turn_id"], agent_turns.failed(f"the turn failed: {exc}"))
        raise


def _keep_audit_trail(params: dict, dsn: str, settings: Settings, principal: Principal, log: list[dict]) -> None:
    """The trail of a calculation (its code, the data it read and its result) or of a company analysis (`log`)."""
    turn = agent_turns.TurnStore(dsn).get(params["turn_id"], principal.user_id)
    if turn and log:
        audit_chain.keep(dsn, turn, log, user_id=principal.user_id, context=turn["context"], trust_floor=params["trust_floor"],
                         model=settings.llm_model, asked_at=turn["created_at"])
        return
    exploration = ExplorationStore(dsn).get(turn["exploration_id"]) if turn else None
    if exploration:
        audit_chain.keep(dsn, turn, [], user_id=principal.user_id, context=turn["context"], trust_floor="accepted", model=exploration["model"] or settings.agent_router_model,
                         code_turns=audit_trail.code_turns(exploration, dsn), asked_at=turn["created_at"])


def agent_turn_gave_up(params: dict, error: str) -> None:
    agent_turns.fail_running(require_dsn(get_settings()), params["turn_id"])


def sweep_agent_turns(dsn: str) -> int:
    return agent_turns.sweep(dsn)


async def data_state_release(params: dict) -> None:
    await asyncio.to_thread(data_hub.apply_release, require_dsn(get_settings()), params["state_id"], datetime.now(UTC).date())


async def data_check(params: dict) -> None:
    await asyncio.to_thread(data_hub.run_data_check, require_dsn(get_settings()), params["_job_id"])


def data_state_release_gave_up(params: dict, error: str) -> None:
    del error  # a timeout or a lost worker; the approver reads what it means for the data
    data_hub.fail_release(require_dsn(get_settings()), params["state_id"], data_hub.RELEASE_STOPPED)


async def desk_upload(params: dict) -> None:
    await uploads.read_upload(params["upload_id"])


async def library_read(params: dict) -> None:
    settings = restore_settings(params.get("settings") or {})
    await asyncio.to_thread(library_intake.read, params["doc_id"], settings, content_store_for(settings))


async def report_read(params: dict) -> None:
    await asyncio.to_thread(report_reading.read, Path(params["path"]), restore_settings(params.get("settings") or {}))


def library_read_gave_up(params: dict, _error: str) -> None:
    library_intake.fail(require_dsn(restore_settings(params.get("settings") or {})), params["doc_id"], library_intake.READ_STOPPED)


async def desk_turn(params: dict) -> None:
    await run_turn_desk(params["turn_id"], build_llm_client(restore_settings(params.get("settings") or {})))


async def run_review(params: dict) -> None:
    settings = restore_settings(params.get("settings") or {})
    await review_run(settings, run_store_for(settings), params["run_id"])


def run_review_gave_up(params: dict, error: str) -> None:
    ReviewStore(require_dsn(restore_settings(params.get("settings") or {}))).fail_running(params["run_id"])


async def schema_draft(params: dict) -> None:
    settings = restore_settings(params.get("settings") or {})
    await run_draft(settings, run_store_for(settings), params["draft_id"])


def schema_draft_gave_up(params: dict, error: str) -> None:
    settings = restore_settings(params.get("settings") or {})
    fail_if_running(settings, run_store_for(settings), params["draft_id"])


async def theme_graph_proposals(params: dict) -> None:
    settings = restore_settings(params.get("settings") or {})
    dsn = require_dsn(settings)
    taxonomy = theme_graph.load_taxonomy(TaxonomyStore(dsn), params["taxonomy_id"], params["version"])
    await theme_proposals.run_proposals(BuilderStore(dsn), taxonomy, build_llm_client(settings), settings)


def theme_graph_proposals_gave_up(params: dict, error: str) -> None:
    dsn = require_dsn(restore_settings(params.get("settings") or {}))
    theme_proposals.finish(BuilderStore(dsn), params["taxonomy_id"], params["version"], theme_proposals.INTERRUPTED)


def sweep_theme_graph_proposals(dsn: str) -> int:
    return theme_proposals.sweep(dsn)


async def research_folder(params: dict) -> None:
    settings = restore_settings(params.get("settings") or {})
    dsn = require_dsn(settings)
    filings = EdgarDocumentSource(settings.edgar_user_agent, settings.cache_dir)
    facts = XbrlFactSource(filings, settings.cache_dir)
    tools = research_run.tools_for(dsn, settings, build_llm_client(settings), build_verifier_llm_client(settings), facts, filings)
    await research_run.run(dsn, params["folder_id"], tools)


def research_folder_gave_up(params: dict, error: str) -> None:
    research_run.gave_up(require_dsn(restore_settings(params.get("settings") or {})), params["folder_id"])


async def company_risks(params: dict) -> None:
    settings = restore_settings(params.get("settings") or {})
    dsn = require_dsn(settings)
    filings = EdgarDocumentSource(settings.edgar_user_agent, settings.cache_dir)
    tools = company_risks_run.Tools(
        model=lambda: build_llm_client(settings), model_name=settings.llm_model,
        report_text=lambda filing: data_hub.sec_library.older_section(dsn, filings, filing, "risk_factors"))
    await company_risks_run.run(dsn, params, tools)


def company_risks_gave_up(params: dict, error: str) -> None:
    company_risks_run.gave_up(require_dsn(restore_settings(params.get("settings") or {})), params["task"])


async def involvement_collect(params: dict) -> None:
    settings = restore_settings(params.get("settings") or {})
    tools = involvement.Tools(
        settings=settings, llm=build_llm_client(settings), store=content_store_for(settings),
        schema=schema_for("involvement_activities", SchemaRegistry()))
    await involvement.collect(UUID(params["company_id"]), tools)


async def research_watch(params: dict) -> None:
    settings = restore_settings(params.get("settings") or {})
    dsn = require_dsn(settings)
    tools = watch_run.tools_for(dsn, settings, build_llm_client(settings), EdgarDocumentSource(settings.edgar_user_agent, settings.cache_dir))
    await watch_run.run(dsn, params["folder_id"], tools)


def research_watch_gave_up(params: dict, error: str) -> None:
    watch_run.gave_up(require_dsn(restore_settings(params.get("settings") or {})), params["folder_id"])


async def profile_test(params: dict) -> None:
    settings = restore_settings(params.get("settings") or {})
    await asyncio.to_thread(run_profile_test, params["name"], ProfileSettings.model_validate(params["profile"]),
                            params["started_at"], settings)


def profile_test_gave_up(params: dict, error: str) -> None:
    settings = restore_settings(params.get("settings") or {})
    ProfileTestStore(require_dsn(settings)).finish(params["name"], params["started_at"], error=PROFILE_TEST_INTERRUPTED)


async def vote_backtest(params: dict) -> None:
    """Kind `vote_backtest`: evaluate the stored request. An error ends the document as failed. The kind has two attempts: the engine
    repeats a job only after a lost worker, and a job given up after the second attempt ends the document (`vote_backtest_gave_up`)."""
    settings = restore_settings(params.get("settings") or {})
    dsn = require_dsn(settings)
    try:
        await asyncio.to_thread(vote_backtest_job.run_job, dsn, params["backtest_id"])
    except Exception as exc:
        voting_backtest.fail(dsn, params["backtest_id"], f"{type(exc).__name__}: {exc}")
        raise


def vote_backtest_gave_up(params: dict, error: str) -> None:
    voting_backtest.fail(require_dsn(restore_settings(params.get("settings") or {})), params["backtest_id"], error)


async def vote_comparison(params: dict) -> None:
    """Kind `vote_comparison`: evaluate the stored request, with two attempts like `vote_backtest`."""
    dsn = require_dsn(restore_settings(params.get("settings") or {}))
    try:
        await asyncio.to_thread(vote_compare.run_job, dsn, params["comparison_id"])
    except Exception as exc:
        vote_compare.fail(dsn, params["comparison_id"], f"{type(exc).__name__}: {exc}")
        raise


def vote_comparison_gave_up(params: dict, error: str) -> None:
    vote_compare.fail(require_dsn(restore_settings(params.get("settings") or {})), params["comparison_id"], error)


async def vote_analysis(params: dict) -> None:
    """Kind `vote_analysis`: answer the questions of one ballot item; one attempt, a failure ends the document."""
    settings = restore_settings(params.get("settings") or {})
    dsn = require_dsn(settings)
    try:
        await vote_analysis_job.run_job(dsn, settings, build_llm_client(settings), params["item_id"], schema_for("ballot_questions", SchemaRegistry()))
    except Exception as exc:
        voting_analysis.fail(dsn, params["item_id"], f"{type(exc).__name__}: {exc}")
        raise


def vote_analysis_gave_up(params: dict, error: str) -> None:
    voting_analysis.fail(require_dsn(restore_settings(params.get("settings") or {})), params["item_id"], error)


async def vote_gap_fill(params: dict) -> None:
    """Kind `vote_gap_fill`: search the meeting's other filings for its missing facts; one attempt, a failure ends the log."""
    settings = restore_settings(params.get("settings") or {})
    dsn = require_dsn(settings)
    source = EdgarDocumentSource(settings.edgar_user_agent, settings.cache_dir)
    again = tuple(params["again"]) if params.get("again") else None
    try:
        await vote_gaps_job.run_job(dsn, settings, source, params["meeting_id"], params["actor"], params["role"], again)
    except Exception as exc:
        voting_gaps.fail(dsn, params["meeting_id"], f"{type(exc).__name__}: {exc}")
        raise


async def vote_filings(params: dict) -> None:
    """Kind `vote_filings`: load the filings of a meeting, read its figures and facts, evaluate it; a failure ends the log."""
    settings = restore_settings(params.get("settings") or {})
    dsn = require_dsn(settings)
    source = EdgarDocumentSource(settings.edgar_user_agent, settings.cache_dir)
    try:
        await vote_filings_job.run_job(dsn, settings, source, XbrlFactSource(source, settings.cache_dir), params["meeting_id"], params["actor"], params["role"])
    except Exception as exc:
        vote_filings_job.fail(dsn, params["meeting_id"], f"{type(exc).__name__}: {exc}")
        raise


def vote_filings_gave_up(params: dict, error: str) -> None:
    if error == "interrupted":
        error = "The load was interrupted. Load it again."
    vote_filings_job.fail(require_dsn(restore_settings(params.get("settings") or {})), params["meeting_id"], error)


def vote_gap_fill_gave_up(params: dict, error: str) -> None:
    """The engine gave the job up (a lost worker, a timeout): the log says so and what to do."""
    if error == "interrupted":
        error = "The search was interrupted. Start it again."
    voting_gaps.fail(require_dsn(restore_settings(params.get("settings") or {})), params["meeting_id"], error)


async def project_calculations(params: dict) -> None:
    await asyncio.to_thread(calculation_step.run, params["project_id"], restore_settings(params.get("settings") or {}))


async def project_calibration(params: dict) -> None:
    settings = restore_settings(params.get("settings") or {})
    schema_check = bool(params.get("schema_check"))
    llm = build_verifier_llm_client(settings) if params.get("wording") or schema_check else None
    await analysis.run_job(params["project_id"], params["calibration_id"], settings, run_store_for(settings), llm, schema_check=schema_check)


def project_calibration_gave_up(params: dict, error: str) -> None:
    settings = restore_settings(params.get("settings") or {})
    calibration.finish(require_dsn(settings), params["calibration_id"], error=calibration.INTERRUPTED)


def sweep_project_calibrations(dsn: str) -> int:
    return calibration.sweep(dsn)


async def green_bond_report_search(params: dict) -> None:
    outcome = await report_search.search_reports(build_web_search_client(get_settings().discovery_user_agent))
    logger.info("Green bond report search: %s", outcome.model_dump())
    if outcome.stopped:
        raise SearchUnreachable("The search engine refused several questions in a row.")


async def tracker_check(params: dict) -> None:
    settings = get_settings()
    await asyncio.to_thread(run_check, settings, TrackerStore(require_dsn(settings)))


def sweep_run_reviews(dsn: str) -> int:
    return ReviewStore(dsn).sweep()


def sweep_schema_drafts(dsn: str) -> int:
    settings = get_settings()
    return drafts_sweep(settings, run_store_for(settings))


def sweep_profile_tests(dsn: str) -> int:
    return ProfileTestStore(dsn).sweep()
