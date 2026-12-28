from __future__ import annotations

import csv
import io
import json
from contextlib import nullcontext
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel

from arp.agent.answer_export import today
from arp.agent.answer_files import MEDIA, render_answer
from arp.api.auth import require_role
from arp.api.deps import get_run_store, settings_dep
from arp.config import Settings
from arp.core.csv_safe import csv_row
from arp.db import trace_store
from arp.db.company_view import known_companies
from arp.db.runs import RunStore
from arp.db.session import transaction
from arp.domains.argus.projects.runs import only_run
from arp.extraction.run_outputs import CSV_HEADER, csv_rows, extraction_xlsx, read_documents
from arp.job_runtime.job_manager import JobManager
from arp.job_runtime.jobs import RunBusy, cancel_queued, enqueue_run
from arp.orchestration.resume import NotResumable, check_resumable
from arp.research.pipeline import load_theme_run_matches, rank_theme_matches
from arp.research.results_diff import diff_theme_results
from arp.schemas.common import JobStatus, RunManifest
from arp.schemas.thematic import CompanyMatch
from arp.schemas.transition_barrier import BarrierRefreshFinding

router = APIRouter(prefix="/api/runs", tags=["runs"])

_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

_THEME_CSV_HEADER = [
    "company_id", "ticker", "name", "activity_id", "activity_name", "verdict", "exposure_estimate", "confidence",
    "company_role", "revenue_pct", "revenue_source", "indirect_upstream", "indirect_downstream",
    "rd_intensity_pct", "news_mentions_score", "arbitration_composite_score", "arbitration_disagree",
    "arbitration_mid_band", "flagged_for_review", "rationale", "citation_count", "citations_json",
]


def _theme_csv_row(m: CompanyMatch) -> list:
    revenue = m.revenue_exposure.revenue if m.revenue_exposure else None
    indirect = m.indirect_exposure
    rd = m.rd_exposure
    arb = m.arbitration
    return [
        m.company_id, m.ticker, m.name, m.activity_id, m.activity_name, m.verdict.value, m.exposure_estimate.value,
        m.confidence,
        m.company_role.value if m.company_role else None,
        revenue.value_pct if revenue else None,
        revenue.source if revenue else None,
        indirect.upstream_exposure if indirect else None,
        indirect.downstream_exposure if indirect else None,
        rd.rd_intensity.value_pct if rd else None,
        rd.news_mentions.value_pct if rd else None,
        arb.composite_score if arb else None,
        arb.methods_disagree if arb else None,
        arb.mid_band if arb else None,
        m.flagged_for_review,
        m.adjudicator_rationale,
        len(m.citations),
        json.dumps([c.model_dump(mode="json") for c in m.citations]) if m.citations else "",
    ]


def _load_ranked_theme_matches(run_id: str, run_store: RunStore) -> list[CompanyMatch]:
    matches = load_theme_run_matches(run_store, run_id)
    if matches is None:
        raise HTTPException(404, "Run not found or not a theme run.")
    return rank_theme_matches(matches)


@router.get("")
def list_runs(run_type: str | None = None, run_store: RunStore = Depends(get_run_store)) -> dict:
    return {"runs": [m.model_dump(mode="json") for m in run_store.list_runs(run_type)]}


@router.get("/known-companies")
def get_known_companies(run_type: str) -> dict:
    """Powers the Data Library's "By company" picker -- only meaningful for
    run types whose result rows are keyed by company_id (extraction,
    financials); registered here (not on those routers) so it's not
    duplicated per run type, and here because /api/runs is already the
    cross-run-type home (list_runs, export, etc)."""
    with transaction() as s:
        return {"companies": known_companies(s, run_type)}


@router.get("/{run_id}")
def get_run(run_id: str, run_store: RunStore = Depends(get_run_store)) -> dict:
    manifest = run_store.load_manifest(run_id)
    if manifest is None:
        raise HTTPException(404, "Run not found")
    return {**manifest.model_dump(mode="json"), "documents": read_documents(run_store, run_id)}


@router.post("/{run_id}/cancel")
def cancel_run(run_id: str, run_store: RunStore = Depends(get_run_store)) -> dict:
    """Stops the run: no further item starts, and an extraction or theme run
    drops the companies it is reading within a few seconds. Finished ones
    keep their results; a resume reads the others."""
    manifest = run_store.load_manifest(run_id)
    if manifest is None:
        raise HTTPException(404, "Run not found")
    if manifest.status not in ("running", "pending"):
        raise HTTPException(400, f"Run {run_id} is already {manifest.status.value} -- nothing to cancel.")
    jobs = JobManager(run_store)
    updated = jobs.request_cancel(run_id)
    if cancel_queued(run_store.dsn, run_id):  # no worker took the job yet: nothing will see the request, so the run ends now
        updated = jobs.finish_run(run_id)
    return updated.model_dump(mode="json")


