"""A written answer against the reads it was written from (`arp/agent/answer_check.py`, spec agent-layer-parity)."""
import pytest

from arp.agent.answer_check import unsupported, without

READS = [{"rows": [{"company_name": "RWE AG", "field_name": "Walk share", "value": 38.2, "period_end": "2025-12-31"},
                   {"company_name": "BASF SE", "field_name": "Walk share", "value": 32.4, "period_end": "2025-12-31"},
                   {"company_name": "DEUTSCHE BANK AG", "value": 7.5}, {"company_name": "DEUTSCHE TELEKOM N AG", "value": 9.5}],
          "columns": [{"key": "Revenue", "total": 600}], "companies_without_value": ["E.ON SE"]}]


@pytest.mark.parametrize("text", [
    "RWE has a walk share of 38.2 % and BASF of 32.4 %.",
    "38.2 % for RWE and 32.4 % for BASF.",
    "BASF trails RWE with 32.4 % against 38.2 %.",
    "RWE leads with 38.2 % in 2025.",
    "The highest share is 38.2 %, the lowest 32.4 %.",  # no company named
    "In total they make 600.",
    "The 4 companies are compared.",  # the length of the list
    "The top 10 companies hold it.",  # from the question
    "Deutsche Bank stands at 7.5, Deutsche Telekom at 9.5.",
    "RWE liegt bei 38,2 %.",
])
def test_a_true_answer_passes(text):
    assert unsupported(text, READS, "Show the top 10") == []


@pytest.mark.parametrize("text, numbers", [
    ("RWE has a walk share of 40.1 %.", (40.1,)),
    ("BASF has a walk share of 38.2 %.", (38.2,)),  # RWE's figure
    ("RWE has 32.4 % and BASF 38.2 %.", (32.4, 38.2)),  # swapped
    ("Deutsche Bank stands at 9.5.", (9.5,)),
    ("RWE has 38.2 % and E.ON 38.2 %.", (38.2,)),  # nothing is stored for E.ON
])
def test_a_wrong_or_misplaced_figure_is_found(text, numbers):
    assert [w.numbers for w in unsupported(text, READS, "q")] == [numbers]


def test_only_the_wrong_sentence_goes_with_a_heading_that_stood_over_it():
    text = "## Bottom line\nRWE leads with 38.2 %. BASF has 50 %.\n\n## Trend\n- It rose by 12 points.\n"
    wrong = unsupported(text, READS, "q")
    assert [w.sentence for w in wrong] == ["BASF has 50 %.", "- It rose by 12 points."]
    assert without(text, wrong) == "## Bottom line\nRWE leads with 38.2 %."


@pytest.mark.parametrize("text", [
    "RWE grew from 38.2 to 40.5, ahead of BASF.",  # two numbers of one company beside two names
    "The highest value in the United States is 38.2.", "Target emissions fell by 38.2 %.",  # words, not UNITED RENTALS and TARGET CORP
    "RWE and BASF stand at 38.2 % and 32.4 % respectively.",
])
def test_a_true_sentence_is_not_taken_for_a_misplaced_figure(text):
    more = [*READS, {"rows": [{"company": "RWE AG", "value": 40.5}, {"company": "UNITED RENTALS INC", "value": 15}, {"company": "TARGET CORP", "value": 7}]}]
    assert unsupported(text, more, "q") == []


def test_a_swap_said_in_turn_is_found():
    assert [w.numbers for w in unsupported("RWE and BASF stand at 32.4 % and 38.2 % respectively.", READS, "q")] == [(32.4, 38.2)]


def test_an_abbreviation_does_not_end_a_sentence():
    text = "RWE hatte 99,5 Mrd. EUR im Jahr 2025. BASF folgt."
    assert without(text, unsupported(text, READS, "q")) == "BASF folgt."
