"""Spec uk-stewardship-report, slice 5: the slides for the governing body and for clients."""

from __future__ import annotations

import io

from pptx import Presentation

from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.stewardiq.desk.report_slides import BESIDE_A_CHART, MOST_CHARACTERS, MOST_LINES, _first, _short
from arp.domains.stewardiq.desk.reports import NAMESPACE
from tests.test_desk_engagements import call, one  # noqa: F401
from tests.test_desk_reports import APPROVER, _approved, _drawn, _filled, _name, _new, _write
from tests.test_desk_today import api  # noqa: F401
from tests.test_desk_uk_charts import MISSING, _png
from tests.test_desk_uk_code import SIGNATURE, _own_votes
from tests.test_engagement_list import ANALYST, VIEWER, Y0, desk, x, y  # noqa: F401
from tests.test_stewardiq_war_room import client, db, needs_pg  # noqa: F401


def _slides(api, report: dict, audience: str) -> list[dict]:  # noqa: F811
    return api("GET", f"/reports/{report['id']}/slides?for={audience}")["slides"]


def _pptx(client, report: dict, audience: str, status=200, user=ANALYST, pictures=()) -> list[list]:  # noqa: F811
    """The shapes of each slide."""
    answer = client.post(f"/api/engagement/desk/reports/{report['id']}/slides?for={audience}", headers=user, json={"pictures": list(pictures)})
    assert answer.status_code == status, answer.text[:300]
    return [list(s.shapes) for s in Presentation(io.BytesIO(answer.content)).slides] if status == 200 else answer.json()


def _said(shapes: list) -> str:
    cells = [c.text for s in shapes if s.has_table for row in s.table.rows for c in row.cells]
    return "\n".join([s.text_frame.text for s in shapes if s.has_text_frame] + cells)


@needs_pg
def test_the_governing_body_always_gets_eight_slides(db, api, client):  # noqa: F811  # AC-45
    report = _new(api)
    slides = _slides(api, report, "board")
    assert len(slides) == 8
    assert slides[2]["title"].endswith("sections of the report have open points")
    assert [slides[n]["lines"] for n in (1, 3, 4, 5)] == [["Nothing recorded."]] * 4
    assert slides[7]["lines"][-1] == f"Submit it to the Financial Reporting Council by 30 April {Y0 + 1}."
    shown = _pptx(client, report, "board")
    assert len(shown) == 8
    assert all("Draft" in _said(shapes).splitlines() for shapes in shown)


@needs_pg
def test_the_slides_say_what_the_report_says(db, api, client, one, x):  # noqa: F811
    _own_votes(db)
    report = _write(api, _filled(api, _new(api)), sections=[{"key": "approach", "text": "We think long term."}])
    slides = _slides(api, report, "board")
    figures = {f["name"]: f["value"] for f in slides[1]["figures"]}
    assert (figures["Items voted on"], figures["Votes against management"], figures["Shareholder proposals supported"]) == ("5", "2 (40.0%)", "1 of 1")
    charts = {c["widget"].get("group_by") or c["widget"]["kind"]: c["id"] for c in report["code"]["charts"]}
    assert slides[4]["title"] == "Votes against management: 2 of 5 items"
    assert slides[4]["charts"] == [charts["category"]]
    assert _pptx(client, report, "board", 422) == MISSING
    pictures = [p | {"png": _png()} for p in _drawn(report)]
    shown = _pptx(client, report, "board", pictures=pictures)
    assert [s.name for s in shown[4] if s.shape_type == 13] == ["slot:image"]
    assert "We voted against management on 2 items" in _said(shown[4])
    clients = _slides(api, report, "clients")
    assert [(s["title"], s["lines"]) for s in clients if s["title"] == "Our approach"] == [("Our approach", ["We think long term."])]
    assert next(s for s in clients if s["title"] == "How we voted")["charts"] == [charts["region"]]
    as_table = _pptx(client, report, "clients", pictures=[p | {"columns": ["Region", "Share"], "rows": [[f"R{n}", 1234] for n in range(30)]} for p in _drawn(report)])
    voted = next(s for s in as_table if "How we voted" in _said(s))
    assert "R8\n1,234" in _said(voted)
    assert "+20 more rows" in _said(voted)  # one row less, for the text above
    about = next(s for s in voted if s.name == "slot:about")
    assert "We voted against management on 2 items" in about.text_frame.text
    assert about.top + about.height <= next(s for s in voted if s.has_table).top


@needs_pg
def test_clients_see_released_case_studies_only(db, api, client, one):  # noqa: F811  # AC-46
    _name(db, one.id, "anonymous")
    report = _write(api, _new(api), case_studies=[{"engagement_id": one.id}])
    company = report["case_studies"][0]["company"]
    assert company not in str(_slides(api, report, "clients"))
    _name(db, one.id, "anonymous", released="anonymous")
    slides = _slides(api, report, "clients")
    assert [s["lines"] for s in slides if s["title"] == "Case study: A company"] == [["Reason: R", "Goal: G"]]
    assert "What comes next" not in [s["title"] for s in slides]  # nothing is, so there is no slide


