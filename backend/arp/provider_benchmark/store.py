"""A benchmark is one JSON document (`app_documents`, namespace `benchmarks`); provider values and ARP values stay
in `field_observations`, and a comparison is computed on read (spec provider-benchmark, decision 2)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from arp.core.auth import Principal
from arp.db.json_document_repo import JsonDocumentRepo
from arp.provider_benchmark.mapping import MappingRow
from arp.schemas.common import now_iso

ErrorClass = Literal["arp_wrong", "provider_wrong", "definition", "period_scope"]
Stage = Literal["document", "parsing", "ranking", "extraction", "verification"]


class UploadMetric(BaseModel):
    code: str
    name: str
    data_type: str


class UnmatchedIssuer(BaseModel):
    isin: str | None
    cik: str | None
    lei: str | None
    name: str | None


class Upload(BaseModel):
    file_name: str
    rows: int
    metrics: list[UploadMetric]
    issuers: int
    matched: int
    unmatched: list[UnmatchedIssuer]
    blank_values: int
    collisions: list[str]
    unchanged: bool


class MatchedIssuer(UnmatchedIssuer):
    """A company of the file that the register knows; `company_id` is its UUID as text."""

    company_id: str


class ClassMark(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    error_class: ErrorClass = Field(alias="class")
    stage: Stage | None = None


class BenchmarkOut(BaseModel):
    benchmark_id: str
    name: str
    created_by: str
    created_at: str
    updated_at: str
    provider: str | None = None
    provider_name: str | None = None
    source_slug: str | None = None
    load_id: int | None = None
    upload: Upload | None = None
    schema_id: str | None = None
    draft_id: str | None = None
    mapping: list[MappingRow] = []
    period_ends: list[str] = []
    pass_agreement: float = 0.99
    pass_coverage: float = 0.98


class Benchmark(BenchmarkOut):
    matched: list[MatchedIssuer] = []  # in file order
    flow_ids: list[str] = []  # Argus flows started from this benchmark, oldest first
    classes: dict[str, ClassMark] = {}  # class_key -> the analyst's class


def class_key(run_id: str, company_id: str, provider_code: str, period_end: str) -> str:
    return "|".join((run_id, company_id, provider_code, period_end))


class BenchmarkStore:
    def __init__(self, dsn: str) -> None:
        self._repo = JsonDocumentRepo(dsn, "benchmarks")

    def create(self, name: str, principal: Principal) -> Benchmark:
        now = now_iso()
        bm = Benchmark(benchmark_id=f"bm_{uuid4().hex[:12]}", name=name, created_by=principal.user_id, created_at=now, updated_at=now)
        self._repo.put(bm.benchmark_id, bm.model_dump(mode="json", by_alias=True))
        return bm

    def get(self, benchmark_id: str) -> Benchmark | None:
        payload = self._repo.get(benchmark_id)
        return Benchmark.model_validate(payload) if payload is not None else None

    def list(self) -> list[Benchmark]:
        items = [Benchmark.model_validate(p) for _, p in self._repo.list_items()]
        return sorted(items, key=lambda b: b.updated_at, reverse=True)

    def update(self, benchmark_id: str, change: Callable[[Benchmark], None]) -> Benchmark | None:
        """Applies `change` under the document's lock; None when there is no such benchmark. An exception from
        `change` writes nothing."""
        changed: list[Benchmark] = []

        def apply(payload: dict | None) -> dict:
            if payload is None:
                raise _Missing
            bm = Benchmark.model_validate(payload)
            change(bm)
            bm.updated_at = now_iso()
            changed.append(bm)
            return bm.model_dump(mode="json", by_alias=True)

        try:
            self._repo.update(benchmark_id, apply)
        except _Missing:
            return None
        return changed[-1]

    def delete(self, benchmark_id: str) -> bool:
        return self._repo.delete(benchmark_id)


class _Missing(Exception):
    """Raised inside `JsonDocumentRepo.update` so a missing benchmark rolls back and writes no row."""
