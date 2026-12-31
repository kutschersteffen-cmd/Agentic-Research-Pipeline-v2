"""Spec theme-lab-run-settings, slice 1: the analyst sets every filter of a run and saves the settings as a profile or a study.
Real Postgres; the model is a stand-in."""

from __future__ import annotations

import pytest

import arp.research.pipeline as research_pipeline
from arp.api.auth import authorize
from arp.api.main import app
from arp.config import Settings
from arp.db.companies import ensure_universe_company
from arp.db.models import CompanyClassification
from arp.db.runs import RunStore
from arp.db.session import transaction
from arp.ingestion.base import DocumentSource
from arp.ingestion.registry import DocumentSourceRegistry
from arp.job_runtime.job_manager import JobManager
from arp.orchestration.resume import resume_run
from arp.platform.llm.base import LLMUsage
from arp.research.match_graph import match_company_activity
from arp.research.matcher_agents import AdjudicatorOutput
from arp.research.pipeline import CompanyMatchesResult, _match_company, create_theme_run
from arp.research.wide_search import Hits, WideSearch
from arp.schemas.common import CompanyRef, DocType, SourceDocument
from arp.schemas.thematic import ActivityDefinition, AgentOpinion, ExposureEstimate, MatchVerdict, ThemeDefinition
from tests import test_theme_builder_api as api
from tests.taxonomy_schema_helpers import registered_schema
from tests.test_theme_builder_api import ANA, BEN, VIC, at, env  # noqa: F401  (fixture)
from tests.test_theme_builder_api import _store_document as store_document

SIX = [CompanyRef(company_id=c, name=n, country=k, sector=s) for c, n, k, s in (
    ("A", "Alpha", "DE", "Industrials"), ("B", "Beta", "FR", "Industrials"), ("C", "Gamma", "DE", "Utilities"),
    ("D", "Delta", "DE", "Industrials"), ("E", "Epsilon", "US", "Industrials"), ("F", "Zeta", "US", "Industrials"))]
CODES = {"A": "27.11", "B": "27.90", "C": "35.11", "E": "28.11", "F": "28.29"}  # D has none
INDEX = {"source_id": "index:H2"}
NO_WAYS = {"schema_values": False, "can_find": [], "must_match": [], "meaning_top": 50, "small_models": None, "code_must_match": False,  # the ways of a run (theme-lab-wide-search)
           "find_in": ["segments", "pages", "earlier"], "near_words": True,  # and the defaults of theme-lab-known-data
           "models": "normal", "whole_report": False}  # and of theme-lab-three-pages


@pytest.fixture
def six(env, monkeypatch):  # noqa: F811
    """An approved theme, and an index of six companies that all have a filing: A and B in Europe, sector Industrials, code 27; C in Europe,
    Utilities, 35; D in Europe, Industrials, without a code; E and F in North America, Industrials, 28."""
    monkeypatch.setattr(api, "REFS", SIX)
    for ref in SIX:
        store_document(env.dsn, ref.company_id, "Annual report 2025")
    with transaction(env.dsn) as session:
        for company_id, code in CODES.items():
            session.add(CompanyClassification(company_id=ensure_universe_company(session, company_id), scheme="NACE2.1", code=code,
                                              basis="reported", source="test"))
    env.state = env.approved_theme()
    return env


def approve_theme_version(lab, state: dict) -> dict:
    """The next version of the theme, with the boxes of the approved one, approved by a second person."""
    lab.model = api._Model([])
    version = lab.propose(lab.call("POST", f"{at(state)}/versions", {"instruction": "More"}, 201))
    lab.user = ANA
    lab.call("POST", f"{at(version)}/submit")
    lab.user = BEN
    approved = lab.judge(version, "approve")
    lab.user = ANA
    return approved


def choose(lab, **scope) -> dict:
    return lab.call("PUT", f"{at(lab.state)}/companies", {**INDEX, **scope})


def ids(rows: list[dict]) -> list[str]:
    return [r["company_id"] for r in rows]


def rate_all(lab, **exceptions) -> str:
    return lab.finished_run(lab.state, {c.company_id: exceptions.get(c.company_id, ("pure_play", False)) for c in SIX})


def rated_ids(lab) -> list[str]:
    return sorted(ids(lab.call("GET", f"{at(lab.state)}/ratings")))


# --- the list and its filters ------------------------------------------------------------------------------------


