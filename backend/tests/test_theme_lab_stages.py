"""Spec theme-lab-stages, slice 1: `GET …/stages` says for every company of a theme's runs where it stopped and why, or its outcome.
Real Postgres; the runs are written by the seed script, the model is a stand-in."""

from __future__ import annotations

import importlib.util
from collections import Counter
from pathlib import Path
from uuid import uuid4

import pytest

from arp.config import Settings
from arp.db.runs import RunStore
from arp.domains.rd_lab.theme_builder import stages as lab
from arp.domains.rd_lab.theme_builder.applied import AppliedCompany, AppliedList
from arp.domains.rd_lab.theme_builder.ratings import CompanyRating
from arp.domains.rd_lab.theme_builder.store import CompanyScope
from arp.ingestion.base import DocumentSource
from arp.ingestion.registry import DocumentSourceRegistry
from arp.research.pipeline import create_theme_run, execute_theme_run
from arp.schemas.common import CompanyRef, DocType, SourceDocument
from arp.schemas.thematic import ThemeDefinition
from tests.taxonomy_schema_helpers import registered_schema
from tests.test_theme_builder_api import BEN, at, env  # noqa: F401  (fixture)
from tests.test_theme_lab_run_settings import choose, rate_all, six  # noqa: F401  (the fixture)

_SPEC = importlib.util.spec_from_file_location("e2e_theme_lab_seed", Path(__file__).parents[1] / "scripts" / "e2e_theme_lab_seed.py")
seed = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(seed)


def match(company: str, estimate: str = "none", **more) -> dict:
    return {"company_id": company, "name": company.upper(), "exposure_estimate": estimate, "confidence": 0.8, **more}


def mixed(lab_env, *, applied_extra=(), older: dict | None = None) -> str:
    """The mixed run of the spec: 20 companies in `applied`; 6 without a report, 2 with only `no_documents` matches, 1 failed, 5 without a search word,
    2 read and excluded, 1 flagged and undecided (estimate minor), 1 pure play, 2 minor."""
    matches = [
        match("nodoc1", evidence_status="no_documents"), match("nodoc2", evidence_status="no_documents"),
        *(match(f"words{i}", evidence_status="no_search_word") for i in range(5)),
        *(match(f"excl{i}", evidence_status="selected") for i in range(2)),
        match("flag", "minor", flagged_for_review=True, evidence_status="selected"),
        match("pure", "pure_play", evidence_status="selected"),
        *(match(f"minor{i}", "minor", evidence_status="selected") for i in range(2)),
    ]
    applied = [{"company_id": m["company_id"], "has_report": True} for m in matches] + [{"company_id": "boom", "has_report": True}]
    applied += [{"company_id": f"nofile{i}", "has_report": False} for i in range(6)]
    applied += [{"company_id": c, "left_out_by": "sector"} for c in applied_extra]
    return seed.seed_theme_run(lab_env.runs, lab_env.state["taxonomy_id"], matches, applied={"companies": applied}, failed=[{"company_id": "boom", "error": "The PDF is damaged"}],
                               older_reports=older or {})["run_id"]


def stages(lab_env) -> dict:
    return lab_env.call("GET", f"{at(lab_env.state)}/stages")


def entries(lab_env) -> dict[str, dict]:
    return {c["company_id"]: c for c in stages(lab_env)["companies"]}


def test_a_version_without_a_run_has_no_stages(env):  # AC-3  # noqa: F811
    env.state = env.approved_theme()
    assert stages(env) is None


def test_the_mixed_run_stops_at_the_stages_the_spec_names(env):  # AC-6, AC-7, AC-10, AC-12, AC-22  # noqa: F811
    env.state = env.approved_theme()
    mixed(env)
    answer = stages(env)
    assert answer["list_stored"] is True and len(answer["companies"]) == 20
    assert Counter(c["stopped_at"] for c in answer["companies"]) == {"report": 9, "words": 5, "theme": 2, None: 4}
    assert all((c["stopped_at"] is None) != (c["outcome"] is None) for c in answer["companies"])
    assert [c["name"] for c in answer["companies"]] == sorted((c["name"] for c in answer["companies"]), key=str.casefold)
    by = entries(env)
    assert (by["boom"]["reason"], by["boom"]["detail"]) == ("failed", "The PDF is damaged")
    assert (by["flag"]["outcome"], by["flag"]["stopped_at"]) == ("needs_person", None)
    assert (by["pure"]["outcome"], by["minor0"]["outcome"]) == ("High", "Low")
    assert by["words0"]["reason"] == "no_search_word" and by["excl0"]["reason"] == "not_in_theme" and by["nofile0"]["reason"] == "no_report"
    rated = env.call("GET", f"{at(env.state)}/ratings")
    assert (len(rated), Counter(r["rating"] for r in rated), sum(r["not_read"] == "no_search_word" for r in rated)) == (11, {"None": 7, "Low": 3, "High": 1}, 5)


