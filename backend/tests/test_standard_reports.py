"""Standard reports, slice 3 (spec fast-rfp-and-reports: AC-51..AC-80): the API, the four reports, the four formats."""

from __future__ import annotations

import io
import json
from datetime import date, datetime
from types import SimpleNamespace

import pytest
from docx import Document
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from pptx import Presentation
from sqlalchemy import select, update
from typer.testing import CliRunner

from arp.api.auth import Principal, authorize, current_user
from arp.api.deps import get_portfolio_store, get_run_store, settings_dep
from arp.api.main import app
from arp.cli.db import db_app
from arp.config import Settings
from arp.db import models as m
from arp.db.companies import resolve
from arp.db.postgres_models import VoteDecisionModel, VoteItemModel, VoteMeetingModel
from arp.db.runs import RunStore
from arp.db.session import transaction
from arp.reporting.standard import project_results as pr
from arp.reporting.standard.content import (
    Chart,
    Label,
    Num,
    Quoted,
    ReportContent,
    Section,
    Series,
    Table,
    display,
    prepare,
    said,
    sentence_text,
)
from arp.stewardship.universe import HouseUniverseSetting
from arp.storage.postgres_engagement_store import PostgresEngagementStore

pytestmark = pytest.mark.usefixtures("pg")  # reports are rows in Postgres

