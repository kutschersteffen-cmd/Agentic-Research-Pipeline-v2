"""Spec uk-stewardship-report, slice 2: reference documents, and the draft ARP writes from them."""

from __future__ import annotations

import io
import json
from datetime import date

import pytest
from docx import Document
from sqlalchemy import create_engine, text

from arp.api import run_scheduling
from arp.api.routers import engagement_desk_reports as router
from arp.db import models as m
from arp.db.session import transaction
from arp.domains.stewardiq.desk import report_draft
from arp.domains.stewardiq.desk.report_draft import LastPassages
from arp.domains.stewardiq.desk.uk_code import PARTS, own_words_pct
from arp.ingestion import local_files
from arp.platform.llm.base import LLMUsage
from arp.rfp.draft import Cited, DraftOut, FactCheck
from arp.rfp.figures import Figure
from arp.runtime import job_handlers
from tests.job_helpers import run_queued
from tests.test_desk_reports import _approved, _new, _write
from tests.test_desk_today import api  # noqa: F401
from tests.test_desk_uk_code import _last_year, _part, _text
from tests.test_dossier_research import _pdf
from tests.test_engagement_list import VIEWER, Y0, desk  # noqa: F401
from tests.test_stewardiq_war_room import client, db, needs_pg  # noqa: F401

DOCS = "/api/engagement/desk/report-documents"
NOTE = "We joined the working group on grid access in spring."


def _docx(*paragraphs: str) -> bytes:
    doc, out = Document(), io.BytesIO()
    for p in paragraphs:
        doc.add_paragraph(p)
    doc.save(out)
    return out.getvalue()


def _upload(api, name: str, data: bytes, kind="activity", status=201, **more) -> dict:  # noqa: F811
    return api("POST", DOCS, status, files={"file": (name, data)}, data={"kind": kind, "day": f"{Y0}-03-01"}, **more)


class Model:
    """The model, replaced by fixed answers per part: `last` the passages it names, `drafts` what it writes from document 1."""

    def __init__(self) -> None:
        self.last: dict[str, list[str]] = {}
        self.drafts: dict[str, DraftOut | Exception] = {}
        self.prompts: dict[str, list[str]] = {}
        self.before = lambda key: None  # runs while the model is asked for a draft

    async def complete_structured(self, *, system, prompt, output_model, **_):
        if output_model is FactCheck:
            return FactCheck(), LLMUsage()
        key = next(k for k, p in PARTS.items() if f"uestion: {p.question}" in prompt)
        if output_model is LastPassages:
            return LastPassages(passages=self.last.get(key, [])), LLMUsage()
        self.prompts.setdefault(key, []).append(prompt)
        self.before(key)
        out = self.drafts.get(key, DraftOut(missing=["everything"]))
        if isinstance(out, Exception):
            raise out
        return out, LLMUsage()


def _says(answer: str, quote: str = NOTE) -> DraftOut:
    return DraftOut(answer=answer, citations=[Cited(document_id=1, quote=quote)])


@pytest.fixture(autouse=True)
def pdf_text(monkeypatch):
    """The words of a PDF without the layout model, one page."""
    from pypdf import PdfReader

    monkeypatch.setattr(local_files, "_extract_pdf_text", lambda path: (PdfReader(path).pages[0].extract_text(), [0], []))


@pytest.fixture
def model(monkeypatch):
    stand_in = Model()
    for module in (router, run_scheduling, job_handlers):
        monkeypatch.setattr(module, "build_llm_client", lambda _settings: stand_in)
        monkeypatch.setattr(module, "build_verifier_llm_client", lambda _settings: stand_in, raising=False)
    return stand_in


def _start(api, report: dict, status=200) -> dict:  # noqa: F811
    return api("POST", f"/reports/{report['id']}/draft", status, json={"version": report["version"]})


def _drafted(api, dsn: str, report: dict) -> dict:  # noqa: F811
    assert _start(api, report)["code"]["drafting"]["at"] == 0
    run_queued(dsn)
    return api("GET", f"/reports/{report['id']}")


def _question(report: dict, key: str) -> str | None:
    return next((p["question"] for p in report["open_points"] if p["section"] == key), None)


