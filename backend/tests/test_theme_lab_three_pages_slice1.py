"""Spec theme-lab-three-pages, slice 1: the run's models, the whole report, companies without a report, the cost limit, the plan of a run, the list
of runs and what ARP has of each company. Real Postgres; the model is a stand-in."""

# ruff: noqa: F811  (the fixtures `standins` and `six` are imported and used as arguments)
from __future__ import annotations

import asyncio
from datetime import date

import pytest
from sqlalchemy import event, text

import arp.research.pipeline as research_pipeline
from arp.config import Settings, get_settings
from arp.db import models as m
from arp.db.companies import ensure_universe_company
from arp.db.runs import RunStore
from arp.db.session import get_engine, transaction
from arp.extraction.steps import MODES
from arp.job_runtime.job_manager import COST_STOP, JobManager
from arp.job_runtime.jobs import cancel_queued
from arp.llm.factory import build_llm_client
from arp.orchestration.resume import restart_run, resume_run
from arp.platform.llm.base import LLMUsage
from arp.research import match_graph
from arp.research.company_links import MAX_PASSAGES
from arp.research.pipeline import CompanyMatchesResult, create_theme_run, execute_theme_run
from arp.research.wide_search import WideSearch
from arp.schemas.common import CompanyRef, DocType, JobStatus, SourceDocument
from arp.schemas.thematic import ActivityDefinition, FunnelRecord, ThemeDefinition
from tests.taxonomy_schema_helpers import registered_schema
from tests.test_company_reading import calls, standins  # noqa: F401  (fixture)
from tests.test_theme_builder_api import ANA, at, env  # noqa: F401  (the fixture)
from tests.test_theme_builder_api import _store_document as store_document
from tests.test_theme_lab_run_settings import SIX, choose, rate_all, six  # noqa: F401  (the fixture)

pytestmark = pytest.mark.usefixtures("pg")


def start(lab, ids: list[str], **body) -> dict:
    return lab.call("POST", f"{at(lab.state)}/run", {"company_ids": ids, **body}, 201)


def manifest(lab, run_id: str):
    return lab.runs.load_manifest(run_id)


def end(lab, run_id: str) -> None:
    """The run's start job is done and the run is over: the next one may start."""
    cancel_queued(lab.dsn, run_id)
    JobManager(lab.runs).finish_run(run_id)


def plan(lab) -> dict:
    return lab.call("GET", f"{at(lab.state)}/run-plan")


# --- the search, the models, the companies without a report ----------------------------------------------------------------------


def test_the_search_is_every_narrow_or_wide_by_what_the_scope_requires(six):  # AC-3, AC-4, AC-5, AC-6
    assert choose(six)["search"] == "narrow"  # search words are on: a company needs one
    assert choose(six, search_words=False)["search"] == "every"
    assert choose(six, search_words=False, can_find=["segments"])["search"] == "wide"
    assert choose(six, search_words=False, can_find=["segments"], must_match=["chain"])["search"] == "narrow"
    assert choose(six, search_words=False, industry_codes=["27"])["search"] == "narrow"
    assert choose(six, search_words=False, industry_codes=["27"], can_find=["code"])["search"] == "wide"


def test_the_list_names_the_models_of_each_mode_and_whether_the_small_models_are_tuned(six):
    listed = choose(six)
    assert {name: (v["reads"], v["checks"]) for name, v in listed["models"].items()} == {
        "cheap": (MODES["cheap"].llm_model, MODES["cheap"].llm_verifier_model),
        "normal": (get_settings().llm_model, get_settings().llm_verifier_model),
        "max": (MODES["max"].llm_model, MODES["max"].llm_verifier_model)}
    assert listed["small_models_tuned"] is False


def test_a_company_without_a_report_is_left_out_by_the_last_filter_unless_it_has_a_rating(env, monkeypatch):  # AC-7, AC-8
    from tests import test_theme_builder_api as api

    refs = SIX[:3]
    monkeypatch.setattr(api, "REFS", refs)
    for ref in refs[:2]:
        store_document(env.dsn, ref.company_id, "Annual report 2025")  # C has none
    env.state = env.approved_theme()
    index = {"source_id": "index:H2"}
    assert [r["company_id"] for r in env.call("PUT", f"{at(env.state)}/companies", index)["rows"]] == ["A", "B", "C"]
    listed = env.call("PUT", f"{at(env.state)}/companies", {**index, "without_report": "leave_out"})
    assert ([r["company_id"] for r in listed["rows"]], [(c["company_id"], c["by"]) for c in listed["left_out"]]) == (["A", "B"], [("C", "no_report")])
    env.finished_run(env.state, {"C": ("none", False)})  # a rating of its own: the filter does not touch it
    again = env.call("PUT", f"{at(env.state)}/companies", {**index, "without_report": "leave_out"})
    assert [r["company_id"] for r in again["rows"]] == ["A", "B", "C"] and again["left_out"] == []


