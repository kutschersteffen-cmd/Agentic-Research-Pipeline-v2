import { describe, it } from "node:test";
import assert from "node:assert/strict";
import {
  buildHeatmapMatrix,
  buildLedgerCsv,
  classifyRiskZone,
  computeMonitorKpis,
  computeProgrammeGapRadar,
  escapeCsvCell,
  filterIssuers,
  formatBarrierPolarity,
  formatEur,
  pinChartToCanvas,
  sortLedger,
  unpinChart,
  type ChartSpec,
  type PortfolioMonitorIssuer,
} from "../src/lib/portfolioMonitor.ts";

const SAMPLE: PortfolioMonitorIssuer[] = [
  {
    company_id: "00000000-0000-0000-0000-000000000001",
    issuer_name: "RWE AG",
    sector: "Utilities",
    region: "DE",
    aggregated_eur: 145_000_000,
    equity_eur: 100_000_000,
    fixed_income_eur: 45_000_000,
    portfolios_holding: 2,
    portfolio_ids: ["fund_a", "fund_b"],
    waci_tco2e_per_eur_m: 820,
    financed_emissions_ktco2e: 410,
    walk_talk_gap: 28,
    composite_risk_score: 84,
    climate_gap: 88,
    nature_gap: 35,
    governance_gap: 42,
    ai_gap: 10,
    supply_chain_gap: 25,
    norm_severity: 65,
  },
  {
    company_id: "00000000-0000-0000-0000-000000000002",
    issuer_name: 'TotalEnergies, "SE"',
    sector: "Energy",
    region: "FR",
    aggregated_eur: 42_000_000,
    equity_eur: 42_000_000,
    fixed_income_eur: 0,
    portfolios_holding: 1,
    portfolio_ids: ["fund_a"],
    waci_tco2e_per_eur_m: 410,
    financed_emissions_ktco2e: 180,
    walk_talk_gap: 18,
    composite_risk_score: 64,
    climate_gap: 72,
    nature_gap: 60,
    governance_gap: 30,
    ai_gap: 5,
    supply_chain_gap: 55,
    norm_severity: 70,
  },
  {
    company_id: "00000000-0000-0000-0000-000000000003",
    issuer_name: "GreenGrid NV",
    sector: "Utilities",
    region: "NL",
    aggregated_eur: 12_000_000,
    equity_eur: 0,
    fixed_income_eur: 12_000_000,
    portfolios_holding: 1,
    portfolio_ids: ["fund_b"],
    waci_tco2e_per_eur_m: 45,
    financed_emissions_ktco2e: 4,
    walk_talk_gap: 3,
    composite_risk_score: 22,
    climate_gap: 10,
  },
];

describe("portfolioMonitor pure logic (M2 F21)", () => {
  it("computes EUR KPIs and handles empty input without NaN", () => {
    const kpis = computeMonitorKpis(SAMPLE);
    assert.equal(kpis.total_aum_eur, 199_000_000);
    assert.equal(kpis.equity_eur + kpis.fixed_income_eur, kpis.total_aum_eur);
    assert.equal(kpis.hotspot_count, 1);
    assert.ok(formatEur(kpis.total_aum_eur).includes("€"));
    assert.ok(!formatEur(kpis.total_aum_eur).includes("$"));
    assert.ok(!formatEur(kpis.total_aum_eur).includes("£"));

    const empty = computeMonitorKpis([]);
    assert.equal(empty.total_aum_eur, 0);
    assert.equal(empty.weighted_waci_tco2e_per_eur_m, 0);
    assert.equal(Number.isNaN(empty.avg_walk_talk_gap), false);
  });

  it("classifies Hot-Spot / Watch / Aligned boundaries deterministically", () => {
    assert.equal(classifyRiskZone({ aggregated_eur: 105_000_000, composite_risk_score: 72, walk_talk_gap: 5 }), "Hot-Spot");
    assert.equal(classifyRiskZone({ aggregated_eur: 104_999_999, composite_risk_score: 72, walk_talk_gap: 5 }), "Watch");
    assert.equal(classifyRiskZone({ aggregated_eur: 28_000_000, composite_risk_score: 40, walk_talk_gap: 15 }), "Watch");
    assert.equal(classifyRiskZone({ aggregated_eur: 10_000_000, composite_risk_score: 20, walk_talk_gap: 4 }), "Aligned");
  });

  it("supports composable filters, regex-safe search, sorting, 6-programme radar, and R8 barrier polarity", () => {
    assert.equal(filterIssuers(SAMPLE, { portfolioId: "fund_b", assetClass: "fixed_income" }).length, 2);
    assert.equal(filterIssuers(SAMPLE, { search: "[invalid(regex" }).length, 0);
    assert.equal(sortLedger(SAMPLE, "financed_emissions", "desc")[0].issuer_name, "RWE AG");

    const radar = computeProgrammeGapRadar(SAMPLE);
    assert.equal(radar.length, 6);
    assert.equal(radar.find((r) => r.programmeId === "norm_violations")?.flaggedCount, 2);

    const high = formatBarrierPolarity("H");
    const low = formatBarrierPolarity("L");
    assert.equal(high.isLowFeasibility, false);
    assert.equal(high.tone, "emerald");
    assert.equal(low.isLowFeasibility, true);
    assert.equal(low.tone, "rose");

    const hm = buildHeatmapMatrix(SAMPLE, "sector_barrier", [
      { sector: "Utilities", jurisdiction: "EU", category: "Regulation", rating: "H" },
      { sector: "Utilities", jurisdiction: "US", category: "Demand & Economics", rating: "L" },
    ]);
    assert.equal(hm.cells.length, 2);
    assert.equal(hm.cells[0].rating, "H");
  });

  it("escapes RFC-4180 CSV cells and manages Pinned Canvas immutably", () => {
    assert.equal(escapeCsvCell('TotalEnergies, "SE"'), '"TotalEnergies, ""SE"""');
    const csv = buildLedgerCsv(SAMPLE);
    assert.ok(csv.includes('"TotalEnergies, ""SE"""'));
    assert.ok(!csv.includes("$"));

    const spec: ChartSpec = {
      chart_type: "bar",
      title: "Top Positions",
      currency: "EUR",
      x_field: "label",
      y_field: "value",
      data: [{ label: "RWE AG", value: 145_000_000 }],
    };
    const p1 = pinChartToCanvas([], spec, "c1");
    assert.equal(p1.length, 1);
    assert.equal(unpinChart(p1, "c1").length, 0);
  });
});
