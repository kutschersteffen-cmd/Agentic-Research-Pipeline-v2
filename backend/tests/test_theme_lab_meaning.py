"""Spec theme-lab-wide-search, slice 2: Similar meaning and the two small models. Real Postgres; the model and the vectors are stand-ins, never a paid
model. The ranks come from `meaning.json` of the stand-in folder, except in the tests that name the vectors: those embed with a small fake."""

# ruff: noqa: F811  (the fixtures `standins` and `six` are imported and used as arguments)
from __future__ import annotations

import asyncio
import json

import numpy as np
import pytest

from arp.db.runs import RunStore
from arp.domains.rd_lab.theme_builder.companies import run_view
from arp.domains.rd_lab.theme_builder.ratings import rated_companies
from arp.domains.rd_lab.theme_builder.stages import theme_stages
from arp.job_runtime.batch_runner import STOP_POLL_S
from arp.job_runtime.job_manager import JobManager
from arp.llm.factory import build_llm_client
from arp.research import match_graph, meaning_search
from arp.research.funnel import FunnelQuery
from arp.research.match_graph import match_company_activity
from arp.research.meaning_search import MeaningUnavailable
from arp.research.pipeline import create_theme_run, execute_theme_run
from arp.research.wide_search import WideSearch
from arp.retrieval import embeddings
from arp.runtime.job_handlers import mark_run_failed
from arp.schemas.common import CompanyRef, DocumentChunk
from arp.schemas.thematic import FunnelRecord
from tests.test_company_reading import calls, standins  # noqa: F401  (fixture)
from tests.test_theme_builder_api import at, env  # noqa: F401  (fixture)
from tests.test_theme_lab_run_settings import choose, six  # noqa: F401  (fixture)
from tests.test_theme_lab_wide_search import (
    FIVE,
    THEME,
    WITH_WORD,
    WITHOUT_WORD,
    Reports,
    read_by_the_model,
    results,
    robots,  # noqa: F401  (fixture)
    run_with,
    statuses,
)

pytestmark = pytest.mark.usefixtures("pg")

FIVE_IDS = [c.company_id for c in FIVE]
EXTRA = [CompanyRef(company_id=f"X{i:02d}", name=f"X{i:02d}") for i in range(25)]
THIRTY = [*FIVE, *EXTRA]
REPORTS = Reports(**{c.company_id: WITH_WORD if c.company_id == "A" else WITHOUT_WORD for c in [*THIRTY, CompanyRef(company_id="NEW", name="NEW")]})
NEW = CompanyRef(company_id="NEW", name="NEW")


def scores_of(standins, scores: dict[str, float], activity_id: str = "a1") -> None:
    """The stand-in `meaning.json`: the scores replace the vectors."""
    (standins[2] / "meaning.json").write_text(json.dumps({company: {activity_id: score} for company, score in scores.items()}))


def thirty_scores() -> dict[str, float]:
    """E the highest, D the lowest, the others in between."""
    scores = {"E": 0.99, "A": 0.98, "B": 0.97, "C": 0.96, "D": 0.01}
    return scores | {c.company_id: 0.9 - i / 100 for i, c in enumerate(EXTRA)}


def wide(**kw) -> WideSearch:
    kw.setdefault("meaning_companies", [c.company_id for c in THIRTY])
    return WideSearch(**kw)


# --- the rule and the passages -----------------------------------------------------------------------------------------


def test_similar_meaning_that_can_find_reads_the_top_companies_the_words_miss(standins, run_store):  # AC-19
    scores_of(standins, thirty_scores())
    run_id = run_with(standins, run_store, wide(can_find=["words", "meaning"], meaning_top=25), search_words=False, registry=REPORTS)
    assert statuses(run_store, run_id) == {"A": "selected", "B": "selected", "C": "selected", "D": "not_found", "E": "selected"}
    found = results(run_store, run_id)
    assert (found["E"]["found_by"], found["A"]["found_by"], found["D"]["found_by"]) == (["meaning"], ["words", "meaning"], [])


def test_similar_meaning_that_must_match_says_how_far_down_a_report_is(standins, run_store):  # AC-20
    scores_of(standins, thirty_scores())
    run_id = run_with(standins, run_store, wide(must_match=["meaning"], meaning_top=25), search_words=False, registry=REPORTS)
    found = results(run_store, run_id)
    assert found["D"]["evidence_status"] == "no_similar_meaning"
    assert found["D"]["adjudicator_rationale"] == "Not read by the model: its report is not among the 25 closest in meaning."
    assert (found["D"]["verdict"], found["D"]["confidence"], found["D"]["flagged_for_review"]) == ("uncertain", 0.0, False)
    assert {c for c, m in found.items() if m["evidence_status"] == "selected"} == {"A", "B", "C", "E"}


def test_a_new_company_is_one_of_all_when_the_rank_is_worked_out(standins, run_store):  # AC-21
    scores_of(standins, thirty_scores() | {"NEW": 0.001})
    ids = [c.company_id for c in [*THIRTY, NEW]]
    run_id = run_with(standins, run_store, wide(must_match=["meaning"], meaning_top=25, meaning_companies=ids), companies=[NEW], search_words=False, registry=REPORTS)
    assert statuses(run_store, run_id) == {"NEW": "no_similar_meaning"}


