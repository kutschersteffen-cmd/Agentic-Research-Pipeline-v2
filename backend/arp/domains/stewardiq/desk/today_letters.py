"""The letters that wait for a person on the page Today (spec `engagement-desk`, slice 6). Read-only."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from typing import Literal, NamedTuple

from arp.db.session import transaction
from arp.domains.stewardiq.desk.campaign_actions import is_second_person
from arp.domains.stewardiq.desk.campaigns import Actor, Campaign, Campaigns
from arp.domains.stewardiq.desk.engagements import OpenEngagement
from arp.domains.stewardiq.desk.legal_gate import needs_of
from arp.domains.stewardiq.rbac import ApprovalRefused, check_approval
from arp.stewardship.drafting import LEGAL_FIRST, DraftStore, authors_of

SentBack = Callable[[list[dict]], dict[str, dict]]  # draft id -> reason, for the drafts that were sent back in the Inbox


class WaitingLetter(NamedTuple):
    kind: Literal["letter", "legal_check"]
    about: OpenEngagement | Campaign
    text: str


def letters_waiting(dsn: str, engagements: Iterable[OpenEngagement], actor: Actor, sent_back: SentBack) -> Iterator[WaitingLetter]:
    """Letters without their legal check, those this person may read as the second one, and their own that were sent back."""
    of = {e.engagement_id: e for e in engagements}
    drafts = [d for d in DraftStore(dsn).list() if d["status"] == "draft" and d["issue_id"] in of]
    with transaction(dsn) as session:
        needs = needs_of(session, [d["issue_id"] for d in drafts])
    returned = sent_back(drafts)
    for draft in drafts:
        if back := draft.get("sent_back") or returned.get(draft["draft_id"]):
            if actor.user_id in authors_of(draft):
                yield WaitingLetter("letter", of[draft["issue_id"]], f"Sent back: {back['reason']}")
        elif needs.get(draft["issue_id"]) == "needed" and not draft.get("legal_check"):
            yield WaitingLetter("legal_check", of[draft["issue_id"]], LEGAL_FIRST)
        elif _may_approve(draft, actor):
            yield WaitingLetter("letter", of[draft["issue_id"]], draft.get("subject") or f"Letter on {draft['theme']}")
    for campaign in Campaigns(dsn).all():
        if campaign.state == "in_review" and is_second_person(campaign, actor):
            yield WaitingLetter("letter", campaign, f"{len(campaign.counted)} letters")
        elif campaign.state == "draft" and campaign.send_back_reason and actor.user_id in campaign.authors:
            yield WaitingLetter("letter", campaign, f"Sent back: {campaign.send_back_reason}")


def _may_approve(draft: dict, actor: Actor) -> bool:
    try:
        check_approval(authors=authors_of(draft), approver_id=actor.user_id, approver_role=actor.role, action="reading", approves_own=actor.approves_own)
    except ApprovalRefused:
        return False
    return True
