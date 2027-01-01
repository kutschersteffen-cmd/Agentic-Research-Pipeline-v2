"""Real steps for the plan executor: each starts an existing run type through its own entry point.

Each step is a `Step`: `start` creates the run under the call's launch key (or finds the run that key already
created), `finish` executes it, or attaches to it, in the executor's worker thread, driving its async run with
`asyncio.run`. Results are what later steps read: {"id", "run_id", "companies": [{id, name, exposure, included}], "gate"}.
"""
from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

from arp.config import Settings
from arp.db.runs import RunStore
from arp.job_runtime.job_manager import LAUNCH_KEY
from arp.job_runtime.jobs import run_as_job
from arp.job_runtime.review_queue import latest_decisions
from arp.orchestration.plan_executor import Step, sync_step
from arp.schemas.common import CompanyRef

_RANK = {"none": 0, "minor": 1, "significant": 2, "pure_play": 3}


def _companies(run_store: RunStore, universe_run_id: str, ids: list[str] | None) -> list[CompanyRef]:
    refs = run_store.load_companies(universe_run_id)
    if refs is None:
        raise ValueError(f"no companies stored for run {universe_run_id}")
    if ids is None:
        return refs
    wanted = set(ids)
    return [r for r in refs if r.company_id in wanted]


def _has_pending_review(run_store: RunStore, run_id: str) -> bool:
    decided = latest_decisions(run_store, run_id)
    return any(r["item_key"] not in decided for r in run_store.read_review_queue(run_id))


def _result(run_id: str, run_store: RunStore, companies: list[dict] | None = None) -> dict[str, Any]:
    return {"id": run_id, "run_id": run_id, "companies": companies or [],
            "gate": _has_pending_review(run_store, run_id)}


def _launch(run_store: RunStore, launch_key: str | None, create: Callable[[], str]) -> str:
    """The run `launch_key` already created, else a new one whose manifest carries the key."""
    if launch_key is not None and (found := run_store.find_launch_key(launch_key)):
        return found
    token = LAUNCH_KEY.set(launch_key)
    try:
        return create()
    finally:
        LAUNCH_KEY.reset(token)


def _finished(run_store: RunStore, run_id: str) -> bool:
    manifest = run_store.load_manifest(run_id)
    return manifest is not None and manifest.status.value not in {"pending", "running"}


def _run_as_job(settings: Settings, run_store: RunStore, run_id: str) -> None:
    """Executes the run unless it already ended, as a `run` job run here: one worker per run, so a resume or a retry
    cannot start a second execution. A run left pending or running by a dead worker is executed again (the pipelines skip
    every company already stored); a run that already has an active job is waited for."""
    if not _finished(run_store, run_id):
        asyncio.run(run_as_job(run_store, run_id, settings))


def _background(settings: Settings, run_store: RunStore, create: Callable[..., str]) -> Step:
    """A run type with a create: `finish` runs the run's stored execution as a job."""
    def start(launch_key: str | None, **params: Any) -> str:
        return _launch(run_store, launch_key, lambda: create(**params))

    def finish(run_id: str, **params: Any) -> dict[str, Any]:
        _run_as_job(settings, run_store, run_id)
        return _result(run_id, run_store)

    return Step(start, finish)


def _load_universe(settings: Settings, taxonomy_id: str, source: str):
    from arp.db.fields import SchemaRegistry
    from arp.research.taxonomy_schema import released_run_schema
    from arp.storage.taxonomy_store import TaxonomyStore
    from arp.universe import load_company_universe, not_saved_message, saved_universes, universe_source_path

    # shortcut: `source` is a saved universe's file name or a path inside the universes folder; portfolio ids
    # come with the Plans page (plan task 9).
    taxonomy, schema = released_run_schema(
        TaxonomyStore(settings.postgres_dsn),
        SchemaRegistry(settings.postgres_dsn),
                                           taxonomy_id, None)
    path = universe_source_path(settings.runs_dir, source)
    if path is None:  # never read a file outside the universes folder
        raise ValueError(not_saved_message(source, saved_universes(settings.runs_dir)))
    companies = load_company_universe(path)
    return taxonomy, schema, path, companies


