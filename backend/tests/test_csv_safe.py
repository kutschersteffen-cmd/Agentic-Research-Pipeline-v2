"""CSV formula injection: every free-text cell of the Argus CSV writers stays text in a spreadsheet."""

import csv
import io

import pytest

from arp.argus.ledger_grid import build_grid, grid_csv
from arp.core.csv_safe import csv_row, csv_text
from arp.extraction.run_outputs import extraction_csv
from arp.schemas.common import CompanyRef, RunManifest
from arp.storage.run_store import RunStore


@pytest.mark.parametrize("text", ["=1+1", "+1+1", "-1+1", "-1 bn", "@SUM(A1)", "\tx", "\t1", "\r1", "=1", "-inf-1"])
def test_a_cell_that_starts_like_a_formula_gets_an_apostrophe(text):
    assert csv_text(text) == "'" + text


@pytest.mark.parametrize("text", ["-12.5", "-120", "+5", "-1e3"])
def test_a_text_that_is_only_a_number_stays(text):
    assert csv_text(text) == text


def test_other_cells_stay_as_they_are():
    assert csv_text("RWE") == "RWE" and csv_text(None) == "" and csv_text("a=b") == "a=b"
    assert csv_row(["=x", -5, 2.5, True, None]) == ["'=x", -5, 2.5, True, None]  # a real number is no text


def _store_with(pg, tmp_path, name, field_name, value):
    store = RunStore(pg, tmp_path / "runs")
    store.save_manifest(RunManifest(run_id="R1", run_type="extraction", created_at="2026-11-01T00:00:00+00:00", company_count=1,
                                    params={"schema_name": "Capex"}))
    store.save_companies("R1", [CompanyRef(company_id="c1", name=name)])
    f = {"field_id": "f1", "field_name": field_name, "value": value, "confidence": 0.9, "value_state": "found", "unit": "EUR m",
         "period_end": "2025-12-31", "route": "auto_accept", "grounded": True}
    store.append_result("R1", {"company_id": "c1", "name": name, "issuer_key": "ik-c1", "needs_review": False, "fields": [f]})
    return store


def test_the_grid_csv_defuses_names_and_text_values(pg, tmp_path):
    store = _store_with(pg, tmp_path, "=cmd|' /C calc'!A0", "@field", "-12 bn")
    rows = list(csv.reader(io.StringIO(grid_csv(build_grid(store, {}, year=2025)))))
    assert rows[1][:6] == ["'=cmd|' /C calc'!A0", "c1", "'@field", "f1", "2025", "'-12 bn"]


def test_the_extraction_csv_defuses_names_and_text_values(pg, tmp_path):
    store = _store_with(pg, tmp_path, "+SUM(1)", "=field", "-12 bn")
    rows = list(csv.reader(io.StringIO(extraction_csv(store, "R1"))))
    assert rows[1][2:5] == ["'+SUM(1)", "'=field", "'-12 bn"]


def test_a_text_that_is_only_a_number_stays_in_the_exports(pg, tmp_path):
    store = _store_with(pg, tmp_path, "Acme", "Capex", "-120")  # a corrected value the review form sent as text
    assert list(csv.reader(io.StringIO(extraction_csv(store, "R1"))))[1][4] == "-120"


def test_the_extraction_workbook_stores_a_leading_equals_as_text(pg, tmp_path):
    from openpyxl import load_workbook

    from arp.extraction.run_outputs import extraction_xlsx

    store = _store_with(pg, tmp_path, "=1+1", "@field", "x")
    values = load_workbook(io.BytesIO(extraction_xlsx(store, "R1")))["Values"]
    assert [values.cell(2, c).value for c in (1, 2)] == ["'=1+1", "'@field"]
    assert values.cell(2, 1).data_type == "s"


def test_the_layer_a_and_standards_csv_defuse_text():
    from arp.domains.stewardiq.reporting.layer_a import to_csv
    from arp.research.standards_mapping.mapper import format_standards_csv
    from arp.schemas.thematic import ActivityDefinition, ThemeDefinition

    rows = list(csv.reader(io.StringIO(to_csv({"columns": ["a", "b", "c"], "rows": [{"a": "=x", "b": ["+y", "z"], "c": 3}]}))))
    assert rows[1] == ["'=x", "'+y;z", "3"]
    theme = ThemeDefinition(name="T", description="", activities=[
        ActivityDefinition(name="=cmd", in_scope_description="x", out_of_scope_description="", core_sectors=["@s"])])
    assert list(csv.reader(io.StringIO(format_standards_csv(theme))))[1][1:3] == ["'=cmd", "'@s"]


def test_the_discovery_run_export_defuses_names(pg, tmp_path):
    from fastapi.testclient import TestClient

    from arp.api.deps import get_run_store
    from arp.api.main import app

    store = RunStore(pg, tmp_path / "runs")
    store.save_manifest(RunManifest(run_id="D1", run_type="discovery", created_at="2026-11-01T00:00:00+00:00", company_count=1))
    store.append_result("D1", {"company_id": "c1", "name": "=evil()", "homepage_used": "h",
                               "documents_found": [{"doc_type": "annual_report", "url": "http://x", "local_path": None}]})
    app.dependency_overrides[get_run_store] = lambda: store
    try:
        r = TestClient(app).get("/api/runs/D1/export.csv")
    finally:
        app.dependency_overrides.pop(get_run_store, None)
    assert r.status_code == 200 and list(csv.reader(io.StringIO(r.text)))[1][1] == "'=evil()"
