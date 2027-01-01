"""Non-involvement verdict, slice 1, the parts without a database: levels, checked answers, effects, document years, merging."""

from __future__ import annotations

import asyncio

import pytest

from arp.domains.argus.involvement import collect, items, merge, reading
from arp.domains.argus.involvement.documents import document_year
from arp.domains.argus.involvement.items import PublishedRevenue
from arp.domains.argus.involvement.level import judge
from arp.domains.argus.involvement.model import Block, Evidence, Fit, Item, RevenueAmount, SearchPassage, SearchRecord, TextSource
from arp.domains.argus.involvement.rules import standard_rules
from arp.domains.argus.involvement.schema import build_involvement_schema
from arp.platform.llm.base import LLMUsage
from arp.schemas.segment_fields import ACTIVITIES

RULES = standard_rules()
BY_ID = {a.id: a for a in RULES.activities}
GAMBLING = BY_ID["gambling"]


def judged(text="We make cars.", nace=("29.10",), entailment: float | None = 0.1, answer="unlikely", threshold: float | None = 0.8):
    block = Block(id="segment-1", kind="segment", text=text, nace=list(nace))
    return judge(Fit(block="segment-1", activity="gambling", answer=answer, entailment=entailment), block, GAMBLING, RULES.model_copy(update={"nli_threshold": threshold}))


def test_an_unrelated_activity_is_unlikely_with_a_high_level():  # AC-4
    assert judged() == ("unlikely", "high")


@pytest.mark.parametrize("text", ["We make cars, among other things.", "AMONG OTHER THINGS cars", "Sonstiges und Autos"])
def test_open_wording_lowers_the_level_by_one(text):  # AC-5
    assert judged(text) == ("unlikely", "medium")


def test_a_related_industry_makes_it_possible():  # AC-6
    assert judged(nace=["29.10", "92.00"]) == ("possible", None)


@pytest.mark.parametrize(("entailment", "expected"), [(0.9, ("possible", None)), (0.8, ("possible", None)), (0.79, ("unlikely", "high"))])
def test_entailment_from_the_threshold_on_makes_it_possible(entailment, expected):  # AC-7
    assert judged(entailment=entailment) == expected


def test_a_missing_entailment_score_lowers_the_level_by_one():  # AC-8
    assert judged(entailment=None) == ("unlikely", "medium")


@pytest.mark.parametrize("entailment", [0.98, None])
def test_the_standard_rules_ignore_the_entailment_score(entailment):  # AC-87
    assert judged(entailment=entailment, threshold=RULES.nli_threshold) == ("unlikely", "high")


def test_the_level_never_falls_below_low():
    assert judged("Cars, among other things.", nace=[], entailment=None) == ("unlikely", "low")


def test_only_unlikely_is_changed_by_the_signals():
    assert judged(answer="denied", nace=["92.00"], entailment=1.0) == ("denied", None)


def test_the_activities_use_every_published_id():
    meaning = {(p, a.id): how for a in RULES.activities for p, how in a.published_ids.items()}
    assert {p for p, _ in meaning} == set(ACTIVITIES)
    assert {how: {k for k, v in meaning.items() if v == how} for how in meaning.values()} == {
        "covers": {("coal_power", "thermal_coal"), ("oil_gas_production", "oil"), ("oil_gas_production", "gas"),
                   ("tobacco", "tobacco_trade"), ("palm_oil", "palm_oil_trade")},
        "includes": {("tobacco", "tobacco"), ("palm_oil", "palm_oil")},
        "proves": {("gambling", "gambling"), ("controversial_weapons", "controversial_weapons"),
                   ("conventional_weapons", "other_defence")},
        "proves_part": {("thermal_coal_mining", "thermal_coal"), ("coal_power", "carbon_intensive_power"), ("nuclear_power", "nuclear_power"), ("unconventional_oil_gas", "unconventional_oil_gas")}}
    assert all(a.definition and a.search_words and len(a.search_words) == len(set(a.search_words)) for a in RULES.activities)