def test_a_company_that_is_not_ranked_is_ignored_and_has_no_hit(standins, run_store):
    scores_of(standins, {"A": 0.5, "B": 0.4, "E": 0.9})
    hits = asyncio.run(meaning_search.meaning_hits(
        create_theme_run(THEME, FIVE, standins[0], run_store), THEME, WideSearch(can_find=["meaning"], meaning_top=25, meaning_companies=["A", "B"]),
        registry=REPORTS, settings=standins[0], run_store=run_store))
    assert hits == {"A": ["a1"], "B": ["a1"]}


def test_equal_scores_are_ordered_by_company_id(standins, run_store):
    scores_of(standins, {c: 0.5 for c in "CBA"})
    run_id = create_theme_run(THEME, FIVE, standins[0], run_store)
    hits = asyncio.run(meaning_search.meaning_hits(
        run_id, THEME, WideSearch(can_find=["meaning"], meaning_top=25, meaning_companies=list("CBA")), registry=REPORTS, settings=standins[0], run_store=run_store))
    assert hits == {"A": ["a1"], "B": ["a1"], "C": ["a1"]}
    rows = json.loads(json.dumps(meaning_search._repo(standins[0].postgres_dsn).get(run_id)))["scores"]
    assert [(r["company_id"], r["rank"]) for r in rows] == [("A", 1), ("B", 2), ("C", 3)]


def test_a_report_that_shares_no_word_with_the_activity_still_gives_the_model_a_passage(standins, run_store):  # AC-22
    strange = Reports(E="Annual report 2025. Zzzz qqqq xxxx. Wwww vvvv uuuu.")
    scores_of(standins, {"E": 0.9})
    run_id = run_with(standins, run_store, wide(can_find=["meaning"], meaning_companies=["E"]), companies=[FIVE[4]], search_words=False, registry=strange)
    found = results(run_store, run_id)["E"]
    assert found["evidence_status"] == "selected" and len(found["evidence"]) >= 1
    assert read_by_the_model(standins) == 1


def test_without_a_hit_by_meaning_the_passages_are_todays(standins, run_store):
    strange = Reports(E="Annual report 2025. Zzzz qqqq xxxx. Wwww vvvv uuuu.")
    run_id = run_with(standins, run_store, wide(can_find=["words"], meaning_companies=["E"]), companies=[FIVE[4]], search_words=False, registry=strange)
    assert statuses(run_store, run_id) == {"E": "not_found"}


# --- the vectors ---------------------------------------------------------------------------------------------------------

GROUPS = ("robot", "machine", "shoe", "sun")
VECTOR_REPORTS = Reports(
    R="Annual report 2025. We build robot arms. We sell robot parts. We service robot cells.",
    M="Annual report 2025. We build machine tools. We sell machine parts. We service machine cells for factories.",
    S="Annual report 2025. We sell shoe soles. We sell shoe laces. Shoe and sun wear.")
VECTOR_COMPANIES = [CompanyRef(company_id=c, name=c) for c in "RMS"]


@pytest.fixture
def vectors(monkeypatch):
    """A small embedder instead of the model: a text is the count of each word group it holds. It keeps the texts it embedded."""
    embedded: list[str] = []

    def embed(texts):
        embedded.extend(texts)
        return np.array([[text.lower().count(g) for g in GROUPS] + [0.01] for text in texts], dtype=np.float32)

    monkeypatch.setattr(embeddings, "embed_texts", embed)
    return embedded


def rank_by_vectors(settings, run_store) -> tuple[str, dict[str, list[str]]]:
    run_id = create_theme_run(THEME, VECTOR_COMPANIES, settings, run_store, meaning_refs=VECTOR_COMPANIES)
    wide = WideSearch(can_find=["meaning"], meaning_top=25, meaning_companies=["R", "M", "S"])
    return run_id, asyncio.run(meaning_search.meaning_hits(run_id, THEME, wide, registry=VECTOR_REPORTS, settings=settings, run_store=run_store))


def test_the_score_is_the_cosine_of_the_closest_passage_and_the_rank_follows_it(standins, run_store, vectors):
    settings = standins[0]
    run_id, hits = rank_by_vectors(settings, run_store)
    rows = meaning_search._repo(settings.postgres_dsn).get(run_id)["scores"]
    assert [(r["company_id"], r["rank"]) for r in rows] == [("M", 1), ("R", 2), ("S", 3)]
    assert all(r["chunk_id"].startswith("chk_d_") and 0 <= r["score"] <= 1 for r in rows) and hits == {"M": ["a1"], "R": ["a1"], "S": ["a1"]}


def test_a_report_that_is_indexed_is_not_embedded_a_second_time(standins, run_store, vectors):  # AC-23
    settings = standins[0]
    rank_by_vectors(settings, run_store)
    passages = [t for t in vectors if "Annual report" in t]
    vectors.clear()
    run_id, _ = rank_by_vectors(settings, run_store)
    assert len(passages) == 3 and [t for t in vectors if "Annual report" in t] == []
    assert meaning_search._repo(settings.postgres_dsn).get(run_id) is not None


