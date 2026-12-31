"""Spec theme-lab-wide-search, slice 1: the five ways to find a company, the rule that says whether the model reads a report, and what the list,
the run, the ratings and the stages say about it. Real Postgres; the model is a stand-in, never a paid one."""

# ruff: noqa: F811  (the fixtures `standins` and `six` are imported and used as arguments)
from __future__ import annotations

import asyncio
from datetime import date
from types import SimpleNamespace

import pytest
from sqlalchemy import update

from arp.db import models as m
from arp.db.companies import ensure_universe_company
from arp.db.models import CompanyRelation
from arp.db.observations import ObservationIn, record
from arp.db.session import transaction
from arp.domains.rd_lab.theme_builder import hits as hits_module
from arp.domains.rd_lab.theme_builder import ratings as ratings_module
from arp.domains.rd_lab.theme_builder.stages import theme_stages
from arp.job_runtime.job_manager import JobManager
from arp.llm.factory import build_llm_client
from arp.research.pipeline import create_theme_run, execute_theme_run
from arp.research.search_words import names_hold_word, prepared
from arp.research.wide_search import Hits, WideSearch
from arp.schemas.common import CompanyRef, SourceDocument
from arp.schemas.thematic import ActivityDefinition, ThemeDefinition
from tests import test_theme_builder_api as api
from tests.test_company_reading import calls, standins  # noqa: F401  (fixture)
from tests.test_theme_builder_api import at, env  # noqa: F401  (the fixture `six` needs it)
from tests.test_theme_lab_run_settings import INDEX, SIX, choose, ids, six  # noqa: F401  (the fixture)

pytestmark = pytest.mark.usefixtures("pg")

THEME = ThemeDefinition(name="Robots", description="Machines that move.", activities=[ActivityDefinition(
    activity_id="a1", name="Factory automation", in_scope_description="Builds machines for factories.", out_of_scope_description="Sells shoes.",
    seed_keywords=["robot", "cobot"])])
WITH_WORD = "Annual report 2025. We build robots and machines for factories."
WITHOUT_WORD = "Annual report 2025. We build machines for factories."
FIVE = [CompanyRef(company_id=c, name=c) for c in "ABCDE"]


class Reports:
    """Each company has its own report; a company without one has no document."""

    def __init__(self, language: str = "en", **reports: str) -> None:
        self.reports, self.language = reports, language

    async def fetch_all(self, company):
        text = self.reports.get(company.company_id)
        return [SourceDocument(doc_id=f"d_{company.company_id}", company_id=company.company_id, doc_type="annual_report", title="Report",
                               full_text=text, language=self.language)] if text else []

    def unread_error(self, company):
        return None


REPORTS = Reports(A=WITH_WORD, B=WITHOUT_WORD, C=WITHOUT_WORD, D=WITHOUT_WORD, E=WITHOUT_WORD)


def run_with(stand, run_store, wide: WideSearch, *, companies=FIVE, registry=REPORTS, search_words: bool = True) -> str:
    settings = stand[0]
    run_id = create_theme_run(THEME, companies, settings, run_store, search_words=search_words, wide=wide)
    llm = build_llm_client(settings)
    asyncio.run(execute_theme_run(run_id, THEME, companies, llm=llm, verifier_llm=llm, registry=registry, settings=settings, run_store=run_store))
    return run_id


def results(run_store, run_id: str) -> dict[str, dict]:
    return {r["_key"]: r["company_matches"][0] for r in run_store.read_results(run_id)}


def statuses(run_store, run_id: str) -> dict[str, str]:
    return {c: m["evidence_status"] for c, m in results(run_store, run_id).items()}


def read_by_the_model(stand) -> int:
    return len(calls(stand[2], "AdjudicatorOutput"))


# --- the rule: which reports the model reads -----------------------------------------------------------------------------


def test_with_the_defaults_only_a_report_with_a_search_word_is_read(standins, run_store):  # AC-1
    run_id = run_with(standins, run_store, WideSearch())
    assert statuses(run_store, run_id) == {"A": "selected", "B": "no_search_word", "C": "no_search_word", "D": "no_search_word", "E": "no_search_word"}
    assert read_by_the_model(standins) == 1


