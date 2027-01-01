"""Spec uk-stewardship-report, slice 3: notes on contradictions, claims, terms, numbers and phrases, and what a person decides."""

from __future__ import annotations

import pytest

from arp.domains.stewardiq.desk.report_check import Contradiction, Contradictions
from arp.domains.stewardiq.desk.uk_code_notes import Finding, findings, replaced, vocabulary
from arp.platform.llm.base import LLMUsage
from tests.job_helpers import run_queued
from tests.test_desk_reports import _approved, _new, _step, _write
from tests.test_desk_today import _contact, api  # noqa: F401
from tests.test_desk_uk_code import _last_year, _own_votes, _part, _text
from tests.test_desk_uk_draft import NOTE, Model, _docx, _drafted, _says, _upload, model  # noqa: F401
from tests.test_engagement_list import VIEWER, Y0, desk, x, y  # noqa: F401
from tests.test_stewardiq_war_room import client, db, needs_pg  # noqa: F401

WORDS = "/api/engagement/desk/report-words"
NOTHING = vocabulary([])


def _notes(report: dict, *keys: str) -> list[tuple]:
    return [tuple(n[k] for k in keys or ("part", "kind", "hit", "fix")) for n in report["code"]["notes"]]


def _decide(api, report: dict, status=200, **decided) -> dict:  # noqa: F811
    ids = {what: [n["id"] for n in report["code"]["notes"] if n["hit"] in hits] for what, hits in decided.items()}
    return api("POST", f"/reports/{report['id']}/notes", status, json={"version": report["version"], **ids})


def _texts(api, **texts) -> dict:  # noqa: F811
    return _write(api, _new(api), sections=[{"key": k, "text": t} for k, t in texts.items()])


@needs_pg
def test_a_claim_and_an_own_word_are_noted(db, api):  # noqa: F811  # AC-30, AC-31, AC-32
    assert api("GET", WORDS) == {"words": []}
    assert api("PUT", WORDS, json={"words": [" market-leading ", "Market-Leading"]}) == {"words": ["market-leading"]}
    api("PUT", WORDS, 403, json={"words": []}, user=VIEWER)
    for refused in ([""], ["x" * 81], ["x"] * 201):
        api("PUT", WORDS, 422, json={"words": refused})
    report = _texts(api, approach="Our climate-neutral portfolio.", people="A market-leading team. The Market-leading\nteam.")
    assert _notes(report) == [("approach", "emco", "climate-neutral", None), ("people", "forbidden", "market-leading", None)]
    [claim, word] = [p for p in report["open_points"] if "note" in p]
    assert (claim["section"], word["question"]) == ("approach", "“market-leading”: This stands on your list of words to avoid.")
    kept = _decide(api, report, keep=["market-leading"])
    assert _notes(kept, "hit") == [("climate-neutral",)] and len(kept["open_points"]) == len(report["open_points"]) - 1
    again = _write(api, kept, sections=[{"key": "people", "text": "Still a market-leading team."}, {"key": "clients", "text": "Market-leading."}])
    assert _notes(again, "part") == [("approach",), ("clients",)]  # kept in one part, not in another
    [line] = api("GET", "/reports")
    assert line["open_points"] == len(again["open_points"])


@needs_pg
def test_our_documents_term_takes_the_place_of_another(db, api):  # noqa: F811  # AC-33
    _upload(api, "Policy.docx", _docx("We write to investee companies.", "Investee companies answer.", "We visit investee companies."), kind="policy")
    report = _texts(api, approach="We met portfolio companies. The portfolio companies answered. Portfolio companies vote.")
    assert _notes(report) == [("approach", "term", "portfolio companies", "investee companies")]
    used = _decide(api, report, use=["portfolio companies"])
    assert _text(used, "approach") == "We met investee companies. The investee companies answered. Investee companies vote."
    assert _notes(used) == [] and used["authors"] == report["authors"]
    _decide(api, {**used, "code": report["code"]}, 409, use=["portfolio companies"])
    _upload(api, "Notes.docx", _docx("A portfolio company."))
    assert _notes(_texts(api, approach="We met portfolio companies.")) == []  # the documents use both


@needs_pg
def test_a_number_needs_a_source(db, api):  # noqa: F811  # AC-34
    _own_votes(db)
    report = _texts(api, approach="We met 4,711 people.", people="Since 2019 we vote.", policies="We voted against on 40.0% of the items, and on 12 % of others.", clients="On 5 of 7.")
    assert _notes(report) == [("approach", "number", "4,711", None), ("policies", "number", "12 %", None)]
    _upload(api, "Notes.docx", _docx("4711 people came, 12 per cent of all."))
    assert _notes(api("GET", f"/reports/{report['id']}")) == []


