"""Spec uk-stewardship-report, slice 4: the charts and key votes of the report, and the files that show them."""

from __future__ import annotations

import base64
import io

import pymupdf
import pytest
from docx import Document
from PIL import Image

from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.stewardiq.desk.report_charts import NAMESPACE as PICTURES
from tests.test_desk_engagements import call, one  # noqa: F401
from tests.test_desk_reports import APPROVER, _approved, _drawn, _filled, _name, _new, _step, _write
from tests.test_desk_today import api  # noqa: F401
from tests.test_desk_uk_code import _own_votes, _text, _votes
from tests.test_engagement_list import ANALYST, MONITOR, VIEWER, Y0, desk, x, y  # noqa: F401
from tests.test_stewardiq_war_room import _sql, client, db, needs_pg  # noqa: F401

MISSING = {"detail": "The picture of a chart is missing."}
NO_HOLDINGS = {"detail": "You may not see holdings."}
EMISSIONS = {"id": "e1", "section": "p3", "source": "desk", "widget": {"title": "Emissions", "kind": "emissions"}}


def _png(kind="PNG", size=(400, 200)) -> str:
    out = io.BytesIO()
    Image.new("RGB", size, "#2A6FBB").save(out, kind)
    return base64.b64encode(out.getvalue()).decode()


def _file(client, report, fmt="docx", status=200, user=ANALYST, pictures=None):  # noqa: F811
    path = f"/api/engagement/desk/reports/{report['id']}/file"
    if pictures is None:
        answer = client.get(f"{path}?format={fmt}", headers=user)
    else:
        answer = client.post(path, headers=user, json={"format": fmt, "pictures": pictures})
    assert answer.status_code == status, answer.text[:300]
    return answer.content if status == 200 else answer.json()


def _shown(data: bytes) -> tuple[list[str], list[list[str]], list[bytes]]:
    doc = Document(io.BytesIO(data))
    cells = [[c.text for c in row.cells] for t in doc.tables for row in t.rows]
    return [p.text for p in doc.paragraphs], cells, sorted(p.blob for p in doc.part.package.iter_parts() if p.partname.endswith(".png"))


def _key_points(report) -> list[str]:
    return [p["question"] for p in report["open_points"] if p["section"] == "key_votes"]


@needs_pg
def test_a_new_report_starts_with_charts(db, api):  # noqa: F811  # AC-39, AC-40
    report = _new(api)
    charts = report["code"]["charts"]
    assert [(c["section"], c["widget"].get("group_by") or c["widget"]["kind"]) for c in charts] == [
        ("p3", "steps"), ("p3", "by_theme"), ("p3", "contacts"), ("p4", "category"), ("p4", "region")]
    _write(api, report, 422, charts=[charts[0] | {"widget": charts[0]["widget"] | {"kind": "unknown"}}])
    _write(api, report, 422, charts=[charts[0] | {"section": "p9"}])
    _write(api, report, 422, charts=[charts[0], charts[0]])
    _write(api, report, 422, charts=[charts[0] | {"id": f"c{n}"} for n in range(31)])
    assert _write(api, _new(api, "annual"), 422, charts=[])["detail"] == "Only the UK Stewardship Code report has these fields."
    changed = _write(api, report, charts=[charts[3] | {"palette": "Newsprint"}, charts[0]])
    assert [c["id"] for c in changed["code"]["charts"]] == [charts[3]["id"], charts[0]["id"]]
    assert changed["code"]["charts"][0]["palette"] == "Newsprint"
    assert _write(api, changed, charts=[])["code"]["charts"] == []


@needs_pg
def test_the_next_report_takes_the_charts_of_the_last_one(db, api):  # noqa: F811
    last = api("POST", "/reports", 201, json={"kind": "uk_code", "year": Y0 - 1})
    last = _approved(api, _write(api, last, charts=[last["code"]["charts"][4]]))
    assert _new(api)["code"]["charts"] == last["code"]["charts"]


