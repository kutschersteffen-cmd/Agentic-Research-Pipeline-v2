// Transition Intel workbench, slice 4 (spec transition-intel-workbench): the workspace's screens, process step 3,
// Plan Analysis dimension links and the ✎ Proposed state on Policies & Pathways (AC-64 to AC-68).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AppEntry } from "../src/App";
import { createQueryClient } from "../src/lib/queryClient";
import { WORKSPACES, stepHref } from "../src/lib/processes";
import { citationsOf, companyTab, statusLabel } from "../src/lib/transitionWorkbench";

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
const url = (i: RequestInfo | URL) => (typeof i === "string" ? i : i instanceof URL ? i.toString() : i.url);

const ROW = {
  issuer_ref: "iss_volt", company: "Volt Power AG", sector: "Power & Utilities", region: "European Union",
  walk_talk: { walk_pct: 40, talk_pct: 60 },
  capex: { actual_pct: 55, benchmark_pct: 95, gap_pp: -40, benchmark_status: "bundled" },
  redlines: { breached: 1, rules: 1, checked: 1, entered: false, flags: 2, barrier_rating: "M" },
  abatement_on_l_or_m_tech_pct: 60, lever_count: 3,
  coverage: { pct: 70, presets: { transition_plan_indicators: { pct: 100, missing: [] }, sch_transition_capex: { pct: 20, missing: ["tc_capex_total"] } } },
};
let cell = { code: "PWR-T1", region: "European Union", rating: "H", status: "bundled", proposed: null as null | Record<string, unknown> };

function renderAt(path: string) {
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
  cell = { code: "PWR-T1", region: "European Union", rating: "H", status: "bundled", proposed: null };
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const u = url(input);
    const method = (input instanceof Request ? input.method : init?.method) ?? "GET";
    if (u.includes("/api/me")) return json({ user_id: "analyst1", name: "analyst1", role: "analyst" });
    if (u.includes("/api/waiting")) return json({ total: 0, by_type: {} });
    if (u.includes("/api/runs")) return json({ runs: [] });
    if (u.endsWith("/detail")) {
      return json({ ...ROW, walk_talk_indicators: [], capex_detail: { ry_pct: 55, ry1_pct: 60, benchmark: { low_carbon_capex_pct: 95, status: "bundled", proposed: null }, rd_tests: [], delivery_kpis: [] },
        redline_checks: [], internal_carbon_price: null, scenario_prices: [], barrier_exposure: [], levers: [], companies: [{ issuer_ref: "iss_volt", company: "Volt Power AG" }] });
    }
    if (u.endsWith("/analysis")) return json({ tiles: { in_scope: 1, avg_walk_pct: 40, avg_talk_pct: 60, redline_breaches: 1, avg_coverage_pct: 70 }, sectors: ["Power & Utilities"], companies: [ROW] });
    if (u.includes("/barriers/cells/PWR-T1/") && method === "PUT") {
      cell = { ...cell, status: "proposed", proposed: { rating: "L", origin: "analyst_assessment", by: "analyst1", at: "2026-11-29T07:00" } };
      return json(cell);
    }
    if (u.endsWith("/history")) return json([{ origin: "bundled", previous_value: null, value: { rating: "H" }, by: null, at: "", rationale: null, approved_sources: [] }]);
    if (u.endsWith("/barriers/matrix")) {
      return json({ regions: ["European Union", "United States", "China"], criteria: [{ code: "PWR-T1", sector: "Power & Utilities", category: "Technology", criterion: "LCOE", status: "bundled" }], cells: { "PWR-T1": { "European Union": cell } } });
    }
    return json([]);
  }));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Transition Intel workspace", () => {
  it("the Left Panel lists the consolidated Design Studio workbenches", async () => {
    renderAt("/transition/plans");
    const pane = await screen.findByRole("complementary", { name: "Design Studio" });
    const links = within(pane).getAllByRole("link").map((a) => a.textContent);
    expect(links).toEqual(["Design Studio", "Reference Library", "Reference Tables", "Schema Workbench", "Transition Barriers", "Plan Assessments", "Benchmarks"]);
    expect(within(pane).getByRole("link", { name: "Design Studio" }).getAttribute("href")).toBe("#/transition/workbench");
    expect(within(pane).getByRole("link", { name: "Plan Assessments" }).getAttribute("aria-current")).toBe("page");
  });

  it("routes step 3 of Climate transition review to Plan Analysis (AC-66)", () => {
    const climate = WORKSPACES.find((w) => w.id === "transitionIntel")!.processes.find((p) => p.id === "climate")!;
    expect(stepHref(climate.steps[2])).toBe("#/transition/plans");
  });

  it("opens the company page on the Capex tab from the capex cell (AC-67)", async () => {
    renderAt("/transition/plans");
    const capex = await screen.findByRole("link", { name: /^Volt Power AG: capex and pathway, [+-]?\d.* pp to the pathway: .+ of capex, the (ratified )?pathway asks for .+/ });
    expect(capex.getAttribute("href")).toBe("#/transition/company/iss_volt?tab=money");
    expect(screen.getByRole("link", { name: /questions answered, 70\.?0?%: / })).toBeTruthy();
    cleanup();
    renderAt("/transition/company/iss_volt?tab=capex"); // the old id opens the tab that took its place
    expect((await screen.findByRole("tab", { name: "Money" })).getAttribute("aria-selected")).toBe("true");
  });

  it("saving a rating shows ✎ Proposed and keeps the live H (AC-68)", async () => {
    renderAt("/transition/pathways/cell/PWR-T1/European%20Union");
    await screen.findByText("Analyst assessment");
    fireEvent.click(screen.getByRole("radio", { name: /L/ }));
    fireEvent.click(screen.getByRole("button", { name: "Save as proposal" }));
    await waitFor(() => expect(screen.getAllByText("✎ Proposed L").length).toBeGreaterThan(0));
    expect(screen.getByTestId("live-rating").textContent).toContain("H");
  });
});