@needs_pg
def test_a_number_of_the_last_report_or_of_a_source_is_known(db, api, model):  # noqa: F811
    _last_year(api, approach="We manage 912 funds.")
    _upload(api, "Notes.docx", _docx(NOTE.replace("spring", "spring with 640 others")))
    model.drafts["initiatives"] = _says("We joined it with 640 others.", quote=NOTE.replace("spring", "spring with 640 others"))
    assert _notes(_drafted(api, db, _new(api))) == []


@needs_pg
def test_a_phrase_of_a_machine(db, api):  # noqa: F811  # AC-35
    report = _texts(api, approach="This plays a pivotal role.")
    assert _notes(report) == [("approach", "style", "plays a pivotal role", "matters")]
    _upload(api, "Notes.docx", _docx("Voting plays a pivotal role."))
    assert _notes(api("GET", f"/reports/{report['id']}")) == []


@needs_pg
def test_a_wording_without_a_suggestion(db, api):  # noqa: F811  # AC-55
    report = _texts(api, approach="The company changed following our engagement.")
    [(kind, hit, fix, why)] = _notes(report, "kind", "hit", "fix", "why")
    assert (kind, hit, fix) == ("forbidden", "following our engagement", None) and "Separate our activity" in why
    assert "no suggestion" in _decide(api, report, 422, use=[hit])["detail"]
    api("POST", f"/reports/{report['id']}/notes", 403, json={"version": report["version"]}, user=VIEWER)
    annual = _new(api, kind="annual")
    api("POST", f"/reports/{annual['id']}/notes", 422, json={"version": annual["version"]})


@needs_pg
def test_a_note_is_an_open_point(db, api):  # noqa: F811  # AC-36, AC-56
    report = _texts(api, responsible="The board.", people="Nine people.")
    asks = {r["text"]: r["met"] for r in report["code"]["requirements"]}
    assert len(asks) == 10 and asks["Governance and resources are described"] and not asks["Policies and their review are described"]
    full = _write(api, report, eligible_items=1, sections=[{"key": p["section"], "text": "Text."} for p in report["open_points"]])
    assert full["open_points"] == [] and all(r["met"] for r in full["code"]["requirements"])
    noted = _write(api, full, sections=[{"key": "people", "text": "A multifaceted team."}])
    assert "1 point is open." in _step(api, noted, "review", 409)["detail"]
    assert [r["text"] for r in noted["code"]["requirements"] if not r["met"]] == ["Governance and resources are described"]
    sent = _step(api, _decide(api, noted, use=["multifaceted"]), "review")
    assert (_text(sent, "people"), sent["code"]["notes"], len(sent["code"]["requirements"])) == ("A complex team.", [], 10)


@needs_pg
def test_a_used_suggestion_is_no_check(db, api, model):  # noqa: F811
    """Neither of a text ARP drafted nor of one it found in the last report."""
    old = "Voting is multifaceted."
    _upload(api, "Report.docx", _docx(old, "The multifaceted team."), kind="last_report")
    _upload(api, "Notes.docx", _docx(NOTE))
    model.last["approach"], model.drafts["initiatives"] = [old], _says("We joined the working group seamlessly.")
    drafted = _drafted(api, db, _new(api))
    model.last.clear()
    assert _notes(drafted) == [("initiatives", "style", "seamlessly", "well")]  # the last report counts among our documents
    api("DELETE", f"/report-documents/{api('GET', '/report-documents')['documents'][0]['id']}", 204)
    api("DELETE", f"/report-documents/{api('GET', '/report-documents')['documents'][0]['id']}", 204)
    used = _decide(api, api("GET", f"/reports/{drafted['id']}"), use=["seamlessly", "multifaceted"])
    assert (_text(used, "approach"), _text(used, "initiatives")) == ("Voting is complex.", "We joined the working group well.")
    asked = {p["section"]: p["question"] for p in used["open_points"]}
    assert (asked["approach"], asked["initiatives"]) == ("This text comes from Report.docx. Check it.", "ARP wrote this text. Check it.")
    assert "drafted 1 of 26 texts" in _text(used, "ai_use")
    _upload(api, "Other.docx", _docx("It says nothing of the approach."), kind="last_report")  # takes the place of the one before
    again = _drafted(api, db, used)
    assert _part(again, "approach")["last"] is None
    assert "This text comes from Report.docx. Check it." in [p["question"] for p in again["open_points"] if p["section"] == "approach"]
    checked = _write(api, again, checked=["approach", "initiatives"])
    assert not {"approach", "initiatives"} & {p["section"] for p in checked["open_points"]}


