"""Everything the figures of a data state are computed from, read once: what is in use, what the state adds, who is who and
which companies have ESG values. `points.py`, `compare.py` and `overview.py` compute over it and read nothing themselves."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from arp.db.models import Company
from arp.db.session import transaction
from arp.db.table_versions import kept
from arp.domains.data_hub.states.companies import CompanyFinder, Registry
from arp.domains.data_hub.states.held import (
    HeldSecurity,
    Snapshot,
    finder_for,
    loaded_snapshots,
    securities_in,
    snapshots_in_use,
    with_loads,
)
from arp.domains.data_hub.states.matching import kept_apart, merge_aliases
from arp.domains.data_hub.states.store import Load, State, loads_of, state_with
from arp.domains.data_hub.states.twins import twins
from arp.portfolio.climate.esg_intake import FIELD_IDS


@dataclass
class Picture:
    state: State | None  # None: only what is in use
    loads: list[Load]
    in_use: list[Snapshot]
    finder: CompanyFinder
    finder_in_use: CompanyFinder  # with the Security Master in use
    twins: list[list[UUID]]
    esg_in_use: dict[str, bool]  # company key -> True when a value is not simulated

    @property
    def registry(self) -> Registry:
        return self.finder.registry

    @cached_property
    def loaded(self) -> list[Snapshot]:
        return loaded_snapshots(self.loads)

    @cached_property
    def after(self) -> list[Snapshot]:
        """What is in use once the state is released."""
        return with_loads(self.in_use, self.loads)

    @cached_property
    def securities_loaded(self) -> list[HeldSecurity]:
        return securities_in(self.loaded, self.finder)

    @cached_property
    def securities_in_use(self) -> list[HeldSecurity]:
        return securities_in(self.in_use, self.finder_in_use)

    @property
    def securities_to_match(self) -> list[HeldSecurity]:
        """As `held.held_securities`: those the new state's files hold, without a new state those in use."""
        return self.securities_loaded if self.state else self.securities_in_use

    @cached_property
    def securities_after(self) -> list[HeldSecurity]:
        return securities_in(self.after, self.finder)

    @cached_property
    def esg_after(self) -> dict[str, bool]:
        """`esg_in_use` with the values the state brings, except those a person left out."""
        after = dict(self.esg_in_use)
        for load in self.loads:
            if load.feed == "esg":
                for row in load.kept_rows():
                    if any(field in row for field in FIELD_IDS):
                        after[self.registry.of_text_id(row["company_id"]).key] = True
        return after


@kept
def picture_now(dsn: str) -> Picture:
    """What is in use and what the new state adds, for reading: every caller gets the same one, so nobody may change it."""
    with transaction(dsn) as session:
        return read_picture(session, state_with(session, "collecting"))


def read_picture(session: Session, state: State | None) -> Picture:
    loads = loads_of(session, state.state_id) if state else []
    in_use = snapshots_in_use(session)
    finder = finder_for(session, [*in_use, *loaded_snapshots(loads)], loads)
    has_master = any(load.feed == "security_master" for load in loads)
    before = finder_for(session, in_use, []) if has_master else finder
    return Picture(state, loads, in_use, finder, before, _twins(session), _esg_in_use(session, finder.registry))


def _twins(session: Session) -> list[list[UUID]]:
    merged = merge_aliases(session)
    companies = session.execute(select(Company.id, Company.name).order_by(Company.name, Company.id))
    return twins(((company_id, name) for company_id, name in companies if company_id not in merged), kept_apart(session))


def _esg_in_use(session: Session, registry: Registry) -> dict[str, bool]:
    rows = session.execute(text("""
        SELECT company_id, BOOL_OR(source <> 'simulated') FROM portfolio_observations
        WHERE field_id = ANY(:fields) GROUP BY company_id"""), {"fields": FIELD_IDS})
    found: dict[str, bool] = {}
    for text_id, real in rows:
        key = registry.of_text_id(text_id).key
        found[key] = found.get(key, False) or real
    return found
