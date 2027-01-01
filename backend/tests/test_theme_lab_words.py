"""Spec theme-lab-known-data, slice 2: words that stand apart, search words an analyst corrects, and 10 or 20 passages. Real Postgres; stand-in model."""

# ruff: noqa: F811  (the fixtures `standins` and `six` are imported and used as arguments)
from __future__ import annotations

import asyncio

import pytest

from arp.domains.rd_lab.theme_builder import companies as companies_module
from arp.domains.rd_lab.theme_builder import hits as hits_module
from arp.domains.rd_lab.theme_builder.companies import run_settings
from arp.job_runtime.job_manager import JobManager
from arp.llm.factory import build_llm_client
from arp.research.pipeline import create_theme_run, execute_theme_run
from arp.research.search_words import names_hold_word, prepared, words_not_found
from arp.research.wide_search import WideSearch
from arp.schemas.common import CompanyRef, RunManifest, SourceDocument
from arp.schemas.thematic import ActivityDefinition, ThemeDefinition
from tests.test_company_reading import standins  # noqa: F401  (fixture)
from tests.test_theme_builder_api import ANA, BEN, FORM, at, env  # noqa: F401  (the fixture)
from tests.test_theme_lab_known_data import known  # noqa: F401  (the fixture)
from tests.test_theme_lab_run_settings import INDEX, choose, six  # noqa: F401  (the fixture)
from tests.test_theme_lab_wide_search import Reports, statuses

pytestmark = pytest.mark.usefixtures("pg")

THEME = ThemeDefinition(name="Electrolysers", description="", activities=[ActivityDefinition(
    activity_id="a1", name="Electrolyser makers", in_scope_description="Builds electrolysers.", out_of_scope_description="Sells shoes.",
    seed_keywords=["electrolyser", "hydrogen generation"])])
APART = "Annual report 2025. We sell hydrogen-based energy generation systems for utilities."
COMPANY = [CompanyRef(company_id="T", name="Teledyne")]


def run(stand, run_store, *, near: bool) -> str:
    settings = stand[0]
    run_id = create_theme_run(THEME, COMPANY, settings, run_store, wide=WideSearch(near_words=near))
    llm = build_llm_client(settings)
    asyncio.run(execute_theme_run(run_id, THEME, COMPANY, llm=llm, verifier_llm=llm, registry=Reports(T=APART), settings=settings, run_store=run_store))
    return run_id


# --- words that stand apart --------------------------------------------------------------------------------------------------


def test_a_report_with_the_words_of_a_wording_a_little_apart_is_read_and_with_the_setting_off_it_is_not(standins, run_store):  # AC-39, AC-40
    assert statuses(run_store, run(standins, run_store, near=True))["T"] != "no_search_word"
    assert statuses(run_store, run(standins, run_store, near=False)) == {"T": "no_search_word"}


def holds(text: str, word: str = "hydrogen generation", *, near: bool = True) -> bool:
    return names_hold_word(prepared([text]), prepared([word]), near)


def test_the_words_of_a_wording_count_only_within_n_plus_3_words_of_each_other_in_any_order():  # AC-42, AC-43
    assert not holds("hydrogen is stored near the power plant for generation")
    assert holds("generation of green hydrogen") and holds("Hydrogen-based energy generation systems") and holds("hydrogen generation")
    assert not holds("generation of green hydrogen", near=False) and holds("hydrogen generation", near=False)
    assert holds("R&D of electrolyser stacks", "R&D stacks") and not holds("R and D of stacks", "R&D stacks")
    assert holds("one two hydrogen three four generation five", "hydrogen generation") and not holds("hydrogen one two three four generation", "hydrogen generation")
    assert holds("fuel cell stack costs fall", "stack cell fuel")  # three words: a window of six