def test_can_find_reads_a_company_one_way_finds_and_says_why_it_did_not_read_the_others(standins, run_store):  # AC-2, AC-3, AC-4
    wide = WideSearch(can_find=["words", "code"], code_must_match=False, hits={"B": Hits(code=True)})
    run_id = run_with(standins, run_store, wide, search_words=False)
    assert statuses(run_store, run_id) == {"A": "selected", "B": "selected", "C": "not_found", "D": "not_found", "E": "not_found"}
    assert read_by_the_model(standins) == 2
    found = results(run_store, run_id)
    assert found["E"]["adjudicator_rationale"] == "Not read by the model: none of the chosen ways found it (search words, industry code)."
    assert (found["B"]["found_by"], found["A"]["found_by"], found["E"]["found_by"]) == (["code"], ["words"], [])
    assert (found["E"]["verdict"], found["E"]["confidence"], found["E"]["citations"], found["E"]["flagged_for_review"]) == ("uncertain", 0.0, [], False)


def test_search_words_that_must_match_come_first_and_can_find_adds_nobody(standins, run_store):  # AC-6
    wide = WideSearch(can_find=["segments"], hits={"C": Hits(segments=["a1"])})
    assert statuses(run_store, run_with(standins, run_store, wide))["C"] == "no_search_word"
    assert read_by_the_model(standins) == 1


def test_with_every_way_off_the_model_reads_every_report(standins, run_store):  # AC-7
    run_id = run_with(standins, run_store, WideSearch(), search_words=False)
    assert set(statuses(run_store, run_id).values()) == {"selected"} and read_by_the_model(standins) == 5


def test_a_way_that_needs_no_report_reads_a_company_the_words_do_not_find(standins, run_store):  # AC-12
    wide = WideSearch(can_find=["chain"], hits={"D": Hits(chain=True)})
    run_id = run_with(standins, run_store, wide, companies=[c for c in FIVE if c.company_id != "A"], search_words=False)
    assert statuses(run_store, run_id) == {"B": "not_found", "C": "not_found", "D": "selected", "E": "not_found"}


def test_a_company_to_check_anyway_counts_as_found_by_every_way_but_its_found_by_stays_empty(standins, run_store):  # AC-48, AC-70
    wide = WideSearch(can_find=["segments"], check_anyway=["E"])
    run_id = run_with(standins, run_store, wide, companies=[FIVE[4]], search_words=False)
    found = results(run_store, run_id)["E"]
    assert (found["evidence_status"], found["found_by"]) == ("selected", [])


def test_search_words_that_must_match_still_apply_to_a_company_to_check_anyway(standins, run_store):  # AC-47
    run_id = run_with(standins, run_store, WideSearch(check_anyway=["E"]), companies=[FIVE[4]])
    assert statuses(run_store, run_id) == {"E": "no_search_word"}


def test_a_report_that_is_not_english_counts_as_a_hit_for_the_search_words(standins, run_store):  # AC-18
    german = Reports("de", E="Jahresbericht 2025. Wir bauen machines for factories.")
    run_id = run_with(standins, run_store, WideSearch(can_find=["words"]), companies=[FIVE[4]], registry=german, search_words=False)
    assert statuses(run_store, run_id) == {"E": "selected"}


def test_a_company_without_a_document_stays_without_one_whatever_the_ways_say(standins, run_store):  # AC-51
    run_id = run_with(standins, run_store, WideSearch(can_find=["code"]), companies=[FIVE[4]], registry=Reports(), search_words=False)
    assert statuses(run_store, run_id) == {"E": "no_documents"}


def test_a_filter_on_codes_that_must_match_leaves_the_rest_to_the_other_ways_of_the_list(standins, run_store):  # AC-69
    wide = WideSearch(can_find=["segments"], code_must_match=True, hits={"B": Hits(code=True)})
    assert statuses(run_store, run_with(standins, run_store, wide, companies=[FIVE[1]], search_words=False)) == {"B": "selected"}


def test_the_ways_are_stored_with_the_run_and_a_run_without_them_has_the_defaults(standins, run_store):  # AC-16
    wide = WideSearch(can_find=["words", "code"], meaning_top=25, check_anyway=["E"], hits={"B": Hits(code=True, segments=["a1"])})
    run_id = create_theme_run(THEME, FIVE, standins[0], run_store, wide=wide)
    params = run_store.load_manifest(run_id).params
    assert WideSearch.from_params(params) == wide and params["hits"]["B"]["segments"] == ["a1"]
    assert WideSearch.from_params({"search_words": True}) == WideSearch()