# --- the models and the limit of a run ----------------------------------------------------------------------------------------------


def test_a_run_on_max_uses_the_two_models_of_that_mode_and_nothing_else_of_it(six):  # AC-9, AC-10
    choose(six, models="max")
    top = start(six, ["A"])
    end(six, top["run_id"])
    choose(six, models="normal")
    usual = start(six, ["A"])
    max_run, normal_run = manifest(six, top["run_id"]), manifest(six, usual["run_id"])
    assert (max_run.params["llm_model"], max_run.params["llm_verifier_model"]) == (MODES["max"].llm_model, MODES["max"].llm_verifier_model)
    assert (max_run.model, max_run.verifier_model) == (MODES["max"].llm_model, MODES["max"].llm_verifier_model)
    assert (normal_run.params["llm_model"], normal_run.params["llm_verifier_model"]) == (get_settings().llm_model, get_settings().llm_verifier_model)
    assert {k: max_run.params[k] for k in ("passages", "search_words")} == {k: normal_run.params[k] for k in ("passages", "search_words")}
    changed = {k for k in {*max_run.params, *normal_run.params} if max_run.params.get(k) != normal_run.params.get(k)}
    assert changed <= {"model_choice", "llm_model", "llm_verifier_model"}  # nothing else of the mode was applied
    assert (top["settings"]["models"], usual["settings"]["models"]) == ("max", "normal")


def test_a_repeated_run_keeps_the_models_the_whole_report_and_the_places_of_the_run_it_repeats(six):  # AC-27
    choose(six, models="cheap", whole_report=True, find_in=["pages"])
    first = start(six, ["A"])
    end(six, first["run_id"])
    choose(six, models="normal", whole_report=False, find_in=["segments", "pages", "earlier"], passages=24)
    again = start(six, ["A"], retry=True)
    assert (again["settings"]["models"], again["settings"]["whole_report"], again["settings"]["find_in"]) == ("cheap", True, ["pages"])
    assert manifest(six, again["run_id"]).params["whole_report"] is True


def test_a_run_remembers_its_limit_its_search_and_who_started_it(six):  # AC-21, AC-22
    choose(six)
    unlimited = start(six, ["A", "B"])
    assert (unlimited["cost_limit_usd"], unlimited["stopped_for_cost"], unlimited["cost_usd"], unlimited["started_by"]) == (None, False, 0, ANA.name)
    assert (unlimited["search"], unlimited["schema_version"], unlimited["started_at"] > "2020") == ("narrow", 1, True)
    end(six, unlimited["run_id"])
    start(six, ["A"], cost_limit_usd=None)  # no limit, as left out
    end(six, six.call("GET", f"{at(six.state)}/run")["run_id"])
    limited = start(six, ["A"], cost_limit_usd=5)
    assert (limited["cost_limit_usd"], limited["stopped_for_cost"], plan(six)["cost_limit_usd"]) == (5, False, 5)
    six.call("POST", f"{at(six.state)}/run", {"company_ids": ["A"], "cost_limit_usd": 0}, 422)


def test_a_run_from_before_has_no_limit_normal_models_and_nobody_who_started_it(six):
    old = six.finished_run(six.state, {"A": ("pure_play", False)})
    view = six.call("GET", f"{at(six.state)}/run")
    assert view["run_id"] == old
    assert {k: view[k] for k in ("cost_limit_usd", "search", "schema_version", "started_by", "stopped_for_cost")} == {
        "cost_limit_usd": None, "search": None, "schema_version": None, "started_by": None, "stopped_for_cost": False}
    assert (view["settings"]["models"], view["settings"]["whole_report"]) == ("normal", False)
    assert plan(six)["cost_limit_usd"] == 25


# --- the plan of a run ----------------------------------------------------------------------------------------------------------------


