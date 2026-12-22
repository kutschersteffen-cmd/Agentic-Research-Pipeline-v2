"""Sector codes from the security master, kept per issuer and applied over a company whenever it is read."""

from __future__ import annotations

from arp.db.json_document_repo import JsonDocumentRepo
from arp.schemas.common import CompanyRef


class IssuerSectorStore:
    """Per-issuer sector codes `{issuer_id: {column: value}}`, one Postgres `app_documents` row."""

    def __init__(self, dsn: str) -> None:
        self._repo = JsonDocumentRepo(dsn, "issuer_sectors")

    def replace(self, rows: dict[str, dict[str, str]]) -> None:
        self._repo.put("all", rows)

    def get(self, issuer_id: str) -> dict[str, str]:
        return self._all().get(issuer_id, {})

    def rows(self) -> dict[str, dict[str, str]]:
        """Every issuer's sector codes in one read, for callers that apply them to many companies."""
        return self._all()

    def _all(self) -> dict[str, dict[str, str]]:
        return self._repo.get("all") or {}


def apply_master(company: CompanyRef, sectors: IssuerSectorStore) -> CompanyRef:
    """The company with the master's values over its own; matched by `company_id == issuer_id` exactly."""
    row = sectors.get(company.company_id)
    return company.model_copy(update=row) if row else company


def apply_master_all(companies: list[CompanyRef], sectors: IssuerSectorStore | None) -> list[CompanyRef]:
    """`apply_master` over a list with one read of the master instead of one per company."""
    if not sectors:
        return companies
    rows = sectors.rows()
    return [c.model_copy(update=rows[c.company_id]) if rows.get(c.company_id) else c for c in companies]
