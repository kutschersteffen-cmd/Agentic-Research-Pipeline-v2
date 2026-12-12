// Transition Intel 4-stage flow, Slice 1 (spec transition-intel-4stage-flow: AC-1..AC-8, AC-19..AC-23, AC-26).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import { AppEntry } from "../src/App";
import { createQueryClient } from "../src/lib/queryClient";
import {
  DEFAULT_FEASIBILITY_CONFIG, companyFeasibility, computeFeasibilityScore,
} from "../src/lib/transitionFeasibility";
import type { Matrix } from "../src/lib/transitionWorkbench";

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const urlOf = (i: RequestInfo | URL) => (typeof i === "string" ? i : i instanceof URL ? i.toString() : i.url);

const ALPHA = {
  issuer_ref: "iss_alpha", company: "Alpha Bank", sector: "Financial Services", region: "European Union" as const,
  walk_talk: { walk_pct: 80, talk_pct: 82 },
  capex: { actual_pct: 90, benchmark_pct: 85, gap_pp: 5, benchmark_status: "ratified" },
  redlines: { breached: 0, flags: 0, barrier_rating: "H" },
  abatement_on_l_or_m_tech_pct: 0,
  coverage: { pct: 95, presets: { transition_plan_indicators: { pct: 100, missing: [] } } },
};
const BETA = {
  issuer_ref: "iss_beta", company: "Beta Steel AG", sector: "Steel", region: "European Union" as const,
  walk_talk: { walk_pct: 75, talk_pct: 80 },
  capex: { actual_pct: 45, benchmark_pct: 80, gap_pp: -35, benchmark_status: "bundled" },
  redlines: { breached: 0, flags: 1, barrier_rating: "L" },
  abatement_on_l_or_m_tech_pct: 65,
  coverage: { pct: 80, presets: { transition_plan_indicators: { pct: 100, missing: [] } } },
};
const VOLT = {
  issuer_ref: "iss_volt", company: "Volt Power AG", sector: "Power & Utilities", region: "European Union" as const,
  walk_talk: { walk_pct: 40, talk_pct: 60 },
  capex: { actual_pct: 55, benchmark_pct: 95, gap_pp: -40, benchmark_status: "bundled" },
  redlines: { breached: 1, flags: 2, barrier_rating: "M" },
  abatement_on_l_or_m_tech_pct: 60,
  coverage: { pct: 70, presets: { transition_plan_indicators: { pct: 100, missing: [] } } },
};

let fetchedUrls: string[] = [];
let projectsFail = false;

function LocationProbe() {
  const loc = useLocation();
  return <output data-testid="loc">{`${loc.pathname}${loc.search}`}</output>;
}

