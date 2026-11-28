"""StewardIQ E2E Tier 2 — Milestone M2 Boundary, Corner & Negative Tests (F17–F21, 25 tests).

Strictly opaque-box, requirement-driven boundary & error-contract tests covering:
- F17: ChartSpec schema validation errors, R5 EUR-only rejection, empty data, XML escaping, extreme values
- F18: `arp portfolio chart` invalid flags, `--top <= 0`, zero-match filter, SQL-injection rejection
- F19: `/api/portfolio/ask` unresolvable queries, empty prompt, partial coverage denominator, `/cli-chart` injection guard
- F20: `/api/portfolio/monitor` & `ledger.csv` empty DB, unknown portfolio, invalid query params, RFC-4180 escaping, R8 polarity
- F21: Hot-spot boundary thresholds (105M/28M/72/71.99), R5 currency audit, 401 auth guard, walk_talk_gap clamping
"""

from __future__ import annotations

import csv
import importlib
import io
import xml.etree.ElementTree as ET
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy import text

from tests.e2e_stewardiq._helpers import (
    assert_cli_subcommand_registered,
    assert_no_non_eur_currency,
    assert_openapi_path_registered,
    ensure_stewardiq_programmes,
    has_table,
    seed_barrier_fact,
    seed_company,
    seed_engagement,
    seed_field_observation,
    seed_holding,
)

pytestmark = [pytest.mark.e2e, pytest.mark.tier2]


def _load_chart_spec_cls() -> Any:
    mod = importlib.import_module("arp.schemas.chart_spec")
    cls = getattr(mod, "ChartSpec", None)
    assert cls is not None, "arp.schemas.chart_spec must export ChartSpec"
    return cls


def _load_render_svg() -> Any:
    engine = importlib.import_module("arp.portfolio.chart_engine")
    for name in ("render_svg", "render_chart_svg", "chart_spec_to_svg"):
        fn = getattr(engine, name, None)
        if callable(fn):
            return fn
    raise AssertionError("arp.portfolio.chart_engine missing SVG renderer function")


def _seed_single_issuer(
    conn: Any,
    *,
    name: str,
    portfolio_id: str = "fund_boundary",
    eur: float = 120_000_000.0,
    waci: float | None = 250.0,
    fin_factor: float | None = 1.5,
    walk: float = 50.0,
    talk: float = 70.0,
    composite: float = 75.0,
    sector: str = "Utilities",
    country: str = "DE",
    isin: str = "DE0001111111",
    tier: str = "bilateral",
) -> Any:
    ensure_stewardiq_programmes(conn)
    cid = seed_company(conn, name=name, country=country, sector=sector, isin=isin)
    seed_holding(
        conn,
        cid,
        portfolio_id=portfolio_id,
        security_id=f"sec_{isin}",
        isin=isin,
        asset_class="equity",
        market_value_eur=eur,
        as_of_date="2025-12-31",
    )
    if waci is not None:
        seed_field_observation(conn, cid, "climate_carbon_intensity", canonical_value=waci)
    if fin_factor is not None:
        seed_field_observation(conn, cid, "financed_emissions_factor", canonical_value=fin_factor)
    seed_field_observation(conn, cid, "walk_score", canonical_value=walk)
    seed_field_observation(conn, cid, "talk_score", canonical_value=talk)
    seed_field_observation(conn, cid, "composite_risk_score", canonical_value=composite)
    seed_engagement(conn, cid, coverage_tier=tier)
    return cid


# =============================================================================
# F17 — ChartSpec & vl-convert-python Boundary Cases (T2-F17-01..05)
# =============================================================================


def test_t2_f17_01_invalid_chart_type_rejected():
    """T2-F17-01: Invalid chart_type ('pie3d', 'radar') raises Pydantic ValidationError."""
    chart_spec_cls = _load_chart_spec_cls()
    for bad_type in ("pie3d", "radar"):
        with pytest.raises(ValidationError):
            chart_spec_cls.model_validate(
                {
                    "chart_type": bad_type,
                    "title": "Invalid Chart",
                    "metric": "exposure_eur",
                    "group_by": "company_name",
                    "currency": "EUR",
                    "data": [{"label": "RWE AG", "value": 100.0}],
                    "cli_command": "arp portfolio chart --type bar --group-by company_name --metric exposure_eur",
                }
            )