def test_a_company_with_only_old_filings_names_the_newest_one(env):  # AC-8, AC-9  # noqa: F811
    env.state = env.approved_theme()
    mixed(env, older={"nodoc1": "Old Corp 10-K (2015-12-31)"})
    by = entries(env)
    assert (by["nodoc1"]["reason"], by["nodoc1"]["detail"]) == ("no_usable_report", "The newest report is too old: Old Corp 10-K (2015-12-31).")
    assert by["nodoc2"]["detail"] == "The run found no report it could use."


def test_a_company_the_list_names_and_no_run_knows_is_not_read_yet_or_has_no_report(env):  # AC-11, AC-45  # noqa: F811
    env.state = env.approved_theme()
    mixed(env, applied_extra=[f"cut{i}" for i in range(5)])
    seed.AppliedStore(env.dsn).put(env.state["taxonomy_id"], 1, CompanyScope(), [
        *(AppliedCompany(company_id=f"cut{i}", name=f"cut{i}", has_report=None, left_out_by="sector") for i in range(5)),
        AppliedCompany(company_id="later", name="Later", has_report=True, left_out_by=None)])
    by = entries(env)
    assert (by["later"]["reason"], by["later"]["detail"]) == ("not_read_yet", "The run did not get to this company.")
    assert {by[f"cut{i}"]["reason"] for i in range(5)} == {"sector"} and by["cut0"]["stopped_at"] == "filters"


def test_without_an_applied_list_the_list_is_not_stored(env):  # AC-20  # noqa: F811
    env.state = env.approved_theme()
    seed.seed_theme_run(env.runs, env.state["taxonomy_id"], [match("a", "minor")])
    answer = stages(env)
    assert (answer["list_stored"], answer["scope"]) == (False, None)


def test_a_person_decides_and_corrects(env):  # AC-13, AC-14, AC-15  # noqa: F811
    env.state = env.approved_theme()
    mixed(env)
    env.call("POST", f"{at(env.state)}/companies/flag/assignment", {"decision": "left_out"})
    assert (entries(env)["flag"]["stopped_at"], entries(env)["flag"]["reason"]) == ("theme", "left_out")
    env.call("POST", f"{at(env.state)}/ratings/minor0/correction", {"rating": "None", "reason": "Sold the business"})
    assert (entries(env)["minor0"]["reason"], entries(env)["minor0"]["detail"]) == ("left_out", "Sold the business")
    env.call("POST", f"{at(env.state)}/ratings/words0/correction", {"rating": "Medium", "reason": "Reads fine"})
    assert (entries(env)["words0"]["outcome"], entries(env)["words0"]["stopped_at"]) == ("Medium", None)


def test_the_stages_of_a_submitted_list_do_not_change(env):  # AC-21, AC-55  # noqa: F811
    env.state = env.approved_theme()
    mixed(env)
    env.call("POST", f"{at(env.state)}/ratings/flag/correction", {"rating": "Low", "reason": "Decided"})
    env.call("POST", f"{at(env.state)}/companies/flag/assignment", {"decision": "belongs"})
    before = stages(env)
    env.call("POST", f"{at(env.state)}/ratings-submit")
    env.user = BEN
    env.judge(env.state, "ratings-approve")
    assert stages(env) == before


def test_the_newest_run_that_rated_a_company_counts(env):  # AC-17, AC-18  # noqa: F811
    env.state = env.approved_theme()
    tax = env.state["taxonomy_id"]
    seed.seed_theme_run(env.runs, tax, [match("a", "pure_play")], failed=[{"company_id": "b", "error": "x"}], created_at="2026-01-01T00:00:00Z")
    seed.seed_theme_run(env.runs, tax, [match("b", "pure_play")], failed=[{"company_id": "a", "error": "y"}], created_at="2026-02-01T00:00:00Z")
    assert {i: (c["outcome"], c["reason"]) for i, c in entries(env).items()} == {"a": ("High", None), "b": ("High", None)}


def test_filters_take_a_rated_company_out_and_bring_it_back(six):  # AC-2, AC-46, AC-47  # noqa: F811
    rate_all(six)
    choose(six, industry_codes=["27"], without_code=False)
    six.call("POST", f"{at(six.state)}/companies/apply")
    by = entries(six)
    assert (by["E"]["stopped_at"], by["E"]["reason"], by["E"]["outcome"]) == ("filters", "industry_code", None)
    assert by["E"]["detail"] == "Its industry code is not among the ones you chose." and by["A"]["outcome"] == "High"
    choose(six)
    six.call("POST", f"{at(six.state)}/companies/apply")
    assert (entries(six)["E"]["outcome"], entries(six)["E"]["stopped_at"]) == ("High", None)


