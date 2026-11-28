"""StewardIQ E2E Tier 1 — Milestone M2 Portfolio & ChartSpec Suite (F17–F21, 25 happy-path tests).

Strictly opaque-box, requirement-driven tests covering:
- F17: Unified ChartSpec Pydantic Schema & vl-convert-python Deterministic Renderer (R2, R5)
- F18: `arp portfolio chart` CLI Command across all 9 metrics & svg/png/json exports (R2, R5)
- F19: Upgraded ARP Chat (`POST /api/portfolio/ask`) & CLI parity (R2, R5)
- F20: `GET /api/portfolio/monitor` & `GET /api/portfolio/ledger.csv` EUR Risk Rollup API (R2, R5, R8)
- F21: Backend Monitor/Ask/CLI-Chart/Ledger Contracts powering Workspace 2 `PortfolioMonitor.tsx` (R5, R8)
"""

from __future__ import annotations

import csv
import importlib
import io
import json
import math
import shlex
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text

from tests.e2e_stewardiq._helpers import (
    BUILTIN_PROGRAMMES,
    assert_no_non_eur_currency,
    ensure_stewardiq_programmes,
    has_table,
    has_view,
    seed_company,
    seed_engagement,
    seed_field_observation,
    seed_holding,
    seed_objective_library_item,
)

pytestmark = [pytest.mark.e2e, pytest.mark.tier1]

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"

ALL_7_CHART_TYPES: tuple[str, ...] = (
    "bar",
    "stacked",
    "bubble",
    "heatmap",
    "pareto",
    "donut",
    "trend",
)

ALL_9_METRICS: tuple[str, ...] = (
    "exposure_eur",
    "financed_emissions",
    "waci",
    "norm_severity",
    "gap_climate",
    "gap_nature",
    "gap_ai",
    "gap_supply_chain",
    "gap_governance",
)

HEATMAP_MODES: tuple[str, ...] = (
    "issuerPortfolio",
    "portfolioRisk",
    "sectorProgramme",
    "regionBarrier",
)


def _load_chart_spec_cls() -> Any:
    """Lazily import canonical `ChartSpec` Pydantic model (F17)."""
    mod = importlib.import_module("arp.schemas.chart_spec")
    cls = getattr(mod, "ChartSpec", None)
    assert cls is not None, "arp.schemas.chart_spec must export ChartSpec"
    return cls


def _load_chart_engine() -> Any:
    """Lazily import canonical chart rendering engine (F17)."""
    return importlib.import_module("arp.portfolio.chart_engine")


def _resolve_callable(module: Any, *names: str) -> Any:
    for name in names:
        fn = getattr(module, name, None)
        if callable(fn):
            return fn
    raise AssertionError(f"Module {module.__name__} missing expected callable; tried {names}")


def _build_chart_spec(chart_type: str, *, metric: str = "exposure_eur") -> Any:
    """Build a valid EUR ChartSpec instance for any of the 7 supported chart types."""
    chart_spec_cls = _load_chart_spec_cls()
    sample_data: dict[str, list[dict[str, Any]]] = {
        "bar": [
            {"label": "RWE AG", "value": 185_000_000.0},
            {"label": "TotalEnergies SE", "value": 142_000_000.0},
            {"label": "Heidelberg Materials AG", "value": 88_000_000.0},
        ],
        "stacked": [
            {"label": "Utilities", "series": "equity", "value": 160_000_000.0},
            {"label": "Utilities", "series": "fixed_income", "value": 25_000_000.0},
            {"label": "Energy", "series": "equity", "value": 110_000_000.0},
            {"label": "Energy", "series": "fixed_income", "value": 32_000_000.0},
        ],
        "bubble": [
            {"label": "RWE AG", "x": 82.0, "y": 185_000_000.0, "size": 412.5, "tier": "bilateral"},
            {"label": "TotalEnergies SE", "x": 76.0, "y": 142_000_000.0, "size": 318.2, "tier": "bilateral"},
        ],
        "heatmap": [
            {"row": "Utilities", "col": "climate", "value": 68.0},
            {"row": "Utilities", "col": "nature", "value": 54.0},
            {"row": "Energy", "col": "climate", "value": 74.0},
            {"row": "Energy", "col": "nature", "value": 61.0},
        ],
        "pareto": [
            {"label": "RWE AG", "value": 412.5, "cumulative_pct": 56.4},
            {"label": "TotalEnergies SE", "value": 318.2, "cumulative_pct": 100.0},
        ],
        "donut": [
            {"label": "Utilities", "value": 215_000_000.0},
            {"label": "Energy", "value": 142_000_000.0},
            {"label": "Materials", "value": 88_000_000.0},
        ],
        "trend": [
            {"period": "2024-Q1", "value": 165.0, "benchmark": 150.0},
            {"period": "2024-Q4", "value": 152.0, "benchmark": 139.5},
            {"period": "2025-Q4", "value": 141.0, "benchmark": 129.7},
        ],
    }
    payload: dict[str, Any] = {
        "chart_type": chart_type,
        "title": f"Portfolio {chart_type.title()} ({metric}, EUR)",
        "metric": metric,
        "group_by": "company_name" if chart_type != "trend" else "period",
        "currency": "EUR",
        "data": sample_data[chart_type],
        "cli_command": f"arp portfolio chart --type {chart_type} --group-by company_name --metric {metric} --export json",
    }
    if chart_type in ("stacked", "heatmap"):
        payload["col_dim"] = "asset_class" if chart_type == "stacked" else "programme"
    return chart_spec_cls.model_validate(payload)