def test_the_passages_by_vector_go_to_the_model_when_the_report_shares_no_word_with_the_activity(standins, run_store, vectors):  # AC-22
    settings = standins[0].model_copy(update={"evidence_profile": "lean"})
    registry = Reports(M="Annual report 2025. Zzzz qqqq xxxx. Wwww vvvv uuuu.")
    company = CompanyRef(company_id="M", name="M")
    run_id = create_theme_run(THEME, [company], settings, run_store, search_words=False, wide=WideSearch(can_find=["meaning"], meaning_companies=["M"]), meaning_refs=[company])
    llm = build_llm_client(settings)
    asyncio.run(execute_theme_run(run_id, THEME, [company], llm=llm, verifier_llm=llm, registry=registry, settings=settings, run_store=run_store))
    found = results(run_store, run_id)["M"]
    assert (found["evidence_status"], found["found_by"]) == ("selected", ["meaning"])
    assert len(found["evidence"]) == 1


def test_the_embedding_model_that_cannot_be_loaded_fails_the_run_with_a_text_that_says_what_to_do(standins, run_store, monkeypatch):  # AC-25
    def broken(texts):
        raise RuntimeError("no model file")

    monkeypatch.setattr(embeddings, "embed_texts", broken)
    run_id = create_theme_run(THEME, VECTOR_COMPANIES, standins[0], run_store, meaning_refs=VECTOR_COMPANIES)
    wide = WideSearch(can_find=["meaning"], meaning_companies=["R", "M", "S"])
    with pytest.raises(MeaningUnavailable) as failed:
        asyncio.run(meaning_search.meaning_hits(run_id, THEME, wide, registry=VECTOR_REPORTS, settings=standins[0], run_store=run_store))
    mark_run_failed(run_store, run_id, failed.value)
    assert run_store.load_manifest(run_id).error == "Similar meaning needs the embedding model, and it could not be loaded. Turn this way off or try again."
    assert not meaning_search.working(standins[0].postgres_dsn, run_id)


def test_a_report_that_cannot_be_read_leaves_its_company_without_a_score(standins, run_store, vectors):
    class Broken(Reports):
        async def fetch_all(self, company):
            if company.company_id == "S":
                raise OSError("unreadable")
            return await super().fetch_all(company)

    settings = standins[0]
    run_id = create_theme_run(THEME, VECTOR_COMPANIES, settings, run_store, meaning_refs=VECTOR_COMPANIES)
    wide = WideSearch(can_find=["meaning"], meaning_top=25, meaning_companies=["R", "M", "S"])
    hits = asyncio.run(meaning_search.meaning_hits(run_id, THEME, wide, registry=Broken(**VECTOR_REPORTS.reports), settings=settings, run_store=run_store))
    assert sorted(hits) == ["M", "R"]


# --- stopping, continuing, repeating --------------------------------------------------------------------------------------


def test_a_run_that_was_stopped_after_the_scores_were_stored_does_not_work_them_out_again(standins, run_store, monkeypatch):  # AC-24
    scores_of(standins, thirty_scores())
    run_id = run_with(standins, run_store, wide(must_match=["meaning"], meaning_top=25), search_words=False, registry=REPORTS)

    async def never(*args, **kw):
        raise AssertionError("the scores were worked out again")

    monkeypatch.setattr(meaning_search, "_score_all", never)
    monkeypatch.setattr(meaning_search, "_standin_rows", lambda *a: pytest.fail("the scores were worked out again"))
    llm = build_llm_client(standins[0])
    asyncio.run(execute_theme_run(run_id, THEME, FIVE, llm=llm, verifier_llm=llm, registry=REPORTS, settings=standins[0], run_store=run_store))
    assert statuses(run_store, run_id)["D"] == "no_similar_meaning"


def test_a_run_stopped_while_it_ranks_ranks_again_when_it_is_continued_and_embeds_nothing_twice(standins, run_store, vectors, monkeypatch):  # AC-56
    settings = standins[0]
    run_id = create_theme_run(THEME, VECTOR_COMPANIES, settings, run_store, wide=WideSearch(can_find=["meaning"], meaning_companies=["R", "M", "S"]), meaning_refs=VECTOR_COMPANIES)
    stop = {"asked": False}

    class Stopping(Reports):
        async def fetch_all(self, company):
            if company.company_id == "S" and not stop["asked"]:
                stop["asked"] = True
                JobManager(run_store).request_cancel(run_id)
                await asyncio.sleep(STOP_POLL_S * 2)  # the stop reaches the step
            return await super().fetch_all(company)

    llm = build_llm_client(settings)
    asyncio.run(execute_theme_run(run_id, THEME, VECTOR_COMPANIES, llm=llm, verifier_llm=llm, registry=Stopping(**VECTOR_REPORTS.reports), settings=settings, run_store=run_store))
    assert meaning_search._repo(settings.postgres_dsn).get(run_id) is None and not meaning_search.working(settings.postgres_dsn, run_id)
    JobManager(run_store).mark_running(run_id)  # what a continued run starts with
    asyncio.run(execute_theme_run(run_id, THEME, VECTOR_COMPANIES, llm=llm, verifier_llm=llm, registry=VECTOR_REPORTS, settings=settings, run_store=run_store))
    passages = [t for t in vectors if "Annual report" in t]
    assert len(passages) == len(set(passages)) == 3
    assert meaning_search._repo(settings.postgres_dsn).get(run_id) is not None


