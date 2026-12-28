"""Whether a dry run's candidate is really better than the present setup, or only lucky.

Both setups read the same reports, so only the checked values on which they differ say anything. If neither were better,
each of those would fall to either side like a coin. `chance` is how often a coin gives a lead at least this large. Who
tries often finds a lucky lead sooner or later, so the limit shrinks with every try since the last adopted change. Pure."""

from __future__ import annotations

from math import comb
from typing import Literal

from pydantic import BaseModel, Field

from arp.domains.argus.projects.yardstick import CheckedFact, Finding

MAX_CHANCE = 0.05  # of the first try; the n-th must stay below a n-th of it
MIN_COMPANIES = 2  # with a gain: one report's layout proves nothing for others

Verdict = Literal["better", "maybe_chance", "no_better", "worse"]


class Gain(BaseModel):
    """The candidate against the present setup on the values learned from. Values set aside for the final check are not in it."""

    verdict: Verdict
    values: int = Field(description="Checked values of the companies the present setup read; free texts are not judged.")
    gained: int = Field(description="Values only the candidate has right.")
    lost: int = Field(description="Values only the present setup has right, also those of a company the candidate could not read.")
    gained_companies: int = Field(description="Companies with a gained value.")
    more_sure_wrong: int = Field(description="How many more wrong values the candidate lets through without a person, after each setup's review rules, in the companies both read.")
    chance: float = Field(description="How often pure luck gives a lead at least this large.")
    limit: float = Field(description="`chance` must not be above it.")
    nth: int = Field(description="Which measured try this is since a change was last adopted.")


def chance_of(gained: int, lost: int) -> float:
    """The one-sided sign test: at least `gained` heads in `gained + lost` tosses of a coin."""
    n = gained + lost
    return sum(comb(n, k) for k in range(gained, n + 1)) / 2**n


def _wrong(findings: list[Finding]) -> set[str]:
    return {f.fact_id for f in findings if f.cause != "unsure"}  # a right value that waits for a person is right


def gain_of(facts: list[CheckedFact], current: list[Finding], candidate: list[Finding], *, more_sure_wrong: int, nth: int) -> Gain:
    """`facts`: the checked values to judge; the findings are what each run got wrong of them."""
    before, after = _wrong(current), _wrong(candidate)
    gained = [f for f in facts if f.fact_id in before - after]
    lost = sum(f.fact_id in after - before for f in facts)
    companies = len({f.company_id for f in gained})
    chance, limit = chance_of(len(gained), lost), MAX_CHANCE / nth
    verdict: Verdict
    if more_sure_wrong > 0 or lost > len(gained):
        verdict = "worse"
    elif lost == len(gained):
        verdict = "no_better"
    else:
        verdict = "better" if companies >= MIN_COMPANIES and chance <= limit else "maybe_chance"
    return Gain(verdict=verdict, values=len(facts), gained=len(gained), lost=lost, gained_companies=companies, more_sure_wrong=more_sure_wrong,
                chance=chance, limit=limit, nth=nth)
