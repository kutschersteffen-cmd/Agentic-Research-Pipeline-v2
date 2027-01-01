"""The list a run was started with, or "Apply filters" was clicked with: which companies passed the analyst's filters and which did not.
Results and the stages read it, so a company a filter left out stays out until the filter is changed and applied again."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel

from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.rd_lab.theme_builder.store import CompanyScope, builder_key

NAMESPACE = "theme_lab_lists"
LeftOutBy = Literal["region", "sector", "industry_code", "segments", "chain", "no_report"]


class AppliedCompany(BaseModel):
    company_id: str  # the id of its rating, if it has one
    name: str
    has_report: bool | None  # null for a company a filter left out
    left_out_by: LeftOutBy | None


class AppliedList(BaseModel):
    applied_at: str
    scope: CompanyScope
    companies: list[AppliedCompany]

    def left_out(self) -> dict[str, LeftOutBy]:
        return {c.company_id: c.left_out_by for c in self.companies if c.left_out_by}


class AppliedStore:
    def __init__(self, dsn: str) -> None:
        self._repo = JsonDocumentRepo(dsn, NAMESPACE)

    def get(self, taxonomy_id: str, version: int) -> AppliedList | None:
        doc = self._repo.get(builder_key(taxonomy_id, version))
        return AppliedList.model_validate(doc) if doc is not None else None

    def all(self) -> dict[str, AppliedList]:
        return {key: AppliedList.model_validate(doc) for key, doc in self._repo.list_items()}

    def put(self, taxonomy_id: str, version: int, scope: CompanyScope, companies: list[AppliedCompany], *, applied_at: str | None = None) -> None:
        """Keeps the entries of the previous list that a filter left out and that are not in this list's index."""
        previous = self.get(taxonomy_id, version)
        here = {c.company_id for c in companies}
        kept = [c for c in previous.companies if c.left_out_by and c.company_id not in here] if previous else []
        doc = AppliedList(applied_at=applied_at or datetime.now(UTC).isoformat(), scope=scope, companies=[*companies, *kept])
        self._repo.put(builder_key(taxonomy_id, version), doc.model_dump(mode="json"))
