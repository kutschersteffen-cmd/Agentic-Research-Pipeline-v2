"""Extract missing values (spec company-page, slice 5): the gaps of a company, their states and the runs that fill them."""

from __future__ import annotations

import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update

from arp.api.auth import Principal, authorize, current_user
from arp.api.main import app
from arp.api.report_inputs import company_report
from arp.config import get_settings
from arp.db import models as m
from arp.db.companies import ensure_universe_company, resolve
from arp.db.fields import SchemaRegistry
from arp.db.observations import ObservationIn, record
from arp.db.session import transaction
from arp.domains.argus.company_gaps import GAPS
from arp.extraction import checked_group, pipeline
from arp.presets.registry import install_preset
from arp.reporting.standard.content import cell_text, sentence_text
from arp.schemas.datapoints import ExtractedField, ValueState

FY25 = date(2025, 12, 31)


@pytest.fixture
def client(pg, tmp_path, monkeypatch):
    (tmp_path / "standins").mkdir()
    for name, value in (("DOCUMENTS_DIR", tmp_path / "documents"), ("RUNS_DIR", tmp_path / "runs"), ("CACHE_DIR", tmp_path / "cache"),
                        ("STANDINS_DIR", tmp_path / "standins"), ("ANTHROPIC_API_KEY", ""), ("GEMINI_API_KEY", "")):
        monkeypatch.setenv(f"ARP_{name}", str(value))
    get_settings.cache_clear()
    return TestClient(app)


@pytest.fixture
def acme(pg) -> UUID:
    with transaction(pg) as s:
        return ensure_universe_company(s, "acme", name="Acme Corp")


def _report(folder: str = "acme", name: str = "ar.html", kind: str = "annual_report", stored: str | None = None):
    path = get_settings().documents_dir / folder / kind / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("<html><body><h1>Acme Corp annual report 2025</h1><p>Acme Corp makes test goods. It employs 1,200 people.</p></body></html>")
    if stored:
        seconds = time.mktime(date.fromisoformat(stored).timetuple())
        os.utime(path, (seconds, seconds))
    return path


def _release(*gaps: str) -> None:
    registry = SchemaRegistry()
    for gap in gaps:
        saved = install_preset(GAPS[gap][1], registry)
        registry.release(saved.schema_id, saved.version)
        for f in saved.fields:
            registry.record_first_audit(f.field_id, f.version, "auditor")


def _fact(pg, company: UUID, field_id: str, value, *, route=m.Route.AUTO_ACCEPT, basis="", run_id=None, end=FY25):
    with transaction(pg) as s:
        if run_id and s.get(m.Run, run_id) is None:
            s.add(m.Run(run_id=run_id, run_type="extraction", status=m.RunStatus.COMPLETED))
            s.flush()
        record(s, [ObservationIn(company_id=company, field_id=field_id, field_version=1, source_kind=m.SourceKind.EXTRACTION, period_end=end,
                                 basis=basis, value=value, value_state=m.ValueState.FOUND, route=route, run_id=run_id,
                                 canonical_value=value if isinstance(value, int) else None)])


def _run(pg, company: UUID, gap: str, run_id: str, status: m.RunStatus):
    with transaction(pg) as s:
        s.add(m.Run(run_id=run_id, run_type="extraction", status=status, params={"schema_id": GAPS[gap][1]}, company_count=1))
        s.flush()
        s.add(m.RunCompany(run_id=run_id, company_id=company, ordinal=0, ref={}))


def _gaps(client, company) -> dict[str, dict]:
    r = client.get(f"/api/companies/{company}/gaps")
    assert r.status_code == 200, r.text
    return {g["id"]: g for g in r.json()["gaps"]}


def _extract(client, company, *gaps: str):
    return client.post(f"/api/companies/{company}/gaps/extract", json={"gaps": list(gaps)})


def _runs(pg) -> int:
    with transaction(pg) as s:
        return s.scalar(select(func.count()).select_from(m.Run))


def test_a_company_with_nothing_misses_everything(client, acme, pg):  # AC-39, AC-40
    body = client.get(f"/api/companies/{acme}/gaps").json()
    assert body["document"] is None
    assert [(g["id"], g["label"], g["state"], g["note"], g["released"]) for g in body["gaps"]] == [
        ("profile", "Company profile", "missing", None, False), ("segments", "Revenue by segment", "missing", None, False),
        ("transition", "Transition values", "missing", None, False)]
    r = _extract(client, acme, "segments")
    assert (r.status_code, r.json()["detail"], _runs(pg)) == (409, "Upload an annual report first.", 0)
    assert client.get("/api/companies/ISIN:XX0000000000/gaps").status_code == 404


def test_a_started_extraction_runs_and_blocks_a_second_one(client, acme, pg):  # AC-41, AC-42
    _report()
    _release("segments", "profile")
    r = _extract(client, acme, "segments")
    assert r.status_code == 202, r.text
    gap = _gaps(client, acme)["segments"]
    assert (gap["state"], gap["run_id"]) == ("running", r.json()["runs"]["segments"])
    again = _extract(client, acme, "profile", "segments")
    assert (again.status_code, again.json()["detail"], _runs(pg)) == (409, "This extraction is already running.", 1)


