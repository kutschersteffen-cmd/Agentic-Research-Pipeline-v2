"""Results (runs) and lists (schemas, theme maps, portfolios, Argus datasets, saved company lists) of the Data Library, with
what uses each one."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from arp import catalog
from arp.db import models as m
from arp.schemas.common import JobStatus, RunManifest
from arp.schemas.portfolio import Portfolio
from arp.schemas.taxonomy import Taxonomy

ResultStatus = Literal["Running", "Values to review", "Finished", "Stopped early", "Never finished"]
RUN_KINDS = {"extraction": "Extraction", "theme": "Theme run", "discovery": "Report search", "identity": "Company matching",
             "transition_plan": "Transition plans", "refine": "Refinement", "proxy_voting": "Voting", "holdings": "Holdings", "rfp": "RFP"}
Links = dict[tuple[str, str], list[dict]]


class LibraryUse(BaseModel):
    kind: str  # "run", "report" or "company"
    id: str
    label: str


class LibraryResult(BaseModel):
    run_id: str
    name: str
    kind: str
    companies: int
    created_at: datetime
    status: ResultStatus
    used_by: list[LibraryUse]


class LibraryList(BaseModel):
    id: str
    kind: Literal["Schema", "Theme map", "Portfolio", "Argus dataset", "Company list"]
    name: str
    size: str | None
    updated_at: datetime | None
    used_by: list[LibraryUse]


class LibraryResults(BaseModel):
    total: int
    rows: list[LibraryResult]


class LibraryLists(BaseModel):
    total: int
    rows: list[LibraryList]


@dataclass
class Sources:
    """What the lists are read from; the router fills it, as the datasets are Argus's and portfolios need a grant."""

    universes: list[dict] = field(default_factory=list)  # `catalog.universes`
    taxonomies: list[Taxonomy] = field(default_factory=list)
    portfolios: list[Portfolio] = field(default_factory=list)
    datasets: list[LibraryList] = field(default_factory=list)


def _holds(words: list[str], *texts: str) -> bool:
    text = " ".join(texts).lower()
    return all(w.lower() in text for w in words)


def _uses(links: Links, kind: str, key: str) -> list[LibraryUse]:
    return [LibraryUse(kind=u["kind"], id=u["id"], label=u["label"]) for u in links.get((kind, key), [])]


# --- results -----------------------------------------------------------------------------------------------------


def run_name(run: RunManifest) -> str:
    return str(run.params.get("theme_name") or run.params.get("schema_name") or run_kind(run))


def run_kind(run: RunManifest) -> str:
    return RUN_KINDS.get(run.run_type, run.run_type.replace("_", " ").capitalize())


def _status(run: RunManifest, to_review: set[str]) -> ResultStatus:
    if run.status in (JobStatus.PENDING, JobStatus.RUNNING):
        return "Running"
    if run.status != JobStatus.COMPLETED:  # stopped, failed or cancelled: what counts is whether it left a result
        return "Stopped early" if run.completed_count else "Never finished"
    return "Values to review" if run.run_id in to_review else "Finished"


def _runs_to_review(session: Session) -> set[str]:
    i = m.ReviewItem
    return set(session.scalars(select(i.run_id).where(i.state.not_in([m.ItemState.FINAL, m.ItemState.SECOND_DONE])).distinct()))


def results(session: Session, runs: list[RunManifest], links: Callable[[], Links], words: list[str], *, company: UUID | None,
            status: str | None, offset: int, limit: int, run: str | None = None) -> LibraryResults:
    """`runs` newest first; `links` (`catalog.used_by`) is read only when rows are shown. With `run`: only that run."""
    if run is not None:
        runs = [r for r in runs if r.run_id == run]
    if company is not None:
        of_company = set(session.scalars(select(m.RunCompany.run_id).where(m.RunCompany.company_id == company)))
        runs = [r for r in runs if r.run_id in of_company]
    runs = [r for r in runs if _holds(words, run_name(r), run_kind(r), r.run_id)]
    to_review = _runs_to_review(session)
    if status is not None:
        runs = [r for r in runs if _status(r, to_review) == status]
    page = runs[offset:offset + limit]
    used = links() if page else {}
    return LibraryResults(total=len(runs), rows=[LibraryResult(
        run_id=r.run_id, name=run_name(r), kind=run_kind(r), companies=r.company_count, created_at=r.created_at,
        status=_status(r, to_review), used_by=_uses(used, "run", r.run_id)) for r in page])


# --- lists -------------------------------------------------------------------------------------------------------


def _schemas(session: Session) -> list[LibraryList]:
    """The latest version of every schema."""
    s = m.DataSchema
    rows = session.execute(select(s.schema_id, s.version, s.name, s.saved_at, func.jsonb_array_length(s.body["fields"]))
                           .where(s.body.is_not(None)).ext(distinct_on(s.schema_id)).order_by(s.schema_id, s.version.desc()))
    return [LibraryList(id=sid, kind="Schema", name=name, size=f"{fields or 0} fields, version {version}", updated_at=saved, used_by=[])
            for sid, version, name, saved, fields in rows]


def _all_lists(session: Session, sources: Sources) -> list[LibraryList]:
    out = _schemas(session)
    out += [LibraryList(id=t.taxonomy_id, kind="Theme map", name=t.name, size=f"Version {t.version}",
                        updated_at=t.ratified_at or t.created_at, used_by=[]) for t in sources.taxonomies]
    out += [LibraryList(id=p.portfolio_id, kind="Portfolio", name=p.name, size=None, updated_at=None, used_by=[])
            for p in sources.portfolios]
    out += [LibraryList(id=u["id"], kind="Company list", name=catalog.universe_label(u["id"]), size=f"{u['count']} companies",
                        updated_at=u["as_of"], used_by=[]) for u in sources.universes]
    return out + sources.datasets


def _users_of(item: LibraryList, links: Links, runs: list[RunManifest]) -> list[LibraryUse]:
    if item.kind == "Schema":
        return [LibraryUse(kind="run", id=r.run_id, label=run_name(r)) for r in runs if r.params.get("schema_id") == item.id]
    kind = {"Theme map": "taxonomy", "Company list": "universe"}.get(item.kind)
    return _uses(links, kind, item.id) if kind else []


def lists(session: Session, sources: Sources, runs: list[RunManifest], links: Callable[[], Links], words: list[str], *,
          offset: int, limit: int) -> LibraryLists:
    """Newest first, those without a date last."""
    oldest = datetime.min.replace(tzinfo=UTC)
    found = sorted((i for i in _all_lists(session, sources) if _holds(words, i.name, i.kind)), key=lambda i: i.name.lower())
    found.sort(key=lambda i: _aware(i.updated_at) or oldest, reverse=True)
    page = found[offset:offset + limit]
    used = links() if page else {}
    return LibraryLists(total=len(found), rows=[i.model_copy(update={"used_by": _users_of(i, used, runs)}) for i in page])


def _aware(when: datetime | None) -> datetime | None:
    return when.replace(tzinfo=UTC) if when is not None and when.tzinfo is None else when
