"""Split voting per client mandate (spec stewardiq-stewardos, slice 5). A client mandate can vote a position of the
house voting guidelines differently: an adopted client exception of type `voting_override` names the position
(`theme`) and the direction. The house recommendation never changes; this module only reads it and derives what each
mandate would vote. Mandates come from `overlay.client_mandates` (the house excluded), in that order."""

from __future__ import annotations

import csv
import io

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from arp.db.postgres_models import VoteItemModel, VoteMeetingModel, VoteRecommendationModel
from arp.domains.stewardiq.vote_report import _cell, company_name
from arp.domains.stewardiq.vote_store import _item_sort, _meeting

SPLIT_CSV_HEADER = ("company", "meeting_date", "item_number", "mandate", "house_direction", "mandate_direction")

Override = tuple[str, str]  # (position issue id, direction)


def mandate_direction(trace: list[dict], final_direction: str, overrides: list[Override]) -> str:
    """What a mandate votes: the direction of its oldest adopted override whose position was checked (any outcome but
    `skipped`) in the recommendation's trace, else the house direction."""
    checked = {t["issue_id"] for t in trace if t["outcome"] != "skipped"}
    return next((direction for theme, direction in overrides if theme in checked), final_direction)


def _adopted_overrides(s: Session) -> dict[str, list[Override]]:
    rows = s.execute(text(
        "SELECT client_id, theme, vote_direction FROM stw_client_exceptions "
        "WHERE exception_type = 'voting_override' AND decision = 'adopt' AND vote_direction IS NOT NULL ORDER BY created_at, exception_id"))  # fmt: skip
    out: dict[str, list[Override]] = {}
    for client_id, theme, direction in rows:
        out.setdefault(client_id, []).append((theme, direction))
    return out


def _recommendations(s: Session, meeting_id: str | None):
    q = select(VoteRecommendationModel, VoteItemModel).join(
        VoteItemModel, VoteItemModel.item_id == VoteRecommendationModel.item_id
    )
    if meeting_id is not None:
        q = q.where(VoteRecommendationModel.meeting_id == meeting_id)
    return s.execute(q).all()


def _directions(rec: VoteRecommendationModel, mandates: list[dict], overrides: dict[str, list[Override]]) -> dict[str, str]:
    return {
        m["mandate_id"]: mandate_direction(rec.trace, rec.final_direction, overrides.get(m["mandate_id"], [])) for m in mandates
    }


def split(s: Session, mandates: list[dict], meeting_id: str) -> dict:
    """The matrix of one meeting: for each item with a recommendation, the house direction and each mandate's."""
    _meeting(s, meeting_id)
    overrides = _adopted_overrides(s)
    rows = sorted(_recommendations(s, meeting_id), key=lambda r: _item_sort({"item_number": r[1].item_number}))
    items = [{"item_id": item.item_id, "item_number": item.item_number, "house": rec.final_direction, "directions": _directions(rec, mandates, overrides)}
             for rec, item in rows]  # fmt: skip
    return {"mandates": mandates, "items": items}


def split_summary(s: Session, mandates: list[dict]) -> dict:
    """How many recommendations split, over every meeting, and per mandate how many rules it has adopted and how many items they split."""
    overrides = _adopted_overrides(s)
    per_mandate = {m["mandate_id"]: 0 for m in mandates}
    split_items = 0
    for rec, _item in _recommendations(s, None):
        differing = [mid for mid, d in _directions(rec, mandates, overrides).items() if d != rec.final_direction]
        split_items += bool(differing)
        for mid in differing:
            per_mandate[mid] += 1
    return {"split_items": split_items,
            "mandates": [{**m, "voting_overrides": len(overrides.get(m["mandate_id"], [])), "split_items": per_mandate[m["mandate_id"]]} for m in mandates]}  # fmt: skip


def export_csv(s: Session, mandates: list[dict], meeting_id: str) -> str:
    """One row per (item, mandate) whose direction differs from the house, by item number, then mandate order."""
    meeting: VoteMeetingModel = _meeting(s, meeting_id)
    name = company_name(s, meeting)
    day = meeting.meeting_date.date().isoformat() if meeting.meeting_date else ""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(SPLIT_CSV_HEADER)
    for item in split(s, mandates, meeting_id)["items"]:
        for m in mandates:
            direction = item["directions"][m["mandate_id"]]
            if direction != item["house"]:
                writer.writerow([_cell(name), day, item["item_number"] or "", _cell(m["label"]), item["house"], direction])
    return out.getvalue()
