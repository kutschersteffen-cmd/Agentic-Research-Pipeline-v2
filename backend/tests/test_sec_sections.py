"""The narrative sections of an annual report to SEC, and the filings ARP keeps of a company (spec sec-filings)."""

from __future__ import annotations

import pytest

from arp.domains.data_hub.sec_sections import sections

PROSE = "We make steel in the United States and sell it to builders and car makers.\n" * 60
CONTENTS = "Item 1.\nBusiness\n4\nItem 1A.\nRisk Factors\n9\nItem 3.\nLegal Proceedings\n20\nItem 7.\nManagement’s Discussion and Analysis\n25\n"


def _report(business="Item 1. Business", legal="Item 3. Legal Proceedings\nNone that matter.", management="Item 7. Management’s Discussion and Analysis"):
    return (f"{CONTENTS}{business}\n{PROSE}Item 1A. Risk Factors\n{PROSE}Item 2. Properties\nTwo mills.\n{legal}\nItem 4. Mine Safety Disclosures\nNone.\n"
            f"{management}\n{PROSE}Item 7A. Quantitative and Qualitative Disclosures\nSee above.\nItem 8. Financial Statements\n")


def _by_name(text, form="10-K"):
    return {s.name: s for s in sections(text, form)}


def test_each_section_runs_from_its_heading_to_the_next_item():
    found = _by_name(_report())
    assert [s.status for s in found.values()] == ["found"] * 4
    assert found["business"].text == f"Item 1. Business\n{PROSE}".strip()
    assert found["legal_proceedings"].text == "Item 3. Legal Proceedings\nNone that matter."
    assert found["management_discussion"].text.startswith("Item 7.") and found["management_discussion"].text.endswith("car makers.")


def test_a_report_may_leave_items_out():  # no Item 1B, 2, 4: the next one there is ends the section
    text = _report().replace("Item 2. Properties\nTwo mills.\n", "").replace("Item 4. Mine Safety Disclosures\nNone.\n", "")
    found = _by_name(text)
    assert found["risk_factors"].text == f"Item 1A. Risk Factors\n{PROSE}".strip()
    assert found["legal_proceedings"].text == "Item 3. Legal Proceedings\nNone that matter."


def test_the_letter_of_an_item_may_stand_after_a_full_stop():  # Clorox, Rollins: "Item 1.A."
    text = _report().replace("Item 1A. Risk Factors\n" + PROSE, "ITEM 1.A. RISK FACTORS\n" + PROSE)
    assert _by_name(text)["risk_factors"].text == f"ITEM 1.A. RISK FACTORS\n{PROSE}".strip()


@pytest.mark.parametrize("heading", [
    "ITEM 1. | BUSINESS", "## Item 1. Business", "Items 1 and 2. Business and Properties", "Items 1. and 2. Business and Properties.",
    "Item 1.\nBusiness", "PART I. Item 1. Business", "Item 1.Business",
])  # fmt: skip
def test_headings_as_filers_write_them(heading):
    assert _by_name(_report(business=heading))["business"].text.endswith(PROSE.strip())


def test_a_cross_reference_does_not_end_a_section():
    legal = "Item 3. Legal Proceedings\nMore is said in\nItem 7 of this report.\nThe case was closed."
    assert _by_name(_report(legal=legal))["legal_proceedings"].text.endswith("The case was closed.")


def test_an_item_that_only_names_the_place_is_told_apart():  # IBM
    pointer = "Item 7. Management’s Discussion and Analysis\nRefer to pages 6 through 40 of the Annual Report to Stockholders, which is incorporated by reference."
    text = _report().replace(f"Item 7. Management’s Discussion and Analysis\n{PROSE}", f"{pointer}\n")
    found = _by_name(text)["management_discussion"]
    assert (found.status, found.text) == ("elsewhere", pointer)