def _seed_programme_assessments(conn: Any, company_ids: dict[str, Any]) -> None:
    """Seed preset expectations and multi-programme assessments covering all 6 built-in programmes."""
    if not (has_table(conn, "stw_programme_expectations") and has_table(conn, "stw_programme_assessments")):
        return
    exp_defs = (
        ("EXP-CLIM-01", "climate", "CLIM-STRAT-01", "Environmental", "Net Zero CapEx Plan"),
        ("EXP-NAT-01", "nature", "NAT-OPER-01", "Environmental", "Biodiversity Impact Disclosure"),
        ("EXP-GOV-01", "governance", "GOV-OPER-01", "Governance", "Board Climate Oversight"),
        ("EXP-AI-01", "ai", "AI-TRAN-01", "Governance", "AI Governance Policy"),
        ("EXP-SUP-01", "supply_chain", "SUP-OPER-01", "Social", "Tier-1 Supplier Human Rights Audit"),
        ("EXP-NORM-01", "norm_violations", "NORM-STRAT-01", "Social", "UNGC / OECD Remediation"),
    )
    for exp_id, prog_id, lib_code, pillar, title in exp_defs:
        seed_objective_library_item(conn, lib_code, esg_pillar=pillar, esg_theme=title)
        conn.execute(
            text(
                "INSERT INTO stw_programme_expectations "
                "(expectation_id, programme_id, library_code, title, expectation_rule, ambition_level, display_order, active) "
                "VALUES (:eid, :pid, :lcode, :title, :rule, 'Strategic', 1, TRUE) "
                "ON CONFLICT (expectation_id) DO NOTHING"
            ),
            {"eid": exp_id, "pid": prog_id, "lcode": lib_code, "title": title, "rule": f"Rule for {title}"},
        )

    statuses = {
        "rwe": ("Gap", "Gap", "Partial", "Met", "Partial", "Gap"),
        "total": ("Broken", "Gap", "Gap", "Met", "Gap", "Broken"),
        "heidelberg": ("Gap", "Partial", "Met", "No Data", "Partial", "Met"),
        "siemens": ("Partial", "Met", "Partial", "Gap", "Met", "Met"),
        "orsted": ("Met", "Gap", "Met", "Met", "Met", "Met"),
    }
    for key, cid in company_ids.items():
        for (exp_id, _prog, _lib, _pil, _tit), status in zip(exp_defs, statuses[key], strict=True):
            conn.execute(
                text(
                    "INSERT INTO stw_programme_assessments "
                    "(assessment_id, company_uuid, expectation_id, status, source_kind, observed_value, assessed_by) "
                    "VALUES (:aid, :cuuid, :eid, :st, 'MANUAL', :obs, 'analyst_1') "
                    "ON CONFLICT (assessment_id) DO NOTHING"
                ),
                {
                    "aid": f"asmt_{key}_{exp_id}",
                    "cuuid": cid,
                    "eid": exp_id,
                    "st": status,
                    "obs": f"{status} observed",
                },
            )