@needs_pg
def test_documents_are_kept_for_the_reports_only(db, api):  # noqa: F811  # AC-17, AC-18
    pdf = _upload(api, "Last report.pdf", _pdf(NOTE), "last_report")
    assert {k: pdf[k] for k in ("name", "kind", "day", "pages", "from")} == {"name": "Last report.pdf", "kind": "last_report", "day": f"{Y0}-03-01", "pages": 1, "from": "report"}
    assert api("GET", DOCS) == {"documents": [pdf], "approved_answers": 0}
    assert api("GET", "/api/rfp/documents") == []
    assert api("POST", DOCS, 400, files={"file": ("a.txt", b"x")}, data={"kind": "other", "day": f"{Y0}-03-01"}) == {"detail": "a.txt is not a .pdf or .docx file."}
    _upload(api, "a.docx", _docx(NOTE), status=403, user=VIEWER)
    api("DELETE", f"{DOCS}/{pdf['id']}", 204)
    api("DELETE", f"{DOCS}/{pdf['id']}", 404)
    assert api("GET", DOCS)["documents"] == []


@needs_pg
def test_what_the_last_report_said_is_found_in_its_own_words(db, api, model):  # noqa: F811  # AC-19, AC-20
    _upload(api, "Report.pdf", _pdf("We have nine people. They work in two offices and meet every week."), "last_report")
    model.last = {"people": ["We have nine people."], "clients": ["We have ninety clients in total."]}
    report = _drafted(api, db, _new(api))
    assert _part(report, "people")["last"] == {"text": "We have nine people.", "source": "Report.pdf", "page": 1}
    assert (_text(report, "people"), _question(report, "people")) == ("We have nine people.", "This text comes from Report.pdf. Check it.")
    assert _part(report, "clients")["last"] is None and _question(report, "clients") == PARTS["clients"].question
    assert _text(report, "ai_use") == "No text of this report was drafted with AI."
    checked = _write(api, report, checked=["people"])
    assert _question(checked, "people") is None and _part(checked, "people")["kept"]


@needs_pg
def test_a_draft_rests_on_a_quote_of_a_document(db, api, model):  # noqa: F811  # AC-21, AC-22, AC-27
    _upload(api, "Notes.docx", _docx(NOTE))
    model.drafts = {"initiatives": _says("We joined a working group on grid access."), "client_views": _says("We joined 14 groups.")}
    report = _drafted(api, db, _new(api))
    part = _part(report, "initiatives")
    assert (_text(report, "initiatives"), part["unchecked"]) == ("We joined a working group on grid access.", True)
    assert part["sources"] == [{"kind": "document", "title": "Notes.docx", "place": None, "quote": NOTE, "value": None}]
    assert part["own_words_pct"] == 75  # all but "a" and "access."
    assert _question(report, "initiatives") == "ARP wrote this text. Check it."
    assert _question(report, "client_views") == PARTS["client_views"].question
    assert (report["code"]["drafting"], report["code"]["draft_failed"]) == (None, False)
    said = f"ARP, the software of our stewardship team, drafted 1 of {len(PARTS)} texts of this report from our own records and documents."
    assert _text(report, "ai_use") == said
    api("POST", f"/reports/{report['id']}/review", 409, json={"version": report["version"]})
    checked = _write(api, report, checked=["initiatives"])
    assert _question(checked, "initiatives") is None and _text(checked, "ai_use") == f"{said} A person checked every one of them."
    edited = _write(api, checked, sections=[{"key": "initiatives", "text": "We joined a group."}])
    assert _text(edited, "ai_use") == f"{said} A person checked every one of them."
    emptied = _write(api, edited, sections=[{"key": "initiatives", "text": ""}])
    assert _text(emptied, "ai_use") == "No text of this report was drafted with AI."


@needs_pg
def test_drafting_again_replaces_unchecked_texts_only(db, api, model):  # noqa: F811  # AC-23
    _upload(api, "Notes.docx", _docx(NOTE))
    model.drafts = {k: _says("We joined a group.") for k in ("initiatives", "client_views", "conflict_case")}
    report = _write(api, _new(api), sections=[{"key": "conflict_case", "text": "Mine."}])
    report = _write(api, _drafted(api, db, report), checked=["client_views"])
    model.drafts = dict.fromkeys(model.drafts, _says("We joined the working group."))
    again = _drafted(api, db, report)
    assert [_text(again, k) for k in ("conflict_case", "client_views", "initiatives")] == ["Mine.", "We joined a group.", "We joined the working group."]