def test_the_default_list_has_every_company_and_todays_settings(six):  # AC-1
    listed = choose(six)
    assert (ids(listed["rows"]), listed["left_out"]) == (list("ABCDEF"), [])
    assert {k: listed["scope"][k] for k in ("search_words", "passages", "company_reading", "read_again", "without_code")} == {
        "search_words": True, "passages": 12, "company_reading": True, "read_again": False, "without_code": True}
    assert (listed["activities"], listed["filters_changed"]) == (1, False)


def test_a_filter_on_industry_codes_leaves_companies_out_and_check_anyway_brings_one_back(six):  # AC-2, AC-3, AC-5
    listed = choose(six, industry_codes=["27"])
    assert (ids(listed["rows"]), [(c["company_id"], c["by"]) for c in listed["left_out"]]) == (
        list("ABD"), [("E", "industry_code"), ("C", "industry_code"), ("F", "industry_code")])  # by name
    assert ids(choose(six, industry_codes=["27"], without_code=False)["rows"]) == ["A", "B"]
    assert ids(choose(six, industry_codes=["27"], check_anyway=["E"])["rows"]) == list("ABDE")


def test_the_first_filter_a_company_fails_names_it(six):  # AC-4
    listed = choose(six, regions=["Europe"], sectors=["Industrials"], industry_codes=["27"])
    assert {c["company_id"]: c["by"] for c in listed["left_out"]} == {"C": "sector", "E": "region", "F": "region"}


def test_the_codes_of_the_index_are_counted_before_any_filter(six):  # AC-6
    listed = choose(six, industry_codes=["27"])
    assert [(c["code"], c["count"]) for c in listed["industry_codes"]] == [("27", 2), ("28", 2), ("35", 1)]
    assert listed["industry_codes"][0]["title"] == "Manufacture of electrical equipment" and listed["no_code"] == 1


def test_a_code_that_is_not_two_digits_is_refused(six):  # AC-7
    six.call("PUT", f"{at(six.state)}/companies", {**INDEX, "industry_codes": ["2710"]}, 422)


def test_a_company_with_a_rating_is_read_again_when_asked(six):  # AC-8
    rate_all(six)
    assert {r["company_id"]: r["action"] for r in choose(six)["rows"]} == dict.fromkeys("ABCDEF", "has_result")
    assert {r["company_id"]: r["action"] for r in choose(six, read_again=True)["rows"]} == dict.fromkeys("ABCDEF", "read")


# --- applying the filters ----------------------------------------------------------------------------------------


def test_applied_filters_take_companies_out_of_the_ratings_and_taking_them_off_brings_them_back(six):  # AC-15, AC-16, AC-17, AC-40
    rate_all(six)
    choose(six, industry_codes=["27"], without_code=False)
    assert (len(rated_ids(six)), six.call("GET", f"{at(six.state)}/companies")["filters_changed"]) == (6, True)  # saved, not applied
    applied = six.call("POST", f"{at(six.state)}/companies/apply")
    assert (rated_ids(six), applied["filters_changed"]) == (["A", "B"], False)
    choose(six)
    again = six.call("GET", f"{at(six.state)}/companies")
    assert (rated_ids(six), again["filters_changed"], {r["action"] for r in again["rows"]}) == (["A", "B"], True, {"has_result"})  # AC-40
    six.call("POST", f"{at(six.state)}/companies/apply")
    assert rated_ids(six) == list("ABCDEF") and {r["rating"] for r in six.call("GET", f"{at(six.state)}/ratings")} == {"High"}


def test_applying_waits_for_the_approval_and_opens_approved_ratings_again(six):  # AC-18, AC-19
    rate_all(six)
    six.call("POST", f"{at(six.state)}/ratings-submit")
    choose(six, industry_codes=["27"])
    assert "wait for approval" in six.call("POST", f"{at(six.state)}/companies/apply", status=409)["detail"]
    assert len(rated_ids(six)) == 6
    six.user = BEN
    six.judge(six.state, "ratings-approve")
    six.call("POST", f"{at(six.state)}/companies/apply")
    assert six.call("GET", at(six.state))["ratings"]["state"] == "draft"


def test_a_company_left_out_does_not_hold_up_the_submit_nor_show_as_a_row(six):  # AC-20, AC-42
    rate_all(six, E=("pure_play", True))
    choose(six, industry_codes=["27", "35"])
    six.call("POST", f"{at(six.state)}/companies/apply")
    view = six.call("GET", f"{at(six.state)}/run")
    assert "E" not in ids(view["rows"]) and [(r["company_id"], r["left_out_by"], r["status"]) for r in view["earlier"]] == [("E", "industry_code", "done")]
    six.call("POST", f"{at(six.state)}/ratings-submit")


