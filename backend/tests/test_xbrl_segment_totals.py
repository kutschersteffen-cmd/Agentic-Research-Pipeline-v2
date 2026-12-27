"""Segments of filers that tag them in an unusual way. The figures are the real ones of the named 10-K for 2025, in millions of dollars."""

from __future__ import annotations

from arp.ingestion.esef import DimFact
from arp.xbrl_pipeline.segments import build_segments

SEGMENT, ITEMS, GEOGRAPHY = "us-gaap:StatementBusinessSegmentsAxis", "srt:ConsolidationItemsAxis", "srt:StatementGeographicalAxis"
OPERATING, ELIMINATED = {ITEMS: "us-gaap:OperatingSegmentsMember"}, {ITEMS: "us-gaap:IntersegmentEliminationMember"}
CONTRACT = "RevenueFromContractWithCustomerExcludingAssessedTax"


def _fact(member, value, extra=None, concept="Revenues", end="2025-12-31"):
    dims = {**({SEGMENT: f"x:{member}Member"} if member else {}), **(extra or {})}
    return DimFact(f"us-gaap:{concept}", value, "USD", "2025-01-01", end, dims)


def _revenue(facts, totals):
    rows = build_segments(facts, {(f"us-gaap:{c}", 2025): v for c, v in totals.items()}, market="sec", company_id="x", accession=None)
    rows = [r for r in rows if r.axis_kind == "segment" and r.metric == "revenue"]
    return {r.member[2:-6]: r.value for r in rows}, {r.concept.split(":")[1] for r in rows}, all(r.sum_matches_total for r in rows)


def test_a_group_total_stated_beside_the_operating_segments_is_left_out():  # UnitedHealth
    parts = {"Unitedhealthcare": 344903, "Optumhealth": 101957, "Optuminsight": 19417, "Optumrx": 154726}
    facts = [_fact("TotalOptum", 270620), *(_fact(m, v, OPERATING) for m, v in parts.items()), _fact(None, -173436, ELIMINATED)]
    assert _revenue(facts, {"Revenues": 447567}) == (parts, {"Revenues"}, True)


def test_a_segment_stated_under_two_names_counts_once():  # Intuit
    facts = [_fact("GlobalBusinessSolutionsSegment", 12864), _fact("Consumer", 8584),
             _fact("GlobalBusinessSolutions", 12864, OPERATING), _fact("Consumer", 8584, OPERATING)]
    assert _revenue(facts, {"Revenues": 21448}) == ({"GlobalBusinessSolutions": 12864, "Consumer": 8584}, {"Revenues"}, True)


def test_a_subtotal_among_the_operating_segments_is_left_out():  # Southern Company: 22,056 + 2,198 - 477 = 23,777
    facts = [_fact("Traditional", 22056, OPERATING), _fact("Power", 2198, OPERATING), _fact("Electric", 23777, OPERATING),
             _fact("Gas", 5044, OPERATING), _fact("Electric", -477, ELIMINATED)]
    assert _revenue(facts, {"Revenues": 29553})[0] == {"Traditional": 22056, "Power": 2198, "Gas": 5044}


def test_a_segment_that_happens_to_be_the_sum_of_two_others_stays():
    facts = [_fact("A", 300), _fact("B", 200), _fact("C", 100), _fact("D", 50)]
    assert _revenue(facts, {"Revenues": 650}) == ({"A": 300, "B": 200, "C": 100, "D": 50}, {"Revenues"}, True)


def test_what_segments_sell_to_each_other_drops_none_of_them():
    facts = [_fact("A", 60), _fact("A", 60, OPERATING), _fact("B", 50, OPERATING), _fact("AllOther", 5), _fact(None, -15, ELIMINATED)]
    assert _revenue(facts, {"Revenues": 100}) == ({"A": 60, "B": 50, "AllOther": 5}, {"Revenues"}, True)
    facts = [_fact("A", 300), _fact("B", 200), _fact("C", 100), _fact("D", 50), _fact(None, -50, ELIMINATED)]
    assert _revenue(facts, {"Revenues": 600}) == ({"A": 300, "B": 200, "C": 100, "D": 50}, {"Revenues"}, True)
    facts = [_fact("A", 45, None, CONTRACT), _fact("B", 40, None, CONTRACT), _fact("A", 70), _fact("B", 60), _fact(None, -30, ELIMINATED)]
    assert _revenue(facts, {"Revenues": 100, CONTRACT: 85}) == ({"A": 70, "B": 60}, {"Revenues"}, True)


def test_the_whole_revenue_beats_the_fees_by_segment():  # PNC
    fees = [_fact("Retail", 2551, OPERATING, CONTRACT), _fact("Corporate", 2982, OPERATING, CONTRACT)]
    whole = [_fact("Retail", 14863, OPERATING), _fact("Corporate", 11228, OPERATING)]
    assert _revenue(fees + whole, {"Revenues": 23099})[:2] == ({"Retail": 14863, "Corporate": 11228}, {"Revenues"})


def test_banks_and_insurers_state_their_segments_under_other_tags():  # Wells Fargo, Progressive
    bank = [_fact("Consumer", 37362, OPERATING, "RevenuesNetOfInterestExpense"), _fact("Commercial", 11978, OPERATING, "RevenuesNetOfInterestExpense")]
    assert _revenue(bank, {"RevenuesNetOfInterestExpense": 49340}) == ({"Consumer": 37362, "Commercial": 11978}, {"RevenuesNetOfInterestExpense"}, True)
    premium = "SupplementaryInsuranceInformationPremiumRevenue"
    insurer = [_fact("PersonalLines", 70778, None, premium), _fact("CommercialLines", 10881, None, premium)]
    assert _revenue(insurer, {premium: 81661, "Revenues": 87600}) == ({"PersonalLines": 70778, "CommercialLines": 10881}, {premium}, False)  # premiums, not the revenue


def test_segments_stated_for_the_us_and_abroad_are_added_up():  # Exxon Mobil
    us, abroad = {GEOGRAPHY: "country:US"}, {GEOGRAPHY: "us-gaap:NonUsMember"}
    facts = [_fact("Upstream", 51489, us), _fact("Upstream", 55662, abroad), _fact("Chemical", 14509, us), _fact("Chemical", 18473, abroad),
             _fact("OnlyAbroad", 7, abroad), _fact("Upstream", 25396, {**us, "srt:ProductOrServiceAxis": "x:SalesMember"})]
    assert _revenue(facts, {"Revenues": 140133}) == ({"Upstream": 107151, "Chemical": 32982}, {"Revenues"}, True)


def test_a_year_ending_on_the_first_days_of_january_is_the_year_before():
    facts = [_fact("A", 300, end="2026-01-03"), _fact("B", 200, end="2026-01-03")]
    assert _revenue(facts, {"Revenues": 500}) == ({"A": 300, "B": 200}, {"Revenues"}, True)
