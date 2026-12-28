"""Where a number of an answer stands (spec agent-audit-trail, AC-11, AC-16): only a place that the text names, else none."""
from __future__ import annotations

from dataclasses import asdict

import pytest

from arp.agent.audit_trail import _numbers, read_step
from arp.agent.audit_words import Words
from arp.platform.semantic.working import Figure, Working

FIGURES = [
    Figure("votes", 40), Figure("against_management", 28), Figure("with_published_reason", 13), Figure("no_reason", 15), Figure("Apple Inc.: votes", 24),
    Figure("Apple Inc.: against_management", 3), Figure("Nucor Corporation: votes", 3), Figure("Nucor Corporation: against_management", 3),
    Figure("board_independence", 9), Figure("board_independence: only_reason", 1), Figure("Apple Inc.: board_independence", 7),
    Figure("remuneration", 4), Figure("Apple Inc.: remuneration", 1),
]


def _places(text: str, german: bool = False, figures: list[Figure] | None = None) -> list[tuple[str, str | None]]:
    say = Words(german)
    entry = {"capability": "query_votes", "asked": {}, "used": {}, "result": {}, "error": None, "seconds": 0.1, "workings": [asdict(Working("count_votes", ["group"], [], figures or FIGURES))]}
    return [(n.number, n.found and n.found.removeprefix("Step 1, ").removeprefix("Schritt 1, ")) for n in _numbers(text, [read_step(entry, say)], "", say)]


@pytest.mark.parametrize(("text", "found"), [
    ("Apple: 3 of 24 votes against management.", [("3", "Apple Inc.: Against management"), ("24", "Apple Inc.: Votes")]),
    ("Nucor: 3 of 3 votes against management.", [("3", "Nucor Corporation: Against management"), ("3", "Nucor Corporation: Votes")]),
    ("We voted against management 28 times. For 15 of these no reason is stored.", [("28", "Against management"), ("15", "No reason stored")]),
    ("Microsoft: 24 votes.", [("24", None)]),  # another company has this value
    ("Nucor: 24 votes.", [("24", None)]),
    ("At Apple 99 votes.", [("99", None)]),
])
def test_a_place_needs_the_name_the_text_gives(text, found):
    assert _places(text) == found


def test_a_subject_named_after_the_number_does_not_take_it():
    figures = [Figure("Apple Inc.: votes", 13), Figure("Apple Inc.: against_management", 11), Figure("Apple Inc.: Pay: votes", 1), Figure("Apple Inc.: Pay: against_management", 1),
               Figure("Apple Inc.: Auditor: votes", 11), Figure("Apple Inc.: Auditor: against_management", 11)]
    assert _places("Apple Inc.: 11 of 13 against management (pay 1 of 1, auditor 11 of 11)", figures=figures) == [
        ("11", "Apple Inc.: Against management"), ("13", "Apple Inc.: Votes"), ("1", "Apple Inc.: Pay: Against management"), ("1", "Apple Inc.: Pay: Votes"),
        ("11", "Apple Inc.: Auditor: Against management"), ("11", "Apple Inc.: Auditor: Votes")]


def test_all_votes_with_a_reason_are_not_those_with_this_reason():
    assert _places("7 of 7 votes with a stored reason name a lack of independence.", figures=[Figure("with_published_reason", 7), Figure("A lack of independence", 7)])[1] == ("7", "With a reason")


def test_two_companies_with_the_same_short_name_need_their_full_one():
    figures = [Figure("Siemens AG: votes", 9), Figure("Siemens Limited: votes", 9), Figure("Siemens Limited: against_management", 3)]
    assert _places("Siemens AG: 9 votes", figures=figures) == [("9", "Siemens AG: Votes")]
    assert _places("Siemens AG: 3 votes", figures=figures) == _places("Siemens: 3 votes", figures=figures) == [("3", None)]


def test_a_digit_inside_another_number_is_not_the_number():
    figures = [Figure("2024: A lack of independence", 0), Figure("2024: votes", 28)]
    assert _places("2024, A lack of independence: 0", figures=figures) == [("0", "2024: A lack of independence")]


def test_a_measure_named_before_the_number_wins():
    figures = [Figure("votes", 2), Figure("meetings", 2), Figure("against_share", 0.0), Figure("against_management", 0)]
    assert _places("2 votes (meetings: 2)", figures=figures) == [("2", "Votes"), ("2", "Meetings")]
    assert _places("2 votes (meetings: 2)", figures=figures[:1]) == [("2", "Votes"), ("2", None)]
    assert _places("0.0% of the votes", figures=[figures[0], figures[3]]) == [("0.0%", None)]


def test_a_company_without_this_value_is_not_given_the_total():
    assert _places("Nucor: 28 votes against management.") == [("28", None)]


def test_a_percentage_is_the_share_and_not_the_count():
    assert _places("0 of 10 against management (0.0%)", figures=[Figure("votes", 10), Figure("against_management", 0), Figure("against_share", 0.0)]) == [
        ("0", "Against management"), ("10", "Votes"), ("0.0%", "Share against management, %")]


def test_german_text_finds_the_same_places():
    assert _places("Apple Inc., Gegen das Management: 3 von 24", german=True) == [("3", "Apple Inc.: Gegen das Management"), ("24", "Apple Inc.: Stimmen")]
    assert _places("Für 15 weitere ist kein Grund gespeichert.", german=True) == [("15", "Kein Grund gespeichert")]


def test_a_stored_reason_is_not_taken_for_no_stored_reason():
    figures = [Figure("with_published_reason", 12), Figure("no_reason", 9)]
    assert _places("12 votes with a stored reason. For 9 more no reason is stored.", figures=figures) == [("12", "With a reason"), ("9", "No reason stored")]
