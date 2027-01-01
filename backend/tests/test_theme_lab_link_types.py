"""Spec theme-lab-link-types, slice 1: the call that names how a company is linked to a theme, the choice of links that count, and what follows from it
in the ratings, the stages, the export and the golden command. Real Postgres; the model is a stand-in, never a paid one."""

from __future__ import annotations

import asyncio
import csv
import importlib.util
import io
import json
from pathlib import Path

import pytest
from fastapi import HTTPException
from typer.testing import CliRunner

from arp.api.routers import themes
from arp.api.routers.themes import RunRequest
from arp.cli.golden_set import golden_set_app
from arp.domains.rd_lab.theme_builder.links_golden import load_cases, run_links
from arp.ingestion.registry import DocumentSourceRegistry
from arp.job_runtime.job_manager import JobManager
from arp.llm.factory import build_llm_client
from arp.platform.llm.base import LLMUsage
from arp.research import pipeline
from arp.research.company_links import CompanyLinksDraft, Link, StoredLinks, _proven, link_passages, read_passages
from arp.research.pipeline import create_theme_run, execute_theme_run
from arp.research.reading_schemas import build_company_link_schema
from arp.research.risk_mode import build_risk_theme
from arp.schemas.common import CompanyRef, DocType, DocumentChunk, SourceDocument
from arp.schemas.thematic import ActivityDefinition, CompanyMatch, EvidenceRef, ExposureEstimate, MatchVerdict, ThemeDefinition
from tests.test_company_reading import TEXT, THEME, calls, doc, standins  # noqa: F401  (fixture)
from tests.test_theme_builder_api import BEN, at, env  # noqa: F401  (the fixture `six` needs it)
from tests.test_theme_lab_run_settings import _activity, _report, _settings, _Source, choose, six  # noqa: F401  (the fixture)

_SPEC = importlib.util.spec_from_file_location("e2e_theme_lab_seed", Path(__file__).parents[1] / "scripts" / "e2e_theme_lab_seed.py")
seed = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(seed)

pytestmark = pytest.mark.usefixtures("pg")
ACTIVITY = THEME.activities[0].activity_id
QUOTE = "Electrolyser sales were 71 million"




@pytest.fixture
def lab(six):  # noqa: F811  (the approved theme with an index of six companies)
    return six


@pytest.fixture
def stand(standins):  # noqa: F811  (the stand-in model: its settings, the writer of its answers and its folder)
    return standins


# --- the stored links and the choice -------------------------------------------------------------------------------


def link(kind: str, activity: str = "a1", *, found: bool = True) -> dict:
    found_in = {"title": "Report", "url": None} if found else None
    return {"type": kind, "activity_id": activity, "evidence": {"quote": f"We {kind} it.", "passage_id": "p", "found": found, "page": 3, "document": found_in}}


def stored(*links: dict) -> dict:
    return {"links": list(links)}


def entry(company: str, estimate: str, links: dict | None = None, **more) -> dict:
    """A seeded match: with `company_links` when `links` is given; every match has been read unless `evidence_status` says otherwise."""
    return {"company_id": company, "name": company, "exposure_estimate": estimate, "confidence": 0.8, "evidence_status": "selected", "quote": "We make it.",
            **({"company_links": links} if links is not None else {}), **more}


def the_four(lab, *more: dict) -> str:
    """A (include, High, makes), B (exclude, supplies), C (include, Low, uses) and D (exclude, links `[]`), as the spec names them."""
    matches = [entry("A", "pure_play", stored(link("makes"))), entry("B", "none", stored(link("supplies"))),
               entry("C", "minor", stored(link("uses"))), entry("D", "none", stored()), *more]
    return seed.seed_theme_run(lab.runs, lab.state["taxonomy_id"], matches)["run_id"]


def ratings(lab) -> dict[str, dict]:
    return {r["company_id"]: r for r in lab.call("GET", f"{at(lab.state)}/ratings")}


def apply(lab, **scope) -> None:
    choose(lab, **scope)
    lab.call("POST", f"{at(lab.state)}/companies/apply")