@needs_pg
def test_while_arp_writes_nobody_else_does(db, api, model):  # noqa: F811  # AC-24, AC-25, AC-54
    _upload(api, "Notes.docx", _docx(NOTE))
    model.drafts = {"initiatives": _says("We joined a group.")}
    report = _start(api, _new(api))
    path, seen = f"/reports/{report['id']}", {"version": report["version"]}
    stop_first = {"detail": "ARP is writing this draft. Stop it first."}
    assert api("PUT", path, 409, json={**seen, "due": None}) == stop_first
    assert api("POST", f"{path}/review", 409, json=seen) == stop_first and api("DELETE", path, 409) == stop_first
    assert _start(api, report, 409) == {"detail": "ARP is writing this draft."}
    with create_engine(db).begin() as conn:
        conn.execute(text("DELETE FROM jobs"))  # its worker died
    dead = api("GET", path)
    assert (dead["code"]["drafting"], dead["code"]["draft_failed"]) == (None, True)
    assert _write(api, dead, due=f"{Y0 + 1}-04-01")["code"]["draft_failed"] is False


@needs_pg
def test_a_stopped_draft_writes_nothing_more(db, api, model):  # noqa: F811  # AC-25
    _upload(api, "Notes.docx", _docx(NOTE))
    model.drafts = {k: _says("We joined a group.") for k in PARTS}
    report, written = _new(api), []

    def stop_at_the_fifth(key):
        written.append(key)
        if len(written) == 5:
            assert api("POST", f"/reports/{report['id']}/draft/stop")["code"]["drafting"] is None

    model.before = stop_at_the_fifth
    after = _drafted(api, db, report)
    texts = [k for k in PARTS if _part(after, k)["unchecked"]]
    assert 1 <= len(texts) <= 4 and written[4] not in texts
    assert _write(api, after, checked=texts)["code"]["draft_failed"] is False
    assert api("POST", f"/reports/{report['id']}/draft/stop")["version"] == after["version"] + 1  # nothing to stop, nothing changed


@needs_pg
def test_what_only_the_last_report_says_is_no_source(db, api, model):  # noqa: F811  # AC-26
    old = _docx("We met 4711 people at our client day.")
    _upload(api, "Report.docx", old, "last_report")
    _upload(api, "Copy.docx", old)
    _upload(api, "Notes.docx", _docx(NOTE))
    model.last = {"client_views": ["We met 4711 people at our client day."]}
    model.drafts = {"client_views": _says("We met 4711 people.")}
    report = _drafted(api, db, _new(api))
    assert _question(report, "client_views") == PARTS["client_views"].question
    assert model.prompts["client_views"]
    for prompt in model.prompts["client_views"]:
        sources, _, style = prompt.partition("Current answer: ")
        assert "4711" not in sources and "4711" in style


@needs_pg
def test_a_draft_needs_a_model_and_a_draft(db, api, monkeypatch, model):  # noqa: F811  # AC-29
    from arp.core.errors import NotConfigured

    old = _last_year(api, initiatives="Our work.")
    assert _start(api, old, 409) == {"detail": "This report is approved. Make a new version to change it."}
    report = _new(api)
    assert _write(api, report, 422, checked=["nothing"]) == {"detail": "This report has no section nothing."}

    def refuse(_settings):
        raise NotConfigured("no key")

    monkeypatch.setattr(router, "build_llm_client", refuse)
    assert _start(api, report, 503) == {"detail": "No model is set up, so ARP cannot write a draft."}
    assert api("GET", f"/reports/{report['id']}") == report


@needs_pg
def test_one_part_that_fails_does_not_stop_the_others(db, api, model):  # noqa: F811
    _upload(api, "Notes.docx", _docx(NOTE))
    model.drafts = {"initiatives": _says("We joined a group."), "client_views": RuntimeError("no answer")}
    report = _drafted(api, db, _new(api))
    assert _text(report, "initiatives") and not _text(report, "client_views") and not report["code"]["draft_failed"]
    model.drafts = dict.fromkeys(PARTS, RuntimeError("no answer"))
    assert _drafted(api, db, _new(api, year=Y0 - 3))["code"]["draft_failed"] is True