class Checked(Model):
    """`contradictions` by a word of the text it is asked about."""

    def __init__(self) -> None:
        super().__init__()
        self.contradictions: dict[str, Contradictions | Exception] = {}

    async def complete_structured(self, *, system, prompt, output_model, **more):
        if output_model is not Contradictions:
            return await super().complete_structured(system=system, prompt=prompt, output_model=output_model, **more)
        said = prompt.split("<text>")[1]
        out = next((found for word, found in self.contradictions.items() if word in said), Contradictions())
        if isinstance(out, Exception):
            raise out
        return out, LLMUsage()


@pytest.fixture
def checker(model, monkeypatch):  # noqa: F811
    model.__class__ = Checked
    model.contradictions = {}
    return model


def _against(**said) -> Contradiction:
    return Contradiction(**{"hit": "nine people", "source_id": 1, "quote": "The team has eleven people.", "why": "The policy names another number.", "fix": "eleven people", **said})


def _check(api, dsn: str, report: dict) -> dict:  # noqa: F811
    started = api("POST", f"/reports/{report['id']}/check", json={"version": report["version"]})
    assert started["code"]["drafting"] == {"steps": ["Look for contradictions"], "at": 0}
    run_queued(dsn)
    return api("GET", f"/reports/{report['id']}")


@needs_pg
def test_a_contradiction_counts_only_with_its_quote(db, api, checker):  # noqa: F811  # AC-37
    _upload(api, "Policy.docx", _docx("The team has eleven people."), kind="policy")
    report = _texts(api, people="We have nine people.", clients="Our clients are pension funds.", policies="We review them.")
    checker.contradictions = {
        "nine people": Contradictions(found=[_against(), _against(hit="We", quote="It was never so."), _against(hit="ten people"), _against(hit="have", fix="have 12"),
                                             _against(hit="have", source_id=9), _against(hit="have", fix=" ")]),
        "pension funds": Contradictions(found=[_against(hit="pension funds", source_id=0, quote="No votes are recorded", fix="insurers")])}
    checked = _check(api, db, report)
    assert _notes(checked) == [("clients", "conflict", "pension funds", "insurers"), ("people", "conflict", "nine people", "eleven people")]
    says = [n["says"] for n in checked["code"]["notes"]]
    assert says[0]["title"].startswith("Our record of ") and says[1] == {"title": "Policy.docx", "place": None, "quote": "The team has eleven people."}
    assert {s["key"]: s["text"] for s in checked["sections"]} == {s["key"]: s["text"] for s in report["sections"]}  # it writes no text
    used = _decide(api, checked, use=["nine people"], keep=["pension funds"])
    assert _text(used, "people") == "We have eleven people." and _notes(used) == []
    changed = _write(api, used, sections=[{"key": "people", "text": "We have nine people."}])
    assert _notes(changed, "hit") == [("nine people",)]  # until the next check, wherever the words stand again
    checker.contradictions = {}
    assert _notes(_check(api, db, changed)) == []


@needs_pg
def test_a_suggestion_leaves_an_open_contradiction(db, api, checker):  # noqa: F811
    _upload(api, "Policy.docx", _docx("We met eleven investee companies.", "An investee company.", "Each investee company."), kind="policy")
    report = _texts(api, people="We met nine portfolio companies. A portfolio company answered. The portfolio companies vote.")
    checker.contradictions = {"nine": Contradictions(found=[_against(hit="nine portfolio companies", quote="We met eleven investee companies.", fix="eleven investee companies")])}
    checked = _check(api, db, report)
    terms = _decide(api, checked, use=["portfolio companies", "portfolio company"])
    assert _text(terms, "people") == "We met nine portfolio companies. An investee company answered. The investee companies vote."
    assert _notes(terms, "kind") == [("conflict",)]
    kept = _decide(api, terms, keep=["nine portfolio companies"])
    checker.contradictions = {}
    assert _notes(kept) == _notes(_check(api, db, kept)) == []  # the term inside the kept words is kept with them
    checker.contradictions = {"nine": Contradictions(found=[_against(hit="nine portfolio companies", quote="We met eleven investee companies.", fix="eleven investee companies")])}
    everything = _decide(api, _check(api, db, _texts(api, people=_text(report, "people"))), use=["portfolio companies", "portfolio company", "nine portfolio companies"])
    assert _text(everything, "people") == "We met eleven investee companies. An investee company answered. The investee companies vote."
    term_kept = _decide(api, _check(api, db, _texts(api, people=_text(report, "people"))), keep=["portfolio companies"])
    fixed = _decide(api, term_kept, use=["nine portfolio companies"])
    assert _text(fixed, "people").startswith("We met eleven investee companies. ")  # a kept word inside the hit does not hold it back