def test_all_the_words_of_a_wording_are_needed_each_as_often_as_the_wording_has_it_and_a_lone_sign_is_no_word():  # AC-42
    assert not holds("We plan to go to the end of the market", "end to end") and holds("from end to end of the line", "end to end")
    assert not holds("sells to business customers", "business to business")
    assert holds("automation for food & beverage", "food & beverage automation") and holds("services for oil and gas", "oil & gas services")
    assert holds("U.S. made robots", "robots U.S.") and not holds("made in Europe", "robots U.S.")


def test_a_wording_with_a_word_that_is_not_in_the_text_is_not_looked_at_any_further(monkeypatch):
    from arp.research import search_words

    monkeypatch.setattr(search_words, "_matches", lambda *_: pytest.fail("the text was searched although a word is missing"))
    assert not search_words._near("we make electrolysers", "hydrogen generation")


def test_a_search_word_of_one_word_is_not_changed_by_the_setting():
    assert holds("Industrial robots", "robot", near=True) and holds("Industrial robots", "robot", near=False) and not holds("Robotics", "robot")


def test_a_report_that_holds_the_words_apart_is_found_by_the_words_check():
    document = SourceDocument(doc_id="d", company_id="T", doc_type="annual_report", title="r", full_text=APART, language="en")
    assert words_not_found([document], ["electrolyser", "hydrogen generation"], near=True) == []
    assert words_not_found([document], ["electrolyser", "hydrogen generation"], near=False) == ["electrolyser", "hydrogen generation"]


def test_a_segment_name_with_the_words_apart_is_a_hit_for_the_way_segments(monkeypatch):  # AC-44
    from uuid import uuid4

    company = uuid4()
    monkeypatch.setattr(hits_module, "segment_names", lambda _s, wanted: {company: ["Hydrogen and power generation"]})
    monkeypatch.setattr(hits_module, "_page_texts", lambda *_: {})
    monkeypatch.setattr(hits_module, "included_box_names", lambda *_a, **_k: {})
    refs = [CompanyRef(company_id="T", name="Teledyne")]
    found = {near: hits_module.index_hits(refs, {"T": company}, {}, [], [], {"a1": ["hydrogen generation"]}, near_words=near)["T"] for near in (True, False)}
    assert (found[True].segments, found[False].segments) == (["a1"], [])
    assert found[True].segment_names[0].text == "Hydrogen and power generation"


def test_a_run_from_before_used_no_words_apart_and_no_places():  # AC-45, AC-46
    used = run_settings(RunManifest(run_id="old", run_type="theme", params={"search_words": True}), 12)
    assert (used.near_words, used.find_in) == (False, [])


def test_the_setting_is_stored_with_the_run_and_a_retry_keeps_it(six):  # AC-41
    from arp.job_runtime.job_manager import JobManager

    choose(six, near_words=False)
    first = six.call("POST", f"{at(six.state)}/run", {"company_ids": ["A"]}, 201)
    assert first["settings"]["near_words"] is False
    JobManager(six.runs).finish_run(first["run_id"])
    assert choose(six)["scope"]["near_words"] is True  # the default
    again = six.call("POST", f"{at(six.state)}/run", {"company_ids": ["A"], "retry": True}, 201)
    assert again["settings"]["near_words"] is False


# --- the passages ----------------------------------------------------------------------------------------------------------------


def test_the_passages_are_6_10_12_20_or_24_and_12_by_default(six):  # AC-57, AC-58, AC-59
    assert choose(six)["scope"]["passages"] == 12
    six.call("PUT", f"{at(six.state)}/companies", {**INDEX, "passages": 11}, 422)
    for passages in (10, 20):
        assert choose(six, passages=passages)["scope"]["passages"] == passages
    started = six.call("POST", f"{at(six.state)}/run", {"company_ids": ["A"]}, 201)
    assert started["settings"]["passages"] == 20


# --- a person corrects the words of an activity -----------------------------------------------------------------------------------


def activity_box(env, state: dict) -> str:
    return env.boxes(state)["Electrolyser manufacturing"]["node_id"]