@needs_pg
def test_no_file_for_clients_names_a_company_without_its_yes(db, api, client, one):  # noqa: F811
    _own_votes(db)
    _name(db, one.id, "anonymous", released="anonymous")
    report = _filled(api, _new(api))
    pictures = [p | {"rows": [["Company X", 1]]} for p in _drawn(report)]
    assert _pptx(client, report, "clients", 422, pictures=pictures)["detail"] == "The chart “Share against management by region” names Company X, but its case study is shown without its name."
    _pptx(client, report, "board", pictures=pictures)
    _pptx(client, report, "clients", pictures=_drawn(report))
    report = _write(api, report, sections=[{"key": "approach", "text": "We met Company X."}])
    assert _pptx(client, report, "clients", 422, pictures=_drawn(report))["detail"] == "A text names Company X, but its case study is shown without its name."


@needs_pg
def test_clients_get_no_file_when_a_name_is_taken_back_during_the_reading(db, api, client, one):  # noqa: F811
    _name(db, one.id, "named", released="named")
    report = _filled(api, _write(api, _new(api), charts=[], case_studies=[{"engagement_id": one.id}]))
    report = api("POST", f"/reports/{report['id']}/review", json={"version": report["version"], "pictures": []})
    assert any("Case study: Company X" in _said(s) for s in _pptx(client, report, "clients"))
    _name(db, one.id, "anonymous", released="anonymous")
    assert _pptx(client, report, "clients", 409)["detail"].endswith("Send it back.")
    _pptx(client, report, "board")


@needs_pg
def test_a_point_at_a_section_keeps_it_open(db, api, one):  # noqa: F811
    _name(db, one.id, "anonymous", released="anonymous")
    report = _filled(api, _new(api))
    charts = report["code"]["charts"]
    charts[3]["widget"]["title"] = "Our votes at Company X"
    report = _write(api, report, charts=charts)
    assert [p["section"] for p in report["open_points"]] == ["p4"]
    state = _slides(api, report, "board")[2]
    assert state["title"] == "1 section of the report has open points"
    assert [f["value"] for f in state["figures"] if f["name"].startswith("Principle 4")] == ["1 point open"]


@needs_pg
def test_a_report_sent_before_there_were_slides_says_so(db, api, client):  # noqa: F811
    report = _approved(api, _write(api, _new(api), charts=[]))
    repo = JsonDocumentRepo(db, NAMESPACE)
    stored = repo.get(report["id"])
    del stored["frozen"]["for_slides"]
    repo.put(report["id"], stored)
    assert "before there were slides" in _pptx(client, report, "board", 422)["detail"]


@needs_pg
def test_a_signed_report_is_no_draft_and_keeps_its_slides(db, api, client):  # noqa: F811
    report = _approved(api, _write(api, _new(api), charts=[]))
    before = _slides(api, report, "board")
    assert before[2]["title"] == "Every section of the report is ready"
    _own_votes(db)  # loaded later
    assert _slides(api, report, "board") == before
    assert "Draft" in _said(_pptx(client, report, "board")[1])
    api("POST", f"/reports/{report['id']}/sign", user=APPROVER, json={"version": report["version"], **SIGNATURE})
    assert _slides(api, report, "board")[7]["title"] == "The report is approved and signed"
    assert "Draft" not in _said(_pptx(client, report, "board")[1])


@needs_pg
def test_who_gets_slides(db, api, client):  # noqa: F811
    report = _new(api)
    assert len(client.get(f"/api/engagement/desk/reports/{report['id']}/slides?for=board", headers=VIEWER).json()["slides"]) == 8
    _pptx(client, report, "board", 403, VIEWER)
    assert _slides_refused(client, report["id"], "nobody") == 422
    assert _slides_refused(client, _new(api, "annual")["id"], "board") == 422


def _slides_refused(client, report_id: str, audience: str) -> int:  # noqa: F811
    return client.get(f"/api/engagement/desk/reports/{report_id}/slides?for={audience}", headers=ANALYST).status_code


def test_a_long_text_becomes_its_first_sentences():
    assert _short("One.\n\n Two  words. ") == ["One.", "Two words."]
    whole = " ".join(f"Line {n}." for n in range(MOST_LINES + 1)) + " x" * MOST_CHARACTERS
    assert _short(whole) == ["Line 0.", "Line 1.", "Line 2.", "Line 3.", "The report says more."]
    assert _short(whole.replace(" L", "\nL")) == _short(whole)
    cut = _first(["word " * 400, "Never shown."])
    assert len(cut) == 2 and len(cut[0]) <= MOST_CHARACTERS + 1 and cut[0].endswith("word…")
    beside = _short(whole.replace("Line 1.", "Long " * 100 + "."), BESIDE_A_CHART)
    assert sum(map(len, beside[:-1])) <= BESIDE_A_CHART + 1
    assert _short("We met Mr. Smith of the U.S. Department. " + "x" * MOST_CHARACTERS)[0].startswith("We met Mr. Smith of the U.S. Department.")
