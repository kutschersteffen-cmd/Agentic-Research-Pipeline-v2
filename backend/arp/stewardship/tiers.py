"""Coverage tiers (E1): every issuer in scope gets one of three tiers, with the
rule that decided it stored as its justification.

The rules are a ZEN decision table (``data/house_coverage_policy.graph.json``,
hit policy ``first``), editable in the rule editor like every other policy.

Assignments and bilateral picks are stored append-only in PostgreSQL
(``stw_tier_assignments``; zero ``.jsonl`` writes under Rule R3).
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path

import zen

from arp.schemas.engagement import EngagementRecord, EscalationStage
from arp.stewardship.backtest import _nest
from arp.stewardship.policy_review import load
from arp.stewardship.stores.tiers_store import (
    OLD_TIERS,
    RETIRED_TIER,
    PostgresPickStore,
    PostgresTierStore,
    map_tier,
)
from arp.stewardship.tracking import OPEN

TIERS = ["bilateral", "letter", "monitor"]
TIER_LABELS = {"bilateral": "Bilateral", "letter": "Letter", "monitor": "Monitor"}
REEVALUATE_AFTER = timedelta(days=91)  # quarterly minimum (E1)


def load_graph() -> dict:
    return load("house_coverage_policy.graph.json")


def tier_contexts(sample: dict, records: list[EngagementRecord]) -> list[dict]:
    """One context per issuer: holdings, company flags and engagement history."""
    history: dict[str, dict] = {}
    for r in records:
        open_issues = [i for i in r.issues if i.status in OPEN]
        history[r.company_id] = {
            "open_engagements": len(open_issues),
            "escalated": any(i.escalation_stage != EscalationStage.PRIVATE_ENGAGEMENT for i in open_issues),
        }
    return [
        {
            "issuer_id": i["issuer_id"],
            "name": i["name"],
            "holding": i.get("holding", {}),
            "issuer": {**_nest(i["fields"]), "region": i["region"], "sector": i["sector"]},
            "history": history.get(i["issuer_id"], {"open_engagements": 0, "escalated": False}),
        }
        for i in sample["issuers"]
    ]


def evaluate(graph: dict, contexts: list[dict]) -> list[dict]:
    """The proposed tier per issuer, with the rule that fired and why."""
    content = json.dumps(graph)
    engine = zen.ZenEngine({"loader": lambda _key: content})
    out = []
    for c in contexts:
        result = engine.evaluate("coverage", c)["result"]
        result["tier"] = map_tier(result.get("tier"))
        if result["tier"] not in TIERS:
            raise ValueError(f"Coverage rules returned no valid tier for {c['issuer_id']}: {result}")
        out.append(
            {
                "issuer_id": c["issuer_id"],
                "name": c["name"],
                "tier": result["tier"],
                "rule": result.get("rule"),
                "reason": result.get("reason", ""),
                "inputs": {"holding": c["holding"], "history": c["history"]},
            }
        )
    return out


class TierStore:
    """Append-only Postgres store of confirmed tier assignments."""

    def __init__(self, root: Path | None = None, *, dsn: str | None = None) -> None:
        self.root = root
        self._store = PostgresTierStore(dsn=dsn)

    def all(self) -> list[dict]:
        return self._store.all()

    def lock(self):
        return self._store.lock()

    def latest(self) -> dict[str, dict]:
        return self._store.latest()

    def confirm(self, proposal: dict, decided_by: str) -> dict:
        return self._store.confirm(proposal, decided_by)


class PickStore:
    """Append-only Postgres store of manual bilateral picks and withdrawals."""

    def __init__(self, root: Path | None = None, *, dsn: str | None = None) -> None:
        self.root = root
        self._store = PostgresPickStore(dsn=dsn)

    def standing(self) -> list[dict]:
        return self._store.standing()

    def lock(self):
        return self._store.lock()

    def pick(self, issuer_id: str, reason: str, by: str, universe: set[str]) -> None:
        self._store.pick(issuer_id, reason, by, universe)

    def withdraw(self, issuer_id: str, by: str) -> None:
        self._store.withdraw(issuer_id, by)


def apply_picks(proposals: list[dict], picks: list[dict]) -> list[dict]:
    """A standing pick replaces the rules' proposal for its issuer; a pick outside the proposals makes none."""
    by_issuer = {p["issuer_id"]: p for p in picks}
    return [
        {**p, "tier": "bilateral", "rule": "manual", "reason": f"Picked by {pick['by']}: {pick['reason']}"}
        if (pick := by_issuer.get(p["issuer_id"]))
        else p
        for p in proposals
    ]


def review_tiers(proposals: list[dict], latest: dict[str, dict], now: datetime | None = None) -> dict:
    """Compares proposed tiers with the confirmed ones. A proposal needs a
    person when the issuer has no confirmed tier or its tier would change."""
    now = now or datetime.now(UTC)
    changes = []
    for p in proposals:
        current = latest.get(p["issuer_id"])
        if current is None or current["tier"] != p["tier"]:
            changes.append({**p, "current_tier": current["tier"] if current else None})
    confirmed = [latest[p["issuer_id"]] for p in proposals if p["issuer_id"] in latest]
    oldest = min((datetime.fromisoformat(r["assigned_at"]) for r in confirmed), default=None)
    return {
        "changes": changes,
        "distribution": dict(Counter(r["tier"] for r in confirmed)),
        "confirmed": len(confirmed),
        "in_scope": len(proposals),
        "reevaluation_due": oldest is not None and now - oldest > REEVALUATE_AFTER,
    }


__all__ = [
    "OLD_TIERS",
    "REEVALUATE_AFTER",
    "RETIRED_TIER",
    "TIERS",
    "TIER_LABELS",
    "PickStore",
    "TierStore",
    "apply_picks",
    "evaluate",
    "load_graph",
    "map_tier",
    "review_tiers",
    "tier_contexts",
]