def correct(lab, company: str, tier: str, **more) -> None:
    lab.call("POST", f"{at(lab.state)}/ratings/{company}/correction", {"rating": tier, "reason": "Because", **more})


def tiers(lab) -> dict[str, str]:
    return {c: r["rating"] for c, r in ratings(lab).items()}


def test_the_four_are_rated_as_before_and_name_their_links(lab):  # AC-1
    the_four(lab)
    found = ratings(lab)
    assert {c: r["rating"] for c, r in found.items()} == {"A": "High", "B": "None", "C": "Low", "D": "None"}
    assert [(x["type"], x["source"]["quote"]) for x in found["A"]["links"]] == [("makes", "We makes it.")] and found["D"]["links"] == []
    assert not any(r["left_out_by_link"] for r in found.values())


def test_a_type_that_was_not_chosen_leaves_a_company_out_only_once_applied(lab):  # AC-2, AC-3, AC-6, AC-7, AC-19
    the_four(lab)
    choose(lab, links=["makes"])
    assert tiers(lab) == {"A": "High", "B": "None", "C": "Low", "D": "None"}
    assert lab.call("GET", f"{at(lab.state)}/companies")["filters_changed"] is True
    lab.call("POST", f"{at(lab.state)}/companies/apply")
    found = ratings(lab)
    assert (found["C"]["rating"], found["C"]["verdict"], found["C"]["left_out_by_link"]) == ("None", "exclude", True)
    assert (found["A"]["rating"], found["A"]["left_out_by_link"]) == ("High", False)
    [stage] = [c for c in lab.call("GET", f"{at(lab.state)}/stages")["companies"] if c["company_id"] == "C"]
    assert (stage["stopped_at"], stage["reason"], stage["detail"]) == ("theme", "link", "Runs it. You did not choose this type of link.")


def test_a_chosen_type_brings_an_excluded_company_in_as_unclear_and_taking_the_choice_off_brings_it_back(lab):  # AC-4, AC-5
    the_four(lab)
    apply(lab, links=["makes", "supplies"])
    found = ratings(lab)["B"]
    assert (found["verdict"], found["rating"], found["rationale"]) == ("include", "Unclear", "It counts because of its type of link: Supplies parts.")
    assert (found["activity"], found["source"]["quote"]) == ("a1", "We supplies it.")
    apply(lab)
    assert tiers(lab) == {"A": "High", "B": "None", "C": "Low", "D": "None"}


def test_a_level_a_person_chose_stands_and_one_taken_back_is_gone_for_good(lab):  # AC-8, AC-9, AC-10
    the_four(lab)
    correct(lab, "C", "Medium")
    apply(lab, links=["makes"])
    assert (ratings(lab)["C"]["rating"], ratings(lab)["C"]["left_out_by_link"]) == ("Medium", False)
    correct(lab, "C", "Low")  # back to the level it had
    apply(lab)
    correct(lab, "B", "Low")
    apply(lab, links=["makes", "supplies"])
    assert ratings(lab)["B"]["rating"] == "Low" and ratings(lab)["B"]["correction"]["before"] == "Unclear"
    correct(lab, "B", "Unclear")
    apply(lab)
    assert (ratings(lab)["B"]["rating"], ratings(lab)["B"]["correction"]) == ("None", None)


def test_a_correction_taken_back_before_the_choice_does_not_come_back_with_it(lab):  # AC-9
    the_four(lab)
    correct(lab, "C", "Medium")
    correct(lab, "C", "Low")
    apply(lab, links=["makes"])
    assert (ratings(lab)["C"]["rating"], ratings(lab)["C"]["correction"]) == ("None", None)


def test_an_unclear_company_stays_open_and_a_person_can_still_decide(lab):  # AC-11, AC-12
    the_four(lab, entry("E", "minor", stored(link("develops")), verdict="uncertain", flagged_for_review=True))
    apply(lab, links=["makes"])
    assert (ratings(lab)["E"]["decision"], ratings(lab)["E"]["left_out_by_link"]) == ("open", False)
    lab.call("POST", f"{at(lab.state)}/companies/E/assignment", {"decision": "belongs"})
    found = ratings(lab)["E"]
    assert (found["decision"], found["verdict"], found["rating"]) == ("belongs", "include", "Low")