# --- what the ratings and the stages say ---------------------------------------------------------------------------------


def test_a_rating_carries_found_by_and_a_company_not_found_stops_at_the_words(standins, run_store):  # AC-4, AC-30
    wide = WideSearch(can_find=["words", "code"], hits={"B": Hits(code=True)})
    run_id = run_with(standins, run_store, wide, search_words=False)
    runs = [run_store.load_manifest(run_id)]
    rated = {r.company_id: r for r in ratings_module.rated_companies(run_store, runs)}
    assert (rated["B"].found_by, rated["E"].found_by, rated["E"].not_read) == (["code"], [], "not_found")
    stages = {c.company_id: c for c in theme_stages(run_store, runs, list(rated.values()), None).companies}
    assert (stages["E"].stopped_at, stages["E"].reason) == ("words", "not_found")
    assert ratings_module._rating(runs[0], [results(run_store, run_id)["B"]]).found_by is None  # a run without ways in its result rows


# --- the settings --------------------------------------------------------------------------------------------------------


def test_a_way_in_both_lists_or_a_way_without_what_it_needs_is_refused(six):  # AC-13, AC-14, AC-52
    refused = lambda **scope: six.call("PUT", f"{at(six.state)}/companies", {**INDEX, **scope}, 422)  # noqa: E731
    refused(can_find=["words"])  # search words are still on "Must match"
    refused(can_find=["code"])  # no industry codes
    refused(can_find=["segments"], must_match=["segments"])
    refused(meaning_top=30)
    assert choose(six, can_find=["segments", "chain"], must_match=[])["scope"]["can_find"] == ["segments", "chain"]
    assert choose(six, search_words=False, can_find=["words", "code"], industry_codes=["27"])["scope"]["can_find"] == ["words", "code"]


def test_the_ways_are_part_of_a_profile_another_theme_can_use(six):  # AC-15
    choose(six, search_words=False, can_find=["words", "code"], industry_codes=["27"])
    six.call("POST", f"{at(six.state)}/save-profile", {"name": "Wide"})
    choose(six)
    used = six.call("POST", f"{at(six.state)}/use-profile", {"name": "Wide"})
    assert (used["scope"]["can_find"], used["scope"]["industry_codes"], used["scope"]["profile"]) == (["words", "code"], ["27"], "Wide")


def test_a_profile_stored_before_has_the_defaults_for_the_ways():  # AC-54
    from arp.domains.rd_lab.theme_builder.store import RunSettings

    old = RunSettings.model_validate({"search_words": False, "passages": 6})
    assert (old.can_find, old.must_match, old.meaning_top, old.small_models) == ([], [], 50, None)


# --- the list --------------------------------------------------------------------------------------------------------------


@pytest.fixture
def robots(six, monkeypatch):
    """The six companies: C has a reported segment that holds the activity's search word, D is a supplier of A, which is rated."""
    with transaction(six.dsn) as session:
        uuid = {c.company_id: ensure_universe_company(session, c.company_id) for c in SIX}
        session.add(CompanyRelation(subject_id=uuid["D"], object_id=uuid["A"], kind="supplier_of", source="test", effective_date=date(2025, 1, 1),
                                    published_at=date(2025, 1, 2)))
    monkeypatch.setattr(hits_module, "segment_names", lambda _session, wanted: {uuid["C"]: ["Electrolyser manufacturing, stacks"]} if uuid["C"] in wanted else {})
    return six


def test_the_list_counts_what_each_way_finds_and_must_match_leaves_out_the_rest(robots):  # AC-8, AC-10, AC-11, AC-17
    listed = choose(robots, search_words=False, must_match=["segments"])
    assert (ids(listed["rows"]), {c["by"] for c in listed["left_out"]}, listed["found"]) == (["C"], {"segments"}, {"code": None, "segments": 1, "chain": None, "pages": 0, "earlier": 0})
    robots.finished_run(robots.state, {"A": ("pure_play", False)})
    assert choose(robots)["found"] == {"code": None, "segments": 1, "chain": 2, "pages": 0, "earlier": 0}  # A and D


def test_a_company_to_check_anyway_comes_back_into_the_list_a_must_match_left_out(robots):  # AC-9
    listed = choose(robots, search_words=False, must_match=["segments"], check_anyway=["E"])
    assert ids(listed["rows"]) == ["C", "E"]


