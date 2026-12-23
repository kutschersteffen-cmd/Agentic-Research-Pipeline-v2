// Framework barriers (spec design-studio-part2, slice 10): the cell page reads the framework's project from `?fw=`, and the pillar groups.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AppEntry } from "../src/App";
import { setToken } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { groupByPillar, type BarrierCriterion } from "../src/lib/frameworkBarriers";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const urlOf = (i: RequestInfo | URL) => (typeof i === "string" ? i : i instanceof URL ? i.toString() : i.url);

const crit = (code: string, pillar: string | null, over: Partial<BarrierCriterion> = {}): BarrierCriterion =>
  ({ code, sector: "Steel", criterion: `${code} text`, pillar, status: "ratified", proposed: null, ...over });
const regions = ["European Union", "United States", "China"];

const calls: string[] = [];

const FRAMEWORKS = [
  { framework_id: "fw_climate_transition", name: "Climate transition", live_version: 1, project_id: "climate_transition", sectors: ["Steel"] },
  { framework_id: "fw_f2", name: "F2 test", live_version: 1, project_id: "prj_f2", sectors: ["Steel", "Cement"] },
];

function renderAt(path: string) {
  setToken(`t_analyst_${Math.random()}`);
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter initialEntries={[path]}><AppEntry /></MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  calls.length = 0;
  vi.stubGlobal("scrollTo", vi.fn());
  vi.stubGlobal("matchMedia", vi.fn().mockImplementation((q: string) => ({ matches: false, media: q, addEventListener: vi.fn(), removeEventListener: vi.fn(), addListener: vi.fn(), removeListener: vi.fn() })));
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL) => {
    const u = urlOf(input).replace(/^https?:\/\/[^/]+/, "");
    calls.push(u);
    if (u.includes("/api/me")) return json({ user_id: "analyst1", name: "analyst", role: "analyst" });
    if (u.endsWith("/api/design-studio/frameworks")) return json({ frameworks: FRAMEWORKS });
    if (u.endsWith("/barriers/matrix")) return json({ project_id: "prj_f2", regions, criteria: [], cells: {} });
    return json({});
  }));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Cell page", () => {
  it("reads the cell page's matrix from the framework's project", async () => {
    renderAt("/transition/pathways/cell/FTW-R1/European%20Union?fw=fw_f2");
    await waitFor(() => expect(calls.some((c) => c.endsWith("/api/transition-projects/prj_f2/barriers/matrix"))).toBe(true));
    expect(calls.some((c) => c.includes("/climate_transition/"))).toBe(false);
  });
});

describe("groupByPillar", () => {
  it("lists the four pillars always and a group for criteria without one only when there are any", () => {
    expect(groupByPillar([crit("A", "demand")]).map((g) => [g.label, g.rows.length])).toEqual([["Regulation", 0], ["Technology", 0], ["Demand", 1], ["Economics", 0]]);
    expect(groupByPillar([crit("A", null)]).at(-1)).toMatchObject({ label: "No pillar", key: null });
  });
});
