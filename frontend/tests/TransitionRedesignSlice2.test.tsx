// Transition Intel 4-stage flow, Slice 2 (spec transition-intel-4stage-flow: AC-11..AC-17, AC-24, AC-25, AC-27).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import { AppEntry } from "../src/App";
import { createQueryClient } from "../src/lib/queryClient";

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const urlOf = (i: RequestInfo | URL) => (typeof i === "string" ? i : i instanceof URL ? i.toString() : i.url);

let fetchCount = 0;
let includeProposed = true;

let exactSimFixture = false;

const BASE_CRITERIA = [
  { code: "REG-1", sector: "Steel", category: "Regulation", criterion: "Carbon border tariff", status: "bundled" },
  { code: "TECH-1", sector: "Steel", category: "Technology", criterion: "Green H2 electrolyser scale", status: "bundled" },
  { code: "DEM-1", sector: "Steel", category: "Demand & Economics", criterion: "Green steel offtake", status: "bundled" },
  { code: "STL-E1", sector: "Steel", category: "Economics", criterion: "Delivered H2 cost parity", status: "bundled" },
];

function buildMatrix() {
  const criteria = exactSimFixture
    ? BASE_CRITERIA.map((c) => (c.code === "DEM-1" ? { ...c, category: "Demand" } : c))
    : BASE_CRITERIA;
  return {
    regions: ["European Union", "United States", "China"],
    criteria,
    cells: {
      "REG-1": { "European Union": { code: "REG-1", region: "European Union", rating: "H", status: "bundled", proposed: null } },
      "TECH-1": {
        "European Union": {
          code: "TECH-1",
          region: "European Union",
          rating: "M",
          status: includeProposed ? "proposed" : "bundled",
          proposed: includeProposed ? { rating: "H", by: "analyst1", origin: "analyst_assessment", at: "2026-12-12T10:00" } : null,
        },
      },
      "DEM-1": { "European Union": { code: "DEM-1", region: "European Union", rating: "M", status: "bundled", proposed: null } },
      "STL-E1": { "European Union": { code: "STL-E1", region: "European Union", rating: "L", status: "bundled", proposed: null } },
    },
  };
}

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
  fetchCount = 0;
  includeProposed = true;
  vi.stubGlobal("scrollTo", vi.fn());
  vi.stubGlobal("matchMedia", vi.fn().mockImplementation((q: string) => ({
    matches: false, media: q, addEventListener: vi.fn(), removeEventListener: vi.fn(), addListener: vi.fn(), removeListener: vi.fn(),
  })));
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL) => {
    fetchCount += 1;
    const u = urlOf(input);
    if (u.includes("/api/me")) return json({ user_id: "analyst1", name: "analyst1", role: "analyst" });
    if (u.includes("/api/waiting")) return json({ total: 0, by_type: {} });
    if (u.includes("/api/runs")) return json({ runs: [] });
    if (u.endsWith("/api/transition-projects")) {
      return json([{ project_id: "climate_transition", name: "Climate Transition (ACT / IEA)", theme: "climate_transition" }]);
    }
    if (u.endsWith("/barriers/matrix")) return json(buildMatrix());
    if (u.endsWith("/analysis")) {
      return json({
        tiles: { in_scope: 1, avg_walk_pct: 75, avg_talk_pct: 80, redline_breaches: 0, avg_coverage_pct: 90 },
        sectors: ["Steel"],
        companies: [{
          issuer_ref: "iss_steel", company: "RheinSteel AG", sector: "Steel", region: "European Union",
          walk_talk: { walk_pct: 75, talk_pct: 80 },
          capex: { actual_pct: 45, benchmark_pct: 80, gap_pp: -35, benchmark_status: "bundled" },
          redlines: { breached: 0, flags: 0, barrier_rating: "M" },
          abatement_on_l_or_m_tech_pct: 60,
          coverage: { pct: 90, presets: {} },
        }],
      });
    }
    if (u.endsWith("/scorecards")) return json([]);
    if (u.endsWith("/indicators")) {
      return json([{
        id: "tp_nz", identifier: "I-1", category: "target", classification: "walk",
        data_type: "boolean", question: "Net-zero target?", guideline: "", rules: [], status: "bundled", has_bundled: true, proposed: null,
      }]);
    }
    if (u.endsWith("/schemas/compose")) {
      return json({ schema_id: "sch_ti_climate_transition", name: "Climate pack", description: "", version: 1, release_flag: false, fields: [] });
    }
    return json([]);
  }));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Stage 2 — 4-pillar barrier filter & pending-ratification queue (AC-11..AC-13, AC-24, AC-27)", () => {
  it("filters by Technology and Economics pillars with live counts (AC-11, AC-24)", async () => {
    renderAt("/transition/pathways");
    const group = await screen.findByRole("group", { name: "Barrier pillar filter" });
    const techBtn = within(group).getByRole("button", { name: "Technology (1)" });
    fireEvent.click(techBtn);
    await waitFor(() => expect(techBtn.getAttribute("aria-pressed")).toBe("true"));
    expect(screen.getByTestId("loc").textContent).toContain("pillar=technology");
    const techRows = document.querySelectorAll("table.ti-feas tbody tr:not(.ti-group)");
    expect(techRows).toHaveLength(1);
    expect(techRows[0].textContent).toContain("TECH-1");

    const econBtn = within(group).getByRole("button", { name: "Economics (2)" });
    fireEvent.click(econBtn);
    await waitFor(() => expect(econBtn.getAttribute("aria-pressed")).toBe("true"));
    expect(screen.getByTestId("loc").textContent).toContain("pillar=economics");
    const econRows = document.querySelectorAll("table.ti-feas tbody tr:not(.ti-group)");
    expect(econRows).toHaveLength(2);
    const joined = [...econRows].map((r) => r.textContent).join(" ");
    expect(joined).toContain("DEM-1");
    expect(joined).toContain("STL-E1");
  });

  it("filters to Only awaiting ratification and shows empty state when none pending (AC-12, AC-13, AC-27)", async () => {
    renderAt("/transition/pathways");
    const chk = await screen.findByLabelText("Only awaiting ratification");
    fireEvent.click(chk);
    await waitFor(() => expect(screen.getByTestId("loc").textContent).toContain("pending=1"));
    const rows = document.querySelectorAll("table.ti-feas tbody tr:not(.ti-group)");
    expect(rows).toHaveLength(1);
    expect(rows[0].textContent).toContain("TECH-1");

    // Reload journey preserves ?pillar=technology&pending=1 (AC-27)
    cleanup();
    renderAt("/transition/pathways?pillar=technology&pending=1");
    await screen.findByText("TECH-1");
    expect((screen.getByLabelText("Only awaiting ratification") as HTMLInputElement).checked).toBe(true);
    expect(document.querySelectorAll("table.ti-feas tbody tr:not(.ti-group)")).toHaveLength(1);

    // Empty state when 0 pending (AC-13)
    cleanup();
    includeProposed = false;
    renderAt("/transition/pathways");
    fireEvent.click(await screen.findByLabelText("Only awaiting ratification"));
    await screen.findByText("No barrier criteria match the active filters.");
  });
});

