"""The handlers of the job kinds (spec postgres-job-engine), registered by `wire()`. A handler rebuilds everything
it needs from its params, the stored run and `restore_settings`: it runs in `arp worker run`, not in the request."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime

from arp.argus.run_review import review_after_run
from arp.config import get_settings
from arp.db.runs import RunStore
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
REVIEW_TIMEOUT_S = 15 * 60  # the run review and the Argus run review
SCHEMA_DRAFT_TIMEOUT_S = 30 * 60
PROFILE_TEST_TIMEOUT_S = 2 * 60 * 60
VOTE_BACKTEST_TIMEOUT_S = 60 * 60
VOTE_GAP_FILL_TIMEOUT_S = 30 * 60
PROJECT_CALIBRATION_TIMEOUT_S = 15 * 60  # reads the decisions of a project's runs; no model call
_registered = False


def _drop_retrying(run_store: RunStore, run_id: str) -> None:
    """The run is no longer retrying a company, however the job ended."""
    with run_store.lock(run_id):
        current = run_store.load_manifest(run_id)
        current.params = {k: v for k, v in current.params.items() if k != "retrying"}
        run_store.save_manifest(current)


def _restore_errors(run_store: RunStore, run_id: str, rows: list[dict] | None) -> None:
    """A retried company's errors, which the attempt cleared before it ran again: back, so it reads Failed, not Stopped.
    Rows of companies that ran again since (done, or failed anew) stay as they are."""
    if rows:
        skip = run_store.done_keys(run_id, include_errors=True) | {r.get("key") for r in run_store.read_errors(run_id)}
        for row in rows:
            if row.get("key") not in skip:
                run_store.append_error(run_id, row)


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
    does, for `company_ids` only when given); attempts 2 and 3 always resume. `review_after` starts the Argus run
    review once a start has succeeded."""
    try:
        settings = restore_settings(params.get("settings") or {})
        run_store = _run_store(settings)
    except Exception as exc:  # a patch this worker cannot read: nothing else would end the run
        _run_job_gave_up(params, f"Could not start the run: {exc}")
        raise
    run_id, company_ids = params["_run_id"], params.get("company_ids")
    retry = params["_attempt"] > 1 and params.get("mode") != "resume"  # the worker of the previous attempt was lost
    if retry and _is_over(run_store, run_id):
        return
    resume = params.get("mode") == "resume" or retry
    ended = True
    try:
        if resume:
            if company_ids:
                run_store.clear_errors(run_id, company_ids)  # a retried company no longer reads as failed meanwhile
            await resume_run(run_id, settings=settings, run_store=run_store, registry=_registry(settings), company_ids=company_ids,
                             use_current_settings=bool(params.get("use_current_settings")))
            # a run stopped again before the company started (its cost limit is still reached) leaves it neither done
            # nor failed: it reads Failed again, so Retry stays possible
            _restore_errors(run_store, run_id, params.get("restore_errors"))
        else:
            if run_store.load_manifest(run_id).params.get("batch_id") and not JobManager(run_store).start_if_pending(run_id):
                return  # a batch's sub-run that was cancelled before its turn: nothing to run
            await execute_stored_run(run_id, settings=settings, run_store=run_store, registry=_registry(settings))
        if params.get("review_after"):
            review_after_run(run_store, run_id, settings)
    except asyncio.CancelledError:
        ended = False  # a lost lease or a stopping worker: the job is retried, or given up (which cleans up)
        raise
    except Exception as exc:
        job_handlers.mark_run_failed(run_store, run_id, exc)
        _restore_errors(run_store, run_id, params.get("restore_errors"))  # failed before the company ran again
        raise
    finally:
        if company_ids and ended:
            _drop_retrying(run_store, run_id)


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
    _restore_errors(run_store, run_id, params.get("restore_errors"))
    JobManager(run_store).finish_run(run_id, error=error)
    run_store.append_event(run_id, {"type": "run_failed", "at": datetime.now(UTC).isoformat(),
                                    "traceback": error})
    if params.get("company_ids"):
        _drop_retrying(run_store, run_id)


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
    register_kind(JobKind("run", _run_job, max_attempts=RUN_ATTEMPTS, on_fail=_run_job_gave_up))
    # Run types that `resume_run` continues take the same job as `run` (stored execution, attempts 2 and 3 resume).
    for name in ("theme_run", "identity_run"):
        register_kind(JobKind(name, _run_job, max_attempts=RUN_ATTEMPTS, on_fail=_run_job_gave_up))
    # One attempt: a lost worker fails the run (and what hangs on it) and the user starts it again.
    for name, body in {
        "risk_theme_run": job_handlers.risk_theme_run, "taxonomy_research_run": job_handlers.taxonomy_research_run,
        "dossier_research": job_handlers.dossier_research, "rfp_detect": job_handlers.rfp, "rfp_draft": job_handlers.rfp,
        "authority_taxonomy": job_handlers.authority_taxonomy, "calibration_run": job_handlers.calibration_run,
        "emerging_themes_run": job_handlers.emerging_themes_run,
        "transition_refresh_run": job_handlers.transition_refresh_run,
    }.items():
        register_kind(JobKind(name, body, on_fail=_run_job_gave_up))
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
    register_kind(JobKind("desk_turn", job_handlers.desk_turn, timeout_s=DESK_TURN_TIMEOUT_S,
                          on_fail=lambda p, _e: desk_turn.fail_turn(p["turn_id"]), sweep=desk_turn.sweep))
    register_kind(JobKind("agent_turn", job_handlers.agent_turn, timeout_s=AGENT_TURN_TIMEOUT_S,
                          on_fail=job_handlers.agent_turn_gave_up, sweep=job_handlers.sweep_agent_turns))
    register_kind(JobKind("run_review", job_handlers.run_review, timeout_s=REVIEW_TIMEOUT_S,
                          on_fail=job_handlers.run_review_gave_up, sweep=job_handlers.sweep_run_reviews))
    register_kind(JobKind("schema_draft", job_handlers.schema_draft, timeout_s=SCHEMA_DRAFT_TIMEOUT_S,
                          on_fail=job_handlers.schema_draft_gave_up, sweep=job_handlers.sweep_schema_drafts))
    register_kind(JobKind("argus_run_review", job_handlers.argus_run_review, timeout_s=REVIEW_TIMEOUT_S,
                          on_fail=job_handlers.argus_run_review_gave_up, sweep=job_handlers.sweep_argus_run_reviews))
    register_kind(JobKind("profile_test", job_handlers.profile_test, timeout_s=PROFILE_TEST_TIMEOUT_S,
                          on_fail=job_handlers.profile_test_gave_up, sweep=job_handlers.sweep_profile_tests))
    register_kind(JobKind("project_calibration", job_handlers.project_calibration, timeout_s=PROJECT_CALIBRATION_TIMEOUT_S,
                          on_fail=job_handlers.project_calibration_gave_up, sweep=job_handlers.sweep_project_calibrations))
    register_kind(JobKind("vote_backtest", job_handlers.vote_backtest, max_attempts=2, timeout_s=VOTE_BACKTEST_TIMEOUT_S,
                          on_fail=job_handlers.vote_backtest_gave_up))
    register_kind(JobKind("vote_gap_fill", job_handlers.vote_gap_fill, timeout_s=VOTE_GAP_FILL_TIMEOUT_S,
                          on_fail=job_handlers.vote_gap_fill_gave_up))
    _registered = True
