"""The reason of a recommendation in words, for the memo and the CSV. A trace names facts and rules by their keys
(`auditor_tenure_years 29 is above the limit 20`); a reader outside the app gets "auditor tenure 29 is above the limit 20"."""

from __future__ import annotations

import re

from arp.stewardship import voting_rules
from arp.stewardship.voting import CATALOGUE

# Where the key without its unit does not say what is meant.
_NAMES = {"mandates": "board seats", "is_executive": "executive role", "ungc_fail": "breach of the UN Global Compact", "non_audit_to_audit_fee_ratio": "non-audit fees against audit fees",
          "ceo_pay_peer_percentile": "CEO pay percentile among peers", "chair_ceo_combined": "chair is also CEO", "tsr_gap_pct": "shareholder return against peers", "roles": "roles on the board",
          "prior_say_on_pay_support_pct": "support for pay last year", "prior_say_on_pay_dissent_pct": "votes against pay last year", "scope1_2_disclosed": "Scope 1 and 2 disclosed"}  # fmt: skip
_UNIT = re.compile(r"_(pct|years|pts)$")
_YES_NO = re.compile(r" (true|false) (?:matches|differs from) (?:true|false)\b")


def _spoken(key: str) -> str:
    """`board.contested` or `women_on_board_pct` as words."""
    return re.sub(r"[._]", " ", _UNIT.sub("", key)).replace("ceo ", "CEO ").replace("esg ", "ESG ")


def _in_words(text: str, names: dict[str, str]) -> str:
    text = _YES_NO.sub(lambda m: ": yes" if m[1] == "true" else ": no", text)
    text = re.sub(r"[a-z][a-z0-9_]+", lambda m: names.get(m[0]) or _NAMES.get(m[0]) or (_spoken(m[0]) if m[0] in CATALOGUE else m[0]), text)
    return text[:1].upper() + text[1:]


def _undecided(reason: str, names: dict[str, str]) -> str:
    """Why no direction was reached, from the reason of the engine's decision."""
    head, _, rest = reason.partition(": ")
    if head == "missing":
        return _in_words(reason, names)
    lead = {"not checked": "No rule checks", "conflict": "Rules disagree:", "default": "Default rule:"}.get(head)
    return f"{lead} {_spoken(rest)}" if lead else _in_words(_spoken(reason), names)


def _case_by_case(trace: list[dict], names: dict[str, str]) -> str:
    """Why an item is open under a version without rules, whose trace has no decision."""
    why = [_in_words(e["reason"], names) for e in trace if e["outcome"] in ("missing", "out_of_scope")]
    return "; ".join(dict.fromkeys(why)) or "The policy asks for a case-by-case decision"


def reason_of(trace: list[dict], direction: str | None, names: dict[str, str] | None = None) -> str:
    """Why the engine gave `direction`: the rules that decided it, for an open item else what is missing; empty for a `for` that only
    a default gave. `names` are the names of the policy's own criteria by key."""
    names = names or {}
    if not trace:
        return ""
    has_decision = trace[-1]["outcome"] == "decided"
    if direction == "refer" and not has_decision:
        return _case_by_case(trace, names)
    decided = [e["reason"] for e in trace if voting_rules.decides(e, direction)]
    if decided:
        return "; ".join(dict.fromkeys(_in_words(r, names) for r in decided))
    return _undecided(trace[-1]["reason"], names) if has_decision and direction != "for" else ""