def _universe_step(settings: Settings, run_store: RunStore) -> Step:
    def universe_start(launch_key: str | None, *, taxonomy_id: str, source: str) -> str:
        from arp.research.pipeline import create_theme_run

        taxonomy, schema, path, companies = _load_universe(settings, taxonomy_id, source)
        return _launch(run_store, launch_key, lambda: create_theme_run(
            taxonomy.theme, companies, settings, run_store, universe_path=str(path), taxonomy_id=taxonomy.taxonomy_id,
            taxonomy_version=taxonomy.version, extraction_schema=schema))

    def universe_finish(run_id: str, *, taxonomy_id: str, source: str) -> dict[str, Any]:
        from arp.research.pipeline import load_theme_run_matches

        _taxonomy, _schema, _path, companies = _load_universe(settings, taxonomy_id, source)
        _run_as_job(settings, run_store, run_id)
        best: dict[str, dict] = {c.company_id: {"id": c.company_id, "name": c.name, "exposure": "none",
                                                "included": False} for c in companies}
        for m in load_theme_run_matches(run_store, run_id) or []:
            row = best.setdefault(m.company_id, {"id": m.company_id, "name": m.name, "exposure": "none",
                                                 "included": False})
            if _RANK[m.exposure_estimate.value] > _RANK[row["exposure"]]:
                row["exposure"] = m.exposure_estimate.value
            row["included"] = row["included"] or m.verdict.value == "include"
        return _result(run_id, run_store, list(best.values()))

    return Step(universe_start, universe_finish)


def _discovery_step(settings: Settings, run_store: RunStore) -> Step:
    def discovery_create(*, universe_run_id: str, doc_types: list[str] | None = None,
                         companies: list[str] | None = None) -> str:
        from arp.discovery.pipeline import create_discovery_run

        return create_discovery_run(_companies(run_store, universe_run_id, companies), doc_types, "research_plan",
                                    run_store)

    return _background(settings, run_store, discovery_create)


def _extraction_step(settings: Settings, run_store: RunStore) -> Step:
    def extraction_create(*, universe_run_id: str, schema_id: str, companies: list[str] | None = None) -> str:
        from arp.db.fields import SchemaRegistry
        from arp.extraction.pipeline import create_extraction_run

        schema = SchemaRegistry(settings.postgres_dsn).get(schema_id)
        refs = _companies(run_store, universe_run_id, companies)
        return create_extraction_run(schema, refs, settings, run_store)  # refuses an unreleased schema

    return _background(settings, run_store, extraction_create)


def _xbrl_step(settings: Settings, run_store: RunStore) -> Step:
    def xbrl_create(*, universe_run_id: str, companies: list[str] | None = None, market: str = "auto") -> str:
        from arp.xbrl_pipeline.fetch import create_xbrl_run

        return create_xbrl_run(_companies(run_store, universe_run_id, companies), None, False, run_store, market=market)

    return _background(settings, run_store, xbrl_create)


def _identity_step(settings: Settings, run_store: RunStore) -> Step:
    def identity_create(*, universe_run_id: str, companies: list[str] | None = None) -> str:
        from arp.discovery.identity_pipeline import create_identity_run

        return create_identity_run(_companies(run_store, universe_run_id, companies), run_store)

    return _background(settings, run_store, identity_create)


_BROKEN_OFF = {"failed", "cancelled"}


def _launched_before(run_store: RunStore, launch_key: str) -> str | None:
    """The run this attempt of a step already started, or an earlier attempt's, unless that one failed or was cancelled."""
    step, _, attempt = launch_key.rpartition(":a")
    for n in range(int(attempt), 0, -1):
        run_id = run_store.find_launch_key(f"{step}:a{n}")
        if run_id and (n == int(attempt) or run_store.load_manifest(run_id).status.value not in _BROKEN_OFF):
            return run_id
    return None


def _read_reports_step(settings: Settings, run_store: RunStore) -> Step:
    from arp.argus.scheduled_start import start_saved_request
    from arp.domains.argus.public import NothingToRun, RunStart, start_run

    def start(launch_key: str | None, *, project_id: str, scope: str = "new") -> str | None:
        if launch_key is not None and (found := _launched_before(run_store, launch_key)):
            return found
        by = (":".join(launch_key.split(":")[:2]) if launch_key else "plan", "Research plan")
        try:
            return _launch(run_store, launch_key, lambda: start_run(
                project_id, RunStart(scope=scope), settings, run_store, lambda req: start_saved_request(req, by, settings, run_store)).run_id)
        except NothingToRun:
            return None

    def finish(run_id: str | None, **_params: Any) -> dict[str, Any]:
        if run_id is None:
            return {"id": None, "run_id": None, "companies": [], "gate": False}
        try:
            _run_as_job(settings, run_store, run_id)
        except RuntimeError:  # the job failed; the run says below how it ended
            if not _finished(run_store, run_id):
                raise
        status = run_store.load_manifest(run_id).status.value
        if status in _BROKEN_OFF:
            raise RuntimeError(f"The run ended {status}.")
        return _result(run_id, run_store)

    return Step(start, finish)