def test_the_run_says_while_it_ranks_and_not_afterwards(standins, run_store, monkeypatch):  # AC-57
    scores_of(standins, thirty_scores())
    seen: list[str | None] = []

    class Watching(Reports):
        async def fetch_all(self, company):
            seen.append(view(run_store, run_id).phase)
            return await super().fetch_all(company)

    def view(store: RunStore, rid: str):
        return run_view(store, store.load_manifest(rid), [], 12, {})

    settings = standins[0]
    run_id = create_theme_run(THEME, [FIVE[3]], settings, run_store, wide=wide(must_match=["meaning"]))
    meaning_search.save_companies(settings, run_id, THIRTY)
    seen_in_step: list[str | None] = []
    original = meaning_search._standin_rows

    def spying(*args):
        seen_in_step.append(view(run_store, run_id).phase)
        return original(*args)

    monkeypatch.setattr(meaning_search, "_standin_rows", spying)
    llm = build_llm_client(settings)
    asyncio.run(execute_theme_run(run_id, THEME, [FIVE[3]], llm=llm, verifier_llm=llm, registry=Watching(**REPORTS.reports), settings=settings, run_store=run_store))
    assert seen_in_step == ["meaning"] and set(seen) == {None}
    assert view(run_store, run_id).phase is None


def test_a_repeated_run_keeps_the_ranks_of_the_run_it_repeats(standins, run_store):  # AC-61
    scores_of(standins, thirty_scores())
    first = run_with(standins, run_store, wide(must_match=["meaning"], meaning_top=25), search_words=False, registry=REPORTS)
    assert statuses(run_store, first)["D"] == "no_similar_meaning"
    scores_of(standins, thirty_scores() | {"D": 1.0})
    again = wide(must_match=["meaning"], meaning_top=25, meaning_from=first)
    second = run_with(standins, run_store, again, companies=[FIVE[3]], search_words=False, registry=REPORTS)
    assert statuses(run_store, second) == {"D": "no_similar_meaning"}


def test_what_a_run_took_from_the_params_names_its_companies_and_nothing_else(standins, run_store):
    run_id = run_with(standins, run_store, wide(can_find=["meaning"], meaning_top=100, meaning_from="run_old"), search_words=False, registry=REPORTS)
    params = run_store.load_manifest(run_id).params
    assert (params["meaning_top"], params["meaning_from"], len(params["meaning_companies"]), "meaning" in params) == (100, "run_old", 30, False)


# --- the two small models ------------------------------------------------------------------------------------------------


def funnel_of(standins, company: str, rerank_max: float | None, entail_positive: float) -> None:
    folder = standins[2] / "funnel"
    folder.mkdir(exist_ok=True)
    (folder / f"{company}__a1.json").write_text(json.dumps({"rerank_max": rerank_max, "entail_positive": entail_positive}))


def models_run(standins, run_store, small_models: bool | None, *, registry=None, funnel=(0.0, 0.0), companies=FIVE) -> str:
    funnel_of(standins, "A", *funnel)
    return run_with(standins, run_store, WideSearch(small_models=small_models), companies=companies, registry=registry or REPORTS, search_words=True)


def test_the_small_models_leave_out_a_company_whose_passages_they_do_not_pass(standins, run_store):  # AC-26, AC-27
    run_id = models_run(standins, run_store, True)
    found = results(run_store, run_id)["A"]
    assert found["evidence_status"] == "screened_out"
    assert (found["verdict"], found["exposure_estimate"], found["confidence"], found["flagged_for_review"]) == ("exclude", "none", 0.0, False)
    assert found["adjudicator_rationale"] == "Not read by the large model: the two small models found no passage that states this business."
    assert found["funnel"]["passed"] is False and len(found["evidence"]) >= 1
    assert read_by_the_model(standins) == 0 and calls(standins[2], "AgentOpinion") == []
    [rating] = [r for r in rated_companies(run_store, [run_store.load_manifest(run_id)]) if r.company_id == "A"]
    assert (rating.rating, rating.not_read) == ("None", "screened_out")


def test_without_the_choice_the_small_models_leave_nobody_out(standins, run_store):  # AC-28
    run_id = models_run(standins, run_store, None)
    assert results(run_store, run_id)["A"]["evidence_status"] == "selected"
    assert [r.rating for r in rated_companies(run_store, [run_store.load_manifest(run_id)]) if r.company_id == "A"] != ["None"]


