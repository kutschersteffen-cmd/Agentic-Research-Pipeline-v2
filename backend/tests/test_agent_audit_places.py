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


def test_german_text_finds_the_same_places():
    assert _places("Apple Inc., Gegen das Management: 3 von 24", german=True) == [("3", "Apple Inc.: Gegen das Management"), ("24", "Apple Inc.: Stimmen")]
    assert _places("Für 15 weitere ist kein Grund gespeichert.", german=True) == [("15", "Kein Grund gespeichert")]


def test_a_stored_reason_is_not_taken_for_no_stored_reason():
    figures = [Figure("with_published_reason", 12), Figure("no_reason", 9)]
    assert _places("12 votes with a stored reason. For 9 more no reason is stored.", figures=figures) == [("12", "With a reason"), ("9", "No reason stored")]