function renderAt(path: string) {
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <LocationProbe />
        <AppEntry />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  fetchedUrls = [];
  projectsFail = false;
  vi.stubGlobal("scrollTo", vi.fn());
  vi.stubGlobal("matchMedia", vi.fn().mockImplementation((q: string) => ({
    matches: false, media: q, addEventListener: vi.fn(), removeEventListener: vi.fn(), addListener: vi.fn(), removeListener: vi.fn(),
  })));
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL) => {
    const u = urlOf(input);
    fetchedUrls.push(u);
    if (u.includes("/api/me")) return json({ user_id: "analyst1", name: "analyst1", role: "analyst" });
    if (u.includes("/api/waiting")) return json({ total: 0, by_type: {} });
    if (u.includes("/api/runs")) return json({ runs: [] });
    if (u.endsWith("/api/transition-projects")) {
      if (projectsFail) return json({ detail: "unavailable" }, 500);
      return json([
        { project_id: "climate_transition", name: "Climate Transition (ACT / IEA)", theme: "climate_transition" },
        { project_id: "prj_nature", name: "Nature & Biodiversity", theme: "nature_tnfd" },
      ]);
    }
    if (u.endsWith("/analysis")) {
      return json({
        tiles: { in_scope: 3, avg_walk_pct: 65, avg_talk_pct: 74, redline_breaches: 1, avg_coverage_pct: 82 },
        sectors: ["Financial Services", "Steel", "Power & Utilities"],
        companies: [ALPHA, BETA, VOLT],
      });
    }
    if (u.endsWith("/barriers/matrix")) {
      return json({ regions: ["European Union", "United States", "China"], criteria: [], cells: {} });
    }
    if (u.includes("/companies/") && u.endsWith("/detail")) {
      const ref = u.includes("iss_beta") ? BETA : VOLT;
      return json({
        ...ref,
        walk_talk_indicators: [],
        capex_detail: { ry_pct: 55, ry1_pct: 60, benchmark: { low_carbon_capex_pct: 95, status: "bundled", proposed: null }, rd_tests: [], delivery_kpis: [] },
        redline_checks: [],
        internal_carbon_price: null,
        scenario_prices: [],
        barrier_exposure: [],
        levers: [],
        companies: [{ issuer_ref: ref.issuer_ref, company: ref.company }],
      });
    }
    if (u.includes("/evidence-audit")) {
      return json({
        issuer_ref: "iss_volt",
        company: "Volt Power AG",
        sector: "Power & Utilities",
        region: "European Union",
        abatement_on_l_or_m_tech_pct: 60,
        levers: [{
          name: "Hydrogen DRI", status: "Pilot", region: "European Union", promised_abatement_share: 60,
          capex_allocated: 100, capex_needed: 100, matched_criterion: "STL-T1", tech_rating: "M",
          barriers: { tech: { criterion_code: "STL-T1", rating: "M" }, regulatory: null, demand: null },
          verdict: "tech_barrier_dependent",
        }],
        indicators: [{
          id: "tp_capex", identifier: "I-1", category: "strategy", classification: "walk",
          value: "55%", review_status: "pending_review", rule_check: "pass",
          evidence: {
            quote: "Capex 55%", page: 14, doc_id: "doc_14", title: "Annual Report 2025",
            doc_type: "annual_report", company_id: "cmp_volt", filename: "ar.pdf", source_url: null,
          },
        }],
      });
    }
    return json([]);
  }));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Transition Intel 4-stage feasibility math (AC-8, AC-19)", () => {
  it("computes 39.8 and binding pillar economics for H/M/M/L (AC-8)", () => {
    const res = computeFeasibilityScore({ regulation: "H", technology: "M", demand: "M", economics: "L" }, DEFAULT_FEASIBILITY_CONFIG);
    expect(res.score).toBe(39.8);
    expect(res.bindingPillar).toBe("economics");
  });

  it("averages multiple cells per pillar and falls back on empty matrix (AC-19)", () => {
    const matrix: Matrix = {
      regions: ["European Union", "United States", "China"],
      criteria: [
        { code: "PWR-T1", sector: "Power & Utilities", category: "Technology", criterion: "Solar LCOE", status: "bundled" },
        { code: "PWR-T2", sector: "Power & Utilities", category: "Technology", criterion: "Grid queue", status: "bundled" },
      ],
      cells: {
        "PWR-T1": { "European Union": { code: "PWR-T1", region: "European Union", rating: "H", status: "bundled", proposed: null } },
        "PWR-T2": { "European Union": { code: "PWR-T2", region: "European Union", rating: "L", status: "bundled", proposed: null } },
      },
    };
    const multi = companyFeasibility({ sector: "Power & Utilities", region: "European Union", abatement_on_l_or_m_tech_pct: 35 }, matrix);
    expect(multi.score).toBe(57.5);
    expect(multi.bindingPillar).toBe("technology");

    const fallback = companyFeasibility({ sector: "Power & Utilities", region: "European Union", abatement_on_l_or_m_tech_pct: 35 }, { regions: [], criteria: [], cells: {} });
    expect(fallback.score).toBe(65);
    expect(fallback.bindingPillar).toBeNull();
  });
});

