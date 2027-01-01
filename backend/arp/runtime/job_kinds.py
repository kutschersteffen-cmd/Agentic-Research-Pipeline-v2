"""The handlers of the job kinds (spec postgres-job-engine), registered by `wire()`. A handler rebuilds everything
it needs from its params, the stored run and `restore_settings`: it runs in `arp worker run`, not in the request."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime

from arp.config import get_settings
from arp.db.runs import RunStore
from arp.domains.argus import report_reading
from arp.domains.argus.green_bonds import report_search
from arp.domains.argus.involvement import collect as involvement
from arp.domains.data_hub import public as data_hub
from arp.domains.data_hub.public import library_intake
from arp.domains.rd_lab import public as rd_lab
from arp.domains.rd_lab.company_risks import run as company_risks_run
from arp.domains.rd_lab.research_folder import run as research_run
from arp.domains.rd_lab.research_folder import watch_run
from arp.job_runtime.job_manager import JobManager
from arp.job_runtime.jobs import JobKind, register_kind, restore_settings
from arp.orchestration.resume import execute_stored_run, resume_run
from arp.refine import turns as refine_turns
from arp.research_desk import turn as desk_turn
from arp.research_desk import uploads
from arp.runtime import job_handlers
from arp.runtime.job_handlers import registry_for as _registry
from arp.runtime.job_handlers import run_store_for as _run_store
from arp.schemas.common import JobStatus

logger = logging.getLogger(__name__)

RUN_ATTEMPTS = 3  # a lost worker costs at most two repeats: attempts 2 and 3 resume, skipping the companies already done
PLAN_ATTEMPTS = 3  # attempts 2 and 3 resume: `run_plan` reuses the calls that finished
REFINE_TIMEOUT_S = 30 * 60
DESK_UPLOAD_TIMEOUT_S = 60 * 60
DESK_TURN_TIMEOUT_S = 30 * 60
AGENT_TURN_TIMEOUT_S = 30 * 60  # a code or plan turn; one attempt, a lost worker fails the turn
BARRIER_DERIVATION_TIMEOUT_S = 60 * 60  # fetching and extracting a cell's sources; one attempt, a lost worker fails the run
REVIEW_TIMEOUT_S = 15 * 60  # the run review
SCHEMA_DRAFT_TIMEOUT_S = 30 * 60
THEME_GRAPH_TIMEOUT_S = 15 * 60
REPORT_DRAFT_TIMEOUT_S = 60 * 60  # up to three model calls a part for the 26 parts of a report
RESEARCH_FOLDER_TIMEOUT_S = 60 * 60  # at most a few steps, each with a handful of model calls
COMPANY_RISKS_TIMEOUT_S = 60 * 60  # sorting takes a few minutes; the older reports of a sector come from the SEC, one a second
PROFILE_TEST_TIMEOUT_S = 2 * 60 * 60
VOTE_BACKTEST_TIMEOUT_S = 60 * 60
VOTE_COMPARISON_TIMEOUT_S = 60 * 60
VOTE_GAP_FILL_TIMEOUT_S = 30 * 60
VOTE_FILINGS_TIMEOUT_S = 40 * 60
VOTE_ANALYSIS_TIMEOUT_S = 15 * 60
PROJECT_CALCULATIONS_TIMEOUT_S = 15 * 60  # reads a project's cells and writes its results; no model. One attempt: a second would find a waiting job
PROJECT_CALIBRATION_TIMEOUT_S = 15 * 60  # reads the decisions of a project's runs; at most one model call per object type, or one per 60 fields for a schema check
REPORT_SEARCH_TIMEOUT_S = 60 * 60  # one question to the search engine for each issuer, with a pause between them
INVOLVEMENT_TIMEOUT_S = 60 * 60  # two model calls and one per activity with passages
TRACKER_CHECK_TIMEOUT_S = 15 * 60  # one reading of Outlook and Aladdin; the hourly check comes anyway
DATA_STATE_TIMEOUT_S = 30 * 60  # writes a released data state in one transaction
_registered = False


def _is_over(run_store: RunStore, run_id: str) -> bool:
    """A retried start whose run is already over: the lost attempt finished it, or the user cancelled it meanwhile
    (a resume would clear that request). Nothing is left to run; a cancel request is carried out."""
    manifest = run_store.load_manifest(run_id)
    if manifest.status not in (JobStatus.RUNNING, JobStatus.PENDING):
        return True
    if manifest.cancel_requested:
        JobManager(run_store).finish_run(run_id)
        return True
    return False


async def _run_job(params: dict) -> None:
    """Kind `run`. `mode` `start` runs the run type's stored execution; `resume` continues it (what `resume_run`
    does); attempts 2 and 3 always resume."""
    try:
        settings = restore_settings(params.get("settings") or {})
        run_store = _run_store(settings)
    except Exception as exc:  # a patch this worker cannot read: nothing else would end the run
        _run_job_gave_up(params, f"Could not start the run: {exc}")
        raise
    run_id = params["_run_id"]
    retry = params["_attempt"] > 1 and params.get("mode") != "resume"  # the worker of the previous attempt was lost
    if retry and _is_over(run_store, run_id):
        return
    resume = params.get("mode") == "resume" or retry
    try:
        if resume:
            await resume_run(run_id, settings=settings, run_store=run_store, registry=_registry(settings),
                             use_current_settings=bool(params.get("use_current_settings")))
        else:
            if run_store.load_manifest(run_id).params.get("batch_id") and not JobManager(run_store).start_if_pending(run_id):
                return  # a batch's sub-run that was cancelled before its turn: nothing to run
            await execute_stored_run(run_id, settings=settings, run_store=run_store, registry=_registry(settings))
    except asyncio.CancelledError:
        raise  # a lost lease or a stopping worker: the job is retried, or given up (which cleans up)
    except Exception as exc:
        job_handlers.mark_run_failed(run_store, run_id, exc)
        raise


async def _run_then_values(params: dict) -> None:
    """Kinds `run` and `theme_run`: the run, then, for a theme run with the switch on, the run that reads the values of the schema (spec
    theme-lab-values). A stopped theme run that is continued is a job of kind `run`. A run that ended stopped or failed starts none; a repeated job
    whose run is over already gets here too, and starts none twice."""
    await _run_job(params)
    try:
        settings = restore_settings(params.get("settings") or {})
        await asyncio.to_thread(rd_lab.read_values_after_theme_run, settings, _run_store(settings), params["_run_id"])
    except Exception:  # noqa: BLE001 - the theme run is finished whatever the values do; a person can start the reading by hand
        logger.exception("run %s: the run of values did not start", params["_run_id"])


def _run_job_gave_up(params: dict, error: str) -> None:
    """Kind `run`, after a timeout or the last lost worker: the run fails as the old reapers failed it."""
    try:
        settings = restore_settings(params.get("settings") or {})
    except Exception:  # noqa: BLE001 - only the database and the run folder are needed to end the run
        settings = get_settings()
    run_id, run_store = params["_run_id"], _run_store(settings)
    manifest = run_store.load_manifest(run_id)
    if manifest is not None and manifest.status == JobStatus.COMPLETED:
        return  # the handler finished the run, then the worker died before it marked the job done: the run stays completed
    JobManager(run_store).finish_run(run_id, error=error)
    run_store.append_event(run_id, {"type": "run_failed", "at": datetime.now(UTC).isoformat(),
                                    "traceback": error})


def _and_run_failed(also):
    """`on_fail` of a kind that owns a row outside `runs`: the run fails, then `also` fails that row."""
    def on_fail(params: dict, error: str) -> None:
        _run_job_gave_up(params, error)
        also(params, error)

    return on_fail


def register_job_kinds() -> None:
    """Idempotent: every entrypoint calls `wire()`."""
    global _registered
    if _registered:
        return
    register_kind(JobKind("run", _run_then_values, max_attempts=RUN_ATTEMPTS, on_fail=_run_job_gave_up))
    # Run types that `resume_run` continues take the same job as `run` (stored execution, attempts 2 and 3 resume).
    register_kind(JobKind("theme_run", _run_then_values, max_attempts=RUN_ATTEMPTS, on_fail=_run_job_gave_up))
    register_kind(JobKind("identity_run", _run_job, max_attempts=RUN_ATTEMPTS, on_fail=_run_job_gave_up))
    # One attempt: a lost worker fails the run (and what hangs on it) and the user starts it again.
    for name, body in {
        "risk_theme_run": job_handlers.risk_theme_run, "taxonomy_research_run": job_handlers.taxonomy_research_run,
        "dossier_research": job_handlers.dossier_research, "rfp_detect": job_handlers.rfp, "rfp_draft": job_handlers.rfp,
        "authority_taxonomy": job_handlers.authority_taxonomy, "calibration_run": job_handlers.calibration_run,
        "emerging_themes_run": job_handlers.emerging_themes_run,
        "transition_refresh_run": job_handlers.transition_refresh_run,
    }.items():
        register_kind(JobKind(name, body, on_fail=_run_job_gave_up))
    register_kind(JobKind("report_draft", job_handlers.report_draft, timeout_s=REPORT_DRAFT_TIMEOUT_S, on_fail=_run_job_gave_up))
    register_kind(JobKind("barrier_derivation", job_handlers.barrier_derivation, timeout_s=BARRIER_DERIVATION_TIMEOUT_S,
                          on_fail=_run_job_gave_up))
    register_kind(JobKind("presentation", job_handlers.presentation,
                          on_fail=_and_run_failed(job_handlers.presentation_gave_up)))
    register_kind(JobKind("refine_turn", job_handlers.refine_turn, timeout_s=REFINE_TIMEOUT_S,
                          on_fail=_and_run_failed(job_handlers.refine_turn_gave_up), sweep=refine_turns.sweep))
    # Kinds with one attempt, that end the row they own themselves, and a sweep for the rows left `running` with no job.
    register_kind(JobKind("plan_run", job_handlers.plan_run, max_attempts=PLAN_ATTEMPTS, on_fail=job_handlers.plan_run_gave_up))
    register_kind(JobKind("desk_upload", job_handlers.desk_upload, timeout_s=DESK_UPLOAD_TIMEOUT_S,
                          on_fail=lambda p, _e: uploads.fail_reading(p["upload_id"]), sweep=uploads.sweep))
    register_kind(JobKind(report_reading.JOB, job_handlers.report_read, timeout_s=DESK_UPLOAD_TIMEOUT_S))
    register_kind(JobKind(library_intake.JOB, job_handlers.library_read, timeout_s=DESK_UPLOAD_TIMEOUT_S,
                          on_fail=job_handlers.library_read_gave_up, sweep=library_intake.sweep))
    register_kind(JobKind("desk_turn", job_handlers.desk_turn, timeout_s=DESK_TURN_TIMEOUT_S,
                          on_fail=lambda p, _e: desk_turn.fail_turn(p["turn_id"]), sweep=desk_turn.sweep))
    register_kind(JobKind(data_hub.RELEASE_JOB, job_handlers.data_state_release, timeout_s=DATA_STATE_TIMEOUT_S,
                          on_fail=job_handlers.data_state_release_gave_up, sweep=data_hub.fail_interrupted_releases))
    register_kind(JobKind(data_hub.DATA_CHECK_JOB, job_handlers.data_check, timeout_s=data_hub.DATA_CHECK_TIMEOUT_S))
    register_kind(JobKind("agent_turn", job_handlers.agent_turn, timeout_s=AGENT_TURN_TIMEOUT_S,
                          on_fail=job_handlers.agent_turn_gave_up, sweep=job_handlers.sweep_agent_turns))
    register_kind(JobKind("run_review", job_handlers.run_review, timeout_s=REVIEW_TIMEOUT_S,
                          on_fail=job_handlers.run_review_gave_up, sweep=job_handlers.sweep_run_reviews))
    register_kind(JobKind("schema_draft", job_handlers.schema_draft, timeout_s=SCHEMA_DRAFT_TIMEOUT_S,
                          on_fail=job_handlers.schema_draft_gave_up, sweep=job_handlers.sweep_schema_drafts))
    register_kind(JobKind("theme_graph_proposals", job_handlers.theme_graph_proposals, timeout_s=THEME_GRAPH_TIMEOUT_S,
                          on_fail=job_handlers.theme_graph_proposals_gave_up, sweep=job_handlers.sweep_theme_graph_proposals))
    register_kind(JobKind(research_run.JOB, job_handlers.research_folder, timeout_s=RESEARCH_FOLDER_TIMEOUT_S,
                          on_fail=job_handlers.research_folder_gave_up, sweep=research_run.sweep))
    register_kind(JobKind(company_risks_run.JOB, job_handlers.company_risks, timeout_s=COMPANY_RISKS_TIMEOUT_S,
                          on_fail=job_handlers.company_risks_gave_up, sweep=company_risks_run.sweep))
    register_kind(JobKind(watch_run.JOB, job_handlers.research_watch, timeout_s=RESEARCH_FOLDER_TIMEOUT_S,
                          on_fail=job_handlers.research_watch_gave_up, sweep=watch_run.sweep))
    register_kind(JobKind("profile_test", job_handlers.profile_test, timeout_s=PROFILE_TEST_TIMEOUT_S,
                          on_fail=job_handlers.profile_test_gave_up, sweep=job_handlers.sweep_profile_tests))
    register_kind(JobKind("project_calculations", job_handlers.project_calculations, timeout_s=PROJECT_CALCULATIONS_TIMEOUT_S))
    register_kind(JobKind("project_calibration", job_handlers.project_calibration, timeout_s=PROJECT_CALIBRATION_TIMEOUT_S,
                          on_fail=job_handlers.project_calibration_gave_up, sweep=job_handlers.sweep_project_calibrations))
    register_kind(JobKind("vote_backtest", job_handlers.vote_backtest, max_attempts=2, timeout_s=VOTE_BACKTEST_TIMEOUT_S,
                          on_fail=job_handlers.vote_backtest_gave_up))
    register_kind(JobKind("vote_comparison", job_handlers.vote_comparison, max_attempts=2, timeout_s=VOTE_COMPARISON_TIMEOUT_S,
                          on_fail=job_handlers.vote_comparison_gave_up))
    register_kind(JobKind("vote_gap_fill", job_handlers.vote_gap_fill, timeout_s=VOTE_GAP_FILL_TIMEOUT_S,
                          on_fail=job_handlers.vote_gap_fill_gave_up))
    register_kind(JobKind("vote_filings", job_handlers.vote_filings, timeout_s=VOTE_FILINGS_TIMEOUT_S, on_fail=job_handlers.vote_filings_gave_up))
    register_kind(JobKind("vote_analysis", job_handlers.vote_analysis, timeout_s=VOTE_ANALYSIS_TIMEOUT_S, on_fail=job_handlers.vote_analysis_gave_up))
    register_kind(JobKind(report_search.JOB, job_handlers.green_bond_report_search, timeout_s=REPORT_SEARCH_TIMEOUT_S))
    register_kind(JobKind(involvement.JOB, job_handlers.involvement_collect, timeout_s=INVOLVEMENT_TIMEOUT_S))
    register_kind(JobKind("tracker_check", job_handlers.tracker_check, timeout_s=TRACKER_CHECK_TIMEOUT_S))
    _registered = True
