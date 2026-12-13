"""Load a voting-advice provider's recommendation file (spec stewardiq-stewardos, amendment A9, slice 1b) into
`vote_provider_recommendations`, for `arp voting load-provider <file>`.

The CSV header is `provider,isin,meeting_date,proposal_text,recommendation`; `meeting_date` is YYYY-MM-DD and
`recommendation` is for, against, abstain, withhold or none. Each row is matched to the meeting of that ISIN on that day
(UTC) and to the item whose description equals `proposal_text` after trimming, collapsing whitespace and casefolding, or
quarantined with a reason. Provider files are licensed data: they are read from a path, never committed."""

from __future__ import annotations

import csv
from collections import defaultdict
from datetime import UTC, date
from pathlib import Path

from sqlalchemy import delete, select

from arp.core.errors import ClientInputError
from arp.db.postgres_models import VoteItemModel, VoteMeetingModel, VoteProviderRecommendationModel
from arp.db.session import transaction
from arp.domains.stewardiq import vote_season

QUARANTINE_REASONS = ("unknown_recommendation", "no_meeting", "several_meetings", "no_item", "several_items")
_HEADER = ("provider", "isin", "meeting_date", "proposal_text", "recommendation")
_RECOMMENDATIONS = {"for", "against", "abstain", "withhold", "none"}


def _key(text: str | None) -> str:
    return " ".join((text or "").split()).casefold()


def _day(value: str) -> date | None:
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None


def _read(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if tuple(reader.fieldnames or ()) != _HEADER:
            raise ClientInputError(f"The header must be {','.join(_HEADER)}")
        rows = [{**r, "line": n} for n, r in enumerate(reader, start=2)]
    if not rows:
        raise ClientInputError("The file has no rows")
    if len({r["provider"].strip() for r in rows}) > 1:
        raise ClientInputError("One provider per file")
    return rows


def _classify(rows: list[dict], s) -> list[dict]:
    """Each row with its `recommendation`, `item_id`, `status` and `reason`."""
    meetings: dict[tuple[str, date], list[str]] = defaultdict(list)
    for meeting_id, isin, when in s.execute(select(VoteMeetingModel.meeting_id, VoteMeetingModel.isin, VoteMeetingModel.meeting_date)
                                            .where(VoteMeetingModel.isin.in_({r["isin"].strip() for r in rows}))):  # fmt: skip
        if when is not None:
            meetings[(isin, when.astimezone(UTC).date())].append(meeting_id)
    items: dict[str, dict[str, list[str]]] = {}
    out = []
    for r in rows:
        recommendation = r["recommendation"].strip().lower()
        found = meetings.get((r["isin"].strip(), _day(r["meeting_date"]) or date.min), [])
        item_ids: list[str] = []
        if len(found) == 1:
            if found[0] not in items:
                items[found[0]] = defaultdict(list)
                for item_id, description in s.execute(select(VoteItemModel.item_id, VoteItemModel.description).where(VoteItemModel.meeting_id == found[0])):
                    items[found[0]][_key(description)].append(item_id)
            item_ids = items[found[0]].get(_key(r["proposal_text"]), [])
        reason = (
            "unknown_recommendation" if recommendation not in _RECOMMENDATIONS else
            "no_meeting" if not found else "several_meetings" if len(found) > 1 else
            "no_item" if not item_ids else "several_items" if len(item_ids) > 1 else None
        )  # fmt: skip
        out.append({**r, "recommendation": None if recommendation == "none" else recommendation, "reason": reason,
                    "status": "accepted" if reason is None else "quarantined", "item_id": item_ids[0] if reason is None else None})  # fmt: skip
    return out


def load_provider(path: Path, dsn: str) -> str:
    """Replace the stored rows of this file; returns the line to print."""
    rows = _read(path)
    provider = rows[0]["provider"].strip()
    with transaction(dsn) as s:
        classified = _classify(rows, s)
        s.execute(delete(VoteProviderRecommendationModel).where(VoteProviderRecommendationModel.file == path.name))
        s.add_all(
            VoteProviderRecommendationModel(
                file=path.name, line=r["line"], provider=provider, isin=r["isin"].strip() or None, meeting_date=_day(r["meeting_date"]),
                proposal_text=r["proposal_text"], recommendation=r["recommendation"], item_id=r["item_id"], status=r["status"], reason=r["reason"],
            )
            for r in classified
        )  # fmt: skip
    by_reason = {reason: sum(r["reason"] == reason for r in classified) for reason in QUARANTINE_REASONS}
    accepted = sum(r["status"] == "accepted" for r in classified)
    return f"provider {provider}: {vote_season.ledger_line(len(classified), accepted, by_reason)}"
