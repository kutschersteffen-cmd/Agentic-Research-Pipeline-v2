"""Non-involvement verdict, slice 1: a whole collection against the database, with a stand-in for the language model."""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from datetime import date
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from arp import models as local_models
from arp.api.auth import Principal, current_user
from arp.api.main import app
from arp.config import get_settings
from arp.db import models as m
from arp.db.companies import ensure_universe_company
from arp.db.index_state import mark_current
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.observation_types import CitationIn
from arp.db.observations import record
from arp.db.session import transaction
from arp.domains.argus.involvement import collect as involvement
from arp.domains.argus.involvement import reading
from arp.domains.argus.involvement.model import Evidence
from arp.domains.argus.involvement.schema import build_involvement_schema
from arp.job_runtime.jobs import enqueue, run_now
from arp.platform.llm.base import LLMUsage
from arp.retrieval import sections as sec
from arp.retrieval.index import index_documents, index_registry
from arp.retrieval.section_search import SearchSectionsRequest, count_sections, search_sections
from arp.runtime import job_handlers
from arp.runtime.container import wire
from arp.schemas.common import SourceDocument
from arp.storage.document_store import DocumentContentStore
from tests.test_document_sections import WordTokenizer
from tests.test_segment_revenue_api import _facts, _obs

A_TEXT = "Segment A makes steel tubes for pipelines."
B_TEXT = "Segment B sells roof tiles."
OTHER_TEXT = "Other revenue of segment A was 40."
REPORT = f"# Segment information\nReportable segments are described here. {A_TEXT} {B_TEXT} {OTHER_TEXT}\n"
PROFILE = "Acme makes steel tubes and roof tiles."


class StandIn:
    """Answers each of the three calls with a function of its prompt; raises what a function raises."""

    def __init__(self):
        self.segments = lambda prompt: reading.SegmentsDraft(
            segments=[reading.SegmentText(number=1, quote=A_TEXT), reading.SegmentText(number=2, quote=B_TEXT)],
            others=[reading.OtherAmount(segment_number=1, value=40, unit="EUR", quote=OTHER_TEXT)])
        self.fits = lambda prompt: reading.FitDraft()
        self.sorts = lambda prompt: reading.SortDraft()

    async def complete_structured(self, *, system, prompt, output_model, **_):
        answer = {"SegmentsDraft": self.segments, "FitDraft": self.fits, "SortDraft": self.sorts}[output_model.__name__]
        return answer(prompt), LLMUsage()


class World:
    def __init__(self, dsn: str, llm: StandIn):
        self.dsn, self.llm, self.settings = dsn, llm, get_settings()
        self.store = DocumentContentStore(self.settings.document_store_dir, dsn=dsn)
        with transaction(dsn) as s:
            self.company: UUID = ensure_universe_company(s, "acme", name="Acme")

    def document(self, doc_id: str, body: str, title: str, doc_type: str = "annual_report") -> None:
        self.store.store(f"key_{doc_id}", key_kind="file_bytes", parser_version="pv1", source_suffix=".txt", byte_size=len(body),
                         text=body, page_breaks=[])
        self.store.register_document(doc_id=doc_id, company_id="acme", doc_type=doc_type, content_key=f"key_{doc_id}", title=title,
                                     local_path=None, source_url=None)
        with transaction(self.dsn) as s:
            s.get_one(m.Document, doc_id).published_at = date(2026, 3, 10)

    def index(self) -> None:
        index_registry(self.settings, self.store, companies=[self.company], embed=False)

    def publish(self, *rows: tuple[str, str, object]) -> None:
        """More facts of the run that published the segments."""
        with transaction(self.dsn) as s:
            record(s, [_obs(self.company, field, basis, value) for field, basis, value in rows])

    def profile(self) -> None:
        with transaction(self.dsn) as s:
            fact = _obs(self.company, "cp_business_description", "", 0)
            record(s, [replace(fact, value=PROFILE, canonical_value=None, citations=[CitationIn(doc_id="ar", page=3, quote="steel tubes and roof tiles")])])

    def collect(self) -> Evidence:
        asyncio.run(involvement.collect(self.company, involvement.Tools(self.settings, self.llm, self.store, build_involvement_schema())))
        return self.evidence()

    def evidence(self) -> Evidence:
        return Evidence.model_validate(JsonDocumentRepo(self.dsn, involvement.NAMESPACE).get(f"{self.company}:2025"))


