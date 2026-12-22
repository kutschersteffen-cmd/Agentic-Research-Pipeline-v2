"""Load the committed N-PX vote CSVs (data/voting/npx_urth/) into vote_meetings, vote_items and vote_decisions
with source `npx_urth_demo` (spec "Demo data" step 4). Writes the tables directly, not through intake_votes:
N-PX rows keep the filed vote text and items without a decision. The CSV's `management_recommendation` says whether
the vote went for or against management's recommendation (Form N-PX, item 1(l)), not what management recommended;
`recommendation` turns it into that, and `against_management` then follows the vote-intake rule. The CSV's
for_against_management is not read: it was derived from the same column, read as the recommendation itself.

Every CSV row is also recorded once in `vote_npx_rows` as accepted or quarantined with a reason (shadow season, A7),
so that no row drops out of the count unseen; the meetings, items and decisions written do not change."""

from __future__ import annotations

import csv
import hashlib
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import delete, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from arp.core.errors import ClientInputError
from arp.db import models as m
from arp.db.companies import lookup
from arp.db.company_view import resolve_ref
from arp.db.postgres_models import StwCompanyModel, VoteDecisionModel, VoteItemModel, VoteMeetingModel, VoteNpxRowModel
from arp.db.session import transaction
from arp.schemas.common import new_id
from arp.schemas.vote_ledger import VoteValue, against_management

SOURCE = "npx_urth_demo"
_VOTE = {
    "FOR": VoteValue.FOR, "AGAINST": VoteValue.AGAINST, "ABSTAIN": VoteValue.ABSTAIN, "WITHHOLD": VoteValue.WITHHOLD,
    "DO NOT VOTE": VoteValue.DO_NOT_VOTE, "ONE YEAR": VoteValue.ONE_YEAR, "1 YEAR": VoteValue.ONE_YEAR,
    "TWO YEARS": VoteValue.TWO_YEARS, "2 YEARS": VoteValue.TWO_YEARS, "THREE YEARS": VoteValue.THREE_YEARS,
    "3 YEARS": VoteValue.THREE_YEARS,
}  # fmt: skip
# what management recommended when the vote went against it
_OPPOSITE = {VoteValue.FOR: "against", VoteValue.AGAINST: "for", VoteValue.WITHHOLD: "for"}
_PROPONENT = {"ISSUER": "issuer", "SECURITY HOLDER": "shareholder"}


def _cusip(value: str) -> str | None:
    v = value.strip().upper()
    return v.zfill(9) if v.isdigit() and len(v) < 9 else (v or None)  # spreadsheets drop leading zeros


def _number(value: str) -> float | None:
    return float(value) if value.strip() else None  # "508531.000000" and "508531" are the same number


def _rows(path: Path):
    """(line number, row): the physical line the row starts on, header = line 1."""
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        start = 2
        for row in reader:
            yield start, row
            start = reader.line_num + 1


def recommendation(vote: VoteValue | None, filed: str) -> str | None:
    """What management recommended, from the vote and the filed FOR/AGAINST (for or against its recommendation). None for
    an abstention or a frequency vote: those do not tell which way management leaned."""
    if vote not in _OPPOSITE:
        return None
    return {"FOR": vote.value, "AGAINST": _OPPOSITE[vote]}.get(filed.strip().upper())


QUARANTINE_REASONS = ("no_vote", "unknown_vote", "duplicate_row", "conflicting_votes")


