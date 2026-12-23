"""Backtests of guideline versions on past seasons (spec voting-rules-engine, slice 3). It evaluates every item of the
meetings of the chosen years under a version and, for comparison, a baseline version, and writes no recommendation. The
document, its statuses and the activation check are in `arp.stewardship.voting_backtest`."""

from __future__ import annotations

from collections import Counter
from dataclasses import replace

from sqlalchemy import extract, func, select
from sqlalchemy.orm import Session

from arp.db.postgres_models import VoteItemModel, VoteMeetingModel
from arp.db.session import transaction
from arp.domains.stewardiq import vote_season
from arp.domains.stewardiq.vote_report import _meeting_inputs
from arp.domains.stewardiq.vote_shadow import NPX, _filed_votes
from arp.domains.stewardiq.vote_stats import both_sources_stored
from arp.domains.stewardiq.vote_store import NotFound, item_text, utc
from arp.stewardship import voting_backtest, voting_rules
from arp.stewardship.config_store import PolicyStore
from arp.stewardship.npx_load import SOURCE as FILING_SOURCE

MAX_CHANGES = 2000
POLICY = "voting_guidelines"


class BadBacktest(Exception):
    """A backtest request the API refuses (422); the message says why."""


def check_request(dsn: str, body: dict) -> None:
    """Refuse a request with no season, no provider for a provider source, or an unknown version (NotFound)."""
    if not body["seasons"]:
        raise BadBacktest("seasons must name at least one year")
    if body["vote_source"] == "provider" and not body["provider"]:
        raise BadBacktest("vote_source provider needs a provider")
    known = {v["version"] for v in PolicyStore(dsn).versions(POLICY)}
    for version in (body["version"], body["baseline_version"]):
        if version is not None and version not in known:
            raise NotFound(f"Unknown version {version}")


# --- Evaluation --------------------------------------------------------------------------------------------------


def _direction(value: str) -> str:
    """A policy direction `withhold` counts as `against`, like a filed `withhold` does."""
    return "against" if value == "withhold" else value


def evaluate_rows(s: Session, seasons: list[int], content: dict, baseline: dict | None, source: str, provider: str | None) -> list[dict]:
    """One row per item of the meetings whose UTC year is in `seasons`: the direction under `content` and under `baseline`.
    Engagement escalation counts as false for both and the other engagement facts as missing: their past state is not stored.
    A search for missing facts is not used either."""
    year = extract("year", func.timezone("UTC", VoteMeetingModel.meeting_date))
    ours = [VoteMeetingModel.source != FILING_SOURCE] if both_sources_stored(s) else []  # the filing is only compared with
    meetings = s.scalars(select(VoteMeetingModel).where(year.in_(seasons), *ours).order_by(VoteMeetingModel.meeting_id)).all()
    ids = [m.meeting_id for m in meetings]
    votes = _filed_votes(s, ids, source if source == NPX else provider or NPX)
    provider_votes = _filed_votes(s, ids, provider) if provider else None
    rows = []
    for meeting in meetings:
        company, facts, context = _meeting_inputs(s, meeting.meeting_id)
        context = replace(context, escalating=False, missed_commitments=None, months_without_progress=None, not_found=frozenset())
        items = list(s.scalars(select(VoteItemModel).where(VoteItemModel.meeting_id == meeting.meeting_id).order_by(VoteItemModel.item_id)))
        when = utc(meeting.meeting_date)
        for item in items:
            new = voting_rules.evaluate_item(content, item_text(item), facts, context)
            old = voting_rules.evaluate_item(baseline, item_text(item), facts, context) if baseline is not None else None
            trace = new.evaluation.trace
            rows.append({
                "item_id": item.item_id, "meeting_id": meeting.meeting_id, "company": company, "season": when.year,
                "date": when.date().isoformat(), "kind": new.kind, "new": _direction(new.evaluation.direction),
                "old": _direction(old.evaluation.direction) if old else None,
                "rule_ids": voting_rules.deciding_rule_ids(trace, new.evaluation.direction),
                "conflict": voting_rules.conflict_rule_ids(trace),
                "votes": votes.get(item.item_id, []), "provider": None if provider_votes is None else provider_votes.get(item.item_id, []),
            })  # fmt: skip
    return rows