def test_t2_f17_02_non_eur_currency_rejected_r5():
    """T2-F17-02: Constructing ChartSpec with USD or GBP currency fails validation (R5)."""
    chart_spec_cls = _load_chart_spec_cls()
    for bad_ccy in ("USD", "GBP", "$", "£"):
        with pytest.raises(ValidationError):
            chart_spec_cls.model_validate(
                {
                    "chart_type": "bar",
                    "title": "Non-EUR Chart",
                    "metric": "exposure_eur",
                    "group_by": "company_name",
                    "currency": bad_ccy,
                    "data": [{"label": "RWE AG", "value": 100.0}],
                    "cli_command": "arp portfolio chart --type bar --group-by company_name --metric exposure_eur",
                }
            )


def test_t2_f17_03_empty_data_safe_validation_or_svg():
    """T2-F17-03: Empty dataset either raises structured validation error or renders valid empty SVG."""
    chart_spec_cls = _load_chart_spec_cls()
    render_svg = _load_render_svg()
    payload = {
        "chart_type": "bar",
        "title": "Empty Portfolio Exposure (EUR)",
        "metric": "exposure_eur",
        "group_by": "company_name",
        "currency": "EUR",
        "data": [],
        "cli_command": "arp portfolio chart --type bar --group-by company_name --metric exposure_eur",
    }
    try:
        spec = chart_spec_cls.model_validate(payload)
    except ValidationError:
        return
    svg = render_svg(spec)
    if isinstance(svg, bytes):
        svg = svg.decode("utf-8")
    root = ET.fromstring(svg)
    assert root.tag.endswith("svg")


def test_t2_f17_04_xml_special_chars_escaped_valid_xml():
    """T2-F17-04: Special XML chars in issuer names render valid XML-escaped SVG."""
    chart_spec_cls = _load_chart_spec_cls()
    render_svg = _load_render_svg()
    tricky_name = "AT&T <Europe> & 'Co'"
    spec = chart_spec_cls.model_validate(
        {
            "chart_type": "bar",
            "title": f"Exposure: {tricky_name} (EUR)",
            "metric": "exposure_eur",
            "group_by": "company_name",
            "currency": "EUR",
            "data": [{"label": tricky_name, "value": 125_000_000.0}],
            "cli_command": "arp portfolio chart --type bar --group-by company_name --metric exposure_eur",
        }
    )
    svg = render_svg(spec)
    if isinstance(svg, bytes):
        svg = svg.decode("utf-8")
    root = ET.fromstring(svg)
    assert root.tag.endswith("svg")
    assert "AT&T" in "".join(root.itertext())


def test_t2_f17_05_extreme_values_and_single_point_zero_nan_infinity():
    """T2-F17-05: Extreme EUR values (0.0, 9.99e11) and single-point pareto/donut produce zero NaN/Infinity."""
    chart_spec_cls = _load_chart_spec_cls()
    render_svg = _load_render_svg()
    cases = (
        ("bar", [{"label": "Zero Co", "value": 0.0}, {"label": "Mega Co", "value": 9.99e11}]),
        ("pareto", [{"label": "Solo Emitter", "value": 120.5, "cumulative_pct": 100.0}]),
        ("donut", [{"label": "Solo Sector", "value": 50_000_000.0}]),
    )
    for chart_type, rows in cases:
        spec = chart_spec_cls.model_validate(
            {
                "chart_type": chart_type,
                "title": f"Extreme {chart_type} (EUR)",
                "metric": "exposure_eur",
                "group_by": "company_name",
                "currency": "EUR",
                "data": rows,
                "cli_command": f"arp portfolio chart --type {chart_type} --group-by company_name --metric exposure_eur",
            }
        )
        svg = render_svg(spec)
        if isinstance(svg, bytes):
            svg = svg.decode("utf-8")
        root = ET.fromstring(svg)
        assert root.tag.endswith("svg")
        assert "NaN" not in svg and "Infinity" not in svg, f"SVG for {chart_type} leaked NaN/Infinity"


