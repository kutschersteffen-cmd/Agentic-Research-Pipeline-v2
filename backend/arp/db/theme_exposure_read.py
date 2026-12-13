"""Reading `company_theme_exposures` (spec ontology-context, Decision 4): per taxonomy, a company's rows come from its
newest finished run of that taxonomy. Older runs' rows stay stored and are not shown."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.db.models import Run, RunStatus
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