def test_another_index_keeps_the_ratings_of_the_first_and_one_a_filter_left_out_stays_out(six, monkeypatch):  # AC-21, AC-41
    rate_all(six)
    choose(six, industry_codes=["27"], without_code=False)
    six.call("POST", f"{at(six.state)}/companies/apply")
    monkeypatch.setattr(api.router, "source_companies", lambda *_: [SIX[0], CompanyRef(company_id="G", name="Eta")])
    choose(six)  # the filters are off for the new index
    six.call("POST", f"{at(six.state)}/run", {"company_ids": ["G"]}, 201)
    assert rated_ids(six) == ["A", "B"]  # C to F stay out, A and B stay in


def test_a_run_keeps_the_list_the_filters_give_and_asks_for_the_next_one_to_read_the_rated_again(six):  # AC-44
    rate_all(six)
    choose(six, industry_codes=["27"], without_code=False, read_again=True)
    six.call("POST", f"{at(six.state)}/run", {"company_ids": ["A"]}, 201)
    assert rated_ids(six) == ["A", "B"]
    assert six.call("GET", f"{at(six.state)}/companies")["scope"]["read_again"] is False


def test_the_export_has_only_the_companies_that_pass_the_filters(six):  # AC-48
    rate_all(six)
    choose(six, industry_codes=["27"], without_code=False)
    six.call("POST", f"{at(six.state)}/companies/apply")
    six.call("POST", f"{at(six.state)}/ratings-submit")
    six.user = BEN
    six.judge(six.state, "ratings-approve")
    exported = six.call("POST", f"{at(six.state)}/export", {"audience": "internal"})
    assert exported["rows"] and sorted(r["company_id"] for r in exported["rows"]) == ["A", "B"]


# --- the settings of a run ---------------------------------------------------------------------------------------


def test_a_run_takes_the_settings_of_the_theme_and_a_retry_the_ones_of_the_newest_run(six):  # AC-13, AC-14, AC-43
    assert six.call("POST", f"{at(six.state)}/run", {"company_ids": ["A"], "retry": True}, 409)["detail"] == "There is no run to repeat."
    choose(six, passages=24, search_words=False, reported_revenue=True, company_reading=False)
    first = six.call("POST", f"{at(six.state)}/run", {"company_ids": ["A"]}, 201)
    assert first["settings"] == {"search_words": False, "passages": 24, "reported_revenue": True, "company_reading": False, "link_types": True, **NO_WAYS}
    JobManager(six.runs).finish_run(first["run_id"])
    choose(six)
    again = six.call("POST", f"{at(six.state)}/run", {"company_ids": ["A"], "retry": True}, 201)
    assert again["settings"] == first["settings"]


def test_a_run_with_the_defaults_reads_the_default_number_of_passages(six):
    choose(six)
    started = six.call("POST", f"{at(six.state)}/run", {"company_ids": ["A"]}, 201)
    assert started["settings"] == {"search_words": True, "passages": 12, "reported_revenue": False, "company_reading": True, "link_types": True, **NO_WAYS}


# --- profiles and studies ----------------------------------------------------------------------------------------


def test_profiles_are_saved_used_in_another_theme_and_never_overwritten_by_chance(six):  # AC-22, AC-23, AC-24, AC-46, AC-47, AC-52
    choose(six, industry_codes=["27"], passages=24)
    names = [p["name"] for p in six.call("GET", "/profiles")]
    assert names == ["Standard", "Model reads all"]
    assert six.call("POST", f"{at(six.state)}/save-profile", {"name": "Narrow"})["settings"]["passages"] == 24
    assert six.call("GET", f"{at(six.state)}/companies")["scope"]["profile"] == "Narrow"
    assert six.call("POST", f"{at(six.state)}/save-profile", {"name": "Narrow"}, 409)["detail"] == 'A profile named "Narrow" exists.'
    six.call("POST", f"{at(six.state)}/save-profile", {"name": "Narrow", "replace": True})
    assert six.call("POST", f"{at(six.state)}/save-profile", {"name": "Standard", "replace": True}, 409)["detail"] == '"Standard" is built in. Choose another name.'
    six.call("POST", f"{at(six.state)}/save-profile", {"name": "a/b"}, 422)
    assert six.call("POST", f"{at(six.state)}/use-profile", {"name": "Nope"}, 404)["detail"] == "Profile not found"

    other = six.approved_theme()
    used = six.call("POST", f"{at(other)}/use-profile", {"name": "Narrow"})
    assert (used["scope"]["industry_codes"], used["scope"]["passages"], used["scope"]["profile"], used["scope"]["source_id"]) == (["27"], 24, "Narrow", None)


