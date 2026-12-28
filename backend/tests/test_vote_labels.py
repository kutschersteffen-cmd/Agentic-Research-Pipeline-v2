"""What an item is about and which guideline its vote refers to (spec voting-dashboards, amendment A2 and A3)."""

from __future__ import annotations

import pytest

from arp.domains.stewardiq import vote_labels
from arp.domains.stewardiq.vote_labels import FILING_SOURCE, GUIDELINES, SECTIONS, label
from arp.domains.stewardiq.vote_names import category_name, country_name, vote_name


@pytest.mark.parametrize(("reason", "published", "parts"), [
    ("independence", "Against - 1.1.11.a. The board is not sufficiently independent.\n\n1.1.12. Nor is the Audit Committee.", ["board", "committees"]),
    ("independence", "Withhold - 1.1.7. A combined Chair/CEO and no lead independent director.", ["chair_and_ceo"]),
    ("independence", "Against - 1.1.11. The company holds cross-shareholdings.", []),  # the bare number is about something else
    ("independence", "Against - 1.1.22. The committee made decisions against shareholders.", []),
    ("gender_diversity", "Against - 1.1.11.b. The board is not sufficiently gender diverse.", ["gender_diversity"]),
    ("overboarding", None, []),
])
def test_a_published_reason_names_what_was_wrong_with_the_board(reason, published, parts):
    assert vote_labels.reason_parts(reason, published) == parts


ELECTION = ("Elect John Doe as director", ["DIRECTOR ELECTIONS"], "issuer")


def _guidelines(text, categories, proponent, reason, *, against=True, source="vds"):
    found = label(text, categories, proponent, against=against, reason=reason, source=source)
    return found.area, [(g.id, g.section) for g in found.guidelines]


@pytest.mark.parametrize(
    ("reason", "expected"),
    [
        ("Against - 1.1.9. A vote AGAINST is warranted.", [("board.overboarding", "1.1.9")]),
        ("Against - 1.1.11.b. A vote AGAINST is warranted.", [("board.gender_diversity", "1.1.11.b")]),
        ("Against - 1.1.11.c. A vote AGAINST is warranted.", [("board.independence", "1.1.11.c")]),  # falls back to 1.1.11
        ("Against - 2.9.9. A vote AGAINST is warranted.", [("board", None)]),  # no such section, so derived
        ("Against - Please refer to Item 1.1.9.", [("board", None)]),  # an agenda number, not a section
        (None, [("board", None)]),
        ("Against - 1.1.12. Not independent.\nAgainst - 1.1.9. Overboarded.", [("board.committee_independence", "1.1.12"), ("board.overboarding", "1.1.9")]),
        ("Against - 1.1.9. Overboarded.\n1.1.24. Overboarded.", [("board.overboarding", "1.1.9")]),  # each guideline once
    ],
)  # AC-52, AC-92
def test_reason_names_the_guideline(reason, expected):
    assert _guidelines(*ELECTION, reason) == ("board", expected)


@pytest.mark.parametrize(
    ("older", "today"),
    [
        ("4.3.5. The cumulative equity issuances without subscription rights exceed the maximum level.", "4.2.7"),
        ("4.4.4. A vote AGAINST is warranted because shares can be issued at an unreasonable discount.", "4.2"),
        ("4.3.6. The combined authorization for equity issuance exceeds 40% of the outstanding share capital.", "4.2.8"),
        ("4.3.2. Requests for the issuance of preferred shares are assessed on a CASE-BY-CASE basis.", "4.2"),
        ("4.3.3. Requests for the issuance of preferred shares are assessed on a CASE-BY-CASE basis.", "4.2"),
        ("4.3.7. A vote AGAINST is warranted because the equity issuance has the purpose of defending against hostile takeover threats.", "4.2.5"),
    ],
)
def test_older_numbers_of_the_share_issue_sections(older, today):  # AC-129
    (found,) = vote_labels.recorded_guidelines(f"Against - {older}")
    assert (found.id, found.expects) == tuple(vote_labels.SECTIONS[today][k] for k in ("id", "expects"))
    assert older.startswith(f"{found.section}. ")  # the number as published


@pytest.mark.parametrize(
    ("section", "words"),
    [
        ("4.3.5", "the share repurchase program exceeds 10% of issued share capital."),
        ("4.4.4", "the maximum offer premium exceeds a maximum threshold of 10%."),
        ("4.3.3", "the share repurchase has the purpose of defending against a takeover threat."),
    ],
)
def test_the_same_numbers_about_buybacks(section, words):  # AC-129
    (found,) = vote_labels.recorded_guidelines(f"Against - {section}. A vote AGAINST is warranted because {words}")
    assert (found.id, found.expects) == tuple(vote_labels.SECTIONS[section][k] for k in ("id", "expects"))


@pytest.mark.parametrize("reason", ["Against - Dilution\n- 5.5% of the capital", "5.12.2024: the meeting was moved"])
def test_a_share_or_a_date_is_no_section(reason):
    assert vote_labels.recorded_guidelines(reason) == ()


def test_longest_known_section_wins():  # AC-93
    discharge = ("Approve Discharge of Management Board Member Jane Roe for Fiscal Year 2024", ["CORPORATE GOVERNANCE"], "issuer")
    assert _guidelines(*discharge, "Against - 1.2.3. A vote AGAINST is warranted.") == ("audit.discharge", [("audit.discharge", "1.2.3")])


def test_area_follows_the_recorded_guideline():
    assert _guidelines(*ELECTION, "Against - 1.1.1.g. Unequal voting rights.") == ("capital.one_share_one_vote", [("capital.one_share_one_vote", "1.1.1.g")])