# =============================================================================
# F18 — `arp portfolio chart` CLI Boundary Cases (T2-F18-01..05)
# =============================================================================


def test_t2_f18_01_cli_unknown_metric_exits_nonzero(cli_runner, db_engine):
    """T2-F18-01: Unknown `--metric bogus_metric` exits non-zero with clear error listing valid metrics."""
    with db_engine.begin() as conn:
        _seed_single_issuer(conn, name="RWE AG", isin="DE0007037129")

    assert_cli_subcommand_registered(cli_runner, ["portfolio", "chart"])
    res = cli_runner(
        ["portfolio", "chart", "--type", "bar", "--group-by", "company_name", "--metric", "bogus_metric", "--export", "json"]
    )
    assert "No such command" not in res.output
    assert res.exit_code != 0
    assert "bogus_metric" in res.output or "metric" in res.output.lower()


def test_t2_f18_02_cli_unknown_type_and_export_exit_nonzero(cli_runner, db_engine):
    """T2-F18-02: Unknown `--type scatter3d` and unknown `--export pdf` exit non-zero."""
    with db_engine.begin() as conn:
        _seed_single_issuer(conn, name="RWE AG", isin="DE0007037129")

    assert_cli_subcommand_registered(cli_runner, ["portfolio", "chart"])
    r_type = cli_runner(
        ["portfolio", "chart", "--type", "scatter3d", "--group-by", "company_name", "--metric", "exposure_eur", "--export", "json"]
    )
    assert "No such command" not in r_type.output
    assert r_type.exit_code != 0

    r_exp = cli_runner(
        ["portfolio", "chart", "--type", "bar", "--group-by", "company_name", "--metric", "exposure_eur", "--export", "pdf"]
    )
    assert "No such command" not in r_exp.output
    assert r_exp.exit_code != 0


def test_t2_f18_03_cli_top_zero_and_negative_exit_nonzero(cli_runner, db_engine):
    """T2-F18-03: `--top 0` and `--top -5` exit non-zero with validation error."""
    with db_engine.begin() as conn:
        _seed_single_issuer(conn, name="RWE AG", isin="DE0007037129")

    assert_cli_subcommand_registered(cli_runner, ["portfolio", "chart"])
    for bad_top in ("0", "-5"):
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
                bad_top,
                "--export",
                "json",
            ]
        )
        assert "No such command" not in res.output
        assert res.exit_code != 0, f"Expected non-zero exit for --top {bad_top}"


def test_t2_f18_04_cli_zero_match_filter_handled_safely(cli_runner, db_engine):
    """T2-F18-04: Filter matching zero issuers (`risk>=999`) exits cleanly without traceback crash."""
    with db_engine.begin() as conn:
        _seed_single_issuer(conn, name="RWE AG", composite=75.0, isin="DE0007037129")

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
            "risk>=999",
            "--export",
            "json",
        ]
    )
    assert res.exit_code == 0, f"Zero-match filter crashed: {res.exit_code}\n{res.output}"
    assert "Traceback" not in res.output


def test_t2_f18_05_cli_sql_injection_filter_rejected_without_db_harm(cli_runner, db_engine):
    """T2-F18-05: SQL-injection `--filter "1=1; DROP TABLE holdings;--"` is rejected with zero DB harm."""
    with db_engine.begin() as conn:
        _seed_single_issuer(conn, name="RWE AG", isin="DE0007037129")
        before_count = conn.execute(text("SELECT COUNT(*) FROM holdings")).scalar_one()

    assert_cli_subcommand_registered(cli_runner, ["portfolio", "chart"])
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
            "1=1; DROP TABLE holdings;--",
            "--export",
            "json",
        ]
    )
    assert "No such command" not in res.output
    assert res.exit_code != 0, "SQL-injection filter string must be rejected"
    with db_engine.connect() as conn:
        assert has_table(conn, "holdings"), "holdings table was dropped!"
        after_count = conn.execute(text("SELECT COUNT(*) FROM holdings")).scalar_one()
    assert after_count == before_count


# =============================================================================
# F19 — Upgraded ARP Chat & CLI-Chart Boundary Cases (T2-F19-01..05)
# =============================================================================


