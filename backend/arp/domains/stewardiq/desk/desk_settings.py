"""The settings of the Engagement Desk (spec `engagement-desk`, slice 4). The same document holds the target paths of the
figures, which have their own version: a change here leaves every other key as it is."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.models import AppDocument
from arp.domains.stewardiq.desk.lists import STALE, DeskError

NAMESPACE, KEY = "engagement_settings", "settings"


class DeskSettings(BaseModel):
    version: int = 0
    no_reply_days: int = Field(60, ge=7, le=365)
    stalled_days: int = Field(180, ge=30, le=730)
    second_reader_reports: bool = True
    engagement_targets: dict[str, Annotated[int, Field(ge=1, le=100_000)]] = Field(default_factory=dict)  # year -> engagements planned

    @field_validator("engagement_targets")
    @classmethod
    def _years(cls, targets: dict[str, int]) -> dict[str, int]:
        if bad := [k for k in targets if not (len(k) == 4 and k.isdigit())]:
            raise ValueError(f"{bad[0]!r} is not a year of four digits")
        return targets


def desk_settings(session: Session) -> DeskSettings:
    document = session.get(AppDocument, (NAMESPACE, KEY))
    return DeskSettings.model_validate(document.payload if document else {})


def change_settings(dsn: str, new: DeskSettings, may_approve: bool) -> DeskSettings:
    """`new.version` is the version the caller saw."""

    def updated(doc: dict | None) -> dict:
        stored = DeskSettings.model_validate(doc or {})
        if new.second_reader_reports != stored.second_reader_reports and not may_approve:
            raise DeskError(403, "Only an approver changes who reads reports.")
        if stored.version != new.version:
            raise DeskError(409, STALE)
        # a request without `engagement_targets` keeps the stored map; one with it replaces the map
        sent = new.model_dump(exclude=set() if "engagement_targets" in new.model_fields_set else {"engagement_targets"})
        return {**(doc or {}), **sent, "version": stored.version + 1}

    return DeskSettings.model_validate(JsonDocumentRepo(dsn, NAMESPACE).update(KEY, updated))