def test_a_company_the_segments_left_out_stops_at_the_filters_and_says_why(robots):  # AC-17
    robots.finished_run(robots.state, {"A": ("pure_play", False)})
    choose(robots, search_words=False, must_match=["segments"])
    robots.call("POST", f"{at(robots.state)}/companies/apply")
    stages = {c["company_id"]: c for c in robots.call("GET", f"{at(robots.state)}/stages")["companies"]}
    assert (stages["B"]["stopped_at"], stages["B"]["reason"], stages["B"]["detail"]) == (
        "filters", "segments", "None of its reported segments has a search word in its name.")


def test_must_match_on_the_chain_keeps_the_rated_and_their_suppliers_and_applying_twice_changes_nothing(robots):  # AC-50
    robots.finished_run(robots.state, {"A": ("pure_play", False)})
    choose(robots, search_words=False, must_match=["chain"])
    for _ in range(2):
        applied = robots.call("POST", f"{at(robots.state)}/companies/apply")
        assert ids(applied["rows"]) == ["A", "D"]


def test_can_find_on_the_codes_filters_nobody_out_and_the_codes_found_are_counted(robots):  # AC-5
    listed = choose(robots, search_words=False, can_find=["code"], industry_codes=["27"], without_code=False)
    assert (ids(listed["rows"]), listed["left_out"], listed["found"]["code"]) == (list("ABCDEF"), [], 2)


def test_the_run_stores_the_ways_and_their_hits_and_a_retry_takes_the_ones_of_the_run_it_repeats(robots, monkeypatch):  # AC-53
    choose(robots, search_words=False, can_find=["code", "segments"], industry_codes=["27"], check_anyway=["E"])
    first = robots.call("POST", f"{at(robots.state)}/run", {"company_ids": ["A", "C"]}, 201)
    assert (first["settings"]["can_find"], first["settings"]["code_must_match"]) == (["code", "segments"], False)
    params = robots.runs.load_manifest(first["run_id"]).params
    activity = robots.taxonomies.get(robots.state["taxonomy_id"], robots.state["version"]).theme.activities[0].activity_id
    assert (params["hits"]["A"]["code"], params["hits"]["C"]["segments"], params["check_anyway"]) == (True, [activity], ["E"])
    choose(robots)  # the scope is back at the defaults
    JobManager(robots.runs).finish_run(first["run_id"])
    again = robots.call("POST", f"{at(robots.state)}/run", {"company_ids": ["A"], "retry": True}, 201)
    assert (again["settings"]["can_find"], robots.runs.load_manifest(again["run_id"]).params["hits"]["C"]["segments"]) == (["code", "segments"], [activity])


def test_the_run_takes_the_must_match_ways_and_the_codes_that_must_match_from_the_saved_scope(robots):
    choose(robots, search_words=False, must_match=["segments"], industry_codes=["27"])
    started = robots.call("POST", f"{at(robots.state)}/run", {"company_ids": ["A"]}, 201)
    assert (started["settings"]["must_match"], started["settings"]["code_must_match"]) == (["segments"], True)
    params = robots.runs.load_manifest(started["run_id"]).params
    assert (params["must_match"], params["code_must_match"], params["can_find"]) == (["segments"], True, [])


def test_the_hits_of_a_run_use_the_ratings_from_before_the_applied_filter(robots):
    robots.finished_run(robots.state, {"A": ("pure_play", False)})
    choose(robots, search_words=False, can_find=["chain"], industry_codes=["35"], without_code=False)
    left = robots.call("POST", f"{at(robots.state)}/companies/apply")
    assert "A" in [c["company_id"] for c in left["left_out"]]  # A is rated, and the filter leaves it out
    started = robots.call("POST", f"{at(robots.state)}/run", {"company_ids": ["D"]}, 201)
    assert robots.runs.load_manifest(started["run_id"]).params["hits"]["D"]["chain"] is True


def test_any_way_that_must_match_makes_the_model_read_every_report_that_passed_the_search_words():
    assert WideSearch(can_find=["segments"], must_match=["chain"]).reads("X", "a1", search_words=False, words_hit=False) is True
    assert WideSearch(can_find=["segments"]).reads("X", "a1", search_words=False, words_hit=False) is False