@router.post("/{run_id}/resume", dependencies=[Depends(require_role("analyst"))])
def resume_run_endpoint(
    run_id: str,
    use_current_settings: bool = False,
    settings: Settings = Depends(settings_dep),
    run_store: RunStore = Depends(get_run_store),
) -> dict:
    """Continues a killed, failed or cancelled run of any batch run type in
    the background (see arp.orchestration.jobs.resume_run)."""
    # An extraction run that did not store the settings it started with is refused unless `use_current_settings`.
    manifest = run_store.load_manifest(run_id)
    if manifest is None:
        raise HTTPException(404, "Run not found")
    try:
        check_resumable(run_store, run_id, use_current_settings=use_current_settings)
    except NotResumable as exc:
        raise HTTPException(400, str(exc)) from exc
    params = manifest.params
    of_project = params.get("project_id") and not params.get("workbench_id")
    alone = only_run(params["project_id"], params.get("project_addon") or None, run_store, resumed=run_id) if of_project else nullcontext()
    try:
        with alone:
            enqueue_run(run_store, run_id, settings, mode="resume", use_current_settings=use_current_settings)
    except RunBusy as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"run_id": run_id, "status": "resumed"}


@router.get("/{run_id}/errors")
def get_run_errors(run_id: str, run_store: RunStore = Depends(get_run_store)) -> dict:
    return {"errors": [{k: v for k, v in row.items() if k != "traceback"} for row in run_store.read_errors(run_id)]}


class CompanyError(BaseModel):
    key: str
    error: str
    traceback: str | None


class RunFailure(BaseModel):
    run_id: str
    status: JobStatus
    error: str | None
    traceback: str | None
    company_errors: list[CompanyError]
    attempt_no: int | None  # the run's newest attempt
    last_checkpoint_at: datetime | None  # when a field of any attempt was last stored; a resume continues from there


@router.get("/{run_id}/failure", response_model=RunFailure, dependencies=[Depends(require_role("analyst"))])
def get_run_failure(run_id: str, run_store: RunStore = Depends(get_run_store)) -> RunFailure:
    manifest = run_store.load_manifest(run_id)
    if manifest is None:
        raise HTTPException(404, "Run not found")
    # Review rows are not failures; a dict keeps the first-seen position of a key and the last row's value.
    latest = {}
    succeeded = run_store.done_keys(run_id)  # a company that failed once and then succeeded (a resume) is no failure
    for row in run_store.read_errors(run_id):
        # Derived rows (invalid_value, unregistered_citation, identity_conflict) carry no key.
        if "key" in row and not row.get("review") and row["key"] not in succeeded:
            latest[row["key"]] = row
    traceback = None
    for event in run_store.read_events(run_id):
        if event.get("type") == "run_failed":
            traceback = event.get("traceback")
    with transaction() as s:
        attempt_no, last_checkpoint_at = trace_store.attempt_and_checkpoint(s, run_id)
    return RunFailure(
        run_id=run_id,
        status=manifest.status,
        error=manifest.error,
        traceback=traceback,
        attempt_no=attempt_no,
        last_checkpoint_at=last_checkpoint_at,
        company_errors=[
            CompanyError(key=r["key"], error=r["error"], traceback=r.get("traceback")) for r in latest.values()
        ],
    )


@router.get("/{run_id}/results")
def get_theme_run_results(run_id: str, run_store: RunStore = Depends(get_run_store)) -> dict:
    """The ranked-list output (Step 5): every CompanyMatch for a theme run,
    sorted by arbitration.composite_score descending. 404s for a run_id
    that doesn't exist or isn't a theme run -- other run types don't
    produce CompanyMatch rows to rank."""
    matches = _load_ranked_theme_matches(run_id, run_store)
    return {"run_id": run_id, "matches": [m.model_dump(mode="json") for m in matches]}


