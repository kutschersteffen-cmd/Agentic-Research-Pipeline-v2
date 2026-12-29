"""Versioned house stewardship configs with four-eyes activation:
- `priority_weights` (Selection Workbench priority scoring)
- `phrase_blocklist` (Outreach Drafting E8 style check)
- `monitoring_rules` (ESG portfolio monitoring triggers)
- `voting_guidelines` (the positions the voting recommendation engine checks, `arp/stewardship/voting.py`)

Stored in `stw_policy_versions` and `stw_policy_activations` (spec run-inputs-in-postgres, slice 2); version 0 is the
bundled draft and stays in code. Older versions kept `policies/<policy_id>/vN.json` + `activations.jsonl` files:
`arp stewardship import-files` copies them.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import func, insert, select, text
from sqlalchemy.orm import Session

from arp.core.auth import needs_second_person
from arp.db.engine import get_engine
from arp.db.postgres_models import StwPolicyActivationModel as Activation
from arp.db.postgres_models import StwPolicyVersionModel as Version
from arp.stewardship import monitoring, style, voting_backtest, voting_policies, voting_rules, voting_rules_tests
from arp.stewardship.style import load


def _iso(at: datetime) -> str:
    return at.astimezone(UTC).isoformat()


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


VOTING_ACTIONS = ("for", "against", "abstain", "case_by_case", "escalate")


def load_voting_guidelines() -> dict:
    return load("house_voting_policy_draft.json")


def validate_voting_guidelines(content: dict, _sample: dict | None = None) -> None:
    positions = content.get("positions") if isinstance(content, dict) else None
    if not isinstance(positions, list) or not all(isinstance(p, dict) for p in positions):
        raise ValueError("A voting_guidelines version lists positions: [{issue_id, action, vote_target, parameters, rationale}]")
    if "name" in content:
        voting_policies.check_name(content["name"])
    voting_policies.check_description(content)
    seen: set[str] = set()
    for p in positions:
        issue_id = p.get("issue_id")
        if not isinstance(issue_id, str) or not issue_id:
            raise ValueError("Every position needs an issue_id")
        if issue_id in seen:
            raise ValueError(f"Position {issue_id} is listed twice")
        seen.add(issue_id)
        if p.get("action") not in VOTING_ACTIONS:
            raise ValueError(f"Position {issue_id}: action must be one of {', '.join(VOTING_ACTIONS)}")
        if not isinstance(p.get("vote_target"), str) or not p["vote_target"]:
            raise ValueError(f"Position {issue_id} needs a vote_target")
        if not isinstance(p.get("parameters"), dict):
            raise ValueError(f"Position {issue_id}: parameters must be an object")
        if not isinstance(p.get("rationale"), str) or not p["rationale"].strip():
            raise ValueError(f"Position {issue_id} needs a rationale")
    if "rules" in content and (errors := voting_rules.check(content).errors):
        raise ValueError("; ".join(errors[:20]) + (f"; and {len(errors) - 20} more" if len(errors) > 20 else ""))


POLICIES: dict[str, dict[str, Callable]] = {
    "monitoring_rules": {"default": monitoring.load_graph, "validate": _validate_monitoring},
    "phrase_blocklist": {"default": style.load_blocklist, "validate": style.validate_blocklist},
    "priority_weights": {"default": load_priority_weights, "validate": validate_weights},
    "voting_guidelines": {"default": load_voting_guidelines, "validate": validate_voting_guidelines},
}


class PolicyStore:
    """Versions and the activation log of the house policies, in `stw_policy_versions` / `stw_policy_activations`.
    Save and activate each run under one advisory lock per policy, so two at once never share a version number
    and the four-eyes check sees the version it activates."""

    def __init__(self, dsn: str) -> None:
        self.dsn = dsn

    def _spec(self, policy_id: str, key: str) -> Callable:
        fn = POLICIES.get(policy_id, {}).get(key)
        if fn is None:
            raise KeyError(policy_id)
        return fn

    @contextmanager
    def _locked(self, policy_id: str) -> Iterator[Session]:
        self._spec(policy_id, "default")
        with Session(get_engine(self.dsn)) as s, s.begin():
            s.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"stw_policy:{policy_id}"})
            yield s

    def versions(self, policy_id: str) -> list[dict]:
        self._spec(policy_id, "default")
        metas = [{"version": 0, "note": "Bundled draft", "created_by": "system", "created_at": None}]
        with Session(get_engine(self.dsn)) as s:
            rows = s.execute(
                select(Version.version, Version.note, Version.created_by, Version.created_at)
                .where(Version.policy_id == policy_id).order_by(Version.version)
            )
            metas += [{"version": v, "note": n, "created_by": by, "created_at": _iso(at)} for v, n, by, at in rows]
        return metas

    def named(self, policy_id: str) -> list[dict]:
        """The newest version of every name a content carries (own voting policies), by name; case does not matter."""
        self._spec(policy_id, "default")
        name = Version.content["name"].astext
        key = func.lower(name)
        with Session(get_engine(self.dsn)) as s:
            rows = s.execute(
                select(Version.version, name, Version.created_by, Version.created_at, Version.content)
                .where(Version.policy_id == policy_id, name.is_not(None)).distinct(key).order_by(key, Version.version.desc())
            )
            return [{"version": v, "name": n, "created_by": by, "created_at": _iso(at), "content": c} for v, n, by, at, c in rows]

    def names(self, policy_id: str) -> dict[int, str]:
        """The name of every version that has one."""
        self._spec(policy_id, "default")
        name = Version.content["name"].astext
        with Session(get_engine(self.dsn)) as s:
            return {version: named for version, named in s.execute(select(Version.version, name).where(Version.policy_id == policy_id, name.is_not(None)))}

    def _complete(self, policy_id: str, content: dict) -> dict:
        if policy_id == "priority_weights":
            have = {c["id"] for c in content["components"]}
            content = {**content, "components": [*content["components"], *({"id": i, "weight": 0} for i in component_ids() if i not in have)]}
        return content

    def content(self, policy_id: str, version: int) -> dict:
        if version == 0:
            return self._spec(policy_id, "default")()
        self._spec(policy_id, "default")
        with Session(get_engine(self.dsn)) as s:
            content = s.scalar(select(Version.content).where(Version.policy_id == policy_id, Version.version == version))
        if content is None:
            raise KeyError(f"{policy_id} v{version}")
        return self._complete(policy_id, content)

    def activations(self, policy_id: str) -> list[dict]:
        self._spec(policy_id, "default")
        with Session(get_engine(self.dsn)) as s:
            rows = s.execute(
                select(Activation.version, Activation.approved_by, Activation.approved_at)
                .where(Activation.policy_id == policy_id).order_by(Activation.id)
            )
            return [{"version": v, "approved_by": by, "approved_at": _iso(at)} for v, by, at in rows]

    def active_version(self, policy_id: str) -> int:
        self._spec(policy_id, "default")
        with Session(get_engine(self.dsn)) as s:
            return s.scalar(select(Activation.version).where(Activation.policy_id == policy_id).order_by(Activation.id.desc()).limit(1)) or 0

    def active(self, policy_id: str) -> dict:
        """The content of the active version, in one statement."""
        self._spec(policy_id, "default")
        last = select(Activation.version).where(Activation.policy_id == policy_id).order_by(Activation.id.desc()).limit(1).scalar_subquery()
        with Session(get_engine(self.dsn)) as s:
            content = s.scalar(select(Version.content).where(Version.policy_id == policy_id, Version.version == last))
        return self.content(policy_id, 0) if content is None else self._complete(policy_id, content)

    def save(self, policy_id: str, content: dict, note: str, created_by: str, sample: dict) -> int:
        if not created_by.strip():
            raise ValueError("A policy version needs created_by")
        self._spec(policy_id, "validate")(content, sample)
        with self._locked(policy_id) as s:
            version = (s.scalar(select(func.max(Version.version)).where(Version.policy_id == policy_id)) or 0) + 1
            s.add(Version(policy_id=policy_id, version=version, note=note, created_by=created_by, content=content))
        return version

    def activate(self, policy_id: str, version: int, approved_by: str, approves_own: bool = False) -> dict:
        if not approved_by.strip():
            raise ValueError("Activating a policy version needs approved_by")
        with self._locked(policy_id) as s:
            created_by = s.scalar(select(Version.created_by).where(Version.policy_id == policy_id, Version.version == version))
            if version < 0 or (version > 0 and created_by is None):  # no such version: nothing goes in the log
                raise KeyError(f"{policy_id} v{version}")
            if version > 0 and needs_second_person(approved_by, [created_by], approves_own):
                raise ValueError("Four-eyes rule: a version must be activated by someone other than the person who saved it")
            if version > 0 and policy_id == "voting_guidelines":
                content = s.scalar(select(Version.content).where(Version.policy_id == policy_id, Version.version == version))
                if refusal := voting_policies.gate_message(self.dsn, content, version):
                    raise ValueError(refusal)
                if "rules" in content and (refusal := voting_rules_tests.gate_message(content) or voting_backtest.gate_message(self.dsn, version)):
                    raise ValueError(refusal)
            at = s.scalar(insert(Activation).values(policy_id=policy_id, version=version, approved_by=approved_by).returning(Activation.approved_at))
        return {"version": version, "approved_by": approved_by, "approved_at": _iso(at)}


class StreamStore:
    """Root directory holder for stewardship state (house settings, triggers, weights, programmes, notes, drafts)."""

    def __init__(self, root: Path) -> None:
        self.root = root