def _seed_m2_portfolio_universe(conn: Any) -> dict[str, Any]:
    """Seed a deterministic 5-issuer, 2-portfolio EUR universe for M2 tests."""
    ensure_stewardiq_programmes(conn)
    specs = (
        ("rwe", "RWE AG", "DE", "Utilities", "529900GB7KCA94ACC940", "DE0007037129", 120_000_000.0, 65_000_000.0, 410.0, 2.20, 48.0, 76.0, 82.0, "bilateral", 2),
        ("total", "TotalEnergies SE", "FR", "Energy", "529900S21EQ1BO4ESM68", "FR0000120271", 95_000_000.0, 47_000_000.0, 325.0, 2.10, 42.0, 74.0, 78.0, "bilateral", 3),
        ("heidelberg", "Heidelberg Materials AG", "DE", "Materials", "LZ2C6E0W5W7LQMX5ZI37", "DE0006047004", 58_000_000.0, 30_000_000.0, 520.0, 2.50, 55.0, 72.0, 68.0, "letter", 1),
        ("siemens", "Siemens Energy AG", "DE", "Industrials", "5299005CHJZ14D4FDJ62", "DE000ENER6Y0", 40_000_000.0, 15_000_000.0, 95.0, 0.80, 70.0, 72.0, 54.0, "letter", 1),
        ("orsted", "Orsted A/S", "DK", "Utilities", "W9NG6WMZIYEU8VEDOG48", "DK0060094928", 35_000_000.0, 0.0, 45.0, 0.35, 84.0, 78.0, 32.0, "monitor", 1),
    )
    ids: dict[str, Any] = {}
    for (
        key,
        name,
        country,
        sector,
        lei,
        isin,
        eq_eur,
        fi_eur,
        waci,
        fin_factor,
        walk,
        talk,
        comp_risk,
        tier,
        esc_step,
    ) in specs:
        cid = seed_company(conn, name=name, country=country, sector=sector, lei=lei, isin=isin)
        ids[key] = cid
        seed_holding(
            conn,
            cid,
            portfolio_id="fund_eu_core",
            security_id=f"sec_{key}_eq",
            isin=isin,
            asset_class="equity",
            market_value_eur=eq_eur,
            as_of_date="2025-12-31",
        )
        if fi_eur > 0:
            seed_holding(
                conn,
                cid,
                portfolio_id="fund_transition",
                security_id=f"sec_{key}_fi",
                isin=f"{isin[:10]}99",
                asset_class="corporate_bond",
                market_value_eur=fi_eur,
                as_of_date="2025-12-31",
            )
        seed_field_observation(conn, cid, "climate_carbon_intensity", canonical_value=waci)
        seed_field_observation(conn, cid, "financed_emissions_factor", canonical_value=fin_factor)
        seed_field_observation(conn, cid, "walk_score", canonical_value=walk)
        seed_field_observation(conn, cid, "talk_score", canonical_value=talk)
        seed_field_observation(conn, cid, "composite_risk_score", canonical_value=comp_risk)
        seed_engagement(
            conn,
            cid,
            coverage_tier=tier,
            current_escalation_step=esc_step,
        )

    _seed_programme_assessments(conn, ids)
    return ids


def _extract_series_rows(payload: Any) -> list[dict[str, Any]]:
    """Extract chart data rows from a ChartSpec dict or JSON payload."""
    if isinstance(payload, dict):
        for key in ("data", "rows", "series", "items"):
            val = payload.get(key)
            if isinstance(val, list):
                return val
        if isinstance(payload.get("chart_spec"), dict):
            return _extract_series_rows(payload["chart_spec"])
    raise AssertionError(f"Could not extract chart series rows from payload keys: {list(payload.keys()) if isinstance(payload, dict) else type(payload)}")


# =============================================================================
# F17 — Unified ChartSpec Schema & vl-convert-python Renderer (T1-F17-01..05)
# =============================================================================


def test_t1_f17_01_chart_spec_validates_all_7_chart_types():
    """T1-F17-01: Pydantic ChartSpec validates cleanly for all 7 supported chart types."""
    for chart_type in ALL_7_CHART_TYPES:
        spec = _build_chart_spec(chart_type)
        assert spec.chart_type == chart_type
        assert getattr(spec, "currency", "EUR") == "EUR"


def test_t1_f17_02_vl_convert_renders_valid_svg_for_all_7_types():
    """T1-F17-02: vl-convert-python renders each of the 7 ChartSpec types to valid SVG XML."""
    engine = _load_chart_engine()
    render_svg = _resolve_callable(engine, "render_svg", "render_chart_svg", "chart_spec_to_svg")
    for chart_type in ALL_7_CHART_TYPES:
        spec = _build_chart_spec(chart_type)
        svg = render_svg(spec)
        if isinstance(svg, bytes):
            svg = svg.decode("utf-8")
        assert isinstance(svg, str) and "<svg" in svg and "</svg>" in svg, (
            f"Chart type {chart_type!r} did not produce valid SVG markup"
        )
        root = ET.fromstring(svg)
        assert root.tag.endswith("svg")
        width = float(str(root.attrib.get("width", "0")).replace("px", "") or 0)
        height = float(str(root.attrib.get("height", "0")).replace("px", "") or 0)
        assert width > 0 and height > 0, f"SVG for {chart_type} has non-positive dimensions: {width}x{height}"


def test_t1_f17_03_vl_convert_renders_valid_png_magic_bytes():
    """T1-F17-03: vl-convert-python renders a ChartSpec to valid PNG binary with PNG magic header."""
    engine = _load_chart_engine()
    render_png = _resolve_callable(engine, "render_png", "render_chart_png", "chart_spec_to_png")
    spec = _build_chart_spec("bar")
    png_bytes = render_png(spec)
    assert isinstance(png_bytes, (bytes, bytearray))
    assert bytes(png_bytes).startswith(PNG_MAGIC), "Rendered PNG missing standard PNG magic bytes"
    assert len(png_bytes) > 128


def test_t1_f17_04_svg_rendering_is_byte_deterministic():
    """T1-F17-04: Rendering the identical ChartSpec twice produces byte-identical SVG (R2)."""
    engine = _load_chart_engine()
    render_svg = _resolve_callable(engine, "render_svg", "render_chart_svg", "chart_spec_to_svg")
    spec = _build_chart_spec("pareto", metric="financed_emissions")
    first = render_svg(spec)
    second = render_svg(spec)
    assert first == second, "SVG rendering must be byte-identical across repeated calls (R2)"


