"""Own voting policies (spec proxy-desk, slice 3): a `voting_guidelines` version whose content carries a `name`. It is
compared freely, and becomes the house policy only after it was sent for release and a second person activated it.

A release belongs to one version (document in `app_documents`), so a newer version of the same name needs its own."""

from __future__ import annotations

import copy
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from arp.db.json_document_repo import JsonDocumentRepo
from arp.stewardship.voting_rules_check import is_number, leaves, param_value

RELEASES = "vote_policy_releases"
HOUSE = "House policy"
DRAFT = "House policy, draft"
NOT_RELEASED = "Send the policy for release first"


class AlreadyReleased(Exception):
    """The version was sent for release before."""


def check_name(name: Any) -> None:
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80:
        raise ValueError("The name of a policy has 1 to 80 characters")
    if name.strip().casefold() == HOUSE.casefold():
        raise ValueError("This name is reserved")


# --- Release -----------------------------------------------------------------------------------------------------


def _releases(dsn: str) -> JsonDocumentRepo:
    return JsonDocumentRepo(dsn, RELEASES)


def release(dsn: str, version: int, actor: str, at: str | None = None) -> None:
    """`at`: the time of a release that was taken back and is put back."""
    if not _releases(dsn).put_if_absent(str(version), {"by": actor, "at": at or datetime.now(UTC).isoformat()}):
        raise AlreadyReleased(version)


def take_back(dsn: str, version: int) -> None:
    """The version is no longer waiting for release: its backtest could not be started, or a person sent it back or withdrew it."""
    _releases(dsn).delete(str(version))


def released(dsn: str) -> set[int]:
    return {int(key) for key in _releases(dsn).list_keys()}


def release_of(dsn: str, version: int) -> dict | None:
    """Who sent the version for release (`by`) and when (`at`)."""
    return _releases(dsn).get(str(version))


def gate_message(dsn: str, content: dict, version: int) -> str | None:
    """None when the version may be activated as far as its release goes, else the refusal."""
    return NOT_RELEASED if "name" in content and not _releases(dsn).exists(str(version)) else None


def lock_saving(s: Session) -> None:
    """Until the transaction of `s` ends nobody else saves an own policy: two at once would each start from the same
    version, and the newer one would lack the changes of the other."""
    s.execute(text("SELECT pg_advisory_xact_lock(hashtext('vote_policy_draft'))"))


def outdated(named: list[dict], name: str, source: int, names: dict[int, str]) -> str | None:
    """The refusal to save `name` from a version of it that is not its newest any more, else None. `named` and `names` are
    `PolicyStore.named` and `.names`."""
    key = name.casefold()
    newest = next((p["version"] for p in named if p["name"].casefold() == key), source)
    if newest == source or names.get(source, "").casefold() != key:
        return None
    return f"Version {newest} of this policy was saved after you opened version {source}. Open the newest version and enter your changes again"


# --- Limits ------------------------------------------------------------------------------------------------------


def with_limits(content: dict, limits: dict[str, dict[str, Any]]) -> dict:
    """The content with other limits (`{issue_id: {parameter: value}}`, a parameter inside another as `a.b`). A rule test that
    gives a number for the fact compared with a changed limit moves by the same amount: just above the limit stays just above."""
    changed = copy.deepcopy(content)
    positions = {p["issue_id"]: p for p in changed.get("positions", [])}
    for issue_id, parameters in limits.items():
        for name, value in parameters.items():
            known, before = param_value(positions[issue_id]["parameters"], name) if issue_id in positions else (False, None)
            if not known:
                raise ValueError(f"Unknown limit {issue_id} {name}")
            if before is not None and value is not None and is_number(before) != is_number(value):
                raise ValueError(f"The limit {issue_id} {name} has the wrong type")
            _put(positions[issue_id]["parameters"], name, value)
            if is_number(before) and is_number(value):
                _move_tests(changed, issue_id, name, value - before)
    return changed


def _put(parameters: dict, name: str, value: Any) -> None:
    *groups, last = name.split(".")
    for group in groups:
        parameters = parameters[group]
    parameters[last] = value


def _move_tests(content: dict, issue_id: str, name: str, by: float) -> None:
    compared = {
        rule["rule_id"]: {leaf["fact"] for part in ("when", "fires_if") for leaf in leaves(rule.get(part)) if leaf.get("value") == {"param": name}}
        for rule in content.get("rules", []) if rule["issue_id"] == issue_id
    }  # fmt: skip
    for test in content.get("tests") or []:
        facts = test.get("facts") or {}
        for key in compared.get(test["rule_id"], set()) & facts.keys():
            if is_number(facts[key]):
                facts[key] = round(facts[key] + by, 6)


def _flat(parameters: dict, prefix: str = "") -> dict[str, Any]:
    out = {}
    for name, value in parameters.items():
        out |= _flat(value, f"{prefix}{name}.") if isinstance(value, dict) else {f"{prefix}{name}": value}
    return out


def changed_limits(content: dict, house: dict) -> list[dict]:
    """The limits of `content` that differ from the house policy's."""
    ours = {p["issue_id"]: _flat(p["parameters"]) for p in house["positions"]}
    return [
        {"issue_id": p["issue_id"], "parameter": name, "house": ours[p["issue_id"]].get(name), "value": value}
        for p in content["positions"] if p["issue_id"] in ours
        for name, value in _flat(p["parameters"]).items() if value != ours[p["issue_id"]].get(name)
    ]  # fmt: skip