def test_t2_f19_01_ask_unknown_company_resolvable_false_no_fabricated_eur(api_client, db_engine):
    """T2-F19-01: Unknown company returns resolvable=False with clarification and zero fabricated EUR."""
    with db_engine.begin() as conn:
        _seed_single_issuer(conn, name="RWE AG", isin="DE0007037129")

    analyst = api_client("analyst")
    resp = analyst.post("/api/portfolio/ask", json={"question": "What is our exposure to NonExistentCorpXYZ?"})
    assert resp.status_code == 200, f"Unexpected status: {resp.status_code} {resp.text}"
    body = resp.json()
    assert body.get("resolvable") is False
    assert body.get("chart_spec") is None
    clarification = str(body.get("clarification") or body.get("answer") or body.get("reason") or "")
    assert len(clarification.strip()) > 0
    assert "120,000,000" not in clarification and "120M" not in clarification


def test_t2_f19_02_ask_unsupported_dimension_resolvable_false(api_client, db_engine):
    """T2-F19-02: Unsupported dimension ('Group by CEO zodiac sign') returns resolvable=False."""
    with db_engine.begin() as conn:
        _seed_single_issuer(conn, name="RWE AG", isin="DE0007037129")

    analyst = api_client("analyst")
    resp = analyst.post("/api/portfolio/ask", json={"question": "Group our portfolio exposure by CEO zodiac sign"})
    assert resp.status_code == 200, f"Unexpected status: {resp.status_code} {resp.text}"
    body = resp.json()
    assert body.get("resolvable") is False
    assert body.get("chart_spec") is None


def test_t2_f19_03_ask_empty_and_whitespace_prompt_rejected(api_client, db_engine):
    """T2-F19-03: Empty or whitespace-only question returns 422 (or 400)."""
    analyst = api_client("analyst")
    for bad_q in ("", "   \t\n  "):
        resp = analyst.post("/api/portfolio/ask", json={"question": bad_q})
        assert resp.status_code in (400, 422), f"Expected 422/400 for blank question {bad_q!r}, got {resp.status_code}"


def test_t2_f19_04_ask_partial_coverage_excludes_missing_issuer_from_denominator(api_client, db_engine):
    """T2-F19-04: Partial coverage_pct (<100%) excludes missing issuer from weighted-average denominator."""
    with db_engine.begin() as conn:
        _seed_single_issuer(conn, name="Covered One AG", eur=100_000_000.0, waci=100.0, isin="DE0002000001")
        _seed_single_issuer(conn, name="Covered Two AG", eur=100_000_000.0, waci=200.0, isin="DE0002000002")
        _seed_single_issuer(conn, name="Missing WACI AG", eur=100_000_000.0, waci=None, isin="DE0002000003")

    analyst = api_client("analyst")
    resp = analyst.post("/api/portfolio/ask", json={"question": "What is our portfolio weighted average WACI?"})
    assert resp.status_code == 200, f"ask WACI failed: {resp.status_code} {resp.text}"
    body = resp.json()
    assert body.get("resolvable") is True
    coverage = body.get("coverage_pct")
    if coverage is None and isinstance(body.get("chart_spec"), dict):
        coverage = body["chart_spec"].get("coverage_pct")
    assert coverage is not None
    assert float(coverage) == pytest.approx(66.67, abs=1.0)
    # Weighted average over the 2 covered equal-EUR issuers is 150.0 (NOT 100.0 if missing were coerced to 0)
    mon = analyst.get("/api/portfolio/monitor")
    assert mon.status_code == 200
    mon_waci = float(mon.json().get("kpis", mon.json())["weighted_avg_waci"])
    assert mon_waci == pytest.approx(150.0, abs=1.0), (
        f"Missing issuer must be excluded from WACI denominator (expected ~150.0, got {mon_waci})"
    )