def test_t1_f17_05_chart_spec_json_round_trip_and_strict_eur():
    """T1-F17-05: ChartSpec JSON round-trips cleanly and enforces EUR currency labels (R5)."""
    chart_spec_cls = _load_chart_spec_cls()
    spec = _build_chart_spec("bar", metric="exposure_eur")
    dumped = spec.model_dump_json()
    restored = chart_spec_cls.model_validate_json(dumped)
    assert restored == spec
    assert getattr(restored, "currency", None) == "EUR"
    assert_no_non_eur_currency(dumped)


# =============================================================================
# F18 — `arp portfolio chart` CLI Command (T1-F18-01..05)
# =============================================================================


def test_t1_f18_01_cli_bar_chart_exports_valid_svg(cli_runner, db_engine):
    """T1-F18-01: `arp portfolio chart --type bar --group-by company_name --metric exposure_eur --top 5 --export svg`."""
    with db_engine.begin() as conn:
        _seed_m2_portfolio_universe(conn)

    res = cli_runner(
        [
            "portfolio",
            "chart",
            "--type",
            "bar",
            "--group-by",
            "company_name",
            "--metric",
            "exposure_eur",
            "--top",
            "5",
            "--export",
            "svg",
        ]
    )
    assert res.exit_code == 0, f"CLI chart SVG failed: {res.exit_code}\n{res.output}"
    assert "<svg" in res.output and "</svg>" in res.output
    svg_start = res.output.index("<svg")
    svg_end = res.output.rindex("</svg>") + len("</svg>")
    root = ET.fromstring(res.output[svg_start:svg_end])
    assert root.tag.endswith("svg")
    assert_no_non_eur_currency(res.output)


def test_t1_f18_02_cli_all_9_metrics_export_valid_chart_spec_json(cli_runner, db_engine):
    """T1-F18-02: All 9 canonical metrics succeed with `--export json` returning valid ChartSpec JSON."""
    with db_engine.begin() as conn:
        _seed_m2_portfolio_universe(conn)

    chart_spec_cls = _load_chart_spec_cls()
    for metric in ALL_9_METRICS:
        res = cli_runner(
            [
                "portfolio",
                "chart",
                "--type",
                "bar",
                "--group-by",
                "company_name",
                "--metric",
                metric,
                "--export",
                "json",
            ]
        )
        assert res.exit_code == 0, f"CLI metric {metric!r} failed: {res.exit_code}\n{res.output}"
        parsed = json.loads(res.output)
        spec = chart_spec_cls.model_validate(parsed)
        assert spec.metric == metric
        assert_no_non_eur_currency(parsed)


def test_t1_f18_03_cli_export_png_writes_valid_png_header(cli_runner, db_engine, tmp_path: Path):
    """T1-F18-03: `arp portfolio chart --export png` writes valid PNG bytes starting with PNG magic header."""
    with db_engine.begin() as conn:
        _seed_m2_portfolio_universe(conn)

    out_png = tmp_path / "exposure_bar.png"
    res = cli_runner(
        [
            "portfolio",
            "chart",
            "--type",
            "bar",
            "--group-by",
            "sector",
            "--metric",
            "exposure_eur",
            "--export",
            "png",
            "--out",
            str(out_png),
        ]
    )
    assert res.exit_code == 0, f"CLI PNG export failed: {res.exit_code}\n{res.output}"
    assert out_png.exists(), f"Expected PNG output file at {out_png}"
    raw = out_png.read_bytes()
    assert raw.startswith(PNG_MAGIC), "Exported PNG file missing magic bytes"
    assert len(raw) > 128


def test_t1_f18_04_cli_pareto_cumulative_pct_reaches_100(cli_runner, db_engine):
    """T1-F18-04: `--type pareto --metric financed_emissions` returns sorted descending emitters & cum % -> 100%."""
    with db_engine.begin() as conn:
        _seed_m2_portfolio_universe(conn)

    res = cli_runner(
        [
            "portfolio",
            "chart",
            "--type",
            "pareto",
            "--group-by",
            "company_name",
            "--metric",
            "financed_emissions",
            "--export",
            "json",
        ]
    )
    assert res.exit_code == 0, f"CLI pareto failed: {res.exit_code}\n{res.output}"
    rows = _extract_series_rows(json.loads(res.output))
    assert len(rows) >= 2
    values = [float(r.get("value", r.get("financed_emissions", r.get("financed_emissions_ktco2e")))) for r in rows]
    assert values == sorted(values, reverse=True), f"Pareto emitters must be sorted descending: {values}"
    cum_pcts = [float(r.get("cumulative_pct", r.get("cum_pct"))) for r in rows]
    assert cum_pcts == sorted(cum_pcts), f"Cumulative % must be monotonically non-decreasing: {cum_pcts}"
    assert cum_pcts[-1] == pytest.approx(100.0, abs=0.5)


