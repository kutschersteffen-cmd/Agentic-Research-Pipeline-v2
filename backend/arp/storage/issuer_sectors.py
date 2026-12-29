"""Sector codes from the security master, kept per issuer and applied over a company whenever it is read."""

from __future__ import annotations

from sqlalchemy.orm import Session

from arp.db.companies import registry_ids
from arp.db.engine import get_engine
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.table_versions import kept
from arp.schemas.common import CompanyRef


class IssuerSectorStore:
    """Per-issuer sector codes `{issuer_id: {column: value}}`, one Postgres `app_documents` row."""

    def __init__(self, dsn: str) -> None:
        self._dsn = dsn
        self._repo = JsonDocumentRepo(dsn, "issuer_sectors")

    def replace(self, rows: dict[str, dict[str, str]]) -> None:
        self._repo.put("all", rows)

    def get(self, issuer_id: str) -> dict[str, str]:
        return self._all().get(issuer_id, {})

    def rows(self) -> dict[str, dict[str, str]]:
        """Every issuer's sector codes in one read, for callers that apply them to many companies."""
        return self._all()

    def by_company(self) -> dict[str, dict[str, str]]:
        """`rows` under the issuer id and under the id of the company it names."""
        return _by_company(self._dsn)

    def _all(self) -> dict[str, dict[str, str]]:
        return self._repo.get("all") or {}


@kept
def _by_company(dsn: str) -> dict[str, dict[str, str]]:
    rows = IssuerSectorStore(dsn).rows()
    with Session(get_engine(dsn)) as session:
        return rows | {str(company): rows[issuer] for issuer, company in registry_ids(session, rows).items()}


def apply_master_all(companies: list[CompanyRef], sectors: IssuerSectorStore | None) -> list[CompanyRef]:
    """The companies with the master's values over their own; matched by the issuer id or the company it names."""
    if not sectors:
        return companies
    rows = sectors.by_company()
    return [c.model_copy(update=rows[c.company_id]) if rows.get(c.company_id) else c for c in companies]