def test_seven_products_have_an_activity_for_making_and_one_for_trading():  # AC-80
    trade = {i.removesuffix("_trade") for i in BY_ID if i.endswith("_trade")}
    assert len(BY_ID) == len(RULES.activities) == 22
    assert trade == {"tobacco", "alcohol", "civilian_firearms", "thermal_coal", "oil", "gas", "palm_oil"} <= set(BY_ID)
    assert (BY_ID["tobacco"].name, BY_ID["tobacco_trade"].name) == ("Tobacco production", "Tobacco trade")


# --- the model's answers --------------------------------------------------------------------------------------------


def _fits(*lines):
    block = Block(id="segment-1", kind="segment", text="We do not run casinos. We sell cars.")
    draft = reading.FitDraft(fits=[reading.FitLine(block="segment-1", activity="gambling", answer=a, quote=q) for a, q in lines])
    return reading.check_fits(draft, [block, Block(id="segment-2", kind="segment")], [GAMBLING])


def test_a_quote_that_is_not_in_the_block_makes_the_answer_possible():  # AC-2
    assert [(f.answer, f.quote) for f in _fits(("stated", "We run casinos."))] == [("possible", None), ("unclear", None)]
    assert _fits(("denied", None))[0].answer == "possible"


def test_a_quote_that_only_nearly_matches_does_not_count():
    assert _fits(("stated", "We do run casinos. We sell cars."))[0].answer == "possible"


def test_a_pair_the_model_left_out_is_possible():
    assert _fits()[0].answer == "possible"


class LeavesPairsOut:
    """Gives the next of its answers at each call."""

    def __init__(self, *answers: list[tuple[str, str, str]]):
        self.answers, self.prompts = list(answers), []

    async def complete_structured(self, *, prompt, output_model, **_):
        self.prompts.append(prompt)
        return output_model(fits=[{"block": b, "activity": a, "answer": answer} for b, a, answer in self.answers.pop(0)]), LLMUsage()


def _read(llm):
    blocks = [Block(id="cars", kind="segment", text="We sell cars."), Block(id="toys", kind="segment", text="We sell toys."), Block(id="empty", kind="segment")]
    fits = asyncio.run(reading.read_fits("Acme", blocks, [GAMBLING, BY_ID["oil"]], llm, build_involvement_schema()))
    return {(f.block, f.activity): f.answer for f in fits if f.block != "empty"}


def test_only_the_pairs_left_out_are_asked_once_more():
    llm = LeavesPairsOut([("cars", "gambling", "unlikely"), ("cars", "oil", "unlikely"), ("toys", "gambling", "unlikely")],
                         [("toys", "oil", "unlikely"), ("cars", "oil", "possible")])
    assert set(_read(llm).values()) == {"unlikely"}  # the second answer for cars and oil was not asked for
    assert len(llm.prompts) == 2
    assert "- toys: oil" in llm.prompts[1]
    assert "We sell cars." not in llm.prompts[1]
    assert GAMBLING.definition not in llm.prompts[1]


def test_a_pair_left_out_twice_stays_possible():
    llm = LeavesPairsOut([("cars", "gambling", "unlikely")], [("cars", "oil", "unlikely")])
    assert _read(llm) == {("cars", "gambling"): "unlikely", ("cars", "oil"): "unlikely", ("toys", "gambling"): "possible", ("toys", "oil"): "possible"}
    assert len(llm.prompts) == 2


def test_a_complete_answer_is_not_asked_again():
    llm = LeavesPairsOut([(b, a, "unlikely") for b in ("cars", "toys") for a in ("gambling", "oil")])
    assert set(_read(llm).values()) == {"unlikely"}
    assert len(llm.prompts) == 1


def test_of_two_answers_for_a_pair_the_one_that_says_most_counts():
    assert _fits(("denied", "We do not run casinos."), ("unlikely", None))[0].answer == "denied"


# --- effects --------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("effect", "doc_year", "expected"), [
    ("for", 2025, "for"), ("for", 2026, "for"), ("for", 2023, "neutral"), ("open", 2024, "neutral"), ("for", None, "for"), ("open", None, "open"),
    ("against", 2025, "against"), ("against", 2023, "against"), ("against", None, "neutral"), ("neutral", None, "neutral")])
def test_what_a_document_of_another_year_still_shows(effect, doc_year, expected):
    assert items.effect_in(2025, effect, doc_year) == expected


