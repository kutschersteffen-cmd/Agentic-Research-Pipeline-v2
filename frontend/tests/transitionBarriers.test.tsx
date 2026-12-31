// Transition Barriers (spec barriers-plan-pages, as built over by spec new-screens, slice 6): the conditions by sector with their ratings, the filters,
// the condition in the panel, and the sector pathways.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useNavigate } from "react-router-dom";
import { AppEntry } from "../src/App";
import { setToken } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { pickIn } from "./pick";
import { answerWrites, never, pressUnanswered } from "./noAnswer";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const rated = (code: string, region: string, rating: string, over: Record<string, unknown> = {}) => ({ code, region, rating, confidence: "high", evidence: `Evidence ${code} ${region}`, status: "bundled", proposed: null, ...over });
const PROJECT_MATRIX = {
  regions: ["European Union", "United States", "China"],
  criteria: [
    { code: "STL-T1", sector: "Steel", criterion: "Hydrogen cost", category: "Technology", status: "bundled" },
    { code: "CEM-R1", sector: "Cement", criterion: "Carbon price", category: "Regulation", status: "bundled" },
  ],
  cells: { "STL-T1": { "European Union": rated("STL-T1", "European Union", "H"), China: rated("STL-T1", "China", "L") }, "CEM-R1": { "European Union": rated("CEM-R1", "European Union", "L") } },
};
const MATRIX = { refresh_enabled: false, sectors: [], regions: [], distribution: {}, criteria: [], cells: {} };
const criterion = { code: "STL-T1", criterion: "Hydrogen cost", sector: "Steel", category: "Technology", rule_book_version: 3, rationale: "Why text", actions: [], metric: "m", unit: "u", facts: [], rating_rubric: { H: "h", M: "m", L: "l" }, params: [] };
const PATHWAYS = [
  { sector: "Steel", low_carbon_capex_pct: 80, rd_tests: [], redlines: [{ id: "r1", label: "No new blast furnace", fact: "f" }], delivery_kpis: [], scenario_prices: [], status: "bundled", proposed: null },
  { sector: "Power", low_carbon_capex_pct: 95, rd_tests: [], redlines: [], delivery_kpis: [], scenario_prices: [], status: "bundled", proposed: { low_carbon_capex_pct: 97, by: "analyst1" } },
];
let detailStatus: number;
let role: string;
const calls: string[] = [];

beforeEach(() => {
  detailStatus = 200;
  role = "analyst";
  calls.length = 0;
  setToken(`t_${role}_${Math.random()}`);
  vi.stubGlobal("scrollTo", vi.fn());
  vi.stubGlobal("matchMedia", vi.fn().mockImplementation((q: string) => ({ matches: false, media: q, addEventListener: vi.fn(), removeEventListener: vi.fn(), addListener: vi.fn(), removeListener: vi.fn() })));
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const u = input instanceof Request ? input.url : String(input);
    calls.push(u);
    if (u.includes("/api/me")) return json({ user_id: "a1", name: "a", role });
    if (u.endsWith("/barriers/matrix")) return json(PROJECT_MATRIX);
    if (u.endsWith("/history")) return json([{ origin: "bundled", previous_value: null, value: { rating: "H" }, by: null, at: "2024-01-01T00:00", rationale: null, approved_sources: [] }]);
    if (u.endsWith("/pathways")) return json(PATHWAYS);
    if (u.endsWith("/transition-barrier/matrix")) return json(MATRIX);
    if (u.endsWith("/transition-barrier/staleness")) return json({ threshold_days: 548, stale: 1 });
    if (u.endsWith("/refresh/coverage")) return json({ automatable: 15, total_sources: 94, enabled_patterns: ["legal_regulatory_text"], manual: 79 });
    if (u.includes("/transition-barrier/criteria/CEM-R1")) return new Promise<Response>(() => {});
    if (u.includes("/transition-barrier/criteria/")) return detailStatus === 200 ? json({ criterion, scores: [], sources: [] }) : json({ detail: "boom" }, detailStatus);
    return json({});
  }));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

let go: (to: string) => void; // a link to `#/...` changes the hash of a real browser, not a MemoryRouter's address
function Go() {
  go = useNavigate();
  return null;
}
const open = async (path = "/transitionBarrier") => {
  render(<QueryClientProvider client={createQueryClient()}><MemoryRouter initialEntries={[path]}><Go /><AppEntry /></MemoryRouter></QueryClientProvider>);
  await screen.findByRole("link", { name: "Hydrogen cost" });
};
const tile = (label: string) => screen.getByText(label).previousElementSibling?.textContent;