@needs_pg
def test_a_check_that_fails_is_told_from_a_draft_that_fails(db, api, checker):  # noqa: F811
    report = _texts(api, people="We have nine people.")
    checker.contradictions = {"nine": RuntimeError("no answer")}
    failed = _check(api, db, report)
    assert (failed["code"]["check_failed"], failed["code"]["draft_failed"], failed["code"]["drafting"]) == (True, False, None)
    _upload(api, "Notes.docx", _docx(NOTE))
    checker.drafts["initiatives"] = _says("We joined the working group.")
    checker.contradictions["working"] = RuntimeError("no answer")
    after = _drafted(api, db, failed)
    assert _part(after, "initiatives")["unchecked"] and (after["code"]["check_failed"], after["code"]["draft_failed"]) == (True, False)


def test_the_first_kind_wins_on_the_same_words():
    conflict = Finding(kind="conflict", hit="carbon neutral by 2030", why="", fix="on the way")
    text = "We are carbon neutral by 2030, with 1,200 green funds, not carbon neutral today."
    assert [(f.kind, f.hit) for f in findings(text, ["green"], NOTHING, set(), [conflict])] == [
        ("conflict", "carbon neutral by 2030"), ("number", "1,200"), ("forbidden", "green"), ("emco", "carbon neutral")]


@pytest.mark.parametrize("text", [
    "We follow Directive 2024/825 and § 134.", "In 2026 we held 57 meetings, 1.5°C in view.", "Our sustainable investments.", "The leverage of the company rose.",
    "Clients in Greenland.", "The neutral vote.", "In 2019, we voted. Since 1 January 2019, we meet."])
def test_what_is_no_note(text):
    assert findings(text, ["green"], NOTHING, set(), []) == []


@pytest.mark.parametrize("text, hit", [("We manage EUR 912bn.", "912bn"), ("It was £1,250m, then.", "1,250m"), ("They hold 4,711, we less.", "4,711")])
def test_an_amount_needs_a_source(text, hit):
    assert [(f.kind, f.hit) for f in findings(text, [], NOTHING, set(), [])] == [("number", hit)]
    assert findings(text, [], vocabulary(["912 billion, 1250 million and 4711 people"]), set(), []) == []


@pytest.mark.parametrize("text, hit, fix, reads", [
    ("A portfolio company, a portfolio company.", "portfolio company", "investee company", "An investee company, an investee company."),
    ("It is an unwavering commitment.", "unwavering commitment", "commitment", "It is a commitment."),
    ("Our Focus Themes are clear. Focus Themes help.", "Focus Themes", "focus areas", "Our focus areas are clear. Focus areas help."),
    ("An\nold term.", "old", "used", "A\nused term."), ("“Leveraging” data", "leveraging", "using", "“Using” data")])
def test_a_suggestion_fits_its_sentence(text, hit, fix, reads):
    assert replaced(text, hit, fix) == reads


@pytest.mark.parametrize("text, hit", [
    ("We will be net zero by 2050.", "will be net zero by 2050"), ("An environmentally friendly product.", "environmentally friendly"), ("Our green funds.", "green funds"),
    ("For a sustainable future.", "sustainable future"), ("A net-zero portfolio.", "net-zero portfolio"), ("Carbon-neutrality matters.", "Carbon-neutrality")])
def test_environmental_claims(text, hit):
    assert [(f.kind, f.hit) for f in findings(text, [], NOTHING, set(), [])] == [("emco", hit)]


@needs_pg
def test_a_suggestion_in_a_text_arp_drafted_last_year_keeps_it_counted(db, api, model):  # noqa: F811  # AC-27
    _upload(api, "Notes.docx", _docx(NOTE))
    model.drafts = {"people": _says("The group plays a pivotal role.")}
    old = _drafted(api, db, _new(api, year=Y0 - 1))
    old = _write(api, _decide(api, old, keep=["plays a pivotal role"]), checked=["people"])
    _approved(api, _write(api, old, sections=[{"key": p["section"], "text": "Ours."} for p in old["open_points"]]))
    report = _new(api)
    assert "drafted 1 of" in _text(report, "ai_use")
    used = _decide(api, report, use=["plays a pivotal role"])
    assert _text(used, "people") == "The group matters." and "drafted 1 of" in _text(used, "ai_use")