def put_words(env, state: dict, node_id: str, words: list[str], status: int = 200):
    return env.call("PUT", f"{at(state)}/boxes/{node_id}/words", {"words": words}, status)


def test_the_words_are_cleaned_and_the_box_keeps_its_status(env):  # AC-47, AC-49
    state = env.new_theme()
    node = activity_box(env, state)
    env.decide(state, "Electrolyser manufacturing", "approve")
    shown = put_words(env, state, node, [" robot ", "Robot", "", "cobot"])
    assert (shown["synonyms"], shown["status"], shown["node_id"]) == (["robot", "cobot"], "approved", node)
    assert env.boxes(state)["Electrolyser manufacturing"]["synonyms"] == ["robot", "cobot"]
    assert env.taxonomies.get(state["taxonomy_id"], state["version"]).theme.activities[0].seed_keywords == ["Electrolyser manufacturing", "robot", "cobot"]


def test_a_word_taken_out_does_not_come_back_when_the_next_version_is_approved(env):  # AC-48
    state = env.approved_theme()
    version = env.propose(env.call("POST", f"{at(state)}/versions", {"instruction": "More"}, 201))
    put_words(env, version, activity_box(env, version), ["cobot"])
    env.user = ANA
    env.call("POST", f"{at(version)}/submit")
    env.user = BEN
    env.judge(version, "approve")
    env.user = ANA
    approved = env.taxonomies.get(version["taxonomy_id"], version["version"])
    assert approved.theme.activities[0].seed_keywords == ["Electrolyser manufacturing", "cobot"]


def test_the_values_a_new_version_takes_over_have_its_words_of_the_activity(env):  # theme-lab-known-data AC-48
    state = env.approved_theme()
    version = env.propose(env.call("POST", f"{at(state)}/versions", {"instruction": "More"}, 201))
    put_words(env, version, activity_box(env, version), ["cobot"])
    env.user = ANA
    env.call("POST", f"{at(version)}/submit")
    env.user = BEN
    env.judge(version, "approve")
    env.user = ANA
    activity = env.taxonomies.get(version["taxonomy_id"], version["version"]).theme.activities[0]
    own = [f for f in env.call("GET", f"{at(version)}/schema-draft")["schema"]["fields"] if f["field_id"].startswith(f"{version['taxonomy_id']}_{activity.activity_id}_") and f["part_words"]]
    assert own and all("cobot" in f["part_words"] and "cobot" in f["seed_keywords"] for f in own)


def test_the_words_of_a_theme_that_cannot_be_changed_are_refused(env):  # AC-50, AC-51, AC-52, AC-53, AC-54
    state = env.new_theme()
    node = activity_box(env, state)
    assert put_words(env, state, "unknown", ["x"], 404)
    assert put_words(env, state, env.boxes(state)["Iridium"]["node_id"], ["x"], 422)["detail"] == "Only an activity has search words."
    env.decide(state, "Electrolyser manufacturing", "approve")
    for name in ("PEM electrolyser", "Iridium", "Green hydrogen"):
        env.decide(state, name, "approve")
    env.call("POST", f"{at(state)}/submit")
    assert put_words(env, state, node, ["x"], 409)["detail"] == "This theme waits for approval. Take it back before you change it."
    env.call("POST", f"{at(state)}/take-back")
    env.call("POST", f"{at(state)}/submit")
    env.user = BEN
    env.judge(state, "approve")
    env.user = ANA
    assert put_words(env, state, node, ["x"], 409)
    env.builder.change(state["taxonomy_id"], state["version"], lambda r: setattr(r.build, "state", "running"))
    draft = env.propose(env.call("POST", f"{at(state)}/versions", {"instruction": "More"}, 201))
    env.builder.change(draft["taxonomy_id"], draft["version"], lambda r: setattr(r.build, "state", "running"))
    assert put_words(env, draft, activity_box(env, draft), ["x"], 409)


