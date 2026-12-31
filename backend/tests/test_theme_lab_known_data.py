"""Spec theme-lab-known-data, slice 1: what ARP already stores counts like a report. Real Postgres; the model is a stand-in, never a paid one."""

# ruff: noqa: F811  (the fixtures `standins` and `six` are imported and used as arguments)
from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import event

from arp.db import models as m
from arp.db.companies import ensure_universe_company
from arp.db.observations import ObservationIn, record
from arp.db.postgres_models import CompanyThemeExposureModel as Exposure
from arp.db.postgres_models import ThemeGraphModel, ThemeGraphNodeModel
from arp.db.session import engine, transaction
from arp.db.theme_exposure_read import included_box_names
from arp.domains.rd_lab.theme_builder import companies as companies_module
from arp.domains.rd_lab.theme_builder import hits as hits_module
from arp.domains.rd_lab.theme_builder import ratings as ratings_module
from arp.domains.rd_lab.theme_builder.companies import Filing, Rated, ThemeCompanies, applied_entries
from arp.domains.rd_lab.theme_builder.run_plan import WITHOUT_REPORT, cost_per_company
from arp.domains.rd_lab.theme_builder.stages import theme_stages
from arp.domains.rd_lab.theme_builder.store import CompanyScope
from arp.job_runtime.job_manager import JobManager
from arp.llm.factory import build_llm_client
from arp.research.pipeline import _match_company, create_theme_run
from arp.research.wide_search import Hits, StoredHit, WideSearch
from arp.schemas.common import CompanyRef
from arp.schemas.thematic import ActivityDefinition, ThemeDefinition
from tests import test_theme_builder_api as api
from tests.taxonomy_schema_helpers import registered_schema
from tests.test_company_reading import calls, standins  # noqa: F401  (fixture)
from tests.test_theme_builder_api import at, env  # noqa: F401  (the fixture `six` needs it)
from tests.test_theme_lab_run_settings import SIX, choose
from tests.test_theme_lab_wide_search import THEME, WITHOUT_WORD, Reports, results, run_with, statuses

pytestmark = pytest.mark.usefixtures("pg")

WORDS = {"a1": ["robot", "cobot"]}
NOW = datetime(2026, 12, 13, tzinfo=UTC)
SEGMENT, PAGE, EARLIER = StoredHit(activity_id="a1", text="Industrial robots"), StoredHit(activity_id="a1", text="Sells robots to car makers."), StoredHit(activity_id="a1", text="Robot makers")
# The six of the spec: A has nothing stored, B a reported segment, C a Company Page text, D an earlier result; E (no report) a segment, F (no report) nothing.
STORED = {"B": Hits(segment_names=[SEGMENT]), "C": Hits(pages=[PAGE]), "D": Hits(earlier=[EARLIER]), "E": Hits(segment_names=[SEGMENT])}
WITH_WORD = "Annual report 2025. We build robots and machines for factories."
SIX_REPORTS = Reports(A=WITHOUT_WORD, B=WITHOUT_WORD, C=WITHOUT_WORD, D=WITHOUT_WORD)  # E and F have none
SIX_COMPANIES = [CompanyRef(company_id=c, name=c) for c in "ABCDEF"]
ALL = ["segments", "pages", "earlier"]


def known_run(stand, run_store, *, find_in=ALL, hits=STORED, search_words=True, **wide):
    return run_with(stand, run_store, WideSearch(find_in=find_in, hits=hits, **wide), companies=SIX_COMPANIES, registry=SIX_REPORTS, search_words=search_words)


def text_fact(session, uuid, text: str, field_id: str = "company_note", *, route=m.Route.AUTO_ACCEPT) -> None:
    run_id = f"r_{field_id}_{route}"
    if session.get(m.Run, run_id) is None:
        session.add(m.Run(run_id=run_id, run_type="extraction", status=m.JobStatus.COMPLETED))
        session.flush()
    record(session, [ObservationIn(
        company_id=uuid, field_id=field_id, field_version=1, source_kind=m.SourceKind.EXTRACTION, period_end=None, value=text,
        value_state=m.ValueState.FOUND, route=route, run_id=run_id)])


# --- the hits ----------------------------------------------------------------------------------------------------------------