def quarantine_reasons(rows: list[dict]) -> list[str | None]:
    """The quarantine reason of each row (None = accepted), first that applies: no_vote, unknown_vote, duplicate_row
    (identical in every column to an earlier row of the same file), conflicting_votes (the item has rows not yet
    quarantined with different votes: all of them). A row has `file`, `cells` (its CSV values), `item` and `vote`."""
    reasons: list[str | None] = [None] * len(rows)
    seen: set[tuple] = set()
    for i, row in enumerate(rows):
        key = (row["file"], row["cells"])
        if not row["vote"]:
            reasons[i] = "no_vote"
        elif row["vote"] not in _VOTE:
            reasons[i] = "unknown_vote"
        elif key in seen:
            reasons[i] = "duplicate_row"
        seen.add(key)
    votes: dict[str, set[str]] = {}
    for reason, row in zip(reasons, rows, strict=True):
        if reason is None:
            votes.setdefault(row["item"], set()).add(row["vote"])
    return [reason or ("conflicting_votes" if len(votes[row["item"]]) > 1 else None) for reason, row in zip(reasons, rows, strict=True)]


def registry_company(s, isin: str | None, cusip: str | None):
    """The registry company an N-PX meeting names: the one `resolve_ref` finds for its ISIN, else for its CUSIP, a merged-away
    company replaced by its final survivor. None when neither matches."""
    for ref in (isin and f"ISIN:{isin}", cusip and f"CUSIP:{cusip}"):
        uid = ref and resolve_ref(s, ref)
        for _ in range(10):  # a merge chain; the bound stops a cycle
            into = uid and lookup(s, m.IdScheme.MERGED_INTO, str(uid))
            if not into or into == uid:
                break
            uid = into
        if uid:
            return uid
    return None


def link_meetings(dsn: str, apply: bool) -> tuple[int, int]:
    """Set `vote_meetings.company_uuid` on every meeting that has none (`registry_company`); (linked, unlinked meetings seen).
    Writes nothing unless `apply`; a meeting with a `company_uuid` is not touched. Unlike `arp db companies link` this follows
    `MERGED_INTO`, falls back to the CUSIP and changes only `vote_meetings`, never the items or decisions."""
    found: dict = {}
    with transaction(dsn) as s:
        rows = s.execute(select(VoteMeetingModel.meeting_id, VoteMeetingModel.isin, VoteMeetingModel.cusip).where(VoteMeetingModel.company_uuid.is_(None))).all()
        by_company: dict = {}
        for meeting_id, isin, cusip in rows:
            if (isin, cusip) not in found:
                found[isin, cusip] = registry_company(s, isin, cusip)
            if found[isin, cusip]:
                by_company.setdefault(found[isin, cusip], []).append(meeting_id)
        if apply:
            for uid, ids in by_company.items():
                s.execute(update(VoteMeetingModel).where(VoteMeetingModel.meeting_id.in_(ids)).values(company_uuid=uid))
    return sum(len(v) for v in by_company.values()), len(rows)


class _Companies:
    """Registry match (spec: ISIN, else CUSIP). A key is used only when its stw_companies row exists, because
    vote_meetings.company_id is a foreign key to stw_companies and vote rows never create one."""

    def __init__(self, s) -> None:
        self.s = s
        self.stw = {c.lower(): c for c in s.scalars(select(StwCompanyModel.company_id))}
        self.cache: dict[tuple[str | None, str | None], str | None] = {}

    def __call__(self, isin: str | None, cusip: str | None) -> str | None:
        if (isin, cusip) not in self.cache:
            self.cache[isin, cusip] = self._match(isin, cusip)
        return self.cache[isin, cusip]

    def _match(self, isin: str | None, cusip: str | None) -> str | None:
        for ref, own in ((isin and f"ISIN:{isin}", isin and f"isin_{isin}"), (cusip and f"CUSIP:{cusip}", None)):
            uid = ref and resolve_ref(self.s, ref)
            if not uid:
                continue
            universe = self.s.scalars(
                select(m.CompanyIdentifier.value).where(
                    m.CompanyIdentifier.company_id == uid,
                    m.CompanyIdentifier.scheme == m.IdScheme.UNIVERSE,
                    m.CompanyIdentifier.valid_to.is_(None),
                )
            ).all()
            # `isin_<ISIN>` is how intake and seed-demo key companies; the registry stores UNIVERSE values upper-cased
            for key in (own, *universe):
                if key and key.lower() in self.stw:
                    return self.stw[key.lower()]
        return None