def test_t1_f18_05_cli_filter_and_top_cap_series(cli_runner, db_engine):
    """T1-F18-05: `--filter "risk>=65"` and `--top 3` filter and cap returned series to <= 3 issuers."""
    with db_engine.begin() as conn:
        _seed_m2_portfolio_universe(conn)

    res = cli_runner(
        [
            "portfolio",
            "chart",
            "--type",
            "bar",
            "--group-by",
            "company_name",
            "--metric",
            "exposure_eur",
            "--filter",
            "risk>=65",
            "--top",
            "3",
            "--export",
            "json",
        ]
    )
    assert res.exit_code == 0, f"CLI filter+top failed: {res.exit_code}\n{res.output}"
    rows = _extract_series_rows(json.loads(res.output))
    assert 1 <= len(rows) <= 3
    names = {str(r.get("label", r.get("company_name", r.get("issuer_name", "")))) for r in rows}
    assert "Orsted A/S" not in names and "Siemens Energy AG" not in names, (
        f"Issuers with risk < 65 should be filtered out, got {names}"
    )


# =============================================================================
# F19 — Upgraded ARP Chat (`POST /api/portfolio/ask`) (T1-F19-01..05)
# =============================================================================


def test_t1_f19_01_ask_top_5_eur_positions_matches_sql_view(api_client, db_engine):
    """T1-F19-01: Asking 'Top 5 largest positions in EUR' matches SQL v_portfolio_issuer_risk_hotspots."""
    with db_engine.begin() as conn:
        _seed_m2_portfolio_universe(conn)
        assert has_view(conn, "v_portfolio_issuer_risk_hotspots"), "Missing SQL view v_portfolio_issuer_risk_hotspots"
        sql_rows = conn.execute(
            text(
                "SELECT issuer_name, aggregated_eur FROM v_portfolio_issuer_risk_hotspots "
                "ORDER BY aggregated_eur DESC LIMIT 5"
            )
        ).mappings().all()

    analyst = api_client("analyst")
    resp = analyst.post("/api/portfolio/ask", json={"question": "Top 5 largest positions in EUR"})
    assert resp.status_code == 200, f"POST /api/portfolio/ask failed: {resp.status_code} {resp.text}"
    body = resp.json()
    assert body.get("resolvable") is True
    assert body.get("chart_spec") is not None
    cli_cmd = str(body.get("cli_command", ""))
    assert cli_cmd.startswith("arp portfolio"), f"Expected reproducible arp portfolio CLI command, got {cli_cmd!r}"
    assert_no_non_eur_currency(body)

    top_sql_issuer = sql_rows[0]["issuer_name"]
    top_sql_eur = float(sql_rows[0]["aggregated_eur"])
    series = _extract_series_rows(body["chart_spec"])
    assert len(series) >= 1
    first_val = max(float(r.get("value", r.get("exposure_eur", r.get("aggregated_eur", 0)))) for r in series)
    assert first_val == pytest.approx(top_sql_eur, rel=1e-4)
    assert top_sql_issuer in json.dumps(body)


def test_t1_f19_02_ask_financed_emissions_by_sector(api_client, db_engine):
    """T1-F19-02: Asking 'Financed emissions breakdown by sector' returns exact deterministic sector sums."""
    with db_engine.begin() as conn:
        _seed_m2_portfolio_universe(conn)
        sql_sectors = {
            row["sector"]: float(row["total_fe"])
            for row in conn.execute(
                text(
                    "SELECT sector, SUM(financed_emissions_ktco2e) AS total_fe "
                    "FROM v_portfolio_issuer_risk_hotspots GROUP BY sector"
                )
            ).mappings().all()
        }

    analyst = api_client("analyst")
    resp = analyst.post("/api/portfolio/ask", json={"question": "Financed emissions breakdown by sector"})
    assert resp.status_code == 200, f"ask financed emissions failed: {resp.status_code} {resp.text}"
    body = resp.json()
    assert body.get("resolvable") is True
    chart_spec = body.get("chart_spec")
    assert isinstance(chart_spec, dict)
    assert chart_spec.get("metric") == "financed_emissions"
    assert str(body.get("cli_command", "")).startswith("arp portfolio")
    series = _extract_series_rows(chart_spec)
    api_total = sum(float(r.get("value", r.get("financed_emissions", 0))) for r in series)
    assert api_total == pytest.approx(sum(sql_sectors.values()), rel=1e-2)
    assert_no_non_eur_currency(body)


def test_t1_f19_03_ask_programme_gap_and_norm_severity(api_client, db_engine):
    """T1-F19-03: Asking Climate gap and Norm Violation severity returns matching ChartSpecs & CLI commands."""
    with db_engine.begin() as conn:
        _seed_m2_portfolio_universe(conn)

    analyst = api_client("analyst")
    r_clim = analyst.post("/api/portfolio/ask", json={"question": "Largest Climate expectation gaps"})
    assert r_clim.status_code == 200, f"ask climate gap failed: {r_clim.status_code} {r_clim.text}"
    b_clim = r_clim.json()
    assert b_clim.get("resolvable") is True
    assert b_clim["chart_spec"]["metric"] == "gap_climate"
    assert str(b_clim.get("cli_command", "")).startswith("arp portfolio")

    r_norm = analyst.post("/api/portfolio/ask", json={"question": "Rank companies by Norm Violation severity"})
    assert r_norm.status_code == 200, f"ask norm severity failed: {r_norm.status_code} {r_norm.text}"
    b_norm = r_norm.json()
    assert b_norm.get("resolvable") is True
    assert b_norm["chart_spec"]["metric"] == "norm_severity"
    assert str(b_norm.get("cli_command", "")).startswith("arp portfolio")