@pytest.mark.parametrize(("sort", "expected"), [("sells", "for"), ("denied", "against"), ("own_use", "neutral"), ("mention", "neutral"), (None, "open")])
def test_the_sort_of_a_passage_decides_its_effect(sort, expected):  # AC-13
    passage = SearchPassage(chunk_id="c", text="All of it.", source=TextSource(doc_id="d", doc_year=2025, page=4), sort=sort, quote=sort and "of it")
    (item,) = items.passage_items([SearchRecord(activity="gas", words=[], documents=1, passages=[passage], search_complete=True)], 2025)
    assert (item.effect, item.quote, item.doc_id, item.page) == (expected, "of it" if sort else "All of it.", "d", 4)


def _published(published_id, low, high, group=1000.0):
    revenue = PublishedRevenue(published_id, low and RevenueAmount(value=low[0], unit="EUR"), high and RevenueAmount(value=high[0], unit="EUR"), None, TextSource(doc_year=2025))
    out = items.published_items([revenue], RULES.activities, group and RevenueAmount(value=group, unit="EUR"), 2025)
    return sorted((i.activity, i.effect, i.share_low_pct, i.share_high_pct) for i in out)


def test_oil_and_gas_revenue_proves_neither():  # AC-14
    assert _published("oil_gas_production", (100,), (100,)) == [("gas", "open", 10, 10), ("oil", "open", 10, 10)]


def test_a_zero_amount_speaks_against_the_activity():  # AC-15
    assert _published("tobacco", (0,), (0,)) == [("tobacco", "against", 0, 0), ("tobacco_trade", "neutral", 0, 0)]


def test_tobacco_revenue_does_not_say_who_made_it():  # AC-78
    assert _published("tobacco", (100,), (100,)) == [("tobacco", "open", 10, 10), ("tobacco_trade", "open", 10, 10)]


def test_no_coal_mining_says_nothing_about_coal_trade():  # AC-79
    assert _published("thermal_coal_mining", (0,), (0,)) == [("thermal_coal", "neutral", 0, 0)]  # it may still transport coal


def test_a_zero_of_an_id_that_is_not_as_wide_as_the_activity_says_nothing_about_it():
    assert _published("oil_gas_production", (0,), (0,)) == [("gas", "neutral", 0, 0), ("oil", "neutral", 0, 0)]
    assert _published("nuclear_power", (0,), (0,)) == [("nuclear_power", "neutral", 0, 0)]  # it may still sell fuel or reactors
    assert _published("nuclear_power", (100,), (100,)) == [("nuclear_power", "for", 10, 10)]


def test_a_low_of_zero_without_a_high_denies_nothing():
    assert _published("gambling", (0,), None) == [("gambling", "neutral", 0, 0)]


def test_coal_power_proves_power_generation_and_leaves_thermal_coal_open():  # AC-69
    assert _published("coal_power", (100,), (100,)) == [("carbon_intensive_power", "for", 10, 10), ("thermal_coal", "open", 10, 10)]


def test_a_share_needs_the_same_unit_and_group_revenue():
    assert _published("gambling", (5,), None) == [("gambling", "for", 0.5, 0.5)]
    assert _published("gambling", (5,), (5,), group=None) == [("gambling", "for", None, None)]


# --- the year of a document -----------------------------------------------------------------------------------------


@pytest.mark.parametrize(("title", "text", "expected"), [
    ("Annual report 2025", "Published in March 2026", 2025),  # AC-71
    ("Acme 10-K (period 2025-12-31)", "", 2025), ("Acme 10-K (period 2026-01-03)", "", 2025), ("Acme 10-K (period 2026-01-31)", "", 2026),
    ("Acme ESEF annual report (2025-12-31)", "", 2025),
    ("Acme 10-K (2026-02-14)", "For the fiscal year ended December 31, 2025", 2025), ("Acme 10-K (2026-02-14)", "", None),
    ("Acme 10-K (2026-02-14)", "Form 10-K for the fiscal year ended January 3, 2026", 2025),
    ("report.pdf", "Acme Annual\nReport 2024", 2024), ("report.pdf", "Acme 2024 Annual Report", 2024), ("report.pdf", "Geschäftsbericht 2023/24", 2024),
    ("Annual report 2024/2025", "", 2025), ("Climate strategy 2030", "", None), ("Report 2025, targets 2099", "", 2025),
    ("Product page", "Since 2012 we sell lignite. © 2019", None), ("Page", "Our plan for 2030", None),
    ("Page", "Since 2012 we report growing sales of lignite", None), ("Page", "We report 2019 sales of lignite", None),
    ("Page", "Since 2012 group accounts for 40 % of sales", None), ("report.pdf", "Annual Report & Accounts 2024", 2024),
    ("report.pdf", "Annual Report FY 2024", 2024), ("report.pdf", "Integrierter Bericht 2024", 2024),
    ("report.pdf", "Annual Report and Accounts 2024", 2024), ("report.pdf", "Integrated Annual Report for the financial year 2024", 2024),
    ("Page", "Annual Report 2099", None),
    ("Page", "Annual Report 2023, Annual Report 2024", None), ("report.pdf", "Acme", None)])
