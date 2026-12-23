"""Stage 3 drafting: outreach drafts with an interaction type (E6) and a style
check (E8), approved at the checkpoint (stage 5) before anything is sent.

- The tool *proposes* the interaction type from the text and the engagement's
  ladder step (deterministic; no model), and a person can change it.
- Every draft is approved by someone other than its author. Approving a draft
  with open style flags needs a note saying why they stay.
- Marking a draft sent logs it as correspondence on the engagement, with its
  interaction type; an engagement still at `identified` moves to `contacted`.
  Drafts are never edited after approval: edit means back to draft.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import UTC, datetime

from arp.db.json_document_repo import JsonDocumentRepo
from arp.schemas.common import new_id
from arp.schemas.engagement import (
    ESCALATION_ORDER,
    CorrespondenceEntry,
    CorrespondenceType,
    EngagementIssue,
    EscalationStage,
    InteractionType,
    MilestoneStage,
)
from arp.stewardship.style import check
from arp.storage.postgres_engagement_store import PostgresEngagementStore as EngagementStore

# Wording that asks for something under a consequence, or names an escalation lever.
PRESSURE = re.compile(
    r"\b(vote against|voting against|escalat\w*|public(ly)? statement|file (a|an) (shareholder )?resolution|"
    r"co-?file|unless|we expect .{0,60}\bby\b|deadline|consequences?)\b",
    re.IGNORECASE,
)
PRESSURE_STEP = ESCALATION_ORDER.index(EscalationStage.WRITTEN_ESCALATION_TO_BOARD)


def propose_interaction_type(text: str, issue: EngagementIssue) -> tuple[InteractionType, str]:
    """The proposed E6 tag and why. Pressure wording, or an engagement already at
    written escalation to the board or beyond, makes it advocacy/pressure."""
    m = PRESSURE.search(text)
    if m:
        return InteractionType.ADVOCACY_PRESSURE, f"Pressure wording: '{m.group(0)}'"
    if ESCALATION_ORDER.index(issue.escalation_stage) >= PRESSURE_STEP:
        return InteractionType.ADVOCACY_PRESSURE, f"Engagement at {issue.escalation_stage.value.replace('_', ' ')}"
    return InteractionType.INFORMATIONAL, "No pressure wording, engagement below written escalation"


class DraftStore:
    """One `app_documents` row per draft (namespace `stewardship_drafts`, key = draft id; the last save wins)."""

    def __init__(self, dsn: str) -> None:
        self.repo = JsonDocumentRepo(dsn, "stewardship_drafts")

    def get(self, draft_id: str) -> dict:
        if not re.fullmatch(r"drf_[a-z0-9]+", draft_id) or (draft := self.repo.get(draft_id)) is None:
            raise KeyError(draft_id)
        return draft

    def list(self) -> list[dict]:
        return [d for _, d in sorted(self.repo.list_items(), key=lambda kv: (kv[1]["created_at"], kv[0]))]

    def save(self, draft: dict) -> dict:
        if not re.fullmatch(r"drf_[a-z0-9]+", draft["draft_id"]):
            raise KeyError(draft["draft_id"])
        self.repo.put(draft["draft_id"], draft)
        return draft

    def change(self, draft_id: str, how: Callable[[dict], dict]) -> dict:
        """The draft as `how` makes it, read and saved under one lock, so an edit and an approval never overwrite each other."""
        self.get(draft_id)  # KeyError for an unknown id
        return self.repo.update(draft_id, lambda draft: how(draft or {}))


class DraftChanged(ValueError):
    """The text is no longer the one the approver read."""


def _issue(engagements: EngagementStore, company_id: str, issue_id: str):
    record = engagements.get(company_id)
    issue = next((i for i in record.issues if i.issue_id == issue_id), None) if record else None
    if issue is None:
        raise KeyError(f"{company_id}/{issue_id}")
    return record, issue


def create(
    store: DraftStore,
    engagements: EngagementStore,
    blocklist: dict,
    *,
    company_id: str,
    issue_id: str,
    type: CorrespondenceType,
    text: str,
    created_by: str,
    interaction_type: InteractionType | None = None,
) -> dict:
    if not created_by.strip() or not text.strip():
        raise ValueError("A draft needs text and created_by")
    record, issue = _issue(engagements, company_id, issue_id)
    proposed, why = propose_interaction_type(text, issue)
    now = datetime.now(UTC).isoformat()
    return store.save(
        {
            "draft_id": new_id("drf"),
            "company_id": company_id,
            "company": record.name,
            "issue_id": issue_id,
            "theme": issue.theme,
            "type": type.value,
            "text": text,
            "proposed_interaction_type": proposed.value,
            "proposed_because": why,
            "interaction_type": (interaction_type or proposed).value,
            "style_flags": check(text, blocklist),
            "status": "draft",
            "created_by": created_by,
            "created_at": now,
            "history": [{"at": now, "by": created_by, "action": "created"}],
        }
    )


def update(
    store: DraftStore,
    engagements: EngagementStore,
    blocklist: dict,
    draft_id: str,
    *,
    updated_by: str,
    text: str | None = None,
    interaction_type: InteractionType | None = None,
) -> dict:
    """Edits the text (an approved draft goes back to draft, and the editor becomes
    an author) or changes the tag (a retag, which the approver may do)."""
    if not updated_by.strip():
        raise ValueError("An edit needs updated_by")
    found = store.get(draft_id)
    _, issue = _issue(engagements, found["company_id"], found["issue_id"])
    proposal = propose_interaction_type(text, issue) if text is not None else None

    def edit(draft: dict) -> dict:
        if draft["status"] == "sent":
            raise ValueError("A sent draft cannot change")
        if proposal is not None:
            proposed, why = proposal
            draft |= {
                "text": text,
                "style_flags": check(text, blocklist),
                "proposed_interaction_type": proposed.value,
                "proposed_because": why,
            }
        if interaction_type is not None:
            draft["interaction_type"] = interaction_type.value
        if text is not None or draft["status"] == "approved":  # any change to an approved draft needs a new approval
            draft["status"] = "draft"
            draft.pop("approved_by", None)
        action = "edited" if text is not None else "retagged"  # the checkpoint may retag without becoming an author
        draft["history"].append({"at": datetime.now(UTC).isoformat(), "by": updated_by, "action": action})
        return draft

    return store.change(draft_id, edit)


def approve(store: DraftStore, draft_id: str, approved_by: str, note: str = "", approves_own: bool = False, seen_text: str | None = None) -> dict:
    """`seen_text`: the text the approver read (DraftChanged when it is another one by now)."""
    return store.change(draft_id, lambda draft: _approved(draft, approved_by, note, approves_own, seen_text))


def _approved(draft: dict, approved_by: str, note: str, approves_own: bool, seen_text: str | None) -> dict:
    if draft["status"] != "draft":
        raise ValueError(f"Only a draft can be approved (this one is {draft['status']})")
    if not approved_by.strip():
        raise ValueError("Approving needs approved_by")
    if seen_text is not None and draft["text"] != seen_text:
        raise DraftChanged("This changed in the meantime. Check it again.")
    authors = {h["by"].strip().lower() for h in draft["history"] if h["action"] in ("created", "edited")}
    if not approves_own and approved_by.strip().lower() in authors:
        raise ValueError("Four-eyes rule: outreach is approved by someone who did not write or edit it")
    if draft["style_flags"] and not note.strip():
        raise ValueError(
            f"{len(draft['style_flags'])} style flags are open: rewrite, or approve with a note saying why they stay"
        )
    draft |= {"status": "approved", "approved_by": approved_by}
    draft["history"].append({"at": datetime.now(UTC).isoformat(), "by": approved_by, "action": "approved", "note": note})
    return draft


def reopen(store: DraftStore, draft_id: str, by: str, approved_until: str) -> dict:
    """Takes back `by`'s own approval, given no later than `approved_until`, of a draft that is not sent yet. ValueError when
    anything happened to the draft since."""

    def back(draft: dict) -> dict:
        last = draft["history"][-1]
        if draft["status"] != "approved" or (last["action"], last["by"]) != ("approved", by) or last["at"] > approved_until:
            raise ValueError("The draft changed after this approval")
        history = [*draft["history"], {"at": datetime.now(UTC).isoformat(), "by": by, "action": "reopened"}]
        return {k: v for k, v in draft.items() if k != "approved_by"} | {"status": "draft", "history": history}

    return store.change(draft_id, back)


def mark_sent(store: DraftStore, engagements: EngagementStore, draft_id: str, sent_by: str) -> dict:
    if not sent_by.strip():
        raise ValueError("Sending needs sent_by")

    def send(draft: dict) -> dict:
        if draft["status"] != "approved":
            raise ValueError("Only an approved draft can be sent")
        _log_outreach(engagements, draft, sent_by)
        history = [*draft["history"], {"at": datetime.now(UTC).isoformat(), "by": sent_by, "action": "sent"}]
        return draft | {"status": "sent", "history": history}

    return store.change(draft_id, send)


def _log_outreach(engagements: EngagementStore, draft: dict, sent_by: str) -> None:
    _, issue = _issue(engagements, draft["company_id"], draft["issue_id"])
    engagements.add_correspondence(
        draft["company_id"],
        draft["issue_id"],
        CorrespondenceEntry(
            type=CorrespondenceType(draft["type"]),
            summary=draft["text"][:2000],
            doc_ref=f"draft:{draft['draft_id']}",
            logged_by=sent_by,
            interaction_type=InteractionType(draft["interaction_type"]),
        ),
    )
    if issue.milestone_stage == MilestoneStage.IDENTIFIED:
        engagements.set_milestone_stage(
            draft["company_id"], draft["issue_id"], MilestoneStage.CONTACTED, reason=f"Outreach sent by {sent_by}."
        )