def test_t1_f19_04_ask_cli_command_parity_with_chart_spec(api_client, cli_runner, db_engine):
    """T1-F19-04: Executing returned cli_command matches QAAnswer.chart_spec.data numerically (R2)."""
    with db_engine.begin() as conn:
        _seed_m2_portfolio_universe(conn)

    analyst = api_client("analyst")
    resp = analyst.post("/api/portfolio/ask", json={"question": "Top 5 largest positions in EUR"})
    assert resp.status_code == 200, f"ask failed: {resp.status_code} {resp.text}"
    body = resp.json()
    assert body.get("resolvable") is True
    cli_cmd = str(body["cli_command"])
    tokens = shlex.split(cli_cmd)
    assert tokens[:2] == ["arp", "portfolio"], f"Unexpected cli_command prefix: {cli_cmd!r}"
    args = tokens[1:]
    if "--export" in args:
        idx = args.index("--export")
        args[idx + 1] = "json"
    else:
        args.extend(["--export", "json"])

    cli_res = cli_runner(args)
    assert cli_res.exit_code == 0, f"Replaying cli_command failed: {cli_res.exit_code}\n{cli_res.output}"
    cli_rows = _extract_series_rows(json.loads(cli_res.output))
    api_rows = _extract_series_rows(body["chart_spec"])
    assert len(cli_rows) == len(api_rows)
    cli_vals = sorted(float(r.get("value", r.get("exposure_eur", 0))) for r in cli_rows)
    api_vals = sorted(float(r.get("value", r.get("exposure_eur", 0))) for r in api_rows)
    assert cli_vals == pytest.approx(api_vals, rel=1e-4)


def test_t1_f19_05_ask_includes_as_of_date_and_coverage_pct_in_eur(api_client, db_engine):
    """T1-F19-05: Ask response includes snapshot as_of_date and coverage_pct strictly in EUR."""
    with db_engine.begin() as conn:
        _seed_m2_portfolio_universe(conn)

    analyst = api_client("analyst")
    resp = analyst.post("/api/portfolio/ask", json={"question": "Weighted average carbon intensity by sector"})
    assert resp.status_code == 200, f"ask WACI failed: {resp.status_code} {resp.text}"
    body = resp.json()
    assert body.get("resolvable") is True
    as_of = body.get("as_of_date") or body.get("as_of")
    assert as_of is not None and "2025-12-31" in str(as_of)
    coverage = body.get("coverage_pct")
    if coverage is None and isinstance(body.get("chart_spec"), dict):
        coverage = body["chart_spec"].get("coverage_pct")
    assert coverage is not None and 0.0 < float(coverage) <= 100.0
    assert_no_non_eur_currency(body)


# =============================================================================
# F20 — `GET /api/portfolio/monitor` & EUR Risk Rollup API (T1-F20-01..05)
# =============================================================================


def test_t1_f20_01_monitor_full_payload_matches_sql_hotspots_view(api_client, db_engine):
    """T1-F20-01: GET /api/portfolio/monitor full payload matches v_portfolio_issuer_risk_hotspots SQL sums."""
    with db_engine.begin() as conn:
        _seed_m2_portfolio_universe(conn)
        sql_totals = conn.execute(
            text(
                "SELECT SUM(aggregated_eur) AS total_eur, "
                "SUM(financed_emissions_ktco2e) AS total_fe, "
                "COUNT(*) FILTER (WHERE is_critical_hotspot) AS hotspots, "
                "COUNT(*) AS issuer_count "
                "FROM v_portfolio_issuer_risk_hotspots"
            )
        ).mappings().one()

    viewer = api_client("viewer")
    resp = viewer.get("/api/portfolio/monitor")
    assert resp.status_code == 200, f"GET /api/portfolio/monitor failed: {resp.status_code} {resp.text}"
    data = resp.json()
    assert_no_non_eur_currency(data)

    kpis = data.get("kpis", data)
    assert float(kpis["aggregated_exposure_eur"]) == pytest.approx(float(sql_totals["total_eur"]), rel=1e-4)
    assert float(kpis["financed_emissions_ktco2e"]) == pytest.approx(float(sql_totals["total_fe"]), rel=1e-2)

    hotspots_kpi = kpis["critical_hotspots"]
    hs_count = hotspots_kpi["count"] if isinstance(hotspots_kpi, dict) else int(hotspots_kpi)
    assert hs_count == int(sql_totals["hotspots"])

    ledger = data.get("ledger") or data.get("risk_ledger") or data.get("issuers")
    assert isinstance(ledger, list) and len(ledger) == int(sql_totals["issuer_count"])