def test_a_link_whose_quote_was_not_found_proves_nothing(lab):  # AC-13
    the_four(lab, entry("E", "pure_play", stored(link("makes", found=False))))
    apply(lab, links=["makes"])
    found = ratings(lab)["E"]
    assert (found["links"], found["rating"]) == ([], "None") and found["rationale"].endswith("No type of link was proven.")


def test_a_company_in_through_revenue_reported_stays_in_whatever_its_links_are(lab):  # AC-14
    plain = entry("E", "pure_play", evidence_status=None)
    second = entry("E", "none", stored(link("uses", "a2")), activity_id="a2")
    the_four(lab, plain, second)
    apply(lab, links=["makes"])
    assert (ratings(lab)["E"]["rating"], ratings(lab)["E"]["left_out_by_link"]) == ("High", False)


def test_the_links_of_a_company_come_in_the_order_of_the_types(lab):  # AC-15
    the_four(lab, entry("E", "pure_play", stored(link("uses"), link("makes"))))
    apply(lab, links=["makes"])
    found = ratings(lab)["E"]
    assert (found["rating"], [x["type"] for x in found["links"]]) == ("High", ["makes", "uses"])


def test_a_run_without_links_is_rated_as_before_whatever_is_chosen(lab):  # AC-16
    seed.seed_theme_run(lab.runs, lab.state["taxonomy_id"], [entry("A", "pure_play"), entry("B", "minor")])
    choose(lab, links=["makes"])
    assert lab.call("GET", f"{at(lab.state)}/companies")["filters_changed"] is False  # nothing would change
    lab.call("POST", f"{at(lab.state)}/companies/apply")
    found = ratings(lab)
    assert (found["A"]["rating"], found["B"]["rating"], found["A"]["links"], found["B"]["left_out_by_link"]) == ("High", "Low", None, False)


def test_no_type_chosen_at_all_is_refused(lab):  # AC-17
    lab.call("PUT", f"{at(lab.state)}/companies", {"source_id": "index:H2", "links": []}, 422)


def test_a_submitted_list_cannot_be_changed_by_a_choice_of_links(lab):  # AC-18
    the_four(lab)
    lab.call("POST", f"{at(lab.state)}/ratings-submit")
    choose(lab, links=["makes"])
    assert "wait for approval" in lab.call("POST", f"{at(lab.state)}/companies/apply", status=409)["detail"]
    assert tiers(lab) == {"A": "High", "B": "None", "C": "Low", "D": "None"}


def test_the_export_ends_with_the_links_that_were_proven_and_leaves_them_out_when_public_and_non_public(lab):  # AC-20, AC-21
    the_four(lab)
    apply(lab, links=["makes", "supplies"])
    correct(lab, "B", "Low", non_public=True)
    lab.call("POST", f"{at(lab.state)}/ratings-submit")
    lab.user = BEN
    lab.judge(lab.state, "ratings-approve")

    def rows(audience: str) -> dict[str, dict]:
        shown = lab.call("POST", f"{at(lab.state)}/export", {"audience": audience})["csv"]
        return {r["company_id"]: r for r in csv.DictReader(io.StringIO(shown))}

    internal = rows("internal")
    assert list(internal["A"])[-2:] == ["links", "kind"] and internal["A"]["links"] == "Makes it" and "C" not in internal
    assert internal["B"]["links"] == "Supplies parts" and rows("public")["B"]["links"] == ""


def test_a_profile_keeps_the_choice_and_whether_the_type_is_read(lab):  # AC-22
    choose(lab, links=["makes"], link_types=False)
    lab.call("POST", f"{at(lab.state)}/save-profile", {"name": "Makers"})
    other = lab.approved_theme()
    scope = lab.call("POST", f"{at(other)}/use-profile", {"name": "Makers"})["scope"]
    assert (scope["links"], scope["link_types"]) == (["makes"], False)


