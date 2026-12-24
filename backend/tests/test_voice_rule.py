"""Spec voice-influence, slice 1: the VOICE rule alone, without a database."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import pytest

from arp.domains.stewardiq.voice.rule import (
    Assessment,
    Change,
    CountedContact,
    Dated,
    GoalRecord,
    Recognition,
    assess,
    voice_class_of,
)

DAY_0 = date(2024, 1, 10)
CASES = json.loads((Path(__file__).parent / "data" / "voice_rule_cases.json").read_text())


def at(n: int) -> date:
    return DAY_0 + timedelta(days=n)


def contact(n: int, type: str = "Meeting", **details) -> CountedContact:
    return CountedContact(at(n), type, **details)


def record_of(case: dict) -> GoalRecord:
    """A case counts its days from the first contact."""
    def dated(cls, fields: dict):
        return cls(**{**fields, "day": at(fields["day"])})

    given = dict(case)
    kinds = {"change": Change, "obstacle": Dated, "obstacle_removed": Dated, "recognition": Recognition}
    given |= {k: dated(cls, given[k]) for k, cls in kinds.items() if k in given}
    given |= {k: tuple(at(n) for n in given.get(k, [])) for k in ("promise_days", "escalation_days")}
    given |= {"contacts": tuple(dated(CountedContact, c) for c in given["contacts"]), "terms": tuple(given["terms"]), "names": tuple(given["names"])}
    return GoalRecord(**given)


G3 = GoalRecord(role="bilateral", contacts=(contact(0), contact(10), contact(20)), added_value="Benchmark", goal_type="Strategic",
                change=Change("Press release", at(60), 1, 1))


def states(found: Assessment, *ids: str) -> list[str]:
    return [found.tests[i].state for i in ids]


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["name"])
def test_the_boundary_cases_of_the_prototype(case):  # AC-23
    assert assess(record_of(case["record"])).level == case["expected"]


def test_there_are_24_cases():
    assert len(CASES) == 24


def test_three_clues_without_one_from_the_company_are_not_enough():  # AC-15
    contacts = (contact(0, level="Board / Chair"), *G3.contacts[1:])
    found = assess(replace(G3, contacts=contacts, escalation_days=(at(15),)))
    assert [c.state for c in found.clues] == ["yes", "yes", "yes", "no", "no"]
    assert (found.tests["4A.2"].state, found.level) == ("no", "3")


@pytest.mark.parametrize(("day", "state"), [(-1, "no"), (0, "yes"), (59, "yes"), (60, "no")])
def test_an_escalation_counts_from_the_first_contact_until_the_change(day, state):
    assert assess(replace(G3, escalation_days=(at(day),))).clues[2].state == state


@pytest.mark.parametrize(("day", "state"), [(0, "no"), (1, "yes"), (59, "yes"), (60, "no")])
def test_a_promise_counts_from_the_day_after_the_first_contact_until_the_change(day, state):
    assert assess(replace(G3, promise_days=(at(day),))).clues[4].state == state


def test_the_first_contact_is_no_clue_that_the_company_came_to_us():
    assert assess(replace(G3, contacts=(contact(0, started_by="company"), contact(10)))).clues[3].state == "no"
    assert assess(replace(G3, contacts=(contact(0), contact(10, started_by="company")))).clues[3].state == "yes"


def test_clues_look_at_all_contacts_while_there_is_no_change():
    assert assess(replace(G3, change=None, contacts=(contact(0), contact(10), contact(900)))).clues[0].state == "yes"
    assert assess(replace(G3, contacts=(contact(0), contact(10), contact(60)))).clues[0].state == "no"


@pytest.mark.parametrize(("contacts", "state"), [
    ([contact(0, "Email")], "no_data"), ([contact(0, "Email", answer_requested=False)], "no"),
    ([contact(0, "Email", answer_requested=False), contact(1, "Email")], "no_data"),
    ([contact(0, "Email"), contact(1, "Email", answer_requested=True)], "yes"), ([contact(0, "Email"), contact(1, "Call")], "yes"), ([], "no_data")])
def test_whether_we_asked_for_an_answer(contacts, state):
    assert states(assess(replace(G3, contacts=tuple(contacts))), "1.3") == [state]


def test_a_test_takes_the_answer_of_the_one_it_needs():
    found = assess(replace(G3, change=None))
    assert states(found, "3.1", "3.2", "3.3") == ["no", "no", "no"]
    assert found.tests["3.3"].text == "Needs test 3.2."
    closed = assess(replace(G3, change=None, active=False))
    assert states(closed, "3.1", "3.2", "3.4") == ["no_data"] * 3
    kept = assess(replace(G3, change=None, kept_promise=True))
    assert states(kept, "3.1", "3.2") == ["yes", "no_data"]
    assert kept.missing == kept.tests["3.2"].text


OBSTACLE = {"obstacle": Dated("Meeting minutes", at(50)), "contacts": tuple(contact(n, about_obstacle=True) for n in (0, 10))}


@pytest.mark.parametrize(("day", "state"), [(None, "no_data"), (49, "no"), (50, "yes"), (60, "yes"), (61, "no")])
def test_the_removal_lies_between_the_obstacle_and_the_change(day, state):  # AC-76
    removed = None if day is None else Dated("Press release", at(day))
    found = assess(replace(G3, **OBSTACLE, obstacle_removed=removed))
    assert (found.tests["4B.3"].state, found.level) == (state, "4B" if state == "yes" else "3")


def test_contacts_about_the_obstacle_count_by_day_and_before_the_change():
    same_day = (contact(0, about_obstacle=True), contact(0, about_obstacle=True), contact(60, about_obstacle=True))
    assert states(assess(replace(G3, **{**OBSTACLE, "contacts": same_day})), "4B.2") == ["no"]


def recognised(quote: str, day: int = 70, **changes) -> Assessment:
    given = {"names": ("Example House",), "terms": ("target",), **changes}
    return assess(replace(G3, recognition=Recognition("Press release", at(day), quote), **given))


@pytest.mark.parametrize(("quote", "changes", "answers"), [
    ("Thanks to EXAMPLE house for the target", {}, ["yes", "yes", "yes"]),
    ("Thanks to Example Houses for the target", {}, ["yes", "no", "yes"]),
    ("Thanks to Example House", {}, ["yes", "yes", "no"]),
    ("Thanks to Example House for the target", {"names": ()}, ["yes", "no_data", "yes"]),
    ("Thanks to Example House for the target", {"terms": ()}, ["yes", "yes", "no_data"]),
    ("Thanks to Example House for the target", {"day": -1}, ["no", "no", "no"]),
    ("Thanks to Example House for the target", {"day": 0}, ["yes", "yes", "yes"])])
def test_the_recognition_names_us_and_the_goal(quote, changes, answers):
    found = recognised(quote, **changes)
    assert states(found, "5.1", "5.2", "5.3") == answers
    assert found.level == ("5" if answers == ["yes"] * 3 else "3")


def test_without_a_contact_nothing_after_it_has_data():  # AC-74
    found = recognised("Example House", contacts=())
    assert states(found, "2.1", "4A.2", "5.1") == ["no_data"] * 3
    assert {c.state for c in found.clues} == {"no_data"}
    assert (found.level, found.missing) == (None, found.tests["1.2"].text)


def test_a_dialogue_is_no_engagement():  # AC-36
    found = assess(replace(G3, is_dialogue=True, has_reason=False))
    assert (found.level, found.voice_class, found.tests["1.1"].state, found.missing) == (None, "Not an engagement", "no", None)


@pytest.mark.parametrize(("level", "goal_type", "role", "expected"), [
    (None, "Strategic", "bilateral", None), ("1", None, "lead", "No influence"), ("2", None, "bilateral", "Signal"),
    ("3", "Transparency", "bilateral", "Signal"), ("3", "Operational", "active", "Contributory"), ("3", None, "bilateral", None),
    ("3", None, "passive", "Signal"), ("4A", "Transparency", "lead", "Contributory"), ("4B", "Operational", "lead", "Transformation"),
    ("5", "Strategic", "bilateral", "Transformation"), ("5", "Strategic", "active", "Contributory"), ("4A", None, "active", "Contributory"),
    ("4A", None, "bilateral", None)])
def test_the_class_grid_of_the_method(level, goal_type, role, expected):
    assert voice_class_of(level, goal_type, role) == expected


def test_what_is_missing_is_named_once():
    assert assess(replace(G3, goal_type=None)).missing == "Request of the goal"
    assert assess(replace(G3, goal_type=None, change=None)).missing is None  # open, nothing to add yet
    assert assess(replace(G3, change=None, active=False)).missing == "Proof of the result is not recorded"
    clues = assess(replace(G3, added_value=None, promise_days=(at(10),)))
    assert (clues.level, clues.missing) == ("3", "Our added value is not recorded")
    levels = assess(replace(G3, promise_days=(at(10),)))
    assert levels.missing == "2 of 5 clues, 3 needed. Level of the contact person is not recorded"
    assert assess(replace(G3, change=None, has_reason=False)).missing == "Reason is not recorded"
