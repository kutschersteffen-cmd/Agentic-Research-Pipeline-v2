// Transition Barriers (spec barriers-plan-pages): the overview, the matrix with its pillar filter, and the criterion under it.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AppEntry } from "../src/App";
import { setToken } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const rated = (rating: string, stale = false) => ({ rating, confidence: "high", stale, last_verified: "2024-01-01" });
const MATRIX = {
  refresh_enabled: false, sectors: ["Steel", "Cement"], regions: ["European Union", "China"],
  distribution: { overall: { H: 1, M: 0, L: 2 }, "European Union": { H: 1, M: 0, L: 1 }, China: { H: 0, M: 0, L: 1 } },
  criteria: [
    { code: "STL-T1", sector: "Steel", criterion: "Hydrogen cost", category: "Technology" },
    { code: "CEM-R1", sector: "Cement", criterion: "Carbon price", category: "Regulation" },
  ],
  cells: { "STL-T1": { "European Union": rated("H"), China: rated("L", true) }, "CEM-R1": { "European Union": rated("L") } },
};
const criterion = { code: "STL-T1", criterion: "Hydrogen cost", sector: "Steel", category: "Technology", rule_book_version: 3, rationale: "Why text", actions: [], metric: "m", unit: "u", facts: [], rating_rubric: { H: "h", M: "m", L: "l" }, params: [] };
let detailStatus: number;
const calls: string[] = [];

beforeEach(() => {
  detailStatus = 200;
  calls.length = 0;
  setToken(`t_analyst_${Math.random()}`);
  vi.stubGlobal("scrollTo", vi.fn());
  Element.prototype.scrollIntoView = vi.fn();
  vi.stubGlobal("matchMedia", vi.fn().mockImplementation((q: string) => ({ matches: false, media: q, addEventListener: vi.fn(), removeEventListener: vi.fn(), addListener: vi.fn(), removeListener: vi.fn() })));
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const u = input instanceof Request ? input.url : String(input);
    calls.push(u);
    if (u.includes("/api/me")) return json({ user_id: "a1", name: "a", role: "analyst" });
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

const open = async (path = "/transitionBarrier") => {
  render(<QueryClientProvider client={createQueryClient()}><MemoryRouter initialEntries={[path]}><AppEntry /></MemoryRouter></QueryClientProvider>);
  await screen.findByRole("button", { name: "Hydrogen cost" });
};
const tile = (label: string) => screen.getByText(label).previousElementSibling?.textContent;

describe("Transition Barriers", () => {
  it("shows the totals, one bar per region and every criterion, without a framework (AC-2, AC-3)", async () => {
    await open("/transitionBarrier?fw=fw_f2");
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Transition Barriers");
    expect([tile("High feasibility"), tile("Moderate"), tile("Low feasibility")]).toEqual(["1", "0", "2"]);
    expect((await screen.findByText("Stale (over 548 days)")).previousElementSibling?.textContent).toBe("1");
    expect(screen.getByRole("img", { name: "European Union: 1 high, 0 moderate, 1 low" }).textContent).toBe("High 1Low 1");
    expect(screen.getByRole("link", { name: /^STL-T1, China: Low feasibility, .*stale: last verified 2024-01-01/ }).getAttribute("href")).toBe("#/transitionBarrier/cell/STL-T1/China");
    expect(within(screen.getByText("Carbon price").closest("tr")!).getByText("—")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Source refresh" })).toBeTruthy();
    expect(screen.queryByRole("group", { name: "Framework" })).toBeNull();
    expect(calls.some((u) => u.includes("/api/design-studio/frameworks"))).toBe(false);
  });

  it("filters the matrix by pillar and leaves the totals alone (AC-4)", async () => {
    await open();
    fireEvent.change(screen.getByLabelText("Pillar"), { target: { value: "Regulation" } });
    expect(screen.queryByText("Hydrogen cost")).toBeNull();
    expect(screen.getByText("Carbon price")).toBeTruthy();
    expect(tile("Low feasibility")).toBe("2");
  });

  it("opens a criterion under the matrix and closes it (AC-5)", async () => {
    await open();
    fireEvent.click(screen.getByRole("button", { name: "Hydrogen cost" }));
    expect(await screen.findByText("Why text")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(screen.queryByText("Why text")).toBeNull();
  });

  it("keeps the open criterion until the next one has loaded, but does not bring back a closed one", async () => {
    await open();
    fireEvent.click(screen.getByRole("button", { name: "Hydrogen cost" }));
    await screen.findByText("Why text");
    fireEvent.click(screen.getByRole("button", { name: "Carbon price" }));
    expect(screen.getByText("Why text")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    fireEvent.click(screen.getByRole("button", { name: "Carbon price" }));
    expect(screen.queryByText("Why text")).toBeNull();
  });

  it("says why a criterion could not be opened", async () => {
    detailStatus = 404;
    await open();
    fireEvent.click(screen.getByRole("button", { name: "Hydrogen cost" }));
    expect((await screen.findByRole("alert")).textContent).toContain("boom");
  });
});