def test_t2_f19_05_cli_chart_endpoint_rejects_shell_metacharacters(api_client, db_engine):
    """T2-F19-05: POST /api/portfolio/cli-chart rejects shell metacharacters without invoking a shell."""
    with db_engine.begin() as conn:
        _seed_single_issuer(conn, name="RWE AG", isin="DE0007037129")

    analyst = api_client("analyst")
    malicious_commands = (
        "arp portfolio chart --type bar --metric exposure_eur; rm -rf /tmp/fake",
        "arp portfolio chart --type bar --metric $(whoami)",
        "arp portfolio chart --type bar --metric exposure_eur | cat /etc/passwd",
        "arp portfolio chart --type bar --metric exposure_eur && echo pwned",
    )
    for cmd in malicious_commands:
        resp = analyst.post("/api/portfolio/cli-chart", json={"command": cmd})
        assert resp.status_code in (400, 422), (
            f"Shell metacharacter payload must be rejected with 400/422, got {resp.status_code} for {cmd!r}"
        )


# =============================================================================
# F20 — Portfolio Monitor & Ledger CSV Boundary Cases (T2-F20-01..05)
# =============================================================================


def test_t2_f20_01_monitor_empty_holdings_zeroed_kpis_and_header_only_csv(api_client, db_engine):
    """T2-F20-01: Empty holdings returns 200 zeroed KPIs (no div-by-0) and header-only CSV."""
    viewer = api_client("viewer")
    resp = viewer.get("/api/portfolio/monitor")
    assert resp.status_code == 200, f"Empty monitor failed: {resp.status_code} {resp.text}"
    data = resp.json()
    kpis = data.get("kpis", data)
    assert float(kpis["aggregated_exposure_eur"]) == 0.0
    assert float(kpis["weighted_avg_waci"]) == 0.0
    assert float(kpis["financed_emissions_ktco2e"]) == 0.0
    ledger = data.get("ledger") or data.get("risk_ledger") or data.get("issuers")
    assert ledger == []

    csv_resp = viewer.get("/api/portfolio/ledger.csv")
    assert csv_resp.status_code == 200
    reader = csv.DictReader(io.StringIO(csv_resp.text))
    assert reader.fieldnames is not None and len(reader.fieldnames) > 0
    assert list(reader) == []


def test_t2_f20_02_monitor_unknown_portfolio_id_no_500(api_client, db_engine):
    """T2-F20-02: Non-existent portfolio_id is handled cleanly (404 or empty 200, never 500)."""
    with db_engine.begin() as conn:
        _seed_single_issuer(conn, name="RWE AG", portfolio_id="fund_real", isin="DE0007037129")

    viewer = api_client("viewer")
    assert_openapi_path_registered(viewer, "/api/portfolio/monitor", method="get")
    valid_resp = viewer.get("/api/portfolio/monitor", params={"portfolio_id": "fund_real"})
    assert valid_resp.status_code == 200, (
        f"Seeded portfolio 'fund_real' must return 200 before testing unknown portfolio: "
        f"{valid_resp.status_code} {valid_resp.text}"
    )
    valid_ledger = (
        valid_resp.json().get("ledger")
        or valid_resp.json().get("risk_ledger")
        or valid_resp.json().get("issuers")
    )
    assert isinstance(valid_ledger, list) and len(valid_ledger) == 1

    resp = viewer.get("/api/portfolio/monitor", params={"portfolio_id": "nonexistent_portfolio_999"})
    assert resp.status_code in (200, 404), f"Unexpected status {resp.status_code}: {resp.text}"
    if resp.status_code == 200:
        ledger = resp.json().get("ledger") or resp.json().get("risk_ledger") or resp.json().get("issuers")
        assert ledger == []


def test_t2_f20_03_monitor_invalid_query_params_rejected(api_client, db_engine):
    """T2-F20-03: Invalid asset_class, risk_lens, or slice query parameter returns 422/400."""
    viewer = api_client("viewer")
    for bad_params in (
        {"asset_class": "crypto"},
        {"risk_lens": "zodiac"},
        {"slice": "galaxy"},
    ):
        resp = viewer.get("/api/portfolio/monitor", params=bad_params)
        assert resp.status_code in (400, 422), (
            f"Invalid params {bad_params} should return 422/400, got {resp.status_code}"
        )