def load_npx(directory: Path, dsn: str) -> dict[str, int]:
    """Create the meetings, items and decisions not stored yet; re-running creates nothing and only refreshes a
    meeting's company match, an item's `management_recommendation` and a stored decision. Returns the created counts
    per table."""
    files = sorted(Path(directory).glob("*.csv"))
    if not files:
        raise ClientInputError(f"no .csv files in {directory}")
    meetings: dict[str, dict] = {}
    items: dict[str, dict] = {}
    decisions: dict[str, dict] = {}
    descriptions: dict[str, dict[str, int]] = {}  # meeting key -> description -> 1-based order of first appearance
    ledger: list[dict] = []  # every CSV row, for vote_npx_rows
    for path in files:
        for line, r in _rows(path):
            cusip = _cusip(r["cusip"])
            date = datetime.strptime(r["meeting_date"], "%m/%d/%Y").replace(tzinfo=UTC)
            # no CUSIP (7 Telstra rows in 2024, filed without any id): the issuer name keeps such meetings apart
            mkey = f"{r['accession']}:{cusip or 'name:' + r['issuer_name']}:{date.date().isoformat()}"
            if mkey not in meetings:
                isin = "".join(r["isin"].split()).upper() or None
                meetings[mkey] = {"issuer_name": r["issuer_name"], "isin": isin, "cusip": cusip, "meeting_date": date}
            desc = r["vote_description"]
            # descriptions run to several KB, too long for the (source, external_id) btree index
            ikey = f"{mkey}:{hashlib.sha1(desc.encode()).hexdigest()[:16]}"
            vote = _VOTE.get(r["how_voted"], VoteValue.OTHER) if r["how_voted"] else None
            rec = recommendation(vote, r["management_recommendation"])
            if ikey not in items:
                order = descriptions.setdefault(mkey, {})
                order.setdefault(desc, len(order) + 1)
                items[ikey] = {
                    "meeting": mkey, "item_number": str(order[desc]), "description": desc,
                    "categories": [c.strip() for c in r["vote_categories"].split(";") if c.strip()],
                    "proponent": _PROPONENT.get(r["vote_source"]), "management_recommendation": rec,
                }  # fmt: skip
            elif items[ikey]["management_recommendation"] is None:
                items[ikey]["management_recommendation"] = rec  # split votes: an abstention filed first says nothing
            ext = f"{path.name}:{line}" if r["how_voted"] else None
            ledger.append({"file": path.name, "line": line, "cells": tuple(str(v) for v in r.values()), "item": ikey, "vote": r["how_voted"], "ext": ext})
            if r["how_voted"]:  # an empty vote leaves the item without a decision
                decisions[ext] = {
                    "item": ikey, "vote": vote.value, "vote_label": r["how_voted"], "shares_voted": _number(r["record_shares_voted"]),
                    "against_management": against_management(vote, rec),
                }  # fmt: skip

    created = {"meetings": 0, "items": 0, "decisions": 0}
    with transaction(dsn) as s:
        companies = _Companies(s)
        stored = {e: (pk, c) for e, pk, c in s.execute(select(VoteMeetingModel.external_id, VoteMeetingModel.meeting_id, VoteMeetingModel.company_id).where(VoteMeetingModel.source == SOURCE))}  # fmt: skip
        meeting_ids, new = {}, []
        for ext, v in meetings.items():
            company = companies(v["isin"], v["cusip"])
            if ext in stored:
                meeting_ids[ext], was = stored[ext]
                if was != company:
                    s.execute(
                        update(VoteMeetingModel).where(VoteMeetingModel.meeting_id == meeting_ids[ext]).values(company_id=company)
                    )
                continue
            meeting_ids[ext] = new_id("mtg")
            uuid = registry_company(s, v["isin"], v["cusip"])
            new.append({"meeting_id": meeting_ids[ext], "source": SOURCE, "external_id": ext, "company_id": company, "company_uuid": uuid, **v})
        created["meetings"] = _insert(s, VoteMeetingModel, new)

        item_ids, created["items"] = _store_items(s, items, meeting_ids)

        cols = (VoteDecisionModel.item_id, VoteDecisionModel.vote, VoteDecisionModel.vote_label, VoteDecisionModel.shares_voted, VoteDecisionModel.against_management)
        known = {
            ext: tuple(row)
            for ext, *row in s.execute(select(VoteDecisionModel.external_id, *cols).where(VoteDecisionModel.source == SOURCE)).all()
        }
        # The key is file:line, so an edited CSV shifts lines: the stored row takes whatever the file now says on that line.
        for ext, v in decisions.items():
            fresh = (item_ids[v["item"]], v["vote"], v["vote_label"], v["shares_voted"], v["against_management"])
            if ext in known and known[ext] != fresh:
                s.execute(
                    update(VoteDecisionModel)
                    .where(VoteDecisionModel.source == SOURCE, VoteDecisionModel.external_id == ext)
                    .values(item_id=fresh[0], vote=fresh[1], vote_label=fresh[2], shares_voted=fresh[3], against_management=fresh[4])
                )
        new = [
            {"decision_id": new_id("vote"), "source": SOURCE, "external_id": ext, "item_id": item_ids[v.pop("item")], **v}
            for ext, v in decisions.items()
            if ext not in known
        ]
        created["decisions"] = _insert(s, VoteDecisionModel, new)
        _record_rows(s, ledger)
    return created


