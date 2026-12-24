"""Acknowledging a vote gap (spec `company-360`, decision 10): a vote we gave with management while a topic said otherwise is explained,
by a reason a person writes. It stays a record, never a vote: ARP recommends a vote, it never casts one."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from pydantic import BaseModel

from arp.db.postgres_models import StwObjectiveVoteLinkModel
from arp.db.session import transaction
from arp.domains.stewardiq import company_360_votes as votes
from arp.domains.stewardiq.company_stewardship import find_engagement
from arp.domains.stewardiq.desk.engagement_actions import Desk, OptionalText, Text
from arp.domains.stewardiq.desk.engagements import _rows, today, topics_of
from arp.domains.stewardiq.desk.goal_votes import GoalVoteNote, store_note
from arp.domains.stewardiq.desk.lists import DeskError
from arp.domains.stewardiq.project_meetings import next_meeting
from arp.schemas.common import now_iso


class GapIn(BaseModel):
    item_id: Text
    engagement_id: Text
    reason: Text
    next_item_id: OptionalText = None


def acknowledge(desk: Desk, company_uuid: uuid.UUID, body: GapIn, policy_version: int) -> str:
    """Writes the link row that says the vote was reviewed, and a line on the engagement. Order of refusals: 404, 422, 409."""
    with transaction(desk.store.dsn) as session:
        vote = next((v for v in votes.own_votes(session, company_uuid, today().isoformat()) if v.item_id == body.item_id), None)
        if vote is None:
            raise DeskError(404, "Vote not found")
        if find_engagement(session, company_uuid, body.engagement_id) is None:
            raise DeskError(404, "Engagement not found")
        coming = next_meeting(session, desk.store.dsn, str(company_uuid), today(), policy_version)
        if body.next_item_id and body.next_item_id not in {line.item.item_id for line in (coming.lines if coming else [])}:
            raise DeskError(422, "That item is not of the next meeting.")
        facts = votes.facts_for(session, topics_of(session, str(company_uuid)))
        if body.engagement_id not in votes.vote_lines([vote], facts)[0]["gap_engagement_ids"]:
            raise DeskError(409, "This vote is not a gap.")
        in_line = vote.item_id in next(f for f in facts if f.engagement_id == body.engagement_id).checks.get(vote.meeting_id, ())
    with desk.editing(body.engagement_id) as e:
        goal = next(iter(e.active_objectives()), None)
        objective_id = _linking(e.session, body.engagement_id, vote.item_id) or (goal.objective_id if goal else _oldest_objective(e.session, body.engagement_id))
        if objective_id is None and (body.next_item_id or not in_line):
            raise DeskError(409, "Set an objective first.")
        now = datetime.now(UTC)
        if in_line:  # decision 11: the engagement page asks about this vote, so the reason is the note of its line
            store_note(e, vote.meeting_id, GoalVoteNote(answer="reason", text=body.reason, by=desk.by, at=now_iso()))
        else:
            _link(e.session, objective_id, vote.item_id, "historical_context", body.reason, now, replace=True)
        if body.next_item_id:
            _link(e.session, objective_id, body.next_item_id, "alignment_check", body.reason, now, replace=False)
        e.log("vote_gap", "Vote gap reviewed", body.reason)
    return body.item_id


def _linking(session, engagement_id: str, item_id: str) -> str | None:
    """The objective of this engagement that already links the vote, else none."""
    rows = _rows(session, "SELECT l.objective_id FROM stw_objective_vote_links l JOIN stw_objectives o ON o.objective_id = l.objective_id "
                          "WHERE o.engagement_id = :e AND l.vote_item_id = :i ORDER BY o.started_at NULLS LAST, o.objective_id", e=engagement_id, i=item_id)
    return rows[0]["objective_id"] if rows else None


def _oldest_objective(session, engagement_id: str) -> str | None:
    rows = _rows(session, "SELECT objective_id FROM stw_objectives WHERE engagement_id = :e ORDER BY started_at NULLS LAST, objective_id", e=engagement_id)
    return rows[0]["objective_id"] if rows else None


def _link(session, objective_id: str, item_id: str, kind: str, note: str, now: datetime, replace: bool) -> None:
    """One row per pair. The coming item's row is only an alignment check: an older warning or review of the pair stays."""
    row = session.get(StwObjectiveVoteLinkModel, (objective_id, item_id))
    if row is None:
        session.add(StwObjectiveVoteLinkModel(objective_id=objective_id, vote_item_id=item_id, link_type=kind, link_note=note, created_at=now))
    elif replace or row.link_type == "alignment_check":
        row.link_type, row.link_note, row.created_at = kind, note, now