def test_t2_f20_04_ledger_csv_escapes_commas_and_quotes_rfc4180(api_client, db_engine):
    """T2-F20-04: Issuer name with commas and quotes round-trips cleanly via RFC-4180 CSV."""
    tricky_issuer = 'Alpha, "Beta" AG'
    with db_engine.begin() as conn:
        _seed_single_issuer(conn, name=tricky_issuer, isin="DE0003000001")

    viewer = api_client("viewer")
    csv_resp = viewer.get("/api/portfolio/ledger.csv")
    assert csv_resp.status_code == 200
    rows = list(csv.DictReader(io.StringIO(csv_resp.text)))
    assert len(rows) == 1
    row = rows[0]
    issuer_val = row.get("Issuer") or row.get("issuer_name") or row.get("issuer")
    assert issuer_val == tricky_issuer, f"RFC-4180 CSV failed round-trip: expected {tricky_issuer!r}, got {issuer_val!r}"
    assert_no_non_eur_currency(csv_resp.text)


def test_t2_f20_05_monitor_region_barrier_heatmap_preserves_r8_polarity(api_client, db_engine):
    """T2-F20-05: regionBarrier heatmap preserves R8 polarity (H=High feasibility, L=Low feasibility)."""
    with db_engine.begin() as conn:
        _seed_single_issuer(conn, name="RWE AG", sector="Utilities", country="DE", isin="DE0007037129")
        for region, gw_val in (("European Union", 12.5), ("United States", 18.0), ("China", 45.0)):
            seed_barrier_fact(
                conn,
                code="PWR-T2",
                region=region,
                fact="storage_gw",
                value=gw_val,
                unit="GW",
                quote=f"Installed grid-scale battery storage in {region} reached {gw_val} GW.",
                source_key="IEA_Energy_Storage",
                entered_by="analyst_1",
                machine_checked=True,
            )
        bf_count = conn.execute(
            text("SELECT COUNT(*) FROM barrier_facts WHERE code = 'PWR-T2'")
        ).scalar_one()
        assert bf_count >= 3

    viewer = api_client("viewer")
    resp = viewer.get("/api/portfolio/monitor")
    assert resp.status_code == 200
    heatmaps = resp.json().get("heatmaps", {})
    assert "regionBarrier" in heatmaps, f"Missing regionBarrier heatmap: {sorted(heatmaps.keys())}"
    rb_serialized = str(heatmaps["regionBarrier"])
    # R8 invariant: never invert H/L labels
    assert "H = Low" not in rb_serialized and "L = High Feasibility" not in rb_serialized
    assert "High Barrier (H)" not in rb_serialized and "Low Barrier (L)" not in rb_serialized


# =============================================================================
# F21 — Backend Monitor/Ask/CLI-Chart Boundary Contracts (T2-F21-01..05)
# =============================================================================


def test_t2_f21_01_hotspot_threshold_boundaries_all_vs_single_portfolio(api_client, db_engine):
    """T2-F21-01: Exact hot-spot thresholds (all: 105M & composite>=72; single fund: 28M & composite>=72)."""
    with db_engine.begin() as conn:
        _seed_single_issuer(
            conn, name="Exact All Hotspot", portfolio_id="fund_a", eur=105_000_000.0, composite=72.0, isin="DE0004000001"
        )
        _seed_single_issuer(
            conn, name="Just Below Risk", portfolio_id="fund_a", eur=105_000_000.0, composite=71.99, isin="DE0004000002"
        )
        _seed_single_issuer(
            conn, name="Single Fund Hotspot", portfolio_id="fund_b", eur=28_000_000.0, composite=72.0, isin="DE0004000003"
        )
        _seed_single_issuer(
            conn, name="Single Fund Below", portfolio_id="fund_b", eur=27_990_000.0, composite=72.0, isin="DE0004000004"
        )

    viewer = api_client("viewer")
    r_all = viewer.get("/api/portfolio/monitor")
    assert r_all.status_code == 200
    by_name_all = {
        (row.get("issuer_name") or row.get("name")): row
        for row in (r_all.json().get("ledger") or r_all.json().get("risk_ledger") or r_all.json().get("issuers"))
    }
    assert by_name_all["Exact All Hotspot"]["is_critical_hotspot"] is True
    assert by_name_all["Just Below Risk"]["is_critical_hotspot"] is False
    assert by_name_all["Single Fund Hotspot"]["is_critical_hotspot"] is False

    r_single = viewer.get("/api/portfolio/monitor", params={"portfolio_id": "fund_b"})
    assert r_single.status_code == 200
    by_name_b = {
        (row.get("issuer_name") or row.get("name")): row
        for row in (r_single.json().get("ledger") or r_single.json().get("risk_ledger") or r_single.json().get("issuers"))
    }
    assert by_name_b["Single Fund Hotspot"]["is_critical_hotspot"] is True
    assert by_name_b["Single Fund Below"]["is_critical_hotspot"] is False


