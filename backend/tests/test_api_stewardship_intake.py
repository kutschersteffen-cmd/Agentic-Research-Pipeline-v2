from __future__ import annotations

import io

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook
from typer.testing import CliRunner

from arp.api.auth import current_user
from arp.api.main import app
from arp.cli import app as cli
from arp.config import get_settings
from arp.stewardship.intake import ENGAGEMENT_COLUMNS
from tests.conftest import PRINCIPAL


@pytest.fixture
def client(pg, monkeypatch, tmp_path):
    monkeypatch.setenv("ARP_ENGAGEMENTS_DIR", str(tmp_path / "engagements"))  # the lifespan creates it
    get_settings.cache_clear()
    app.dependency_overrides[current_user] = lambda: PRINCIPAL
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def _xlsx(sheets: dict[str, list[dict]], columns: dict[str, list[str]]) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        ws.append(columns[name])
        for r in rows:
            ws.append([r.get(c) for c in columns[name]])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _engagement_batch() -> dict:
    eng = [{"external_id": str(i), "company_id": f"C{i}", "theme": "climate", "started_at": "2026-01-05"} for i in (1, 2)]
    obj = [{"external_id": f"o{i}", "engagement_external_id": str(1 + i % 2), "description": "d", "objective_type": "strategic"} for i in (1, 2, 3)]
    act = [{"external_id": f"a{i}", "engagement_external_id": "1", "occurred_at": "2026-02-01", "summary": "s"} for i in range(1, 6)]
    return {"engagements": eng, "objectives": obj, "activities": act}


def _companies(client, *ids):
    for c in ids:
        assert client.post("/api/engagement/records", json={"company_id": c, "name": c}).status_code == 200


def test_cli_intake_ac18(client, tmp_path):
    _companies(client, "C1", "C2")
    f = tmp_path / "e.xlsx"
    f.write_bytes(_xlsx(_engagement_batch(), ENGAGEMENT_COLUMNS))
    res = CliRunner().invoke(cli, ["stewardship", "intake", str(f), "--kind", "engagements"])
    assert res.exit_code == 0, res.output
    assert "created 10, updated 0, unchanged 0, rejected 0" in res.output
    bad = tmp_path / "bad.xlsx"
    bad.write_bytes(b"nope")
    res = CliRunner().invoke(cli, ["stewardship", "intake", str(bad), "--kind", "votes"])
    assert res.exit_code == 1 and "rejected 1" in res.output
