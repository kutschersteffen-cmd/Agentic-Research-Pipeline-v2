"""The log of Proxy Desk (spec proxy-desk-rules-builder, slice 3): who did what and when, put together on every read from what the
documents and tables keep. Nothing here writes."""

from __future__ import annotations

import base64
import json
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.postgres_models import (
    VoteItemModel,
    VoteMeetingFreezeModel,
    VoteMeetingModel,
    VoteRecommendationEventModel,
    VoteRecommendationModel,
)
from arp.domains.stewardiq import vote_builder, vote_context, vote_filings, vote_reviews, vote_views
from arp.stewardship import voting_policies
from arp.stewardship.config_store import PolicyStore

MAX = 500


def _iso(value: datetime | str | None) -> str:
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat()
    return value or ""


class _Entries:
    def __init__(self, s: Session) -> None:
        self.s, self.rows, self.names = s, [], {}

    def company(self, meeting_id: str | None) -> str | None:
        if meeting_id is None:
            return None
        if meeting_id not in self.names:
            meeting = self.s.get(VoteMeetingModel, meeting_id)
            self.names[meeting_id] = vote_views.company_of(self.s, meeting)["company"] if meeting else None
        return self.names[meeting_id]

    def item(self, item_id: str) -> str:
        """`Item 3, Elect director A. Smith`: what a person reads in place of the item's id."""
        item = self.s.get(VoteItemModel, item_id)
        parts = [f"Item {item.item_number}" if item and item.item_number else None, item.description if item else None]
        return ", ".join(p for p in parts if p) or "Item"

    def add(self, at: datetime | str | None, by: str | None, action: str, meeting_id: str | None, detail: str, key: str) -> None:
        self.rows.append({"at": _iso(at), "by": by or "", "action": action, "company": self.company(meeting_id), "detail": detail, "_id": f"{action}:{key}"})


def _filings(e: _Entries, dsn: str) -> None:
    for doc in vote_filings.logs(dsn):
        if doc["status"] in ("done", "failed") and doc.get("finished_at"):
            forms = ", ".join(d["form"] for d in doc["documents"]) or "no documents"
            e.add(doc["finished_at"], doc["started_by"], "FILINGS_LOADED", doc["meeting_id"], f"Filings loaded: {forms}" if doc["status"] == "done" else f"Loading filings failed: {doc['error']}", doc["meeting_id"])
    for meeting_id, doc in JsonDocumentRepo(dsn, vote_filings.LATER).list_items():
        forms = {f["accession"]: f["form"] for f in doc["filings"]}
        for n, h in enumerate(h for h in doc["history"] if h["action"] in ("checked", "unchecked")):
            word = "read" if h["action"] == "checked" else "not read"
            e.add(h["at"], h["by"], "FILING_CHECKED", meeting_id, f"{forms.get(h['accession'], 'Filing')} {h['accession']} marked as {word}", f"{meeting_id}:{n}")


def _evaluations(e: _Entries) -> None:
    """One entry for the evaluation of a meeting that stored something: the events that share a meeting, a person and a time."""
    q = (select(VoteRecommendationModel.meeting_id, VoteRecommendationEventModel.actor, VoteRecommendationEventModel.at)
         .join(VoteRecommendationEventModel, VoteRecommendationEventModel.rec_id == VoteRecommendationModel.rec_id).where(VoteRecommendationEventModel.action == "evaluate"))  # fmt: skip
    seen: dict[tuple, int] = {}
    for meeting_id, actor, at in e.s.execute(q):
        seen[(meeting_id, actor, at)] = seen.get((meeting_id, actor, at), 0) + 1
    for (meeting_id, actor, at), n in seen.items():
        e.add(at, actor, "EVALUATED", meeting_id, f"Evaluated; {n} recommendation{'s' if n != 1 else ''} changed", f"{meeting_id}:{at.isoformat()}")


def _ratings(e: _Entries, dsn: str) -> None:
    for item_id, doc in vote_reviews.ratings(dsn).list_items():
        for r in vote_reviews._all(doc):
            e.add(r["at"], r["by"], "RATED", doc["meeting_id"], f"{e.item(item_id)}: {r['direction']}" + (f". {r['reason']}" if r.get("reason") else ""), f"{item_id}:{r['at']}")
        for n, r in enumerate(doc.get("removed", [])):
            e.add(r["at"], r["by"], "RATING_REMOVED", doc["meeting_id"], f"{e.item(item_id)}: the rating was withdrawn (it said {r['direction']})", f"{item_id}:{n}:{r['at']}")
    for fact_id, doc in vote_reviews.fact_checks(dsn).list_items():
        for n, h in enumerate(doc.get("history") or [doc]):  # a check stored before the history existed is one entry
            e.add(h["at"], h["by"], "FACT_CHECKED", doc["meeting_id"], f"Fact {fact_id} marked as {h['verdict'] or 'cleared'}", f"{fact_id}:{n}")