describe("workbench helpers", () => {
  it("reads tab keys, D20 labels and page citations", () => {
    expect(companyTab("money")).toBe("money");
    expect([companyTab("capex"), companyTab("walk-talk"), companyTab("coverage")]).toEqual(["money", "overview", "questions"]);
    expect(companyTab("nope")).toBe("overview");
    expect([statusLabel("bundled"), statusLabel("proposed"), statusLabel("ratified"), statusLabel("ratified", false)]).toEqual(["Bundled", "✎ Proposed", "Ratified", "Custom"]);
    expect(citationsOf(["S1", { doc_id: "doc_1", page: 4, quote: "x", title: "IEA" }, { doc_id: "doc_2" }])).toEqual([{ doc_id: "doc_1", page: 4, quote: "x", title: "IEA" }]);
    // One quote grounding several fields is listed once.
    const twice = [{ doc_id: "d", page: 2, quote: "q", field: "rating", title: "T" }, { doc_id: "d", page: 2, quote: "q", field: "evidence", title: "T" }];
    expect(citationsOf(twice)).toHaveLength(1);
    // Slice 2's approved_sources entries: one per kept field; URL sources carry doc_id and page null.
    const slice2 = [
      { source_id: "doc_9", doc_id: "doc_9", page: 3, quote: "LCOE of EUR 45/MWh", field: "rating", title: "IEA WEI 2023.pdf", url: null },
      { source_id: "src_eurlex", doc_id: null, page: null, quote: "Directive 2023/2413", field: "evidence", title: "EUR-Lex", url: "https://eur-lex.europa.eu/x" },
    ];
    expect(citationsOf(slice2)).toEqual([{ doc_id: "doc_9", page: 3, quote: "LCOE of EUR 45/MWh", title: "IEA WEI 2023.pdf" }]);
  });
});

describe("Plan Assessments: the search in the address (nine-medium-ux-findings, slice 2, AC-16)", () => {
  it("fills the field from q and lists only the companies that match", async () => {
    renderAt("/transition/plans?q=nope");
    const field = await screen.findByRole("searchbox", { name: "Search companies" });
    expect((field as HTMLInputElement).value).toBe("nope");
    expect(screen.queryByText("Volt Power AG")).toBeNull();
    fireEvent.change(field, { target: { value: "volt" } });
    expect(await screen.findByText("Volt Power AG")).toBeTruthy();
    await new Promise((resolve) => setTimeout(resolve, 600)); // the address is written; the app takes it in without touching the field
    expect((screen.getByRole("searchbox", { name: "Search companies" }) as HTMLInputElement).value).toBe("volt");
    expect(screen.getByText("Volt Power AG")).toBeTruthy();
  });
});
