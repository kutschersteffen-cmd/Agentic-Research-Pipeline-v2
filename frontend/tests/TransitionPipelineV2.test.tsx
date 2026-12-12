// Transition Pipeline v2 (Slice 4) frontend tests: canonical company screen, executive header,
// ?from= return link in ScreenHead aside, Re-apply, 4-pillar PolicyPathways filter & CellWorkbench,
// and ScorecardBuilder Engine & Barrier Cap tab.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AppEntry } from "../src/App";
import { setToken } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const urlOf = (i: RequestInfo | URL) => (typeof i === "string" ? i : i instanceof URL ? i.toString() : i.url);

const COMPANY_DETAIL = {
  issuer_ref: "isin_DE000BASF111",
  company: "BASF SE",
  sector: "Chemicals",
  region: "European Union",
  walk_talk: { walk_pct: 68.0, talk_pct: 82.0 },
  capex: { actual_pct: 25.0, benchmark_pct: 50.0, gap_pp: -25.0, benchmark_status: "bundled" },
  redlines: { breached: 0, flags: 1, barrier_rating: "L" },
  abatement_on_l_or_m_tech_pct: 60.0,
  coverage: { pct: 75.0, presets: { transition_plan_indicators: { pct: 100.0, missing: [] } } },
  walk_talk_indicators: [],
  capex_detail: {
    ry_pct: 25.0,
    ry1_pct: 30.0,
    benchmark: { low_carbon_capex_pct: 50.0, status: "bundled", proposed: null },
    rd_tests: [],
    delivery_kpis: [],
  },
  redline_checks: [],
  internal_carbon_price: 120.0,
  scenario_prices: [],
  barrier_exposure: [],
  levers: [],
  companies: [{ issuer_ref: "isin_DE000BASF111", company: "BASF SE" }],
  overall_score: {
    raw_score: 77.5,
    flag_penalty: 3.0,
    post_penalty_score: 74.5,
    barrier_cap: 70.0,
    final_score: 70.0,
    capped_by_barriers: true,
    barrier_cap_reason: "Moderate barrier exposure",
    letter_rating: "AA",
    stewardiq_grade: "B",
    maturity_tier: "Advanced",
    feasibility_score: 62.0,
    feasibility_tier: "Moderate",
    binding_pillar: "economics",
    conclusion_label: "Credible — Execution Constrained",
    conclusion_summary: "BASF SE achieves Advanced plan credibility with Moderate execution feasibility.",
    recommended_actions: ["Mitigate economics barrier."],
    provisional: true,
    l_barrier_count: 1,
    m_barrier_count: 1,
    h_barrier_count: 2,
    low_barrier_exposure_pct: 30.0,
  },
  component_scores: [
    { dimension: "ambition", score: 22.0, max_score: 25.0, rationale: "Gross near-term target verified" },
    { dimension: "levers", score: 20.0, max_score: 25.0, rationale: "80% target coverage" },
    { dimension: "resources", score: 15.0, max_score: 20.0, rationale: "65% aligned CapEx" },
    { dimension: "governance", score: 12.0, max_score: 15.0, rationale: "Board approved" },
    { dimension: "delivery", score: 8.5, max_score: 15.0, rationale: "Tracking below baseline" },
  ],
  plan_findings: [{ rule_id: "CON_PROG_02", severity: "WARNING", dimension: "delivery", message: "Flat trajectory." }],
  pillar_feasibility: { regulation: 80.0, technology: 75.0, demand: 60.0, economics: 20.0 },
  pillar_ratings: { regulation: "H", technology: "H", demand: "M", economics: "L" },
  lever_assessments: [
    {
      lever_id: "lv_1",
      lever_name: "eFurnace Steam Cracker",
      action_type: "steel.h2_dri",
      status: "piloting",
      expected_impact: 500000,
      impact_share_pct: 60.0,
      regions_evaluated: ["European Union"],
      pillar_scores: { regulation: 80, technology: 75, demand: 60, economics: 20 },
      pillar_ratings: { regulation: "H", technology: "H", demand: "M", economics: "L" },
      binding_pillar: "economics",
      barrier_environment_score: 52.0,
      readiness_multiplier: 0.8,
      effective_feasibility_score: 41.6,
      feasibility_band: "Low",
      matched_barriers: [
        {
          indicator_code: "STL-E1",
          indicator_name: "Green H2 cost parity",
          pillar: "economics",
          region: "European Union",
          rating: "L",
          confidence: "high",
          is_stale: false,
          summary: "Green H2 above $5/kg",
        },
      ],
      notes: [],
    },
  ],
  assumption_gaps: [
    {
      dependency_id: "dep_cp",
      pillar: "regulation",
      region: "European Union",
      metric_key: "carbon_price",
      assumed_value: 120.0,
      assumed_unit: "USD/tCO2",
      verified_value: 68.0,
      verified_unit: "USD/tCO2",
      indicator_code: "PWR-R1",
      gap_value: 52.0,
      assessment: "optimistic_gap",
      explanation: "Plan assumes 120 USD/tCO2, above verified 68.",
    },
  ],
  math_audit_findings: [{ rule_id: "MATH_TAX_CAPEX_04", severity: "WARN", message: "Ratio 27.3x.", ratio: 27.3 }],
  last_applied: {
    project_id: "climate_transition",
    issuer_ref: "isin_DE000BASF111",
    run_id: null,
    include_unreviewed: true,
    applied_at: "2026-12-12T12:00:00+00:00",
    applied_by: "analyst1",
    overall_score: {} as never,
  },
};