URL = "/api/reports/standard"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@pytest.fixture
def settings(tmp_path, pg):
    return Settings(anthropic_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache", postgres_dsn=pg)


@pytest.fixture
def client(settings, pg):
    app.dependency_overrides[settings_dep] = lambda: settings
    app.dependency_overrides[get_run_store] = lambda: RunStore(pg, settings.runs_dir)
    yield TestClient(app)
    for dep in (settings_dep, get_run_store, current_user):
        app.dependency_overrides.pop(dep, None)


def _post(client, report: str, fmt: str, **scope):
    return client.post(f"{URL}/{report}", json={"format": fmt, "scope": scope})


def _sheet_text(response) -> str:
    ws = load_workbook(io.BytesIO(response.content)).active
    return "\n".join(str(c.value) for row in ws.iter_rows() for c in row if c.value is not None)


def _issue(pg, company: str, theme: str, opened: str, status: str | None = None, closed_on: str | None = None):
    store = PostgresEngagementStore(pg)
    record, issue = store.open_issue(company.lower(), company, theme=theme)
    with transaction(pg) as s:
        from arp.db.postgres_models import StwEngagementModel, StwEventModel

        s.execute(update(StwEngagementModel).where(StwEngagementModel.engagement_id == issue.issue_id).values(
            started_at=datetime.fromisoformat(opened + "T10:00:00+00:00"), status=status or "open"))
        if closed_on:
            s.add(StwEventModel(source="app", company_id=company.lower(), event_type="issue_status_changed",
                                detail={"issue_id": issue.issue_id, "status": status}, at=datetime.fromisoformat(closed_on + "T10:00:00+00:00")))
    return issue.issue_id


# --- the list and the errors (AC-51, AC-68..AC-71) ---


def test_four_reports_each_with_four_formats(client):  # AC-51
    body = client.get(URL).json()
    assert [r["id"] for r in body] == ["stewardship", "voting-season", "company", "project-results"]
    assert all(r["formats"] == ["pptx", "docx", "pdf", "xlsx"] for r in body)


def test_errors(client):  # AC-68, AC-69, AC-70, AC-71
    assert _post(client, "nope", "xlsx").status_code == 404
    unknown = _post(client, "company", "xlsx", company="no-such-company")
    assert (unknown.status_code, unknown.json()["detail"]) == (404, "Unknown company.")
    assert _post(client, "voting-season", "xlsx").status_code == 422
    assert _post(client, "project-results", "xlsx", project="nope").json()["detail"] == "Unknown project."
    app.dependency_overrides.pop(authorize, None)  # the real role check, on the user below
    app.dependency_overrides[current_user] = lambda: Principal(user_id="v", name="V", role="viewer")
    assert _post(client, "voting-season", "xlsx", year=2026).status_code == 403


# --- stewardship (AC-52..AC-56, AC-77) ---


@pytest.fixture
def issues(pg):
    HouseUniverseSetting(pg).set("portfolio", "test")
    _issue(pg, "Alpha", "climate_change", "2025-03-01")
    _issue(pg, "Beta", "board_pay", "2026-02-01", "stalled")
    _issue(pg, "Gamma", "tax", "2026-04-01", "closed", "2026-06-01")
    _issue(pg, "Delta", "tax", "2024-01-10", "closed", "2025-05-01")
    _issue(pg, "Epsilon", "tax", "2027-01-05")


def test_stewardship_counts_the_year(client, issues):  # AC-52
    r = _post(client, "stewardship", "xlsx", year=2026)
    assert r.status_code == 200 and r.headers["content-type"] == XLSX
    text = _sheet_text(r)
    assert "3 engagement issues were active in 2026: 2 open and 1 closed." in text
    assert "Alpha" in text and "Beta" in text and "Gamma" in text and "Delta" not in text and "Epsilon" not in text


def test_closed_without_a_status_event(client, pg):  # AC-53
    HouseUniverseSetting(pg).set("portfolio", "test")
    _issue(pg, "Zeta", "tax", "2025-02-01", "closed")
    text = _sheet_text(_post(client, "stewardship", "xlsx", year=2026))
    assert "close date not recorded" in text and "1 closed" in text


def _text_of(fmt: str, data: bytes) -> str:
    """Every word a file shows."""
    if fmt == "pdf":
        import pymupdf

        return "\n".join(page.get_text() for page in pymupdf.open(stream=data, filetype="pdf"))
    if fmt == "docx":
        doc = Document(io.BytesIO(data))
        return "\n".join([p.text for p in doc.paragraphs] + [c.text for t in doc.tables for row in t.rows for c in row.cells])
    shapes = [sh for s in Presentation(io.BytesIO(data)).slides for sh in s.shapes]
    return "\n".join([sh.text_frame.text for sh in shapes if sh.has_text_frame] + [c.text for sh in shapes if sh.has_table for row in sh.table.rows for c in row.cells])


@pytest.mark.parametrize("fmt, media", [("pptx", "presentationml"), ("docx", "wordprocessingml"), ("pdf", "application/pdf")])
def test_stewardship_in_every_format(client, issues, fmt, media):  # AC-54
    r = _post(client, "stewardship", fmt, year=2026)
    assert r.status_code == 200 and media in r.headers["content-type"]
    text = _text_of(fmt, r.content)
    assert all(name in text for name in ("Alpha", "Beta", "Gamma")) and "Delta" not in text


def test_the_sample_universe_is_refused(client, pg):  # AC-55, AC-56
    HouseUniverseSetting(pg).set("sample", "test")
    refused = "This report needs real holdings. The house universe is set to the sample."
    for r in (_post(client, "stewardship", "xlsx", year=2026), client.get("/api/stewardship/report")):
        assert (r.status_code, r.json()["detail"]) == (409, refused)
    assert _post(client, "voting-season", "xlsx", year=2026).status_code == 200  # not blocked


def test_the_old_report_is_unchanged_on_a_portfolio(client, pg):  # AC-77
    HouseUniverseSetting(pg).set("portfolio", "test")
    body = client.get("/api/stewardship/report").json()
    assert body["client"] == "House programme" and set(body) == {"client", "as_of", "summary", "sectors", "engagements", "notes"}


# --- voting season (AC-57, AC-58) ---


def _vote(s, meeting: str, when: str, items: list[tuple[str, bool, str | None]], source: str = "t"):
    s.add(VoteMeetingModel(meeting_id=meeting, source=source, external_id=meeting, issuer_name="Vote Co", meeting_date=datetime.fromisoformat(when + "T09:00:00+00:00"), country="DE"))
    s.flush()
    for i, (number, against, rationale) in enumerate(items):
        s.add(VoteItemModel(item_id=f"{meeting}-{i}", source="t", external_id=f"{meeting}-{i}", meeting_id=meeting, item_number=number,
                            description=f"Item {number}", categories=["Remuneration"]))
        s.flush()
        s.add(VoteDecisionModel(decision_id=f"{meeting}-{i}-d", source="t", external_id=f"{meeting}-{i}-d", item_id=f"{meeting}-{i}",
                                vote="Against" if against else "For", against_management=against, rationale=rationale))


@pytest.fixture
def votes(pg):
    with transaction(pg) as s:
        _vote(s, "m26", "2026-05-10", [("1", False, None), ("2", True, "Pay rose by 40 %"), ("3", False, None), ("4", True, "Too long"), ("5", False, None)])
        _vote(s, "m25", "2025-05-10", [("1", True, "Old")])


def test_voting_season_numbers(client, votes):  # AC-57, AC-58
    r = _post(client, "voting-season", "xlsx", year=2026)
    text = _sheet_text(r)
    assert "1 meeting in 2026 with 5 items." in text
    assert "5 items were voted, 2 of them against management (40.0 % of all items)." in text
    assert "Pay rose by 40 %" in text and "Old" not in text
    for fmt in ("pptx", "docx", "pdf"):
        assert "Pay rose by 40 %" in _text_of(fmt, _post(client, "voting-season", fmt, year=2026).content)


def test_voting_season_leaves_out_the_filed_votes_of_the_index_fund(client, pg):
    """The same meeting is stored twice, as our own vote and in the public filing; the votes page counts it once."""
    with transaction(pg) as s:
        _vote(s, "own", "2026-05-10", [("1", False, None), ("2", True, "Our reason")], source="vds")
        _vote(s, "filed", "2026-05-10", [("1", False, None), ("2", False, None), ("3", True, "Their reason")], source="npx_urth_demo")
    text = _sheet_text(_post(client, "voting-season", "xlsx", year=2026))
    assert "1 meeting in 2026 with 2 items." in text
    assert "Our reason" in text and "Their reason" not in text


# --- company (AC-59..AC-64, AC-76) ---

STRATA = {
    "generated_at": "2026-12-05T08:24:49Z",
    "msci_world": {"constituents": [{
        "isin": "US0000000001", "name": "Alpha Supply Inc", "country": "United States", "sector": "Industrials", "industry": "Chemicals",
        "nace21": "20.11", "sec_cik": "0000000001", "ticker": "AAA", "live_company_id": None,
        "fin": {"fy": 2025, "rev_m": 1000, "capex_m": 100, "rnd_m": 50, "fin_tier": "tier2_sec_xbrl",
                "history": [{"fy": 2023, "rev_m": 800}]}}]},
    "companies": [],
}


@pytest.fixture
def alpha(pg, tmp_path):
    (tmp_path / "d.json").write_text(json.dumps(STRATA))
    assert CliRunner().invoke(db_app, ["companies", "import-strata", "--dataset", str(tmp_path / "d.json")]).exit_code == 0
    with transaction(pg) as s:
        return str(resolve(s, [("ISIN", "US0000000001")], name="", allow_create=False).company_id)


def _fact(pg, company_id: str, metric: str, year: int | None = None):
    f = m.CompanyFact
    with transaction(pg) as s:
        q = select(f).where(f.company_id == company_id, f.field_id.like(f"%:{metric}"), f.basis == "")
        return [(r.id, r.observation_id) for r in s.scalars(q) if year is None or r.period_end.year == year]


def test_company_shows_approved_values_only(client, pg, alpha):  # AC-59, AC-60
    text = _sheet_text(_post(client, "company", "xlsx", company=alpha))
    assert "1000" in text and "800" in text
    fact_id, _ = _fact(pg, alpha, "revenue", 2025)[0]
    with transaction(pg) as s:
        s.execute(update(m.CompanyFact).where(m.CompanyFact.id == fact_id).values(status=m.FactStatus.PENDING_REVIEW))
    after = _sheet_text(_post(client, "company", "xlsx", company=alpha))
    assert "1000" not in after and "800" in after
    assert "1 value is still in review and not shown" in after


def test_company_chart_has_a_gap_for_a_missing_year(client, alpha):  # AC-62
    prs = Presentation(io.BytesIO(_post(client, "company", "pptx", company=alpha).content))
    charts = [sh.chart for s in prs.slides for sh in s.shapes if sh.has_chart]
    assert [list(c.plots[0].categories) for c in charts][0] == ["2023", "2024", "2025"]
    assert list(charts[0].plots[0].series[0].values) == [800.0, None, 1000.0]


def test_company_leaves_out_simulated_values(client, pg, alpha):  # AC-63
    with transaction(pg) as s:
        source = m.DataSource(slug="simulated", name="Simulated", kind=m.SourceKindDS.FILE, licence=m.Licence.INTERNAL_ONLY)
        s.add(source)
        s.flush()
        _, observation_id = _fact(pg, alpha, "capex")[0]
        s.execute(update(m.FieldObservation).where(m.FieldObservation.id == observation_id).values(source_id=source.source_id))
    text = _sheet_text(_post(client, "company", "xlsx", company=alpha))
    assert "1 simulated value is not shown" in text and "100" not in text.replace("1000", "")


def test_company_without_engagements(client, alpha):  # AC-64
    doc = Document(io.BytesIO(_post(client, "company", "docx", company=alpha).content))
    paragraphs = [p.text for p in doc.paragraphs]
    assert paragraphs[paragraphs.index("Engagements") + 1] == "No data for this period."


def test_a_name_that_looks_like_a_formula_stays_text(client, pg, alpha):  # AC-76
    with transaction(pg) as s:
        s.execute(update(m.Company).where(m.Company.id == alpha).values(name="=1+1"))
    ws = load_workbook(io.BytesIO(_post(client, "company", "xlsx", company=alpha).content)).active
    cell = next(c for row in ws.iter_rows() for c in row if c.value == "=1+1")
    assert cell.data_type == "s"


# --- project results and the content model (AC-65..AC-67, AC-72..AC-75) ---


def _project(n: int = 5) -> pr.ProjectInputs:
    statuses = ["approved", "unreviewed", "calculated", "not_disclosed", "needs_you"]
    rows = [(f"Company {i}", {"f1": pr.ResultCellIn(1.5 + i, "t", statuses[i % 5])}) for i in range(n)]
    return pr.ProjectInputs("ESG", 2025, [("f1", "Field one")], rows)


def test_project_results_counts_and_marks():  # AC-65
    from arp.reporting.standard import xlsx

    content = pr.build(_project(), date(2026, 12, 22))
    slots = [s.value for s in xlsx.cells(content)]
    assert 3 in slots and any(isinstance(s, float) and abs(s - 100 / 3) < 1e-9 for s in slots)
    text = "\n".join(str(s) for s in slots)
    for mark in ("not reviewed", "calculated", "not disclosed", "1 value is still in review and not shown"):
        assert mark in text


def test_project_results_cut_in_decks_but_not_in_excel():  # AC-66, AC-67
    content = pr.build(_project(250), date(2026, 12, 22))
    deck = prepare(content, "pptx")
    assert any("Showing 60 of 250. The Excel file has all rows." in sentence_text(s) for sec in deck.sections for s in sec.sentences)
    assert len(next(s for s in prepare(content, "xlsx").sections if s.heading == "Values per company").table.rows) == 250


def test_a_digit_in_plain_text_is_refused():  # AC-74
    with pytest.raises(ValueError):
        Section("Votes", (("We voted 12 times",),))
    assert said("We voted ", Num(12, "int", "votes"), " times")


def test_number_formats():  # AC-75
    shown = [display(Num(38.26, f, "x", unit="EUR m")) for f in ("int", "dec1", "pct1", "amount", "number")]
    assert shown == ["38", "38.3", "38.3 %", "38.3 EUR m", "38.26"]
    assert display(Num(-0.04, "dec1", "x")) == "0.0" and display(Num(1240, "int", "x")) == "1,240"


def test_a_long_cell_is_cut_in_decks_only():
    long = "x" * 120
    content = ReportContent("T", "S", date(2026, 1, 1), (Section("H", table=Table(("A",), ((Quoted(long, "q"),),))),))
    assert prepare(content, "pdf").sections[0].table.rows[0][0].text == "x" * 89 + "…"
    assert prepare(content, "docx").sections[0].table.rows[0][0].text == long


def test_pptx_needs_no_browser_but_pdf_does(client, alpha, monkeypatch):  # AC-72, AC-73
    monkeypatch.setenv("ARP_CHROMIUM_PATH", "/no/such/chromium")
    assert _post(client, "company", "pptx", company=alpha).status_code == 200
    r = _post(client, "company", "pdf", company=alpha)
    assert r.status_code == 503 and "Chromium is not available" in r.json()["detail"]


def test_a_chart_has_one_series_per_category():
    with pytest.raises(ValueError):
        Chart("bar", "X", ("a", "b"), (Series("s", (None,)),))
    assert Label("2024").text == "2024"


def test_pptx_table_headers_are_not_upper_cased():
    from arp.reporting.standard import stewardship
    from arp.reporting.standard.deck import render_pptx

    line = stewardship.IssueLine("Acme", "climate_transition", date(2026, 3, 1), False, None, "Letter sent", False, False, False)
    prs = Presentation(io.BytesIO(render_pptx(stewardship.build(2026, date(2026, 12, 22), [line]))))
    headers = [c.text for sl in prs.slides for sh in sl.shapes if sh.has_table for c in sh.table.rows[0].cells]
    assert "Theme" in headers and "THEME" not in headers


# --- the review of PR 882: tables that fit, units, bounds, tests for the rows that had none ---


def _long_rows(n: int = 12) -> ReportContent:
    columns = tuple(f"Column {c}" for c in range(6))
    rows = tuple(tuple(Label(f"R{i:02d}C{c} " + "lorem ipsum dolor sit amet " * 6) for c in range(6)) for i in range(n))
    return prepare(ReportContent("Long", "Rows", date(2026, 12, 22), (Section("Votes", table=Table(columns, rows)),)), "pdf")


def test_twelve_long_rows_fit_a_slide_in_pdf_and_pptx():
    import asyncio

    from arp.reporting.browser import measure
    from arp.reporting.standard.deck import deck_html, render_pdf, render_pptx, slides_of

    content = _long_rows()
    assert asyncio.run(measure(deck_html(content))) == []
    table_slides = [sp for sp in slides_of(content) if sp.kind == "table"]
    assert [len(sp.rows) for sp in table_slides] == [12] and abs(sum(table_slides[0].widths) - 1) < 1e-9
    assert all(len(cell) <= 60 for row in table_slides[0].rows for cell in row)  # one line of its column
    pdf = _text_of("pdf", render_pdf(content))
    pptx = _text_of("pptx", render_pptx(content))
    for i in range(12):
        assert f"R{i:02d}C0" in pdf and f"R{i:02d}C5" in pptx
    shapes = [sh for sl in Presentation(io.BytesIO(render_pptx(content))).slides for sh in sl.shapes if sh.has_table]
    assert [c.width / shapes[0].width for c in shapes[0].table.columns] == pytest.approx(table_slides[0].widths, abs=1e-4)


def test_a_mixed_table_cuts_only_its_wide_column():
    import asyncio

    from arp.reporting.browser import measure
    from arp.reporting.standard.deck import deck_html, render_pdf, render_pptx, slides_of

    columns = ("Date", "Vote", "Against", "Rationale")
    rows = tuple((Label(f"2026-05-{i + 1:02d}"), Label("against"), Label("12"), Label("The board did not explain the pay rise " * 5)) for i in range(12))
    content = prepare(ReportContent("Mixed", "Rows", date(2026, 12, 22), (Section("Votes", table=Table(columns, rows)),)), "pdf")
    spec = next(sp for sp in slides_of(content) if sp.kind == "table")
    assert [r[:3] for r in spec.rows] == [r[:3] for r in [tuple(c.text for c in row[:3]) for row in rows]]  # date, vote and number whole
    assert spec.rows[0][3].endswith("…") and asyncio.run(measure(deck_html(content))) == []
    assert all(f"2026-05-{i + 1:02d}" in _text_of("pdf", render_pdf(content)) for i in range(12))
    table = next(sh for sl in Presentation(io.BytesIO(render_pptx(content))).slides for sh in sl.shapes if sh.has_table)
    assert [c.width / table.width for c in table.table.columns] == pytest.approx(spec.widths, abs=1e-4)
    assert min(spec.widths) > 0.05


def test_a_year_outside_the_calendar_is_a_422(client):
    assert _post(client, "stewardship", "xlsx", year=0).status_code == 422
    assert _post(client, "voting-season", "xlsx", year=20000).status_code == 422


def test_revenue_in_two_units_has_no_growth_and_no_chart():
    from arp.reporting.standard import company

    inputs = company.CompanyInputs(
        "Acme", None, None, {"revenue": {2023: (800.0, "JPY million"), 2025: (1000.0, "USD million")}}, None, [], None, [], [], [], 0, 0)
    section = next(sec for sec in company.build(inputs, date(2026, 12, 22)).sections if sec.heading == "Revenue")
    assert section.sentences == () and section.chart is None
    assert all(row[2] is None for row in section.table.rows)


def test_a_falling_revenue_is_not_said_to_grow():
    from arp.reporting.standard import company

    inputs = company.CompanyInputs("Acme", None, None, {"revenue": {2024: (100.0, "USD million"), 2025: (90.0, "USD million")}}, None, [], None, [], [], [], 0, 0)
    section = next(sec for sec in company.build(inputs, date(2026, 12, 22)).sections if sec.heading == "Revenue")
    assert "grew" not in sentence_text(section.sentences[0])


def test_an_excel_error_name_stays_text(client, pg, alpha):
    with transaction(pg) as s:
        s.execute(update(m.Company).where(m.Company.id == alpha).values(name="#N/A"))
    ws = load_workbook(io.BytesIO(_post(client, "company", "xlsx", company=alpha).content)).active
    assert next(c for row in ws.iter_rows() for c in row if c.value == "#N/A").data_type == "s"


def test_two_period_ends_in_one_year_show_the_latest(client, pg, alpha):  # AC-60
    fact_id, _ = _fact(pg, alpha, "revenue", 2023)[0]
    with transaction(pg) as s:
        s.execute(update(m.CompanyFact).where(m.CompanyFact.id == fact_id).values(period_end=date(2025, 6, 30)))
    text = _sheet_text(_post(client, "company", "xlsx", company=alpha))
    assert "1000" in text and "800" not in text


def test_a_segment_in_review_is_not_shown(client, pg, alpha):  # AC-61
    fact_id, _ = _fact(pg, alpha, "revenue", 2023)[0]
    with transaction(pg) as s:
        s.execute(update(m.CompanyFact).where(m.CompanyFact.id == fact_id).values(basis="operating_segment:Wind"))
    shown = _sheet_text(_post(client, "company", "xlsx", company=alpha))
    assert "operating segment" in shown and "Wind" in shown and "800" in shown  # the axis is words, the value has its unit
    with transaction(pg) as s:
        s.execute(update(m.CompanyFact).where(m.CompanyFact.id == fact_id).values(status=m.FactStatus.PENDING_REVIEW))
    hidden = _sheet_text(_post(client, "company", "xlsx", company=alpha))
    assert "Wind" not in hidden and "1 value is still in review and not shown" in hidden


def test_standard_routes_do_not_take_the_saved_reports(client, tmp_path):  # AC-78
    from arp.api.deps import get_reporting_store
    from arp.schemas.reporting import ReportManifest
    from arp.storage.reporting_store import ReportingStore

    store = ReportingStore(tmp_path / "reports", tmp_path / "templates")
    manifest = ReportManifest(title="Saved deck")
    store.save_manifest(manifest)
    app.dependency_overrides[get_reporting_store] = lambda: store
    try:
        body = client.get(f"/api/reports/{manifest.report_id}").json()
    finally:
        app.dependency_overrides.pop(get_reporting_store, None)
    assert body["report_id"] == manifest.report_id and body["title"] == "Saved deck"
    assert [r["id"] for r in client.get(URL).json()][0] == "stewardship"


def test_a_long_chart_label_wraps_or_ends_in_an_ellipsis():
    from arp.reporting.standard.chart_svg import _label

    text = "HUMAN RIGHTS OR HUMAN CAPITAL/WORKFORCE"
    assert _label(text, 560, two_lines=True) == ["HUMAN RIGHTS OR HUMAN", "CAPITAL/WORKFORCE"]
    assert _label(text, 560, two_lines=False)[0].endswith("…")
    assert _label("Tax", 560, two_lines=False) == ["Tax"]


def _extracted_capex(pg, company_id: str, status, year: int = 2025, value: float = 11_900_000_000, unit: str = "EUR"):
    """An extracted `tc_capex_total`, next to the provider figures; its basis is a text, as in the demo pack."""
    _, observation_id = _fact(pg, company_id, "capex", year)[0]
    with transaction(pg) as s:
        s.merge(m.Field(field_id="tc_capex_total", kind=m.FieldKind.EXTRACTED))
        s.flush()
        s.add(m.CompanyFact(company_id=company_id, field_id="tc_capex_total", period_end=date(year, 12, 31), basis="Total CapEx pursuant to the Taxonomy Regulation", value=value / 1e9, canonical_value=value,
                            canonical_unit=unit, status=status, observation_id=observation_id))


def _without_provider_capex(pg, company_id: str):
    with transaction(pg) as s:
        for fact_id, _ in _fact(pg, company_id, "capex"):
            s.execute(update(m.CompanyFact).where(m.CompanyFact.id == fact_id).values(status=m.FactStatus.PENDING_REVIEW))


def test_an_approved_extracted_capex_is_shown_when_the_provider_has_none(client, pg, alpha):
    _without_provider_capex(pg, alpha)
    _extracted_capex(pg, alpha, m.FactStatus.APPROVED)
    text = _sheet_text(_post(client, "company", "xlsx", company=alpha))
    assert "11900" in text and "100" not in text.replace("1000", "").replace("11900", "")
    assert "Capex of 2025 is taken from the company's report, not from the data provider." in text


def test_provider_capex_has_no_note_about_the_company_report(client, alpha):
    assert "taken from the company's report" not in _sheet_text(_post(client, "company", "xlsx", company=alpha))


def test_extracted_capex_in_review_says_so_instead_of_no_data(client, pg, alpha):
    _without_provider_capex(pg, alpha)
    _extracted_capex(pg, alpha, m.FactStatus.PENDING_REVIEW)
    doc = Document(io.BytesIO(_post(client, "company", "docx", company=alpha).content))
    paragraphs = [p.text for p in doc.paragraphs]
    assert paragraphs[paragraphs.index("Capex and R&D") + 1] == "A value is still in review and not shown."  # R&D is shown, capex is not
    assert "11900" not in "\n".join(paragraphs)


def test_the_provider_capex_wins_over_an_extracted_one(client, pg, alpha):
    _extracted_capex(pg, alpha, m.FactStatus.APPROVED)
    text = _sheet_text(_post(client, "company", "xlsx", company=alpha))
    assert "100" in text and "11900" not in text


def test_extracted_capex_in_dollars_is_shown_in_millions(client, pg, alpha):
    _without_provider_capex(pg, alpha)
    _extracted_capex(pg, alpha, m.FactStatus.APPROVED, value=3_422_000_000, unit="USD")
    text = _sheet_text(_post(client, "company", "xlsx", company=alpha))
    assert "3422" in text and "3422000000" not in text


def test_two_different_extracted_capex_values_for_a_year_show_none(client, pg, alpha):
    _without_provider_capex(pg, alpha)
    _extracted_capex(pg, alpha, m.FactStatus.APPROVED, value=3_422_000_000, unit="USD")
    with transaction(pg) as s:
        fact = s.scalars(select(m.CompanyFact).where(m.CompanyFact.field_id == "tc_capex_total")).one()
        s.add(m.CompanyFact(company_id=alpha, field_id="tc_capex_total", period_end=fact.period_end, basis="Eligible CapEx", value=1.0, canonical_value=1_000_000_000,
                            canonical_unit="USD", status=m.FactStatus.APPROVED, observation_id=fact.observation_id))
    text = _sheet_text(_post(client, "company", "xlsx", company=alpha))
    assert "3422" not in text


def test_a_report_with_a_wrong_number_is_not_released(client, issues, monkeypatch, caplog):  # AC-91
    from arp.api.routers import standard_reports as router
    from arp.reporting.standard import xlsx

    def wrong(fmt, content):
        book = load_workbook(io.BytesIO(xlsx.render(content)))
        cell = next(c for row in book.worksheets[0].iter_rows() for c in row if isinstance(c.value, (int, float)) and not isinstance(c.value, bool))
        cell.value += 1
        out = io.BytesIO()
        book.save(out)
        return out.getvalue()

    monkeypatch.setattr(router, "_render", wrong)
    response = _post(client, "stewardship", "xlsx", year=2026)
    body = response.json()
    assert response.status_code == 409 and response.headers["content-type"].startswith("application/json")
    assert body["detail"] == "The report was not released: 1 figures do not match the data."
    assert [set(x) for x in body["misses"]] == [{"where", "text", "expected", "reason"}]
    assert body["misses"][0]["reason"] == "different" and "not released" in caplog.text


# --- company-page slice 4: what the Overview says (AC-63, AC-73) ---

@pytest.mark.parametrize("roles, sees_holdings", [(["holdings_reader"], True), ([], False)])
def test_fact_sheet_names_the_rating_the_risks_and_the_holders(client, pg, alpha, monkeypatch, roles, sees_holdings):
    from arp.api import company_overview_inputs as overview
    from arp.db.company_view import HolderOut

    monkeypatch.setattr(overview.transition.ratings, "by_company", lambda ref: [{"name": f"Transition of {ref}", "letter": "BB"}])
    monkeypatch.setattr(overview.view, "risk_factors", lambda s, c: SimpleNamespace(risks=[SimpleNamespace(theme=t) for t in ("other", "supply_chain", "cyber")]))
    monkeypatch.setattr(overview.view, "holders_of", lambda *a: [
        HolderOut(holder_id=h, kind="portfolio", as_of_date="2026-12-01", weight_pct=w) for h, w in (("small", 1.0), ("large", 5.37))])
    store = SimpleNamespace(list_portfolios=lambda: [SimpleNamespace(portfolio_id="large", name="Tech leaders")])
    app.dependency_overrides[get_portfolio_store] = lambda: store
    app.dependency_overrides[current_user] = lambda: Principal(user_id="a", name="a", role="analyst", roles=roles)
    try:
        text = _sheet_text(_post(client, "company", "xlsx", company=alpha))
    finally:
        app.dependency_overrides.pop(get_portfolio_store)
    assert "Rating: Transition of isin_US0000000001" in text and "BB" in text and "Supply chain" in text and "Cyber security" in text and "Other" not in text and "AAA" in text
    assert ("Held in" in text, "Tech leaders" in text) == (sees_holdings, sees_holdings)
    if sees_holdings:
        assert text.index("Tech leaders") < text.index("small")
