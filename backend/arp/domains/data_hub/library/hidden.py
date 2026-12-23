"""Documents a person took out of the library's lists and search. Nothing is deleted: a hidden document stays readable
behind its values and runs still use it."""

from __future__ import annotations

from sqlalchemy import select

from arp.db import models as m
from arp.db.json_document_repo import JsonDocumentRepo

NAMESPACE = "data_hub_hidden_documents"


def hidden_ids():
    """The hidden document ids as a subquery."""
    return select(m.AppDocument.doc_key).where(m.AppDocument.namespace == NAMESPACE)


def set_hidden(dsn: str, doc_id: str, hidden: bool, by: str) -> None:
    repo = JsonDocumentRepo(dsn, NAMESPACE)
    if hidden:
        repo.put_if_absent(doc_id, {"by": by})
    else:
        repo.delete(doc_id)