def test_t1_f20_02_monitor_single_fund_portfolio_id_filter(api_client, db_engine):
    """T1-F20-02: Filtering monitor by portfolio_id recalculates KPIs and ledger strictly for that fund."""
    with db_engine.begin() as conn:
        _seed_m2_portfolio_universe(conn)

    viewer = api_client("viewer")
    resp = viewer.get("/api/portfolio/monitor", params={"portfolio_id": "fund_transition"})
    assert resp.status_code == 200, f"single-fund monitor failed: {resp.status_code} {resp.text}"
    data = resp.json()
    kpis = data.get("kpis", data)
    # Seeded fund_transition holds: RWE 65M + Total 47M + Heidelberg 30M + Siemens 15M = 157M EUR
    assert float(kpis["aggregated_exposure_eur"]) == pytest.approx(157_000_000.0, rel=1e-4)
    ledger = data.get("ledger") or data.get("risk_ledger") or data.get("issuers")
    assert len(ledger) == 4
    assert_no_non_eur_currency(data)


def test_t1_f20_03_monitor_equity_plus_fixed_income_equals_all(api_client, db_engine):
    """T1-F20-03: asset_class=equity + asset_class=fixed_income exposure sums to asset_class=all."""
    with db_engine.begin() as conn:
        _seed_m2_portfolio_universe(conn)

    viewer = api_client("viewer")
    r_all = viewer.get("/api/portfolio/monitor", params={"asset_class": "all"})
    r_eq = viewer.get("/api/portfolio/monitor", params={"asset_class": "equity"})
    r_fi = viewer.get("/api/portfolio/monitor", params={"asset_class": "fixed_income"})
    assert r_all.status_code == 200 and r_eq.status_code == 200 and r_fi.status_code == 200

    all_eur = float(r_all.json().get("kpis", r_all.json())["aggregated_exposure_eur"])
    eq_eur = float(r_eq.json().get("kpis", r_eq.json())["aggregated_exposure_eur"])
    fi_eur = float(r_fi.json().get("kpis", r_fi.json())["aggregated_exposure_eur"])
    assert eq_eur > 0 and fi_eur > 0
    assert (eq_eur + fi_eur) == pytest.approx(all_eur, rel=1e-4)


def test_t1_f20_04_monitor_hotspots_only_returns_critical_issuers(api_client, db_engine):
    """T1-F20-04: GET /api/portfolio/monitor?hotspots_only=true returns exclusively critical hot-spot issuers."""
    with db_engine.begin() as conn:
        _seed_m2_portfolio_universe(conn)

    viewer = api_client("viewer")
    resp = viewer.get("/api/portfolio/monitor", params={"hotspots_only": "true"})
    assert resp.status_code == 200, f"hotspots_only monitor failed: {resp.status_code} {resp.text}"
    data = resp.json()
    ledger = data.get("ledger") or data.get("risk_ledger") or data.get("issuers")
    assert isinstance(ledger, list) and len(ledger) == 2
    for row in ledger:
        assert row.get("is_critical_hotspot") is True
        assert float(row["aggregated_eur"]) >= 105_000_000.0
        assert float(row["composite_risk_score"]) >= 72.0


def test_t1_f20_05_ledger_csv_rfc4180_eur_export_matches_monitor(api_client, db_engine):
    """T1-F20-05: GET /api/portfolio/ledger.csv returns RFC-4180 EUR CSV matching Monitor ledger."""
    with db_engine.begin() as conn:
        _seed_m2_portfolio_universe(conn)

    viewer = api_client("viewer")
    mon = viewer.get("/api/portfolio/monitor")
    assert mon.status_code == 200
    mon_ledger = mon.json().get("ledger") or mon.json().get("risk_ledger") or mon.json().get("issuers")

    csv_resp = viewer.get("/api/portfolio/ledger.csv")
    assert csv_resp.status_code == 200, f"GET /api/portfolio/ledger.csv failed: {csv_resp.status_code} {csv_resp.text}"
    assert "text/csv" in csv_resp.headers.get("content-type", "").lower()
    assert_no_non_eur_currency(csv_resp.text)

    reader = csv.DictReader(io.StringIO(csv_resp.text))
    rows = list(reader)
    assert reader.fieldnames is not None and len(reader.fieldnames) >= 10
    assert len(rows) == len(mon_ledger)
    header_lower = {h.lower() for h in reader.fieldnames}
    assert any("eur" in h for h in header_lower), f"Expected EUR column headers, got {reader.fieldnames}"


# =============================================================================
# F21 — Backend Contracts Powering Workspace 2 `PortfolioMonitor.tsx` (T1-F21-01..05)
# =============================================================================