def _store_items(s, items: dict[str, dict], meeting_ids: dict[str, str]) -> tuple[dict[str, str], int]:
    """Create the items not stored yet and refresh the `management_recommendation` of the stored ones; item id by key,
    and how many were created."""
    M = VoteItemModel
    stored = {ext: (pk, rec) for ext, pk, rec in s.execute(select(M.external_id, M.item_id, M.management_recommendation).where(M.source == SOURCE))}
    item_ids = {ext: pk for ext, (pk, _) in stored.items()}
    new = []
    for ext, v in items.items():
        if ext not in stored:
            item_ids[ext] = new_id("vitem")
            new.append({"item_id": item_ids[ext], "source": SOURCE, "external_id": ext, "meeting_id": meeting_ids[v.pop("meeting")], **v})
        elif stored[ext][1] != v["management_recommendation"]:
            s.execute(update(M).where(M.item_id == item_ids[ext]).values(management_recommendation=v["management_recommendation"]))
    return item_ids, _insert(s, M, new)


def _record_rows(s, ledger: list[dict]) -> None:
    """Replace the `vote_npx_rows` of every file read by one row per CSV row, so a re-run rewrites the same rows and a
    shorter file leaves no old tail behind."""
    decision_ids = dict(s.execute(select(VoteDecisionModel.external_id, VoteDecisionModel.decision_id).where(VoteDecisionModel.source == SOURCE)).all())
    rows = [
        {"file": r["file"], "line": r["line"], "status": "accepted" if reason is None else "quarantined", "reason": reason,
         "decision_id": decision_ids.get(r["ext"])}
        for r, reason in zip(ledger, quarantine_reasons(ledger), strict=True)
    ]  # fmt: skip
    if not rows:
        return
    s.execute(delete(VoteNpxRowModel).where(VoteNpxRowModel.file.in_({r["file"] for r in rows})))
    stmt = pg_insert(VoteNpxRowModel)
    s.execute(stmt.on_conflict_do_update(index_elements=["file", "line"], set_={c: stmt.excluded[c] for c in ("status", "reason", "decision_id")}), rows)


def _insert(s, model, rows: list[dict]) -> int:
    if rows:
        s.execute(insert(model), rows)
    return len(rows)