@needs_pg
def test_approved_answers_and_figures_are_sources_too(db, api, monkeypatch, model):  # noqa: F811
    with transaction(db) as s:
        s.add(m.RfpLibraryEntry(question="With whom do you work?", answer="We work with two groups.", tags=[], approved_on=date(Y0, 2, 3),
                                review_by=date(Y0 + 1, 2, 3), has_figures=False, status="active"))
        s.flush()
        entry = s.query(m.RfpLibraryEntry).one().id
    groups = ("engagements", "emissions", "votes")
    offered = [Figure(group=g, year=Y0, label=f"A figure on {g}", value="7", of=None, as_of=date(Y0, 1, 2), simulated=False, rows=(), placeholders=()) for g in groups]
    monkeypatch.setattr(report_draft.figures, "offerer", lambda *_: lambda *_: offered)
    model.drafts = {"initiatives": DraftOut(use_entry=entry)}
    report = _drafted(api, db, _new(api))
    assert _part(report, "initiatives")["sources"] == [
        {"kind": "entry", "title": "With whom do you work?", "place": f"approved 3 February {Y0}", "quote": "We work with two groups.", "value": None}]
    assert {g: f"A figure on {g}" in json.dumps(model.prompts) for g in groups} == {"engagements": True, "emissions": False, "votes": False}


def test_own_words():  # AC-53
    assert own_words_pct("We vote at most meetings.", ["We vote at all meetings."]) == 80


def test_passages_are_put_in_reading_order():
    from arp.domains.stewardiq.desk.report_documents import StoredDocument, _ref

    last = _ref(1, StoredDocument(name="R.docx", kind="last_report", day=date(2025, 1, 1), uploaded_by="A", content_key="k", page_breaks=[],
                                  text="First things come\nfirst. Second things follow. Something else stands here. The last thing."), 1)
    found = report_draft._own_words(last, ["The last thing.", "Second things follow.", "First things come first.", "Never said at all here."])
    assert found.text == "First things come first. Second things follow.\n\nThe last thing."


def _approved_with(api, report: dict) -> dict:  # noqa: F811
    unchecked = [p["key"] for p in report["code"]["parts"] if p["unchecked"]]
    return _approved(api, _write(api, _write(api, report, checked=unchecked), sections=[{"key": p["section"], "text": "Ours."} for p in report["open_points"] if p["section"] not in unchecked]))


@needs_pg
def test_what_arp_drafted_last_year_still_counts(db, api, model):  # noqa: F811  # AC-27
    _upload(api, "Notes.docx", _docx(NOTE))
    model.drafts = {k: _says("We joined a group.") for k in ("people", "initiatives")}
    _approved_with(api, _drafted(api, db, _new(api, year=Y0 - 1)))
    report, count = _new(api), lambda r: next((int(w) for w in _text(r, "ai_use").split() if w.isdigit()), 0)
    assert _part(report, "people")["kept"] and not _text(report, "initiatives")
    assert (count(report), _text(report, "ai_use").endswith("A person checked every one of them.")) == (1, True)
    report = _write(api, report, sections=[{"key": "people", "text": "We joined a big group."}])
    assert count(report) == 1  # edited
    report = _write(api, report, sections=[{"key": "initiatives", "text": "We joined a group."}])
    assert count(report) == 2  # taken over
    report = _write(api, report, sections=[{"key": "initiatives", "text": "We joined two groups."}])
    assert count(report) == 2
    report = _write(api, report, sections=[{"key": "initiatives", "text": ""}])
    assert count(_write(api, report, sections=[{"key": "initiatives", "text": "All mine."}])) == 1


@needs_pg
def test_another_last_report_replaces_what_nobody_checked(db, api, model):  # noqa: F811  # AC-19
    wrong = _upload(api, "Wrong.docx", _docx("We have nine people. We serve ninety clients. We meet weekly."), "last_report")
    model.last = {"people": ["We have nine people."], "clients": ["We serve ninety clients."], "conflicts": ["We meet weekly."]}
    report = _write(api, _drafted(api, db, _new(api)), checked=["clients"])
    api("DELETE", f"{DOCS}/{wrong['id']}", 204)
    _upload(api, "Right.docx", _docx("We have twelve people."), "last_report")
    model.last = {"people": ["We have twelve people."]}
    report = _drafted(api, db, report)
    assert (_text(report, "people"), _question(report, "people")) == ("We have twelve people.", "This text comes from Right.docx. Check it.")
    assert _text(report, "clients") == "We serve ninety clients." and _part(report, "conflicts")["last"] is None
