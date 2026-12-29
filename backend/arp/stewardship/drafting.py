"""Stage 3 drafting: outreach drafts with an interaction type (E6) and a style
check (E8), approved at the checkpoint (stage 5) before anything is sent.

- The tool *proposes* the interaction type from the text and the engagement's
  ladder step (deterministic; no model), and a person can change it.
- Every draft is approved by someone other than its author. Approving a draft
  with open style flags needs a note saying why they stay.
- Marking a draft sent logs it as correspondence on the engagement, with its
  interaction type; an engagement still at `identified` moves to `contacted`.
  Drafts are never edited after approval: edit means back to draft.
- A letter to a company that Legal has to check first (`needs_legal`, decided by the
  caller) is neither approved nor sent without a recorded check of its text.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta

from arp.core.auth import needs_second_person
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
_SENTENCE = re.compile(r"[^.!?\n]+[.!?]*")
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


LEGAL_FIRST = "Legal has to read this letter first."
STALE = "Someone else changed this. Reload and try again."


class DraftConflict(ValueError):
    """The draft is not in the state the action needs, or someone else changed it."""


def pressure_sentences(text: str) -> list[dict]:
    """Every sentence with wording that asks under a consequence, with its place in the text."""
    found = []
    for sentence in _SENTENCE.finditer(text):
        if match := PRESSURE.search(sentence.group(0)):
            start = sentence.end() - len(sentence.group(0).lstrip())
            found.append({"sentence": sentence.group(0).strip(), "match": match.group(0), "start": start, "end": sentence.end()})
    return found


def waits_for_approval(draft: dict) -> bool:
    """One that was sent back waits for its author instead."""
    return draft["status"] == "draft" and not draft.get("sent_back")


class DraftStore:
    """One `app_documents` row per draft (namespace `stewardship_drafts`, key = draft id)."""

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

    def change(self, draft_id: str, version: int | None, apply: Callable[[dict], None]) -> dict:
        """Runs `apply` on the stored draft; an error in it stores nothing. `version` is the one the caller saw, None: not checked."""
        self.get(draft_id)  # KeyError for an unknown one

        def updated(draft: dict | None) -> dict:
            if version is not None and version != draft.get("version", 1):
                raise DraftConflict(STALE)
            apply(draft)
            return draft | {"version": draft.get("version", 1) + 1}

        return self.repo.update(draft_id, updated)


def _log(draft: dict, by: str, action: str, **more: str) -> None:
    draft["history"].append({"at": datetime.now(UTC).isoformat(), "by": by, "action": action, **more})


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
    recipient: str | None = None,
    subject: str | None = None,
    kept: dict[str, str] | None = None,
) -> dict:
    """`kept`: sentence with pressure wording -> why it stays."""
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
            "recipient": recipient,
            "subject": subject,
            "kept": kept or {},
            "legal_check": None,
            "version": 1,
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
    version: int | None = None,
    **details: str | dict[str, str] | None,
) -> dict:
    """Edits what the company reads (an approved draft goes back to draft, and the editor becomes an author) or changes the
    tag (a retag, which the approver may do). `details` are `recipient`, `subject` and `kept`; None leaves one as it is."""
    if not updated_by.strip():
        raise ValueError("An edit needs updated_by")
    seen = store.get(draft_id)
    _, issue = _issue(engagements, seen["company_id"], seen["issue_id"])
    given = {name: value for name, value in details.items() if value is not None}

    def apply(draft: dict) -> None:
        if draft["status"] == "sent":
            raise ValueError("A sent draft cannot change")
        if text is not None:
            proposed, why = propose_interaction_type(text, issue)
            draft |= {
                "text": text,
                "style_flags": check(text, blocklist),
                "proposed_interaction_type": proposed.value,
                "proposed_because": why,
            }
        if text is not None or "subject" in given:
            draft["legal_check"] = None  # it was given for the words before
        draft |= given
        if interaction_type is not None:
            draft["interaction_type"] = interaction_type.value
        edited = text is not None or bool(given)
        if edited or draft["status"] == "approved":  # any change to an approved draft needs a new approval
            draft["status"] = "draft"
            draft.pop("approved_by", None)
        if edited:
            draft["sent_back"] = None
        _log(draft, updated_by, "edited" if edited else "retagged")  # the checkpoint may retag without becoming an author

    return store.change(draft_id, version, apply)


def authors_of(draft: dict) -> list[str]:
    return [h["by"] for h in draft["history"] if h["action"] in ("created", "edited")]


def _refuse_without_legal(draft: dict, needs_legal: bool) -> None:
    if needs_legal and not draft.get("legal_check"):
        raise DraftConflict(LEGAL_FIRST)


def approve(
    store: DraftStore, draft_id: str, approved_by: str, note: str = "", approves_own: bool = False, *,
    seen_text: str | None = None, version: int | None = None, needs_legal: bool = False,
) -> dict:
    """`seen_text` or `version`: what the approver read; DraftConflict when it is another one by now."""
    if not approved_by.strip():
        raise ValueError("Approving needs approved_by")

    def apply(draft: dict) -> None:
        if draft["status"] != "draft":
            raise ValueError(f"Only a draft can be approved (this one is {draft['status']})")
        if seen_text is not None and draft["text"] != seen_text:
            raise DraftConflict("This changed in the meantime. Check it again.")
        if needs_second_person(approved_by, authors_of(draft), approves_own):
            raise ValueError("Four-eyes rule: outreach is approved by someone who did not write or edit it")
        _refuse_without_legal(draft, needs_legal)
        if draft["style_flags"] and not note.strip():
            raise ValueError(
                f"{len(draft['style_flags'])} style flags are open: rewrite, or approve with a note saying why they stay"
            )
        if unexplained_pressure(draft) and not note.strip():
            raise ValueError("A sentence puts pressure on the company: rewrite it, or say why it stays")
        draft |= {"status": "approved", "approved_by": approved_by, "sent_back": None}
        _log(draft, approved_by, "approved", note=note)

    return store.change(draft_id, version, apply)


def unexplained_pressure(draft: dict) -> list[str]:
    """The sentences with pressure wording that nobody gave a reason to keep."""
    return [p["sentence"] for p in pressure_sentences(draft.get("text", "")) if not (draft.get("kept") or {}).get(p["sentence"])]


def reopen(store: DraftStore, draft_id: str, by: str, approved_until: str) -> dict:
    """Takes back `by`'s own approval, given no later than `approved_until`, of a draft that is not sent yet. ValueError when
    anything happened to the draft since."""

    def apply(draft: dict) -> None:
        last = draft["history"][-1]
        if draft["status"] != "approved" or (last["action"], last["by"]) != ("approved", by) or last["at"] > approved_until:
            raise ValueError("The draft changed after this approval")
        draft["status"] = "draft"
        draft.pop("approved_by")
        _log(draft, by, "reopened")

    return store.change(draft_id, None, apply)


def send_back(store: DraftStore, draft_id: str, by: str, reason: str) -> dict:
    """The draft stays one and waits for its author, who sees the reason."""

    def apply(draft: dict) -> None:
        if draft["status"] != "draft":
            raise DraftConflict(f"Only a draft can be sent back (this one is {draft['status']})")
        draft["sent_back"] = {"reason": reason, "by": by}
        _log(draft, by, "sent_back", note=reason)

    return store.change(draft_id, None, apply)


def record_legal_check(store: DraftStore, draft_id: str, version: int | None, legal_check: dict, by: str) -> dict:
    def apply(draft: dict) -> None:
        if draft["status"] == "sent":
            raise DraftConflict("This letter was sent.")
        draft["legal_check"] = legal_check
        _log(draft, by, "legal_check")

    return store.change(draft_id, version, apply)


def mark_sent(
    store: DraftStore, engagements: EngagementStore, draft_id: str, sent_by: str, *,
    sent_on: date | None = None, reply_after_days: int | None = None, needs_legal: bool = False,
) -> dict:
    """Logs the letter as a contact. With `reply_after_days` the next step is to check for a reply."""
    if not sent_by.strip():
        raise ValueError("Sending needs sent_by")
    today = datetime.now(UTC).date()
    day = sent_on or today
    if day > today:
        raise ValueError("The day of sending cannot be in the future")

    def apply(draft: dict) -> None:
        if draft["status"] != "approved":
            raise ValueError("Only an approved draft can be sent")
        _refuse_without_legal(draft, needs_legal)
        _log_sent(engagements, draft, sent_by, day, reply_after_days)
        draft |= {"status": "sent", "sent_on": day.isoformat()}
        _log(draft, sent_by, "sent")

    return store.change(draft_id, None, apply)


def _log_sent(engagements: EngagementStore, draft: dict, sent_by: str, day: date, reply_after_days: int | None) -> None:
    ids = (draft["company_id"], draft["issue_id"])
    with engagements.lock(ids[0]):
        _, issue = _issue(engagements, *ids)
        if not engagements.is_open(*ids):
            raise DraftConflict("This engagement is closed.")
        entry = CorrespondenceEntry(
            type=CorrespondenceType(draft["type"]),
            date=day.isoformat(),
            summary=draft["text"][:2000],
            doc_ref=f"draft:{draft['draft_id']}",
            logged_by=sent_by,
            interaction_type=InteractionType(draft["interaction_type"]),
        )
        title = draft.get("subject") or ("E-mail" if draft["type"] == "email" else "Letter")
        engagements.add_correspondence(
            *ids, entry, participants=draft.get("recipient"), contact={"title": title, "sent_text": draft["text"], "answered": False}
        )
        if issue.milestone_stage == MilestoneStage.IDENTIFIED:
            engagements.set_milestone_stage(
                *ids, MilestoneStage.CONTACTED, reason=f"Outreach sent by {sent_by}.", changed_at=day.isoformat()
            )
        if reply_after_days is not None:
            engagements.set_next_step(*ids, "Check for a reply", day + timedelta(days=reply_after_days))