@router.get("/{run_id_a}/diff/{run_id_b}")
def diff_theme_runs(run_id_a: str, run_id_b: str, run_store: RunStore = Depends(get_run_store)) -> dict:
    """Deterministic diff between two theme runs' results (added/dropped/
    verdict-changed/confidence-changed company x activity pairs), keyed by
    '{company_id}:{activity_id}' -- see arp/research/results_diff.py. Not
    limited to two runs of literally the same theme_id; any two theme runs'
    results can be compared, same as the runs are otherwise unrelated in
    this file-based storage model."""
    matches_a = load_theme_run_matches(run_store, run_id_a)
    if matches_a is None:
        raise HTTPException(404, f"Run not found or not a theme run: {run_id_a}")
    matches_b = load_theme_run_matches(run_store, run_id_b)
    if matches_b is None:
        raise HTTPException(404, f"Run not found or not a theme run: {run_id_b}")
    diff = diff_theme_results(run_id_a, run_id_b, matches_a, matches_b)
    return diff.model_dump(mode="json")


@router.get("/{run_id}/export.csv")
def export_run_csv(run_id: str, run_store: RunStore = Depends(get_run_store)) -> StreamingResponse:
    manifest = run_store.load_manifest(run_id)
    if manifest is None:
        raise HTTPException(404, "Run not found")
    header, rows = _run_table(manifest, run_store)
    buf = io.StringIO()
    csv.writer(buf).writerows([header, *map(csv_row, rows)])
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv", headers={"Content-Disposition": f"attachment; filename={run_id}.csv"})


def _run_table(manifest: RunManifest, run_store: RunStore) -> tuple[list[str], list[list]]:
    """The columns and rows of a run's results, each value with its own type."""
    run_id = manifest.run_id
    if manifest.run_type == "theme":
        return _THEME_CSV_HEADER, [_theme_csv_row(m) for m in rank_theme_matches(load_theme_run_matches(run_store, run_id) or [])]
    if manifest.run_type == "extraction":
        return CSV_HEADER, csv_rows(run_store, run_id)
    rows = run_store.read_results(run_id)
    if manifest.run_type == "transition_plan":
        return (
            ["company_id", "ticker", "name", "indicator_number", "identifier", "category", "walk_or_talk",
             "question", "verdict", "answer", "grounded", "needs_review", "disclosed_count", "overall_confidence"],
            [[record["company_id"], record.get("ticker"), record["name"], ind["number"], ind["identifier"],
              ind["category"], ind["walk_or_talk"], ind["question"], ind["verdict"], ind["answer"],
              ind["grounded"], ind["needs_review"], record["disclosed_count"], record["overall_confidence"]]
             for record in rows for ind in record.get("indicators", [])],
        )
    if manifest.run_type == "transition_barrier_refresh":
        # A proposed_rating is advisory only -- it is queued for review, never applied.
        return (
            ["code", "region", "source_key", "outcome", "current_rating", "proposed_rating",
             "needs_review", "detail", "source_quote", "checked_at"],
            [[record["code"], record["region"], record["source_key"], record["outcome"],
              record["current_rating"], record.get("proposed_rating"),
              BarrierRefreshFinding.model_validate(record).needs_review,
              record.get("detail"), record.get("source_quote"), record.get("checked_at")] for record in rows],
        )
    return (  # discovery
        ["company_id", "name", "homepage_used", "doc_type", "url", "local_path"],
        [[row["company_id"], row["name"], row.get("homepage_used"), d["doc_type"], d["url"], d.get("local_path")]
         for row in rows for d in row.get("documents_found", [])],
    )


# What a page has room for, by run type: the columns of the CSV that a reader needs first. Excel has every column.
_ON_PAGE: dict[str, tuple[str, list[str]]] = {
    "extraction": ("Data extraction", ["name", "field_name", "value", "unit", "period_end", "confidence", "review_status"]),
    "theme": ("Thematic universe", ["name", "activity_name", "verdict", "exposure_estimate", "revenue_pct", "confidence", "flagged_for_review", "rationale"]),
    "transition_plan": ("Transition plan assessment", ["name", "indicator_number", "question", "verdict", "answer", "needs_review"]),
    "transition_barrier_refresh": ("Transition barrier source refresh", ["code", "region", "outcome", "current_rating", "proposed_rating", "needs_review", "detail"]),
    "discovery": ("Document discovery", ["name", "doc_type", "url"]),
}
_CODES = {"verdict", "exposure_estimate", "outcome", "doc_type", "review_status"}  # stored words such as `annual_report`: a page says "annual report"


def _on_page(column: str, value: object) -> object:
    """A value as a page shows it: a stored word without its underscores, an extracted number with all its digits."""
    if column in _CODES and isinstance(value, str):
        return value.replace("_", " ")
    if column == "value" and isinstance(value, float) and abs(value) >= 1:
        return f"{value:{'' if abs(value) < 10000 else ','}.6f}".rstrip("0").rstrip(".")
    return value