def test_the_stages_say_where_the_small_models_stopped_a_company(standins, run_store):  # AC-30
    run_id = models_run(standins, run_store, True)
    manifest = run_store.load_manifest(run_id)
    stages = theme_stages(run_store, [manifest], rated_companies(run_store, [manifest]), None)
    [a] = [c for c in stages.companies if c.company_id == "A"]
    assert (a.stopped_at, a.reason, a.detail) == ("models", "screened_out", "Not read by the large model: the two small models found no passage that states this business.")


def test_a_model_that_fails_hands_the_report_to_the_large_model_and_is_counted(standins, run_store, monkeypatch):  # AC-29
    def boom(*args, **kw):
        raise RuntimeError("the reranker is away")

    monkeypatch.setattr(match_graph, "score_passages", boom)
    run_id = run_with(standins, run_store, WideSearch(small_models=True), search_words=True)
    assert statuses(run_store, run_id)["A"] == "selected" and results(run_store, run_id)["A"]["funnel"] is None
    manifest = run_store.load_manifest(run_id)
    assert run_view(run_store, manifest, [], 12, {}).small_models_failed == 1
    assert [r["small_models_failed"] for r in run_store.read_results(run_id) if r.get("small_models_failed")] == [True]


def test_a_reranker_without_a_score_does_not_leave_a_company_out(standins, run_store):
    run_id = models_run(standins, run_store, True, funnel=(None, 0.0))
    assert results(run_store, run_id)["A"]["evidence_status"] == "selected"
    assert run_view(run_store, run_store.load_manifest(run_id), [], 12, {}).small_models_failed == 1


def test_a_company_that_never_reaches_the_small_models_is_not_counted_as_one_they_failed_for(standins, run_store):  # AC-62
    funnel_of(standins, "A", 5.0, 1.0)
    run_id = run_with(standins, run_store, WideSearch(small_models=True), search_words=True)
    assert statuses(run_store, run_id)["B"] == "no_search_word"
    assert run_view(run_store, run_store.load_manifest(run_id), [], 12, {}).small_models_failed == 0


def test_a_run_without_the_small_models_has_no_funnel_whatever_the_server_says(standins, run_store):  # AC-58
    settings = standins[0].model_copy(update={"models_universe_funnel_enabled": True})
    funnel_of(standins, "A", 5.0, 1.0)
    run_id = create_theme_run(THEME, FIVE[:1], settings, run_store, wide=WideSearch(small_models=False))
    llm = build_llm_client(settings)
    asyncio.run(execute_theme_run(run_id, THEME, FIVE[:1], llm=llm, verifier_llm=llm, registry=REPORTS, settings=settings, run_store=run_store))
    assert results(run_store, run_id)["A"]["funnel"] is None
    funnel_on = create_theme_run(THEME, FIVE[:1], settings, run_store, wide=WideSearch(small_models=True))
    asyncio.run(execute_theme_run(funnel_on, THEME, FIVE[:1], llm=llm, verifier_llm=llm, registry=REPORTS, settings=settings, run_store=run_store))
    assert results(run_store, funnel_on)["A"]["funnel"]["passed"] is True


def test_the_small_models_do_not_change_which_passages_the_large_one_reads(standins, run_store):  # AC-59
    long_report = "Annual report 2025.\n\n" + "\n\n".join(
        f"Section {i}. We build robots and machines for factories number {i}. " + "The plant makes parts for customers. " * 30 for i in range(40))
    registry = Reports(A=long_report)
    funnel_of(standins, "A", 5.0, 1.0)
    on = results(run_store, models_run(standins, run_store, True, registry=registry, funnel=(5.0, 1.0), companies=FIVE[:1]))["A"]
    off = results(run_store, models_run(standins, run_store, False, registry=registry, funnel=(5.0, 1.0), companies=FIVE[:1]))["A"]
    assert len(on["evidence"]) == 12 and [e["chunk_id"] for e in on["evidence"]] == [e["chunk_id"] for e in off["evidence"]]


def test_a_company_the_small_models_leave_out_is_not_flagged_for_an_indirect_exposure(standins, monkeypatch):  # AC-60
    monkeypatch.setattr(match_graph, "_structural_flag", lambda state: True)
    funnel_of(standins, "A", 0.0, 0.0)
    llm = build_llm_client(standins[0])

    def match(company: CompanyRef, small_models: bool):
        docs = asyncio.run(REPORTS.fetch_all(company))
        return asyncio.run(match_company_activity(
            company, THEME.activities[0], documents=docs, documents_by_id={d.doc_id: d for d in docs}, llm=llm, settings=standins[0],
            funnel_thresholds={"k1": 25, "k2": 6, "t_rerank": 1.5, "t_entail": 0.8}, small_models=small_models))[0]

    left_out = match(FIVE[0], True)
    assert (left_out.evidence_status, left_out.flagged_for_review) == ("screened_out", False)
    assert match(FIVE[1], True).flagged_for_review is True  # a company with no search word is flagged by the same exposure, as before