describe("Stage 3 — Live 4-pillar feasibility simulator & Scorecard default preservation (AC-14, AC-15, AC-17, AC-25, AC-27)", () => {
  it("preserves Credibility scorecard by default and switches to 4-pillar feasibility with exact AC-15/AC-25 math and zero-HTTP reset", async () => {
    exactSimFixture = true;
    renderAt("/transition/scorecard");
    const credTab = await screen.findByRole("tab", { name: "Credibility scorecard" });
    expect(credTab.getAttribute("aria-selected")).toBe("true");
    await screen.findByRole("button", { name: "Save draft" });
    expect(screen.getByRole("textbox", { name: "Name" })).toBeTruthy();
    expect(screen.getByRole("region", { name: "Group G1" })).toBeTruthy();
    expect(screen.queryByRole("slider", { name: "Binding-constraint penalty" })).toBeNull();

    const feasTab = screen.getByRole("tab", { name: "4-pillar feasibility" });
    fireEvent.click(feasTab);
    await waitFor(() => expect(screen.getByTestId("loc").textContent).toContain("view=feasibility"));
    expect(feasTab.getAttribute("aria-selected")).toBe("true");

    const penaltySlider = await screen.findByRole("slider", { name: "Binding-constraint penalty" });
    expect(screen.getByRole("slider", { name: "Regulation weight" })).toBeTruthy();
    expect(screen.getByRole("slider", { name: "Technology weight" })).toBeTruthy();
    expect(screen.getByRole("slider", { name: "Demand weight" })).toBeTruthy();
    expect(screen.getByRole("slider", { name: "Economics weight" })).toBeTruthy();
    expect(screen.getByRole("spinbutton", { name: "H score" })).toBeTruthy();
    expect(screen.getByRole("spinbutton", { name: "M score" })).toBeTruthy();
    expect(screen.getByRole("spinbutton", { name: "L score" })).toBeTruthy();

    // Exact AC-15 fixture: { regulation: H, technology: M, demand: M, economics: L } => Baseline 39.8, at 80% => 23.3, Delta -16.5
    const row = await screen.findByTestId("sim-row-iss_steel");
    const beforeCells = within(row).getAllByRole("cell").map((c) => c.textContent);
    expect(beforeCells[1]).toBe("39.8");
    expect(beforeCells[2]).toBe("39.8");
    expect(beforeCells[3]).toBe("0.0");

    fireEvent.change(penaltySlider, { target: { value: "80" } });
    const afterCells = within(row).getAllByRole("cell").map((c) => c.textContent);
    expect(afterCells[1]).toBe("39.8");
    expect(afterCells[2]).toBe("23.3");
    expect(afterCells[3]).toBe("-16.5");

    // Exact AC-25: Reset defaults restores 40 / 39.8 / 0.0 with 0 HTTP requests
    const beforeResetFetches = fetchCount;
    fireEvent.click(screen.getByRole("button", { name: "Reset defaults" }));
    expect((penaltySlider as HTMLInputElement).value).toBe("40");
    const resetCells = within(row).getAllByRole("cell").map((c) => c.textContent);
    expect(resetCells[2]).toBe("39.8");
    expect(resetCells[3]).toBe("0.0");
    expect(fetchCount).toBe(beforeResetFetches);

    // Reload preserves ?view=feasibility (AC-27)
    cleanup();
    renderAt("/transition/scorecard?view=feasibility");
    expect((await screen.findByRole("tab", { name: "4-pillar feasibility" })).getAttribute("aria-selected")).toBe("true");
    expect(screen.getByRole("slider", { name: "Binding-constraint penalty" })).toBeTruthy();
    exactSimFixture = false;
  });
});

describe("Stage 4 — Topic Pack & Argus mode switch (AC-16)", () => {
  it("links Plan Indicators and Extraction Schemas with accurate aria-selected state (AC-16)", async () => {
    renderAt("/transition/indicators");
    const tablist = await screen.findByRole("tablist", { name: "Topic pack sections" });
    expect(within(tablist).getByRole("tab", { name: "Plan Indicators" }).getAttribute("aria-selected")).toBe("true");
    expect(within(tablist).getByRole("tab", { name: "Extraction Schemas" }).getAttribute("href")).toBe("#/transition/schemas");

    cleanup();
    renderAt("/transition/schemas");
    const tablist2 = await screen.findByRole("tablist", { name: "Topic pack sections" });
    expect(within(tablist2).getByRole("tab", { name: "Extraction Schemas" }).getAttribute("aria-selected")).toBe("true");
    expect(within(tablist2).getByRole("tab", { name: "Plan Indicators" }).getAttribute("href")).toBe("#/transition/indicators");
  });
});
