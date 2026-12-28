"""The meetings of the Argus project Proxy USA (spec argus-project-screens, decisions 22 and 23): how far each meeting's
research is, the reasons for deviations from the voting provider, and its release to Proxy Desk.

ARP recommends and never votes. The rules at the top are pure functions on `Line`s; the reads and writes follow."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, time

from sqlalchemy import select
from sqlalchemy.orm import Session

import arp.domains.stewardiq.vds_load as vds_load
import arp.domains.stewardiq.vote_season as vote_season
import arp.domains.stewardiq.vote_shadow as vote_shadow
import arp.domains.stewardiq.vote_store as vote_store
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.models import Company
from arp.db.postgres_models import (
    VoteDocumentModel,
    VoteGovernanceFactModel,
    VoteItemModel,
    VoteMeetingFreezeModel,
    VoteMeetingModel,
    VoteProviderRecommendationModel,
    VoteRecommendationModel,
)
from arp.domains.stewardiq.vote_store import BadFact, NotFound
from arp.domains.stewardiq.vote_workflow import VoteRefused
from arp.stewardship import voting

REASONS = "vote_deviation_reasons"
MIN_REASON = 10
NOT_IN_FILING = "This passage is not in the filing."
BY_A_PERSON = ("override_requested", "approved")  # an evaluation leaves these as they are
STEPS = ("filing", "facts", "recommendation", "compared", "released")


# --- Rules -------------------------------------------------------------------------------------------------------


def _missing_keys(entry: dict) -> list[str]:
    """The fact keys a `missing` entry lacks, from its reason (`key: no grounded fact; key: not known`)."""
    return [part.split(":")[0] for part in entry["reason"].split("; ")] if entry["outcome"] == "missing" else []


@dataclass(frozen=True)
class Line:
    """One item of a meeting: ARP's recommendation (the released one while the meeting is released), what each provider
    says, and the stored reason for a deviation."""

    item: VoteItemModel
    recommendation: dict | None
    providers: dict[str, str]
    reason: dict | None

    @property
    def direction(self) -> str | None:
        return self.recommendation["final_direction"] if self.recommendation else None

    @property
    def open(self) -> bool:
        return self.direction in (None, "refer")

    @property
    def missing(self) -> list[tuple[str, str | None]]:
        """(fact key, director) of the facts the rules lacked for an open item. A decided one, by a rule or by hand, needs no more."""
        if not self.recommendation or not self.open:
            return []
        keys = dict.fromkeys(key for entry in self.recommendation["trace"] for key in _missing_keys(entry))
        director = self.recommendation["director_name"]
        return [(k, director if voting.CATALOGUE[k]["level"] == "director" else None) for k in keys if k in voting.CATALOGUE]

    @property
    def directions(self) -> dict:
        """What a reason was written for; it stops counting once one of them changes."""
        return {"arp": self.direction, "providers": self.providers}

    @property
    def differs(self) -> bool:
        return not self.open and any(_side(p) != _side(self.direction) for p in self.providers.values())

    @property
    def reason_counts(self) -> bool:
        return self.reason is not None and self.reason["directions"] == self.directions

    @property
    def reason_missing(self) -> bool:
        return self.differs and not self.reason_counts


def _side(direction: str | None) -> str | None:
    """`withhold` is how a vote against a director is written under plurality voting."""
    return "against" if direction == "withhold" else direction


def steps(*, read: bool, facts_missing: int, lines: list[Line], released: bool) -> dict[str, str]:
    """Each of the five steps as `done`, `needs_you` or `waiting`: the first one that is not done needs a person, the later
    ones wait. An unread filing waits as well, since it may not be published yet; the comparison waits, and holds nothing
    up, until a provider file covers an item."""
    covered = any(line.providers for line in lines)
    done = {
        "filing": read,
        "facts": facts_missing == 0,
        "recommendation": bool(lines) and not any(line.open for line in lines),
        "compared": covered and not any(line.reason_missing for line in lines),
        "released": released,
    }
    out, blocked = {}, not read
    for step in STEPS:
        skipped = step == "compared" and not covered
        out[step] = "waiting" if skipped or blocked else "done" if done[step] else "needs_you"
        blocked = blocked or (not done[step] and not skipped)
    return {**out, "released": "done"} if released else out


def refuse_release(lines: list[Line]) -> None:
    """M1: a release never holds an open item or a deviation without a reason."""
    if any(line.open for line in lines):
        raise VoteRefused(409, "Decide every item first.")
    if any(line.reason_missing for line in lines):
        raise VoteRefused(409, "Give a reason for every deviation.")


# --- Reading -----------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Research:
    """A meeting with everything the project shows about it."""

    meeting: VoteMeetingModel
    company: str
    lines: list[Line]
    read: bool
    freeze: VoteMeetingFreezeModel | None  # None while the meeting is not released

    def summary(self) -> dict:
        directions = [_side(line.direction) for line in self.lines]
        facts_missing = len({fact for line in self.lines for fact in line.missing}) if self.read else 0
        return {
            "meeting_id": self.meeting.meeting_id, "company_uuid": self.meeting.company_uuid, "company": self.company,
            "meeting_date": vote_store.utc(self.meeting.meeting_date), "cutoff_at": vote_store.utc(self.meeting.cutoff_at),
            "items": len(self.lines), **{side: directions.count(side) for side in ("for", "against", "abstain")},
            "open": sum(line.open for line in self.lines), "facts_missing": facts_missing,
            "not_evaluated": sum(line.recommendation is None for line in self.lines),
            "differs": sum(line.differs for line in self.lines), "reasons_missing": sum(line.reason_missing for line in self.lines),
            "provider_received": any(line.providers for line in self.lines),
            "steps": steps(read=self.read, facts_missing=facts_missing, lines=self.lines, released=self.freeze is not None),
            "released_at": vote_store.utc(self.freeze.frozen_at) if self.freeze else None,
        }  # fmt: skip


def list_meetings(s: Session, dsn: str, company_ids: list[str], days: tuple[date, date], version: int) -> list[dict]:
    """The meetings of these companies from the first to the last day (UTC), by cut-off date, those without one by meeting
    date. `version` is the one of the active voting policy."""
    first, last = (datetime.combine(d, t, UTC) for d, t in zip(days, (time.min, time.max), strict=True))
    held = VoteMeetingModel.meeting_date
    found = _without_twins(list(s.scalars(select(VoteMeetingModel).where(VoteMeetingModel.company_uuid.in_(company_ids), held >= first, held <= last))))
    rows = [r.summary() for r in _research(s, dsn, found, version)]
    return sorted(rows, key=lambda r: ((r["cutoff_at"] or r["meeting_date"]).date(), r["company"], r["meeting_id"]))


def next_meeting(s: Session, dsn: str, company_id: str, today: date, version: int) -> Research | None:
    """The first meeting of the company from `today` on (twins left out), the earliest date first; with its items."""
    first = datetime.combine(today, time.min, UTC)
    found = _without_twins(list(s.scalars(select(VoteMeetingModel).where(VoteMeetingModel.company_uuid == company_id, VoteMeetingModel.meeting_date >= first)
                                          .order_by(VoteMeetingModel.meeting_date, VoteMeetingModel.meeting_id))))
    return _research(s, dsn, found[:1], version)[0] if found else None


def meeting_page(s: Session, dsn: str, company_ids: list[str], meeting_id: str, version: int) -> dict:
    """One meeting with its items, facts and the filing its facts were read from."""
    [research] = _research(s, dsn, [meeting_of(s, company_ids, meeting_id)], version)
    detail = vote_store.meeting_detail(s, meeting_id)
    lines = {line.item.item_id: line for line in research.lines}
    freeze = research.freeze
    return {
        **research.summary(),
        "release": {"version": freeze.version, "released_at": vote_store.utc(freeze.frozen_at), "released_by": freeze.frozen_by} if freeze else None,
        "document": _filing(s, detail["facts"]),
        "facts": detail["facts"],
        "lines": [_line_out(item, lines[item["item_id"]], research.read) for item in detail["items"]],
    }  # fmt: skip


def _line_out(item: dict, line: Line, read: bool) -> dict:
    return {
        "item": {**item, "recommendation": line.recommendation}, "direction": line.direction, "open": line.open,
        "providers": line.providers, "differs": line.differs, "reason_missing": line.reason_missing,
        "reason": {k: line.reason[k] for k in ("text", "by", "at")} if line.reason_counts else None,
        "missing": [{"fact_key": key, "director_name": director} for key, director in (line.missing if read else [])],
    }  # fmt: skip


def _filing(s: Session, facts: list[dict]) -> dict | None:
    """The newest document the meeting's facts were read from."""
    ids = {f["document_id"] for f in facts if f["document_id"]}
    doc = s.scalar(select(VoteDocumentModel).where(VoteDocumentModel.document_id.in_(ids))
                   .order_by(VoteDocumentModel.filed_at.desc().nulls_last(), VoteDocumentModel.document_id).limit(1)) if ids else None  # fmt: skip
    return {k: getattr(doc, k) for k in ("document_id", "title", "form", "filed_at", "source_url")} if doc else None