def test_a_server_that_asks_for_the_funnel_still_only_orders_the_pairs_without_the_choice(standins, run_store):
    settings = standins[0].model_copy(update={"models_universe_funnel_enabled": True})
    funnel_of(standins, "A", 0.0, 0.0)
    run_id = create_theme_run(THEME, FIVE[:1], settings, run_store, wide=WideSearch())
    llm = build_llm_client(settings)
    asyncio.run(execute_theme_run(run_id, THEME, FIVE[:1], llm=llm, verifier_llm=llm, registry=REPORTS, settings=settings, run_store=run_store))
    found = results(run_store, run_id)["A"]
    assert found["evidence_status"] == "selected" and found["funnel"]["passed"] is False


def test_a_pair_left_out_by_the_small_models_is_kept_by_a_budgeted_run(standins, run_store):
    funnel_of(standins, "A", 0.0, 0.0)
    settings = standins[0]
    run_id = create_theme_run(THEME, FIVE[:1], settings, run_store, wide=WideSearch(small_models=True), deep_check_budget=5)
    llm = build_llm_client(settings)
    asyncio.run(execute_theme_run(run_id, THEME, FIVE[:1], llm=llm, verifier_llm=llm, registry=REPORTS, settings=settings, run_store=run_store))
    assert results(run_store, run_id)["A"]["evidence_status"] == "screened_out" and read_by_the_model(standins) == 0



# --- the edges ------------------------------------------------------------------------------------------------------------


def test_exactly_the_closest_companies_of_the_chosen_number_have_a_hit(standins, run_store):
    scores_of(standins, thirty_scores())
    run_id = create_theme_run(THEME, FIVE, standins[0], run_store)
    hits = asyncio.run(meaning_search.meaning_hits(
        run_id, THEME, wide(can_find=["meaning"], meaning_top=25), registry=REPORTS, settings=standins[0], run_store=run_store))
    ranked = sorted(thirty_scores(), key=lambda c: (-thirty_scores()[c], c))
    assert sorted(hits) == sorted(ranked[:25]) and ranked[25] not in hits and ranked[24] in hits


def test_only_the_companies_the_run_names_are_ranked_whatever_the_stored_list_holds(standins, run_store, vectors):
    run_id = create_theme_run(THEME, VECTOR_COMPANIES, standins[0], run_store, meaning_refs=VECTOR_COMPANIES)
    wide = WideSearch(can_find=["meaning"], meaning_top=25, meaning_companies=["R", "M"])
    hits = asyncio.run(meaning_search.meaning_hits(run_id, THEME, wide, registry=VECTOR_REPORTS, settings=standins[0], run_store=run_store))
    assert sorted(hits) == ["M", "R"]


def test_vectors_that_come_back_empty_are_a_model_that_could_not_be_loaded(standins, run_store, monkeypatch):
    monkeypatch.setattr(embeddings, "embed_texts", lambda texts: np.zeros((0, 5), dtype=np.float32))
    run_id = create_theme_run(THEME, VECTOR_COMPANIES, standins[0], run_store, meaning_refs=VECTOR_COMPANIES)
    with pytest.raises(MeaningUnavailable):
        asyncio.run(meaning_search.meaning_hits(
            run_id, THEME, WideSearch(can_find=["meaning"], meaning_companies=["R"]), registry=VECTOR_REPORTS, settings=standins[0], run_store=run_store))


def test_the_closest_passage_is_found_by_its_vector_not_by_its_place_in_the_report(standins, run_store, vectors):
    text = "\n\n".join(f"{word} " * 300 for word in ("shoe", "machine", "sun"))
    registry = Reports(Z=text)
    company = CompanyRef(company_id="Z", name="Z")
    run_id = create_theme_run(THEME, [company], standins[0], run_store, meaning_refs=[company])
    wide = WideSearch(can_find=["meaning"], meaning_companies=["Z"])
    asyncio.run(meaning_search.meaning_hits(run_id, THEME, wide, registry=registry, settings=standins[0], run_store=run_store))
    [row] = meaning_search._repo(standins[0].postgres_dsn).get(run_id)["scores"]
    from arp.extraction.field_graph import closest_evidence

    document = asyncio.run(registry.fetch_all(company))
    best = closest_evidence(document, meaning_search.query_text(THEME.activities[0]), standins[0].model_copy(update={"evidence_max_chunks": 1}))
    assert len(best) == 1 and "machine" in best[0].text and "shoe" not in best[0].text and row["chunk_id"].startswith("chk_d_Z_")