def test_a_vote_with_management_has_no_derived_guideline():
    assert _guidelines(*ELECTION, None, against=False) == ("board", [])


def test_filed_votes_get_no_guideline():  # AC-95
    found = label(*ELECTION, against=True, reason=None, source=FILING_SOURCE)
    assert (found.pillar, found.area, found.guidelines) == ("G", None, ())


@pytest.mark.parametrize(
    ("text", "proponent", "expected"),
    [
        ("Approve Remuneration Report", "issuer", "pay"),
        ("Approve frequency of advisory vote on executive compensation", "issuer", "pay"),
        ("Approve recapitalization plan to have one-vote per share", "shareholder", "capital.one_share_one_vote"),
        ("Allow Virtual-Only Shareholder Meetings", "issuer", "rights.shareholder_rights"),
        ("Appoint Jane Roe as Member of the Compensation Committee", "issuer", "board"),
        ("Authorize Share Repurchase Program", "issuer", "capital.share_buybacks"),
        ("Amend Omnibus Stock Plan", "issuer", "pay"),
        ("Report on Gender Pay Gap", "shareholder", "social.shareholder_proposals"),
        ("Ratify KPMG as Auditors", "issuer", "audit.auditor_tenure"),
        ("Approve Allocation of Income and Dividends", "issuer", "capital.dividend_allocation"),
        ("Other business", "issuer", "general.default_management"),
        ("Require independent board chair", "shareholder", "gov.shareholder_proposals"),
    ],
)
def test_area_from_the_type_of_the_item(text, proponent, expected):
    assert vote_labels.area(text, [], proponent) == expected


@pytest.mark.parametrize(
    ("words", "expected"),
    [
        (("artificial intelligence", "AI", "algorithmic", "facial recognition"), "AI governance"),
        (("transition plan", "climate", "biodiversity", "nature", "deforestation", "net-zero", "net zero"), "Climate and nature transition"),
        (("virtual", "electronic meeting", "hybrid meeting", "remote participation"), "Virtual meetings"),
        (("cyber security", "cybersecurity", "data privacy", "data breach", "information security"), "Cybersecurity and data privacy"),
        (("scope 3", "value chain emissions", "methane", "fossil fuel", "financed emissions", "GHG", "greenhouse"), "Emissions in the value chain"),
        (("human rights", "living wage", "freedom of association", "pay gap", "gender pay", "worker safety", "supply chain labor"), "Workforce and human rights"),
        (("anti-ESG", "DEI", "civil rights audit", "viewpoint", "debanking", "ideological", "discrimination"), "Anti-ESG proposals"),
        (("Approve the annual report", "Maintain the plan"), None),
    ],
)  # AC-94
def test_topic(words, expected):
    assert {vote_labels.topic(f"Report on {w} matters") for w in words} == {expected}


def test_pillar():
    assert [vote_labels.pillar(t) for t in ("Report on climate lobbying", "Report on human rights", "Elect a director")] == ["E", "S", "G"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Elect John Doe as director", "Election: John Doe"),
        ("Reelect Director John Doe", "Election: John Doe"),
        ("Re-elect John Doe as Director", "Election: John Doe"),
        ("Approve Discharge of Management Board Member Jane Roe for Fiscal Year 2024", "Discharge: Jane Roe"),
        ("Approve Discharge of Board for Fiscal 2024", "Discharge: Board"),
        ("Ratify KPMG AG as Auditors for Fiscal Year 2025", "Ratify KPMG AG"),
        ("Approve Remuneration Report (Advisory)", "Approve Remuneration Report"),
        ("Accept Financial Statements and Statutory Reports for Fiscal Year Ended Dec. 31, 2024", "Accept Financial Statements and Statutory Reports"),
        ("Approve Discharge of Directors for FY 2024", "Discharge: Directors"),
        ("Approve Remuneration of Directors for the Year Ended 31 December 2024", "Approve Remuneration of Directors"),
        ("Approve Upper Limit of Donations for 2025", "Approve Upper Limit of Donations"),
        ("Approve 2025 Share Scheme", "Approve 2025 Share Scheme"),  # the year names the plan
        ("Approve 2025 and 2026 Remuneration of Directors", "Approve Remuneration of Directors"),
        ("Approve 2025 Profit Distribution", "Approve Profit Distribution"),
        ("Approve Remuneration of Fiscal Council Members", "Approve Remuneration of Fiscal Council Members"),
        (None, ""),
    ],
)
def test_issue_is_the_same_at_the_next_meeting(text, expected):
    assert vote_labels.issue(text) == expected


def test_every_section_and_area_has_a_name_and_a_text():  # AC-53
    ids = [g["id"] for g in vote_labels.catalogue()]
    assert ids == sorted(set(ids)) and {"board", "pay", "board.election_practices"} <= set(ids)
    assert {s["id"] for s in SECTIONS.values()} <= set(ids)
    assert all(s["expects"].endswith(".") for s in SECTIONS.values())
    assert GUIDELINES["board"][0] == "Board composition" and GUIDELINES["pay.severance"][1] == "No excessive special payments such as golden parachutes."


def test_readable_names():
    assert [category_name(c) for c in ("SECTION 14A SAY-ON-PAY VOTES", "DIRECTOR ELECTIONS", "AUDIT-RELATED")] == ["Say on pay", "Director elections", "Audit"]
    assert [vote_name(v) for v in ("do_not_vote", "one_year", "against", None)] == ["Did not vote", "One year", "Against", ""]
    assert [country_name(c) for c in ("DE", "US", "Brazil")] == ["Germany", "United States", "Brazil"]
