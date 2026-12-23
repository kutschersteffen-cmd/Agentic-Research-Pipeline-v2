"""Spec company-stewardship-page, slice 3: the Stewardship page and one contact as files."""

from __future__ import annotations

import io
import json
from datetime import date

import pymupdf
import pytest
from docx import Document
from openpyxl import load_workbook
from pptx import Presentation

from arp.reporting.standard import docx
from arp.reporting.standard.content import Label, ReportContent, Section, Table
from tests.test_company_stewardship import STW, _insert, company  # noqa: F401
from tests.test_stewardiq_war_room import _company, _engagement, client, db, needs_pg  # noqa: F401

pytestmark = needs_pg
PAGE = ["objectives", "interactions", "votes"]
NOTE = "The chair said that a plan follows. " * 13 + "\nThen lastword"
LONG = "WE ASKED MANAGEMENT FOR AMOUNTS " * 60 + "endofsummary"


@pytest.fixture
def filled(db, company):  # noqa: F811
    _engagement(db, "e1", STW, company, theme="board_pay", status="open", milestone_stage="dialogue_opened")
    _insert(db, "stw_objectives", objective_id="o1", engagement_id="e1", description="Tie pay to targets", objective_type="strategic", source="app")
    contact = {"title": "Call with IR", "notes": NOTE, "our_side": "Max Own", "points": [{"question": "By when?", "answer": None}]}
    _insert(db, "stw_activities", activity_id="a1", engagement_id="e1", occurred_at="2026-09-24", type="call", activity_type="call", source="app",
            summary=LONG, participants="Jane Roe", logged_by="Ann Writer", extension_metadata=json.dumps({"contact": contact}))
    return company


def _export(client, company, fmt, parts, **more):  # noqa: F811
    return client.post(f"/api/engagement/companies/{company}/export", json={"format": fmt, "parts": parts, **more})


def _text(data: bytes, fmt: str) -> str:
    if fmt == "xlsx":
        return " ".join(str(v) for row in load_workbook(io.BytesIO(data)).active.iter_rows(values_only=True) for v in row if v is not None)
    if fmt == "docx":
        return " ".join(p.text for p in Document(io.BytesIO(data)).paragraphs)
    if fmt == "pptx":
        return " ".join(s.text_frame.text for slide in Presentation(io.BytesIO(data)).slides for s in slide.shapes if s.has_text_frame)
    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        return " ".join(page.get_text() for page in pdf)


@pytest.mark.parametrize("fmt", ["xlsx", "docx", "pptx", "pdf"])
def test_the_page_holds_everything_uncut_and_no_names_or_notes(client, filled, fmt):  # noqa: F811  # AC-46
    r = _export(client, filled, fmt, PAGE)
    assert r.status_code == 200, r.text
    text = _text(r.content, fmt)
    assert all(t in text for t in ("Tie pay to targets", "Call with IR", "endofsummary"))
    assert not any(t in text for t in ("Jane Roe", "Max Own", "Ann Writer", "lastword"))


def test_names_only_when_asked_for(client, filled):  # noqa: F811  # AC-47
    text = _text(_export(client, filled, "xlsx", [*PAGE, "names"]).content, "xlsx")
    assert all(t in text for t in ("Jane Roe", "Max Own", "Ann Writer"))


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_a_contact_holds_what_was_ticked(client, filled, fmt):  # noqa: F811  # AC-48, AC-68, AC-69
    r = _export(client, filled, fmt, ["points", "notes"], contact_id="a1")
    assert r.headers["content-disposition"].endswith(f' contact 2026-09-24.{fmt}"')
    text = _text(r.content, fmt)
    assert all(t in text for t in ("Call with IR", "By when?", "Not answered", "lastword", "endofsummary"))
    assert not any(t in text for t in ("Jane Roe", "What followed"))


@pytest.mark.parametrize("body", [
    {"format": "docx", "parts": []}, {"format": "docx", "parts": ["names"]}, {"format": "docx", "parts": ["notes"]},
    {"format": "xlsx", "parts": ["notes"], "contact_id": "a1"}, {"format": "docx", "parts": ["votes"], "contact_id": "a1"},
])
def test_parts_that_do_not_fit_are_refused(client, filled, body):  # noqa: F811  # AC-49
    assert client.post(f"/api/engagement/companies/{filled}/export", json=body).status_code == 422


def test_unknown_company_and_contact(client, filled):  # noqa: F811  # AC-70
    assert _export(client, "no-such-company", "docx", PAGE).status_code == 404
    r = _export(client, filled, "docx", ["notes"], contact_id="other")
    assert (r.status_code, r.json()["detail"]) == (404, "Contact not found.")


def test_a_viewer_gets_no_file(client, filled, monkeypatch):  # noqa: F811  # AC-71
    from arp.api.auth import Principal, authorize, current_user
    from arp.api.main import app

    monkeypatch.delitem(app.dependency_overrides, authorize)
    monkeypatch.setitem(app.dependency_overrides, current_user, lambda: Principal(user_id="v", name="v", role="viewer"))
    assert _export(client, filled, "docx", PAGE).status_code == 403


def test_a_name_outside_latin_1_still_downloads():
    from arp.api.routers.standard_reports import released_file

    header = released_file(ReportContent("x", "y", date.today(), ()), "docx", 'Škoda "A"').headers["content-disposition"]
    assert header == "attachment; filename=\"_koda _A_.docx\"; filename*=UTF-8''%C5%A0koda%20%22A%22.docx"


def test_word_gives_the_resolutions_more_room_than_the_dates():
    votes = Table(("Meeting", "Resolution"), ((Label("30 Apr 2026"), Label("Approve the report")),), widths=(1, 3))
    table = Document(io.BytesIO(docx.render(ReportContent("x", "y", date.today(), (Section("Our votes", table=votes),))))).tables[0]
    assert [round(cell.width.inches, 2) for cell in table.rows[1].cells] == [1, 3]