def test_a_region_filter_names_the_companies_no_run_read(six):  # AC-2  # noqa: F811
    six.finished_run(six.state, {c: ("pure_play", False) for c in "ABCD"})
    choose(six, regions=["Europe"])
    six.call("POST", f"{at(six.state)}/companies/apply")
    by = entries(six)
    assert len(by) == 6 and (by["E"]["stopped_at"], by["E"]["reason"]) == ("filters", "region") and by["A"]["outcome"] == "High"


def test_a_company_no_model_read_that_waits_for_a_person_says_why(env):  # AC-87  # noqa: F811
    env.state = env.approved_theme()
    seed.seed_theme_run(
        env.runs, env.state["taxonomy_id"],
        [match("held", "minor", flagged_for_review=True, evidence_status="no_matching_chunks"), match("read", "pure_play", evidence_status="selected")],
        applied={"companies": [{"company_id": c, "has_report": True} for c in ("held", "read")]})
    by = entries(env)
    assert (by["held"]["outcome"], by["held"]["not_read"]) == ("needs_person", "no_matching_chunks")
    assert (by["read"]["outcome"], by["read"]["not_read"]) == ("High", None)


def test_the_list_of_themes_says_how_many_companies_the_newest_run_started_with(six):  # AC-33, AC-85, AC-86  # noqa: F811
    def run_companies() -> int | None:
        return six.call("GET", "/themes")[0]["run_companies"]

    assert run_companies() is None
    six.finished_run(six.state, {c: ("pure_play", False) for c in "ABCD"})
    assert run_companies() == 4


# --- the rules on their own ----------------------------------------------------------------------------------------


def _rating(company_id: str, **more) -> CompanyRating:
    return CompanyRating(**{"company_id": company_id, "name": "Epsilon", "run_id": "r", "rated_at": "t", "activity_id": "a", "activity": "x", "rating": "High", "confidence": 1.0, "rationale": "Because.", **more})


def _same_company(monkeypatch, *ids: str) -> None:
    one = uuid4()
    monkeypatch.setattr(lab, "registry_ids", lambda session, wanted: {i: one for i in wanted if i in ids})


def _applied(*companies: AppliedCompany) -> AppliedList:
    return AppliedList(applied_at="t", scope=CompanyScope(), companies=list(companies))


@pytest.fixture
def store(pg, tmp_path):
    return RunStore(pg, tmp_path / "runs")


def _run(store: RunStore, *, results=(), failed=()):
    seeded = seed.seed_theme_run(store, "tax", list(results), failed=[{"company_id": f, "error": "x"} for f in failed])
    return store.load_manifest(seeded["run_id"])


def test_a_rating_without_a_model_reading_keeps_why_on_the_entry(store):  # AC-87
    answer = lab.theme_stages(store, [_run(store)], [_rating("H", rating="None", decision="belongs", not_read="known_only"), _rating("R")], None)
    assert {c.company_id: (c.outcome, c.not_read) for c in answer.companies} == {"H": ("needs_person", "known_only"), "R": ("High", None)}


def test_one_company_under_two_ids_is_one_entry_with_the_id_of_its_rating(store, monkeypatch):  # AC-19, AC-52
    _same_company(monkeypatch, "R", "I")
    run = _run(store, failed=["I"])
    answer = lab.theme_stages(store, [run], [_rating("R")], _applied(AppliedCompany(company_id="I", name="Epsilon", has_report=True, left_out_by=None)))
    assert [(c.company_id, c.outcome) for c in answer.companies] == [("R", "High")]


def test_a_company_the_filters_left_out_takes_the_id_of_the_run_that_knows_it(store, monkeypatch):  # AC-51
    _same_company(monkeypatch, "X", "Y")
    run = _run(store, failed=["X"])
    answer = lab.theme_stages(store, [run], [], _applied(AppliedCompany(company_id="Y", name="Epsilon", has_report=None, left_out_by="sector")))
    assert [(c.company_id, c.stopped_at, c.reason) for c in answer.companies] == [("X", "filters", "sector")]


def test_a_company_the_run_was_created_over_and_never_reached_is_not_read_yet(store):  # rule 10
    run = _run(store, results=[match("x", evidence_status="selected")])
    store.save_companies(run.run_id, [*store.load_companies(run.run_id), CompanyRef(company_id="late", name="Late AG")])
    answer = lab.theme_stages(store, [run], [], _applied(AppliedCompany(company_id="late", name="Late AG", has_report=True, left_out_by=None)))
    assert [(c.company_id, c.stopped_at, c.reason, c.detail) for c in answer.companies if c.company_id == "late"] == [("late", "report", "not_read_yet", "The run did not get to this company.")]


