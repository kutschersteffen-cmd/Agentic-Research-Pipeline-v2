"""How sure an answer `unlikely` is, worked out from the stored signals whenever it is read, so a changed rule acts at once."""

from __future__ import annotations

from arp.domains.argus.involvement.model import Answer, Block, Fit, Level
from arp.domains.argus.involvement.rules import Activity, VerdictRules

_STEPS: tuple[Level, ...] = ("high", "medium", "low")


def judge(fit: Fit, block: Block, activity: Activity, rules: VerdictRules) -> tuple[Answer, Level | None]:
    """The answer after the signals, and its level when it is `unlikely`. A sign of involvement makes `unlikely` `possible`;
    open wording or a missing signal only lowers the level. NLI contradiction is no signal: the model gives it to silence."""
    if fit.answer != "unlikely":
        return fit.answer, None
    if fit.corrected_by:  # a person read the text; the signals no longer count
        return "unlikely", "high"
    reads_score = rules.nli_threshold is not None
    if reads_score and fit.entailment is not None and fit.entailment >= rules.nli_threshold:
        return "possible", None
    if any(code.startswith(prefix) for code in block.nace for prefix in activity.related_nace):
        return "possible", None
    text = (block.text or "").casefold()
    doubts = [any(w.casefold() in text for w in rules.open_wording), reads_score and fit.entailment is None, not block.nace]
    return "unlikely", _STEPS[min(sum(doubts), len(_STEPS) - 1)]