const FOUR_PILLAR = {
  project_id: "climate_transition",
  topic_id: "climate_transition",
  regions: ["European Union", "United States"],
  pillars: ["regulation", "technology", "demand", "economics"],
  indicators: [
    { code: "PWR-R1", sector: "power_and_utilities", pillar: "regulation", name: "Carbon price", question: "q", metric_description: "m", unit: "USD/tCO2", regions: ["European Union"], action_types: [], rubric_summary: {} },
    { code: "STL-E1", sector: "steel", pillar: "economics", name: "Green H2 cost parity", question: "q", metric_description: "m", unit: "USD/kg", regions: ["European Union"], action_types: [], rubric_summary: {} },
  ],
  cells: [
    { indicator_code: "PWR-R1", indicator_name: "Carbon price", sector: "power_and_utilities", pillar: "regulation", region: "European Union", rating: "H", confidence: "high", verified_at: "2026-01-01", age_days: 100, is_stale: false, status: "bundled", proposed_rating: null, proposed_rationale: null, proposed_by: null, ratified_by: null, ratified_at: null, audit_count: 0, audit: [] },
    { indicator_code: "STL-E1", indicator_name: "Green H2 cost parity", sector: "steel", pillar: "economics", region: "European Union", rating: "L", confidence: "high", verified_at: "2026-01-01", age_days: 100, is_stale: false, status: "bundled", proposed_rating: null, proposed_rationale: null, proposed_by: null, ratified_by: null, ratified_at: null, audit_count: 0, audit: [] },
  ],
};

const SCORING_CFG = {
  project_id: "climate_transition",
  topic_id: "climate_transition",
  is_custom: false,
  updated_by: null,
  updated_at: null,
  config: {
    weights: { ambition: 25, levers: 25, resources: 20, governance: 15, delivery: 15 },
    thresholds: {},
    feasibility: {},
    critical_flag_penalty: 10,
    warning_flag_penalty: 3,
    max_flag_penalty: 20,
    barrier_overlay_cap: {
      enabled: true,
      severe_cap: 55,
      moderate_cap: 70,
      low_cap: 100,
      severe_l_count_threshold: 3,
      moderate_l_count_threshold: 1,
      severe_low_exposure_pct: 50,
    },
  },
};