describe("Transition Barriers", () => {
  it("shows the totals, one bar per region and every condition under its sector (AC-2, AC-3)", async () => {
    await open("/transitionBarrier?fw=fw_f2");
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Transition Barriers");
    expect([tile("high"), tile("moderate"), tile("low")]).toEqual(["1", "0", "2"]);
    expect((await screen.findByText("older than 548 days")).previousElementSibling?.textContent).toBe("1");
    expect(screen.getByRole("img", { name: "European Union: 1 high, 0 moderate, 1 low" }).textContent).toBe("11");
    expect(screen.getByText("Steel", { selector: "th" })).toBeTruthy();
    expect(within(screen.getByText("Carbon price").closest("tr")!).getAllByText("—").length).toBe(2);
    expect(screen.getByText("2 of 2")).toBeTruthy();
    expect(screen.getByText("Source refresh", { selector: "b" })).toBeTruthy();
    expect(calls.some((u) => u.includes("/api/design-studio/frameworks"))).toBe(false);
  });

  it("says how many proposals are open above the matrix", async () => {
    PROJECT_MATRIX.cells["CEM-R1"]["European Union"] = rated("CEM-R1", "European Union", "L", { proposed: { rating: "M", origin: "analyst_assessment", by: "analyst1", rationale: "r" } });
    try {
      await open();
      expect(screen.getByText("2 of 2 · 1 open proposal")).toBeTruthy();
      cleanup();
      PROJECT_MATRIX.cells["STL-T1"]["European Union"] = rated("STL-T1", "European Union", "H", { proposed: { rating: "M", origin: "analyst_assessment", by: "analyst1", rationale: "r" } });
      await open();
      expect(screen.getByText("2 of 2 · 2 open proposals")).toBeTruthy();
    } finally {
      PROJECT_MATRIX.cells["CEM-R1"]["European Union"] = rated("CEM-R1", "European Union", "L");
      PROJECT_MATRIX.cells["STL-T1"]["European Union"] = rated("STL-T1", "European Union", "H");
    }
  });

  it("filters the conditions by pillar and by sector and leaves the totals alone (AC-4)", async () => {
    await open();
    fireEvent.click(screen.getByRole("button", { name: "Regulation" }));
    expect(screen.queryByText("Hydrogen cost")).toBeNull();
    expect(screen.getByText("Carbon price")).toBeTruthy();
    expect(screen.getByText("1 of 2")).toBeTruthy();
    expect(tile("low")).toBe("2");
    fireEvent.click(screen.getByRole("button", { name: "All" }));
    await pickIn(screen.getByRole("combobox", { name: "Sector" }), "Steel");
    expect(screen.queryByText("Carbon price")).toBeNull();
    expect(screen.getByText("Hydrogen cost")).toBeTruthy();
  });

  it("opens a condition in the panel with each region's rating, and its criterion on the second tab (AC-5)", async () => {
    await open();
    expect(screen.getByRole("link", { name: "Hydrogen cost" }).getAttribute("href")).toBe("#/transitionBarrier?condition=STL-T1");
    act(() => go("/transitionBarrier?condition=STL-T1"));
    const panel = await screen.findByRole("complementary", { name: "Context" });
    expect(await within(panel).findByText("Evidence STL-T1 China")).toBeTruthy();
    expect(within(panel).getAllByRole("link", { name: "Propose new rating" }).map((a) => a.getAttribute("href"))).toEqual([
      "#/transitionBarrier/propose/STL-T1/European%20Union", "#/transitionBarrier/propose/STL-T1/China",
    ]);
    expect(within(panel).getAllByRole("link", { name: "Propose new rating" }).every((a) => a.classList.contains("secondary"))).toBe(true); // only Approve is the main button
    expect(within(panel).getAllByRole("link", { name: "How this rating is derived" })[1].getAttribute("href")).toBe("#/transitionBarrier/cell/STL-T1/China");
    fireEvent.click(within(panel).getByRole("tab", { name: "Condition" }));
    expect(await within(panel).findByText("Why text")).toBeTruthy();
  });

  it("shows a condition's ratings at once, while its criterion is still loading", async () => {
    await open("/transitionBarrier?condition=STL-T1");
    act(() => go("/transitionBarrier?condition=CEM-R1")); // its criterion never arrives
    expect(await screen.findByText("Evidence CEM-R1 European Union")).toBeTruthy();
  });

  it("says why a criterion could not be opened", async () => {
    detailStatus = 404;
    await open("/transitionBarrier?condition=STL-T1");
    fireEvent.click(await screen.findByRole("tab", { name: "Condition" }));
    expect((await screen.findByRole("alert")).textContent).toContain("boom");
  });

  it("lists the sector pathways as a bar and a share, and offers Approve only to an approver (AC-31, AC-32)", async () => {
    await open();
    cleanup();
    render(<QueryClientProvider client={createQueryClient()}><MemoryRouter initialEntries={["/transitionBarrier?tab=pathways"]}><AppEntry /></MemoryRouter></QueryClientProvider>);
    await screen.findByText("Steel");
    expect(screen.getByRole("img", { name: "Steel: 80.0%" })).toBeTruthy();
    expect(screen.getByText("Proposed 97.0%")).toBeTruthy();
    expect(screen.getAllByRole("link", { name: "Propose change" })[0].getAttribute("href")).toBe("#/transitionBarrier/pathways/Steel");
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
  });
});

it("says after 30 s that approving a rating got no answer (spec recheck-findings, AC-13)", async () => {
  role = "approver";
  const cell = PROJECT_MATRIX.cells["STL-T1"]["European Union"] as Record<string, unknown>;
  cell.proposed = { rating: "M", origin: "analyst_assessment", by: "analyst1", rationale: "Cheaper power" };
  try {
    await open("/transitionBarrier?condition=STL-T1");
    await screen.findByRole("button", { name: "Approve" });
    answerWrites(/ratify$/, never);
    await pressUnanswered(() => screen.getByRole("button", { name: "Approve" }));
  } finally {
    delete cell.proposed;
  }
});