@pytest.fixture
def world(pg, tmp_path, monkeypatch):
    for name, value in (("DOCUMENT_STORE_DIR", tmp_path / "store"), ("RUNS_DIR", tmp_path / "runs"), ("CACHE_DIR", tmp_path / "cache"),
                        ("JOBS_IN_PROCESS", "false"), ("STANDINS_DIR", tmp_path)):
        monkeypatch.setenv(f"ARP_{name}", str(value))
    get_settings.cache_clear()
    monkeypatch.setattr(sec, "_tokenizer", lambda: WordTokenizer())
    monkeypatch.setattr(local_models, "classify", lambda texts, labels, hypothesis: ([dict.fromkeys(labels, 0.1) for _ in texts], {}))
    wire()
    w = World(pg, StandIn())
    _facts(w.company, 1000, 880, 120)
    yield w
    get_settings.cache_clear()


def _items(evidence: Evidence, activity: str) -> list[tuple]:
    return [(i.kind, i.effect) for i in evidence.items if i.activity == activity]


def _search(evidence: Evidence, activity: str):
    return next(s for s in evidence.searches if s.activity == activity)


def test_a_collection_has_a_block_for_each_segment_other_amount_and_the_profile(world):  # AC-1
    world.document("ar", REPORT, "Annual report 2025")
    world.profile()
    evidence = world.collect()  # indexes the report it reads
    assert [(b.id, b.kind, b.segment, b.text, b.nace) for b in evidence.blocks] == [
        ("segment-1", "segment", "A", A_TEXT, ["35.11"]), ("segment-2", "segment", "B", B_TEXT, ["23.51"]),
        ("other-1", "other", "A", OTHER_TEXT, ["35.11"]), ("profile", "profile", None, PROFILE, ["23.51", "35.11"])]
    assert (evidence.blocks[0].source.doc_id, evidence.blocks[0].source.doc_year) == ("ar", 2025)
    assert evidence.blocks[3].source.model_dump() == {"doc_id": "ar", "doc_year": 2025, "page": 3}
    assert [b.amount and b.amount.value for b in evidence.blocks] == [880, 120, 40, None]
    assert evidence.group_revenue.value == 1000 and len(evidence.fits) == 4 * 22 and set(evidence.activity_hashes) == {f.activity for f in evidence.fits}
    assert {f.entailment for f in evidence.fits} == {0.1}


def test_a_stated_or_denied_activity_makes_an_item_with_its_quote(world):  # AC-2, AC-9
    world.document("ar", REPORT, "Annual report 2025")
    line = reading.FitLine
    world.llm.fits = lambda prompt: reading.FitDraft(fits=[
        line(block="segment-1", activity="oil", answer="stated", quote="steel tubes for pipelines"),
        line(block="segment-1", activity="gas", answer="stated", quote="we sell gas"),
        line(block="segment-2", activity="tobacco", answer="possible")])
    evidence = world.collect()
    answers = {(f.block, f.activity): f.answer for f in evidence.fits}
    assert [answers["segment-1", a] for a in ("oil", "gas")] == ["stated", "possible"] and answers["segment-2", "tobacco"] == "possible"
    assert [(i.activity, i.effect, i.quote, i.doc_id, i.doc_year) for i in evidence.items if i.kind == "fit"] == [
        ("oil", "for", "steel tubes for pipelines", "ar", 2025)]


def test_an_nli_contradiction_changes_nothing(world, monkeypatch):  # AC-9
    world.document("ar", REPORT, "Annual report 2025")
    monkeypatch.setattr(local_models, "classify", lambda texts, labels, hypothesis: ([dict.fromkeys(labels, 0.0) for _ in texts], {}))
    world.llm.fits = lambda prompt: reading.FitDraft(fits=[reading.FitLine(block="segment-2", activity="tobacco", answer="possible")])
    evidence = world.collect()
    fit = next(f for f in evidence.fits if (f.block, f.activity) == ("segment-2", "tobacco"))
    assert (fit.answer, fit.entailment) == ("possible", 0.0)
    assert not [i for i in evidence.items if i.effect == "against"]


def test_a_segment_without_a_grounded_description_is_unclear_for_every_activity(world):  # AC-3
    world.document("ar", REPORT, "Annual report 2025")
    world.llm.segments = lambda prompt: reading.SegmentsDraft(segments=[reading.SegmentText(number=1, quote="Segment A makes toys."),
                                                                        reading.SegmentText(number=2, quote=B_TEXT)])
    evidence = world.collect()
    assert evidence.blocks[0].text is None
    assert {f.answer for f in evidence.fits if f.block == "segment-1"} == {"unclear"}
    assert "unclear" not in {f.answer for f in evidence.fits if f.block == "segment-2"}


