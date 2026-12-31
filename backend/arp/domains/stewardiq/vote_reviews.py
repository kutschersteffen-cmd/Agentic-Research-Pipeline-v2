"""What the proxy team thinks of the research and the recommendations (spec proxy-desk, slice 1): a check per fact and a
rating per ballot item. A rating never touches `vote_recommendations`: it only shows where the approach is wrong.

Each item has one document in `app_documents`: `current` (the rating that counts, or None) and `history` (the earlier
ones, oldest first). A rating that names a cause is a correction; its `status` is `new` until it is used once."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import text
from sqlalchemy.orm import Session

from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.postgres_models import VoteGovernanceFactModel, VoteItemModel, VoteRecommendationModel
from arp.domains.stewardiq.vote_builder import entries
from arp.domains.stewardiq.vote_store import NotFound, _meeting
from arp.domains.stewardiq.vote_workflow import OPEN_STATUSES, VoteRefused

RATINGS = "vote_reviews"
FACT_CHECKS = "vote_fact_checks"
MIN_REASON = 10
MAX_MEETINGS = 200  # the newest researched meetings a list or an effect looks at
MAX_LOADABLE = 50
FACT_CAUSES = ("fact_wrong", "fact_missing")
RULE_CAUSES = ("rule_misfit", "rule_missing")
_NEEDS = {"fact_wrong": "fact_id", "fact_missing": "fact_key", "rule_misfit": "rule_id"}


def ratings(dsn: str) -> JsonDocumentRepo:
    return JsonDocumentRepo(dsn, RATINGS)


def fact_checks(dsn: str) -> JsonDocumentRepo:
    return JsonDocumentRepo(dsn, FACT_CHECKS)


# --- Rating an item ----------------------------------------------------------------------------------------------


def new_rating(s: Session, item_id: str, given: dict, actor: str) -> dict:
    """The rating of `given` (`direction`, `cause`, its subject and `reason`), checked against the item's recommendation."""
    if s.get(VoteItemModel, item_id) is None:
        raise NotFound(f"Unknown item {item_id}")
    rec = s.query(VoteRecommendationModel).filter_by(item_id=item_id).one_or_none()
    if rec is None:
        raise VoteRefused(409, "Evaluate the meeting first")
    confirmed = given["cause"] is None and given["direction"] == rec.policy_direction
    if not confirmed:
        given = {**given, "reason": (given["reason"] or "").strip()}
        _check_correction(s, rec, given)
        given |= _named_fact(s, rec, given)
    return {
        **given, "item_id": item_id, "meeting_id": rec.meeting_id, "confirmed": confirmed, "status": None if confirmed else "new",
        "policy_version": rec.policy_version, "policy_direction": rec.policy_direction, "by": actor, "at": datetime.now(UTC).isoformat(),
    }  # fmt: skip


def _check_correction(s: Session, rec: VoteRecommendationModel, given: dict) -> None:
    cause = given["cause"]
    if cause is None:
        raise VoteRefused(422, "Say what was wrong")
    if cause in _NEEDS and not _known_subject(s, rec, cause, given[_NEEDS[cause]]):
        raise VoteRefused(422, "Name the fact or rule that was wrong")
    if len(given["reason"]) < MIN_REASON:
        raise VoteRefused(422, f"Write a reason of at least {MIN_REASON} characters")


def _named_fact(s: Session, rec: VoteRecommendationModel, given: dict) -> dict:
    """The key and the director of the corrected fact: as the wrong fact has them; the item's director for a missing one."""
    if given["cause"] == "fact_wrong":
        fact = s.get_one(VoteGovernanceFactModel, given["fact_id"])
        return {"fact_key": fact.fact_key, "director_name": fact.director_name}
    if given["cause"] == "fact_missing":
        if entries(s)[given["fact_key"]]["level"] != "director":
            return {"director_name": None}
        director = given["director_name"] or rec.director_name
        if not director:
            raise VoteRefused(422, "This fact belongs to one director. Report it on that director's item")
        return {"director_name": director}
    return {}