def test_a_text_of_the_company_page_with_a_search_word_is_a_hit_and_what_is_not_the_companys_own_is_not(pg):  # AC-15, AC-18
    with transaction(pg) as s:
        c, pending = ensure_universe_company(s, "C"), ensure_universe_company(s, "P")
        text_fact(s, c, "Sells robots to car makers.")
        text_fact(s, c, "Robot parts.", "theme:other")
        text_fact(s, c, "Cobot maker.", "vote:x:y")
        text_fact(s, pending, "Sells robots.", route=m.Route.REVIEW)
        found = hits_module._page_texts(s, {c, pending})
    assert found == {c: ["Sells robots to car makers."]}
    assert hits_module._stored_hits(WORDS, found[c], False) == [PAGE]


def test_the_earlier_results_of_other_themes_count_by_their_newest_run_and_never_those_of_the_theme_itself(pg):  # AC-16, AC-17
    with transaction(pg) as s:
        d, u, own = (ensure_universe_company(s, name) for name in "DUO")
        for taxonomy in ("OTHER", "MINE"):
            s.add(ThemeGraphModel(taxonomy_id=taxonomy, taxonomy_version=1, created_by="test"))
            s.flush()
            s.add(ThemeGraphNodeModel(taxonomy_id=taxonomy, taxonomy_version=1, node_id=f"n_{taxonomy}", kind="BusinessActivity", name="Robot makers", activity_id="a1",
                                      sources=[], status="approved", proposer={"kind": "user"}, proposed_at=NOW, methodology_version="v1"))
        for run_id, age in (("old", 2), ("new", 1), ("mine", 1)):
            s.add(m.Run(run_id=run_id, run_type="theme", status=m.JobStatus.COMPLETED, created_at=NOW - timedelta(days=age)))
        s.flush()
        for company, run_id, taxonomy, verdict in ((d, "new", "OTHER", "include"), (u, "new", "OTHER", "uncertain"), (u, "old", "OTHER", "include"),
                                                    (own, "mine", "MINE", "include")):
            s.add(Exposure(company_id=company, run_id=run_id, taxonomy_id=taxonomy, taxonomy_version=1, node_id=f"n_{taxonomy}", activity_id="a1",
                           verdict=verdict, exposure_estimate="minor"))
        s.flush()
        assert included_box_names(s, {d, u, own}, "MINE") == {d: ["Robot makers"]}  # u: its newest run is uncertain, own: the theme itself
        assert included_box_names(s, {own}) == {own: ["Robot makers"]}


def test_the_page_texts_are_the_current_ones_of_a_field_newest_period_first_and_a_list_gives_each_of_its_texts(pg):  # AC-15, AC-18
    def fact(session, uuid, value, field_id="company_note", period_end=None, route=m.Route.AUTO_ACCEPT):
        run_id = f"r_{field_id}_{route}_{period_end}_{value}"
        session.add(m.Run(run_id=run_id, run_type="extraction", status=m.JobStatus.COMPLETED))
        session.flush()
        record(session, [ObservationIn(company_id=uuid, field_id=field_id, field_version=1, source_kind=m.SourceKind.EXTRACTION, period_end=period_end, value=value,
                                       value_state=m.ValueState.FOUND, route=route, run_id=run_id)])

    with transaction(pg) as s:
        c = ensure_universe_company(s, "C")
        fact(s, c, "Old note.", period_end=date(2024, 12, 31))
        fact(s, c, "New note.", period_end=date(2025, 12, 31))
        fact(s, c, "Undated note.")
        fact(s, c, ["First of a list.", "Second of a list."], "company_tags")
        fact(s, c, "Decision text.", "vote_decision:x:y")
        fact(s, c, "Replaced.", "company_motto")
        s.query(m.CompanyFact).filter_by(field_id="company_motto").update({"valid_to": NOW})  # no longer the current value
        fact(s, c, 12, "company_year")  # a number is no text
        found = hits_module._page_texts(s, {c})[c]
    assert found == ["New note.", "Old note.", "Undated note.", "First of a list.", "Second of a list."]


