"""The VOICE rule (spec `voice-influence`, decisions 10 to 14): 17 yes-or-no tests over the record of one goal, and the
level and class that follow. Pure: it takes the record and reads nothing. A test without data never counts as met, so the
level is a minimum."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from arp.domains.stewardiq.voice.words import TOP_LEVELS, WRITTEN_TYPES, GoalType, Level, Role

State = Literal["yes", "no", "no_data"]
CLUES_NEEDED, COMPANY_CLUES_NEEDED, MIN_DAYS, MAX_DAYS = 3, 1, 30, 730
CLUE_CONTACT_DAYS, OBSTACLE_CONTACT_DAYS = 3, 2


@dataclass(frozen=True)
class CountedContact:
    day: date
    type: str
    level: str | None = None
    answer_requested: bool | None = None
    started_by: str | None = None
    about_obstacle: bool | None = None


@dataclass(frozen=True)
class Dated:
    """A stored document of the company or of ours."""

    document: str
    day: date


@dataclass(frozen=True)
class Change(Dated):
    proven: int
    total: int


@dataclass(frozen=True)
class Recognition(Dated):
    quote: str


@dataclass(frozen=True)
class GoalRecord:
    """Everything the rule reads of one goal; what was excluded is not in it."""

    role: Role
    is_dialogue: bool = False
    has_goal: bool = True
    has_reason: bool = True
    active: bool = True
    not_achieved: bool = False
    contacts: tuple[CountedContact, ...] = ()
    kept_promise: bool = False
    promise_days: tuple[date, ...] = ()
    escalation_days: tuple[date, ...] = ()
    goal_type: GoalType | None = None
    terms: tuple[str, ...] = ()
    change: Change | None = None
    added_value: str | None = None
    obstacle: Dated | None = None
    obstacle_removed: Dated | None = None
    recognition: Recognition | None = None
    names: tuple[str, ...] = ()


@dataclass(frozen=True)
class Result:
    state: State
    text: str
    by_need: bool = False  # the answer is that of a test it needs


@dataclass(frozen=True)
class Assessment:
    tests: dict[str, Result]
    clues: list[Result]
    criteria: dict[str, State]
    level: Level | None
    voice_class: str | None
    missing: str | None


def _yes(text: str) -> Result:
    return Result("yes", text)


def _no(text: str) -> Result:
    return Result("no", text)


def _no_data(text: str) -> Result:
    return Result("no_data", text)


def _on(day: date) -> str:
    return f"{day.day} {day:%b %Y}"


def _days(n: int) -> str:
    return "1 day" if n == 1 else f"{n} days"


@dataclass
class _Case:
    """One goal while its tests are answered, with the days several tests look at."""

    r: GoalRecord
    contacts: list[CountedContact] = field(init=False)
    before_change: list[CountedContact] = field(init=False)
    first: date | None = field(init=False)
    change_day: date | None = field(init=False)
    clues: list[Result] = field(init=False)

    def __post_init__(self) -> None:
        self.contacts = sorted(self.r.contacts, key=lambda c: c.day)
        self.first = self.contacts[0].day if self.contacts else None
        self.change_day = self.r.change.day if self.r.change else None
        self.before_change = [c for c in self.contacts if self.is_before_change(c.day)]
        self.clues = _clues(self)

    def is_before_change(self, day: date) -> bool:
        return self.change_day is None or day < self.change_day


# ---- the 17 tests; each is asked only once the tests it needs are yes


def _request_on_record(c: _Case) -> Result:
    if c.r.is_dialogue:
        return _no("Recorded as a dialogue")
    if not c.r.has_goal:
        return _no_data("Goal is not recorded")
    return _yes("Goal and reason are on record") if c.r.has_reason else _no_data("Reason is not recorded")


def _first_contact(c: _Case) -> Result:
    return _yes(f"{c.contacts[0].type}, {_on(c.first)}") if c.contacts else _no_data("No contact counts for this goal yet")


def _answer_asked_for(c: _Case) -> Result:
    if exchange := next((x for x in c.contacts if x.type not in WRITTEN_TYPES), None):
        return _yes(f"{exchange.type} on {_on(exchange.day)} is itself an exchange")
    if asked := next((x for x in c.contacts if x.answer_requested), None):
        return _yes(f"Answer requested in writing, {_on(asked.day)}")
    if any(x.answer_requested is None for x in c.contacts):
        return _no_data("Whether we asked for an answer is not recorded")
    return _no("No answer requested")


def _later_contact(c: _Case) -> Result:
    later = next((x for x in c.contacts if x.day > c.first), None)
    return _yes(f"{later.type}, {_on(later.day)}") if later else _no("No contact on a later day")


def _goal_reached(c: _Case) -> Result:
    if c.r.change:
        return _yes(f"{c.r.change.proven} of {c.r.change.total} sub-targets proven")
    if c.r.kept_promise:
        return _yes("A linked promise was kept")
    if c.r.active:
        return _no("Goal is open, no sub-target proven")
    return _no("Goal closed as not reached") if c.r.not_achieved else _no_data("Proof of the result is not recorded")


def _proof_of_change(c: _Case) -> Result:
    return _yes(f"{c.r.change.document}, {_on(c.change_day)}") if c.r.change else _no_data("Document and date of the change are not recorded")


def _not_too_early(c: _Case) -> Result:
    after = (c.change_day - c.first).days
    if after < 0:
        return _no(f"Published {_days(-after)} before the first contact")
    return (_yes if after >= MIN_DAYS else _no)(f"{_days(after)} after the first contact, at least {MIN_DAYS} needed")


def _not_too_late(c: _Case) -> Result:
    if not c.before_change:
        return _no("No contact before the change")
    after = (c.change_day - c.before_change[-1].day).days
    return (_yes if after <= MAX_DAYS else _no)(f"{_days(after)} after the last contact, at most {MAX_DAYS} allowed")


def _our_added_value(c: _Case) -> Result:
    if c.r.role == "passive":
        return _no("Passive support ends at level 3")
    return _yes(c.r.added_value) if c.r.added_value else _no_data("Our added value is not recorded")


def _enough_clues(c: _Case) -> Result:
    met, open_ = (sum(x.state == state for x in c.clues) for state in ("yes", "no_data"))
    text = f"{met} of 5 clues, {CLUES_NEEDED} needed"
    if met >= CLUES_NEEDED:
        return _yes(text)
    if met + open_ >= CLUES_NEEDED:
        unknown = next(x.text for x in c.clues if x.state == "no_data")
        return _no_data(f"{text}. {unknown}")
    return _no(text)


def _clue_from_company(c: _Case) -> Result:
    met = sum(x.state == "yes" for x in c.clues[3:])
    return _yes("Clue 4 or clue 5 is met") if met >= COMPANY_CLUES_NEEDED else _no("Neither clue 4 nor clue 5 is met")


def _obstacle_on_record(c: _Case) -> Result:
    return _yes(f"{c.r.obstacle.document}, {_on(c.r.obstacle.day)}") if c.r.obstacle else _no("No obstacle on record")


def _worked_on_together(c: _Case) -> Result:
    on = len({x.day for x in c.before_change if x.about_obstacle})
    text = f"Contacts about it on {_days(on)}, {OBSTACLE_CONTACT_DAYS} needed"
    return _yes(text) if on >= OBSTACLE_CONTACT_DAYS else _no(text)


def _obstacle_removed(c: _Case) -> Result:
    removed = c.r.obstacle_removed
    if not removed:
        return _no_data("Document on the removal is not recorded")
    if removed.day < c.r.obstacle.day:
        return _no("Dated before the obstacle")
    if c.change_day and removed.day > c.change_day:
        return _no("Removed after the change")
    return _yes(f"{removed.document}, {_on(removed.day)}")


def _company_document(c: _Case) -> Result:
    found = c.r.recognition
    if not found:
        return _no("No company document on record")
    if not c.first:
        return _no_data("No contact counts for this goal yet")
    return _yes(f"{found.document}, {_on(found.day)}") if found.day >= c.first else _no("Dated before the first contact")


def plain(text: str) -> str:
    """For comparing: without case, and with every line break or run of spaces as one space."""
    return " ".join(text.split()).lower()


def _names_us(c: _Case) -> Result:
    if not c.r.names:
        return _no_data("Our name in company documents is not set")
    named = any(re.search(rf"(?<!\w){re.escape(plain(n))}(?!\w)", plain(c.r.recognition.quote)) for n in c.r.names)
    return _yes("The quote names us") if named else _no("Our name is not in the quote")


def _names_goal(c: _Case) -> Result:
    if not c.r.terms:
        return _no_data("Request of the goal is not recorded")
    named = any(plain(t) in plain(c.r.recognition.quote) for t in c.r.terms)
    return _yes("A key term of the goal is in the quote") if named else _no("No key term of the goal is in the quote")


@dataclass(frozen=True)
class RuleTest:
    name: str
    needs: tuple[str, ...]
    answer: Callable[[_Case], Result]


# In an order in which every test comes after those it needs.
TESTS: dict[str, RuleTest] = {
    "1.1": RuleTest("Request on record", (), _request_on_record),
    "1.2": RuleTest("First contact", (), _first_contact),
    "1.3": RuleTest("Answer asked for", ("1.2",), _answer_asked_for),
    "2.1": RuleTest("Later contact", ("1.2",), _later_contact),
    "3.1": RuleTest("Goal reached or partly reached", (), _goal_reached),
    "3.2": RuleTest("Proof of the change", ("3.1",), _proof_of_change),
    "3.3": RuleTest("Not too early", ("3.2", "1.2"), _not_too_early),
    "3.4": RuleTest("Not too late", ("3.2", "1.2"), _not_too_late),
    "4.1": RuleTest("Our added value", (), _our_added_value),
    "4A.1": RuleTest("Enough clues", ("1.2",), _enough_clues),
    "4A.2": RuleTest("A clue from the company", ("1.2",), _clue_from_company),
    "4B.1": RuleTest("Obstacle on record", (), _obstacle_on_record),
    "4B.2": RuleTest("Worked on together", ("4B.1",), _worked_on_together),
    "4B.3": RuleTest("Obstacle removed", ("4B.1",), _obstacle_removed),
    "5.1": RuleTest("Company document", (), _company_document),
    "5.2": RuleTest("Names us", ("5.1",), _names_us),
    "5.3": RuleTest("Names the goal", ("5.1",), _names_goal),
}
CLUE_NAMES = ("Repeated contact", "Top-level contact", "Escalation", "Company came to us", "Promise before the change")


def _clues(c: _Case) -> list[Result]:
    if not c.first:
        return [_no_data("No contact counts for this goal yet")] * len(CLUE_NAMES)
    return [_repeated_contact(c), _top_level_contact(c), _escalated(c), _company_came(c), _promised(c)]


def _repeated_contact(c: _Case) -> Result:
    on = len({x.day for x in c.before_change})
    return (_yes if on >= CLUE_CONTACT_DAYS else _no)(f"Contacts on {_days(on)}, {CLUE_CONTACT_DAYS} needed")


def _top_level_contact(c: _Case) -> Result:
    if top := next((x for x in c.before_change if x.level in TOP_LEVELS), None):
        return _yes(f"{top.level}, {_on(top.day)}")
    if any(x.level is None for x in c.before_change):
        return _no_data("Level of the contact person is not recorded")
    return _no("No contact at one of these levels")


def _escalated(c: _Case) -> Result:
    day = next((d for d in sorted(c.r.escalation_days) if d >= c.first and c.is_before_change(d)), None)
    return _yes(f"Escalated, {_on(day)}") if day else _no("No escalation in this time")


def _company_came(c: _Case) -> Result:
    came = next((x for x in c.before_change if x.day > c.first and x.started_by == "company"), None)
    return _yes(f"{came.type}, {_on(came.day)}") if came else _no("No later contact started by the company")


def _promised(c: _Case) -> Result:
    day = next((d for d in sorted(c.r.promise_days) if d > c.first and c.is_before_change(d)), None)
    return _yes(f"Promise of {_on(day)}") if day else _no("No linked promise in this time")


# ---- from the tests to the level

CRITERIA: dict[str, tuple[str, ...]] = {
    "request": ("1.1", "1.2", "1.3"), "follow_up": ("2.1",), "outcome": ("3.1", "3.2", "3.3", "3.4"),
    "clues": ("4.1", "4A.1", "4A.2"), "obstacle": ("4.1", "4B.1", "4B.2", "4B.3"), "recognised": ("4.1", "5.1", "5.2", "5.3")}
_BELOW = {"follow_up": "request", "outcome": "follow_up", "clues": "outcome", "obstacle": "outcome", "recognised": "outcome"}
_LEVEL_OF: dict[str, Level] = {"request": "1", "follow_up": "2", "outcome": "3", "clues": "4A", "obstacle": "4B", "recognised": "5"}


def assess(record: GoalRecord) -> Assessment:
    case = _Case(record)
    tests: dict[str, Result] = {}
    for test_id, test in TESTS.items():
        blocked = next((n for n in test.needs if tests[n].state != "yes"), None)
        tests[test_id] = Result(tests[blocked].state, f"Needs test {blocked}.", by_need=True) if blocked else test.answer(case)
    criteria = _criteria(tests)
    met = [name for name in CRITERIA if criteria[name] == "yes"]
    level = _LEVEL_OF[met[-1]] if met else None
    voice_class = "Not an engagement" if level is None and record.is_dialogue else voice_class_of(level, record.goal_type, record.role)
    needs_goal_type = level is not None and voice_class is None
    missing = "Request of the goal" if needs_goal_type else _missing(tests, criteria, met[-1] if met else None)
    return Assessment(tests, case.clues, criteria, level, voice_class, missing)


def _criteria(tests: dict[str, Result]) -> dict[str, State]:
    out: dict[str, State] = {}
    for name, ids in CRITERIA.items():
        states = {tests[i].state for i in ids}
        state: State = "no" if "no" in states else "no_data" if "no_data" in states else "yes"
        below = out[_BELOW[name]] if name in _BELOW else "yes"
        out[name] = below if state != "no" and below != "yes" else state
    return out


def voice_class_of(level: Level | None, goal_type: GoalType | None, role: Role) -> str | None:
    """The class of the FIR grid (page 32); None where it depends on a goal type that is not known."""
    if level is None:
        return None
    if level == "1":
        return "No influence"
    if level == "2" or role == "passive":
        return "Signal"
    if level == "3":
        return goal_type and ("Signal" if goal_type == "Transparency" else "Contributory")
    if role == "active":
        return "Contributory"
    return goal_type and ("Contributory" if goal_type == "Transparency" else "Transformation")


def _missing(tests: dict[str, Result], criteria: dict[str, State], reached: str | None) -> str | None:
    """What a person can add to get further: the first test without data in the first criterion above the level."""
    names = list(CRITERIA)
    for name in names[names.index(reached) + 1 if reached else 0:]:
        if criteria[name] == "no_data":
            return next((tests[i].text for i in CRITERIA[name] if tests[i].state == "no_data" and not tests[i].by_need), None)
        if criteria[name] == "no" and name in ("request", "follow_up", "outcome"):
            return None
    return None