def test_without_the_local_models_the_entailment_is_missing(world, monkeypatch):  # AC-8
    def missing(*_):
        raise ModuleNotFoundError("transformers")

    monkeypatch.setattr(local_models, "classify", missing)
    world.document("ar", REPORT, "Annual report 2025")
    assert {f.entailment for f in world.collect().fits} == {None}


def test_a_search_that_finds_nothing_is_on_record(world):  # AC-10
    world.document("ar", REPORT, "Annual report 2025")
    world.document("p1", "Steel tubes won a prize.", "Press release 2025", "other")
    world.document("p2", "Roof tiles won a prize.", "Press release 2024", "other")
    world.index()
    found = _search(world.collect(), "gambling")
    assert "casinos" in found.words
    assert (found.documents, found.passages, found.search_complete) == (3, [], True)


def test_a_line_on_fossil_fuel_activities_is_found_for_coal_oil_and_gas(world):
    line = "Involvement in activities related to fossil fuel activities: N/A, Acme is not involved in these activities"
    world.document("ar", f"{REPORT}# Disclosure index\n{line}\n", "Annual report 2025")
    world.index()
    found = {s.activity for s in world.collect().searches if any(line in p.text for p in s.passages)}
    assert found == {"thermal_coal", "thermal_coal_trade", "oil", "oil_trade", "gas", "gas_trade", "unconventional_oil_gas"}


def _pages(n: int, sentence: str) -> str:
    """`n` passages that hold the sentence: each under its own heading, so each is its own chunk."""
    return "".join(f"# Part {i}\n{sentence} Number {i}.\n" for i in range(n))


def test_more_passages_than_are_read_leave_the_search_incomplete(world):  # AC-11
    world.document("ar", _pages(51, "We visited a casino."), "Annual report 2025")
    world.index()
    found = _search(world.collect(), "gambling")
    assert (len(found.passages), found.search_complete) == (50, False)


def test_fifty_passages_are_all_read(world):
    world.document("ar", _pages(50, "We visited a casino."), "Annual report 2025")
    world.index()
    found = _search(world.collect(), "gambling")
    assert (len(found.passages), found.search_complete) == (50, True)


def test_without_an_indexed_document_the_search_is_incomplete(world):  # AC-12
    evidence = world.collect()
    assert {(s.documents, s.search_complete) for s in evidence.searches} == {(0, False)}
    assert [b.text for b in evidence.blocks] == [None, None, None]


def test_without_the_annual_report_of_the_year_the_search_is_incomplete(world):
    world.document("old", REPORT, "Annual report 2024")
    world.index()
    assert _search(world.collect(), "gambling").search_complete is False


def test_older_documents_fill_the_places_left_and_do_not_make_it_incomplete(world):  # AC-70
    world.document("ar", _pages(10, "We visited a casino."), "Annual report 2025")
    world.document("old", _pages(60, "We visited a casino."), "Annual report 2023")
    world.index()
    found = _search(world.collect(), "gambling")
    assert found.search_complete is True
    assert [p.source.doc_year for p in found.passages] == [2025] * 10 + [2023] * 40


def _sort_all(sort: str, quote: str):
    return lambda prompt: reading.SortDraft(passages=[reading.SortLine(number=1, sort=sort, quote=quote)])


def test_a_sale_in_a_document_without_a_year_counts(world):
    world.document("page", "# Trade\nSince 2012 we sell lignite.\n", "Product page", "other")
    world.index()
    world.llm.sorts = _sort_all("sells", "we sell lignite")
    (item,) = [i for i in world.collect().items if i.activity == "thermal_coal"]
    assert (item.effect, item.doc_year) == ("for", None)


def test_reading_the_segments_leaves_the_report_in_the_search(world):
    """An extraction run read the report again and stored that reading, newer and cut short, under the folder's key."""
    world.document("ar", REPORT + "# Fun\nWe visited a casino.\n", "Annual report 2025")
    world.index()
    shorter = "# Segment information\nNothing of use.\n"
    world.store.store("key_ar", key_kind="file_bytes", parser_version="pv2", source_suffix=".txt", byte_size=1, text=shorter, page_breaks=[])
    run_reading = SourceDocument(doc_id="ar", company_id="acme", doc_type="annual_report", title="Annual report 2025", full_text=shorter,
                                 content_key="key_ar", parser_version="pv2")
    index_documents([run_reading], world.settings, embed=False)
    with transaction(world.dsn) as s:
        mark_current(s, "ar", "pv1")
    evidence = world.collect()
    assert [b.text for b in evidence.blocks[:2]] == [A_TEXT, B_TEXT]
    found = _search(evidence, "gambling")
    assert (found.documents, len(found.passages), found.search_complete) == (1, 1, True)