def test_t1_f21_01_monitor_contract_powers_5_eur_kpis(api_client, db_engine):
    """T1-F21-01: Monitor API exposes all 5 EUR KPI fields with valid finite numeric values."""
    with db_engine.begin() as conn:
        _seed_m2_portfolio_universe(conn)

    viewer = api_client("viewer")
    resp = viewer.get("/api/portfolio/monitor")
    assert resp.status_code == 200
    payload = resp.json()
    kpis = payload.get("kpis", payload)
    required_kpis = (
        "aggregated_exposure_eur",
        "weighted_avg_waci",
        "financed_emissions_ktco2e",
        "critical_hotspots",
        "stewardship_coverage_pct",
    )
    for key in required_kpis:
        assert key in kpis, f"Missing required PortfolioMonitor KPI {key!r}; found {sorted(kpis.keys())}"
    for num_key in ("aggregated_exposure_eur", "weighted_avg_waci", "financed_emissions_ktco2e", "stewardship_coverage_pct"):
        val = float(kpis[num_key])
        assert math.isfinite(val) and val >= 0.0
    assert_no_non_eur_currency(payload)


def test_t1_f21_02_monitor_slice_and_risk_lens_dimensions(api_client, db_engine):
    """T1-F21-02: Monitor supports all multi-dimensional slice and risk_lens query parameters."""
    with db_engine.begin() as conn:
        _seed_m2_portfolio_universe(conn)

    viewer = api_client("viewer")
    for slice_dim in ("sector", "region", "assetClass", "programme", "tier", "barrier"):
        resp = viewer.get("/api/portfolio/monitor", params={"slice": slice_dim})
        assert resp.status_code == 200, f"slice={slice_dim} failed: {resp.status_code} {resp.text}"
        assert_no_non_eur_currency(resp.json())

    for lens in ("composite", "walkTalkGap", "waci", "govNorms"):
        resp = viewer.get("/api/portfolio/monitor", params={"risk_lens": lens})
        assert resp.status_code == 200, f"risk_lens={lens} failed: {resp.status_code} {resp.text}"


def test_t1_f21_03_monitor_6_programme_gap_and_norm_severity_contract(api_client, db_engine):
    """T1-F21-03: Monitor Layer 2B exposes all 6 built-in programmes (5 gap-% + norm_violations severity)."""
    with db_engine.begin() as conn:
        _seed_m2_portfolio_universe(conn)

    viewer = api_client("viewer")
    resp = viewer.get("/api/portfolio/monitor")
    assert resp.status_code == 200
    data = resp.json()
    progs = data.get("programmes") or data.get("programme_gaps") or data.get("programme_radar")
    assert progs is not None, f"Missing 6-programme gap/norm-severity section in Monitor payload: {sorted(data.keys())}"
    prog_ids = {str(p.get("programme_id", p.get("id", ""))) for p in progs} if isinstance(progs, list) else set(progs.keys())
    for built_in in BUILTIN_PROGRAMMES:
        assert built_in in prog_ids, f"Built-in programme {built_in!r} missing from Monitor payload: {prog_ids}"


def test_t1_f21_04_monitor_4_heatmap_modes_and_ledger_sort_contract(api_client, db_engine):
    """T1-F21-04: Monitor exposes all 4 heatmap modes and full Risk Ledger sort fields."""
    with db_engine.begin() as conn:
        _seed_m2_portfolio_universe(conn)

    viewer = api_client("viewer")
    resp = viewer.get("/api/portfolio/monitor")
    assert resp.status_code == 200
    data = resp.json()
    heatmaps = data.get("heatmaps")
    assert isinstance(heatmaps, dict), f"Expected dict 'heatmaps' in Monitor payload, got {type(heatmaps)}"
    for mode in HEATMAP_MODES:
        assert mode in heatmaps, f"Missing heatmap mode {mode!r}; found {sorted(heatmaps.keys())}"

    ledger = data.get("ledger") or data.get("risk_ledger") or data.get("issuers")
    assert isinstance(ledger, list) and len(ledger) > 0
    sample = ledger[0]
    for field in ("composite_risk_score", "aggregated_eur", "financed_emissions_ktco2e", "walk_talk_gap", "waci_tco2e_per_eur_m"):
        assert field in sample, f"Risk Ledger row missing sortable field {field!r}: {sorted(sample.keys())}"


def test_t1_f21_05_openapi_exposes_all_portfolio_monitor_and_chart_endpoints(api_client):
    """T1-F21-05: Live FastAPI OpenAPI schema exposes Monitor, Ask, CLI-Chart, and Ledger CSV routes."""
    viewer = api_client("viewer")
    resp = viewer.get("/openapi.json")
    assert resp.status_code == 200
    paths = resp.json().get("paths", {})
    expected = (
        ("get", "/api/portfolio/monitor"),
        ("post", "/api/portfolio/ask"),
        ("post", "/api/portfolio/cli-chart"),
        ("get", "/api/portfolio/ledger.csv"),
    )
    for method, path in expected:
        assert path in paths, f"OpenAPI missing required M2 route {path!r}"
        assert method in paths[path], f"OpenAPI route {path!r} missing HTTP method {method.upper()}"
