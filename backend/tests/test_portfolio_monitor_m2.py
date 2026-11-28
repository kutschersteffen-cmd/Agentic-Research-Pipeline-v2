"""Unit & integration tests for M2 Features F17-F20: ChartSpec, vl-convert renderer, CLI chart, and Monitor API."""

from __future__ import annotations

import uuid
import xml.etree.ElementTree as ET

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from typer.testing import CliRunner

from arp.api.main import app
from arp.cli.portfolio import portfolio_app
from arp.db.models import Company
from arp.db.session import transaction
from arp.portfolio.chart_engine import render_png, render_svg
from arp.portfolio.monitor import SUPPORTED_CHART_METRICS
from arp.schemas.chart_spec import VALID_CHART_TYPES, ChartSpec
from arp.storage.postgres_models import HoldingModel, PortfolioModel, SecurityModel

pytestmark = pytest.mark.usefixtures("pg")


def test_chart_spec_validates_all_7_types_and_rejects_non_eur():
    sample_data = [{"label": "RWE & Co <DE>", "value": 125_000_000.0, "series": "Equity", "size": 80.0}]
    for chart_type in VALID_CHART_TYPES:
        spec = ChartSpec(
            chart_type=chart_type,
            title=f"Chart <{chart_type}> & EUR",
            currency="EUR",
            x_field="label",
            y_field="value",
            color_field="series" if chart_type in ("stacked", "bubble") else None,
            size_field="size" if chart_type == "bubble" else None,
            data=sample_data,
        )
        svg1 = render_svg(spec)
        svg2 = render_svg(spec)
        assert svg1 == svg2  # byte-deterministic
        assert "<svg" in svg1
        ET.fromstring(svg1)  # XML-well-formed even with < and &

    png = render_png(
        ChartSpec(chart_type="bar", title="PNG Check", currency="EUR", data=[{"label": "A", "value": 10}])
    )
    assert png.startswith(b"\x89PNG\r\n\x1a\n")

    # Empty data renders cleanly without error
    empty_svg = render_svg(ChartSpec(chart_type="bar", title="Empty", currency="EUR", data=[]))
    ET.fromstring(empty_svg)

    # Rule R5: USD / GBP rejected
    with pytest.raises(ValidationError):
        ChartSpec(chart_type="bar", title="Bad", currency="USD", data=[])  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        ChartSpec(chart_type="bar", title="Bad", currency="EUR", unit="USD", data=[])


def _seed_portfolio_holdings(dsn: str) -> uuid.UUID:
    cid = uuid.uuid4()
    with transaction(dsn) as s:
        s.add(Company(id=cid, name='RWE "AG", Essen', sector="Utilities", country="DE"))
        s.add(PortfolioModel(portfolio_id="pf_eu", name="EU Equity Core", tags=[]))
        s.add(
            SecurityModel(
                security_id="sec_rwe_eq",
                isin="DE0007037129",
                name="RWE Equity",
                asset_class="equity",
                currency="EUR",
                company_uuid=cid,
            )
        )
        s.flush()
        s.add(
            HoldingModel(
                portfolio_id="pf_eu",
                kind="portfolio",
                security_id="sec_rwe_eq",
                as_of_date="2026-11-15",
                market_value_eur=130_000_000.0,
                currency="EUR",
                fx_rate_to_eur=1.0,
                weight_pct=12.5,
                company_id=cid,
            )
        )
    return cid


def test_monitor_api_ledger_csv_and_cli_chart(pg, monkeypatch):
    _seed_portfolio_holdings(pg)
    monkeypatch.setenv("ARP_POSTGRES_DSN", pg)

    client = TestClient(app)
    res = client.get("/api/portfolio/monitor")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["currency"] == "EUR"
    assert body["kpis"]["total_aum_eur"] == 130_000_000.0
    assert body["kpis"]["equity_eur"] == 130_000_000.0
    assert len(body["issuers"]) == 1

    csv_res = client.get("/api/portfolio/ledger.csv")
    assert csv_res.status_code == 200
    assert '"RWE ""AG"", Essen"' in csv_res.text

    # Safe cli-chart endpoint works and blocks shell injection
    ok_cli = client.post(
        "/api/portfolio/cli-chart",
        json={"command": "arp portfolio chart --type pareto --group-by issuer --metric exposure_eur --top 5 --export svg"},
    )
    assert ok_cli.status_code == 200, ok_cli.text
    assert "<svg" in ok_cli.json()["svg"]

    bad_cli = client.post(
        "/api/portfolio/cli-chart",
        json={"command": "arp portfolio chart --type bar; rm -rf /"},
    )
    assert bad_cli.status_code == 422

    # CLI runner across all 9 metrics + SQLi rejection
    runner = CliRunner()
    for metric in SUPPORTED_CHART_METRICS:
        r = runner.invoke(portfolio_app, ["chart", "--type", "bar", "--metric", metric, "--export", "json"])
        assert r.exit_code == 0, f"{metric}: {r.output}"

    bad_sqli = runner.invoke(portfolio_app, ["chart", "--filter", "sector=Utilities; DROP TABLE companies"])
    assert bad_sqli.exit_code != 0