def test_the_words_are_counted_after_they_are_cleaned(env):  # AC-55, AC-56
    state = env.new_theme()
    node = activity_box(env, state)
    assert len(put_words(env, state, node, [f"word{n}" for n in range(60)] + ["", "  ", "WORD1", " word2 "])["synonyms"]) == 60  # 64 given, 60 left
    assert put_words(env, state, node, [" " + "x" * 100 + "  "])["synonyms"] == ["x" * 100]


def two_activities(env) -> dict:
    return env.propose(env.call("POST", "/themes", {**FORM, "activities": [{"name": "Electrolyser manufacturing"}, {"name": "Stack manufacturing"}]}, 201))


def test_a_word_taken_out_leaves_the_words_of_the_other_activities_and_the_old_words_of_this_one(env):  # AC-48
    state = two_activities(env)
    first, second = (env.boxes(state)[name]["node_id"] for name in ("Electrolyser manufacturing", "Stack manufacturing"))
    put_words(env, state, first, ["old", "older"])
    put_words(env, state, second, ["stacked"])
    put_words(env, state, first, ["new"])
    words = {a.name: a.seed_keywords for a in env.taxonomies.get(state["taxonomy_id"], state["version"]).theme.activities}
    assert words == {"Electrolyser manufacturing": ["Electrolyser manufacturing", "new"], "Stack manufacturing": ["Stack manufacturing", "stacked"]}


def test_two_boxes_saved_at_the_same_moment_both_keep_their_new_words(env):  # AC-48
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from arp.domains.rd_lab.theme_builder.approval import set_words
    from arp.domains.rd_lab.theme_graph import load_taxonomy

    state = two_activities(env)
    names = ("Electrolyser manufacturing", "Stack manufacturing")
    ids = [env.boxes(state)[name]["node_id"] for name in names]
    taxonomy = load_taxonomy(env.taxonomies, state["taxonomy_id"], state["version"])
    for node in ids:
        set_words(env.taxonomies, env.builder, taxonomy, node, ["old"])
    for attempt in range(6):
        barrier = Barrier(2)

        def save(node: str, word: str, together: Barrier) -> None:
            together.wait()
            set_words(env.taxonomies, env.builder, taxonomy, node, [word])

        with ThreadPoolExecutor(2) as pool:
            for future in [pool.submit(save, node, f"new{attempt}{i}", barrier) for i, node in enumerate(ids)]:
                future.result()
        words = {a.name: a.seed_keywords for a in env.taxonomies.get(state["taxonomy_id"], state["version"]).theme.activities}
        assert words == {name: [name, f"new{attempt}{i}"] for i, name in enumerate(names)}


def test_the_setting_of_words_apart_goes_into_the_list_and_into_the_run(known, monkeypatch):  # AC-41, AC-44
    asked = []
    original = companies_module.index_hits
    monkeypatch.setattr(companies_module, "index_hits", lambda *a, **k: asked.append(k.get("near_words")) or original(*a, **k))
    for near in (True, False):
        choose(known, near_words=near)
        started = known.call("POST", f"{at(known.state)}/run", {"company_ids": ["A"]}, 201)
        assert known.runs.load_manifest(started["run_id"]).params["near_words"] is near
        JobManager(known.runs).finish_run(started["run_id"])
    assert asked and asked[0] is True and asked[-1] is False and set(asked) == {True, False}


def test_at_most_60_words_of_at_most_100_characters(env):  # AC-55, AC-56
    state = env.new_theme()
    node = activity_box(env, state)
    assert len(put_words(env, state, node, [f"word{n}" for n in range(60)])["synonyms"]) == 60
    put_words(env, state, node, [f"word{n}" for n in range(61)], 422)
    put_words(env, state, node, ["x" * 101], 422)
    assert put_words(env, state, node, ["x" * 100])["synonyms"] == ["x" * 100]
