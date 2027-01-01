"""Reference tables of Design Studio (spec rule-core, "Reference tables")."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, status

from arp.api.auth import Principal, require_role
from arp.domains.transition import public as transition
from arp.domains.transition.public import ReleaseTable, SaveTable, TableBody, TableList, TableView

Analyst = Annotated[Principal, Depends(require_role("analyst"))]
router = APIRouter(prefix="/api/reference-tables", tags=["design-studio"])


@router.get("")
def list_tables() -> TableList:
    return transition.list_tables()


@router.post("", status_code=status.HTTP_201_CREATED)
def create_table(body: TableBody, _: Analyst) -> TableView:
    return transition.create_table(body)


@router.get("/{table_id}")
def get_table(table_id: str) -> TableView:
    return transition.get_table(table_id)


@router.put("/{table_id}/draft")
def save_draft(table_id: str, request: SaveTable, _: Analyst) -> TableView | None:
    return transition.save_table_draft(table_id, request.rev, request.body)


@router.post("/{table_id}/release")
def release_table(table_id: str, request: ReleaseTable, user: Analyst) -> TableView:
    return transition.release_table(table_id, request.rev, user.name)