def test_the_state_the_run_and_all_themes_follow_the_applied_choice(lab):  # the answers that show a rating must agree with Results
    the_four(lab)
    before = (lab.call("GET", at(lab.state))["ratings"]["rated"], lab.call("GET", "/themes")[0]["ratings"]["rated"])
    apply(lab, links=["makes"])
    shown = lab.call("GET", f"{at(lab.state)}/run")["rows"]
    after = (lab.call("GET", at(lab.state))["ratings"]["rated"], lab.call("GET", "/themes")[0]["ratings"]["rated"])
    assert (before, after) == ((2, 2), (1, 1))  # A and C rated; with `makes` only A
    assert {r["company_id"]: r["rating"] for r in shown} == {"A": "High", "B": "None", "C": "None", "D": "None"}


def test_only_the_chosen_types_are_named_and_the_links_follow_the_activities(lab):  # AC-4, AC-15
    two = [entry("E", "none", stored(link("supplies"), link("uses")), activity_id="a1"),
           entry("E", "none", activity_id="a2")]
    both = [entry("F", "pure_play", stored(link("makes", "a2"), link("makes", "a1")), activity_id="a1"), entry("F", "pure_play", activity_id="a2")]
    the_four(lab, *two, *both)
    apply(lab, links=["makes", "supplies"])
    assert ratings(lab)["E"]["rationale"].endswith("It counts because of its type of link: Supplies parts.")
    assert [x["activity"] for x in ratings(lab)["F"]["links"]] == ["a1", "a2"]


def test_two_reports_of_a_company_both_count_for_a_quote(stand):  # a company's matches can come from several reports
    settings = stand[0]
    reports = {"a": "Alpha annual report. Nothing else here.", "b": "Beta annual report. We make electrolysers for plants."}
    documents = {k: SourceDocument(doc_id=k, company_id="x", doc_type=DocType.ANNUAL_REPORT, title=k, full_text=v) for k, v in reports.items()}
    passages = [DocumentChunk(chunk_id=f"{k}1", doc_id=k, company_id="x", doc_type=DocType.ANNUAL_REPORT, text=v, char_start=0, char_end=len(v)) for k, v in reports.items()]
    for named in ("a1", "b1", "zzz"):
        draft = CompanyLinksDraft(links=[Link(type="makes", activity_id=ACTIVITY, evidence={"quote": "We make electrolysers for plants.", "passage_id": named})])
        [found] = _proven(draft, THEME, passages, documents, settings.grounding_fuzzy_threshold).links
        assert (found.evidence.found, found.evidence.document.title) == (True, "annual_report"), named


async def test_the_cost_of_the_call_is_part_of_the_cost_of_the_company(pg, fake_llm, monkeypatch):
    theme = ThemeDefinition(name="T", description="", activities=[_activity()])
    match = CompanyMatch(company_id="c1", name="Acme", activity_id=theme.activities[0].activity_id, activity_name="A", verdict=MatchVerdict.INCLUDE,
                         exposure_estimate=ExposureEstimate.MINOR, confidence=0.9, adjudicator_rationale="r", evidence_status="selected")

    async def matched(*_args, **_kwargs):
        return match, [LLMUsage(input_tokens=1000, model="m")]

    async def read(*_args, **_kwargs):
        return StoredLinks(), [LLMUsage(input_tokens=2000, model="m")]

    monkeypatch.setattr(pipeline, "match_company_activity", matched)
    monkeypatch.setattr(pipeline, "read_links", read)
    registry = DocumentSourceRegistry([_Source([_report("hydrogen")])])
    result = await pipeline._match_company(CompanyRef(company_id="c1", name="Acme"), theme, registry=registry, llm=fake_llm({}), settings=_settings(), link_types=True)
    assert result.usage.input_tokens == 3000 and result.links is not None


# --- the run -----------------------------------------------------------------------------------------------------------