def test_an_earlier_result_counts_only_from_a_finished_run_and_a_box_that_is_not_rejected(pg):  # AC-16
    with transaction(pg) as s:
        d, r = (ensure_universe_company(s, name) for name in "DR")
        s.add(ThemeGraphModel(taxonomy_id="OTHER", taxonomy_version=1, created_by="test"))
        s.flush()
        for node, status in (("n_ok", "approved"), ("n_no", "rejected")):
            s.add(ThemeGraphNodeModel(taxonomy_id="OTHER", taxonomy_version=1, node_id=node, kind="BusinessActivity", name=node, activity_id="a1",
                                      sources=[], status=status, proposer={"kind": "user"}, proposed_at=NOW, methodology_version="v1"))
        for run_id, status in (("fin", m.JobStatus.COMPLETED), ("run", m.JobStatus.RUNNING)):
            s.add(m.Run(run_id=run_id, run_type="theme", status=status, created_at=NOW))
        s.flush()
        for company, run_id, node in ((d, "fin", "n_ok"), (d, "fin", "n_no"), (r, "run", "n_ok")):
            s.add(Exposure(company_id=company, run_id=run_id, taxonomy_id="OTHER", taxonomy_version=1, node_id=node, activity_id="a1", verdict="include", exposure_estimate="minor"))
        s.flush()
        assert included_box_names(s, {d, r}) == {d: ["n_ok"]}


def test_a_company_found_by_a_stored_text_has_the_places_in_found_by(standins, run_store):  # AC-5
    run_id = known_run(standins, run_store)
    found = results(run_store, run_id)
    assert [found[c]["found_by"] for c in "BCD"] == [["segments"], ["pages"], ["earlier"]]
    rated = {r.company_id: r for r in ratings_module.rated_companies(run_store, [run_store.load_manifest(run_id)])}  # and as the company's rating says it
    assert [rated[c].found_by for c in "BCD"] == [["segments"], ["pages"], ["earlier"]]


def test_the_list_asks_for_the_earlier_results_of_the_other_themes_only_and_so_does_the_run(known, monkeypatch):  # AC-17
    asked = []
    original = hits_module.included_box_names
    monkeypatch.setattr(hits_module, "included_box_names", lambda s, wanted, without_taxonomy=None: asked.append(without_taxonomy) or original(s, wanted, without_taxonomy))
    choose(known)
    known.call("POST", f"{at(known.state)}/run", {"company_ids": ["A"]}, 201)
    assert asked and set(asked) == {known.state["taxonomy_id"]}


def test_a_company_rated_without_a_report_and_without_a_filing_has_no_report_in_the_applied_list():  # AC-13
    rating = ratings_module.CompanyRating(company_id="E", name="E", run_id="r", rated_at="2027-03-01T10:00:00", activity_id="a", activity="a", rating="None",
                                          confidence=0.0, rationale="x", not_read="known_only", decision="open")
    row = companies_module.CompanyRow.model_construct(company_id="E", name="E", action="has_result", filing=None)
    listed = ThemeCompanies.model_construct(rows=[row], left_out=[])
    assert [e.has_report for e in applied_entries(listed, Rated([rating], ["E"]))] == [False]


def test_a_long_text_is_cut_to_the_300_characters_that_start_at_the_hit():  # AC-37
    text = "x" * 499 + " robots " + "y" * 493
    assert len(text) == 1000
    assert hits_module._stored_hits(WORDS, [text], False)[0].text == "…" + text[500:800] + "…"
    short = "robots " + "y" * 600
    assert hits_module._stored_hits(WORDS, [short], False)[0].text == short[:300] + "…"
    assert hits_module._stored_hits(WORDS, ["z" * 499 + " robot"], False)[0].text == "…" + ("z" * 499 + " robot")[500:]


@pytest.mark.parametrize(("text", "expected_start"), [
    ("We make electrolyzers", "electrolyzers"),  # the American spelling is a hit of "electrolyser", so the text is cut there
    ("Hydrogen is a gas. We sell hydrogen generation units.", "hydrogen generation units"),  # not at the first word of the phrase
    ("Robotics is a trend. We sell a robot arm.", "robot arm"),  # not at "Robotics", which is no hit of "robot"
])
def test_a_long_text_is_cut_where_the_rule_that_found_the_hit_finds_it(text, expected_start):  # AC-37
    words = {"a1": ["electrolyser" if "lyzer" in text else "hydrogen generation" if "generation" in text else "robot"]}
    long = "x " * 200 + text + " " + "y " * 200
    shown = hits_module._stored_hits(words, [long], False)[0].text
    assert shown.startswith("…" + expected_start) and shown.endswith("…") and len(shown) <= 302