describe("Transition Intel 4-stage strip & Topic Pack switcher (AC-1..AC-3, AC-20, AC-21)", () => {
  it("renders the 4 workflow stage links with stage 1 active (AC-1)", async () => {
    renderAt("/transition/plans");
    const nav = await screen.findByRole("navigation", { name: "Transition workflow stages" });
    const links = within(nav).getAllByRole("link");
    expect(links.map((a) => a.textContent)).toEqual([
      "1. Portfolio & Verdicts",
      "2. Barriers & Pathways",
      "3. Scoring Studio",
      "4. Topic Pack & Argus",
    ]);
    expect(links[0].getAttribute("aria-current")).toBe("step");
    expect(links.slice(1).every((a) => a.getAttribute("aria-current") == null)).toBe(true);
  });

  it("switches Topic Pack, updates ?project=, and re-queries analysis (AC-2)", async () => {
    renderAt("/transition/plans");
    const group = await screen.findByRole("group", { name: "Topic pack" });
    const natureBtn = await within(group).findByRole("button", { name: "Nature & Biodiversity" });
    fireEvent.click(natureBtn);
    await waitFor(() => expect(screen.getByTestId("loc").textContent).toContain("project=prj_nature"));
    await waitFor(() => expect(fetchedUrls.some((u) => u.includes("/api/transition-projects/prj_nature/analysis"))).toBe(true));
  });

  it("restores Topic Pack from URL and propagates ?project= to stage and portfolio links (AC-3, AC-21)", async () => {
    renderAt("/transition/plans?project=prj_nature");
    const group = await screen.findByRole("group", { name: "Topic pack" });
    const natureBtn = await within(group).findByRole("button", { name: "Nature & Biodiversity" });
    await waitFor(() => expect(natureBtn.getAttribute("aria-pressed")).toBe("true"));
    await waitFor(() => expect(fetchedUrls.some((u) => u.includes("/api/transition-projects/prj_nature/analysis"))).toBe(true));
    const views = screen.getByRole("group", { name: "Portfolio views" });
    expect(within(views).getByRole("link", { name: "Assessments & Rankings" }).getAttribute("href")).toBe("#/transition/assessments?project=prj_nature");
    const stages = screen.getByRole("navigation", { name: "Transition workflow stages" });
    expect(within(stages).getByRole("link", { name: "3. Scoring Studio" }).getAttribute("href")).toBe("#/transition/scorecard?project=prj_nature");
  });

  it("falls back to Climate Transition when GET /api/transition-projects returns 500 (AC-20)", async () => {
    projectsFail = true;
    renderAt("/transition/plans");
    const group = await screen.findByRole("group", { name: "Topic pack" });
    await waitFor(() => {
      const btns = within(group).getAllByRole("button");
      expect(btns).toHaveLength(1);
      expect(btns[0].getAttribute("data-project-id")).toBe("climate_transition");
      expect(btns[0].textContent).toBe("Climate Transition (ACT / IEA)");
      expect(btns[0].getAttribute("aria-pressed")).toBe("true");
    });
  });
});

describe("Linked 2D Credibility × Feasibility quadrant plot & Unified Company Dossier (AC-4..AC-7, AC-22, AC-23, AC-26)", () => {
  it("filters plot and table in sync on Structural headwinds and links SVG markers to dossier (AC-4, AC-5)", async () => {
    renderAt("/transition/plans");
    const svg = await screen.findByRole("img", { name: "Credibility versus feasibility quadrant map" });
    const voltMarker = svg.querySelector('a.ti-q-marker[aria-label="Volt Power AG"]');
    expect(voltMarker?.getAttribute("href")).toBe("#/transition/company/iss_volt");

    const qGroup = screen.getByRole("group", { name: "Quadrant filter" });
    const headwindsBtn = within(qGroup).getByRole("button", { name: "Structural headwinds" });
    fireEvent.click(headwindsBtn);
    await waitFor(() => expect(headwindsBtn.getAttribute("aria-pressed")).toBe("true"));
    expect(screen.getByTestId("loc").textContent).toContain("quadrant=structural_headwinds");
    const markers = svg.querySelectorAll("a.ti-q-marker");
    expect(markers).toHaveLength(1);
    expect(markers[0].getAttribute("aria-label")).toBe("Beta Steel AG");
    expect(markers[0].getAttribute("href")).toBe("#/transition/company/iss_beta");
    const table = screen.getByRole("table");
    expect(within(table).getByRole("link", { name: "Beta Steel AG" })).toBeTruthy();
    expect(within(table).queryByRole("link", { name: "Alpha Bank" })).toBeNull();
  });

  it("shows Feasibility & Headroom summary, loads inline Evidence & Audit tab, and opens DocViewer citation (AC-6, AC-7, AC-22, AC-23, AC-26)", async () => {
    renderAt("/transition/company/iss_volt");
    const strip = await screen.findByRole("region", { name: "Feasibility and headroom summary" });
    expect(strip.textContent).toContain("40%");
    expect(strip.textContent).toContain("60%");
    expect(strip.textContent).toContain("40.0");

    const evTab = screen.getByRole("tab", { name: "Evidence & Audit" });
    fireEvent.click(evTab);
    await waitFor(() => expect(screen.getByTestId("loc").textContent).toBe("/transition/company/iss_volt?tab=evidence"));
    expect(evTab.getAttribute("aria-selected")).toBe("true");
    await screen.findByText("Tech-barrier dependent");
    expect(screen.getByText("✎ Review Queue")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "p. 14" }));
    await waitFor(() => expect(screen.getByText(/Annual Report 2025/)).toBeTruthy());
    expect(screen.getByTestId("loc").textContent).toBe("/transition/company/iss_volt?tab=evidence");

    // Reload journey check (AC-7, AC-26)
    cleanup();
    renderAt("/transition/company/iss_volt?tab=evidence");
    expect((await screen.findByRole("tab", { name: "Evidence & Audit" })).getAttribute("aria-selected")).toBe("true");
    await screen.findByText("Tech-barrier dependent");
  });
});
