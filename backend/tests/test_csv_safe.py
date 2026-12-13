"""CSV formula injection: every free-text cell of the Argus CSV writers stays text in a spreadsheet."""

import csv
import io

import pytest

from arp.argus.ledger_grid import build_grid, grid_csv
from arp.core.csv_safe import csv_row, csv_text
from arp.extraction.run_outputs import extraction_csv
from arp.schemas.common import CompanyRef, RunManifest
from arp.storage.run_store import RunStore


@pytest.mark.parametrize("text", ["=1+1", "+1", "-1", "@SUM(A1)", "\tx", "\rx"])
def test_a_cell_that_starts_like_a_formula_gets_an_apostrophe(text):
    assert csv_text(text) == "'" + text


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