def test_the_plan_names_the_companies_each_choice_reads_and_the_calls_of_one(six):  # AC-16, AC-17, AC-18
    choose(six)
    first = plan(six)
    assert (sorted(first["scopes"]["to_read"]), sorted(first["scopes"]["all"]), first["scopes"]["failed"]) == (list("ABCDEF"), list("ABCDEF"), [])
    assert (first["calls_per_company"], first["cost_per_company_usd"], first["cost_limit_usd"], first["schema_version"]) == (6, None, 25, 1)
    choose(six, company_reading=False)
    assert plan(six)["calls_per_company"] == 4
    choose(six, company_reading=False, link_types=False)
    assert plan(six)["calls_per_company"] == 3
    six.finished_run(six.state, {c.company_id: ("pure_play", False) for c in SIX if c.company_id != "E"}, failed=("E",))
    done = plan(six)["scopes"]
    assert (done["to_read"], sorted(done["all"]), done["failed"]) == (["E"], list("ABCDEF"), ["E"])
    choose(six, read_again=True)
    assert plan(six)["scopes"]["to_read"] == ["E"]  # the rated ones are all of "All companies" now, not of "New and changed"
    assert sorted(plan(six)["scopes"]["all"]) == list("ABCDEF")


def test_the_cost_of_a_company_is_the_average_of_the_last_finished_runs_that_read_alike(six):  # AC-19
    def finished(cost: float, done: int, **params) -> None:
        run = JobManager(six.runs).create_run("theme", {"model_choice": "normal", "whole_report": False, "search": "narrow", **params}, done)
        run.estimated_cost_usd, run.completed_count, run.status = cost, done, JobStatus.COMPLETED
        six.runs.save_manifest(run)

    finished(1.0, 2)
    finished(2.0, 8)
    finished(50.0, 5, whole_report=True)  # read differently
    finished(7.0, 5, model_choice="cheap")
    finished(9.0, 5, search="wide")
    finished(0.0, 5)  # cost nothing: no sign of what a company costs
    finished(3.0, 0)  # finished no company
    assert plan(six)["cost_per_company_usd"] == pytest.approx(0.3)


def test_only_the_last_five_finished_runs_set_the_cost_and_a_stopped_run_does_not(six):  # AC-19
    def run(cost: float, done: int, status: JobStatus = JobStatus.COMPLETED) -> None:
        made = JobManager(six.runs).create_run("theme", {"model_choice": "normal", "whole_report": False, "search": "narrow"}, done)
        made.estimated_cost_usd, made.completed_count, made.status = cost, done, status
        six.runs.save_manifest(made)

    run(100.0, 1)  # the sixth finished run counts back: too old
    for _ in range(5):
        run(1.0, 1)
    run(50.0, 1, JobStatus.CANCELLED)  # stopped: its companies are not all there
    assert plan(six)["cost_per_company_usd"] == pytest.approx(1.0)


def test_the_dialog_offers_the_limit_of_the_newest_run_also_when_that_run_had_none(six):
    choose(six)
    start(six, ["A"])
    assert plan(six)["cost_limit_usd"] is None  # not the default of 25


# --- stopping for cost and going on ----------------------------------------------------------------------------------------------------------


def stop_for_cost(lab, run_id: str, spent: float) -> None:
    jobs = JobManager(lab.runs)
    run = manifest(lab, run_id)
    run.estimated_cost_usd = spent
    lab.runs.save_manifest(run)
    jobs.stop_for_cost(run_id)
    end(lab, run_id)


def test_a_run_stopped_for_cost_says_so_and_goes_on_only_with_a_higher_limit(six):  # AC-22, AC-24, AC-25, AC-26
    six.call("POST", f"{at(six.state)}/run/continue", {"cost_limit_usd": 25}, 409)
    choose(six)
    started = start(six, ["A", "B"], cost_limit_usd=1)
    run_id = started["run_id"]
    assert six.call("POST", f"{at(six.state)}/run/continue", {"cost_limit_usd": 25}, 409)["detail"] == "There is no stopped run to continue."  # it goes
    stop_for_cost(six, run_id, 1.2)
    view = six.call("GET", f"{at(six.state)}/run")
    assert (view["state"], view["stopped_for_cost"], view["cost_usd"], view["cost_limit_usd"]) == ("stopped", True, 1.2, 1)
    assert six.call("POST", f"{at(six.state)}/run/continue", {"cost_limit_usd": 1.1}, 422)["detail"] == "The run has already cost 1.20 USD. Set a higher limit."
    six.call("POST", f"{at(six.state)}/run/continue", {"cost_limit_usd": 1.2}, 422)  # as much as it cost is not higher
    six.call("POST", f"{at(six.state)}/run/continue", {"cost_limit_usd": 0}, 422)
    assert manifest(six, run_id).status == JobStatus.CANCELLED  # nothing changed by the refusals
    went = six.call("POST", f"{at(six.state)}/run/continue", {"cost_limit_usd": 25}, 200)
    assert (went["state"], went["stopped_for_cost"], went["cost_limit_usd"], went["run_id"]) == ("running", False, 25, run_id)
    assert "stop_reason" not in manifest(six, run_id).params
    six.call("POST", f"{at(six.state)}/run/continue", {"cost_limit_usd": 25}, 409)  # it goes again