def test_the_stored_texts_are_looked_at_as_a_whole_first_and_a_word_across_two_texts_is_no_hit():
    two = {"a1": ["hydrogen generation"]}
    assert hits_module._stored_hits(two, ["Hydrogen", "generation of power"], False) == []
    assert hits_module._stored_hits(two, ["Nothing", "We sell hydrogen generation units."], False) == [StoredHit(activity_id="a1", text="We sell hydrogen generation units.")]


def test_a_word_cut_by_the_300th_character_is_no_hit_and_words_that_stand_apart_are_a_hit_only_with_near_words():  # AC-37, AC-42
    cut = "x " * 146 + "xx " + "Robotics is a trend. " + "y " * 100 + "We sell a robot arm."
    assert cut[:300].endswith("Robot") and cut[300] == "i"  # "Robot" ends at the 300th character
    shown = hits_module._stored_hits({"a1": ["robot"]}, [cut], False)[0].text
    assert shown.startswith("…") and "robot arm" in shown
    apart = {"a1": ["hydrogen generation"]}
    long = "x " * 200 + "We sell hydrogen based energy generation units. " + "y " * 200
    assert hits_module._stored_hits(apart, [long], False) == []
    near = hits_module._stored_hits(apart, [long], True)
    assert len(near) == 1 and near[0].text.startswith("…hydrogen based energy generation") and len(near[0].text) <= 302


def test_a_run_that_was_stopped_goes_on_with_the_places_it_started_with(standins, run_store):  # AC-23
    from arp.orchestration.resume import resume_run

    settings = standins[0]
    wide = WideSearch(find_in=["segments"], hits={"B": Hits(segment_names=[SEGMENT]), "C": Hits(pages=[PAGE])})  # C's text is of a place the run does not look in
    run_id = create_theme_run(THEME, SIX_COMPANIES[:3], settings, run_store, search_words=True, extraction_schema=registered_schema(*THEME.activities), wide=wide)
    JobManager(run_store).request_cancel(run_id)
    llm = build_llm_client(settings)
    asyncio.run(resume_run(run_id, llm=llm, verifier_llm=llm, registry=SIX_REPORTS, settings=settings, run_store=run_store))
    assert statuses(run_store, run_id) == {"A": "no_search_word", "B": "selected", "C": "no_search_word"}


def test_a_stored_hit_does_not_overrule_a_must_match_of_similar_meaning(standins, run_store):  # AC-36
    from tests import test_theme_lab_meaning as meaning

    meaning.scores_of(standins, meaning.thirty_scores())
    wide = meaning.wide(must_match=["meaning"], meaning_top=25, find_in=ALL, hits={"D": Hits(earlier=[EARLIER])})  # D: far down, but ARP stores a hit
    run_id = run_with(standins, run_store, wide, search_words=True, registry=meaning.REPORTS)
    assert statuses(run_store, run_id)["D"] == "no_similar_meaning"


def test_the_first_text_with_a_hit_is_shown_and_a_segment_comes_first_in_alphabetical_order():
    assert hits_module._stored_hits(WORDS, ["Nothing here", "Robot arms", "Cobot cells"], False) == [StoredHit(activity_id="a1", text="Robot arms")]
    assert hits_module._stored_hits(WORDS, [], False) == []


# --- the model reads what is found, the others wait for a person ------------------------------------------------------------


def test_what_arp_stores_counts_as_a_hit_of_the_search_words_and_a_company_without_one_is_not_read(standins, run_store):  # AC-1, AC-2, AC-3
    run_id = known_run(standins, run_store)
    assert statuses(run_store, run_id)["A"] == "no_search_word"
    assert {c: s for c, s in statuses(run_store, run_id).items() if c in "BCD"} == {"B": "selected", "C": "selected", "D": "selected"}
    again = known_run(standins, run_store, find_in=[], hits=STORED)
    assert [statuses(run_store, again)[c] for c in "ABCD"] == ["no_search_word"] * 4


def test_each_place_counts_only_if_the_run_looks_in_it_and_the_company_says_where_it_was_found(standins, run_store):  # AC-4, AC-5
    run_id = known_run(standins, run_store, find_in=ALL)
    found = results(run_store, run_id)
    assert (found["B"]["found_by"], found["C"]["found_by"], found["D"]["found_by"], found["A"]["found_by"]) == (["segments"], ["pages"], ["earlier"], [])
    only = known_run(standins, run_store, find_in=["pages"])
    assert [statuses(run_store, only)[c] for c in "ABCD"] == ["no_search_word", "no_search_word", "selected", "no_search_word"]


