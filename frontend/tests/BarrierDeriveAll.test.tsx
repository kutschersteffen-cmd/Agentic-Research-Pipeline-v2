// "Derive all regions" on a bundled criterion's detail card is a job (spec job-engine-completion slice 3): working state, then the finished line, or the failure.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AppEntry } from "../src/App";
import { setToken } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const urlOf = (i: RequestInfo | URL) => (typeof i === "string" ? i : i instanceof URL ? i.toString() : i.url);

const MATRIX = {
  refresh_enabled: true, sectors: ["Steel"], regions: ["European Union"], distribution: { overall: { H: 1, M: 0, L: 0 }, "European Union": { H: 1, M: 0, L: 0 } },
  criteria: [{ code: "STL-D1", sector: "Steel", criterion: "Demand", category: "Demand & Economics" }], cells: { "STL-D1": { "European Union": { rating: "H", confidence: "high", stale: false, last_verified: "2026-12-01" } } },
};
const DETAIL = {
  criterion: { code: "STL-D1", criterion: "Demand", sector: "Steel", category: "Demand", rule_book_version: 1, rationale: "r", actions: [], metric: "m", unit: "u",
    facts: [], rating_rubric: { H: "h", M: "m", L: "l" }, params: [] },
  scores: [{ code: "STL-D1", region: "European Union", rating: "H", confidence: "high", evidence: "e", last_verified: "2026-12-01" }],
  sources: [],
};
// spec new-screens, slice 6: the page reads the project's matrix; the condition opens in the panel, its second tab holds the criterion with this button.
const PROJECT_MATRIX = {
  regions: ["European Union", "United States", "China"],
  criteria: [{ code: "STL-D1", sector: "Steel", criterion: "Demand", category: "Demand & Economics", status: "bundled" }],
  cells: { "STL-D1": { "European Union": { code: "STL-D1", region: "European Union", rating: "H", status: "bundled", proposed: null } } },
};
let runStatus: Record<string, unknown>;

function renderAt(path: string) {
  setToken(`t_analyst_${Math.random()}`);
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter initialEntries={[path]}><AppEntry /></MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  runStatus = { status: "running" };
  vi.stubGlobal("scrollTo", vi.fn());
  Element.prototype.scrollIntoView = vi.fn();
  vi.stubGlobal("matchMedia", vi.fn().mockImplementation((q: string) => ({ matches: false, media: q, addEventListener: vi.fn(), removeEventListener: vi.fn(), addListener: vi.fn(), removeListener: vi.fn() })));
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const u = urlOf(input).replace(/^https?:\/\/[^/]+/, "");
    const method = (input instanceof Request ? input.method : init?.method) ?? "GET";
    if (u.includes("/api/me")) return json({ user_id: "a1", name: "analyst", role: "analyst" });
    if (u.includes("/api/transition-barrier/criteria/")) return json(DETAIL);
    if (u.endsWith("/api/transition-barrier/derive") && method === "POST") return json({ run_id: "R9" });
    if (u.endsWith("/api/runs/R9")) return json(runStatus);
    if (u.endsWith("/barriers/matrix")) return json(PROJECT_MATRIX);
    if (u.endsWith("/history")) return json([]);
    if (u.endsWith("/api/transition-barrier/matrix")) return json(MATRIX);
    if (u.endsWith("/api/transition-barrier/staleness")) return json({ threshold_days: 548, stale: 0 });
    if (u.endsWith("/refresh/coverage")) return json({ automatable: 1, total_sources: 2, enabled_patterns: [], manual: 1 });
    return json({});
  }));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Derive all regions", () => {
  it("shows a working state, then the finished line once the run is over", async () => {
    renderAt("/transitionBarrier?condition=STL-D1");
    fireEvent.click(await screen.findByRole("tab", { name: "Condition" }));
    fireEvent.click(await screen.findByRole("button", { name: "Derive all regions" }));
    expect((await screen.findByText(/Deriving the regions/)).textContent).toContain("R9");
    expect((screen.getByRole("button", { name: "Derive all regions" }) as HTMLButtonElement).disabled).toBe(true);
    runStatus = { status: "completed" };
    await waitFor(() => expect(screen.getByText(/finished\./)).toBeTruthy(), { timeout: 5000 });
    expect(screen.queryByText(/Deriving the regions/)).toBeNull();
  });

  it("says why when the run failed", async () => {
    runStatus = { status: "failed", error: "interrupted" };
    renderAt("/transitionBarrier?condition=STL-D1");
    fireEvent.click(await screen.findByRole("tab", { name: "Condition" }));
    fireEvent.click(await screen.findByRole("button", { name: "Derive all regions" }));
    expect((await screen.findByText("Derivation failed: interrupted")).getAttribute("role")).toBe("alert");
  });
});