@needs_pg
def test_a_report_is_sent_with_the_picture_of_every_chart(db, api, client):  # noqa: F811  # AC-42, AC-43
    _own_votes(db)
    report = _new(api)
    path = f"/reports/{report['id']}"
    assert "points are open" in api("POST", f"{path}/review", 409, json={"version": report["version"]})["detail"]
    report = _filled(api, report)
    drawn = _drawn(report)
    drawn[0] |= {"png": _png(), "subtitle": "Steps reached."}
    send = {"version": report["version"], "pictures": drawn}
    assert api("POST", f"{path}/review", 422, json=send | {"pictures": []}) == MISSING
    assert api("POST", f"{path}/review", 422, json=send | {"pictures": drawn[:4]}) == MISSING
    cut_off = base64.b64encode(base64.b64decode(_png())[:60]).decode()
    for wrong in ({"png": "no picture"}, {"png": cut_off}, {"png": _png("JPEG")}, {"png": "A" * (4 * 1024 * 1024 + 4)}, {"rows": [["A", 1]] * 201}):
        api("POST", f"{path}/review", 422, json=send | {"pictures": [drawn[0] | wrong, *drawn[1:]]})
    assert api("GET", f"{path}/pictures") == []
    sent = api("POST", f"{path}/review", json=send)
    assert [p["chart_id"] for p in api("GET", f"{path}/pictures")] == [c["id"] for c in sent["code"]["charts"]]
    before = _shown(_file(client, sent))
    _votes(db, "m9", ("against", True, "issuer"))
    assert _shown(_file(client, sent)) == before == _shown(_file(client, sent, pictures=[]))
    texts, cells, pictures = before
    assert ["A", "1"] in cells and pictures == [base64.b64decode(drawn[0]["png"])]
    at = texts.index("What engagements with a goal led to")
    assert texts[at + 1] == "Steps reached." and at < texts.index("Principle 4: Rights and responsibilities")
    pdf = pymupdf.open(stream=_file(client, sent, "pdf"))
    assert sum(len(page.get_images()) for page in pdf) == 1
    back = api("POST", f"{path}/send-back", json={"reason": "Again"})
    assert (api("GET", f"{path}/pictures"), JsonDocumentRepo(db, PICTURES).list_keys()) == ([], [])
    assert _file(client, back, status=422) == MISSING


@needs_pg
def test_the_file_of_a_draft_needs_its_pictures(db, api, client):  # noqa: F811
    report = _new(api)
    assert _file(client, report, status=422) == _file(client, report, status=422, pictures=[]) == MISSING
    table = [c | {"widget": c["widget"] | {"table": True}} for c in report["code"]["charts"][:1]]
    report = _write(api, report, charts=table)
    texts, cells, pictures = _shown(_file(client, report, pictures=[_drawn(report)[0] | {"png": _png(), "rows": [["Goal set", 1234]]}]))
    assert (["Goal set", "1,234"] in cells, pictures, "Not written yet." in texts) == (True, [], True)
    _file(client, _write(api, report, charts=[]))


@needs_pg
def test_a_chart_of_holdings_needs_the_right_to_see_them(db, api, client):  # noqa: F811  # AC-60
    def put(report, charts, user, status=200):
        return api("PUT", f"/reports/{report['id']}", status, user=user, json={"version": report["version"], "charts": charts})

    report = _new(api)
    assert put(report, [EMISSIONS], ANALYST, 403) == NO_HOLDINGS
    report = _filled(api, put(report, [EMISSIONS], MONITOR))
    report = put(report, [*report["code"]["charts"], EMISSIONS | {"id": "s1", "widget": {"title": "Steps", "kind": "steps"}}], ANALYST)
    assert _step(api, report, "review", 403) == NO_HOLDINGS == _file(client, report, status=403) == _file(client, report, status=403, pictures=_drawn(report))
    sent = _step(api, report, "review", user=MONITOR)
    path = f"/reports/{sent['id']}/pictures"
    assert ([p["chart_id"] for p in api("GET", path, user=ANALYST)], len(api("GET", path, user=MONITOR))) == (["s1"], 2)
    assert _file(client, sent, status=403, user=VIEWER) == NO_HOLDINGS
    _file(client, sent, user=MONITOR)


@needs_pg
def test_key_votes_come_from_our_votes_of_the_year(db, api, client):  # noqa: F811  # AC-44, AC-59
    _own_votes(db)
    _votes(db, "f1", ("for", False, "issuer"), source="n_px")
    report = _new(api)
    assert _key_points(report) == ["Which votes mattered most, how did we vote, and how did they end?"]
    unknown = {"detail": f"This vote is not in our records of {Y0}."}
    for item in ("f1-0", "m2-2", "nothing"):
        assert _write(api, report, 422, key_votes=[{"item_id": item}]) == unknown
    _write(api, report, 422, key_votes=[{"item_id": f"m{n}"} for n in range(11)])
    assert _write(api, _new(api, "annual"), 422, key_votes=[])["detail"] == "Only the UK Stewardship Code report has these fields."
    report = _write(api, report, key_votes=[{"item_id": "m1-2", "result": "not_passed"}, {"item_id": "m1-1"}])
    assert _key_points(report) == ["How did this vote end?"]
    lines = report["code"]["key_votes"]
    assert [(v["item_id"], v["company"], v["vote"], v["against_management"], v["proponent"], v["result"]) for v in lines] == [
        ("m1-2", "Company V", "for", True, "shareholder", "not_passed"), ("m1-1", "Company V", "against", True, "issuer", None)]
    report = _write(api, report, charts=[], key_votes=[{"item_id": "m1-2", "result": "not_passed"}])
    assert _key_points(report) == []
    rows = _shown(_file(client, report))[1]
    assert next(r for r in rows if "Company V" in r[0])[1:] == ["An item. Proposed by shareholders", "For. Management recommended otherwise", "Not passed"]
    assert _write(api, report, key_votes=[])["code"]["key_votes"] == []


