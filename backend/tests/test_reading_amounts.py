"""`amount` of a business in a company reading (spec chart-reading-aid-flow-waterfall, slice 3): all or none."""

import pytest

from arp.domains.rd_lab.theme_builder.reading import _amounts
from arp.research.company_reading import ProvenBusiness

ITRON = [
    ("$447,081 thousand (2025)", "partly"), ("$1,557,321 thousand (2025)", "partly"),
    ("$359,743 thousand (2025)", "partly"), ("$3,049 thousand (2025)", "no"),
]


def businesses(rows):
    return [ProvenBusiness(name=f"B{i}", revenue=revenue, matches=matches) for i, (revenue, matches) in enumerate(rows)]


def test_the_itron_example_gets_its_numbers():
    assert _amounts(businesses(ITRON), 0, 99.9) == [447081, 1557321, 359743, 3049]


@pytest.mark.parametrize("rows", [
    [("$447,081 thousand", "partly"), ("$2 million", "partly"), ("$3,049 thousand", "no")],  # two units
    [("$60 million", "fully"), ("not stated", "no")],  # one has no number
    [("$60 million", "fully")],  # one business
    [("$60 million", "fully"), ("($40 million)", "no")],  # in brackets
    [("$60 million", "fully"), ("-$40 million", "no")],  # negative
    [("$0 million", "fully"), ("$0 million", "no")],  # sum is 0
])
def test_a_reading_that_cannot_be_compared_has_no_amounts(rows):
    assert _amounts(businesses(rows), 0, 100) == [None] * len(rows)


@pytest.mark.parametrize("revenue", ["({}60 million)", "-{}60 million", "−{}60 million", "({}60 million", "{}-60 million"])
def test_a_bracket_or_minus_before_a_code_still_makes_every_amount_none(revenue):
    rows = [(revenue.format("EUR "), "fully"), (revenue.format("EUR ").replace("60", "40"), "no")]
    assert _amounts(businesses(rows), 60, 60) == [None, None]  # the shares agree, so only the sign can refuse them


def test_a_code_before_the_number_is_no_reason_to_refuse():
    assert _amounts(businesses([("EUR 60 million", "fully"), ("EUR 40 million", "no")]), 60, 60) == [60, 40]


def test_the_amounts_must_give_the_share_of_the_reading():
    rows = [("$60 million", "fully"), ("$40 million", "no")]
    assert _amounts(businesses(rows), 75, 75) == [None, None]
    assert _amounts(businesses(rows), 60.9, 60.9) == [60, 40]
    assert _amounts(businesses(rows), 61.1, 61.1) == [None, None]


def test_without_a_share_there_are_no_amounts():
    rows = [("$60 million", "fully"), ("$40 million", "no")]
    assert _amounts(businesses(rows), None, 60) == [None, None]
    assert _amounts(businesses(rows), 60, None) == [None, None]
