"""The Engagement Desk (spec `engagement-desk`, slice 7): the versions of a case study and whether it may name the company.
The case study itself is `stewardship_case_studies.py`. Reading needs a viewer and changing an analyst, through the
router-level `authorize`."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from arp.api.deps import get_engagement_store
from arp.domains.stewardiq.public import CaseStudies
from arp.storage.postgres_engagement_store import PostgresEngagementStore

router = APIRouter(prefix="/api/engagement/desk/case-studies/{engagement_id}", tags=["engagement"])


class Entry(BaseModel):
    date: str
    text: str
    detail: str | None = None  # of a contact: the first sentence of its summary, empty when it names a person


class Header(BaseModel):
    company: str
    sector: str | None
    theme: str
    pillars: list[str]
    period: str
    status: str


class CaseStudyContent(BaseModel):
    header: Header
    reason: str
    goal: str
    result: str
    next_step: str
    timeline: list[Entry]
    timeline_more: str | None
    figure: dict | None


class CaseStudyVersion(BaseModel):
    version: int
    at: str
    cause: str


class StoredCaseStudy(CaseStudyVersion):
    named: CaseStudyContent
    anonymous: CaseStudyContent


class Naming(BaseModel):
    naming: Literal["named", "anonymous"]


def _service(store: PostgresEngagementStore = Depends(get_engagement_store)) -> Iterator[CaseStudies]:
    try:
        yield CaseStudies(store.dsn, store)
    except LookupError as exc:
        raise HTTPException(404, "Unknown engagement") from exc


@router.get("/versions")
def list_versions(engagement_id: str, service: CaseStudies = Depends(_service)) -> list[CaseStudyVersion]:
    """The oldest first."""
    return service.keep_version(engagement_id)


@router.get("/versions/{version}")
def get_version(engagement_id: str, version: int, service: CaseStudies = Depends(_service)) -> StoredCaseStudy:
    stored = next((v for v in service.keep_version(engagement_id) if v["version"] == version), None)
    if stored is None:
        raise HTTPException(404, "Unknown version")
    return stored


@router.put("/naming")
def set_naming(engagement_id: str, body: Naming, service: CaseStudies = Depends(_service)) -> Naming:
    service.set_naming(engagement_id, body.naming)
    return body