def test_continuing_without_a_limit_keeps_the_limit_and_null_removes_it(six):
    choose(six)
    run_id = start(six, ["A"], cost_limit_usd=5)["run_id"]
    stop_for_cost(six, run_id, 5.5)
    six.call("POST", f"{at(six.state)}/run/continue", {}, 422)  # the old limit is below what the run cost
    assert six.call("POST", f"{at(six.state)}/run/continue", {"cost_limit_usd": None}, 200)["cost_limit_usd"] is None
    JobManager(six.runs).request_cancel(run_id)  # a person stops it
    end(six, run_id)
    assert six.call("POST", f"{at(six.state)}/run/continue", None, 200)["state"] == "running"  # it had no limit to keep above its cost


def test_a_finished_run_cannot_be_continued(six):  # AC-26
    choose(six)
    run_id = start(six, ["A"])["run_id"]
    end_run = JobManager(six.runs)
    cancel_queued(six.dsn, run_id)
    end_run.finish_run(run_id)
    assert six.call("GET", f"{at(six.state)}/run")["state"] == "finished"
    assert six.call("POST", f"{at(six.state)}/run/continue", {"cost_limit_usd": 25}, 409)["detail"] == "There is no stopped run to continue."


def test_a_failed_run_goes_on_and_its_new_job_resumes_the_run_it_does_not_start_it_again(six):
    choose(six)
    run_id = start(six, ["A", "B"])["run_id"]
    cancel_queued(six.dsn, run_id)
    JobManager(six.runs).finish_run(run_id, error="The model did not answer.")
    assert six.call("GET", f"{at(six.state)}/run")["state"] == "failed"
    assert six.call("POST", f"{at(six.state)}/run/continue", None, 200)["state"] == "running"
    with get_engine(six.dsn).begin() as conn:
        modes = conn.execute(text("SELECT params->>'mode' FROM jobs WHERE run_id = :run_id AND status = 'queued'"), {"run_id": run_id}).scalars().all()
    assert modes == ["resume"]


THEME = ThemeDefinition(name="Electrolysers", description="", activities=[ActivityDefinition(
    activity_id="a1", name="Electrolyser makers", in_scope_description="Builds electrolysers.", out_of_scope_description="Sells shoes.",
    seed_keywords=["electrolyser"])])
THREE = [CompanyRef(company_id=c, name=c) for c in ("c1", "c2", "c3")]


class _Costly:
    def __init__(self) -> None:
        self.read: list[str] = []

    async def __call__(self, company, theme, **_kwargs):
        self.read.append(company.company_id)
        return CompanyMatchesResult([], LLMUsage(), 1.2, isic_code="X", isic_from_model=True)