def _entered(e: _Entries, dsn: str) -> None:
    for meeting_id, doc in JsonDocumentRepo(dsn, vote_builder.VALUES).list_items():
        for n, h in enumerate(doc["history"]):
            who = f" for {h['director']}" if h.get("director") else ""
            e.add(h["at"], h["by"], "VALUE_ENTERED", meeting_id, f"{h['name']}{who} {h['action']}", f"{meeting_id}:{n}")
    for meeting_id, doc in JsonDocumentRepo(dsn, vote_context.COMMITTEES).list_items():
        for n, h in enumerate(doc.get("history", [])):
            e.add(h["at"], h["by"], "COMMITTEES_ENTERED", meeting_id, f"{h['count']} committee{'s' if h['count'] != 1 else ''} entered", f"{meeting_id}:{n}")
    for key, doc in JsonDocumentRepo(dsn, vote_builder.CRITERIA).list_items():
        name = doc["definition"]["name"]
        for n, h in enumerate(doc.get("history", [])):
            e.add(h["at"], h["by"], "CRITERION", None, f"Criterion {name} {h['action']}", f"{key}:{n}")


def _policies(e: _Entries, dsn: str) -> None:
    store = PolicyStore(dsn)
    names = store.names(vote_builder.POLICY)
    for v in store.versions(vote_builder.POLICY):
        if v["version"]:
            name = names.get(v["version"], voting_policies.HOUSE)
            e.add(v["created_at"], v["created_by"], "POLICY", None, f"{name}, version {v['version']} saved", f"v{v['version']}")
    for a in store.activations(vote_builder.POLICY):
        e.add(a["approved_at"], a["approved_by"], "POLICY", None, f"{names.get(a['version'], voting_policies.HOUSE)}, version {a['version']} activated", f"a{a['version']}:{a['approved_at']}")
    for key, doc in JsonDocumentRepo(dsn, voting_policies.RELEASES).list_items():
        e.add(doc["at"], doc["by"], "POLICY", None, f"{names.get(int(key), voting_policies.HOUSE)}, version {key} sent for release", f"r{key}")
    for name, doc in JsonDocumentRepo(dsn, voting_policies.HIDDEN).list_items():
        for n, h in enumerate(doc.get("history", [])):
            e.add(h["at"], h["by"], "POLICY", None, f"{doc['name']} {h['action']}", f"{name}:{n}")


def _freezes(e: _Entries) -> None:
    for f in e.s.scalars(select(VoteMeetingFreezeModel)):
        e.add(f.frozen_at, f.frozen_by, "FROZEN", f.meeting_id, f"Frozen as version {f.version}", f"{f.meeting_id}:{f.version}")


def _decode(cursor: str) -> tuple[str, str]:
    """The (time, id) of the entry a page ended with; ValueError when the cursor is not one we handed out."""
    try:
        at, entry_id = json.loads(base64.urlsafe_b64decode(cursor))
    except (ValueError, TypeError):
        raise ValueError("Unknown cursor") from None
    if not isinstance(at, str) or not isinstance(entry_id, str):
        raise ValueError("Unknown cursor")
    return at, entry_id


def _cursor(entry: dict) -> str:
    return base64.urlsafe_b64encode(json.dumps([entry["at"], entry["_id"]]).encode()).decode()


def entries(s: Session, dsn: str, company: str | None, limit: int, before: str | None) -> dict:
    """The newest `limit` entries (of the companies whose name holds `company`) older than the cursor `before`; `next` is None on the last page."""
    e = _Entries(s)
    _filings(e, dsn)
    _evaluations(e)
    _ratings(e, dsn)
    _entered(e, dsn)
    _policies(e, dsn)
    _freezes(e)
    rows = sorted(e.rows, key=lambda r: (r["at"], r["_id"]), reverse=True)
    if company:
        rows = [r for r in rows if r["company"] and company.casefold() in r["company"].casefold()]
    if before:
        last = _decode(before)
        rows = [r for r in rows if (r["at"], r["_id"]) < last]
    page = rows[: max(1, min(limit, MAX))]
    more = len(rows) > len(page)
    return {"entries": [{k: v for k, v in r.items() if k != "_id"} for r in page], "next": _cursor(page[-1]) if more else None}
