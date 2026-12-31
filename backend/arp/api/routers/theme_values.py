"""The values of a theme's schema (spec theme-lab-values): reading them for the companies of the list, and what was read. Auth is that of the Theme Builder."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import Field

from arp.api.auth import Principal, require_role
from arp.api.routers.theme_builder import ContinueIn, ThemeBench, _Body, theme_bench
from arp.domains.rd_lab.governance import GovernanceError
from arp.domains.rd_lab.theme_builder import (
    extraction_profile,
    ratings,
    values,
    values_check,
    values_decisions,
    values_review,
    values_view,
)
from arp.domains.rd_lab.theme_builder.classification import ClassificationView, Limits, LimitsIn, LimitStore
from arp.domains.rd_lab.theme_builder.companies import run_state
from arp.domains.rd_lab.theme_builder.schema_draft import NOT_APPROVED
from arp.job_runtime.job_manager import JobManager
from arp.job_runtime.jobs import RunBusy, cancel_queued, enqueue_new_run
from arp.orchestration.resume import restart_run
from arp.schemas.common import CompanyRef, now_iso
from arp.schemas.datapoints import DataPointSchema

router = APIRouter(prefix="/api/theme-builder", tags=["theme-builder"])
BASE = "/themes/{taxonomy_id}/{version}/values"
NO_VALUE = "There is no value to decide."


class ValuesRunIn(_Body):
    cost_limit_usd: float | None = Field(default=None, gt=0, description="The run stops when the companies it has finished cost this much. Empty: no limit, and with `again` that of the profile.")
    again: bool | None = Field(default=None, description="Reads all values of the companies again, also those that are not missing.")


class ValueDecisionIn(_Body):
    decision: Literal["approve", "correct", "reject"] | None = Field(description="Null takes the decision back.")
    value: str | float | bool | None = Field(default=None, description="The corrected value; only with `correct`.")
    note: str | None = Field(default=None, max_length=2000)


def _reading(t: ThemeBench) -> values.ThemeValues:
    return t.b.values_reading(t.taxonomy)


def _newest(t: ThemeBench):
    return next(iter(values.values_runs(t.b.runs, t.taxonomy.taxonomy_id, t.taxonomy.version)), None)


def _list_is_free(t: ThemeBench) -> None:
    """The ratings do not wait for approval and are not approved: the values still change."""
    state = ratings.workspace_of(t.b.workspaces, t.taxonomy).lifecycle_state
    if state == "in_review":
        raise HTTPException(409, "The ratings wait for approval. Finish that before you start a new run.")
    if state == "ratified":
        raise HTTPException(409, "The ratings are approved. A new run opens them again.")


def _start(t: ThemeBench, reading: values.ThemeValues, schema: DataPointSchema, cost_limit_usd: float | None, again: bool = False) -> None:
    if values.going(t.b.runs, t.taxonomy.taxonomy_id, t.taxonomy.version) or t.b.runs_of(t.taxonomy)[0].status in values.ACTIVE:
        raise HTTPException(409, values.RUN_GOING)
    _list_is_free(t)
    plan = reading.plan(schema, values.Stored.of(t.b.runs, values.values_runs(t.b.runs, t.taxonomy.taxonomy_id)), everything=again)
    if not plan.wanted:
        raise HTTPException(409, values.NOTHING_MISSING)
    try:
        reading.start(plan, schema, theme_run=None, cost_limit_usd=cost_limit_usd, cut_off=reading.open_cut_off(),
                      started_by=(t.b.user.user_id, t.b.user.name), everything=again)
    except RunBusy as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get(BASE, response_model=values_view.ThemeValuesView)
def get_values(t: ThemeBench = Depends(theme_bench)) -> values_view.ThemeValuesView:
    """The values of the newest released schema that were read for the companies of the theme, and how far the reading is."""
    return t.b.shown_values(t.taxonomy)


@router.get(BASE + ".csv", response_class=Response)
def get_values_csv(t: ThemeBench = Depends(theme_bench)) -> Response:
    """The values as a file: one line for each row, also the ones not stated."""
    return Response(
        values_review.values_csv(t.b.shown_values(t.taxonomy)), media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{t.taxonomy.taxonomy_id}-v{t.taxonomy.version}-values.csv"'})


@router.put(BASE + "/{company_id}/{field_id}", response_model=values_view.ThemeValueRow)
def decide_value(company_id: str, field_id: str, body: ValueDecisionIn, t: ThemeBench = Depends(theme_bench)) -> values_view.ThemeValueRow:
    """Approves, corrects or rejects one value, or takes the decision back. It counts for the row as read: a value read again is open again."""
    guard = lambda: ratings.ensure_draft(ratings.workspace_of(t.b.workspaces, t.taxonomy))  # noqa: E731
    guard()
    reading = _reading(t)
    schema = reading.schema()
    definition = next((f for f in schema.fields if f.field_id == field_id), None) if schema else None
    every = values.Stored.of(t.b.runs, values.values_runs(t.b.runs, t.taxonomy.taxonomy_id))
    read = every.rows.get((company_id, field_id))
    rating = next((r for r in reading.candidates() if r.company_id == company_id), None)
    if schema is None or definition is None or read is None or rating is None:
        raise HTTPException(404, "There is no such value.")
    stored = values_check.shown(schema, {company_id: CompanyRef(company_id=company_id, name=rating.name)}, every)[(company_id, field_id)]
    judged = values_view.status_of(stored, reading.settings.confidence_review_threshold, values_view.rule_names(schema))
    edit = _edit(body, definition, stored, judged[0], t.b.user.name)
    doc = values_decisions.ValueStore(t.b.dsn).change(t.taxonomy.taxonomy_id, lambda doc: edit(doc, values_decisions.pair(company_id, field_id)), guard)
    return values_view.row_of(rating, stored, judged, doc)


def _edit(body: ValueDecisionIn, definition, stored: values.StoredValue, read: str, user: str):
    """What the decision does to the document of the theme. 422 for a value that cannot be decided in this way, or does not fit the field."""
    if body.decision is None:
        return lambda doc, key: doc.decisions.pop(key, None)
    if read == "error" or (read == "not_stated" and body.decision != "correct"):
        raise GovernanceError(NO_VALUE, 422)
    answer = {"approve": "approved", "correct": "corrected", "reject": "rejected"}[body.decision]
    corrected = None
    if body.decision == "correct":
        if body.value is None:
            raise GovernanceError("A corrected value needs a value.", 422)
        corrected = values_decisions.typed(definition, body.value)
    made = values_decisions.StoredDecision(state=answer, value=corrected, by=user, at=now_iso(), note=body.note or None, read_at=stored.read_at)  # type: ignore[arg-type]
    return lambda doc, key: doc.decisions.__setitem__(key, made)


@router.get("/themes/{taxonomy_id}/{version}/classification", response_model=ClassificationView)
def get_classification(t: ThemeBench = Depends(theme_bench)) -> ClassificationView:
    """What kind of company each one of the list is, from the values that count, with the rule that decided it."""
    return t.b.shown_classification(t.taxonomy)


@router.put("/themes/{taxonomy_id}/{version}/classification/limits", response_model=ClassificationView)
def set_limits(body: LimitsIn, t: ThemeBench = Depends(theme_bench)) -> ClassificationView:
    """The two limits of the rules, for this version of the theme; every user sees them."""
    ratings.ensure_draft(ratings.workspace_of(t.b.workspaces, t.taxonomy))
    LimitStore(t.b.dsn).put(t.taxonomy.taxonomy_id, t.taxonomy.version, Limits(**body.model_dump()))
    return get_classification(t)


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
        limit = reading.chosen().used.cost_limit_usd if body.again and body.cost_limit_usd is None else body.cost_limit_usd
        _start(t, reading, schema, limit, bool(body.again))
    return t.b.shown_values(t.taxonomy)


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
    return t.b.shown_values(t.taxonomy)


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
    return t.b.shown_values(t.taxonomy)


PROFILE = "/themes/{taxonomy_id}/{version}/extraction-profile"


@router.get(PROFILE, response_model=extraction_profile.ExtractionProfileView)
def get_extraction_profile(t: ThemeBench = Depends(theme_bench)) -> extraction_profile.ExtractionProfileView:
    """How the values of the schema are read: the profile of the theme, what differs from it, and what counts now."""
    return extraction_profile.view(t.b.settings, t.taxonomy.taxonomy_id, _newest(t))


@router.put(PROFILE, response_model=extraction_profile.ExtractionProfileView)
def put_extraction_profile(
    body: extraction_profile.ProfileChoiceIn, t: ThemeBench = Depends(theme_bench), _: Principal = Depends(require_role("analyst")),
) -> extraction_profile.ExtractionProfileView:
    """Chooses the profile of the theme and what differs from it. A reading that runs keeps its settings; the next one counts this."""
    try:
        extraction_profile.save(t.b.dsn, t.taxonomy.taxonomy_id, body)
    except extraction_profile.NoProfile as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return extraction_profile.view(t.b.settings, t.taxonomy.taxonomy_id, _newest(t))
