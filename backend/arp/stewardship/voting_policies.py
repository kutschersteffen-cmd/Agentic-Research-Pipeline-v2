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
from arp.stewardship import voting_rules_tests as vrt
from arp.stewardship.voting_rules_check import is_number, leaves, param_value, rule_keys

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


def newer_draft(named: list[dict], name: str, source: int, active: int) -> str | None:
    """The refusal to start the house draft from the active version while a newer draft than the active version exists."""
    if name.casefold() != DRAFT.casefold() or source != active:
        return None
    return NEWER_DRAFT if any(p["name"].casefold() == DRAFT.casefold() and p["version"] > active for p in named) else None


def waiting(dsn: str, name: str, names: dict[int, str], activated: set[int]) -> bool:
    """Whether a version of the name was sent for release and has not been activated."""
    key = name.casefold()
    return any(names.get(v, "").casefold() == key and v not in activated for v in released(dsn))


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


# --- Names that are hidden, examples, descriptions (spec proxy-desk-rules-builder, slice 2) ----------------------

HIDDEN = "vote_policies_hidden"  # a deleted policy: its name is kept here, no version is ever deleted
EXAMPLES = "vote_policy_examples"  # name -> the version `POST /policies/examples` saved
EXAMPLE_NAMES = ("Strict Board", "Longer Auditor Tenure", "Custom Policy")
MAX_DESCRIPTION = 300
DESCRIPTIONS = {
    HOUSE: "Your house guideline. If a required value is missing, an analyst decides.",
    "Strict Board": "Like the House Policy, with at most 3 board seats per director and at least 66% independent directors.",
    "Longer Auditor Tenure": "Like the House Policy, but the auditor may serve 40 years instead of 20.",
    "Custom Policy": "Like the House Policy, plus one rule: the responsible director answers for an environmental controversy.",
}
ENV_RULE_ID = "own.environmental_controversy"
NO_RULES = "The active guidelines have no rules"
WAITS = "The policy waits for release"
HOUSE_FIXED = "The house policy cannot be renamed or deleted"
DUPLICATE = "Another policy already has this name"
RESTORE_FIRST = "Restore the policy first"
NEWER_DRAFT = "A newer draft of the house policy exists"


def check_description(content: dict) -> None:
    description = content.get("description")
    if description is not None and not (isinstance(description, str) and len(description) <= MAX_DESCRIPTION):
        raise ValueError(f"The description of a policy has at most {MAX_DESCRIPTION} characters")


def check_shape(content: dict) -> None:
    """The rules, positions and tests of a policy are lists of objects; anything else is refused before it is read."""
    for part in ("positions", "rules", "tests"):
        value = content.get(part, [])
        if not isinstance(value, list) or not all(isinstance(x, dict) for x in value):
            raise ValueError(f"{part.capitalize()} must be a list of objects")


def hidden(dsn: str) -> set[str]:
    """The names (in lower case) of the policies a person deleted."""
    return {key for key, doc in JsonDocumentRepo(dsn, HIDDEN).list_items() if doc["hidden"]}


def _set_hidden(dsn: str, name: str, hide_it: bool, actor: str) -> None:
    """Hide or show a name; the document keeps who did it and when (`history`), for the log."""
    repo, at = JsonDocumentRepo(dsn, HIDDEN), datetime.now(UTC).isoformat()
    if not hide_it and not repo.exists(name.casefold()):
        return

    def update(doc: dict | None) -> dict:
        if (doc or {}).get("hidden", False) == hide_it:
            return doc or {"name": name, "hidden": False, "history": []}
        return {"name": name, "hidden": hide_it, "history": [*(doc or {}).get("history", []), {"action": "deleted" if hide_it else "restored", "by": actor, "at": at}]}

    repo.update(name.casefold(), update)


def hide(dsn: str, name: str, actor: str) -> None:
    _set_hidden(dsn, name, True, actor)


def show(dsn: str, name: str, actor: str) -> None:
    _set_hidden(dsn, name, False, actor)


def examples(dsn: str) -> dict[str, int]:
    """The version of each example policy as `POST /policies/examples` saved it, by name in lower case."""
    return {name: doc["version"] for name, doc in JsonDocumentRepo(dsn, EXAMPLES).list_items()}


def mark_example(dsn: str, name: str, version: int) -> None:
    JsonDocumentRepo(dsn, EXAMPLES).put(name.casefold(), {"version": version})


def shown(dsn: str, named: list[dict], activated: set[int], away: set[str] | None = None) -> list[dict]:
    """The own policies a person sees: the newest version of every name that is not hidden and was not activated.
    `away` is `hidden(dsn)` when the caller has read it already."""
    away = hidden(dsn) if away is None else away
    return [p for p in named if p["version"] not in activated and p["name"].casefold() not in away]