def test_each_segment_is_looked_up_by_its_name(world):
    """Many passages about segments in general do not push the description of one segment out."""
    tables = "".join(f"# Table {i}\nReportable segments, segment information, segment reporting, revenue by segment, other revenue {i}.\n" for i in range(40))
    description = "It manufactures products for customers in shipping."
    world.document("ar", f"{tables}# Business\n{description}\n", "Annual report 2025")
    prompts = []

    def answer(prompt):
        prompts.append(prompt)
        return reading.SegmentsDraft()

    world.llm.segments = answer
    world.collect()
    assert description in prompts[0]


def _prompt_of_segments(world) -> str:
    prompts = []

    def answer(prompt):
        prompts.append(prompt)
        return reading.SegmentsDraft()

    world.llm.segments = answer
    world.collect()
    return prompts[0]


def test_the_segment_note_is_read_by_its_heading(world):
    """Tables full of the words of the query rank before the note, whose own text has none of them."""
    tables = "".join(f"# Table {i}\nReportable segments, segment information, segment reporting, revenue by segment, other revenue {i}. A products, B customers.\n"
                     for i in range(40))
    note = "Steel pipes for ships are the core of our offer."
    chapter = "Roofs of every shape leave the plant."
    body = f"# 3. Reported segments\n{note}\n# B\n{chapter}\n"
    world.document("ar", f"{tables}{body}", "Annual report 2025")
    prompt = _prompt_of_segments(world)
    assert prompt.index(note) < prompt.index(chapter) < prompt.index("# Table")


@pytest.mark.parametrize(("heading", "name"), [
    ("2.1 Africa-Mediterranean-Western Asia", "Africa- \x07Mediterranean- \x07Western Asia"),  # a table broke the name into lines
    ("Supply &amp; Trading", "Supply & Trading"),
])
def test_a_heading_is_found_however_the_name_was_read(heading, name):
    text = f"# {heading}\nCement and concrete for the markets of the region.\n# Europe\nCement for homes.\n"
    report = SourceDocument(doc_id="ar", company_id="acme", doc_type="annual_report", title="Annual report 2025", full_text=text)
    (found,) = involvement._headed_sections(report, [name])
    assert "for the markets of the region" in found.text


def test_a_description_has_the_page_it_stands_on(world):
    first = "# Reported segments\nThe segments are set out below.\n"
    world.store.store("key_ar", key_kind="file_bytes", parser_version="pv1", source_suffix=".txt", byte_size=1,
                      text=f"{first}{A_TEXT} {B_TEXT}\n", page_breaks=[0, len(first)])
    world.store.register_document(doc_id="ar", company_id="acme", doc_type="annual_report", content_key="key_ar", title="Annual report 2025",
                                  local_path=None, source_url=None)
    assert [(b.text, b.source.page) for b in world.collect().blocks[:2]] == [(A_TEXT, 2), (B_TEXT, 2)]


def test_a_quote_that_only_names_the_segment_is_no_description(world):
    world.document("ar", f"# Segment information\nThe A business unit of the Group. {B_TEXT}\n", "Annual report 2025")
    world.llm.segments = lambda prompt: reading.SegmentsDraft(segments=[
        reading.SegmentText(number=1, quote="The A business unit of the Group"), reading.SegmentText(number=2, quote=B_TEXT)])
    evidence = world.collect()
    assert [b.text for b in evidence.blocks[:2]] == [None, B_TEXT]
    assert {f.answer for f in evidence.fits if f.block == "segment-1"} == {"unclear"}


_ROW = "| ESRS 2 SBM-1 | Involvement in activities related to tobacco | {} |"