def test_the_year_is_the_one_reported_on_never_the_filing_date(title, text, expected):
    assert document_year(title, text) == expected


# --- a new collection -----------------------------------------------------------------------------------------------


def _evidence(blocks, fits=(), found=()):
    return Evidence(company_id="c", year=2025, collected_at="t", group_revenue=None, consolidation=None, blocks=blocks, fits=list(fits),
                    searches=[], items=list(found), activity_hashes={})


def test_rejections_and_an_analysts_items_are_kept():
    old = [Item(activity="gas", effect="open", kind="passage", quote="q", doc_id="d", rejected_by="u1"),
           Item(activity="oil", effect="for", kind="analyst", note="n", url="https://example.org", added_by="u1"),
           Item(activity="oil", effect="for", kind="passage", quote="gone", doc_id="d")]
    new = [Item(activity="gas", effect="for", kind="passage", quote="q", doc_id="d"), Item(activity="oil", effect="for", kind="passage", quote="q", doc_id="d")]
    kept = merge.keep_items(new, old)
    assert [(i.activity, i.quote, i.rejected_by, i.added_by) for i in kept] == [("gas", "q", "u1", None), ("oil", "q", None, None), ("oil", None, None, "u1")]


def test_rejecting_one_published_amount_leaves_the_other_of_the_same_sentence():
    amount, source = RevenueAmount(value=50, unit="EUR"), TextSource(doc_id="ar", doc_year=2025)
    revenue = [PublishedRevenue(p, amount, amount, "Coal mining and coal power brought 50 each.", source) for p in ("thermal_coal_mining", "coal_power")]

    def thermal_coal() -> list[Item]:
        return [i for i in items.published_items(revenue, RULES.activities, None, 2025) if i.activity == "thermal_coal"]

    old = [i.model_copy(update={"rejected_by": "u1"}) if i.effect == "open" else i for i in thermal_coal()]
    assert [(i.effect, i.rejected_by) for i in merge.keep_items(thermal_coal(), old)] == [("for", None), ("open", "u1")]


def test_a_corrected_fit_follows_its_block_and_is_listed_when_the_text_changed():
    correction = dict(activity="gas", answer="denied", note="Asked them.", corrected_by="u1")
    old = _evidence([Block(id="segment-1", kind="segment", segment="A", text="a"), Block(id="segment-2", kind="segment", segment="B", text="b")],
                    [Fit(block="segment-1", **correction), Fit(block="segment-2", **correction)])
    blocks = [Block(id="segment-1", kind="segment", segment="B", text="b2"), Block(id="segment-2", kind="segment", segment="A", text="a")]
    fits, dropped = merge.keep_corrections([Fit(block=b.id, activity="gas", answer="possible") for b in blocks], blocks, old)
    assert [(f.block, f.answer) for f in fits] == [("segment-1", "possible"), ("segment-2", "denied")]
    assert [(d.segment, d.activity, d.answer, d.corrected_by) for d in dropped] == [("B", "gas", "denied", "u1")]
    (item,) = items.fit_items(fits, blocks, 2025)
    assert (item.effect, item.note, item.added_by, item.doc_year) == ("against", "Asked them.", "u1", 2025)


def test_an_amount_the_model_read_is_stored_in_the_published_unit():
    assert collect._canonical(12.5, "EUR million") == RevenueAmount(value=12_500_000, unit="EUR")
    assert collect._canonical(None, "EUR") is None