def test_profile_and_segments_together_start_one_run(client, acme, pg):  # spec nine-fact-schemas, AC-34
    _report()
    _release("profile")  # the segment schema need not be released: the profile run reads the same seven fields
    runs = _extract(client, acme, "segments", "profile").json()["runs"]
    assert (runs["profile"], _runs(pg)) == (runs["segments"], 1)
    with transaction(pg) as s:
        assert s.get(m.Run, runs["profile"]).params["schema_id"] == "sch_company_profile"
    gaps = _gaps(client, acme)
    assert [(gaps[g]["state"], gaps[g]["run_id"]) for g in ("profile", "segments")] == [("running", runs["profile"])] * 2
    again = _extract(client, acme, "segments")
    assert (again.status_code, again.json()["detail"], _runs(pg)) == (409, "This extraction is already running.", 1)


def test_requests_at_the_same_moment_start_one_run(client, acme, pg):
    _report()
    _release("segments")
    with ThreadPoolExecutor(3) as pool:
        answers = list(pool.map(lambda _: _extract(client, acme, "segments").status_code, range(3)))
    assert (sorted(answers), _runs(pg)) == ([202, 409, 409], 1)


def test_an_unreleased_schema_and_a_wrong_request_start_nothing(client, acme, pg, monkeypatch):  # AC-43, AC-44
    _report()
    _release("segments")
    r = _extract(client, acme, "segments", "profile")
    assert (r.status_code, r.json()["detail"]) == (409, "An approver must release the schema Company profile first.")
    assert [_extract(client, acme, *g).status_code for g in ((), ("x",))] == [422, 422]
    viewer = Principal(user_id="v", name="V", role="viewer")
    monkeypatch.setitem(app.dependency_overrides, authorize, lambda: viewer)
    monkeypatch.setitem(app.dependency_overrides, current_user, lambda: viewer)
    assert (_extract(client, acme, "segments").status_code, _runs(pg)) == (403, 0)


def test_without_a_model_no_run_is_created(client, acme, pg, monkeypatch):  # AC-71
    _report()
    _release("segments")
    monkeypatch.delenv("ARP_STANDINS_DIR")
    get_settings.cache_clear()
    assert (_extract(client, acme, "segments").status_code, _runs(pg)) == (503, 0)


def test_the_newest_stored_annual_report_is_read(client, acme, pg):
    old = _report(name="old.html", stored="2026-05-01")
    _report(name="new.html", kind="10-K", stored="2026-04-01")
    _report(name="plan.html", kind="transition_plan")
    assert client.get(f"/api/companies/{acme}/gaps").json()["document"] == {"filename": "old.html", "title": "old.html"}
    with transaction(pg) as s:  # its publication date, not the day it was stored, says how old it is
        s.add(m.Document(doc_id="d1", company_id=acme, doc_type="annual_report", title="Report 2024", content_key="k",
                         local_path=str(old), published_at=date(2025, 3, 1)))
    assert client.get(f"/api/companies/{acme}/gaps").json()["document"]["filename"] == "new.html"


def test_a_value_in_review_and_a_filled_gap(client, acme, pg):  # AC-45, AC-46, AC-66
    _fact(pg, acme, "seg_revenue_external", 5, route=m.Route.REVIEW, basis="segment:Grid", run_id="r1")
    _fact(pg, acme, "cp_business_description", "Makes test goods.")
    _fact(pg, acme, "tp_a_headline_1", True)
    gaps = _gaps(client, acme)
    assert list(gaps) == ["profile", "segments"]  # the description alone does not fill the profile
    assert (gaps["segments"]["state"], gaps["segments"]["run_id"], gaps["profile"]["state"]) == ("review", "r1", "missing")
    assert client.get(f"/api/companies/{acme}/ledger", params={"tab": "segments"}).json()["content"]["axes"] == []
    _fact(pg, acme, "cp_employees", 1000, end=date(2024, 12, 31))
    _fact(pg, acme, "cp_employees", 1200)
    assert "profile" not in _gaps(client, acme)
    profile = client.get(f"/api/companies/{acme}/ledger").json()["content"]
    assert (profile["description"]["value"], profile["employees"]["value"], profile["employees"]["fy"]) == ("Makes test goods.", 1200, 2025)


def test_a_value_of_a_projects_copy_of_the_schema_is_shown_and_fills_the_gap(client, acme, pg):
    _fact(pg, acme, "prj__cp_employees", 900)
    _fact(pg, acme, "cp_business_description", "Makes test goods.")
    with transaction(pg) as s:
        s.execute(update(m.FieldDefinition).where(m.FieldDefinition.field_id == "prj__cp_employees")
                  .values(definition=m.FieldDefinition.definition.concat({"source_field_id": "cp_employees"})))
    assert "profile" not in _gaps(client, acme)
    assert client.get(f"/api/companies/{acme}/ledger").json()["content"]["employees"]["value"] == 900