@pytest.mark.parametrize(("text", "quote", "effect"), [
    (_ROW.format("not material"), "Involvement in activities related to tobacco | not material", "neutral"),
    (_ROW.format("not material"), "Involvement in activities related to tobacco", "neutral"),  # the row says it, the quote does not
    (_ROW.format("nicht wesentlich"), "related to tobacco", "neutral"),
    ("Our revenue from tobacco is not material.", "revenue from tobacco is not material", "open"),  # it may well have some
    ("Under ESRS 2 SBM-1, our revenue from tobacco is not material.", "our revenue from tobacco is not material", "open"),
    ("Under ESRS 2 SBM-1, our revenue from tobacco is not material.", "Under ESRS 2 SBM-1, our revenue from tobacco is not material", "open"),
    ("We have no material revenue from tobacco.", "We have no material revenue from tobacco", "open"),
    ("Sales of tobacco are negligible.", "Sales of tobacco are negligible", "open"),
    ("Mit Tabak (tobacco) erzielen wir keine wesentlichen Umsätze.", "erzielen wir keine wesentlichen Umsätze", "open"),
    ("We do not make tobacco. Biodiversity is not material.", "We do not make tobacco", "against"),
])
def test_not_material_is_no_denial_whatever_the_model_says(world, text, quote, effect):
    world.document("ar", f"# Index\n{text}\n", "Annual report 2025")
    world.index()
    world.llm.sorts = _sort_all("denied", quote)
    assert _items(world.collect(), "tobacco") == [("passage", effect)]


def test_not_material_in_a_description_is_no_denial(world):
    world.document("ar", REPORT.replace(B_TEXT, f"{B_TEXT} Tobacco is not material."), "Annual report 2025")
    world.llm.segments = lambda prompt: reading.SegmentsDraft(segments=[reading.SegmentText(number=2, quote=f"{B_TEXT} Tobacco is not material.")])
    world.llm.fits = lambda prompt: reading.FitDraft(fits=[reading.FitLine(block="segment-2", activity="tobacco", answer="denied", quote="Tobacco is not material")])
    fit = next(f for f in world.collect().fits if (f.block, f.activity) == ("segment-2", "tobacco"))
    assert fit.answer == "possible"


def test_own_use_is_neutral(world):  # AC-13
    world.document("ar", "# Energy\nOur own plant burns lignite.\n", "Annual report 2025")
    world.index()
    world.llm.sorts = _sort_all("own_use", "burns lignite")
    evidence = world.collect()
    assert _items(evidence, "thermal_coal") == [("passage", "neutral")]
    assert next(i for i in evidence.items if i.activity == "thermal_coal").quote == "burns lignite"


def test_a_sale_in_an_earlier_document_is_neutral(world):  # AC-16
    world.document("old", "# Trade\nWe sell lignite.\n", "Annual report 2023")
    world.index()
    world.llm.sorts = _sort_all("sells", "sell lignite")
    (item,) = [i for i in world.collect().items if i.activity == "thermal_coal"]
    assert (item.effect, item.doc_year) == ("neutral", 2023)


def test_an_item_carries_the_year_its_report_is_about(world):  # AC-71
    world.document("ar", "# Trade\nWe sell lignite.\n", "Annual report 2025")  # published on 2026-03-10
    world.index()
    world.llm.sorts = _sort_all("sells", "sell lignite")
    (item,) = [i for i in world.collect().items if i.activity == "thermal_coal"]
    assert (item.effect, item.doc_year, item.doc_id) == ("for", 2025, "ar")


@pytest.mark.parametrize("quote", ["we trade lignite", None])
def test_a_passage_without_a_valid_sort_is_open(world, quote):
    world.document("ar", "# Trade\nWe sell lignite.\n", "Annual report 2025")
    world.index()
    if quote:
        world.llm.sorts = _sort_all("denied", quote)
    assert _items(world.collect(), "thermal_coal") == [("passage", "open")]


def test_a_failed_sort_leaves_the_passages_open(world):
    def fails(prompt):
        raise RuntimeError("model down")

    world.document("ar", "# Trade\nWe sell lignite.\n", "Annual report 2025")
    world.index()
    world.llm.sorts = fails
    assert _items(world.collect(), "thermal_coal") == [("passage", "open")]


def test_published_revenue_makes_items(world):  # AC-14, AC-15, AC-69
    world.publish(*((field, f"activity:{activity}", value) for activity, value in (("oil_gas_production", 100), ("tobacco", 0), ("coal_power", 100))
                    for field in ("act_revenue_low", "act_revenue_high")))
    evidence = world.collect()
    assert sorted((i.activity, i.effect, i.share_high_pct, i.doc_year) for i in evidence.items) == [
        ("carbon_intensive_power", "for", 10, 2025), ("gas", "open", 10, 2025), ("oil", "open", 10, 2025),
        ("thermal_coal", "open", 10, 2025), ("tobacco", "against", 0, 2025), ("tobacco_trade", "neutral", 0, 2025)]