def _known_subject(s: Session, rec: VoteRecommendationModel, cause: str, subject: str | None) -> bool:
    """Whether the fact belongs to the meeting, the fact key exists or the rule was checked on the item."""
    if not subject:
        return False
    if cause == "fact_wrong":
        fact = s.get(VoteGovernanceFactModel, subject)
        return fact is not None and fact.meeting_id == rec.meeting_id and fact.fact_key in entries(s)
    if cause == "fact_missing":
        return subject in entries(s)
    return any(subject in (t.get("rule_id"), t["issue_id"]) for t in rec.trace)


def _wrong_analyst_fact(s: Session, rating: dict | None) -> VoteGovernanceFactModel | None:
    """The fact a `fact_wrong` rating names when an analyst entered it: such a fact has no filing to search again, so the rating itself stops it."""
    fact = s.get(VoteGovernanceFactModel, rating["fact_id"]) if rating and rating.get("cause") == "fact_wrong" else None
    return fact if fact is not None and fact.source == "analyst" else None


def _release(s: Session, dsn: str, rating: dict | None, item_id: str) -> None:
    """The entered fact a withdrawn or replaced rating called wrong counts again, unless another item's rating still calls it wrong."""
    fact = _wrong_analyst_fact(s, rating)
    if fact is not None and not any(doc["current"] and doc["current"].get("fact_id") == fact.fact_id and doc["current"].get("cause") == "fact_wrong" for key, doc in ratings(dsn).list_items() if key != item_id):
        fact.grounded = True


def rate(s: Session, dsn: str, item_id: str, given: dict, actor: str) -> dict:
    """Save a rating. A value an analyst entered stops counting while a rating calls it wrong, and counts again when that rating goes."""
    before = (ratings(dsn).get(item_id) or {}).get("current")
    rating = new_rating(s, item_id, given, actor)
    keep(dsn, rating)
    _release(s, dsn, before, item_id)
    if new := _wrong_analyst_fact(s, rating):
        new.grounded = False
    return rating


def unrate(s: Session, dsn: str, item_id: str, actor: str) -> None:
    before = (ratings(dsn).get(item_id) or {}).get("current")
    withdraw(dsn, item_id, actor)
    _release(s, dsn, before, item_id)


def keep(dsn: str, rating: dict) -> None:
    """Make `rating` the current one of its item; the one before goes to the history."""

    def update(doc: dict | None) -> dict:
        return {"meeting_id": rating["meeting_id"], "current": rating, "history": _all(doc), "removed": (doc or {}).get("removed", [])}

    ratings(dsn).update(rating["item_id"], update)


def withdraw(dsn: str, item_id: str, actor: str = "unknown") -> None:
    def update(doc: dict | None) -> dict:
        if doc is None or doc["current"] is None:
            raise NotFound(f"Item {item_id} has no rating")
        removed = {"by": actor, "at": datetime.now(UTC).isoformat(), "direction": doc["current"]["direction"]}
        return {**doc, "current": None, "history": _all(doc), "removed": [*doc.get("removed", []), removed]}

    ratings(dsn).update(item_id, update)


def _all(doc: dict | None) -> list[dict]:
    """Every rating of an item, oldest first."""
    if doc is None:
        return []
    return [*doc["history"], *([doc["current"]] if doc["current"] else [])]


# --- Using a correction once -------------------------------------------------------------------------------------


def correction(dsn: str, item_id: str) -> dict:
    current = (ratings(dsn).get(item_id) or {}).get("current")
    if current is None or current["confirmed"]:
        raise NotFound(f"Item {item_id} has no correction")
    return current


def use(dsn: str, item_id: str, status: str, action: Callable[[], None]) -> dict:
    """Move a `new` correction to `status` and run `action`; when `action` refuses, the correction is `new` again."""
    claimed = _set_status(dsn, item_id, "new", status)
    try:
        action()
    except Exception:
        _set_status(dsn, item_id, status, "new")
        raise
    return claimed


