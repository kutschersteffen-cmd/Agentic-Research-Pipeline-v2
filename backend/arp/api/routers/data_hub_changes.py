"""Data Hub: merging two companies, the list of changes and their undo (spec data-hub, slice 1)."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict

from arp.api.auth import Principal, require_role
from arp.api.deps import settings_dep
from arp.config import Settings
from arp.core.errors import ClientInputError
from arp.db.change_journal import recent
from arp.db.models import DataChange
from arp.db.session import require_dsn, transaction
from arp.domains.data_hub import public as data_hub

router = APIRouter(prefix="/api/data-hub", tags=["data-hub"])


class DataChangeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    change_id: UUID
    kind: str
    title: str
    by_name: str
    at: datetime
    undone_at: datetime | None
    undone_by_name: str | None
    can_undo: bool
    detail: str = ""  # what the title does not say

    @classmethod
    def of(cls, change: DataChange) -> DataChangeOut:
        out = cls.model_validate(change)
        if master := change.payload.get("master"):  # a release that brought a Security Master file
            out.detail = f"Security Master: {master['new']} new, {master['changed']} changed, {master['gone']} gone"
        elif known_by := change.payload.get("drop_known_by"):  # both companies often have the same name
            out.detail = f"Merged entry: {known_by}"
        return out


class MergeIn(BaseModel):
    keep: UUID
    drop: UUID


class MergeMove(BaseModel):
    what: str
    rows: int


class MergePreview(BaseModel):
    moves: list[MergeMove]


@router.post("/companies/merge", response_model=DataChangeOut, status_code=201)
def merge_companies(body: MergeIn, user: Principal = Depends(require_role("analyst")), settings: Settings = Depends(settings_dep)) -> DataChangeOut:
    """Moves everything of `drop` to `keep`. Can be undone."""
    try:
        with transaction(require_dsn(settings)) as session:
            return DataChangeOut.of(data_hub.merge_companies(session, body.keep, body.drop, user))
    except ClientInputError:  # a ValueError too, with a status of its own: a release is being written
        raise
    except ValueError as exc:  # the pair cannot be merged; nothing was changed
        raise HTTPException(422, str(exc)) from None


@router.get("/companies/merge-preview", response_model=MergePreview)
def preview_merge(keep: UUID, drop: UUID, settings: Settings = Depends(settings_dep)) -> MergePreview:
    """What a merge would move. Changes nothing."""
    try:
        with transaction(require_dsn(settings)) as session:
            moves = data_hub.merge_preview(session, keep, drop)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    return MergePreview(moves=[MergeMove(what=what, rows=rows) for what, rows in moves.items()])


@router.get("/changes", response_model=list[DataChangeOut])
def list_changes(
    kind: str | None = None, limit: int = Query(50, ge=1, le=200), before: datetime | None = None,
    settings: Settings = Depends(settings_dep),
) -> list[DataChangeOut]:  # fmt: skip
    """The recorded changes, newest first; `before` is the `at` of the last one shown."""
    with transaction(require_dsn(settings)) as session:
        return [DataChangeOut.of(c) for c in recent(session, kind, limit, before)]


@router.post("/changes/{change_id}/undo", response_model=DataChangeOut)
def undo_change(change_id: UUID, user: Principal = Depends(require_role("analyst")), settings: Settings = Depends(settings_dep)) -> DataChangeOut:
    """Puts back every row the change wrote, or none and says which later changes are in the way."""
    with transaction(require_dsn(settings)) as session:
        return DataChangeOut.of(data_hub.undo_change(session, change_id, user))