def waiting_versions(sent: set[int], names: dict[int, str], activated: set[int], listed: set[int], away: set[str]) -> list[int]:
    """The versions sent for release (`released(dsn)`) that are not listed: a newer one of their name was saved while they waited. A
    waiting policy is always listed, whatever came after it. `names` is `PolicyStore.names`, `away` is `hidden(dsn)`."""
    return [v for v in sorted(sent) if v in names and v not in activated and v not in listed and names[v].casefold() not in away]


def rule_count(content: dict) -> tuple[int, int]:
    """(rules switched on, rules) of a version."""
    rules = content.get("rules") or []
    return sum(r.get("enabled", True) is not False for r in rules), len(rules)


def empty(base: dict, name: str, description: str | None) -> dict:
    """The positions of `base`, none of them required, and no rules: every item is open until rules are added."""
    positions = [{**p, "required": False} for p in base["positions"]]
    return {"positions": positions, "rules": [], "tests": [], "name": name, **({"description": description} if description else {})}


# --- Own criteria in a version, generated tests ------------------------------------------------------------------


def with_criteria(content: dict, definitions: dict[str, dict]) -> dict:
    """The content with the definitions of the own criteria its rules read, also through calculated ones."""
    known = {c["key"]: c for c in content.get("criteria") or [] if isinstance(c, dict) and "key" in c} | definitions
    need: dict[str, dict] = {}
    todo = [k for rule in content.get("rules") or [] for k in rule_keys(rule)]
    while todo:
        key = todo.pop()
        if key in known and key not in need:
            need[key] = known[key]
            todo += [need[key][part] for part in ("a", "b") if need[key].get(part)]
    return {**content, "criteria": list(need.values())} if need or "criteria" in content else content


def _plain(rule: dict) -> dict:
    return {k: v for k, v in rule.items() if k not in ("enabled", "name", "rationale")}


def _limits(rule: dict, positions: dict[str, dict]) -> dict:
    parameters = (positions.get(rule["issue_id"]) or {}).get("parameters") or {}
    refs = {leaf["value"]["param"] for part in ("when", "fires_if", "unless") for leaf in leaves(rule.get(part)) if isinstance(leaf.get("value"), dict) and "param" in leaf["value"]}
    return {ref: param_value(parameters, ref)[1] for ref in refs}


def with_generated_tests(content: dict, source: dict) -> dict:
    """The content where every rule that differs from `source` (a changed `enabled`, `name` or `rationale` does not count), or whose
    limit does, or that is new and comes without tests that all pass, has the tests made from it. Tests it came with are replaced for the
    outcomes that were generated; the others stay while they still give their expected outcome."""
    out = copy.deepcopy(content)
    old_rules = {r["rule_id"]: r for r in source.get("rules") or []}
    old_positions = {p["issue_id"]: p for p in source.get("positions") or []}
    positions = {p["issue_id"]: p for p in out["positions"]}
    for rule in out.get("rules") or []:
        mine = [t for t in out.get("tests") or [] if t["rule_id"] == rule["rule_id"]]
        old = old_rules.get(rule["rule_id"])
        if old is None:
            wanted = not mine or not all(vrt.outcome_of(out, t) == t["expect"] for t in mine)
        else:
            wanted = _plain(rule) != _plain(old) or _limits(rule, positions) != _limits(old, old_positions)
        if not wanted:
            continue
        made = vrt.generated_tests(out, rule["rule_id"])
        outcomes = {t["expect"] for t in made}
        kept = [t for t in mine if t["expect"] not in outcomes and vrt.outcome_of(out, t) == t["expect"]]
        out["tests"] = [t for t in out.get("tests") or [] if t["rule_id"] != rule["rule_id"]] + kept + made
    return out


def example_contents(base: dict) -> dict[str, dict]:
    """The three example policies, each starting from `base` (which has rules)."""
    strict = with_limits(base, {"board.overboarding": {"max_mandates_non_executive": 3}, "board.independence": {"min_independent_pct": 66}})
    longer = with_limits(base, {"audit.auditor_tenure": {"max_auditor_tenure_years": 40}})
    rule = {"rule_id": ENV_RULE_ID, "issue_id": ENV_RULE_ID, "name": "Environmental controversy: responsible person", "level": "house",
            "kinds": ["director_election"], "fires_if": {"fact": "environmental_severity", "op": ">=", "value": 4}, "result": "against",
            "responsible": {"topic": "environment", "members": "chair", "if_unknown": "refer", "if_not_up": "nomination_committee_chair"},
            "rationale": "Severe environmental controversy. The director responsible for environmental matters is held accountable."}  # fmt: skip
    position = {"issue_id": ENV_RULE_ID, "vote_target": "director_election", "action": "against", "parameters": {}, "required": False,
                "group": "accountability", "rationale": rule["rationale"]}  # fmt: skip
    custom = copy.deepcopy(base)
    custom["positions"].append(position)
    custom["rules"].append(rule)
    custom["tests"] = [*(custom.get("tests") or []), *vrt.generated_tests(custom, ENV_RULE_ID)]
    return {"Strict Board": strict, "Longer Auditor Tenure": longer, "Custom Policy": custom}