def _run_text(manifest: RunManifest) -> str:
    """The run in a few sentences: its id, date and status, and what a reader must know about its values."""
    done = f"{manifest.completed_count} of {manifest.company_count} done" + (f", {manifest.failed_count} failed" if manifest.failed_count else "")
    text = f"Run {manifest.run_id}, {manifest.created_at[:10]}, status: {manifest.status.value.replace('_', ' ')}. {done}."
    if manifest.run_type == "extraction":
        text += " A value that a person has rejected or still has to review is left empty. Nobody has looked at a value whose status is empty or auto_accept."
    return text


def _with_cover(workbook: bytes, title: str, text: str) -> bytes:
    """The workbook with a first sheet that says what it is."""
    from openpyxl import load_workbook
    from openpyxl.styles import Alignment, Font

    wb = load_workbook(io.BytesIO(workbook))
    cover = wb.create_sheet("Run", 0)
    for line in (title, f"Exported {today()}", text):
        cover.append([line])
    cover.column_dimensions["A"].width = 100
    cover["A1"].font, cover["A3"].alignment = Font(size=16, bold=True), Alignment(wrap_text=True, vertical="top")
    wb.active = 0
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


@router.get("/{run_id}/export/{fmt}")
def export_run_file(run_id: str, fmt: Literal["xlsx", "docx", "pdf"], run_store: RunStore = Depends(get_run_store)) -> Response:
    """The results of a run in the look of an agent answer: Word and PDF for reading, Excel with every column."""
    manifest = run_store.load_manifest(run_id)
    if manifest is None:
        raise HTTPException(404, "Run not found")
    if manifest.run_type not in _ON_PAGE:
        raise HTTPException(404, "This kind of run has no table of results")
    header, table = _run_table(manifest, run_store)
    if not table:
        raise HTTPException(404, "This run has no results yet")
    title, columns = _ON_PAGE[manifest.run_type]
    text = _run_text(manifest)
    if fmt == "xlsx" and manifest.run_type in ("extraction", "theme"):  # with its sheets for the citations and the review
        body = _with_cover(_extraction_or_theme_xlsx(manifest, run_id, run_store), title, text)
    else:
        rows = [dict(zip(header, row, strict=True)) for row in table]
        if fmt != "xlsx":
            rows = [{c: _on_page(c, row[c]) for c in columns} for row in rows]
        body = render_answer(fmt, {"question": title, "route": "run", "narrative": text, "checked": False, "result": {"results": rows}}, allow_blocked=True)  # a quote may hold any word; the file names it
    return Response(body, media_type=MEDIA[fmt], headers={"Content-Disposition": f'attachment; filename="{run_id}.{fmt}"'})


@router.get("/{run_id}/export.xlsx")
def export_run_xlsx(run_id: str, run_store: RunStore = Depends(get_run_store)) -> StreamingResponse:
    """The run as an Excel workbook.

    Extraction runs: sheets Values, Citations and Review (arp/extraction/run_outputs.py).
    Theme runs: "Matches" (the ranked rows of export.csv without the JSON citations cell) and "Citations" (one row
    per citation, keyed by company_id/activity_id). Other run types have no workbook.
    """
    data = _extraction_or_theme_xlsx(run_store.load_manifest(run_id), run_id, run_store)
    return StreamingResponse(iter([data]), media_type=_XLSX, headers={"Content-Disposition": f"attachment; filename={run_id}.xlsx"})


def _extraction_or_theme_xlsx(manifest: RunManifest | None, run_id: str, run_store: RunStore) -> bytes:
    if manifest is not None and manifest.run_type == "extraction":
        return extraction_xlsx(run_store, run_id)
    from openpyxl import Workbook

    matches = _load_ranked_theme_matches(run_id, run_store)

    wb = Workbook()
    matches_sheet = wb.active
    matches_sheet.title = "Matches"
    matches_sheet.append(_THEME_CSV_HEADER[:-1])  # every column except citations_json
    for m in matches:
        matches_sheet.append(csv_row(_theme_csv_row(m)[:-1]))

    citations_sheet = wb.create_sheet("Citations")
    citations_sheet.append(["company_id", "activity_id", "doc_id", "doc_type", "quote", "grounded", "page", "sheet"])
    for m in matches:
        for c in m.citations:
            citations_sheet.append(csv_row([m.company_id, m.activity_id, c.doc_id, c.doc_type.value, c.quote, c.grounded, c.page, c.sheet]))

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
