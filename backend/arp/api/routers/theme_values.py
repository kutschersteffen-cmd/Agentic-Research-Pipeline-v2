"""The values of a theme's schema (spec theme-lab-values): reading them for the companies of the list, and what was read. Auth is that of the Theme Builder."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field

from arp.api.routers.theme_builder import ContinueIn, ThemeBench, _Body, _mode_models, theme_bench
from arp.domains.rd_lab.theme_builder import ratings, values, values_view
from arp.domains.rd_lab.theme_builder.companies import run_state
from arp.domains.rd_lab.theme_builder.schema_draft import NOT_APPROVED
from arp.job_runtime.job_manager import JobManager
from arp.job_runtime.jobs import RunBusy, cancel_queued, enqueue_new_run
from arp.orchestration.resume import restart_run
from arp.schemas.datapoints import DataPointSchema

router = APIRouter(prefix="/api/theme-builder", tags=["theme-builder"])
BASE = "/themes/{taxonomy_id}/{version}/values"


class ValuesRunIn(_Body):
    cost_limit_usd: float | None = Field(default=None, gt=0, description="The run stops when the companies it has finished cost this much. Empty: no limit.")


def _reading(t: ThemeBench) -> values.ThemeValues:
    return values.ThemeValues(t.b.settings, t.b.runs, t.taxonomy)


def _switch(t: ThemeBench) -> bool:
    runs = t.b.runs_of(t.taxonomy)
    return t.b.builder.get(t.taxonomy.taxonomy_id, t.taxonomy.version).scope.schema_values or bool(runs and runs[0].params.get("schema_values"))


def _newest(t: ThemeBench):
    return next(iter(values.values_runs(t.b.runs, t.taxonomy.taxonomy_id, t.taxonomy.version)), None)


def _list_is_free(t: ThemeBench) -> None:
    """The ratings do not wait for approval and are not approved: the values still change."""
    state = ratings.workspace_of(t.b.workspaces, t.taxonomy).lifecycle_state
    if state == "in_review":
        raise HTTPException(409, "The ratings wait for approval. Finish that before you start a new run.")
    if state == "ratified":
        raise HTTPException(409, "The ratings are approved. A new run opens them again.")


def _start(t: ThemeBench, reading: values.ThemeValues, schema: DataPointSchema, cost_limit_usd: float | None) -> None:
    if values.going(t.b.runs, t.taxonomy.taxonomy_id, t.taxonomy.version) or t.b.runs_of(t.taxonomy)[0].status in values.ACTIVE:
        raise HTTPException(409, values.RUN_GOING)
    _list_is_free(t)
    plan = reading.plan(schema, values.Stored.of(t.b.runs, values.values_runs(t.b.runs, t.taxonomy.taxonomy_id)))
    if not plan.wanted:
        raise HTTPException(409, values.NOTHING_MISSING)
    scope = t.b.builder.get(t.taxonomy.taxonomy_id, t.taxonomy.version).scope
    models = _mode_models(t.b.settings)[scope.models]
    try:
        reading.start(plan, schema, theme_run=None, cost_limit_usd=cost_limit_usd, cut_off=reading.open_cut_off(), models=scope.models,
                      reads=models.reads, checks=models.checks, started_by=(t.b.user.user_id, t.b.user.name))
    except RunBusy as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get(BASE, response_model=values_view.ThemeValuesView)
def get_values(t: ThemeBench = Depends(theme_bench)) -> values_view.ThemeValuesView:
    """The values of the newest released schema that were read for the companies of the theme, and how far the reading is."""
    return values_view.values_view(_reading(t), _switch(t))


@router.post(BASE + "/run", status_code=201, response_model=values_view.ThemeValuesView)
def start_values(body: ValuesRunIn, t: ThemeBench = Depends(theme_bench)) -> values_view.ThemeValuesView:
    """Reads the values that are missing: those of a new schema version, a new report, or a company that came in. Nothing is read twice."""
    t.approved()
    reading = _reading(t)
    if (schema := reading.schema()) is None:
        raise HTTPException(409, NOT_APPROVED)
    newest_theme = next(iter(t.b.runs_of(t.taxonomy)), None)
    if newest_theme is None:
        raise HTTPException(409, values.NOTHING_MISSING)
    with t.b.runs.lock(newest_theme.run_id):  # two starts at once: the second one waits, and then sees the first
        _start(t, reading, schema, body.cost_limit_usd)
    return values_view.values_view(reading, True)


@router.post(BASE + "/stop", response_model=values_view.ThemeValuesView)
def stop_values(t: ThemeBench = Depends(theme_bench)) -> values_view.ThemeValuesView:
    """Stops the run of values: no company starts, the ones being read finish. A resume reads the others."""
    newest = _newest(t)
    if newest is None or newest.status not in values.ACTIVE:
        raise HTTPException(409, values.NOT_RUNNING)
    jobs = JobManager(t.b.runs)
    jobs.request_cancel(newest.run_id)
    if cancel_queued(t.b.runs.dsn, newest.run_id):  # no worker took the job yet: nothing will see the request, so the run ends now
        jobs.finish_run(newest.run_id)
    return values_view.values_view(_reading(t), _switch(t))


@router.post(BASE + "/continue", response_model=values_view.ThemeValuesView)
def continue_values(body: ContinueIn | None = None, t: ThemeBench = Depends(theme_bench)) -> values_view.ThemeValuesView:
    """Goes on with the newest run of values, if it was stopped or failed: it reads the companies that are left."""
    body = body or ContinueIn()
    newest = _newest(t)
    if newest is None or run_state(newest) not in ("stopped", "failed"):
        raise HTTPException(409, values.NOT_STOPPED)
    _list_is_free(t)
    limit = body.cost_limit_usd if "cost_limit_usd" in body.model_fields_set else newest.params.get("cost_limit_usd")
    if limit is not None and limit <= newest.estimated_cost_usd:
        raise HTTPException(422, f"The run has already cost {newest.estimated_cost_usd:.2f} USD. Set a higher limit.")
    JobManager(t.b.runs).continue_run(newest.run_id, limit)
    restart_run(t.b.runs, newest.run_id)
    try:
        enqueue_new_run(t.b.runs, newest.run_id, t.b.settings, mode="resume")
    except RunBusy as exc:
        raise HTTPException(409, str(exc)) from exc
    return values_view.values_view(_reading(t), True)
