"""The Argus datasets in use (spec `data-hub`, decision 27): one version per project, add-on and year, as its release wrote it."""

from __future__ import annotations

from sqlalchemy.orm import Session

from arp.domains.data_hub.states.store import Load, documents

RELEASED = "data_hub_datasets"


def store_dataset(session: Session, load: Load) -> None:
    documents(session, RELEASED).put(load.slot, load.model_dump(mode="json"))


def released_datasets(session: Session) -> list[Load]:
    return [Load.model_validate(doc) for _, doc in documents(session, RELEASED).list_items()]