# --- Numbers -----------------------------------------------------------------------------------------------------


def _pct(part: int, whole: int) -> float | None:
    return round(part / whole * 100, 1) if whole else None


def _agreement(rows: list[dict], side: str, votes: str) -> dict:
    counted = vote_season.compare([{"filed": vote_season.compared_value(r[votes]), "policy": r[side], "class": None} for r in rows])
    return {"checked": counted["checked"], "agreement_pct": counted["agreement_pct"]}


def _side(rows: list[dict], side: str, with_provider: bool) -> dict:
    directions = Counter(r[side] for r in rows)
    live = len(rows) - directions["refer"]
    return {
        "items": len(rows), "meetings": len({r["meeting_id"] for r in rows}), "directions": dict(directions),
        "refer_pct": _pct(directions["refer"], len(rows)), "against_pct": _pct(directions["against"], live),
        "vs_votes": _agreement(rows, side, "votes"), "vs_provider": _agreement(rows, side, "provider") if with_provider else None,
    }  # fmt: skip


def _block(rows: list[dict], with_baseline: bool, with_provider: bool) -> dict:
    changed = [r for r in rows if with_baseline and r["old"] != r["new"]]
    changed_ids = {r["item_id"] for r in changed}
    kinds = {}
    for kind in sorted({r["kind"] for r in rows}):
        of_kind = [r for r in rows if r["kind"] == kind]
        kinds[kind] = {"items": len(of_kind), "refer": sum(r["new"] == "refer" for r in of_kind),
                       "against": sum(r["new"] == "against" for r in of_kind), "changed": sum(r["item_id"] in changed_ids for r in of_kind)}  # fmt: skip
    return {
        **_side(rows, "new", with_provider), "changed": len(changed), "changed_companies": len({r["company"] for r in changed}),
        "conflicts": [{"item_id": r["item_id"], "rule_ids": r["conflict"]} for r in rows if r["conflict"]], "by_kind": kinds,
        "baseline": _side(rows, "old", with_provider) if with_baseline else None,
    }  # fmt: skip


def _change_order(row: dict) -> tuple:
    """Changes to or from `against` first, then the newest meeting, then the item id."""
    return ("against" not in (row["old"], row["new"]), -int(row["date"].replace("-", "")), row["item_id"])


def summarise(rows: list[dict], with_baseline: bool, with_provider: bool) -> dict:
    """Per season and in total: the counts, agreement and changes of `rows`; the changed items (at most `MAX_CHANGES`)."""
    seasons = {str(y): _block([r for r in rows if r["season"] == y], with_baseline, with_provider) for y in sorted({r["season"] for r in rows})}
    changed = sorted((r for r in rows if with_baseline and r["old"] != r["new"]), key=_change_order)
    changes = [{"item_id": r["item_id"], "company": r["company"], "season": r["season"], "kind": r["kind"], "from": r["old"], "to": r["new"],
                "rule_ids": r["rule_ids"]} for r in changed[:MAX_CHANGES]]  # fmt: skip
    return {"seasons": seasons, "total": _block(rows, with_baseline, with_provider), "changes": changes, "changes_total": len(changed)}


# --- The job -----------------------------------------------------------------------------------------------------


def run_job(dsn: str, backtest_id: str) -> None:
    """Evaluate the stored request and keep the numbers in its document. A finished backtest is not touched."""
    if not voting_backtest.start(dsn, backtest_id):
        return
    doc = voting_backtest.get(dsn, backtest_id)
    store = PolicyStore(dsn)
    content = store.content(POLICY, doc["version"])
    baseline = store.content(POLICY, doc["baseline_version"]) if doc["baseline_version"] is not None else None
    with transaction(dsn) as s:
        rows = evaluate_rows(s, doc["seasons"], content, baseline, doc["vote_source"], doc["provider"])
    voting_backtest.finish(dsn, backtest_id, summarise(rows, baseline is not None, doc["provider"] is not None))
