"""Trial runs of a schema version (spec schema-workbench, slice 4): the proposed sample of companies, the stored trial
record and the check report built from its runs."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from itertools import zip_longest
from pathlib import Path
from uuid import UUID

from sqlalchemy import String, cast, exists, func, select

from arp.config import Settings
from arp.core.errors import ClientInputError
from arp.db.companies import universe_key
from arp.db.fields import SchemaRegistry
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.models import Company
from arp.db.postgres_models import DocumentChunkModel as Chunk
from arp.db.runs import RunStore
from arp.db.session import transaction
from arp.db.trace_store import newest_by_company
from arp.extraction.check_report import check_report, compare_reference, flat_rows, totals, with_baseline
from arp.extraction.trial_answers import CompanyRows, TrialAnswers, trial_answers, trial_state
from arp.job_runtime.job_manager import JobManager
from arp.job_runtime.jobs import cancel_queued
from arp.job_runtime.run_progress import run_company_progress
from arp.retrieval.sections import CHUNKER_VERSION
from arp.schemas.common import CompanyRef, JobStatus, new_id
from arp.schemas.datapoints import DataPointSchema

SAMPLE_SIZE = 10
NAMESPACE = "schema_trials"
_NO_SECTOR = "Other"


class UnknownCompany(ClientInputError):
    pass


def doc_types_of(schema: DataPointSchema) -> set[str] | None:
    """The document types a version's fields look at; None = every type (some field has no list)."""
    types: set[str] = set()
    for f in schema.fields:
        listed = f.document_routing.doc_types if f.document_routing and f.document_routing.doc_types else f.source_doc_types
        if not listed:
            return None
        types.update(str(t.value) for t in listed)
    return types


def _indexed(schema: DataPointSchema):
    """(registry id, name, sector, doc type) of every current chunk's company, one row per company and doc type."""
    wanted = doc_types_of(schema)
    stmt = (select(Company.id, Company.name, Company.sector, Chunk.doc_type)
            .join(Chunk, Chunk.company_id == cast(Company.id, String))
            .where(Chunk.chunker_version == CHUNKER_VERSION).distinct())
    return stmt if wanted is None else stmt.where(Chunk.doc_type.in_(wanted))


def _candidates(rows) -> list[dict]:
    by_id: dict = {}
    for company_id, name, sector, doc_type in rows:
        entry = by_id.setdefault(company_id, {"company_id": str(company_id), "name": name, "sector": sector or _NO_SECTOR, "doc_types": []})
        entry["doc_types"].append(doc_type)
    for entry in by_id.values():
        entry["doc_types"].sort()
    return list(by_id.values())


def trial_sample(schema: DataPointSchema, dsn: str, q: str | None = None) -> list[dict]:
    """Up to 10 indexed companies, one per sector in turn so the sample is mixed, the better documented first.
    With `q`: the candidates whose name contains it, by name."""
    with transaction(dsn) as s:
        stmt = _indexed(schema)
        if q:
            stmt = stmt.where(func.strpos(func.lower(Company.name), q.lower()) > 0)
        companies = _candidates(s.execute(stmt).all())
    if q:
        return sorted(companies, key=lambda c: (c["name"].casefold(), c["company_id"]))[:SAMPLE_SIZE]
    sectors: dict[str, list[dict]] = {}
    for c in sorted(companies, key=lambda c: (-len(c["doc_types"]), c["name"].casefold(), c["company_id"])):
        sectors.setdefault(c["sector"], []).append(c)
    queues = [sectors[k] for k in sorted(sectors, key=str.casefold)]
    rounds = zip_longest(*queues)  # the best of every sector, then the second best of every sector, ...
    return [c for round_ in rounds for c in round_ if c][:SAMPLE_SIZE]


def _filed_under(key: str, documents_dir: Path) -> str:
    """`key` as the company's documents folder spells it: a folder `nel` is found for the universe key `NEL`."""
    if (documents_dir / key).is_dir() or not documents_dir.is_dir():
        return key
    return next((d.name for d in documents_dir.iterdir() if d.is_dir() and d.name.casefold() == key.casefold()), key)


def company_refs(ids: list[str], dsn: str, documents_dir: Path) -> list[CompanyRef]:
    """The registry companies `ids` names, as run companies keyed like an Argus run keys them, under the folder
    their documents are in. An id that is no indexed company's raises UnknownCompany."""
    wanted = list(dict.fromkeys(ids))
    uuids = []
    for raw in wanted:
        try:
            uuids.append(UUID(raw))
        except ValueError:
            raise UnknownCompany(f"Unknown company: {raw}.") from None
    with transaction(dsn) as s:
        indexed = {c.id: c for c in s.scalars(select(Company).where(
            Company.id.in_(uuids),
            exists().where(Chunk.company_id == cast(Company.id, String), Chunk.chunker_version == CHUNKER_VERSION)))}
        for raw, uid in zip(wanted, uuids, strict=True):
            if uid not in indexed:
                raise UnknownCompany(f"Unknown company: {raw}.")
        return [CompanyRef(company_id=_filed_under(universe_key(s, uid), documents_dir), entity_id=uid, name=indexed[uid].name) for uid in uuids]