def test_t2_f21_02_r5_strict_zero_usd_gbp_across_all_m2_payloads(api_client, db_engine):
    """T2-F21-02: Strict R5 zero '$'/'£' currency audit across Monitor, Ask, CLI-Chart, and Ledger CSV."""
    with db_engine.begin() as conn:
        _seed_single_issuer(conn, name="RWE AG", eur=185_000_000.0, isin="DE0007037129")

    analyst = api_client("analyst")
    r_mon = analyst.get("/api/portfolio/monitor")
    r_ask = analyst.post("/api/portfolio/ask", json={"question": "Top 5 largest positions in EUR"})
    r_cli = analyst.post(
        "/api/portfolio/cli-chart",
        json={"command": "arp portfolio chart --type bar --group-by company_name --metric exposure_eur --export json"},
    )
    r_csv = analyst.get("/api/portfolio/ledger.csv")

    assert r_mon.status_code == 200
    assert r_ask.status_code == 200
    assert r_cli.status_code == 200
    assert r_csv.status_code == 200
    assert_no_non_eur_currency(r_mon.json())
    assert_no_non_eur_currency(r_ask.json())
    assert_no_non_eur_currency(r_cli.json())
    assert_no_non_eur_currency(r_csv.text)


def test_t2_f21_03_unauthenticated_401_on_all_m2_portfolio_endpoints(api_client):
    """T2-F21-03: Unauthenticated requests receive 401 across Monitor, Ask, CLI-Chart, and Ledger CSV."""
    anon = api_client(None)
    assert anon.get("/api/portfolio/monitor").status_code == 401
    assert anon.post("/api/portfolio/ask", json={"question": "Top positions"}).status_code == 401
    assert anon.post("/api/portfolio/cli-chart", json={"command": "arp portfolio chart"}).status_code == 401
    assert anon.get("/api/portfolio/ledger.csv").status_code == 401


def test_t2_f21_04_cli_chart_endpoint_rejects_invalid_metric_and_flags(api_client, db_engine):
    """T2-F21-04: POST /api/portfolio/cli-chart rejects unknown metric or disallowed CLI flags with 422/400."""
    with db_engine.begin() as conn:
        _seed_single_issuer(conn, name="RWE AG", isin="DE0007037129")

    analyst = api_client("analyst")
    bad_payloads = (
        {"command": "arp portfolio chart --type bar --metric unknown_metric --export json"},
        {"command": "arp portfolio chart --type bar --metric exposure_eur --evil-flag 1"},
        {"command": "arp db drop-all"},
    )
    for payload in bad_payloads:
        resp = analyst.post("/api/portfolio/cli-chart", json=payload)
        assert resp.status_code in (400, 422), f"Expected 400/422 for {payload}, got {resp.status_code}"


def test_t2_f21_05_monitor_walk_talk_gap_clamped_at_zero_when_walk_exceeds_talk(api_client, db_engine):
    """T2-F21-05: Monitor clamps walk_talk_gap at >= 0 when walk_score exceeds talk_score."""
    with db_engine.begin() as conn:
        _seed_single_issuer(
            conn,
            name="Walk Exceeds Talk AG",
            walk=88.0,
            talk=62.0,
            composite=40.0,
            isin="DE0005000001",
        )

    viewer = api_client("viewer")
    resp = viewer.get("/api/portfolio/monitor")
    assert resp.status_code == 200
    ledger = resp.json().get("ledger") or resp.json().get("risk_ledger") or resp.json().get("issuers")
    assert len(ledger) == 1
    assert float(ledger[0]["walk_talk_gap"]) == 0.0