def test_a_run_settings_say_whether_the_type_of_link_was_read_and_a_retry_keeps_it(lab):  # AC-28, AC-35
    seed.seed_theme_run(lab.runs, lab.state["taxonomy_id"], [entry("A", "pure_play")])
    assert lab.call("GET", f"{at(lab.state)}/run")["settings"]["link_types"] is False  # a run from before
    choose(lab)
    first = lab.call("POST", f"{at(lab.state)}/run", {"company_ids": ["A"]}, 201)
    assert first["settings"]["link_types"] is True
    JobManager(lab.runs).finish_run(first["run_id"])
    choose(lab, link_types=False)
    again = lab.call("POST", f"{at(lab.state)}/run", {"company_ids": ["A"], "retry": True}, 201)
    assert again["settings"]["link_types"] is True


def test_the_type_of_link_does_not_work_with_a_budget():  # AC-32
    request = RunRequest(theme=THEME.model_dump(mode="json"), link_types=True, deep_check_budget=5)
    with pytest.raises(HTTPException) as refused:
        themes._refuse_budget_with_reading(request)
    assert (refused.value.status_code, refused.value.detail) == (400, "The type of link does not work with a deep-check or field-request budget.")


# --- the passages and the call -------------------------------------------------------------------------------------------


def passages_of(count: int, *, verdicts: list[str]) -> tuple[list[CompanyMatch], dict[str, SourceDocument]]:
    text = "".join(f"[{n:03}] passage number {n} of the report. " for n in range(count * len(verdicts)))
    documents = {"d": SourceDocument(doc_id="d", company_id="x", doc_type=DocType.ANNUAL_REPORT, title="d", full_text=text)}
    width = len(text) // (count * len(verdicts))
    matches = []
    for number, verdict in enumerate(verdicts):
        refs = [EvidenceRef(chunk_id=f"a{number}-{rank}", doc_id="d", rank=rank, char_start=(number * count + rank - 1) * width, char_end=(number * count + rank) * width)
                for rank in range(count, 0, -1)]  # stored out of order on purpose
        matches.append(CompanyMatch(
            company_id="x", name="X", activity_id=f"a{number}", activity_name=f"Activity {number}", verdict=MatchVerdict(verdict), exposure_estimate=ExposureEstimate.MINOR,
            confidence=0.8, adjudicator_rationale="r", evidence_status="selected", evidence=refs))
    return matches, documents


def test_sixty_passages_go_to_the_call_first_those_of_the_activity_that_includes_the_company():  # AC-31
    matches, documents = passages_of(12, verdicts=["exclude"] * 5 + ["include"])
    chosen = link_passages(matches, documents)
    assert len(chosen) == 60
    assert [p.chunk_id for p in chosen[:12]] == [f"a5-{rank}" for rank in range(1, 13)]  # all 12 of the sixth, best first
    assert {p.chunk_id for p in chosen} >= {f"a5-{rank}" for rank in range(1, 13)}
    assert chosen[0].text == documents["d"].full_text[chosen[0].char_start:chosen[0].char_end]


def test_a_match_without_passages_or_a_report_text_gives_the_call_nothing_to_read():
    matches, documents = passages_of(2, verdicts=["include"])
    assert link_passages([matches[0].model_copy(update={"evidence_status": "no_search_word"})], documents) == []
    assert link_passages(matches, {}) == []


class Companies:
    """Each company has its own report."""

    def __init__(self, **reports: str) -> None:
        self.reports = reports

    async def fetch_all(self, company):
        return [doc(f"d_{company.company_id}", self.reports[company.company_id], language="en")] if self.reports.get(company.company_id) else []

    def unread_error(self, company):
        return None


def go(stand, run_store, registry, companies, *, theme=THEME, link_types=True) -> str:
    settings, _, _ = stand
    run_id = create_theme_run(theme, companies, settings, run_store, link_types=link_types, search_words=True)
    llm = build_llm_client(settings)
    asyncio.run(execute_theme_run(run_id, theme, companies, llm=llm, verifier_llm=llm, registry=registry, settings=settings, run_store=run_store))
    return run_id


def answer(stand, *links: dict) -> None:
    stand[1]("CompanyLinksDraft", {"links": list(links)})


def says(kind="makes", activity=ACTIVITY, quote=QUOTE) -> dict:
    return {"type": kind, "activity_id": activity, "evidence": {"quote": quote, "passage_id": "x"}}


