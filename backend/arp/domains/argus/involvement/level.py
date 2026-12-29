"""How sure an answer `unlikely` is, worked out from the stored signals whenever it is read, so a changed rule acts at once."""

from __future__ import annotations

from typing import Literal

from arp.domains.argus.involvement.model import Answer, Block, Fit
from arp.domains.argus.involvement.rules import Activity, Rules

Level = Literal["high", "medium", "low"]
_STEPS: tuple[Level, ...] = ("high", "medium", "low")


def judge(fit: Fit, block: Block, activity: Activity, rules: Rules) -> tuple[Answer, Level | None]:
    """The answer after the signals, and its level when it is `unlikely`. A sign of involvement makes `unlikely` `possible`;
    open wording or a missing signal only lowers the level. NLI contradiction is no signal: the model gives it to silence."""
    if fit.answer != "unlikely":
        return fit.answer, None
    if fit.entailment is not None and fit.entailment >= rules.nli_threshold:
        return "possible", None
    if any(code.startswith(prefix) for code in block.nace for prefix in activity.related_nace):
        return "possible", None
    text = (block.text or "").casefold()
    doubts = [any(w.casefold() in text for w in rules.open_wording), fit.entailment is None, not block.nace]
    return "unlikely", _STEPS[min(sum(doubts), len(_STEPS) - 1)]