def test_a_study_opens_the_newest_approved_version_of_its_theme(six):  # AC-25, AC-45, AC-46, AC-55
    six.call("POST", f"{at(six.state)}/save-study", {"name": "Q1"}, 409)  # no index yet
    choose(six, industry_codes=["28"], check_anyway=["C"])
    saved = six.call("POST", f"{at(six.state)}/save-study", {"name": "Q1"})
    assert (saved["version"], saved["theme_name"], saved["check_anyway"]) == (1, "Electrolyser makers", ["C"])
    assert six.call("POST", "/use-study", {"name": "Nope"}, 404)["detail"] == "Study not found"
    version2 = approve_theme_version(six, six.state)
    opened = six.call("POST", "/use-study", {"name": "Q1"})
    assert opened == {"taxonomy_id": six.state["taxonomy_id"], "version": version2["version"]}
    scope = six.call("GET", f"{at(version2)}/companies")["scope"]
    assert (scope["source_id"], scope["industry_codes"], scope["check_anyway"], scope["study"]) == ("index:H2", ["28"], ["C"], "Q1")


def test_the_studies_are_listed_with_the_same_few_queries_however_many_there_are(six):  # AC-25
    from sqlalchemy import event
    from sqlalchemy.engine import Engine

    choose(six)
    for n in range(4):
        six.call("POST", f"{at(six.state)}/save-study", {"name": f"Q{n}"})
    statements = []
    count = lambda _conn, _cursor, statement, *_args: statements.append(statement)  # noqa: E731
    event.listen(Engine, "before_cursor_execute", count)
    try:
        studies = six.call("GET", "/studies")
    finally:
        event.remove(Engine, "before_cursor_execute", count)
    assert [s["name"] for s in studies] == ["Q0", "Q1", "Q2", "Q3"] and {s["version"] for s in studies} == {1}
    assert len(statements) <= 3, statements


def test_a_company_rated_under_two_ids_is_left_out_and_taken_back_under_both(env, monkeypatch):  # noqa: F811  # AC-9, AC-50
    from uuid import uuid4

    from arp.domains.rd_lab.theme_builder import companies as lab
    from arp.domains.rd_lab.theme_builder.ratings import CompanyRating

    one = uuid4()
    monkeypatch.setattr(lab, "registry_ids", lambda session, ids: {i: one for i in ids if i in ("E", "DE000E")})
    rating = lambda cid: CompanyRating(company_id=cid, name="Epsilon", run_id="r", rated_at="t", activity_id="a", activity="x",  # noqa: E731
                                       rating="High", confidence=1.0, rationale="")
    rated = lab.Rated([rating("E"), rating("DE000E")], ["E"])
    listed = lab.ThemeCompanies.model_construct(rows=[], left_out=[lab.LeftOut(company_id="DE000E", name="Epsilon", by="industry_code")])
    assert {c.company_id: c.left_out_by for c in lab.applied_entries(listed, rated)} == {"E": "industry_code", "DE000E": "industry_code"}
    passing = lab.ThemeCompanies.model_construct(rows=[lab.CompanyRow.model_construct(company_id="DE000E", name="Epsilon", action="has_result", filing="Report")], left_out=[])
    assert {c.company_id: c.left_out_by for c in lab.applied_entries(passing, rated)} == {"E": None, "DE000E": None}  # the filter is taken off again


def test_only_an_analyst_starts_applies_or_saves(six):  # AC-26
    app.dependency_overrides.pop(authorize, None)  # the real router-level check, as in test_auth.py
    six.user = api.Principal(user_id="vi", name="Vi", role="viewer")
    for path, body in (("run", {"company_ids": ["A"]}), ("save-profile", {"name": "X"}), ("save-study", {"name": "X"}), ("companies/apply", None)):
        six.call("POST", f"{at(six.state)}/{path}", body, 403)
    six.user = VIC


# --- the model ---------------------------------------------------------------------------------------------------

WORDS = ["electrolyser"]
ENGLISH = "The board met four times during the year to review the governance of the group and the audit of the accounts. "


def _report(text: str) -> SourceDocument:
    return SourceDocument(company_id="c1", doc_type=DocType.ANNUAL_REPORT_10K, title="10-K", full_text=f"{ENGLISH * 3}{text}")