@needs_pg
def test_a_key_vote_that_left_the_records_is_said(db, api):  # noqa: F811
    _own_votes(db)
    report = _write(api, _new(api), key_votes=[{"item_id": "m1-1", "result": "passed"}])
    _sql(db, "DELETE FROM vote_decisions WHERE item_id = 'm1-1'")
    report = api("GET", f"/reports/{report['id']}")
    assert (_key_points(report)[-1], report["code"]["key_votes"]) == (f"A key vote is not in our records of {Y0} any more. Take it out.", [])


@needs_pg
def test_a_key_vote_may_name_any_company(db, api, client, one):  # noqa: F811  # AC-58
    _name(db, one.id, "anonymous", released="anonymous")
    report = _write(api, _new(api), charts=[], sections=[{"key": "key_votes", "text": "At Company X we voted for the plan."}, {"key": "approach", "text": "We met Company X."}])
    named = [p["section"] for p in report["open_points"] if "Company X" in p["question"]]
    assert named == ["approach"]
    assert "At Company X we voted for the plan." in _shown(_file(client, report))[0]
    assert _text(report, "key_votes")


@needs_pg
def test_a_chart_names_no_company_without_its_yes(db, api, client, one):  # noqa: F811
    _name(db, one.id, "anonymous", released="anonymous")
    report = _new(api)
    chart = report["code"]["charts"][3]
    says = "The chart “{}” names Company X, but its case study is shown without its name."
    titled = _write(api, report, charts=[chart | {"widget": chart["widget"] | {"title": "Our votes at Company X"}}])
    named = [p for p in titled["open_points"] if "Company X" in p["question"]]
    assert named == [{"section": "p4", "question": says.format("Our votes at Company X"), "proposal": None}]
    report = _filled(api, _write(api, titled, charts=[chart | {"widget": chart["widget"] | {"title": "Votes"}}]))
    good = _drawn(report)[0]

    def review(status=200, **drawn):
        return api("POST", f"/reports/{report['id']}/review", status, json={"version": report["version"], "pictures": [good | drawn]})

    for wrong in ({"rows": [["Company X", 1]]}, {"subtitle": "Company X, 2026."}, {"columns": ["Group", "Company X"]}, {"png": _png(), "words": "At Company X 3"},
                  {"png": _png(), "rows": [["Company X", 1]]}):  # a picture that does not say what is in it
        assert review(422, **wrong)["detail"] == says.format("Votes")
    assert JsonDocumentRepo(db, PICTURES).list_keys() == []
    _name(db, one.id, "named", released="named")
    sent = review(png=_png(), words="At Company X 3")
    _name(db, one.id, "anonymous", released="anonymous")
    assert "Send it back" in _step(api, sent, "approve", 409, user=APPROVER)["detail"]


@needs_pg
def test_rows_a_picture_does_not_show_are_not_read_for_names(db, api, one):  # noqa: F811
    _name(db, one.id, "anonymous", released="anonymous")
    report = _new(api)
    report = _filled(api, _write(api, report, charts=report["code"]["charts"][3:4]))
    drawn = [_drawn(report)[0] | {"png": _png(), "words": "Pay 3", "rows": [["Company X", 1]]}]
    assert api("POST", f"/reports/{report['id']}/review", json={"version": report["version"], "pictures": drawn})["state"] == "in_review"


@pytest.mark.parametrize("extra", [{"filters": {"year": [Y0 - 1], "region": ["Europe (ex-UK)"]}}, {"values": False}])
@needs_pg
def test_a_chart_keeps_how_it_is_looked_at(db, api, extra):  # noqa: F811
    report = _new(api)
    stored = _write(api, report, charts=[report["code"]["charts"][3] | extra])["code"]["charts"][0]
    assert {k: (v if k != "filters" else {f: v[f] for f in extra["filters"]}) for k, v in stored.items() if k in extra} == extra