def baseline_version(registry: SchemaRegistry, schema_id: str, version: int) -> int | None:
    """The highest released version of the schema below `version`."""
    try:
        return registry.latest_released(schema_id, below=version).version
    except KeyError:
        return None


def _repo(settings: Settings) -> JsonDocumentRepo:
    return JsonDocumentRepo(settings.postgres_dsn, NAMESPACE)


def _key(schema_id: str, version: int) -> str:
    return f"{schema_id}:v{version}"


def store_trial(settings: Settings, trial: dict) -> dict:
    """Saves the trial as the latest of its version: a version keeps its latest trial only."""
    record = {"trial_id": new_id("trial"), **trial, "started_at": datetime.now(UTC).isoformat()}
    _repo(settings).put(_key(trial["schema_id"], trial["version"]), record)
    return record


def latest_trial(settings: Settings, schema_id: str, version: int) -> dict | None:
    return _repo(settings).get(_key(schema_id, version))


def answers_of(trial: dict, run_store: RunStore, registry: SchemaRegistry) -> TrialAnswers:
    """The answers of a stored trial, as far as its companies are read."""
    run_id = trial["run_id"]
    manifest = run_store.load_manifest(run_id)
    schema = registry.get(trial["schema_id"], trial["version"])
    records = {r["company_id"]: r for r in run_store.read_results(run_id)}
    errors = {e.get("key") for e in run_store.read_errors(run_id)}
    with transaction(run_store.dsn) as s:
        events = newest_by_company(s, run_id)
        done = {key: run_company_progress(key, "", rows, len(schema.fields)).stages["check"].done_fields for key, rows in events.items()}
    companies = [
        CompanyRows(c, records.get(c.company_id), failed=c.company_id in errors and c.company_id not in records, fields_done=done.get(c.company_id))
        for c in run_store.load_companies(run_id) or []
    ]
    return trial_answers(trial, trial_state(manifest.status, cancel_requested=manifest.cancel_requested, companies=companies), schema, companies)


def stop_trial(trial: dict, run_store: RunStore) -> None:
    """Ends the runs of a trial that are not over; what they have not read stays unread."""
    jobs = JobManager(run_store)
    for run_id in filter(None, (trial["run_id"], trial["baseline_run_id"])):
        if run_store.load_manifest(run_id).status in (JobStatus.RUNNING, JobStatus.PENDING):
            cancel_queued(run_store.dsn, run_id)
            jobs.mark_cancelled(run_id)


def report_of(trial: dict, run_store: RunStore, registry: SchemaRegistry, cases: Callable[[], list[dict]]) -> dict:
    """The check report of a stored trial: its state, and once both runs are done the counts per field and how the
    schema's reference cases fared. `cases` is only called then: working them out reads every run of the schema."""
    run_ids = [trial["run_id"], *([trial["baseline_run_id"]] if trial["baseline_run_id"] else [])]
    statuses = [m.status if (m := run_store.load_manifest(r)) else JobStatus.FAILED for r in run_ids]
    if any(s in (JobStatus.FAILED, JobStatus.CANCELLED) for s in statuses):
        state = "failed"
    else:
        state = "done" if all(s in (JobStatus.COMPLETED, JobStatus.PARTIALLY_COMPLETED) for s in statuses) else "running"
    if state == "done" and any(not run_store.read_results(r) and run_store.read_errors(r) for r in run_ids):
        state = "failed"  # every company of a run errored: nothing to count
    body = {k: trial[k] for k in ("trial_id", "run_id", "baseline_version", "companies")} | {"state": state}
    if state != "done":
        return body
    def counts(run_id: str, version: int) -> list[dict]:
        return check_report(run_store.read_results(run_id), registry.get(trial["schema_id"], version).fields)

    def flat(run_id: str) -> list[dict]:
        ids = {c.company_id: str(c.entity_id) for c in run_store.load_companies(run_id) or [] if c.entity_id}
        return flat_rows(run_store.read_results(run_id), ids)

    report = counts(trial["run_id"], trial["version"])
    baseline = counts(trial["baseline_run_id"], trial["baseline_version"]) if trial["baseline_run_id"] else None
    reference = compare_reference(cases(), trial["companies"], flat(trial["run_id"]), flat(trial["baseline_run_id"]) if trial["baseline_run_id"] else None)
    return {**body, "totals": totals(report), "fields": with_baseline(report, baseline), "reference": reference}
