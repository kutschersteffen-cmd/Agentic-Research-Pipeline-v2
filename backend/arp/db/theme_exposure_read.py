"""Reading `company_theme_exposures` (spec ontology-context, Decision 4): per taxonomy, a company's rows come from its
newest finished run of that taxonomy. Older runs' rows stay stored and are not shown."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from arp.db.models import Company, Run, RunStatus
from arp.db.postgres_models import CompanyThemeExposureModel as Exposure

_FINISHED = (RunStatus.COMPLETED, RunStatus.PARTIALLY_COMPLETED)


def current_exposures(session: Session, company_id: UUID) -> list[Exposure]:
    """The company's rows of the newest `completed` or `partially_completed` run per taxonomy, any verdict, any node.
    "Newest" is the largest `runs.created_at`, ties broken by `run_id` descending."""
    rows = session.scalars(
        select(Exposure).join(Run, Run.run_id == Exposure.run_id)
        .where(Exposure.company_id == company_id, Run.status.in_(_FINISHED))
        .order_by(Exposure.taxonomy_id, Run.created_at.desc(), Run.run_id.desc())).all()
    newest: dict[str, str] = {}
    for row in rows:  # sorted newest run first within a taxonomy
        newest.setdefault(row.taxonomy_id, row.run_id)
    return [row for row in rows if row.run_id == newest[row.taxonomy_id]]


def node_exposures(session: Session, taxonomy_id: str, version: int, node_id: str, limit: int) -> list[tuple[Exposure, str]]:
    """The `include` rows of one node with the company name, one per company, highest share first (nulls last), then
    name. A company counts with its newest finished run among all its rows of this taxonomy version, so a later run
    that only excludes the node removes the company."""
    rank = func.row_number().over(partition_by=Exposure.company_id, order_by=(Run.created_at.desc(), Run.run_id.desc()))
    ranked = (select(Exposure.company_id, Exposure.run_id, rank.label("rank")).join(Run, Run.run_id == Exposure.run_id)
              .where(Exposure.taxonomy_id == taxonomy_id, Exposure.taxonomy_version == version, Run.status.in_(_FINISHED))
              .subquery())
    newest = select(ranked.c.company_id, ranked.c.run_id).where(ranked.c.rank == 1).subquery()
    rows = session.execute(
        select(Exposure, Company.name)
        .join(newest, (newest.c.company_id == Exposure.company_id) & (newest.c.run_id == Exposure.run_id))
        .join(Company, Company.id == Exposure.company_id)
        .where(Exposure.taxonomy_id == taxonomy_id, Exposure.taxonomy_version == version, Exposure.node_id == node_id,
               Exposure.verdict == "include")
        .order_by(Exposure.share.desc().nulls_last(), Company.name, Company.id).limit(limit))
    return [(row, name) for row, name in rows]