function renderAt(path: string) {
  setToken(`t_analyst_${Math.random()}`);
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <AppEntry />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.stubGlobal("scrollTo", vi.fn());
  vi.stubGlobal("matchMedia", vi.fn().mockImplementation((q: string) => ({ matches: false, media: q, addEventListener: vi.fn(), removeEventListener: vi.fn(), addListener: vi.fn(), removeListener: vi.fn() })));
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const u = urlOf(input);
    const method = (input instanceof Request ? input.method : init?.method) ?? "GET";
    if (u.includes("/api/me")) return json({ user_id: "approver1", name: "Approver", role: "approver" });
    if (u.includes("/api/waiting")) return json({ total: 0, by_type: {} });
    if (u.includes("/api/runs")) return json({ runs: [] });
    if (u.endsWith("/companies/isin_DE000BASF111/apply-assessment") && method === "POST") {
      return json({
        ...COMPANY_DETAIL,
        overall_score: { ...COMPANY_DETAIL.overall_score, final_score: 72.0, provisional: false },
      });
    }
    if (u.endsWith("/companies/isin_DE000BASF111/detail")) return json(COMPANY_DETAIL);
    if (u.endsWith("/barriers/four-pillar-matrix")) return json(FOUR_PILLAR);
    if (u.endsWith("/barriers/matrix")) return json({ regions: ["European Union"], criteria: [], cells: {} });
    if (u.endsWith("/scoring-config") && method === "GET") return json(SCORING_CFG);
    if (u.endsWith("/scoring-config") && method === "PUT") return json({ ...SCORING_CFG, is_custom: true });
    if (u.endsWith("/scoring-config/reset") && method === "POST") return json(SCORING_CFG);
    if (u.endsWith("/scoring-config/preview") && method === "POST") {
      return json({
        project_id: "climate_transition",
        config: SCORING_CFG.config,
        companies: [
          {
            issuer_ref: "isin_DE000BASF111",
            company: "BASF SE",
            sector: "Chemicals",
            raw_score: 77.5,
            flag_penalty: 3.0,
            post_penalty_score: 74.5,
            barrier_cap: 70.0,
            final_score: 70.0,
            capped_by_barriers: true,
            letter_rating: "AA",
            stewardiq_grade: "B",
            conclusion_label: "Credible — Execution Constrained",
          },
        ],
      });
    }
    if (u.endsWith("/scorecards")) return json([]);
    if (u.endsWith("/indicators")) return json([]);
    return json([]);
  }));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Transition Pipeline v2 Slice 4 UI", () => {
  it("renders canonical company executive header, ?from= return link in aside, re-apply, and 4-pillar actions drilldown", async () => {
    renderAt("/transition/company/isin_DE000BASF111?from=argus:flw_123");
    expect(await screen.findByTestId("score-final")).toBeTruthy();
    expect(screen.getByTestId("score-final").textContent).toBe("70.0");
    expect(screen.getByTestId("score-cap").textContent).toBe("70.0");
    expect(screen.getByTestId("provisional-pill")).toBeTruthy();
    expect(screen.getByRole("link", { name: "← Return to Argus" }).getAttribute("href")).toBe("#/argus/flw_123");
    expect(screen.getByTestId("pillar-economics").textContent).toContain("Binding");

    // Re-apply updates score
    fireEvent.click(screen.getByRole("button", { name: "Re-apply from latest Argus facts" }));
    await waitFor(() => expect(screen.getByTestId("score-final").textContent).toBe("72.0"));

    // Actions tab shows 4-pillar lever link and assumption gap
    fireEvent.click(screen.getByRole("tab", { name: "Actions × Tech Barriers" }));
    const barrierLink = await screen.findByRole("link", { name: "STL-E1:L" });
    expect(barrierLink.getAttribute("href")).toBe("#/transition/pathways/cell/STL-E1/European%20Union");
    expect(screen.getByText("optimistic_gap")).toBeTruthy();
  });

  it("filters PolicyPathways 4-pillar matrix by Economics pillar", async () => {
    renderAt("/transition/pathways");
    expect(await screen.findByText("Carbon price")).toBeTruthy();
    expect(screen.getByText("Green H2 cost parity")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Economics" }));
    expect(screen.queryByText("Carbon price")).toBeNull();
    expect(screen.getByText("Green H2 cost parity")).toBeTruthy();
  });

  it("hosts Engine & Barrier Cap tab with live preview in ScorecardBuilder", async () => {
    renderAt("/transition/scorecard");
    fireEvent.click(await screen.findByRole("tab", { name: "Engine & Barrier Cap" }));
    expect(await screen.findByText("Barrier Overlay Cap")).toBeTruthy();
    expect(await screen.findByText("BASF SE")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Save scoring config" }));
    expect(await screen.findByText("Scoring configuration saved.")).toBeTruthy();
  });
});
