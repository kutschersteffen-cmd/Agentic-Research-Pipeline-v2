"""A company whose English reports hold none of an activity's search words is not sent to the model."""
import pytest

from arp.config import Settings
from arp.research.match_graph import match_company_activity
from arp.research.matcher_agents import AdjudicatorOutput
from arp.research.search_words import words_not_found
from arp.schemas.common import CompanyRef, DocType, SourceDocument
from arp.schemas.thematic import ActivityDefinition, AgentOpinion, ExposureEstimate, MatchVerdict

WORDS = ["Makes electrolysers", "electrolyser", "SOEC"]
_ENGLISH = "The board met four times during the year to review the governance of the group and the audit of the accounts. "


def _doc(text: str, filler: str = _ENGLISH) -> SourceDocument:
    return SourceDocument(company_id="c1", doc_type=DocType.ANNUAL_REPORT_10K, title="10-K", full_text=f"{filler * 3}{text}")


def test_an_english_report_without_a_search_word_names_the_words_looked_for():
    assert words_not_found([_doc("We sell shoes.")], WORDS, ("iridium", "electrolyser")) == [*WORDS, "iridium"]


@pytest.mark.parametrize("text", [
    "We sell the Aqualyzer electrolyzer.",  # American spelling
    "Our ELECTROLYSERS run in Texas.",
    "We ship electro-\nlysers to customers.",  # broken at the end of a line
    "Our SOEC stacks last longer.",
    "We buy iridium.",  # a word of another box of the graph
])
def test_a_report_with_any_search_word_is_read(text):
    assert words_not_found([_doc("We sell shoes."), _doc(text)], WORDS, ("iridium",)) == []


@pytest.mark.parametrize(("word", "text"), [
    ("batteries", "electric vehicle battery assembly"), ("battery", "We recycle batteries."),
    ("aluminium", "We roll aluminum."), ("carbon fibre", "We spin carbon fibers."), ("data centre", "We run data centers."),
])
def test_singular_plural_and_british_or_american_spelling_find_each_other(word, text):
    assert words_not_found([_doc(text)], [word, "electrolyser"]) == []
    assert words_not_found([_doc("We sell shoes.")], [word, "electrolyser"]) == [word, "electrolyser"]


def test_an_acronym_counts_only_as_a_whole_word():
    assert words_not_found([_doc("A socio-economic SOECIAL note.")], WORDS) == WORDS


def test_the_model_reads_when_the_rule_would_be_unsafe():
    shoes = _doc("We sell shoes.")
    assert words_not_found([shoes], ["PEM electrolysis", "SOEC"]) == []  # only phrases and acronyms: a report may use other words
    assert words_not_found([], WORDS) == []
    german = _doc("", "Der Vorstand hat die Lage der Gesellschaft und die Prüfung der Bücher mit dem Aufsichtsrat für das Jahr beraten. ")
    assert words_not_found([shoes, german], WORDS) == []
    japanese = _doc("", "当社は水素を製造する水電解装置を販売しています。")
    assert words_not_found([japanese], WORDS) == []


async def test_the_match_costs_no_model_call_and_says_so(pg, fake_llm):
    activity = ActivityDefinition(name="Electrolysers", in_scope_description="Makes electrolysers.", out_of_scope_description="", seed_keywords=WORDS)
    doc = _doc("We sell shoes that produce no hydrogen.")
    llm = fake_llm({})

    match, usages = await match_company_activity(
        CompanyRef(company_id="c1", name="Acme"), activity, documents=[doc], documents_by_id={doc.doc_id: doc}, llm=llm,
        settings=Settings(anthropic_api_key="unused", hybrid_retrieval_enabled=False, retrieval_backend="bm25", rerank_enabled=False))

    assert (match.evidence_status, match.verdict, match.exposure_estimate) == ("no_search_word", MatchVerdict.UNCERTAIN, ExposureEstimate.NONE)
    assert "Makes electrolysers, electrolyser, SOEC" in match.adjudicator_rationale
    assert (match.advocate, match.opposing, match.flagged_for_review, usages, llm.prompts) == (None, None, False, [], [])


async def test_a_report_with_the_word_goes_to_the_model(pg, fake_llm):
    activity = ActivityDefinition(name="Electrolysers", in_scope_description="Makes electrolysers.", out_of_scope_description="", seed_keywords=WORDS)
    doc = _doc("We make the electrolyser stacks in Berlin.")
    opinion = AgentOpinion(stance="s", rationale="r", citations=[], exposure_estimate=ExposureEstimate.MINOR)
    llm = fake_llm({"AgentOpinion": [opinion, opinion], "AdjudicatorOutput": [AdjudicatorOutput(
        verdict=MatchVerdict.INCLUDE, exposure_estimate=ExposureEstimate.MINOR, confidence=0.9, adjudicator_rationale="ok", citations=[])]})

    match, _ = await match_company_activity(
        CompanyRef(company_id="c1", name="Acme"), activity, documents=[doc], documents_by_id={doc.doc_id: doc}, llm=llm,
        settings=Settings(anthropic_api_key="unused", hybrid_retrieval_enabled=False, retrieval_backend="bm25", rerank_enabled=False))

    assert match.evidence_status == "selected"
    assert len(llm.prompts) == 3


async def test_the_model_sees_the_passage_that_names_the_activity(pg, fake_llm):
    words = ["electrolyser", "hydrogen production", "water splitting plant", "stack cell", "proton exchange membrane", "solid oxide",
             "alkaline bath", "high temperature", "bipolar plate"]
    activity = ActivityDefinition(name="Electrolysers", in_scope_description="Makes electrolysers.", out_of_scope_description="", seed_keywords=words)
    # Four pages hold every single word of the phrases and would take all four places; one page names the activity.
    crowd = [f"{_ENGLISH * 6}{' and '.join(words[1:])}."] * 4
    doc = _doc("\n\n".join([*crowd, *[_ENGLISH * 7] * 30, f"{_ENGLISH * 6}We intend to stop new commercial activity in the electrolyzer space."]))
    opinion = AgentOpinion(stance="s", rationale="r", citations=[], exposure_estimate=ExposureEstimate.NONE)
    llm = fake_llm({"AgentOpinion": [opinion, opinion], "AdjudicatorOutput": [AdjudicatorOutput(
        verdict=MatchVerdict.EXCLUDE, exposure_estimate=ExposureEstimate.NONE, confidence=0.9, adjudicator_rationale="ok", citations=[])]})

    match, _ = await match_company_activity(
        CompanyRef(company_id="c1", name="Acme"), activity, documents=[doc], documents_by_id={doc.doc_id: doc}, llm=llm,
        settings=Settings(anthropic_api_key="unused", evidence_profile="fulltext", evidence_max_chunks=4))

    assert "electrolyzer space" in llm.prompts[0]
    assert len(match.evidence) == 4