@pytest.mark.parametrize(("typed", "shown"), [("about 118,000", "about 118,000"), (118000, "118,000"), ("", None)])
def test_the_fact_sheet_shows_a_corrected_number_of_employees_as_it_was_typed(client, acme, pg, typed, shown):
    _fact(pg, acme, "cp_employees", 1)
    with transaction(pg) as s:
        s.execute(update(m.CompanyFact).values(value=typed, status=m.FactStatus.EDITED))
    for one_page in (True, False):
        content = company_report(pg, str(acme), FY25, one_page=one_page)
        rows = {cell_text(r[0]): cell_text(r[1]) for sec in content.sections if sec.heading == "At a glance" for r in sec.table.rows}
        assert rows.get("Employees") == shown


@pytest.mark.parametrize(("status", "note"), [
    (m.RunStatus.FAILED, "Last extraction failed."), (m.RunStatus.COMPLETED, "Not found in the last extraction."), (m.RunStatus.CANCELLED, None)])
def test_the_note_says_how_the_newest_run_ended(client, acme, pg, status, note):  # AC-67
    _run(pg, acme, "segments", "r1", status)
    gap = _gaps(client, acme)["segments"]
    assert (gap["state"], gap["note"]) == ("missing", note)


def _provider(pg, axis: str) -> UUID:
    with transaction(pg) as s:
        company = resolve(s, [("ISIN", "DE000TEST0001")], name="Test Werke", allow_create=True).company_id
    _fact(pg, company, "prov:strata_test:revenue", 80, basis=f"{axis}:Europe", end=date(2024, 12, 31))
    return company


def test_the_reports_segments_replace_only_the_providers_segments(client, pg):  # AC-50, AC-51
    company = _provider(pg, "geography")
    assert "segments" in _gaps(client, company)
    _fact(pg, company, "prov:strata_test:revenue", 90, basis="operating_segment:Old", end=date(2024, 12, 31))
    assert "segments" not in _gaps(client, company)
    _fact(pg, company, "seg_revenue_external", 50, basis="segment:Grid", run_id="r1")
    content = client.get(f"/api/companies/{company}/ledger", params={"tab": "segments"}).json()["content"]
    assert [(a["axis"], a["fy"], [i["name"] for i in a["items"]]) for a in content["axes"]] == [("geography", 2024, ["Europe"]), ("segment", 2025, ["Grid"])]

    _fact(pg, company, "cp_business_description", "Makes test goods.")
    _fact(pg, company, "cp_employees", 1200)
    sections = {s.heading: s for s in company_report(pg, str(company), FY25).sections}
    assert [[cell_text(c) for c in row[:2]] for row in sections["Revenue by segment"].table.rows] == [["geography, FY2024", "Europe"], ["segment, FY2025", "Grid"]]
    assert sentence_text(sections["What the company does"].sentences[0]) == "Makes test goods."
    assert ["Employees", "1,200"] in [[cell_text(c) for c in row] for row in sections["At a glance"].table.rows]


def test_every_value_of_such_a_run_waits_for_a_person(client, acme, pg, monkeypatch):  # AC-54
    _report()
    _report(name="other.html", stored="2020-01-01")
    _release("profile")
    monkeypatch.setenv("ARP_JOBS_IN_PROCESS", "true")
    get_settings.cache_clear()
    read: list[str] = []

    async def certain(company_name, field, **kw):
        read.extend(d.title for d in kw["documents_by_id"].values())
        if field.field_id not in ("cp_business_description", "cp_employees"):
            return [], False, []
        value = 1200 if field.field_id == "cp_employees" else "Makes test goods."
        return [ExtractedField(field_id=field.field_id, field_name=field.name, value=value, confidence=1.0, grounded=True,
                               value_state=ValueState.FOUND, period_end="2025-12-31")], False, []

    async def one_by_one(*args, **kw):  # no field read together with others
        return {}

    async def no_segments(*args, **kw):
        return [], []

    monkeypatch.setattr(pipeline, "extract_one_field", certain)
    monkeypatch.setattr(checked_group, "read_group", one_by_one)
    monkeypatch.setattr(pipeline, "extract_segments", no_segments)
    run_id = _extract(client, acme, "profile").json()["runs"]["profile"]
    deadline = time.monotonic() + 30
    while (gap := _gaps(client, acme)["profile"])["state"] == "running" and time.monotonic() < deadline:
        time.sleep(0.05)
    assert (gap["state"], gap["run_id"], set(read)) == ("review", run_id, {"ar.html"})
    with transaction(pg) as s:
        assert set(s.execute(select(m.CompanyFact.field_id, m.CompanyFact.status))) == {
            (f, m.FactStatus.PENDING_REVIEW) for f in ("cp_business_description", "cp_employees")}
        s.execute(update(m.CompanyFact).values(status=m.FactStatus.APPROVED))
    assert "profile" not in _gaps(client, acme)