def _day(meeting: VoteMeetingModel) -> date:
    return meeting.meeting_date.astimezone(UTC).date()


def _without_twins(meetings: list[VoteMeetingModel]) -> list[VoteMeetingModel]:
    """Our own votes are stored as a meeting of their own (`vds`); beside a filed meeting of that ISIN and day it is the same one twice."""
    filed = {(m.isin, _day(m)) for m in meetings if m.source != vds_load.SOURCE and m.isin}
    return [m for m in meetings if m.source != vds_load.SOURCE or (m.isin, _day(m)) not in filed]


def meeting_of(s: Session, company_ids: list[str], meeting_id: str) -> VoteMeetingModel:
    """The meeting, if it is one of these companies."""
    meeting = s.get(VoteMeetingModel, meeting_id)
    if meeting is None or str(meeting.company_uuid) not in company_ids:
        raise NotFound(f"Unknown meeting {meeting_id}")
    return meeting


def meetings_of(s: Session, company_ids: list[str], meeting_ids: list[str]) -> set[str]:
    """Which of these meetings are of these companies."""
    meeting = VoteMeetingModel
    return set(s.scalars(select(meeting.meeting_id).where(meeting.meeting_id.in_(meeting_ids), meeting.company_uuid.in_(company_ids))))


def _research(s: Session, dsn: str, meetings: list[VoteMeetingModel], version: int) -> list[Research]:
    ids = [m.meeting_id for m in meetings]
    names = dict(s.execute(select(Company.id, Company.name).where(Company.id.in_({m.company_uuid for m in meetings}))).all())
    freezes = _releases(s, ids)
    lines = _lines(s, dsn, ids, freezes, version)
    fact = VoteGovernanceFactModel
    read = set(s.scalars(select(fact.meeting_id).where(fact.meeting_id.in_(ids), fact.document_id.is_not(None)).distinct()))
    return [
        Research(meeting=m, company=names[m.company_uuid], lines=lines[m.meeting_id], read=m.meeting_id in read, freeze=freezes.get(m.meeting_id))
        for m in meetings
    ]