def test_a_company_without_a_report_and_with_a_hit_waits_for_a_person_and_no_model_reads_it(standins, run_store):  # AC-6, AC-7, AC-9
    run_id = known_run(standins, run_store)
    found = results(run_store, run_id)
    assert statuses(run_store, run_id)["E"] == "known_only" and statuses(run_store, run_id)["F"] == "no_documents"
    e = found["E"]
    assert e["adjudicator_rationale"] == "No report to read. ARP knows from its reported segments: “Industrial robots”."
    assert (e["verdict"], e["exposure_estimate"], e["confidence"], e["citations"], e["flagged_for_review"]) == ("uncertain", "none", 0.0, [], True)
    assert len(calls(standins[2], "AdjudicatorOutput")) == 3  # B, C and D only


def test_the_cost_of_a_company_is_that_of_one_with_a_report(standins, run_store):  # AC-19 of theme-lab-three-pages
    run = run_store.load_manifest(known_run(standins, run_store)).model_copy(update={"estimated_cost_usd": 2.0})
    assert run.completed_count == 6  # E and F have no report, so no model read them and they cost nothing
    assert cost_per_company([run], run_store.count_matches_with([run.run_id], WITHOUT_REPORT)) == 0.5


@pytest.mark.parametrize(("hit", "name"), [
    (Hits(pages=[PAGE]), "its Company Page"), (Hits(earlier=[EARLIER]), "an earlier theme"),
    (Hits(segment_names=[SEGMENT], pages=[PAGE]), "its reported segments")])
def test_the_rationale_names_the_first_place_of_the_order_that_has_a_hit(standins, run_store, hit, name):
    run_id = run_with(standins, run_store, WideSearch(find_in=ALL, hits={"E": hit}), companies=[SIX_COMPANIES[4]], registry=SIX_REPORTS)
    assert f"ARP knows from {name}:" in results(run_store, run_id)["E"]["adjudicator_rationale"]


def test_the_search_words_off_leave_the_stored_hits_without_effect(standins, run_store):  # AC-19, AC-20, AC-21
    run_id = known_run(standins, run_store, search_words=False, can_find=["words"])
    assert [statuses(run_store, run_id)[c] for c in "ABCDEF"] == ["not_found", "selected", "selected", "selected", "known_only", "no_documents"]
    chain = known_run(standins, run_store, search_words=False, can_find=["chain"])
    assert [statuses(run_store, chain)[c] for c in "ABCDEF"] == ["not_found"] * 4 + ["no_documents"] * 2


def test_a_company_to_check_anyway_has_no_stored_hit(standins, run_store):  # AC-34
    run_id = known_run(standins, run_store, hits={}, check_anyway=["A"])
    assert statuses(run_store, run_id)["A"] == "no_search_word"


def test_a_pair_with_a_hit_makes_the_company_wait_and_its_other_pairs_stay_without_documents_unflagged(standins, run_store):  # AC-29, AC-30
    two = ThemeDefinition(name="Robots", description="", activities=[
        ActivityDefinition(activity_id=a, name=a, in_scope_description="i", out_of_scope_description="o", seed_keywords=["robot"]) for a in ("a1", "a2")])
    wide = WideSearch(find_in=ALL, hits={"E": Hits(segment_names=[StoredHit(activity_id="a2", text="Industrial robots")])})
    llm = build_llm_client(standins[0])
    matched = asyncio.run(_match_company(SIX_COMPANIES[4], two, registry=Reports(), llm=llm, verifier_llm=llm, settings=standins[0], wide=wide))
    assert [(x.evidence_status, x.flagged_for_review) for x in matched.matches] == [("no_documents", False), ("known_only", True)]


def test_a_report_that_cannot_be_read_stays_an_error_whatever_is_stored(standins, run_store):  # AC-27
    class Unreadable(Reports):
        def unread_error(self, company):
            return RuntimeError("The PDF has no readable text")

    run_id = run_with(standins, run_store, WideSearch(find_in=ALL, hits={"E": STORED["E"]}), companies=[SIX_COMPANIES[4]], registry=Unreadable())
    assert results(run_store, run_id) == {} and "no readable text" in run_store.read_errors(run_id)[0]["error"]


