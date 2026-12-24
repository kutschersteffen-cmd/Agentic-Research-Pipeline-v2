"""Company exposure per theme graph node (spec ontology-context, slice 1): a finished theme run's company matches stored
as rows of `company_theme_exposures`, one per company, run and node. The values are what `company_exposure._activity`
computes for the same match, so the run's exposure page and these rows never disagree. No model call."""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from arp.db.company_merge import merged_into
from arp.db.models import Run
from arp.db.observations import applies_facts
from arp.db.postgres_models import CompanyThemeExposureModel, ThemeGraphModel, ThemeGraphNodeModel
from arp.db.session import transaction
from arp.job_runtime.review_queue import decided_results
from arp.research.company_exposure import _activity
from arp.schemas.common import JobStatus

logger = logging.getLogger(__name__)

_FINISHED = (JobStatus.COMPLETED, JobStatus.PARTIALLY_COMPLETED)


class NotSynced(Exception):
    """A run the sync leaves alone. `refused` is a failure (exit 1 on the CLI), else a plain skip."""

    def __init__(self, message: str, *, refused: bool) -> None:
        super().__init__(message)
        self.refused = refused


@dataclass
class SyncResult:
    written: int = 0
    no_node: int = 0
    no_company: int = 0
    invalid: int = 0

    def line(self, run_id: str) -> str:
        return (f"run {run_id}: {self.written} exposures written, {self.no_node} skipped (no node), "
                f"{self.no_company} skipped (company not in ledger), {self.invalid} skipped (share out of range)")


@dataclass
class _Lookup:
    """What a match is checked against: the ledger company of each result key, and the node of each activity."""

    companies: dict[str, uuid.UUID]
    nodes: dict[str, str]
    tiers: dict[str, str]


def _share_ok(row: dict) -> bool:
    low, share, high = row["share_low"], row["share"], row["share_high"]
    in_range = all(v is None or 0 <= v <= 1 for v in (low, share, high))
    return in_range and (low is None or high is None or low <= high)


def _exposure_rows(run_id: str, taxonomy: tuple[str, int], results: list[dict], lookup: _Lookup) -> tuple[list[dict], SyncResult]:
    """The rows to store for a run's result rows, and what was left out and why (a match counts once)."""
    rows: dict[tuple[uuid.UUID, str], dict] = {}
    counts = SyncResult()
    for result in results:
        company = lookup.companies.get(result.get("_key"))
        for match in result.get("company_matches") or []:
            if company is None:
                counts.no_company += 1
                continue
            node = lookup.nodes.get(match.get("activity_id"))
            if node is None:
                counts.no_node += 1
                continue
            a = _activity(match, lookup.tiers)
            row = {"company_id": company, "run_id": run_id, "taxonomy_id": taxonomy[0], "taxonomy_version": taxonomy[1],
                   "node_id": node, "activity_id": a["activity_id"], "verdict": a["verdict"],
                   "exposure_estimate": match.get("exposure_estimate"), "share": a["share"], "share_low": a["share_low"],
                   "share_high": a["share_high"], "basis": a["basis"], "role": a["role"]}
            if not _share_ok(row):
                counts.invalid += 1
                continue
            rows[(company, node)] = row
    counts.written = len(rows)
    return list(rows.values()), counts


def _checked_run(run_store, run_id: str) -> tuple[str, int]:
    """The (taxonomy_id, version) of a run to sync; NotSynced for one the sync leaves alone."""
    manifest = run_store.load_manifest(run_id)
    if manifest is None or manifest.run_type != "theme":
        raise NotSynced(f"unknown theme run '{run_id}'", refused=True)
    if manifest.status not in _FINISHED:
        raise NotSynced(f"run {run_id} is {manifest.status.value}; only finished runs are synced", refused=True)
    if not applies_facts(manifest.params):
        raise NotSynced(f"run {run_id} is a trial; nothing written", refused=False)
    taxonomy_id, version = manifest.params.get("taxonomy_id"), manifest.params.get("taxonomy_version")
    if taxonomy_id is None or version is None:
        raise NotSynced(f"run {run_id} has no taxonomy; nothing written", refused=False)
    return taxonomy_id, int(version)


def _lookup(session: Session, run_store, run_id: str, taxonomy: tuple[str, int]) -> _Lookup:
    refs = {c.company_id: merged_into(session, c.entity_id) or c.entity_id
            for c in run_store.load_companies(run_id) or [] if c.entity_id is not None}
    node = ThemeGraphNodeModel
    nodes = session.execute(select(node.activity_id, node.node_id).where(
        node.taxonomy_id == taxonomy[0], node.taxonomy_version == taxonomy[1], node.activity_id.is_not(None),
        node.status != "rejected"))
    theme = run_store.get_input(run_id, "theme")
    activities = theme["activities"] if theme is not None else []
    return _Lookup(companies=refs, nodes=dict(nodes.all()),
                   tiers={a["activity_id"]: a.get("tier", "core") for a in activities})


def _same_values(stored: CompanyThemeExposureModel, row: dict) -> bool:
    return all((float(old) if isinstance(old := getattr(stored, column), Decimal) else old) == value
               for column, value in row.items())


def sync_run_exposures(session: Session, run_store, run_id: str) -> SyncResult:
    """Make the run's rows those of its company matches. A row that stays the same is not written again: undoing a
    company merge needs the rows the merge moved. Raises NotSynced for a run that is not synced."""
    taxonomy = _checked_run(run_store, run_id)
    if session.get(ThemeGraphModel, taxonomy) is None:
        raise NotSynced(f"no theme graph for {taxonomy[0]} v{taxonomy[1]}", refused=True)
    rows, counts = _exposure_rows(run_id, taxonomy, decided_results(run_store, run_id),
                                 _lookup(session, run_store, run_id, taxonomy))
    exposure = CompanyThemeExposureModel
    stored = session.scalars(select(exposure).where(exposure.run_id == run_id)).all()
    changed = {(row["company_id"], row["node_id"]): row for row in rows}
    for old in stored:
        key = (old.company_id, old.node_id)
        if key in changed and _same_values(old, changed[key]):
            del changed[key]
        else:
            session.delete(old)
    session.flush()
    if changed:
        session.execute(insert(exposure), list(changed.values()))
    return counts


def sync_after_finish(run_store, run_id: str) -> None:
    """The hook `JobManager.finish_run` calls for a finished theme run: a run the sync leaves alone is skipped silently."""
    try:
        with transaction(run_store.dsn) as session:
            sync_run_exposures(session, run_store, run_id)
    except NotSynced:
        pass


def sync_after_graph_init(run_store, taxonomy_id: str, version: int) -> int:
    """Syncs the finished theme runs of this taxonomy version that ended before it had a graph (`sync_after_finish`
    skipped them), and notes it in each run's live log. Returns the number of runs synced."""
    with transaction(run_store.dsn) as session:
        run_ids = theme_run_ids(session)
    synced = 0
    for run_id in run_ids:
        try:
            if _checked_run(run_store, run_id) != (taxonomy_id, version):
                continue
            with transaction(run_store.dsn) as session:
                sync_run_exposures(session, run_store, run_id)
        except NotSynced:
            continue
        except Exception as exc:  # noqa: BLE001 - the graph exists whatever one run's sync does
            logger.warning("run %s: exposures not synced: %s", run_id, exc)
            continue
        synced += 1
    return synced


def theme_run_ids(session: Session) -> list[str]:
    """Every theme run, oldest first."""
    return list(session.scalars(select(Run.run_id).where(Run.run_type == "theme").order_by(Run.created_at, Run.run_id)))
