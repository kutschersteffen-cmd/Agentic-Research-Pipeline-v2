from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from arp.schemas.common import CompanyRef, DocType, SourceDocument

_FILED_BY: ContextVar[str | None] = ContextVar("filed_by", default=None)


@contextmanager
def filed_by_day(day: str | None) -> Iterator[None]:
    """Inside, a source that can look up an earlier day (the SEC) gives the newest filing on or before `day` (an ISO date), not the newest one."""
    token = _FILED_BY.set(day)
    try:
        yield
    finally:
        _FILED_BY.reset(token)


def current_filed_by() -> str | None:
    return _FILED_BY.get()


class DocumentSource(ABC):
    """A source that can produce SourceDocuments for a company.

    Implementations: SEC EDGAR (US filings), local file drop (anything the
    discovery crawler or the user placed under data/documents/), and any
    future paid connector (transcripts, AlphaSense, etc).
    """

    name: str = "base"

    @abstractmethod
    async def fetch(self, company: CompanyRef, doc_types: list[DocType] | None = None) -> list[SourceDocument]:
        raise NotImplementedError