def _list_gaps_step(settings: Settings, run_store: RunStore) -> Step:
    def gaps(*, project_id: str, year: int | None = None) -> dict[str, Any]:
        from arp.argus.flows import FlowStore
        from arp.domains.argus.public import list_gaps

        found = list_gaps(project_id, year, run_store, FlowStore(run_store.dsn, settings.runs_dir / "_flows"))
        return {"id": None, "run_id": None, "companies": [], **found.model_dump(mode="json")}

    return sync_step(gaps)


def _report_step(settings: Settings) -> Step:
    from arp.llm.factory import build_llm_client

    def report_start(launch_key: str | None, *, source_ids: list[str], template_id: str | None = None,
                     title: str = "Research plan report", goal: str = "", qualitative_notes: str = "",
                     profile: str = "committee", purpose: str = "recommendation", detail: str = "balanced",
                     theme: str = "light") -> str:
        # shortcut: a report manifest has no params to carry the launch key, so a crash inside create_and_plan leaves
        # an unused report and the resumed step plans another.
        from arp.reporting.service import ReportingService
        from arp.schemas.reporting import (
            DeckSettings,
            LayoutInstructions,
            OutputFormat,
            PresentationOrigin,
            ReportRequest,
            RunRef,
        )
        from arp.storage.factories import get_reporting_store

        request = ReportRequest(title=title, goal=goal, qualitative_notes=qualitative_notes, template_id=template_id,
                                run_refs=[RunRef(kind="run", ref_id=i) for i in source_ids],
                                layout=LayoutInstructions(output_format=OutputFormat.HOUSE_DECK, theme=theme),
                                deck=DeckSettings(profile=profile, purpose=purpose, detail=detail))
        # The launch key is plan:<plan_id>:v<version>:<seq>:a<attempt>; a direct call has none.
        plan_id = launch_key.split(":")[1] if launch_key else None
        origin = PresentationOrigin(source_kind="plan", source_id=plan_id,
                                    created_by=f"plan:{plan_id}" if plan_id else "system")
        manifest = asyncio.run(ReportingService(get_reporting_store()).create_and_plan(
            request, build_llm_client(settings), presentation=origin))
        return manifest.report_id

    def report_finish(report_id: str, **_params: Any) -> dict[str, Any]:
        from arp.reporting.service import ReportingService
        from arp.schemas.reporting import ReportStatus
        from arp.storage.factories import get_reporting_store

        manifest = get_reporting_store().load_manifest(report_id)
        # A house deck stops at its storyline for a person to approve (its own gate); others render now.
        if manifest.status not in {ReportStatus.STORYLINE_READY, ReportStatus.COMPLETED}:
            manifest = asyncio.run(ReportingService(get_reporting_store()).render_from_plan(report_id))
        return {"id": manifest.report_id, "run_id": None, "result_ref": f"report:{manifest.report_id}",
                "companies": [], "gate": manifest.status == ReportStatus.STORYLINE_READY}

    return Step(report_start, report_finish)


def build_steps(settings: Settings, run_store: RunStore) -> dict[str, Step]:
    return {
        "universe_build": _universe_step(settings, run_store),
        "document_discovery": _discovery_step(settings, run_store),
        "extraction": _extraction_step(settings, run_store),
        "xbrl_facts": _xbrl_step(settings, run_store),
        "report_render": _report_step(settings),
        "identity_resolution": _identity_step(settings, run_store),
        "read_reports": _read_reports_step(settings, run_store),
        "list_gaps": _list_gaps_step(settings, run_store),
    }


def build_reviewed(run_store: RunStore):
    """A gated run is reviewed once it has no pending review item left; a gated report once its storyline is
    approved."""
    def reviewed(call: dict[str, Any]) -> bool:
        ref = call.get("result_ref") or ""
        if ref.startswith("report:"):
            from arp.schemas.reporting import ReportStatus
            from arp.storage.factories import get_reporting_store

            report_id = ref.removeprefix("report:")
            manifest = get_reporting_store().load_manifest(report_id)
            if manifest is None:  # raised, the plan fails and says why; it would wait for ever otherwise
                raise RuntimeError(f"report {report_id} was deleted")
            if manifest.status == ReportStatus.FAILED:
                raise RuntimeError(f"report {report_id} failed: {manifest.error or 'no reason given'}")
            return manifest.status == ReportStatus.COMPLETED  # storyline approved and the deck built
        return not call.get("run_id") or not _has_pending_review(run_store, call["run_id"])
    return reviewed
