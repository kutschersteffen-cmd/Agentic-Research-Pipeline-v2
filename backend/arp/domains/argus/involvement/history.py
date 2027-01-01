"""The collections of a company's evidence for one year: the current one, and the ones it replaced."""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel

from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.argus.involvement.collect import KEPT
from arp.domains.argus.involvement.model import Evidence
from arp.domains.argus.involvement.review import NotThere, load

_LARGE = ("blocks", "fits", "searches", "documents", "items", "findings", "dropped_corrections", "activity_hashes")  # not read for the list


class CollectionVersion(BaseModel):
    version: int
    collected_at: str
    current: bool


class StoredCollection(Evidence):
    """A collection with everything in it: documents, texts, answers, passages and items."""

    version: int
    current: bool


def collections(dsn: str, company_id: UUID, year: int | None) -> list[CollectionVersion]:
    """Newest first."""
    evidence, version = load(dsn, company_id, year)
    if evidence is None or version is None:
        return []
    kept = [CollectionVersion(version=int(key.rpartition(":")[2]), collected_at=doc["collected_at"], current=False)
            for key, doc in JsonDocumentRepo(dsn, KEPT).list_items(*_LARGE, company_id=str(company_id), year=str(year))]
    return [CollectionVersion(version=version, collected_at=evidence.collected_at, current=True), *sorted(kept, key=lambda c: -c.version)]


def one_collection(dsn: str, company_id: UUID, year: int | None, version: int) -> StoredCollection:
    evidence, current = load(dsn, company_id, year)
    if evidence and version == current:
        return StoredCollection(**evidence.model_dump(), version=version, current=True)
    kept = JsonDocumentRepo(dsn, KEPT).get(f"{company_id}:{year}:{version}")
    if kept is None:
        raise NotThere("Collection not found")
    return StoredCollection(**kept, version=version, current=False)
