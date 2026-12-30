"""What share of a total each choice of a group list has, from the parts and a person's answer for each of them."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence

from arp.core.rule_formula import Fact, Parts, Refused
from arp.domains.argus.calculations.model import Group, Share

NOT_ASSIGNED = "Not assigned"
LEAVE_OUT = "Leave out"
NO_SEGMENT = "Not in a segment"
SHOW_REST_FROM = 0.001  # of the total: less is rounding
CHECK_SUM_FROM = 0.01


def shares_of(parts: Parts, group: Group, answers: Mapping[str, str]) -> tuple[list[Share], list[str]]:
    """The shares, the largest first, and every reason a person should look at them, the most important first. Raises `Refused` when there can be none."""
    rows, whole = [p for p in parts.rows if answers.get(p.part) != LEAVE_OUT], parts.total.value
    _refuse_negative_or_zero(rows, whole, parts.total_name)
    sums: dict[str, float] = defaultdict(float)
    unanswered = set()
    for part in rows:
        answer = answers.get(part.part)
        if answer not in (*group.choices, NOT_ASSIGNED):
            unanswered.add(part.part)
            answer = NOT_ASSIGNED
        sums[answer] += part.value
    added = sum(sums.values())
    if whole - added > SHOW_REST_FROM * whole:
        sums[NO_SEGMENT] = whole - added
    shares = [Share(name, amount / max(whole, added) * 100) for name, amount in sums.items()]
    notes = []
    if abs(added - whole) > CHECK_SUM_FROM * whole:
        notes.append(f"The parts add up to {added / whole * 100:.1f} % of {parts.total_name}.")
    if unanswered:
        notes.append(f"{len(unanswered)} {'part has' if len(unanswered) == 1 else 'parts have'} no {group.name}.")
    return sorted(shares, key=lambda s: (-s.share, s.name)), notes


def _refuse_negative_or_zero(rows: Sequence[Fact], total: float, total_name: str) -> None:
    for name, value in [*((row.part, row.value) for row in rows), (total_name, total)]:
        if value < 0:
            raise Refused(f"{name} is negative.")
    if total == 0:
        raise Refused("Division by zero.")


def as_text(shares: list[Share]) -> str:
    return ", ".join(f"{s.name} {s.share:.1f} %" for s in shares)