def test_a_rating_of_a_company_without_a_report_waits_for_a_person_and_an_earlier_rating_from_a_report_stays(standins, run_store):  # AC-8, AC-10, AC-31
    run_id = known_run(standins, run_store)
    runs = [run_store.load_manifest(run_id)]
    rated = {r.company_id: r for r in ratings_module.rated_companies(run_store, runs)}
    assert (rated["E"].not_read, rated["E"].decision, rated["E"].rating) == ("known_only", "open", "None") and "F" not in rated
    stages = {c.company_id: c for c in theme_stages(run_store, runs, list(rated.values()), None).companies}
    assert (stages["E"].outcome, stages["F"].stopped_at, stages["F"].reason) == ("needs_person", "report", "no_usable_report")
    earlier = run_with(standins, run_store, WideSearch(), companies=[SIX_COMPANIES[4]], registry=Reports(E=WITH_WORD))  # rated from a report before
    both = ratings_module.rated_companies(run_store, [run_store.load_manifest(run_id), run_store.load_manifest(earlier)])  # newest first
    assert {r.company_id: r.not_read for r in both}["E"] is None


# --- the list ----------------------------------------------------------------------------------------------------------------


@pytest.fixture
def known(env, monkeypatch):
    """The six of the spec: A to D have a filing, E and F none. B and E have a reported segment, C a Company Page text, D an earlier result."""
    from tests.test_theme_lab_run_settings import CODES

    monkeypatch.setattr(api, "REFS", SIX)
    for ref in SIX[:4]:
        api._store_document(env.dsn, ref.company_id, "Annual report 2025")
    with transaction(env.dsn) as session:
        uuid = {c.company_id: ensure_universe_company(session, c.company_id) for c in SIX}
        for company_id, code in CODES.items():
            session.add(m.CompanyClassification(company_id=uuid[company_id], scheme="NACE2.1", code=code, basis="reported", source="test"))
    seg = {uuid["B"]: ["PEM electrolysers"], uuid["E"]: ["PEM electrolysers"]}
    monkeypatch.setattr(hits_module, "segment_names", lambda _s, wanted: {u: n for u, n in seg.items() if u in wanted})
    monkeypatch.setattr(hits_module, "_page_texts", lambda _s, wanted: {uuid["C"]: ["Sells PEM electrolysers to car makers."]} if uuid["C"] in wanted else {})
    monkeypatch.setattr(hits_module, "included_box_names", lambda _s, wanted, without_taxonomy=None: {uuid["D"]: ["PEM electrolyser makers"]} if uuid["D"] in wanted else {})
    env.state = env.approved_theme()
    return env


def rows_of(listed: dict) -> dict[str, tuple[str, str | None]]:
    return {r["company_id"]: (r["action"], r["filing"]) for r in listed["rows"]}


def test_a_company_without_a_filing_and_with_a_stored_hit_is_to_be_read_and_the_found_counts_say_how_many(known):  # AC-13, AC-15
    listed = choose(known)
    assert rows_of(listed)["E"] == ("read", None) and rows_of(listed)["F"] == ("missing", None) and rows_of(listed)["A"][0] == "read"
    assert {k: listed["found"][k] for k in ("segments", "pages", "earlier")} == {"segments": 2, "pages": 1, "earlier": 1}
    off = choose(known, find_in=[])
    assert rows_of(off)["E"][0] == "missing" and off["found"]["pages"] == 1  # the counts are the same, whatever is chosen
    assert rows_of(choose(known, search_words=False))["E"][0] == "missing"


def test_the_places_are_a_setting_that_a_profile_keeps_and_an_old_profile_has_all_three(known):  # AC-24, AC-25, AC-26
    from arp.domains.rd_lab.theme_builder.store import RunSettings

    assert RunSettings.model_validate({"passages": 6}).find_in == ALL
    known.call("PUT", f"{at(known.state)}/companies", {**{"source_id": "index:H2"}, "find_in": ["news"]}, 422)
    assert choose(known, find_in=["earlier", "pages", "pages"])["scope"]["find_in"] == ["pages", "earlier"]


