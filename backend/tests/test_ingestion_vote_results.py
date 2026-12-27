"""Last year's vote on pay from the item 5.07 of an 8-K (spec sec-company-data, slice 4)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from arp.grounding import is_grounded
from arp.ingestion.vote_results import lines, say_on_pay_result, text_of

HEADER = ["For", "Against", "Abstain", "Broker Non-Votes"]
START = ("<p>Item 5.07 Submission of Matters to a Vote of Security Holders.</p>"
         "<p>The final results, including the election of directors and executive compensation, follow.</p>")  # fmt: skip


def table(*rows) -> str:
    return "<table>" + "".join("<tr>" + "".join(f"<td>{c}</td><td>&nbsp;</td>" for c in row) + "</tr>" for row in rows) + "</table>"


ELECTION = "<p>1. Election of Directors</p>" + table(["Nominee", *HEADER], ["Anna Berg", "800", "200", "5", "30"])
PAY = "<p>2. Advisory vote to approve the compensation of our named executive officers</p>" + table(HEADER, ["900", "100", "50", "30"])
FREQUENCY = "<p>3. Advisory vote on the frequency of advisory votes on executive compensation</p>" + table(
    ["1 Year", "2 Years", "3 Years", "Abstain"], ["700", "10", "290", "5"])  # fmt: skip
AUDITOR = "<p>4. Ratification of the auditor</p>" + table(["For", "Against", "Abstain"], ["990", "10", "5"])


def result(*parts):
    return say_on_pay_result(f"<html><body>{START}{''.join(parts)}</body></html>")


@pytest.mark.parametrize("parts", [
    [ELECTION, PAY, AUDITOR],  # AC-43
    [ELECTION, PAY, FREQUENCY, AUDITOR],  # AC-44
    [table(["Proposal", *HEADER], ["Elect Anna Berg", "800", "200", "5", "30"], ["Advisory approval of executive compensation", "900", "100", "50", "30"],
           ["Ratify the auditor", "1", "2", "3", "—"])],
    ["<p>Proposal 2 - Say-on-Pay</p>", table(["For", "900"], ["Against", "100"], ["Abstain", "50"], ["Broker Non-Votes", "30"]), AUDITOR],
    ["<p>Say on pay</p>", table(["Votes For", "% For", "Votes Against", "% Against", "Abstentions"], ["900", "90%", "100", "10%", "50"])],
    [PAY, "<p>Item 3: Report on lobbying</p>", table(HEADER, ["1", "2", "3", "4"])],
    ["<p>Say on pay</p>", table(["Votes<br/>For", "Votes<br/>Against", "Votes Cast", "Abstentions"], ["900", "100", "1,000", "50"])],
    ["<p>Say on pay</p>", table(["In Favor", "Against", "Abstain (1)"], ["900 (90.0%)", "100 (10.0% of the votes cast)", "50*"])],
    ["<p>Say on pay</p>", table(["Affirmative votes", "900", "90.00"], ["Negative votes", "100", "10.00"], ["Abstentions", "50"])],
    ["<p>Say on pay</p><p>The proposal was approved by the following vote:</p>", table(HEADER, ["900", "100", "50", "30"])],
    [PAY, "<p>5. Advisory vote on the Swiss Compensation Report</p>", table(HEADER, ["1", "2", "3", "4"])],
    [PAY, "<p>9b. Maximum aggregate compensation of the Executive Management for 2027</p>", table(HEADER, ["1", "2", "3", "4"])],
    [PAY, "<p>Item 9.01 Exhibits</p><p>Say on pay</p>", table(HEADER, ["1", "2", "3", "4"])],
])  # fmt: skip
def test_the_layouts_filers_use(parts):
    found = result(*parts)
    assert {k: found[k] for k in ("for", "against", "abstain", "support_pct")} == {"for": 900, "against": 100, "abstain": 50, "support_pct": 90.0}


def test_a_result_in_running_text():
    found = result("<p>The stockholders approved, on an advisory basis, the compensation of the named executive officers, with 900,000 votes for,"
                   " 100,000 votes against and 50,000 abstentions.</p>", AUDITOR)  # fmt: skip
    assert (found["for"], found["against"], found["abstain"], found["support_pct"]) == (900_000, 100_000, None, 90.0)


@pytest.mark.parametrize("text", [
    "<p>For: 900,000</p><p>Against: 100,000</p><p>3. Right to act by written consent</p>" + table(HEADER, ["800", "200", "5", "3"]),
    "<p>(c)</p><p>The proposal on executive compensation was approved with 900,000 votes for, 100,000 votes against and 5 abstentions.</p>",
    "<p>The proposal on executive compensation received 900,000 affirmative votes and 100,000 negative votes.</p>",
    "<p>Executive compensation: 900,000 votes were cast “for” the approval, 100,000 votes were cast “against” it.</p>",
    "<p>A total of 900,000 shares (90.00%) were voted for and 100,000 shares (10.00%) were counted as voted against this proposal.</p>",
    table(HEADER, ["900,000.784079", "100,000.133182", "0", "0"]),
])  # fmt: skip
def test_a_result_as_label_and_number_or_in_a_sentence(text):
    found = result("<p>2. Say on pay</p>", text)
    assert (found["for"], found["against"]) == (900_000, 100_000)


def test_forty_real_filings():
    """AC-51: at least 36 of the 40 results are read, and none is read wrong. `null`: no vote on pay, or two that differ."""
    folder = Path(__file__).parent / "fixtures/say_on_pay"
    expected = json.loads((folder / "expected.json").read_text())
    read = {cik: say_on_pay_result((folder / f"{cik}.html").read_text()) for cik in expected}
    pairs = {cik: found and [found["for"], found["against"]] for cik, found in read.items()}
    assert len(expected) == 40 and {cik: p for cik, p in pairs.items() if p and p != expected[cik]} == {}
    assert sum(pairs[cik] == expected[cik] for cik in expected) >= 36
    assert all(is_grounded(found["quote"], text_of(lines((folder / f"{cik}.html").read_text()))) for cik, found in read.items() if found)


@pytest.mark.parametrize("parts", [
    [ELECTION, AUDITOR],  # AC-45: no vote on pay
    [PAY, "<p>Advisory vote to approve executive compensation</p>", table(HEADER, ["901", "100", "50", "30"])],  # AC-45: two that differ
    [FREQUENCY],
    ["<p>Approval of the 2025 Executive Compensation Plan</p>", table(HEADER, ["900", "100", "50", "30"])],
    ["<p>Shareholder proposal on executive pay</p>", table(HEADER, ["900", "100", "50", "30"])],
    ["<p>Say on pay</p>", table(HEADER, ["900.5", "100", "50", "30"])],
    ["<p>Say on pay</p>", table(HEADER, ["Class A", "900", "100", "50", "30"])],
    ["<p>Say on pay</p>", table(HEADER, ["900", "100", "50"])],
    ["<p>Say on pay</p>", table(HEADER, ["0", "0", "0", "0"])],
    ["<p>Proposal 2: Merger-Related Compensation Proposal</p><p>To approve, on an advisory (non-binding) basis, the compensation that may be paid or"
     " become payable to the named executive officers</p>", table(HEADER, ["800", "200", "50", "30"])],
    ["<p>Advisory vote on compensation that may become payable to named executive officers in connection with the Business Combination</p>",
     table(HEADER, ["800", "200", "50", "30"])],
    ["<p>Advisory vote on the compensation of non-executive directors</p>", table(HEADER, ["800", "200", "50", "30"])],
    # a pay result that cannot be read, then another proposal
    ["<p>Say on pay received 90.0% of votes</p><p>Proposal 3</p><p>Right to call special meetings</p>", table(HEADER, ["800", "200", "5", "3"])],
    [table(HEADER, ["2. Say on pay", "see below"], ["3. Special meeting right", "800", "200", "5", "3"])],
])  # fmt: skip
def test_an_uncertain_result_is_none(parts):
    assert result(*parts) is None


def test_the_quote_is_in_the_stored_text():
    html = f"<html><head><title>x</title></head><body><!-- c -->{START}{ELECTION}{PAY}</body></html>"
    found = say_on_pay_result(html)
    assert found["quote"] == "For Against Abstain Broker Non-Votes\n900 100 50 30" and is_grounded(found["quote"], text_of(lines(html)))