def test_the_call_names_a_link_for_the_company_that_has_passages_only(stand, run_store):  # AC-24, AC-25, AC-30, AC-35
    answer(stand, says())
    refs = [CompanyRef(company_id="no", name="No Words"), CompanyRef(company_id="yes", name="Yes Co")]
    registry = Companies(no="Annual report 2025\nNothing about the theme here.", yes=TEXT)
    run_id = go(stand, run_store, registry, refs)
    assert len(calls(stand[2], "CompanyLinksDraft")) == 1
    rows = {r["_key"]: r for r in run_store.read_results(run_id)}
    assert "company_links" not in rows["no"] and rows["yes"]["company_links"]["links"][0]["evidence"] | {"passage_id": "-"} == {
        "quote": QUOTE, "passage_id": "-", "found": True, "page": None, "document": {"title": "annual_report", "url": None}}
    assert run_store.load_manifest(run_id).params["link_types"] is True


def test_without_the_type_of_link_no_call_is_made_and_nothing_is_stored(stand, run_store):  # AC-25
    answer(stand, says())
    run_id = go(stand, run_store, Companies(yes=TEXT), [CompanyRef(company_id="yes", name="Yes Co")], link_types=False)
    assert calls(stand[2], "CompanyLinksDraft") == [] and "company_links" not in run_store.read_results(run_id)[0]
    assert run_store.load_manifest(run_id).params.get("link_types") is False


def test_a_run_reads_no_type_of_link_for_a_risk_theme(stand, run_store):  # AC-30
    theme = build_risk_theme("Water scarcity", ["electrolysers"])
    run_id = go(stand, run_store, Companies(yes=TEXT), [CompanyRef(company_id="yes", name="Yes Co")], theme=theme)
    assert calls(stand[2], "CompanyLinksDraft") == [] and "company_links" not in run_store.read_results(run_id)[0]


def test_the_three_matching_calls_are_the_same_with_and_without_the_type_of_link(stand, run_store):  # AC-23
    answer(stand, says())
    refs = [CompanyRef(company_id="yes", name="Yes Co")]
    go(stand, run_store, Companies(yes=TEXT), refs, link_types=False)
    without = [(c["name"], c["system"], c["prompt"]) for c in map(json.loads, (stand[2] / "calls.jsonl").read_text().splitlines()) if c["name"] != "CompanyLinksDraft"]
    (stand[2] / "calls.jsonl").unlink()
    go(stand, run_store, Companies(yes=TEXT), refs, link_types=True)
    with_links = [(c["name"], c["system"], c["prompt"]) for c in map(json.loads, (stand[2] / "calls.jsonl").read_text().splitlines()) if c["name"] != "CompanyLinksDraft"]
    assert with_links == without and len(without) >= 3


def test_a_link_to_an_activity_the_theme_does_not_have_is_dropped(stand, run_store):  # AC-27
    answer(stand, says(activity="nowhere"), says("supplies"))
    [row] = run_store.read_results(go(stand, run_store, Companies(yes=TEXT), [CompanyRef(company_id="yes", name="Yes Co")]))
    assert [x["type"] for x in row["company_links"]["links"]] == ["supplies"]


def test_a_quote_that_stands_in_no_passage_is_stored_as_not_found(stand, run_store):
    answer(stand, says(quote="Tariffs ruined everything."))
    [row] = run_store.read_results(go(stand, run_store, Companies(yes=TEXT), [CompanyRef(company_id="yes", name="Yes Co")]))
    [found] = row["company_links"]["links"]
    assert found["evidence"]["found"] is False and found["evidence"]["document"] is None


def test_a_failed_call_fails_the_company_and_the_run_goes_on(stand, run_store):  # AC-26
    stand[1]("CompanyLinksDraft", {"links": [{"type": "invented", "activity_id": ACTIVITY, "evidence": {"quote": "q", "passage_id": "x"}}]})  # does not fit the model
    run_id = go(stand, run_store, Companies(yes=TEXT), [CompanyRef(company_id="yes", name="Yes Co")])
    assert [e["key"] for e in run_store.read_errors(run_id)] == ["yes"] and run_store.read_results(run_id) == []