def _set_status(dsn: str, item_id: str, expected: str, status: str) -> dict:
    def update(doc: dict | None) -> dict:
        current = (doc or {}).get("current")
        if current is None or current["confirmed"]:
            raise NotFound(f"Item {item_id} has no correction")
        if current["status"] != expected:
            raise VoteRefused(409, "Already used")
        return {**doc, "current": {**current, "status": status}}

    return ratings(dsn).update(item_id, update)["current"]


def set_grounded(s: Session, fact_id: str, grounded: bool) -> bool:
    """Whether rules may use the fact; returns what it was before. A fact that is not grounded decides nothing, and a
    search for missing facts asks for it again."""
    fact = s.get_one(VoteGovernanceFactModel, fact_id)
    before, fact.grounded = fact.grounded, grounded
    return before


# --- Checking a fact ---------------------------------------------------------------------------------------------


def check_fact(s: Session, dsn: str, fact_id: str, verdict: str | None, actor: str) -> None:
    fact = s.get(VoteGovernanceFactModel, fact_id)
    if fact is None:
        raise NotFound(f"Unknown fact {fact_id}")
    check = {"verdict": verdict, "by": actor, "at": datetime.now(UTC).isoformat()}

    def add(old: dict | None) -> dict:
        """The current check, and every check before it in `history` (a check stored before the history existed counts as its first)."""
        earlier = (old or {}).get("history") or ([{k: old[k] for k in check}] if old else [])
        return {"meeting_id": fact.meeting_id, **check, "history": [*earlier, check]}

    fact_checks(dsn).update(fact_id, add, session=s)


# --- Reading -----------------------------------------------------------------------------------------------------


def of_meeting(s: Session, dsn: str, meeting_id: str) -> dict:
    """The ratings by item id and the fact checks by fact id of one meeting."""
    _meeting(s, meeting_id)
    items = [i for (i,) in s.query(VoteItemModel.item_id).filter_by(meeting_id=meeting_id)]
    facts = [f for (f,) in s.query(VoteGovernanceFactModel.fact_id).filter_by(meeting_id=meeting_id)]
    docs = ratings(dsn).get_many(items)
    return {
        "ratings": {i: {**d["current"], "history": d["history"]} for i, d in docs.items() if d["current"]},
        "fact_checks": {k: {x: v[x] for x in ("meeting_id", "verdict", "by", "at")} for k, v in fact_checks(dsn).get_many(facts).items() if v["verdict"] is not None},  # a cleared check stays for the log
    }  # fmt: skip


def corrections(dsn: str) -> list[dict]:
    """The current corrections, newest first."""
    current = [doc["current"] for _, doc in ratings(dsn).list_items() if doc["current"]]
    return sorted((c for c in current if not c["confirmed"]), key=lambda c: c["at"], reverse=True)


# The counts are of the final direction of each item, as the ballot shows it: a person's rating when there is one, else the policy's.
_RESEARCHED = """
SELECT m.meeting_id, COALESCE(c.name, sc.name, m.issuer_name) AS company_name, m.meeting_date,
  (m.meeting_date IS NOT NULL AND timezone('UTC', m.meeting_date)::date < :today) AS held, count(i.item_id) AS items,
  count(*) FILTER (WHERE d.final = 'for') AS for_items,
  count(*) FILTER (WHERE d.final IN ('against', 'withhold')) AS against_items,
  count(*) FILTER (WHERE d.final = 'abstain') AS abstain_items,
  count(*) FILTER (WHERE d.final = 'refer') AS refer_items,
  count(*) FILTER (WHERE jsonb_typeof(a.payload -> 'current') = 'object') AS rated,
  count(*) FILTER (WHERE r.policy_direction <> 'refer' AND r.status = ANY(:unrated_states)
    AND jsonb_typeof(a.payload -> 'current') IS DISTINCT FROM 'object') AS to_confirm
FROM vote_meetings m
LEFT JOIN companies c ON c.id = m.company_uuid
LEFT JOIN stw_companies sc ON sc.company_id = m.company_id
LEFT JOIN vote_items i ON i.meeting_id = m.meeting_id
LEFT JOIN vote_recommendations r ON r.item_id = i.item_id
LEFT JOIN app_documents a ON a.namespace = 'vote_reviews' AND a.doc_key = i.item_id
CROSS JOIN LATERAL (SELECT COALESCE(NULLIF(a.payload -> 'current' ->> 'direction', ''), r.policy_direction) AS final) d
WHERE EXISTS (SELECT 1 FROM vote_governance_facts f WHERE f.meeting_id = m.meeting_id)
GROUP BY m.meeting_id, c.name, sc.name
ORDER BY m.meeting_date DESC NULLS LAST, m.meeting_id
LIMIT :limit
"""


