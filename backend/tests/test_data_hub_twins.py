"""Names listed twice (spec `data-hub`, decision 30)."""

from __future__ import annotations

from uuid import uuid4

import pytest

from arp.domains.data_hub.states.twins import name_key, twins


@pytest.mark.parametrize(("one", "other"), [
    ("Lindt & Sprüngli A.G.", "LINDT SPRÜNGLI AG"),
    ("Merck KGaA", "Merck & Co., Inc."),
    ("L'Oréal S.A.", "LOréal"),
    ("Rio Tinto plc", "Rio  Tinto Limited"),
])  # fmt: skip
def test_case_punctuation_and_legal_form_do_not_count(one, other):
    assert name_key(one) == name_key(other)


@pytest.mark.parametrize(("one", "other"), [("BMW Group", "BMW"), ("Beta (Sweden)", "Beta"), ("SE Energy", "Energy")])
def test_other_words_count(one, other):
    assert name_key(one) != name_key(other)


def test_a_name_that_is_only_a_legal_form_stays():
    assert name_key("Company") == "company"
    assert twins([(uuid4(), "..."), (uuid4(), "--")], set()) == []


def test_a_company_leaves_its_group_when_kept_apart_from_every_other_one():
    a, b, c = uuid4(), uuid4(), uuid4()
    companies = [(a, "Gamma AG"), (b, "Gamma"), (c, "GAMMA INC"), (uuid4(), "Delta")]
    assert twins(companies, set()) == [[a, b, c]]
    assert twins(companies, {frozenset((a, b))}) == [[a, b, c]]
    assert twins(companies, {frozenset((a, b)), frozenset((a, c))}) == [[b, c]]
    assert twins(companies, {frozenset((a, b)), frozenset((a, c)), frozenset((b, c))}) == []