def test_a_continued_run_reads_the_type_of_link_of_the_companies_it_had_not_reached(stand, run_store):  # AC-29
    answer(stand, says())
    refs = [CompanyRef(company_id=c, name=c.upper()) for c in ("x", "y")]
    registry = Companies(x=TEXT, y=TEXT)
    run_id = create_theme_run(THEME, refs, stand[0], run_store, link_types=True, search_words=True)
    llm = build_llm_client(stand[0])
    asyncio.run(execute_theme_run(run_id, THEME, refs[:1], llm=llm, verifier_llm=llm, registry=registry, settings=stand[0], run_store=run_store))
    assert len(run_store.read_results(run_id)) == 1
    asyncio.run(execute_theme_run(run_id, THEME, refs, llm=llm, verifier_llm=llm, registry=registry, settings=stand[0], run_store=run_store))
    assert ["company_links" in r for r in run_store.read_results(run_id)] == [True, True]


def test_the_call_prompt_names_the_activities_the_types_and_the_passages(stand):
    settings, _, root = stand
    matches, documents = passages_of(2, verdicts=["include"])
    theme = ThemeDefinition(name="Hydrogen", description="Water splitting.", activities=[ActivityDefinition(
        activity_id="a0", name="Electrolysers", in_scope_description="Makes electrolysers.", out_of_scope_description="Sells gas.")])
    stand[1]("CompanyLinksDraft", {"links": []})
    stored_links, usage = asyncio.run(read_passages(theme, "X", link_passages(matches, documents), documents, schema=build_company_link_schema(), llm=build_llm_client(settings), settings=settings))
    [call] = calls(root, "CompanyLinksDraft")
    assert stored_links.links == [] and len(usage) == 1
    assert "- a0: Electrolysers. Makes electrolysers." in call["system"] and "develops (Develops it)" in call["system"] and "Company: X" in call["prompt"]
    for rule in ("is `uses`, not `develops`", "abandoned, divested or written off is no link", "stays `develops`", "keeps `makes`, also after a write-down", "name neither `develops` nor `holds`", "is no partnership"):  # the rules added after run 1 of the labelled set
        assert rule in call["system"]
    assert CompanyLinksDraft.model_validate({"links": []}).links == []


# --- the golden command --------------------------------------------------------------------------------------------------


def cases_file(tmp_path: Path, wrong: bool) -> Path:
    cases = [{
        "company": f"Company {n}", "theme": {"theme_id": "t", "name": "Hydrogen", "description": "Water splitting.", "kind": "activity",
                                             "activities": [{"activity_id": ACTIVITY, "name": "Electrolysers", "in_scope_description": "Makes electrolysers.", "out_of_scope_description": "Sells gas."}]},
        "passages": [{"passage_id": "p1", "text": f"{QUOTE}.", "page": 1}], "types": ["makes"] if n or not wrong else ["uses"]} for n in range(2)]
    path = tmp_path / "cases.json"
    path.write_text(json.dumps(cases))
    return path


@pytest.mark.parametrize(("wrong", "exit_code"), [(False, 0), (True, 1)])
def test_the_golden_command_scores_the_share_of_companies_with_exactly_the_right_types(stand, tmp_path, monkeypatch, wrong, exit_code):  # AC-36 (made-up file, stand-in)
    settings, write, root = stand
    write("CompanyLinksDraft", {"links": [{"type": "makes", "activity_id": ACTIVITY, "evidence": {"quote": QUOTE, "passage_id": "p1"}}]})
    monkeypatch.setenv("ARP_STANDINS_DIR", str(root))
    report = asyncio.run(run_links(load_cases(cases_file(tmp_path, wrong)), build_llm_client(settings), settings))
    assert report.score == (0.5 if wrong else 1.0)
    result = CliRunner().invoke(golden_set_app, ["links", "--cases", str(cases_file(tmp_path, wrong)), "--min-score", "0.9"])
    assert result.exit_code == exit_code, result.output
