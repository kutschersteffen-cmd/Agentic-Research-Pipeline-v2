"""Search-term preview for the schema field editor (spec schema-workbench, slice 6)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from arp.api.deps import settings_dep
from arp.config import Settings
from arp.extraction.preview_hits import preview_hits

router = APIRouter(prefix="/api/extraction", tags=["extraction"])


class PreviewHitsRequest(BaseModel):
    keywords: list[str] = Field(min_length=1, max_length=40)
    company_ids: list[str] = Field(min_length=1, max_length=25, description="Registry company ids (`companies.id`).")
    doc_types: list[str] = []
    exclude: list[str] = Field(default=[], max_length=40, description="Passages containing one of these are left out.")


class HitSample(BaseModel):
    company_id: str
    doc_id: str
    page: int
    text: str


class PreviewHits(BaseModel):
    chunks: int
    excluded: int
    companies_with_hits: int
    companies_without_hits: list[str]
    samples: list[HitSample]


@router.post("/preview-hits")
def post_preview_hits(req: PreviewHitsRequest, settings: Settings = Depends(settings_dep)) -> PreviewHits:
    """How many indexed passages of these companies the search terms hit, with a few samples."""
    return PreviewHits(**preview_hits(settings.postgres_dsn, req.keywords, req.company_ids, req.doc_types, req.exclude))
