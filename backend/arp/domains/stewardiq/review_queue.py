"""Review Queue (spec stewardiq-stewardos, slice 8): everything that waits for a second person, in one list.

The queue only lists; each item is decided by the route that already decides it (approve a draft, approve or reject
an override, activate a guidelines version, decide a client exception, ratify a triage item). `authors` holds the
ids that may not decide the item, which the page uses to show "Needs an approver other than <id>"."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from arp.db.postgres_models import StwCompanyModel, VoteItemModel, VoteMeetingModel, VoteRecommendationModel
from arp.domains.stewardiq import triage
from arp.domains.stewardiq.vote_store import ballots_waiting
from arp.stewardship.config_store import PolicyStore

GUIDELINES = "voting_guidelines"


def _at(value: str | datetime | None) -> datetime | None:
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    return value.astimezone(UTC) if value else None


def _item(kind: str, ref: str, title: str, company: str | None, staged_by: str | None, staged_at: str | datetime | None,
          authors: list[str], **extra: Any) -> dict:  # fmt: skip
    return {"kind": kind, "ref": ref, "title": title, "company": company, "staged_by": staged_by, "staged_at": _at(staged_at),
            "authors": authors, "mandate_id": None, "category_label": None, **extra}  # fmt: skip


def _drafts(drafts: list[dict]) -> list[dict]:
    return [
        _item("outreach_draft", d["draft_id"], f"{d['type'].capitalize()} on {d['theme']}", d.get("company"), d["created_by"], d["created_at"],
              [h["by"] for h in d["history"] if h["action"] in ("created", "edited")])  # fmt: skip
        for d in drafts
        if d["status"] == "draft"
    ]


def _overrides(s: Session) -> list[dict]:
    rows = s.execute(
        select(VoteRecommendationModel, VoteItemModel, func.coalesce(StwCompanyModel.name, VoteMeetingModel.issuer_name))
        .join(VoteItemModel, VoteItemModel.item_id == VoteRecommendationModel.item_id)
        .join(VoteMeetingModel, VoteMeetingModel.meeting_id == VoteRecommendationModel.meeting_id)
        .outerjoin(StwCompanyModel, StwCompanyModel.company_id == VoteMeetingModel.company_id)
        .where(VoteRecommendationModel.status == "override_requested")
        .order_by(VoteRecommendationModel.updated_at.desc(), VoteRecommendationModel.rec_id)
    )  # fmt: skip
    return [
        _item("vote_override", r.rec_id,
              f"Item {i.item_number} {i.description}: {r.policy_direction} → {r.final_direction}", company, r.override_by,
              r.updated_at, [r.override_by or "", r.evaluated_by])  # fmt: skip
        for r, i, company in rows
    ]


def _guidelines(store: PolicyStore) -> list[dict]:
    active = store.active_version(GUIDELINES)
    activated = {a["version"] for a in store.activations(GUIDELINES)}
    return [
        _item("guideline_version", str(v["version"]), f"Voting guidelines version {v['version']}", None, v["created_by"],
              v["created_at"], [v["created_by"]])  # fmt: skip
        for v in store.versions(GUIDELINES)
        if v["version"] > active and v["version"] not in activated
    ]


def _exceptions(pending: list[dict]) -> list[dict]:
    return [
        _item("client_exception", e["exception_id"], f"{e['exception_type'].replace('_', ' ')} · {e['mandate_label']}", e["company"],
              e["created_by"], e["created_at"], [e["created_by"] or ""], mandate_id=e["client_id"])  # fmt: skip
        for e in pending
    ]


def _words(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _without_category(title: str, label: str) -> str:
    """The title without its leading "<category>: ", which the kind line above it already says."""
    head, sep, rest = title.partition(": ")
    prefix, cat = _words(head), _words(label)
    return rest.strip() if sep and rest.strip() and prefix and (cat in prefix or prefix in cat) else title


def _triage(s: Session) -> list[dict]:
    return [
        _item("triage_item", t["id"], _without_category(t["title"], t["category_label"]), t["issuer_name"], t["proposed_by"], None, [t["proposed_by"] or ""],
              category_label=t["category_label"])  # fmt: skip
        for t in triage.queue(s, "pending")["items"]
    ]


def review_queue(s: Session, *, drafts: list[dict], guidelines: PolicyStore, exceptions: list[dict]) -> dict:
    """Newest `staged_at` first; items without one come last, in source order."""
    items = [*_drafts(drafts), *_overrides(s), *_guidelines(guidelines), *_exceptions(exceptions), *_triage(s)]
    dated = sorted((i for i in items if i["staged_at"]), key=lambda i: i["staged_at"], reverse=True)
    return {"items": [*dated, *(i for i in items if not i["staged_at"])], "ballots": ballots_waiting(s)}
