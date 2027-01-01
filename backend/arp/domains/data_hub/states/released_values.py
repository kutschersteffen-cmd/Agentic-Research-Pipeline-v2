"""Argus datasets (spec `data-hub`, decision 27): a version a project hands over becomes a load of the new state; once released, one
version per project, add-on and year is in use. The Argus side is passed in: this package does not read projects."""

from __future__ import annotations

from collections.abc import Collection
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy.orm import Session

from arp.db.session import transaction
from arp.domains.data_hub.states import views
from arp.domains.data_hub.states.companies import Owner, Registry, read_registry
from arp.domains.data_hub.states.held import finder_for, securities_in, snapshots_in_use
from arp.domains.data_hub.states.loads import store_loads
from arp.domains.data_hub.states.store import (
    DatasetHead,
    Invalid,
    Load,
    Person,
    changing,
    documents,
    name_of,
    new_id,
    state_with,
)

RELEASED = "data_hub_datasets"


class HandedOver(BaseModel):
    """`values`: rows of an Argus dataset (company_id, company, field_id, field, value, unit, status, run_id, item_key, page, quote,
    item, basis)."""

    head: DatasetHead
    values: list[dict]

    @property
    def slot(self) -> str:
        return f"dataset:{self.head.project_id}:{self.head.addon_id or '-'}:{self.head.year}"


def take(dsn: str, handed: HandedOver, by: Person) -> tuple[list[views.HubLoad], str]:
    """Into the new state, instead of a version of the slot that is not released yet; and the state's name."""
    head = handed.head
    load = Load(load_id=new_id(), state_id=None, feed="dataset", source_id=head.project_id, name=head.project, as_of=f"{head.year}-12-31", slot=handed.slot,
                file_name=None, row_count=len(handed.values), loaded_by=None, loaded_at="", detail=f"Version {head.version}", dataset=head, rows=handed.values)  # fmt: skip
    with changing(dsn) as session:
        loaded = store_loads(session, [load], by, replace=True)
        state = state_with(session, "collecting")
        return loaded, name_of(session, state) if state else ""


def store_dataset(session: Session, load: Load) -> None:
    documents(session, RELEASED).put(load.slot, load.model_dump(mode="json"))


def _released(session: Session) -> dict[str, Load]:
    return {slot: Load.model_validate(doc) for slot, doc in documents(session, RELEASED).list_items()}


def received(dsn: str, newest: list[HandedOver]) -> list[views.ReceivedDataset]:
    """`newest`: the newest version of every project, add-on and year."""
    with transaction(dsn) as session:
        in_use, registry = _released(session), read_registry(session)
    found = []
    for handed in newest:
        companies = {row["company_id"] for row in handed.values}
        used = in_use.get(handed.slot)
        found.append(views.ReceivedDataset(
            **handed.head.model_dump(exclude={"version"}), in_use=used.dataset.version if used and used.dataset else None, newest=handed.head.version,
            companies=len(companies), unknown_companies=sum(registry.of_text_id(company).company_id is None for company in companies)))
    return found


# --- the values in use ---


def released_values(session: Session, company_ids: Collection[UUID]) -> list[views.ReleasedValue]:
    return _values_of(session, read_registry(session), {Owner(company_id) for company_id in company_ids})


def values_of_company(dsn: str, company: str) -> list[views.ReleasedValue]:
    """`company`: its id in the registry or an older one."""
    with transaction(dsn) as session:
        registry = read_registry(session)
        return _values_of(session, registry, {registry.of_text_id(company)})


def values_of_portfolio(dsn: str, portfolio_id: str) -> list[views.ReleasedValue]:
    """Of the companies the portfolio holds today."""
    with transaction(dsn) as session:
        held = [s for s in snapshots_in_use(session) if s.kind == "portfolio" and s.holder_id == portfolio_id]
        if not held:
            raise Invalid("Choose a portfolio that has holdings.")
        finder = finder_for(session, held, [])
        return _values_of(session, finder.registry, {s.owner for s in securities_in(held, finder) if s.owner})


def _values_of(session: Session, registry: Registry, owners: set[Owner]) -> list[views.ReleasedValue]:
    return [views.ReleasedValue(project_id=load.dataset.project_id, project=load.dataset.project, version=load.dataset.version, year=load.dataset.year,
                                **_shown(row, owner))
            for load in _released(session).values() if load.dataset
            for row in load.rows if (owner := registry.of_text_id(row["company_id"])) in owners]  # fmt: skip


def _shown(row: dict, owner: Owner) -> dict:
    """Under the company's id of today: the row still has the one of a company merged since."""
    shown = {field: row[field] for field in views.ReleasedValue.model_fields if field in row}
    return {**shown, "company_id": str(owner.company_id)} if owner.company_id else shown