def test_the_passages_by_vector_take_every_second_place_next_to_todays(standins, monkeypatch):
    today = [DocumentChunk(chunk_id=f"t{i}", doc_id="d", company_id="E", doc_type="annual_report", text="today", char_start=0, char_end=5) for i in range(3)]
    by_vector = [today[0].model_copy(update={"chunk_id": f"v{i}"}) for i in range(3)]
    monkeypatch.setattr(match_graph, "document_evidence", lambda docs, query, keywords, settings, explain, **kw: explain.update(scores={}) or (today if "Factory" in query else []))
    monkeypatch.setattr(match_graph, "closest_evidence", lambda *a, **kw: by_vector)
    state = dict(activity=THEME.activities[0], funnel_query=None, funnel_thresholds=None, documents=[], settings=standins[0], phrase_hits=False,
                 company=FIVE[4], small_models=False)
    ids = lambda chunks: [c.chunk_id for c in chunks]  # noqa: E731
    assert ids(match_graph._select_evidence(state | {"wide": WideSearch(meaning={"E": ["a1"]})})[0]) == ["v0", "t0", "v1", "t1", "v2", "t2"]
    assert ids(match_graph._select_evidence(state | {"wide": WideSearch(meaning={"E": ["other"]})})[0]) == ["t0", "t1", "t2"]
    assert ids(match_graph._select_evidence(state | {"wide": None})[0]) == ["t0", "t1", "t2"]


def test_the_small_models_do_not_widen_the_words_that_pick_the_passages(standins, monkeypatch):  # AC-59
    seen = []
    monkeypatch.setattr(match_graph, "document_evidence", lambda docs, query, keywords, settings, explain, **kw: seen.append(list(keywords)) or explain.update(scores={}) or [])
    plan = FunnelQuery(keywords=["robot", "prototype"], query="q", rerank_query="q", positives=["p"], extra_keywords=("welding cell",))
    thresholds = {"k1": 25, "k2": 6, "t_rerank": 1.5, "t_entail": 0.8}
    state = dict(activity=THEME.activities[0], funnel_query=plan, documents=[], settings=standins[0], phrase_hits=False, company=FIVE[0], wide=None)
    match_graph._select_evidence(state | {"funnel_thresholds": thresholds, "small_models": True})
    match_graph._select_evidence(state | {"funnel_thresholds": None, "small_models": False})
    match_graph._select_evidence(state | {"funnel_thresholds": thresholds, "small_models": False})
    first = seen[::2]  # each call asks twice: with the funnel's words, then with the plain search words
    assert first[0] == first[1] == ["robot", "cobot", "welding cell"] and first[2] == ["robot", "prototype"]


def test_a_reranker_that_gave_no_score_never_leaves_a_company_out_whatever_the_funnel_says():
    record = FunnelRecord(passed=False, rerank_max=None, entail_positive=0.0, best_passage="", best_doc_id="", passages_scored=0, thresholds={})
    assert match_graph._screened_out({"small_models": True, "funnel": record}) is False
    assert match_graph._screened_out({"small_models": True, "funnel": record.model_copy(update={"rerank_max": 0.0})}) is True
    assert match_graph._screened_out({"small_models": False, "funnel": record.model_copy(update={"rerank_max": 0.0})}) is False


# --- from the page to the vectors, and the failures -------------------------------------------------------------------------


def test_a_failure_while_the_reports_are_embedded_fails_the_run_and_stores_no_scores(standins, run_store, monkeypatch):
    texts = {"activities": True}

    def embed(rows):
        if texts["activities"] and all("Annual report" not in t for t in rows):
            return np.ones((len(rows), 3), dtype=np.float32)
        raise RuntimeError("the model broke on a report")

    monkeypatch.setattr(embeddings, "embed_texts", embed)
    run_id = create_theme_run(THEME, VECTOR_COMPANIES, standins[0], run_store, meaning_refs=VECTOR_COMPANIES)
    wide = WideSearch(must_match=["meaning"], meaning_companies=["R", "M", "S"])
    with pytest.raises(MeaningUnavailable):
        asyncio.run(meaning_search.meaning_hits(run_id, THEME, wide, registry=VECTOR_REPORTS, settings=standins[0], run_store=run_store))
    assert meaning_search._repo(standins[0].postgres_dsn).get(run_id) is None


def test_a_repeated_run_works_out_only_the_scores_that_are_missing(standins, run_store, vectors):
    class Away(Reports):
        async def fetch_all(self, company):
            if company.company_id == "M":
                raise OSError("the source is down")
            return await super().fetch_all(company)

    settings = standins[0]
    wide = WideSearch(can_find=["meaning"], meaning_top=25, meaning_companies=["R", "M", "S"])
    first = create_theme_run(THEME, VECTOR_COMPANIES, settings, run_store, meaning_refs=VECTOR_COMPANIES)
    hits = asyncio.run(meaning_search.meaning_hits(first, THEME, wide, registry=Away(**VECTOR_REPORTS.reports), settings=settings, run_store=run_store))
    assert sorted(hits) == ["R", "S"]
    vectors.clear()
    second = create_theme_run(THEME, VECTOR_COMPANIES, settings, run_store, meaning_refs=VECTOR_COMPANIES)
    again = asyncio.run(meaning_search.meaning_hits(
        second, THEME, wide.model_copy(update={"meaning_from": first}), registry=VECTOR_REPORTS, settings=settings, run_store=run_store))
    assert sorted(again) == ["M", "R", "S"]
    [embedded] = [t for t in vectors if "Annual report" in t]  # R and S were not embedded again: only the report that could not be fetched
    assert "machine" in embedded