def _activity() -> ActivityDefinition:
    return ActivityDefinition(name="Hydrogen machines", in_scope_description="Makes hydrogen machines.", out_of_scope_description="", seed_keywords=WORDS)


def _settings(**update) -> Settings:
    return Settings(anthropic_api_key="unused", hybrid_retrieval_enabled=False, retrieval_backend="bm25", rerank_enabled=False, **update)


async def _match(llm, doc, *, search_words: bool):
    opinion = AgentOpinion(stance="s", rationale="r", citations=[], exposure_estimate=ExposureEstimate.MINOR)
    match, _ = await match_company_activity(
        CompanyRef(company_id="c1", name="Acme"), _activity(), documents=[doc], documents_by_id={doc.doc_id: doc}, llm=llm(
            {"AgentOpinion": [opinion, opinion], "AdjudicatorOutput": [AdjudicatorOutput(
                verdict=MatchVerdict.INCLUDE, exposure_estimate=ExposureEstimate.MINOR, confidence=0.9, adjudicator_rationale="ok", citations=[])]}),
        settings=_settings(), search_words=search_words)
    return match


async def test_a_report_without_a_search_word_is_read_only_when_the_model_may_read_all(pg, fake_llm):  # AC-9, AC-10
    doc = _report("We make hydrogen machines for plants.")
    assert (await _match(fake_llm, doc, search_words=True)).evidence_status == "no_search_word"
    assert (await _match(fake_llm, doc, search_words=False)).evidence_status == "selected"


async def test_a_report_that_shares_no_word_with_the_activity_stays_unmatched_even_when_the_model_may_read_all(pg, fake_llm):
    match = await _match(fake_llm, _report("We sell shoes."), search_words=False)
    assert match.evidence_status == "no_matching_chunks"


class _Source(DocumentSource):
    name = "fixed"

    def __init__(self, docs):
        self._docs = docs

    async def fetch(self, company, doc_types=None):
        return self._docs


async def test_the_passages_of_the_run_replace_the_setting_but_not_the_ones_of_the_company_reading(pg, fake_llm, monkeypatch):  # AC-11
    from arp.research import pipeline

    seen = []

    async def match(*_args, settings, **_kwargs):
        seen.append(settings.evidence_max_chunks)
        return None, []

    monkeypatch.setattr(pipeline, "match_company_activity", match)
    theme = ThemeDefinition(name="T", description="", activities=[_activity()])
    registry = DocumentSourceRegistry([_Source([_report("hydrogen")])])
    company = CompanyRef(company_id="c1", name="Acme")
    await _match_company(company, theme, registry=registry, llm=fake_llm({}), settings=_settings(), passages=6)
    await _match_company(company, theme, registry=registry, llm=fake_llm({}), settings=_settings())
    assert seen == [6, 12]


class _Assessor:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def __call__(self, company, theme, *, registry, llm, verifier_llm=None, settings, **kwargs):
        self.calls.append({k: kwargs[k] for k in ("search_words", "passages", "wide")})
        return CompanyMatchesResult([], LLMUsage(), 0.0, isic_code="X", isic_from_model=True)


async def test_a_resumed_run_goes_on_with_the_settings_it_started_with(pg, tmp_path, monkeypatch):  # AC-12
    assessor = _Assessor()
    monkeypatch.setattr(research_pipeline, "_match_company", assessor)
    settings = Settings(anthropic_api_key="unused", gemini_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache",
                        theme_revenue_share_enabled=True)  # the default now is the opposite of what the run asked for
    store, theme = RunStore(pg, settings.runs_dir), ThemeDefinition(name="T", description="")
    company = CompanyRef(company_id="c1", name="Co 1")
    ways = WideSearch(can_find=["code"], hits={"c1": Hits(code=True)})  # theme-lab-wide-search: a continued run keeps them too
    run_id = create_theme_run(theme, [company], settings, store, search_words=False, passages=24, theme_revenue_share=False,
                              extraction_schema=registered_schema(*theme.activities), wide=ways)
    params = store.load_manifest(run_id).params
    assert (params["search_words"], params["passages"], params["theme_revenue_share"]) == (False, 24, False)
    JobManager(store).request_cancel(run_id)  # stopped before the company was read

    llm = object()
    await resume_run(run_id, llm=llm, verifier_llm=llm, registry=DocumentSourceRegistry([]), settings=settings, run_store=store)
    assert assessor.calls == [{"search_words": False, "passages": 24, "wide": ways}]
