"""Funds and fund groups of the voting store (spec voting-dashboards, slice B).

A fund is a row of `vote_funds` (`<customer_id>:<FundID>`); its `family_name` is the legal entity. A fund group is a name
and a list of fund ids, kept as one document in `app_documents` and used by passing its ids as the `fund` filter.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.postgres_models import VoteFundModel, VoteMeetingFundModel

GROUPS_NAMESPACE = "vote_fund_groups"
GROUPS_KEY = "groups"


def funds(session: Session) -> list[dict[str, Any]]:
    """Every fund with the number of meetings it held, by name."""
    held = func.count(VoteMeetingFundModel.meeting_id)
    query = (
        select(VoteFundModel.fund_id, VoteFundModel.name, VoteFundModel.family_name, held)
        .outerjoin(VoteMeetingFundModel, VoteMeetingFundModel.fund_id == VoteFundModel.fund_id)
        .group_by(VoteFundModel.fund_id)
        .order_by(VoteFundModel.name, VoteFundModel.fund_id)
    )
    return [{"fund_id": f, "name": n, "legal_entity": e, "meetings": m} for f, n, e, m in session.execute(query)]


def unknown(session: Session, ids: list[str]) -> list[str]:
    """The ids of `ids` that are no fund."""
    if not ids:
        return []
    known = set(session.scalars(select(VoteFundModel.fund_id).where(VoteFundModel.fund_id.in_(ids))))
    return [i for i in dict.fromkeys(ids) if i not in known]


def get_groups(dsn: str) -> list[dict[str, Any]]:
    return (JsonDocumentRepo(dsn, GROUPS_NAMESPACE).get(GROUPS_KEY) or {}).get("groups", [])


def put_groups(dsn: str, groups: list[dict[str, Any]]) -> None:
    JsonDocumentRepo(dsn, GROUPS_NAMESPACE).put(GROUPS_KEY, {"groups": groups})
