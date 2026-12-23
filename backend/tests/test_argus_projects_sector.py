"""Sector schemas, slice 2: the `sector` filter of a project's results (AC-41, 42, 76)."""

# ruff: noqa: F401, F811 - the fixtures are imported from the slice 1 tests
from __future__ import annotations

import uuid

from sqlalchemy import update

from arp.db.companies import universe_key
from arp.db.fields import SchemaRegistry
from arp.db.models import Company
from arp.db.session import transaction
from arp.presets.registry import install_preset
from arp.schemas.common import CompanyRef, RunManifest
from tests.test_argus_projects_api import PROJECTS, _company, _copy, client, run_store, settings


def _project(client, settings, run_store):
    """ESG with the sector schema and three companies: power (3510), cement (2394) and one without a code."""
    registry = SchemaRegistry(settings.postgres_dsn)
    saved = install_preset("sch_sector_kpis", registry)
    released = registry.release(saved.schema_id, saved.version, "approver")
    assert _copy(client, released).status_code == 200
    ids = [_company(n) for n in ("Power Co", "Cement Co", "Unknown Co")]
    client.patch(f"{PROJECTS}/esg", json={"universe": ids})
    with transaction() as session:
        for rid, isic in zip(ids, ("3510", "2394", None), strict=True):
            session.execute(update(Company).where(Company.id == uuid.UUID(rid)).values(isic_code=isic))
        keys = [universe_key(session, uuid.UUID(i)) for i in ids]
    run_id = f"extraction_{uuid.uuid4().hex[:6]}"
    run_store.save_manifest(RunManifest(run_id=run_id, run_type="extraction", company_count=2, created_at="2026-12-01T00:00:00Z", params={"project_id": "esg"}))
    run_store.save_companies(run_id, [CompanyRef(company_id=k, name=n) for k, n in zip(keys, ("Power Co", "Cement Co"), strict=False)])
    for key, name, fid in ((keys[0], "Power Co", "esg__sk_power_cap_coal"), (keys[1], "Cement Co", "esg__sk_cement_clinker_t")):
        run_store.append_result(run_id, {"company_id": key, "name": name, "issuer_key": "ik", "fields": [
            {"field_id": fid, "field_name": fid, "value": 5, "confidence": 0.9, "value_state": "found", "unit": "t",
             "period_end": "2025-12-31", "route": "auto_accept"}]})
    return ids


def test_the_sector_filter_keeps_that_sectors_fields_and_companies(client, settings, run_store):  # AC-41
    ids = _project(client, settings, run_store)
    body = client.get(f"{PROJECTS}/esg/results", params={"sector": "cement"}).json()
    assert [r["company_id"] for r in body["rows"]] == [ids[1]]
    assert [f["field_id"] for f in body["fields"]] == [
        f"esg__sk_cement_{s}" for s in ("clinker_t", "cementitious_t", "clinker_factor_pct", "gross_intensity", "net_intensity", "captured_t")
    ] + ["esg__tc_alt_fuel_share_pct"]
    assert len(body["sectors"]) == 16 and body["sectors"][0] == {"id": "power", "name": "Power utilities"}
    assert body["rows"][0]["values"]["esg__sk_cement_clinker_t"]["value"] == 5
    everything = client.get(f"{PROJECTS}/esg/results").json()
    assert len(everything["rows"]) == 3 and len(everything["fields"]) == 151 and len(everything["sectors"]) == 16


def test_an_unknown_sector_is_refused(client, settings, run_store):  # AC-42
    _project(client, settings, run_store)
    r = client.get(f"{PROJECTS}/esg/results", params={"sector": "space"})
    assert (r.status_code, r.json()["detail"]) == (422, "Unknown sector space.")
    assert client.get(f"{PROJECTS}/esg/results.csv", params={"sector": "space"}).status_code == 422


def test_the_csv_follows_the_sector(client, settings, run_store):
    _project(client, settings, run_store)
    lines = client.get(f"{PROJECTS}/esg/results.csv", params={"sector": "power"}).text.split("\r\n")
    assert lines[1].startswith("company_id,company,Capacity coal,") and len(lines) == 4 and lines[2].split(",")[1] == "Power Co"


def test_a_project_without_the_sector_schema_has_no_sectors(client, settings):
    from tests.test_argus_projects_api import _source
    assert _copy(client, _source(settings)).status_code == 200
    assert client.get(f"{PROJECTS}/esg/results").json()["sectors"] == []
    assert client.get(f"{PROJECTS}/esg/results", params={"sector": "power"}).status_code == 422


def test_the_report_follows_the_chosen_sector(client, settings, run_store):  # AC-41
    import io

    from openpyxl import load_workbook

    _project(client, settings, run_store)

    def sheet(**scope):
        r = client.post("/api/reports/standard/project-results", json={"format": "xlsx", "scope": {"project": "esg", **scope}})
        assert r.status_code == 200, r.text
        return " ".join(str(c.value) for row in load_workbook(io.BytesIO(r.content)).active.iter_rows() for c in row if c.value is not None)

    cement = sheet(sector="cement")
    assert "Cement Co" in cement and "Power Co" not in cement
    assert "Power Co" in sheet()
    r = client.post("/api/reports/standard/project-results", json={"format": "xlsx", "scope": {"project": "esg", "sector": "space"}})
    assert (r.status_code, r.json()["detail"]) == (404, "Unknown sector.")