def test_the_run_stores_only_the_places_it_looks_in_and_a_retry_keeps_them(known):  # AC-22
    choose(known, find_in=["pages"])
    started = known.call("POST", f"{at(known.state)}/run", {"company_ids": ["A", "C"]}, 201)
    params = known.runs.load_manifest(started["run_id"]).params
    assert started["settings"]["find_in"] == ["pages"] and set(params["hits"]) == {"C"} and params["hits"]["C"]["segment_names"] == []
    JobManager(known.runs).finish_run(started["run_id"])
    choose(known)
    again = known.call("POST", f"{at(known.state)}/run", {"company_ids": ["A"], "retry": True}, 201)
    assert again["settings"]["find_in"] == ["pages"]


def test_the_applied_list_says_a_company_without_a_filing_has_no_report_even_if_it_is_to_be_read(known):  # AC-13
    listed = choose(known)
    entries = {e.company_id: e.has_report for e in applied_entries(ThemeCompanies.model_validate(listed), Rated([], []))}
    assert (entries["E"], entries["A"], entries["F"]) == (False, True, False)


def test_a_company_rated_without_a_report_is_to_be_read_when_a_report_comes_in_whatever_its_date(pg, monkeypatch, tmp_path):  # AC-32
    rating = ratings_module.CompanyRating(company_id="E", name="E", run_id="r", rated_at="2027-03-01T10:00:00", activity_id="a", activity="a", rating="None",
                                          confidence=0.0, rationale="x", not_read="known_only", decision="open")
    monkeypatch.setattr(companies_module, "hits_of", lambda refs, *_a: ({c.company_id: Hits() for c in refs}, {c.company_id: set() for c in refs}))
    monkeypatch.setattr(companies_module, "latest_filings", lambda ids, cut_off=None: {})
    monkeypatch.setattr(companies_module, "_on_disk", lambda _d, _c: Filing(title="Annual report 2027"))  # a file, no date of arrival
    listed = companies_module.company_list([CompanyRef(company_id="E", name="E")], CompanyScope(), Rated([rating], ["E"]), None, documents_dir=tmp_path,
                                           esef=False, activities=1, reported_revenue_default=False, words=WORDS)
    assert [(r.action, r.filing) for r in listed.rows] == [("read", "Annual report 2027")]
    assert not companies_module._is_new(Filing(title="x"), rating.model_copy(update={"not_read": "not_found"}))


def test_a_company_whose_only_report_is_later_than_the_cut_off_stays_missing(pg, monkeypatch, tmp_path):  # AC-33
    monkeypatch.setattr(companies_module, "hits_of", lambda refs, *_a: ({c.company_id: Hits(segment_names=[SEGMENT]) for c in refs}, {c.company_id: set() for c in refs}))
    monkeypatch.setattr(companies_module, "latest_filings", lambda ids, cut_off=None: {} if cut_off else {"E": Filing(title="Annual report 2027")})
    refs = [CompanyRef(company_id="E", name="E"), CompanyRef(company_id="F", name="F")]
    rows = {}
    for cut_off in (None, "2027-02-26"):
        listed = companies_module.company_list(refs, CompanyScope(), Rated([], ["E", "F"]), None, documents_dir=tmp_path, esef=False, activities=1,
                                               reported_revenue_default=False, words=WORDS, cut_off=cut_off)
        rows[cut_off] = {r.company_id: (r.action, r.filing) for r in listed.rows}
    assert rows[None] == {"E": ("read", "Annual report 2027"), "F": ("read", None)}  # F has no report at all, but a stored hit
    assert rows["2027-02-26"] == {"E": ("missing", None), "F": ("read", None)}


def test_the_stored_hits_take_the_same_number_of_queries_for_ten_companies_and_for_a_few_hundred(pg):  # AC-28
    from uuid import uuid4

    def queries(count: int) -> int:
        refs = [CompanyRef(company_id=f"c{i}", name=f"c{i}") for i in range(count)]
        registry = {r.company_id: uuid4() for r in refs}
        seen: list[str] = []
        listener = lambda _c, _cur, statement, *_a: seen.append(statement)  # noqa: E731
        event.listen(engine(), "before_cursor_execute", listener)
        try:
            hits_module.index_hits(refs, registry, {}, [], [], WORDS, near_words=True, taxonomy_id="T")
        finally:
            event.remove(engine(), "before_cursor_execute", listener)
        return len(seen)

    assert queries(10) == queries(300) > 0
