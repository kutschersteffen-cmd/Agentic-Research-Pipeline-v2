"""Values of a company's page that an extraction could fill (spec company-page, slice 5): which are missing, the report they
are read from, and the runs that read them. Every value such a run finds waits for a person."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from arp.config import Settings
from arp.db import company_view as view
from arp.db import models as m
from arp.db.companies import universe_key
from arp.db.company_ledger import SEGMENT_AXES, segment_axes
from arp.db.company_list import figure_like
from arp.db.fields import SchemaRegistry
from arp.db.origin_facts import origin_facts
from arp.db.runs import HIDDEN_RUN_TYPES, RunStore
from arp.db.session import transaction
from arp.extraction.pipeline import create_extraction_run
from arp.extraction.schema_trials import filed_under
from arp.extraction.segment_extraction import REPORTS
from arp.ingestion.registry import KEPT_NAMES, ONLY_DOCUMENTS
from arp.job_runtime.job_manager import JobManager
from arp.job_runtime.jobs import enqueue_new_run
from arp.presets.registry import PRESETS, install_preset
from arp.schemas.common import CompanyRef, JobStatus
from arp.schemas.company_profile_fields import DESCRIPTION, EMPLOYEES
from arp.schemas.company_profile_fields import SCHEMA_ID as COMPANY_PROFILE
from arp.schemas.datapoints import DataPointSchema
from arp.schemas.segment_fields import SCHEMA_ID as SEGMENT_REVENUE
from arp.storage.document_store import DocumentContentStore
from arp.transition_data.presets.plan import SCHEMA_ID as TRANSITION_PLAN

GapId = Literal["profile", "segments", "transition"]
GAPS: dict[GapId, tuple[str, str]] = {  # label, preset; in the order they are shown
    "profile": ("Company profile", COMPANY_PROFILE),
    "segments": ("Revenue by segment", SEGMENT_REVENUE),
    "transition": ("Transition values", TRANSITION_PLAN),
}
_FILLED_BY: dict[GapId, tuple[str, ...]] = {"segments": (SEGMENT_REVENUE, COMPANY_PROFILE)}  # where it is not the gap's own preset alone
_FIELD_IDS: dict[GapId, list[str]] = {"profile": [DESCRIPTION, EMPLOYEES]}  # where not every field of the preset counts
_UNFINISHED = (JobStatus.PENDING, JobStatus.RUNNING)
_ALL = 5000  # `facts()` needs a limit


class GapDocument(BaseModel):
    filename: str
    title: str


class Gap(BaseModel):
    id: GapId
    label: str
    state: Literal["missing", "running", "review"]
    note: str | None = None
    run_id: str | None = None
    schema_name: str
    released: bool


class CompanyGaps(BaseModel):
    document: GapDocument | None
    gaps: list[Gap]


class GapConflict(ValueError):
    """The extraction cannot start as things are; the message says what to do first."""


def _filled(session: Session, company_id: UUID, gap: GapId, field_ids: list[str]) -> bool:
    published = {f.origin_id for f in origin_facts(field_ids, [company_id], session=session)}
    if gap == "profile":
        return published.issuperset(field_ids)
    if published:
        return True
    revenue = view.facts(session, company_id, field_like=figure_like("revenue"), limit=_ALL) if gap == "segments" else []
    return any(a.axis in SEGMENT_AXES for a in segment_axes(session, company_id, revenue))


def _newest_run(session: Session, company_id: UUID, gap: GapId) -> m.Run | None:
    schema_ids = _FILLED_BY.get(gap, (GAPS[gap][1],))
    return session.scalar(
        select(m.Run).join(m.RunCompany, m.RunCompany.run_id == m.Run.run_id)
        .where(m.RunCompany.company_id == company_id, m.Run.params["schema_id"].astext.in_(schema_ids), m.Run.run_type.not_in(HIDDEN_RUN_TYPES))
        .order_by(m.Run.status.in_(_UNFINISHED).desc(), m.Run.created_at.desc()).limit(1))


def _in_review(session: Session, company_id: UUID, field_ids: list[str]) -> tuple[bool, str | None]:
    """Whether a fact of these fields waits for review, and the newest run that found one."""
    runs = session.scalars(
        select(m.FieldObservation.run_id).join(m.CompanyFact, m.CompanyFact.observation_id == m.FieldObservation.id)
        .where(m.CompanyFact.company_id == company_id, m.CompanyFact.valid_to.is_(None), m.CompanyFact.field_id.in_(field_ids),
               m.CompanyFact.status == m.FactStatus.PENDING_REVIEW).order_by(m.CompanyFact.valid_from.desc())).all()
    return bool(runs), next((r for r in runs if r), None)


def _note(run: m.Run | None) -> str | None:
    if run is None or run.status == JobStatus.CANCELLED:
        return None
    return "Last extraction failed." if run.status == JobStatus.FAILED or run.failed_count else "Not found in the last extraction."


def _gaps(session: Session, company_id: UUID, registry: SchemaRegistry) -> list[Gap]:
    out = []
    for gap, (label, preset) in GAPS.items():
        schema = PRESETS[preset]()
        field_ids = _FIELD_IDS.get(gap) or [f.field_id for f in schema.fields]
        if _filled(session, company_id, gap, field_ids):
            continue
        found = Gap(id=gap, label=label, state="missing", schema_name=schema.name, released=registry.is_released(schema))
        run = _newest_run(session, company_id, gap)
        waiting, waiting_run = _in_review(session, company_id, field_ids)
        if run is not None and run.status in _UNFINISHED:
            found.state, found.run_id = "running", run.run_id
        elif waiting:
            found.state, found.run_id = "review", waiting_run
        else:
            found.note, found.run_id = _note(run), run and run.run_id
        out.append(found)
    return out


def _report(session: Session, company_id: UUID, folder: Path) -> tuple[Path, str] | None:
    """The newest stored annual report and its title: by publication date, a file without one by the day it was stored."""
    known = {Path(path).resolve(): (title, published) for path, title, published in session.execute(
        select(m.Document.local_path, m.Document.title, m.Document.published_at)
        .where(m.Document.company_id == company_id, m.Document.local_path.is_not(None)))}
    files = [f for kind in REPORTS for f in folder.glob(f"{kind.value}/*") if f.is_file() and not f.name.startswith(".")]

    def age(f: Path) -> tuple[date, float]:
        stored = f.stat().st_mtime
        return known.get(f.resolve(), (None, None))[1] or date.fromtimestamp(stored), stored

    if not files:
        return None
    newest = max(files, key=age)
    return newest, known.get(newest.resolve(), (newest.name, None))[0]


def _company(session: Session, company_id: UUID, documents_dir: Path) -> CompanyRef:
    """The company as its runs and files are keyed."""
    return CompanyRef(company_id=filed_under(universe_key(session, company_id), documents_dir), entity_id=company_id,
                      name=session.get(m.Company, company_id).name)


def read(company_id: UUID, settings: Settings) -> CompanyGaps:
    registry = SchemaRegistry(settings.postgres_dsn)
    with transaction(settings.postgres_dsn) as s:
        report = _report(s, company_id, settings.documents_dir / _company(s, company_id, settings.documents_dir).company_id)
        return CompanyGaps(document=GapDocument(filename=report[0].name, title=report[1]) if report else None,
                           gaps=_gaps(s, company_id, registry))


@dataclass(frozen=True)
class Extraction:
    """Runs that may start: the company, the report they read and one released schema per gap."""

    company: CompanyRef
    report: Path
    schemas: dict[GapId, DataPointSchema]
    with_profile: bool = False  # the profile run also answers for the segments asked for


def prepare(company_id: UUID, wanted: list[GapId], settings: Settings) -> Extraction:
    """What `start` needs; raises `GapConflict` when one of the runs may not start, so that none does."""
    registry = SchemaRegistry(settings.postgres_dsn)
    with transaction(settings.postgres_dsn) as s:
        company = _company(s, company_id, settings.documents_dir)
        report = _report(s, company_id, settings.documents_dir / company.company_id)
        newest = [_newest_run(s, company_id, g) for g in wanted]
        running = any(run is not None and run.status in _UNFINISHED for run in newest)
    if report is None:
        raise GapConflict("Upload an annual report first.")
    if running:
        raise GapConflict("This extraction is already running.")
    with_profile = {"profile", "segments"} <= set(wanted)
    schemas = {g: install_preset(GAPS[g][1], registry) for g in wanted if not (with_profile and g == "segments")}
    for schema in schemas.values():
        if not schema.release_flag:
            raise GapConflict(f"An approver must release the schema {schema.name} first.")
    return Extraction(company, report[0], schemas, with_profile)


@contextmanager
def one_at_a_time(company_id: UUID, settings: Settings) -> Iterator[None]:
    """Held while the runs of a company are checked and started, so that two requests at once never start the same run twice."""
    with transaction(settings.postgres_dsn) as s:
        if not s.scalar(text("SELECT pg_try_advisory_xact_lock(hashtext(:k))"), {"k": f"company_gaps:{company_id}"}):
            raise GapConflict("This extraction is already running.")
        yield


def start(e: Extraction, settings: Settings, run_store: RunStore, content_store: DocumentContentStore, started_by: tuple[str, str]) -> dict[GapId, str]:
    """One run per gap that reads only the report; the profile run reads the segments too. Its values are never accepted without a person."""
    key = content_store.content_key_for_file(e.report)
    runs = {}
    for gap, schema in e.schemas.items():
        always = {"sample_pct": 0, "always_review_fields": [f.field_id for f in schema.fields]}
        run_id = create_extraction_run(schema, [e.company], settings, run_store, already_registered=True,
                                       extra_params={"outputs": ["database"], "project_review": always})
        JobManager(run_store).set_started_by(run_id, *started_by)
        run_store.put_input(run_id, ONLY_DOCUMENTS, {e.company.company_id: [key]})
        (run_store.run_dir(run_id) / KEPT_NAMES).write_text(json.dumps({key: e.report.name}))
        enqueue_new_run(run_store, run_id, settings)
        runs[gap] = run_id
    if e.with_profile:
        runs["segments"] = runs["profile"]
    return runs