def test_a_section_that_stands_under_its_title_in_the_back_of_the_report():  # JPMorgan
    text = _report().replace(f"Item 7. Management’s Discussion and Analysis\n{PROSE}", "Item 7. Management’s Discussion and Analysis\nSee pages 40 to 160.\n")
    text += f"Management’s discussion and analysis\n{PROSE}Management’s report on internal control over financial reporting\n"
    assert _by_name(text)["management_discussion"].text == f"Management’s discussion and analysis\n{PROSE}".strip()


def test_a_report_without_item_headings_gives_not_found_and_no_guess():
    found = _by_name("Overview\n" + PROSE)
    assert {s.status for s in found.values()} == {"not_found"} and not any(s.text for s in found.values())


def test_a_20_f_has_its_own_items():
    text = f"Item 4. Information on the Company\n{PROSE}Item 4A. Unresolved Staff Comments\nNone.\nItem 5. Operating and Financial Review\n{PROSE}Item 6. Directors\n"
    found = _by_name(text, "20-F")
    assert found["business"].text.startswith("Item 4.") and found["management_discussion"].text.startswith("Item 5.")
    assert found["legal_proceedings"].status == "not_found"


def test_a_later_heading_with_the_items_number_is_not_the_section():  # Realty Income's and FactSet's reports
    text = _report() + f"Item 1: Financial Statements\n{PROSE}{PROSE}Item 9. Changes in and Disagreements with Accountants\nNone.\n"
    assert _by_name(text)["business"].text == f"Item 1. Business\n{PROSE}".strip()


def test_the_subsections_of_a_20_f_belong_to_their_item():  # Shinhan, POSCO
    text = (f"Item 3.\nKey Information\nItem 3.D. Risk Factors\n{PROSE}Corporate governance\n{PROSE}Item 4. Information on the Company\nItem 4.A. History\n{PROSE}"
            f"Item 4.C. Organizational Structure\n{PROSE}Item 4A. Unresolved Staff Comments\nNone.\nItem 5. Operating Review\nItem 5.A. Results\n{PROSE}Item 6. Directors\n")
    found = _by_name(text, "20-F")
    assert found["risk_factors"].text == f"Item 3.D. Risk Factors\n{PROSE}Corporate governance\n{PROSE}".strip()
    assert found["business"].text == f"Item 4. Information on the Company\nItem 4.A. History\n{PROSE}Item 4.C. Organizational Structure\n{PROSE}".strip()
    assert found["management_discussion"].text == f"Item 5. Operating Review\nItem 5.A. Results\n{PROSE}".strip()


@pytest.mark.parametrize("text", [
    f"Risk factors\n{PROSE}Corporate governance\n{PROSE}Item 5. Operating Review\nNone.\n",  # ASML: the end is a page header
    f"Principal risks\n{PROSE}Item 4. Information on the Company\n",
])  # fmt: skip
def test_risk_factors_of_a_20_f_that_may_be_cut_are_not_shown(text):
    assert _by_name(text, "20-F")["risk_factors"].status == "not_found"


def test_business_in_a_20_f_is_never_taken_from_a_title():  # Nokia's "Business integrity", Westpac's table row
    text = f"Item 4. Information on the Company\nThe pages are named in the table above.\nItem 5. Operating Review\n{PROSE}Item 6. Directors\nBusiness\n{PROSE}Properties\n"
    assert _by_name(text, "20-F")["business"].status == "elsewhere"


def test_nothing_of_a_40_f_is_shown():
    assert {s.status for s in _by_name(f"Risk Factors\n{PROSE}Legal Proceedings\n", "40-F").values()} == {"not_found"}


def test_sections_under_titles_end_where_the_next_one_begins():  # McDonald's, Honeywell, Intel
    text = f"Our business\n{PROSE}Management’s discussion and analysis\n{PROSE}Risk factors\n{PROSE}Legal proceedings\nControls and procedures\n"
    found = _by_name(text)
    assert found["business"].text == f"Our business\n{PROSE}".strip()
    assert found["management_discussion"].text == f"Management’s discussion and analysis\n{PROSE}".strip()


def test_a_heading_alone_says_nothing():  # Expedia
    assert _by_name("Item 7. Management’s Discussion\nItem 8. Financial Statements\nSee below.\n")["management_discussion"].status == "not_found"
