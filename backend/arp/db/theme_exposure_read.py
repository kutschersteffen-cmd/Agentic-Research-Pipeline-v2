"""Reading `company_theme_exposures` (spec ontology-context, Decision 4): per taxonomy, a company's rows come from its
newest finished run of that taxonomy. Older runs' rows stay stored and are not shown."""

from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from arp.db.models import Run
from arp.db.postgres_models import CompanyThemeExposureModel as Exposure
from arp.db.postgres_models import ThemeGraphNodeModel as Node
from arp.schemas.common import JobStatus

_FINISHED = (JobStatus.COMPLETED, JobStatus.PARTIALLY_COMPLETED)


def _of_newest_run(rows: list[Exposure], group: Callable[[Exposure], object]) -> list[Exposure]:
    """From rows sorted newest run first within each group, the rows of each group's newest run."""
    newest: dict[object, str] = {}
    for row in rows:
        newest.setdefault(group(row), row.run_id)
    return [row for row in rows if row.run_id == newest[group(row)]]


def current_exposures(session: Session, company_id: UUID) -> list[Exposure]:
    """The company's rows of the newest `completed` or `partially_completed` run per taxonomy, any verdict, on any node
    that is not `rejected` (the ledger and `ontology_context` both read this, so they agree).
    "Newest" is the largest `runs.created_at`, ties broken by `run_id` descending; the newest run is picked before
    rejected nodes are dropped, so a run whose only rows sit on rejected nodes still hides the older ones."""
    rows = session.scalars(
        select(Exposure).join(Run, Run.run_id == Exposure.run_id)
        .where(Exposure.company_id == company_id, Run.status.in_(_FINISHED))
        .order_by(Exposure.taxonomy_id, Run.created_at.desc(), Run.run_id.desc())).all()
    rejected = set(session.execute(select(Node.taxonomy_id, Node.taxonomy_version, Node.node_id).where(
        Node.status == "rejected", Node.node_id.in_({row.node_id for row in rows}))))
    return [row for row in _of_newest_run(rows, lambda row: row.taxonomy_id)
            if (row.taxonomy_id, row.taxonomy_version, row.node_id) not in rejected]


def node_exposures(session: Session, taxonomy_id: str, version: int, node_id: str,
                   company_id: UUID | None = None) -> list[Exposure]:
    """The `include` rows on one node: each company's newest finished run on that taxonomy version decides (Decision 4,
    restricted to the version), so a company whose newest run only excludes the node is not listed. With `company_id`
    only that company's row is read."""
    on_node = select(Exposure.company_id).where(
        Exposure.taxonomy_id == taxonomy_id, Exposure.taxonomy_version == version, Exposure.node_id == node_id)
    if company_id is not None:
        on_node = on_node.where(Exposure.company_id == company_id)
    rows = session.scalars(
        select(Exposure).join(Run, Run.run_id == Exposure.run_id)
        .where(Exposure.taxonomy_id == taxonomy_id, Exposure.taxonomy_version == version,
               Exposure.company_id.in_(on_node), Run.status.in_(_FINISHED))
        .order_by(Exposure.company_id, Run.created_at.desc(), Run.run_id.desc())).all()
    return [row for row in _of_newest_run(rows, lambda row: row.company_id)
            if row.node_id == node_id and row.verdict == "include"]


def included_box_names(session: Session, company_ids: set[UUID], without_taxonomy: str | None = None) -> dict[UUID, list[str]]:
    """The names of the boxes each company is `include`d on, by the rule of `current_exposures` (its newest finished run per taxonomy, rejected
    nodes dropped) but read for all the companies in one query. `without_taxonomy`: the rows of that taxonomy are not read."""
    on_node = and_(Node.taxonomy_id == Exposure.taxonomy_id, Node.taxonomy_version == Exposure.taxonomy_version, Node.node_id == Exposure.node_id)
    query = (select(Exposure.company_id, Exposure.taxonomy_id, Exposure.run_id, Exposure.verdict, Node.name, Node.status)
             .join(Node, on_node).join(Run, Run.run_id == Exposure.run_id)
             .where(Exposure.company_id.in_(company_ids), Run.status.in_(_FINISHED))
             .order_by(Exposure.company_id, Exposure.taxonomy_id, Run.created_at.desc(), Run.run_id.desc()))
    if without_taxonomy is not None:
        query = query.where(Exposure.taxonomy_id != without_taxonomy)
    newest: dict[tuple[UUID, str], str] = {}
    names: dict[UUID, set[str]] = {}
    for company, taxonomy, run_id, verdict, name, status in session.execute(query):
        if newest.setdefault((company, taxonomy), run_id) == run_id and verdict == "include" and status != "rejected":
            names.setdefault(company, set()).add(name)
    return {company: sorted(found, key=str.casefold) for company, found in names.items()}
