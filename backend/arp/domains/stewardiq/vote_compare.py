"""Comparisons of policies (spec proxy-desk, slice 3): every item of the researched meetings under up to five versions of
the voting guidelines, next to our own vote, a provider's recommendation or a fund's filed vote. No recommendation is
written. The document has the statuses of a backtest (`arp.stewardship.voting_backtest`)."""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime

from sqlalchemy import text
from sqlalchemy.orm import Session

from arp.db.session import transaction
from arp.domains.stewardiq import vote_effects, vote_reviews, vote_season, vote_twins
from arp.domains.stewardiq.vote_report import providers
from arp.domains.stewardiq.vote_shadow import NPX, _filed_votes
from arp.domains.stewardiq.vote_store import NotFound
from arp.domains.stewardiq.vote_workflow import VoteRefused
from arp.schemas.common import new_id
from arp.stewardship import voting_backtest
from arp.stewardship.config_store import PolicyStore

NAMESPACE = "vote_comparisons"
POLICY = "voting_guidelines"
MAX_ITEMS = 2000


# --- The request and its document --------------------------------------------------------------------------------


def check_request(s: Session, dsn: str, body: dict) -> dict:
    """The request with its provider filled in; refuses an unknown version and a provider that is not loaded."""
    known = {v["version"] for v in PolicyStore(dsn).versions(POLICY)}
    for version in body["versions"]:
        if version not in known:
            raise NotFound(f"Unknown version {version}")
    return {**body, "versions": list(dict.fromkeys(body["versions"])), "provider": _provider(s, body["provider"]) if body["against"] == "provider" else None}


def _provider(s: Session, named: str | None) -> str:
    loaded = providers(s)
    if not loaded:
        raise VoteRefused(422, "No provider file is loaded")
    if named is None and len(loaded) > 1:
        raise VoteRefused(422, "Name the provider")
    if named is not None and named not in loaded:
        raise NotFound(f"Unknown provider {named}")
    return named or loaded[0]


def create(dsn: str, body: dict, actor: str) -> str:
    comparison_id = new_id("vcmp")
    voting_backtest.repo(dsn, NAMESPACE).put(comparison_id, {
        **body, "comparison_id": comparison_id, "status": "queued", "created_by": actor, "created_at": datetime.now(UTC).isoformat(), "error": None,
    })  # fmt: skip
    return comparison_id


def fail(dsn: str, comparison_id: str, error: str) -> None:
    voting_backtest.fail(dsn, comparison_id, error, NAMESPACE)


def get(dsn: str, comparison_id: str) -> dict:
    doc = voting_backtest.repo(dsn, NAMESPACE).get(comparison_id)
    if doc is None:
        raise NotFound(f"Unknown comparison {comparison_id}")
    return doc


def listed(dsn: str) -> list[dict]:
    """Newest first."""
    docs = [doc for _, doc in voting_backtest.repo(dsn, NAMESPACE).list_items()]
    return sorted(docs, key=lambda d: d["created_at"], reverse=True)


def newest_numbers(done: list[dict], version: int) -> dict | None:
    """The numbers of a version in the newest of these finished comparisons (newest first) that contains it."""
    for doc in done:
        for row in doc["result"]["versions"]:
            if row["version"] == version:
                return {**row, "comparison_id": doc["comparison_id"], "compared_with": doc["against"], "provider": doc["provider"]}
    return None


# --- The job -----------------------------------------------------------------------------------------------------


def run_job(dsn: str, comparison_id: str) -> None:
    """Evaluate the stored request and keep the numbers in its document. A finished comparison is not touched."""
    if not voting_backtest.start(dsn, comparison_id, NAMESPACE):
        return
    asked, store = get(dsn, comparison_id), PolicyStore(dsn)
    contents = {v: store.content(POLICY, v) for v in asked["versions"]}
    corrections = vote_reviews.corrections(dsn) if asked["with_corrections"] else []
    with transaction(dsn) as s:
        cases, left_out = vote_effects.with_corrected_facts(corrections, store.active(POLICY), vote_effects.researched_cases(s))
        votes = compared_votes(s, cases, asked["against"], asked["provider"])
        result = {**summarise(cases, contents, votes), "years": _years(s, cases), "left_out": left_out}
    voting_backtest.finish(dsn, comparison_id, result, NAMESPACE)


def compared_votes(s: Session, cases: list[vote_effects.Case], against: str, provider: str | None) -> dict[str, str | None]:
    """The vote of each item that a policy is compared with; `withhold` counts as `against`."""
    meetings = list(dict.fromkeys(c.meeting_id for c in cases))
    if against == "own":
        votes = {item: [other["own"]] for m in meetings for item, other in vote_twins.others(s, m).items()}
    else:
        votes = _filed_votes(s, meetings, provider if against == "provider" and provider else NPX)
    return {c.item_id: vote_season.compared_value(votes.get(c.item_id, [])) for c in cases}


def _direction(value: str) -> str:
    return "against" if value == "withhold" else value


def summarise(cases: list[vote_effects.Case], contents: dict[int, dict], votes: dict[str, str | None]) -> dict:
    """The counts per version and, for the newest items, each version's direction and the compared vote."""
    directions = {version: [_direction(c.direction(content)) for c in cases] for version, content in contents.items()}
    items = [
        {"item_id": c.item_id, "meeting_id": c.meeting_id, "description": c.description, "company_name": c.company_name,
         "meeting_date": c.context.meeting_date.isoformat() if c.context.meeting_date else None,
         "directions": {str(version): of[n] for version, of in directions.items()}, "vote": votes[c.item_id]}
        for n, c in enumerate(cases[:MAX_ITEMS])
    ]  # fmt: skip
    rows = [_row(version, of, [votes[c.item_id] for c in cases]) for version, of in directions.items()]
    return {"versions": rows, "items": items, "items_total": len(cases)}


def _row(version: int, directions: list[str], votes: list[str | None]) -> dict:
    count = Counter(directions)
    compared = [(d, v) for d, v in zip(directions, votes, strict=True) if d != "refer" and v is not None]
    return {
        "version": version, **{d: count[d] for d in ("for", "against", "abstain", "refer")}, "decided": len(directions) - count["refer"],
        "compared": len(compared), "agree": sum(d == v for d, v in compared),
    }  # fmt: skip


def _years(s: Session, cases: list[vote_effects.Case]) -> list[dict]:
    """Per year the items we voted on and the items with research."""
    own = dict(s.execute(text(
        "SELECT extract(year FROM timezone('UTC', m.meeting_date))::int, count(*) FROM vote_items i JOIN vote_meetings m USING (meeting_id) "
        "WHERE m.source = 'vds' AND m.meeting_date IS NOT NULL GROUP BY 1")).tuples().all())  # fmt: skip
    researched = Counter(c.context.meeting_date.year for c in cases if c.context.meeting_date)
    return [{"year": y, "own_items": own.get(y, 0), "researched_items": researched[y]} for y in sorted({*own, *researched}, reverse=True)]