def test_a_company_found_by_the_codes_that_must_match_says_so():
    wide = WideSearch(code_must_match=True, hits={"B": Hits(code=True)})
    assert wide.found_by("B", "a1", search_words=False, words_hit=False) == ["code"]
    assert WideSearch(hits={"B": Hits(code=True)}).found_by("B", "a1", search_words=False, words_hit=False) == []


# --- the hits --------------------------------------------------------------------------------------------------------------


def test_a_search_word_is_found_in_a_segment_name_as_in_a_report():
    def holds(names, words):
        return names_hold_word(prepared(names), prepared(words))

    assert holds(["Industrial robots"], ["robot"]) and not holds(["Robotics"], ["robot"])
    assert holds(["Water splitting", "Electrolyser stacks"], ["PEM electrolysis", "electrolyser"]) and not holds([], ["robot"])


def test_the_provider_breakdowns_stand_beside_the_own_segments_without_the_regions(monkeypatch):
    from types import SimpleNamespace
    from uuid import uuid4

    company = uuid4()
    own = SimpleNamespace(company_id=company, origin_id="seg_revenue_external", period_end=date(2025, 12, 31), basis="segment:Grid")
    monkeypatch.setattr(hits_module, "segment_facts", lambda *a, **k: [own])
    point = lambda basis, year=2025: SimpleNamespace(period_end=date(year, 12, 31), basis=basis, field_id="prov:strata_x:revenue", value=1.0, unit=None)  # noqa: E731
    monkeypatch.setattr(hits_module, "strata_points", lambda *_: {company: [
        point("geography:Europe"), point("segment:Old name"), point("product:Robots"), point("product:Older product", 2024)]})
    monkeypatch.setattr(hits_module, "revenue_parts", lambda points: points)
    assert hits_module.segment_names(None, {company}) == {company: ["Grid", "Robots"]}



# --- the hits, from the database ------------------------------------------------------------------------------------------

FY24, FY25 = date(2024, 12, 31), date(2025, 12, 31)


def company(session, name: str):
    return ensure_universe_company(session, name)


def segments_of(session, uuid, run_id: str, *names: str, period=FY25, field="seg_revenue_external") -> None:
    """The published external revenue of these segments, read by `run_id`."""
    if session.get(m.Run, run_id) is None:
        session.add(m.Run(run_id=run_id, run_type="extraction", status=m.RunStatus.PENDING))
        session.flush()
    record(session, [ObservationIn(
        company_id=uuid, field_id=field, field_version=1, source_kind=m.SourceKind.EXTRACTION, period_end=period, basis=f"segment:{name}",
        value=10, canonical_value=10.0, value_state=m.ValueState.FOUND, route=m.Route.AUTO_ACCEPT, run_id=run_id) for name in names])


def hits_for(pg, ids: list[str], ratings: dict[str, str], words: dict[str, list[str]], divisions=None, codes=()) -> dict[str, Hits]:
    with transaction(pg) as session:
        registry = {i: company(session, i) for i in ids}
    refs = [CompanyRef(company_id=i, name=i) for i in ids]
    rated = [SimpleNamespace(company_id=i, rating=r) for i, r in ratings.items()]
    return hits_module.index_hits(refs, registry, divisions or {}, rated, list(codes), words)


def relate(pg, subject: str, obj: str, kind: str) -> None:
    with transaction(pg) as session:
        session.add(CompanyRelation(subject_id=company(session, subject), object_id=company(session, obj), kind=kind, source="test",
                                    effective_date=date(2025, 1, 1), published_at=date(2025, 1, 2)))


def test_the_chain_holds_the_rated_and_their_suppliers_and_customers_by_either_kind_of_relation(pg):  # AC-10
    relate(pg, "sup", "low", "supplier_of")  # sup supplies a company rated Low
    relate(pg, "low", "cust", "supplier_of")  # cust is a customer of it
    relate(pg, "ppa", "high", "ppa_supplier_of")
    relate(pg, "unrated_sup", "none", "supplier_of")  # the company it supplies is rated None: no hit
    hits = hits_for(pg, ["sup", "low", "cust", "ppa", "high", "none", "unrated_sup", "far"],
                    {"low": "Low", "high": "High", "none": "None"}, {})
    assert {c for c, h in hits.items() if h.chain} == {"sup", "low", "cust", "ppa", "high"}


