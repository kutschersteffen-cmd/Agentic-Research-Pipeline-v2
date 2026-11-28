"""Versioned house stewardship configs with four-eyes activation:
- `priority_weights` (Selection Workbench priority scoring)
- `phrase_blocklist` (Outreach Drafting E8 style check)
- `monitoring_rules` (ESG portfolio monitoring triggers)

Stored under `<stewardship_root>/policies/<policy_id>/vN.json` + `activations.jsonl`.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from pathlib import Path

from arp.stewardship import monitoring, style
from arp.stewardship.style import load


def _validate_monitoring(graph: dict, sample: dict) -> None:
    if not isinstance(graph, dict) or not graph.get("nodes"):
        raise ValueError("A monitoring policy is a rule graph with nodes and edges")
    try:
        monitoring.evaluate(graph, sample, [])
    except RuntimeError as exc:
        raise ValueError(f"The monitoring rules do not run: {exc}") from exc


def load_priority_weights() -> dict:
    return load("priority_weights.json")


def component_ids() -> list[str]:
    return [c["id"] for c in load_priority_weights()["components"]]


def validate_weights(content: dict, _sample: dict | None = None) -> None:
    comps = content.get("components") if isinstance(content, dict) else None
    if not isinstance(comps, list) or not all(isinstance(c, dict) for c in comps):
        raise ValueError("A priority_weights version lists components: [{id, weight}]")
    ids, known = [c.get("id") for c in comps], component_ids()
    if missing := [i for i in known if i not in ids]:
        raise ValueError(f"Missing components: {', '.join(missing)}")
    if unknown := [str(i) for i in ids if i not in known]:
        raise ValueError(f"Unknown components: {', '.join(unknown)}")
    if twice := sorted(i for i, n in Counter(ids).items() if n > 1):
        raise ValueError(f"Components listed twice: {', '.join(twice)}")
    for c in comps:
        w = c.get("weight")
        if isinstance(w, bool) or not isinstance(w, int) or not 0 <= w <= 100:
            raise ValueError(f"The weight of {c['id']} must be a whole number from 0 to 100")
    if (total := sum(c["weight"] for c in comps)) != 100:
        raise ValueError(f"Weights must add up to 100 (now {total})")


POLICIES: dict[str, dict[str, Callable]] = {
    "monitoring_rules": {"default": monitoring.load_graph, "validate": _validate_monitoring},
    "phrase_blocklist": {"default": style.load_blocklist, "validate": style.validate_blocklist},
    "priority_weights": {"default": load_priority_weights, "validate": validate_weights},
}


class PolicyStore:
    """Postgres-backed house stewardship config store (delegates to ``arp.stewardship.policies.PolicyStore``; Rule R3)."""

    def __init__(self, root: Path, *, dsn: str | None = None) -> None:
        from arp.stewardship.policies import PolicyStore as _PgPolicyStore

        self.root = root / "policies"
        self._store = _PgPolicyStore(root, dsn=dsn)
        # Allow callers/tests monkeypatching config_store.component_ids to affect priority_weights validation & reads.
        self._store._store._component_ids = lambda: component_ids()

    def versions(self, policy_id: str) -> list[dict]:
        return self._store.versions(policy_id)

    def content(self, policy_id: str, version: int) -> dict:
        return self._store.content(policy_id, version)

    def activations(self, policy_id: str) -> list[dict]:
        return self._store.activations(policy_id)

    def active_version(self, policy_id: str) -> int:
        return self._store.active_version(policy_id)

    def active(self, policy_id: str) -> dict:
        return self._store.active(policy_id)

    def save(self, policy_id: str, content: dict, note: str, created_by: str, sample: dict) -> int:
        if policy_id == "priority_weights":
            from arp.stewardship import policies as _pol

            orig = _pol.component_ids
            _pol.component_ids = component_ids
            try:
                return self._store.save(policy_id, content, note, created_by, sample)
            finally:
                _pol.component_ids = orig
        return self._store.save(policy_id, content, note, created_by, sample)

    def activate(self, policy_id: str, version: int, approved_by: str) -> dict:
        return self._store.activate(policy_id, version, approved_by)


class StreamStore:
    """Root directory holder for stewardship state (house settings, triggers, weights, programmes, notes, drafts)."""

    def __init__(self, root: Path) -> None:
        self.root = root