def test_the_rating_of_a_read_company_that_nobody_judged_or_found_nothing_in(store):  # AC-16, rule 5
    rated = [_rating("a", rating="None", verdict="uncertain"), _rating("b", rating="None", not_read="no_matching_chunks"), _rating("c", rating="None", not_read="no_search_word")]
    answer = lab.theme_stages(store, [_run(store)], rated, None)
    assert {c.company_id: (c.stopped_at, c.reason) for c in answer.companies} == {"a": ("theme", "not_judged"), "b": ("words", "no_matching_chunks"), "c": ("words", "no_search_word")}


def test_the_name_comes_from_the_newest_run_that_knows_the_company_and_not_from_the_list(store, monkeypatch):
    _same_company(monkeypatch, "X", "Y")  # the run knows it as X, the list as Y
    run = seed.seed_theme_run(store, "tax", [], failed=[{"company_id": "X", "name": "Run name", "error": "x"}])
    answer = lab.theme_stages(store, [store.load_manifest(run["run_id"])], [], _applied(AppliedCompany(company_id="Y", name="List name", has_report=True, left_out_by=None)))
    assert [(c.company_id, c.name) for c in answer.companies] == [("X", "Run name")]


def test_two_ratings_of_one_company_show_the_better_one(store, monkeypatch):
    _same_company(monkeypatch, "X", "Y")
    answer = lab.theme_stages(store, [_run(store)], [_rating("X", rating="None"), _rating("Y", rating="High")], None)
    assert [(c.company_id, c.outcome) for c in answer.companies] == [("Y", "High")]


def test_a_failure_of_one_id_comes_before_the_old_report_of_the_other(store, monkeypatch):
    _same_company(monkeypatch, "X", "Y")
    run = _run(store, results=[match("X", evidence_status="no_documents")], failed=["Y"])
    answer = lab.theme_stages(store, [run], [], None)
    assert [(c.stopped_at, c.reason) for c in answer.companies] == [("report", "failed")]


def test_every_run_is_read_once_however_many_companies_there_are(store, monkeypatch):
    reads: list[str] = []
    real = lab._read
    monkeypatch.setattr(lab, "_read", lambda s, run: (reads.append(run.run_id), real(s, run))[1])
    for size in (5, 60):
        reads.clear()
        run = _run(store, results=[match(f"c{i}", evidence_status="no_documents") for i in range(size)])
        answer = lab.theme_stages(store, [run], [], _applied(*(AppliedCompany(company_id=f"g{i}", name=f"G{i}", has_report=True, left_out_by=None) for i in range(size))))
        assert (len(reads), len(answer.companies)) == (1, 2 * size)


# --- an old filing is named ----------------------------------------------------------------------------------------


class _Source(DocumentSource):
    name = "stub"

    def __init__(self, documents: list[SourceDocument]) -> None:
        self.documents = documents

    async def fetch(self, company, doc_types=None):
        return self.documents


async def _results(store, tmp_path, documents: list[SourceDocument]) -> list[dict]:
    settings = Settings(anthropic_api_key="unused", gemini_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache")
    theme, company = ThemeDefinition(name="T", description=""), CompanyRef(company_id="c1", name="Old Corp")
    run_id = create_theme_run(theme, [company], settings, store, extraction_schema=registered_schema(*theme.activities))
    await execute_theme_run(run_id, theme, [company], llm=object(), verifier_llm=object(), registry=DocumentSourceRegistry([_Source(documents)]), settings=settings, run_store=store)
    return store.read_results(run_id)


async def test_an_old_filing_that_left_no_document_is_named(pg, tmp_path):  # AC-4
    from datetime import date, timedelta
    old = (date.today() - timedelta(days=600)).isoformat()
    doc = SourceDocument(company_id="c1", doc_type=DocType.ANNUAL_REPORT_10K, title="Old Corp 10-K (2025-05-08)", full_text="x", published_at=old,
                         source_url="https://www.sec.gov/Archives/edgar/data/1/x.htm")
    rows = await _results(RunStore(pg, tmp_path / "runs"), tmp_path, [doc])
    assert rows[0]["older_report"] == "Old Corp 10-K (2025-05-08)"


async def test_a_company_without_any_document_has_no_older_report(pg, tmp_path):  # AC-5
    rows = await _results(RunStore(pg, tmp_path / "runs"), tmp_path, [])
    assert "older_report" not in rows[0]
