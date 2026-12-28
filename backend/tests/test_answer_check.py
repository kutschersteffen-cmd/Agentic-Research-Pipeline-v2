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


LOSSES = [{"rows": [{"company": "INTEL CORP", "Net income, USD million": -18756.0}, {"company": "FORD MOTOR", "Net income, USD million": 5879.0},
                    {"company": "BOEING", "Net income, USD million": -11817.0}, {"company": "SAP", "Revenue, USD million": 41560.0},
                    {"company": "BMW", "Revenue, USD million": 153770.0}, {"company": "SIEMENS N AG", "Revenue growth": -5.2},
                    {"company": "MCDONALD'S CORP", "Revenue, USD million": 26885.0}]}]


@pytest.mark.parametrize("text, numbers", [
    ("SAP's revenue was 153,770 USD million.", (153770,)),
    ("BMW’s revenue was 41,560 USD million.", (41560,)),
    ("BMWs Umsatz betrug 41.560 Mio. USD.", (41_560_000,)),
    ("Siemens' revenue was 41,560 USD million.", (41560,)),
    ("McDonald's had 41,560 USD million.", (41560,)),
    ("Intel earned 18,756 USD million.", (18756,)),
    ("Boeing made a net loss of 18,756 USD million.", (18756,)),  # Intel's
    ("Ford lost 2,000 USD million, while Intel earned 18,756 USD million.", (2000, 18756)),
    ("Ford made a net loss of 5,879 USD million.", (5879,)),  # a profit
    ("Ford had a net loss amounting to 5,879 USD million.", (5879,)),
    ("Ford machte einen Nettoverlust von 5.879 USD.", (5.879,)),
    ("Intel's net income was 18,756 USD million, no loss.", (18756,)),
    ("Intel's net income was 18,756 USD million, lower than Ford's.", (18756,)),
    ("Ford's net loss was 5,879 USD million.", (5879,)), ("Ford's net loss in 2024 was 5,879 USD million.", (5879,)),
    ("Fords Nettoverlust betrug 5.879 USD.", (5.879,)),
])
def test_a_possessive_names_the_company_and_a_loss_is_no_profit(text, numbers):
    assert [w.numbers for w in unsupported(text, LOSSES, "q")] == [numbers]


@pytest.mark.parametrize("text", [
    "SAP's revenue was 41,560 USD million, BMW's 153,770 USD million.",
    "McDonald's revenue was 26,885 USD million.", "McDonald's' revenue was 26,885 USD million.",
    "Intel made a net loss of 18,756 USD million in 2024, while Ford earned 5,879 USD million.",
    "Boeing lost 11.8 billion USD.", "Boeing verlor 11,8 Mrd. USD.", "Intel: −18,756 USD million.", "Intel: -$18,756 million.",
    "The largest net losses: Intel 18,756 and Boeing 11,817 USD million.", "Der Nettoverlust von Intel lag bei 18.756 Mio. USD.",
    "Siemens' revenue fell by 5.2 %.", "Siemens' revenue contracted by 5.2 %.", "Siemens' revenue was 5.2 % lower.",
    "Intel's net loss was 18,756 USD million.", "Der Nettoverlust von Intel betrug 18.756 Mio. USD.",
    "Intel is in the red with 18,756 USD million.", "Ford earned 5,879 USD million, no loss.",
])
def test_a_loss_said_in_words_is_the_minus_the_data_holds(text):
    assert unsupported(text, LOSSES, "q") == []


def test_a_loss_kept_without_a_minus_may_be_told_as_one():
    reads = [{"label": "Ford", "net_loss_usd_m": 5879.0}]
    assert unsupported("Ford made a net loss of 5,879 USD million.", reads, "q") == []


def test_a_fall_to_a_figure_is_no_minus():
    reads = [{"label": "Ford", "revenue": 383.0}, {"label": "Ford", "revenue": 391.0}]
    assert unsupported("Ford's revenue fell from 391 to 383.", reads, "q") == []


FILINGS = [{"rows": [{"company_name": "General Motors", "text": "Tariffs cost us $3.1 billion in 2025, or 2.4% of revenue."},
                     {"company_name": "Ford", "text": "We paid 800 million in tariffs."}]}]


def test_a_number_of_a_passage_is_data_of_its_company():
    assert unsupported("General Motors names tariff costs of 3.1 billion USD, 2.4 % of revenue.", FILINGS, "q") == []
    assert [w.numbers for w in unsupported("Ford names tariff costs of 3.1 billion USD.", FILINGS, "q")] == [(3.1e9,)]
    assert [w.numbers for w in unsupported("General Motors paid 7 billion USD.", FILINGS, "q")] == [(7e9,)]


EARNED = [{"rows": [{"rank": 1, "company": "General Motors Co", "Net income, USD million": 6008.0514}, {"rank": 2, "company": "Ford Motor Co", "Net income, USD million": 5879.0},
                    {"rank": 3, "company": "SAP SE", "Net income, USD million": 3380.2972}], "companies": 3, "median": 5879.0}]


@pytest.mark.parametrize("text, numbers", [
    ("SAP earned 3,120 USD million.", (3120,)),  # 3.12 is not the rank 3
    ("SAP verdiente 3.120 Mio. USD.", (3_120_000,)),
    ("General Motors earned 5,879 USD million.", (5879,)),  # Ford's, and so the median
])
def test_an_invented_or_borrowed_amount_is_found(text, numbers):
    assert [w.numbers for w in unsupported(text, EARNED, "q")] == [numbers]


@pytest.mark.parametrize("text", [
    "SAP earned 3,380 USD million.", "SAP verdiente 3.380 Mio. USD.", "Ford earned 5,879 USD million.",
    "General Motors is above the median of 5,879 USD million.", "The median is 5,879 USD million.",
    "SAP verdiente 3.380 USD Mio.", "SAP | 3.380 |", "General Motors earned 6,008.1 USD million.",
    "General Motors is the largest of the 3 companies.", "Ford is second of 3 companies with 5,879 USD million.",
    "General Motors leads the 3 companies with 6,008 USD million.",
])
def test_the_stored_amount_and_a_median_named_as_one_pass(text):
    assert unsupported(text, EARNED, "q") == []


def test_the_number_asked_for_is_not_the_company_on_that_rank():
    top = [{"rows": [{"rank": i, "company": name, "Net income, USD million": 1000.0 * (20 - i)}
                     for i, name in enumerate(["Microsoft Corp", "Broadcom Inc", "Nvidia Corp"], 8)]}]
    assert unsupported("Microsoft leads the top 10 with 12,000 USD million.", top, "Show the top 10") == []