def test_each_activity_has_its_own_ranking_and_the_closest_of_two_reports_counts(standins, run_store, vectors):
    theme = THEME.model_copy(update={"activities": [THEME.activities[0], THEME.activities[0].model_copy(update={
        "activity_id": "a2", "name": "Footwear", "in_scope_description": "Makes shoe soles.", "seed_keywords": ["shoe"]})]})
    registry = Reports(R="Annual report 2025. robot robot robot. machine.", S="Annual report 2025. shoe shoe shoe sole.")
    two = SourceTwo(registry)
    companies = [CompanyRef(company_id=c, name=c) for c in "RS"]
    run_id = create_theme_run(theme, companies, standins[0], run_store, meaning_refs=companies)
    wide = WideSearch(can_find=["meaning"], meaning_top=25, meaning_companies=["R", "S"])
    asyncio.run(meaning_search.meaning_hits(run_id, theme, wide, registry=two, settings=standins[0], run_store=run_store))
    rows = meaning_search._repo(standins[0].postgres_dsn).get(run_id)["scores"]
    by = {(r["company_id"], r["activity_id"]): r for r in rows}
    assert by["R", "a1"]["rank"] == 1 and by["S", "a1"]["rank"] == 2 and by["S", "a2"]["rank"] == 1 and by["R", "a2"]["rank"] == 2
    assert len(rows) == 4
    assert by["R", "a1"]["score"] > 0.2  # the score of the report that holds the activity, not of the weak one (about 0.01)


class SourceTwo:
    """Each company has two reports: the one of the Reports and a weak one that holds no word the activities share."""

    def __init__(self, registry: Reports) -> None:
        self.registry = registry

    async def fetch_all(self, company):
        [main] = await self.registry.fetch_all(company)
        return [main, main.model_copy(update={"doc_id": f"{main.doc_id}_weak", "full_text": "Annual report 2024. zzzz qqqq xxxx."})]

    def unread_error(self, company):
        return None


def test_the_search_words_come_before_the_meaning_when_both_must_match(standins, run_store):
    two = FIVE[:2]
    scores_of(standins, {"A": 0.95, "B": 0.9})
    run_id = run_with(standins, run_store, wide(must_match=["meaning"], meaning_top=25, meaning_companies=["A", "B"]), companies=two, registry=REPORTS)
    assert statuses(run_store, run_id) == {"A": "selected", "B": "no_search_word"}  # B is a hit by meaning, but it has no search word
    ids = ["A", "B", *(c.company_id for c in EXTRA)]
    scores_of(standins, {"A": 0.1, "B": 0.99} | {c.company_id: 0.5 for c in EXTRA})  # A is the 27th of 27
    again = run_with(standins, run_store, wide(must_match=["meaning"], meaning_top=25, meaning_companies=ids), companies=two, registry=REPORTS)
    assert statuses(run_store, again) == {"A": "no_similar_meaning", "B": "no_search_word"}


def test_an_old_filing_is_not_ranked_and_the_company_has_no_score(standins, run_store, vectors):
    from arp.ingestion.edgar import ARCHIVES_PREFIX

    class Old(Reports):
        async def fetch_all(self, company):
            documents = await super().fetch_all(company)
            if company.company_id == "M":
                return [d.model_copy(update={"source_url": f"{ARCHIVES_PREFIX}1/x.htm", "published_at": "2001-01-01"}) for d in documents]
            return documents

    run_id = create_theme_run(THEME, VECTOR_COMPANIES, standins[0], run_store, meaning_refs=VECTOR_COMPANIES)
    wide_search = WideSearch(can_find=["meaning"], meaning_top=25, meaning_companies=["R", "M", "S"])
    asyncio.run(meaning_search.meaning_hits(run_id, THEME, wide_search, registry=Old(**VECTOR_REPORTS.reports), settings=standins[0], run_store=run_store))
    assert [r["company_id"] for r in meaning_search._repo(standins[0].postgres_dsn).get(run_id)["scores"]] == ["R", "S"]
    assert not [t for t in vectors if "machine tools" in t]  # its report was not even embedded


def test_the_page_hands_the_companies_to_rank_to_the_run_and_a_repeat_names_the_run_it_repeats(robots):
    listed = choose(robots, search_words=False, can_find=["meaning"], regions=["Europe"])
    expected = [r["company_id"] for r in listed["rows"] if r["filing"]]
    assert expected and len(expected) < 6  # the companies of North America are left out by the filter
    first = robots.call("POST", f"{at(robots.state)}/run", {"company_ids": ["A"]}, 201)
    dsn = robots.dsn
    assert robots.runs.load_manifest(first["run_id"]).params["meaning_companies"] == expected
    assert [c.company_id for c in meaning_search.saved_companies(dsn, first["run_id"])] == expected
    JobManager(robots.runs).finish_run(first["run_id"])
    again = robots.call("POST", f"{at(robots.state)}/run", {"company_ids": ["A"], "retry": True}, 201)
    params = robots.runs.load_manifest(again["run_id"]).params
    assert (params["meaning_from"], params["meaning_companies"]) == (first["run_id"], expected)
    assert [c.company_id for c in meaning_search.saved_companies(dsn, again["run_id"])] == expected