def _releases(s: Session, meeting_ids: list[str]) -> dict[str, VoteMeetingFreezeModel]:
    """The freeze of every meeting that is released now; a reopened one is not."""
    freeze = VoteMeetingFreezeModel
    rows = s.scalars(select(freeze).where(freeze.meeting_id.in_(meeting_ids), freeze.reopened_at.is_(None)).order_by(freeze.version))
    return {f.meeting_id: f for f in rows}


def _lines(s: Session, dsn: str, meeting_ids: list[str], freezes: dict[str, VoteMeetingFreezeModel], version: int) -> dict[str, list[Line]]:
    """The items per meeting. M2: a released meeting's directions are those of its snapshot until it is reopened. A recommendation
    of another policy version than the active one does not count until the guidelines are applied again, a person's own does."""
    items = list(s.scalars(select(VoteItemModel).where(VoteItemModel.meeting_id.in_(meeting_ids)).order_by(VoteItemModel.item_id)))
    live = s.scalars(select(VoteRecommendationModel).where(VoteRecommendationModel.meeting_id.in_(meeting_ids)))
    recommendations = {r.item_id: vote_store._row(r) for r in live if r.meeting_id not in freezes and (r.policy_version == version or r.status in BY_A_PERSON)}
    recommendations |= {r["item_id"]: r for f in freezes.values() for r in f.snapshot}
    item_ids = [i.item_id for i in items]
    providers = _provider_directions(s, item_ids)
    reasons = JsonDocumentRepo(dsn, REASONS).get_many(item_ids)
    lines: dict[str, list[Line]] = defaultdict(list)
    for item in items:
        key = item.item_id
        lines[item.meeting_id].append(Line(item, recommendations.get(key), providers.get(key, {}), reasons.get(key)))
    return lines