def test_a_new_collection_keeps_a_rejection(world):
    world.publish(("act_revenue_high", "activity:oil_gas_production", 100))
    world.collect()
    repo, key = JsonDocumentRepo(world.dsn, involvement.NAMESPACE), f"{world.company}:2025"
    repo.update(key, lambda e: {**e, "items": [{**i, "rejected_by": "u1" if i["activity"] == "oil" else None} for i in e["items"]]})
    assert {i.activity: i.rejected_by for i in world.collect().items} == {"oil": "u1", "gas": None}


# --- the job and the API --------------------------------------------------------------------------------------------


def _job(world) -> int:
    return enqueue(world.dsn, involvement.JOB, {"company_id": str(world.company), "settings": {}})


def _status(world, job_id: int) -> str:
    with transaction(world.dsn) as s:
        return s.execute(text("SELECT status FROM jobs WHERE id = :id"), {"id": job_id}).scalar_one()


def test_a_failed_fit_call_fails_the_job_and_leaves_the_evidence(world, monkeypatch):  # AC-20
    def fails(prompt):
        raise RuntimeError("model down")

    world.document("ar", REPORT, "Annual report 2025")
    monkeypatch.setattr(job_handlers, "build_llm_client", lambda settings: world.llm)
    first = _job(world)
    asyncio.run(run_now(world.settings, [first]))
    before = world.evidence()
    world.llm.fits = fails
    second = _job(world)
    asyncio.run(run_now(world.settings, [second]))
    assert (_status(world, first), _status(world, second)) == ("done", "failed")
    assert world.evidence() == before


def _post(world, role: str = "analyst", company: object = None):
    app.dependency_overrides[current_user] = lambda: Principal(user_id="u1", name="U", role=role)
    try:
        return TestClient(app).post(f"/api/companies/{company or world.company}/involvement/collect")
    finally:
        app.dependency_overrides.pop(current_user, None)


def test_a_second_request_while_one_runs_is_refused(world):  # AC-19
    assert _post(world).status_code == 202
    again = _post(world)
    assert (again.status_code, again.json()["detail"]) == (409, "Evidence is already being collected.")
    with transaction(world.dsn) as s:
        assert s.execute(text("SELECT count(*) FROM jobs WHERE kind = 'involvement_collect'")).scalar_one() == 1


def test_who_may_start_a_collection_and_for_which_company(world):  # AC-17, AC-18
    assert _post(world, "viewer").status_code == 403
    assert _post(world, company="ISIN:XX0000000000").status_code == 404
    with transaction(world.dsn) as s:
        bare = ensure_universe_company(s, "bare", name="Bare")
    refused = _post(world, company=bare)
    assert (refused.status_code, refused.json()["detail"]) == (409, "Extract revenue by segment first.")


# --- what must not change -------------------------------------------------------------------------------------------


def test_the_section_search_answers_as_before_and_can_count(world):  # AC-21
    world.document("ar", _pages(3, "We visited a casino."), "Annual report 2025")
    world.index()
    req = SearchSectionsRequest(query='"casino"', company_ids=[str(world.company)], limit=2)
    assert set(SearchSectionsRequest.model_json_schema()["properties"]) == {"query", "company_ids", "doc_types", "limit"}
    answer = json.loads(search_sections(req).model_dump_json())
    assert set(answer) == {"hits", "unmapped_ids", "match"} and (len(answer["hits"]), answer["match"], answer["unmapped_ids"]) == (2, "syntax", [])
    assert set(answer["hits"][0]) == {"chunk_id", "doc_id", "company_id", "doc_type", "section_id", "heading", "heading_path", "page", "text", "rank"}
    assert (count_sections(req), count_sections(req, select(m.Document.doc_id))) == (3, 0)
    assert count_sections(SearchSectionsRequest(query="casino visited")) == 3
    unknown = SearchSectionsRequest(query="casino", company_ids=["ISIN:XX0000000000"])
    assert count_sections(unknown) == 0 and search_sections(unknown).unmapped_ids == ["ISIN:XX0000000000"]


def test_the_ledger_of_a_company_does_not_know_about_the_evidence(world):  # AC-77
    def ledger() -> dict:
        return TestClient(app).get(f"/api/companies/{world.company}/ledger", params={"tab": "segments"}).json()

    before = ledger()
    assert before["content"]["fy"] == date(2025, 12, 31).year and "involvement" not in json.dumps(before)
    world.collect()
    assert ledger() == before