async def test_a_run_whose_finished_companies_cost_its_limit_reads_no_more_and_a_continued_run_reads_the_rest(pg, tmp_path, monkeypatch):  # AC-23, AC-25
    costly = _Costly()
    monkeypatch.setattr(research_pipeline, "_match_company", costly)
    settings = Settings(anthropic_api_key="unused", gemini_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache", max_concurrent_llm_calls=1)
    store = RunStore(pg, settings.runs_dir)
    run_id = create_theme_run(THEME, THREE, settings, store, extraction_schema=registered_schema(*THEME.activities), cost_limit_usd=1.0)
    llm = object()
    await resume_run(run_id, llm=llm, verifier_llm=llm, registry=None, settings=settings, run_store=store)
    stopped = store.load_manifest(run_id)
    assert (costly.read, stopped.status, stopped.params["stop_reason"], stopped.estimated_cost_usd) == (["c1"], JobStatus.CANCELLED, COST_STOP, pytest.approx(1.2))
    assert store.done_keys(run_id) == {"c1"}  # the first company keeps its result

    JobManager(store).continue_run(run_id, 25)
    restart_run(store, run_id)
    await resume_run(run_id, llm=llm, verifier_llm=llm, registry=None, settings=settings, run_store=store)
    done = store.load_manifest(run_id)
    assert (costly.read, done.status, "stop_reason" in done.params) == (["c1", "c2", "c3"], JobStatus.COMPLETED, False)  # c1 was not read again


@pytest.mark.parametrize(("limit", "read", "status"), [(3.5, ["c1", "c2", "c3"], JobStatus.COMPLETED), (2.4, ["c1", "c2"], JobStatus.CANCELLED)])
async def test_each_finished_company_counts_once_and_the_company_that_reaches_the_limit_is_the_last_one_read(pg, tmp_path, monkeypatch, limit, read, status):  # AC-23
    costly = _Costly()
    monkeypatch.setattr(research_pipeline, "_match_company", costly)
    settings = Settings(anthropic_api_key="unused", gemini_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache", max_concurrent_llm_calls=1)
    store = RunStore(pg, settings.runs_dir)
    run_id = create_theme_run(THEME, THREE, settings, store, extraction_schema=registered_schema(*THEME.activities), cost_limit_usd=limit)
    llm = object()
    await resume_run(run_id, llm=llm, verifier_llm=llm, registry=None, settings=settings, run_store=store)
    assert (costly.read, store.load_manifest(run_id).status) == (read, status)


# --- the list of runs --------------------------------------------------------------------------------------------------------------------


def test_the_list_of_runs_is_newest_first_with_what_each_cost_and_read(six):  # AC-29
    def result(run_id: str, company: str, status: str) -> None:
        six.runs.append_result(run_id, {"company_id": company, "company_matches": [{
            "company_id": company, "name": company, "activity_id": "a", "activity_name": "A", "verdict": "exclude", "exposure_estimate": "none", "confidence": 0.9,
            "adjudicator_rationale": "r", "flagged_for_review": False, "evidence_status": status}]})

    choose(six, search_words=False)
    older = start(six, ["A", "B", "C", "D", "E"], cost_limit_usd=4)["run_id"]
    for company, status in (("A", "selected"), ("B", "no_search_word"), ("C", "screened_out"), ("D", "known_only"), ("E", "no_matching_chunks")):  # only "selected" was read
        result(older, company, status)
    end(six, older)
    choose(six)
    newer = start(six, ["A", "B", "C", "D", "E"])["run_id"]
    for company in "ABC":
        result(newer, company, "selected")
    end(six, newer)
    rows = six.call("GET", f"{at(six.state)}/runs")
    assert [(r["run_id"], r["search"], r["models"], r["state"], r["companies"], r["read"], r["cost_limit_usd"]) for r in rows] == [
        (newer, "narrow", "normal", "finished", 5, 3, None), (older, "every", "normal", "finished", 5, 1, 4)]
    assert {r["started_by"] for r in rows} == {ANA.name} and all(r["schema_version"] == 1 and r["cost_usd"] == 0 for r in rows)


# --- what ARP has of each company --------------------------------------------------------------------------------------------------------


def add_value(company_id: str, year: int, field: str = "f1", status: m.FactStatus = m.FactStatus.AUTO_ACCEPTED, *, closed: bool = False) -> None:
    with transaction() as s:
        owner = ensure_universe_company(s, company_id)
        if s.get(m.Field, field) is None:
            s.add(m.Field(field_id=field, kind=m.FieldKind.EXTRACTED))
            s.flush()
            s.add(m.FieldDefinition(field_id=field, version=1, name=field, data_type="number", definition="A test field."))
            s.flush()
        shared = {"company_id": owner, "field_id": field, "period_end": date(year, 12, 31), "value": 1}
        obs = m.FieldObservation(**shared, field_version=1, source_kind=m.SourceKind.EXTRACTION, value_state=m.ValueState.FOUND, unit="t")
        s.add(obs)
        s.flush()
        s.add(m.CompanyFact(**shared, status=status, observation_id=obs.id, valid_to=date(2026, 1, 1) if closed else None))


def add_report(company_id: str, title: str, day: date | None, doc_type: str) -> None:
    with transaction() as s:
        s.add(m.Document(doc_id=f"cov-{company_id}-{title}", company_id=ensure_universe_company(s, company_id), universe_id=company_id,
                         doc_type=doc_type, title=title, content_key=title, published_at=day))


def coverage(lab) -> dict[str, dict]:
    return {c["company_id"]: c for c in lab.call("GET", f"{at(lab.state)}/companies/coverage")}


def test_the_coverage_counts_the_reports_and_the_values_of_each_company_and_says_who_can_be_fetched(six, monkeypatch):  # AC-30, AC-31, AC-32
    choose(six)
    with transaction() as s:  # F has two reports and a proxy statement, which does not count
        s.query(m.Document).filter(m.Document.universe_id == "F").delete()
    add_report("F", "Annual report 2026", date(2026, 2, 28), "10-K")
    add_report("F", "Annual report 2025", date(2025, 2, 28), "10-K")
    add_report("F", "Proxy 2026", date(2026, 3, 30), str(DocType.PROXY_DEF14A))
    for year in (2023, 2025, 2024):
        add_value("F", year)
    add_value("F", 2026, status=m.FactStatus.HELD)  # not rejected: counts
    add_value("F", 2020, closed=True)  # superseded: does not
    with transaction() as s:
        s.query(m.Document).filter(m.Document.universe_id == "D").delete()
    found = coverage(six)
    assert sorted(found) == list("ABCDEF")
    assert {k: found["F"][k] for k in ("reports", "values", "newest_value", "oldest_value", "fetchable")} == {
        "reports": 2, "values": 4, "newest_value": "2026-12-31", "oldest_value": "2023-12-31", "fetchable": False}
    assert (found["F"]["newest_report"], found["F"]["oldest_report"]) == ({"day": "2026-02-28", "kind": "10-K"}, {"day": "2025-02-28", "kind": "10-K"})
    assert found["D"] == {"company_id": "D", "reports": 0, "newest_report": None, "oldest_report": None, "values": 0, "newest_value": None,
                          "oldest_value": None, "fetchable": False}
    assert found["A"]["reports"] == 1 and found["A"]["newest_report"]["day"] is None  # a report may have no day
    # D with a CIK: a run fetches its report
    cik = [c.model_copy(update={"cik": "0001"}) if c.company_id == "D" else c for c in SIX]
    from tests import test_theme_builder_api as api

    monkeypatch.setattr(api, "REFS", cik)
    again = coverage(six)
    assert (again["D"]["reports"], again["D"]["fetchable"]) == (0, True)
    choose(six, regions=["Europe"], sectors=["Utilities"])  # the filters leave F out: it is there as before
    assert coverage(six)["F"] == found["F"]


def count_queries(dsn: str, call) -> int:
    seen: list[str] = []

    def listener(_conn, _cursor, statement, *_rest) -> None:
        seen.append(statement)

    engine = get_engine(dsn)
    event.listen(engine, "before_cursor_execute", listener)
    try:
        call()
    finally:
        event.remove(engine, "before_cursor_execute", listener)
    return len(seen)


def test_the_coverage_takes_as_many_queries_for_ten_companies_as_for_a_hundred_and_twenty(six):  # AC-33
    from arp.domains.rd_lab.theme_builder import coverage as module

    refs = [CompanyRef(company_id=f"x{i}", name=f"X{i}") for i in range(120)]
    with transaction(six.dsn) as s:
        for ref in refs:
            ensure_universe_company(s, ref.company_id)
    documents = get_settings().documents_dir
    few = count_queries(six.dsn, lambda: module.coverage(refs[:10], documents, False))
    many = count_queries(six.dsn, lambda: module.coverage(refs, documents, False))
    assert few > 0 and few == many


# --- the whole report --------------------------------------------------------------------------------------------------------------------


def paragraphs(count: int) -> str:
    return "\n\n".join(f"Part {i:03d}. The group builds electrolyser stacks at plant {i:03d} and sells them to utilities. " + "Filler text about the board and the audit. " * 12
                       for i in range(count))


class _Report:
    def __init__(self, text: str, published: date | None = None) -> None:
        self.text, self.published = text, published

    async def fetch_all(self, company):
        return [SourceDocument(doc_id=f"d_{company.company_id}", company_id=company.company_id, doc_type=DocType.ANNUAL_REPORT_10K, title="10-K",
                               full_text=self.text, published_at=self.published)]

    def unread_error(self, company):
        return None


def run_theme(stand, run_store, registry, *, whole: bool, link_types: bool = False) -> str:
    settings = stand[0]
    company = [CompanyRef(company_id="x", name="X Co")]
    run_id = create_theme_run(THEME, company, settings, run_store, link_types=link_types, wide=WideSearch(whole_report=whole))
    llm = build_llm_client(settings)
    asyncio.run(execute_theme_run(run_id, THEME, company, llm=llm, verifier_llm=llm, registry=registry, settings=settings, run_store=run_store))
    return run_id


def test_the_whole_report_goes_to_the_model_in_order_and_what_does_not_fit_is_cut(standins, run_store, monkeypatch):  # AC-11, AC-13
    registry = _Report(paragraphs(40))
    whole = run_theme(standins, run_store, registry, whole=True)
    prompt = calls(standins[2], "AgentOpinion")[0]["prompt"]
    marks = [f"Part {i:03d}." for i in range(40)]
    positions = [prompt.find(mark) for mark in marks]
    assert all(p >= 0 for p in positions) and positions == sorted(positions)  # all of it, in the order of the text
    [row] = run_store.read_results(whole)
    assert row["company_matches"][0]["report_cut"] is False
    monkeypatch.setattr(match_graph, "WHOLE_REPORT_TOKENS", 2000)
    cut = run_theme(standins, run_store, registry, whole=True)
    shorter = calls(standins[2], "AgentOpinion")[-2]["prompt"]
    assert "Part 000." in shorter and "Part 039." not in shorter and len(shorter) < len(prompt)
    [row] = run_store.read_results(cut)
    assert row["company_matches"][0]["report_cut"] is True


def test_the_stored_evidence_of_a_whole_report_holds_only_the_passages_a_citation_names(standins, run_store):
    run_id = run_theme(standins, run_store, _Report(paragraphs(12)), whole=True)
    [row] = run_store.read_results(run_id)
    assert row["company_matches"][0]["evidence"] == []  # the stand-in model cites nothing
    normal = run_theme(standins, run_store, _Report(paragraphs(12)), whole=False)
    assert run_store.read_results(normal)[0]["company_matches"][0]["evidence"] != []


def test_the_type_of_link_of_a_whole_report_gets_the_passages_of_todays_selection(standins, run_store):  # AC-15
    standins[1]("CompanyLinksDraft", {"links": []})
    run_theme(standins, run_store, _Report(paragraphs(30)), whole=True, link_types=True)
    [asked] = calls(standins[2], "CompanyLinksDraft")
    passages = asked["prompt"].split("Passages:")[1]
    assert "electrolyser" in passages and 0 < passages.count("[doc_id=") <= MAX_PASSAGES  # the best passages, not the whole report


def test_a_report_without_a_search_word_costs_no_call_with_the_whole_report_either(standins, run_store):  # AC-12
    run_id = run_theme(standins, run_store, _Report("The company sells shoes to customers and the board met four times during the year to review the audit of the accounts. " * 10), whole=True)
    assert run_store.read_results(run_id)[0]["company_matches"][0]["evidence_status"] == "no_search_word"
    assert calls(standins[2], "AgentOpinion") == []


def test_the_newest_report_of_a_company_is_the_whole_report(standins, run_store):  # AC-14
    class Two:
        async def fetch_all(self, company):
            old, new = (SourceDocument(doc_id=f"d{y}", company_id="x", doc_type=DocType.ANNUAL_REPORT_10K, title=f"Report {y}", published_at=f"{y}-02-28",
                                       full_text=f"Annual report {y}. We build electrolyser stacks. " * 3) for y in (2025, 2026))
            return [old, new]

        def unread_error(self, company):
            return None

    run_theme(standins, run_store, Two(), whole=True)
    prompt = calls(standins[2], "AgentOpinion")[0]["prompt"]
    assert "Annual report 2026" in prompt and "Annual report 2025" not in prompt


# --- scores of the small models ----------------------------------------------------------------------------------------------------------


async def test_a_repeated_run_scores_only_the_pairs_the_small_models_have_not_scored(pg, tmp_path, monkeypatch):  # AC-28
    seen: list[tuple[str, bool]] = []

    async def match(company, theme, *, wide, **_kwargs):
        seen.append((company.company_id, wide.scores.get(company.company_id, {}).get("a1") is not None))
        return CompanyMatchesResult([], LLMUsage(), 0.0, isic_code="X", isic_from_model=True)

    monkeypatch.setattr(research_pipeline, "_match_company", match)
    settings = Settings(anthropic_api_key="unused", gemini_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache")
    store = RunStore(pg, settings.runs_dir)
    first = create_theme_run(THEME, THREE[:2], settings, store, extraction_schema=registered_schema(*THEME.activities), wide=WideSearch(small_models=True))
    record = FunnelRecord(passed=True, rerank_max=0.8, entail_positive=0.7, best_passage="p", best_doc_id="d", passages_scored=3, thresholds={})
    unscored = record.model_copy(update={"rerank_max": None})
    for company, funnel in (("c1", record), ("c2", unscored)):
        store.append_result(first, {"company_id": company, "company_matches": [{"company_id": company, "activity_id": "a1", "funnel": funnel.model_dump(mode="json")}]})
    again = create_theme_run(THEME, THREE[:2], settings, store, extraction_schema=registered_schema(*THEME.activities),
                             wide=WideSearch(small_models=True, meaning_from=first))
    llm = object()
    await resume_run(again, llm=llm, verifier_llm=llm, registry=None, settings=settings, run_store=store)
    assert sorted(seen) == [("c1", True), ("c2", False)]  # c1 keeps its score; c2 had none, so the small models score it


def mixed_report() -> str:
    """Two passages name the activity by its one plain word; many others hold the words of the longer search words more often."""
    def part(i: int) -> str:
        if i in (120, 250):
            return f"Part {i:03d}. Our subsidiary sold one electrolyser {i} to a utility. " + "Notes on the year and other matters. " * 40
        if i % 3 == 0:
            return f"Part {i:03d}. Hydrogen production plant with membrane coating line at site {i}. " + "The hydrogen plant uses a membrane line for production and coating. " * 12
        return f"Part {i:03d}. " + "Filler about the board and the audit of the accounts. " * 15

    return "\n\n".join(part(i) for i in range(300))


def test_the_type_of_link_gets_the_same_passages_with_the_whole_report_as_without(standins, run_store, monkeypatch):  # AC-15
    standins[1]("CompanyLinksDraft", {"links": []})
    words = THEME.activities[0].model_copy(update={"seed_keywords": ["electrolyser", "hydrogen production plant", "membrane coating line"]})
    monkeypatch.setitem(globals(), "THEME", THEME.model_copy(update={"activities": [words]}))
    for whole in (False, True):
        run_theme(standins, run_store, _Report(mixed_report()), whole=whole, link_types=True)
    today, with_whole = (c["prompt"].split("Passages:")[1] for c in calls(standins[2], "CompanyLinksDraft"))
    assert "Part 120." in today and with_whole == today


def test_the_small_models_score_the_selected_passages_of_a_whole_report_too(standins, run_store, monkeypatch):
    scored: list[int] = []

    def score(passages, *_args):
        scored.append(len(passages))
        return FunnelRecord(passed=False, rerank_max=0.1, entail_positive=0.1, best_passage="p", best_doc_id="d", passages_scored=len(passages), thresholds={})

    monkeypatch.setattr(match_graph, "score_passages", score)
    company = [CompanyRef(company_id="x", name="X Co")]
    run_id = create_theme_run(THEME, company, standins[0], run_store, wide=WideSearch(whole_report=True, small_models=True))
    llm = build_llm_client(standins[0])
    asyncio.run(execute_theme_run(run_id, THEME, company, llm=llm, verifier_llm=llm, registry=_Report(paragraphs(100)), settings=standins[0], run_store=run_store))
    [match] = run_store.read_results(run_id)[0]["company_matches"]
    assert scored == [standins[0].evidence_max_chunks]
    assert (match["evidence_status"], match["evidence"]) == ("screened_out", [])


def test_a_report_without_a_publication_day_takes_the_end_of_the_period_or_the_year_from_its_title(six):
    choose(six)
    with transaction() as s:
        s.query(m.Document).filter(m.Document.universe_id == "F").delete()
    add_report("F", "Dow Inc 10-K (period 2025-12-31)", None, "10-K")
    add_report("F", "Dow Inc 10-K (period 2023-12-31)", None, "10-K")
    add_report("F", "Dow Inc 10-K FY2024", None, "10-K")
    add_report("F", "Dow Inc 10-K", None, "10-K")
    found = coverage(six)["F"]
    assert (found["reports"], found["newest_report"], found["oldest_report"]) == (
        4, {"day": "2025-12-31", "kind": "10-K"}, {"day": "2023-12-31", "kind": "10-K"})
    with transaction() as s:
        s.query(m.Document).filter(m.Document.universe_id == "F").delete()
    add_report("F", "Oracle Corp. 10-K FY2025", None, "10-K")
    add_report("F", "Oracle Corp. 10-K FY2023", None, "10-K")
    found = coverage(six)["F"]
    assert (found["newest_report"], found["oldest_report"]) == ({"day": None, "kind": "10-K", "year": 2025}, {"day": None, "kind": "10-K", "year": 2023})
    with transaction() as s:
        s.query(m.Document).filter(m.Document.universe_id == "F").delete()
    add_report("F", "Oracle Corp. 10-K", None, "10-K")
    assert coverage(six)["F"]["newest_report"] == {"day": None, "kind": "10-K"}
