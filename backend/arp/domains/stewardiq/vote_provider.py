"""Load a voting-advice provider's recommendation file (spec stewardiq-stewardos, amendment A9, slice 1b) into
`vote_provider_recommendations`, for `arp voting load-provider <file>`.

The CSV header is `provider,isin,meeting_date,proposal_text,recommendation`; `meeting_date` is YYYY-MM-DD and
`recommendation` is for, against, abstain, withhold or none. Each row is matched to the meeting of that ISIN on that day
(UTC), of two such meetings to the one with research, and to the item whose description equals `proposal_text` after
trimming, collapsing whitespace and casefolding, or quarantined with a reason. Provider files are licensed data: they are read from a path, never committed."""

from __future__ import annotations

import csv
from collections import defaultdict
from datetime import UTC, date
from pathlib import Path

from sqlalchemy import delete, or_, select, tuple_

from arp.core.errors import ClientInputError
from arp.db.postgres_models import VoteGovernanceFactModel, VoteItemModel, VoteMeetingModel, VoteProviderRecommendationModel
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
        try:
            rows = [{**r, "line": n} for n, r in enumerate(reader, start=2)]
        except csv.Error as e:
            raise ClientInputError(f"The file could not be read after line {reader.line_num}: {e}") from None
    if not rows:
        raise ClientInputError("The file has no rows")
    if cut := next((r["line"] for r in rows if any(r[column] is None for column in _HEADER)), None):
        raise ClientInputError(f"Row {cut} has too few columns")
    if len({r["provider"].strip() for r in rows}) > 1:
        raise ClientInputError("One provider per file")
    return rows


def _prefer_researched(meetings: dict[tuple[str, date], list[str]], s) -> None:
    """The same meeting may be stored twice, from our voting platform and from the research: keep the researched one."""
    doubles = [m for ids in meetings.values() if len(ids) > 1 for m in ids]
    researched = set(s.scalars(select(VoteGovernanceFactModel.meeting_id).where(VoteGovernanceFactModel.meeting_id.in_(doubles)))) if doubles else set()
    for key, ids in meetings.items():
        if len(ids) > 1 and len(kept := [m for m in ids if m in researched]) == 1:
            meetings[key] = kept


def _classify(rows: list[dict], s) -> list[dict]:
    """Each row with its `recommendation`, `item_id`, `status` and `reason`."""
    meetings: dict[tuple[str, date], list[str]] = defaultdict(list)
    for meeting_id, isin, when in s.execute(select(VoteMeetingModel.meeting_id, VoteMeetingModel.isin, VoteMeetingModel.meeting_date)
                                            .where(VoteMeetingModel.isin.in_({r["isin"].strip() for r in rows}))):  # fmt: skip
        if when is not None:
            meetings[(isin, when.astimezone(UTC).date())].append(meeting_id)
    _prefer_researched(meetings, s)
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
    """Replace this provider's stored rows for the file's meetings; returns the line to print.

    The row key is `<provider>/<file name>`, so two providers may both ship a `recs_2025.csv`. A corrected file under
    a new name replaces the provider's earlier rows for the same ISIN and meeting date, so an item never carries two
    versions of one provider's recommendation.
    """
    rows = _read(path)
    provider = rows[0]["provider"].strip()
    stored_file = f"{provider}/{path.name}"
    meetings = {(r["isin"].strip(), _day(r["meeting_date"])) for r in rows if r["isin"].strip() and _day(r["meeting_date"])}
    with transaction(dsn) as s:
        classified = _classify(rows, s)
        same = VoteProviderRecommendationModel
        s.execute(delete(same).where(same.provider == provider, or_(same.file == stored_file, tuple_(same.isin, same.meeting_date).in_(meetings))))
        s.add_all(
            VoteProviderRecommendationModel(
                file=stored_file, line=r["line"], provider=provider, isin=r["isin"].strip() or None, meeting_date=_day(r["meeting_date"]),
                proposal_text=r["proposal_text"], recommendation=r["recommendation"], item_id=r["item_id"], status=r["status"], reason=r["reason"],
            )
            for r in classified
        )  # fmt: skip
    by_reason = {reason: sum(r["reason"] == reason for r in classified) for reason in QUARANTINE_REASONS}
    accepted = sum(r["status"] == "accepted" for r in classified)
    return f"provider {provider}: {vote_season.ledger_line(len(classified), accepted, by_reason)}"