def test_a_segment_name_is_a_hit_only_for_the_activity_whose_word_it_holds(pg):  # AC-8
    with transaction(pg) as session:
        segments_of(session, company(session, "c"), "r1", "Industrial robots", "Motors")
    hits = hits_for(pg, ["c", "d"], {}, {"a1": ["robot"], "a2": ["cobot", "motor control"]})
    assert (hits["c"].segments, hits["d"].segments) == (["a1"], [])


def test_the_segments_of_older_years_do_not_count(pg):
    with transaction(pg) as session:
        uuid = company(session, "c")
        segments_of(session, uuid, "r1", "Industrial robots", period=FY24)
        segments_of(session, uuid, "r1", "Motors", period=FY25)
    assert hits_for(pg, ["c"], {}, {"a1": ["robot"]})["c"].segments == []


def test_a_segment_the_newest_run_did_not_find_is_no_hit_as_in_the_ledger(pg):
    with transaction(pg) as session:
        uuid = company(session, "c")
        segments_of(session, uuid, "r1", "Industrial robots", "Motors")
    with transaction(pg) as session:  # a later run of a project copy that read "Automation" and "Motors"
        segments_of(session, uuid, "r2", "Automation", "Motors", field="esg__seg_revenue_external")
        session.execute(update(m.FieldDefinition).where(m.FieldDefinition.field_id == "esg__seg_revenue_external")
                        .values(definition=m.FieldDefinition.definition.concat({"source_field_id": "seg_revenue_external"})))
    hits = hits_for(pg, ["c"], {}, {"robots": ["robot"], "automation": ["automation"]})
    assert hits["c"].segments == ["automation"]


def test_the_names_of_the_segments_are_read_in_a_fixed_number_of_queries(pg):  # AC-55
    from sqlalchemy import event

    def count_for(size: int) -> int:
        with transaction(pg) as session:
            wanted = {company(session, f"co{size}_{i}") for i in range(size)}
            for i, uuid in enumerate(sorted(wanted)):
                segments_of(session, uuid, f"run{size}_{i}", "Industrial robots", "Motors")
                session.add(m.RunResult(run_id=f"run{size}_{i}", result_key=str(uuid), company_id=uuid, result={"fields": []}))
        with transaction(pg) as session:
            seen: list[str] = []
            engine, listener = session.get_bind(), lambda _conn, _cursor, statement, *_: seen.append(statement)  # noqa: E731
            event.listen(engine, "before_cursor_execute", listener)
            try:
                assert len(hits_module.segment_names(session, wanted)) == size
            finally:
                event.remove(engine, "before_cursor_execute", listener)
            return len(seen)

    assert count_for(4) == count_for(30)


def test_only_the_companies_with_a_hit_are_stored_with_the_run(robots):
    robots.finished_run(robots.state, {"A": ("pure_play", False)})
    choose(robots, search_words=False, can_find=["segments", "chain"])
    robots.call("POST", f"{at(robots.state)}/run", {"company_ids": ["A", "B", "C", "D"]}, 201)
    params = robots.runs.list_runs()[0].params
    assert sorted(params["hits"]) == ["A", "C", "D"]  # B has nothing, so it has no entry


def test_the_words_a_schema_adds_count_as_search_words_of_the_list(robots, monkeypatch):
    from types import SimpleNamespace as Schema

    router = api.router
    monkeypatch.setattr(router, "_released_schema", lambda _t: Schema(schema_id="sch_x", version=1, fields=[]))
    monkeypatch.setattr(router, "choice_of_schema", lambda _dsn, _schema_id, _version: None)  # no stored choice of values
    monkeypatch.setattr(router, "funnel_query", lambda _theme, _activity, _schema, _choice: Schema(extra_keywords=["Water splitting"]))
    monkeypatch.setattr(hits_module, "segment_names", lambda _session, wanted: {u: ["Water splitting plants"] for u in wanted})
    assert choose(robots, search_words=False, must_match=["segments"])["found"]["segments"] == 6


def test_the_filters_are_checked_in_order_so_the_industry_code_comes_before_the_segments(robots):
    listed = choose(robots, industry_codes=["27"], search_words=False, must_match=["segments"])
    assert {c["company_id"]: c["by"] for c in listed["left_out"] if c["company_id"] in "CE"} == {"C": "industry_code", "E": "industry_code"}
    assert {c["company_id"]: c["by"] for c in listed["left_out"] if c["company_id"] in "AB"} == {"A": "segments", "B": "segments"}
