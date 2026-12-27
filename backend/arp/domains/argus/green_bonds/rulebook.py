"""The rules that decide what an impact figure of a report counts for, each with the standard it follows. A rule marked as ARP's
own convention fills a gap: the standards ask for the information but do not say what holds without it.

Rules 2, 5 and 12 let a figure count and give no reason; `RULE_OF_REASON` names the rule behind every reason ARP gives."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

Then = Literal["counts", "own_line", "stays_out"]
OWN = "ARP's own convention"
HANDBOOK = "ICMA Harmonised Framework for Impact Reporting, June 2026"

SEVERAL_YEARS = "The figure covers several years"
SHARE_UNKNOWN = "The report does not say which part of the project is financed"
NO_AMOUNT = "The report gives no amount the figure relates to"
OTHER_AMOUNT = "The projects cost more than the amount the figure relates to"
PART = "Part of another figure of the report"
ENABLED = "The CO2 is avoided by others whom the projects only connect"
STORED = "The CO2 is stored, not avoided"
EMITTED = "The projects emit this CO2"
WAITS = "The value waits for a person"
NO_LEVEL = "The report does not say which bonds the figure is for"
NO_EFFECT = "The report does not say whether the CO2 is avoided"
NO_SPAN = "The report does not say whether the figure is for one year"
NO_RATE = "No exchange rate for"  # the currency follows
TOO_MUCH = "More than"  # the limit follows
BELOW_ZERO = "The figure is below zero"
WRONG = "Not right on the page:"  # what a person wrote follows


class Rule(BaseModel, frozen=True):
    number: int
    when: str
    then: Then
    source: str


RULES = {rule.number: rule for rule in (
    Rule(number=1, when="The figure covers several years: divided by the printed period it is an average, on a line of its own", then="own_line",
         source=f"{HANDBOOK}, p. 8; the line of its own: {OWN}"),
    Rule(number=2, when="The financed part of the project is known: that part counts", then="counts", source=f"{HANDBOOK}, p. 8; EU 2023/2631, Annex II, row 2.3"),
    Rule(number=3, when="The financed part is not stated: the whole figure is an upper limit, on a line of its own", then="own_line", source=OWN),
    Rule(number=4, when="The report leaves open what the figure relates to: no value", then="stays_out", source=OWN),
    Rule(number=5, when="The report covers several bonds together: each takes its part per euro, together at most the whole figure", then="counts", source=f"{HANDBOOK}, p. 7; EU 2023/2631, Art. 4; at most the whole figure: {OWN}"),
    Rule(number=6, when="Amount and figure belong to different projects: no value", then="stays_out", source=f"{HANDBOOK}, p. 9"),
    Rule(number=7, when="The same tonnes stand in the report twice: they count once", then="stays_out", source=f"{HANDBOOK}, pp. 12 and 15"),
    Rule(number=8, when="A figure counts whether it is realised, modelled for running projects or expected, and shows which", then="counts", source=f"{HANDBOOK}, p. 8; the mark: {OWN}"),
    Rule(number=9, when="The projects connect others who avoid the CO2: a line of its own", then="own_line",
         source=f"ICMA Green Enabling Projects Guidance, June 2024, question 6; the line of its own: {OWN}"),
    Rule(number=10, when="CO2 is stored or emitted: never offset against avoided CO2", then="stays_out", source=f"{HANDBOOK}, pp. 12 and 15"),
    Rule(number=11, when="The report does not cover the bond yet: not reported yet", then="stays_out", source="ICMA Guidance Handbook, June 2026, question 2.3.2; EU 2023/2631, Art. 11 and 12"),
    Rule(number=12, when="The issuer uses its own method: taken as it is, never recalculated", then="counts", source=f"{HANDBOOK}, pp. 8 and 9"),
    Rule(number=13, when="The figure is not believable or waits for a person: it stays out", then="stays_out", source=OWN),
    Rule(number=14, when="Unit or currency cannot be converted: no value", then="stays_out", source=f"{HANDBOOK}, p. 9"),
    Rule(number=15, when="The report gives no figure: not reported, never zero and never estimated", then="stays_out", source=f"EU 2023/2631, Annex III, section 5; no estimate: {OWN}"),
    Rule(number=16, when="The proceeds mainly serve another goal than climate: a missing CO2 figure is no gap; what the report measures has a line of its own, never converted into CO2",
         then="own_line", source=f"ICMA Green Project Mapping, June 2021, Annex A; the lines of their own: {OWN}"),
)}

RULE_OF_REASON = {
    SEVERAL_YEARS: 1, SHARE_UNKNOWN: 3, NO_AMOUNT: 4, NO_LEVEL: 4, NO_EFFECT: 4, NO_SPAN: 4, OTHER_AMOUNT: 6, PART: 7, ENABLED: 9,
    STORED: 10, EMITTED: 10, WAITS: 13, TOO_MUCH: 13, BELOW_ZERO: 13, WRONG: 13, NO_RATE: 14}


def rule_of(reason: str | None) -> Rule | None:
    """The rule behind a reason; null for one a person wrote in their own words."""
    return next((RULES[number] for start, number in RULE_OF_REASON.items() if reason and reason.startswith(start)), None)