def researched_meetings(s: Session) -> dict:
    """The newest meetings that carry research, and how many meetings we voted at in all."""
    rows = s.execute(text(_RESEARCHED), {"limit": MAX_MEETINGS, "today": datetime.now(UTC).date(), "unrated_states": [x for x in OPEN_STATUSES if x != "override_requested"]}).mappings().all()
    total = s.scalar(text("SELECT count(*) FROM vote_meetings WHERE source = 'vds'"))
    return {"meetings": [dict(r) for r in rows], "total_meetings": total}


# A meeting is stored once per source and share class; the research belongs on our own copy (vds). The index fund's filing is a
# benchmark: its meetings are offered only in a database without own votes.
_LOADABLE = """
SELECT * FROM (
  SELECT DISTINCT ON (m.company_uuid, timezone('UTC', m.meeting_date)::date)
    m.meeting_id, c.name AS company_name, m.meeting_date,
    (SELECT count(*) FROM vote_items i WHERE i.meeting_id = m.meeting_id) AS items,
    bool_or(EXISTS (SELECT 1 FROM vote_governance_facts f WHERE f.meeting_id = m.meeting_id))
      OVER (PARTITION BY m.company_uuid, timezone('UTC', m.meeting_date)::date) AS researched
  FROM vote_meetings m JOIN companies c ON c.id = m.company_uuid
  WHERE EXISTS (SELECT 1 FROM company_identifiers i WHERE i.company_id = c.id AND i.scheme = 'CIK' AND i.valid_to IS NULL)
    AND position(lower(:company) IN lower(c.name)) > 0
    AND (m.source <> 'npx_urth_demo' OR NOT EXISTS (SELECT 1 FROM vote_meetings WHERE source = 'vds'))
  ORDER BY m.company_uuid, timezone('UTC', m.meeting_date)::date, m.source <> 'vds', m.meeting_id
) t WHERE NOT researched AND items > 0
ORDER BY meeting_date DESC NULLS LAST, meeting_id
LIMIT :limit
"""


def loadable_meetings(s: Session, company: str) -> list[dict]:
    """The newest meetings without research whose proxy statement can be fetched: the company files with the SEC (has a CIK)."""
    return [dict(r) for r in s.execute(text(_LOADABLE), {"company": company, "limit": MAX_LOADABLE}).mappings()]


def researched_years(s: Session) -> list[int]:
    """The years (UTC) of the meetings that carry research."""
    return list(s.scalars(text(
        "SELECT DISTINCT extract(year FROM timezone('UTC', meeting_date))::int FROM vote_meetings m WHERE meeting_date IS NOT NULL "
        "AND EXISTS (SELECT 1 FROM vote_governance_facts f WHERE f.meeting_id = m.meeting_id) ORDER BY 1")))  # fmt: skip


def item_lines(s: Session, item_ids: list[str]) -> dict[str, dict]:
    """The text, number, company, day and present recommendation of each item, for the list of corrections."""
    rows = s.execute(text(
        "SELECT i.item_id, i.item_number, i.description, m.meeting_date, COALESCE(c.name, m.issuer_name) AS company_name, "
        "r.policy_direction AS now FROM vote_items i JOIN vote_meetings m USING (meeting_id) "
        "LEFT JOIN stw_companies c ON c.company_id = m.company_id LEFT JOIN vote_recommendations r ON r.item_id = i.item_id "
        "WHERE i.item_id = ANY(:ids)"), {"ids": item_ids}).mappings()  # fmt: skip
    return {r["item_id"]: dict(r) for r in rows}