def _provider_directions(s: Session, item_ids: list[str]) -> dict[str, dict[str, str]]:
    row = VoteProviderRecommendationModel
    out: dict[str, dict[str, str]] = defaultdict(dict)
    for p in s.scalars(select(row).where(row.item_id.in_(item_ids), row.status == "accepted").order_by(row.provider)):
        if p.recommendation in voting.DIRECTIONS:  # `none` is no direction
            out[p.item_id][p.provider] = p.recommendation
    return out


# --- Deciding and releasing --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Policy:
    """The active voting policy."""

    version: int
    content: dict


def add_fact(s: Session, meeting_id: str, fact: dict, policy: Policy, actor: str, role: str) -> dict:
    """Store a fact a person read in the filing and evaluate the meeting again. The rules read only facts whose passage is in
    the document, so any other is refused."""
    row = vote_store.new_fact(s, meeting_id, fact, "manual", actor)
    if not row["grounded"]:
        raise BadFact(NOT_IN_FILING)
    s.flush()
    vote_store.evaluate_meeting(s, meeting_id, policy.content, policy.version, actor, role)
    return row


def keep_reason(s: Session, dsn: str, meeting_id: str, item_id: str, text: str, version: int, actor: str) -> dict:
    """Store why ARP differs from the provider on an item, with the directions it was written for."""
    text = text.strip()
    if len(text) < MIN_REASON:
        raise VoteRefused(422, f"Write a reason of at least {MIN_REASON} characters")
    freezes = _releases(s, [meeting_id])
    line = next((x for x in _lines(s, dsn, [meeting_id], freezes, version)[meeting_id] if x.item.item_id == item_id), None)
    if line is None:
        raise NotFound(f"Unknown item {item_id}")
    vote_season.require_unfrozen(vote_store._row(freezes[meeting_id]) if freezes else None)
    if not line.differs:
        raise VoteRefused(409, "ARP and the provider do not differ on this item.")
    reason = {"text": text, "by": actor, "at": datetime.now(UTC).isoformat(), "directions": line.directions}
    JsonDocumentRepo(dsn, REASONS).put(item_id, reason)
    return {k: reason[k] for k in ("text", "by", "at")}


def release(s: Session, dsn: str, meeting_id: str, version: int, actor: str) -> dict:
    """Freeze the meeting for Proxy Desk once every item is decided and every deviation has a reason."""
    vote_store._lock(s)  # no override between the check and the freeze
    freezes = _releases(s, [meeting_id])
    refuse_release(_lines(s, dsn, [meeting_id], freezes, version)[meeting_id])
    return vote_shadow.freeze(s, meeting_id, actor)
