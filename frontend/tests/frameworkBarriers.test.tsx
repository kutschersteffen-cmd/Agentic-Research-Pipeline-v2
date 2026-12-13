// Barriers per framework (spec design-studio-part2, slice 10): criteria by pillar with a dot and a word per region, adding
// and ratifying a criterion, and the cell page reading the framework's project from `?fw=`.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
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
const cell = (rating: string | null, status = "ratified", proposed_rating: string | null = null) => ({ rating, status, proposed_rating });
const regions = ["European Union", "United States", "China"];

const F2 = [crit("FTW-R1", "regulation"), crit("FTW-T1", "technology"), crit("FTW-D1", "demand"), crit("FTW-E1", "economics")];
const F2_CELLS = Object.fromEntries(F2.map((c) => [c.code, { "European Union": cell("H"), "United States": cell("L"), China: cell(null) }]));
let rows: BarrierCriterion[];
let cells: Record<string, Record<string, ReturnType<typeof cell>>>;
let role = "analyst";
const calls: { method: string; url: string; body: unknown }[] = [];

const FRAMEWORKS = [
  { framework_id: "fw_climate_transition", name: "Climate transition", live_version: 1, project_id: "climate_transition", sectors: ["Steel"] },
  { framework_id: "fw_f2", name: "F2 test", live_version: 1, project_id: "prj_f2", sectors: ["Steel", "Cement"] },
];

function renderAt(path: string) {
  setToken(`t_${role}_${Math.random()}`);
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter initialEntries={[path]}><AppEntry /></MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  role = "analyst";
  rows = [...F2];
  cells = F2_CELLS;
  calls.length = 0;
  vi.stubGlobal("scrollTo", vi.fn());
  vi.stubGlobal("matchMedia", vi.fn().mockImplementation((q: string) => ({ matches: false, media: q, addEventListener: vi.fn(), removeEventListener: vi.fn(), addListener: vi.fn(), removeListener: vi.fn() })));
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const u = urlOf(input).replace(/^https?:\/\/[^/]+/, "");
    const method = (input instanceof Request ? input.method : init?.method) ?? "GET";
    const text = input instanceof Request ? await input.clone().text() : init?.body ? String(init.body) : "";
    calls.push({ method, url: u, body: text ? JSON.parse(text) : null });
    if (u.includes("/api/me")) return json({ user_id: `${role}1`, name: role, role });
    if (u.endsWith("/api/design-studio/frameworks")) return json({ frameworks: FRAMEWORKS });
    if (u.endsWith("/barriers/criteria") && method === "POST") {
      const made = crit("WAT-E1", "economics", { status: "proposed", proposed: { by: "analyst1" } });
      rows = [...rows, made];
      return json(made, 201);
    }
    if (u.endsWith("/ratify")) return json({});
    if (u.includes("/api/design-studio/frameworks/") && u.endsWith("/barriers")) return json({ framework_id: "x", project_id: "prj_f2", regions, criteria: rows, cells });
    if (u.endsWith("/barriers/matrix")) return json({ project_id: "prj_f2", regions, criteria: [], cells: {} });
    if (u.endsWith("/api/transition-barrier/matrix")) return json({ refresh_enabled: false });
    if (u.endsWith("/refresh/coverage")) return json({ automatable: 1, total_sources: 2, enabled_patterns: [], manual: 1 });
    return json({});
  }));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Barriers", () => {
  it("lists a framework's criteria by pillar with a dot and a word per region (AC-260)", async () => {
    renderAt("/transitionBarrier?fw=fw_f2");
    expect((await screen.findByRole("heading", { level: 1 })).textContent).toBe("Barriers");
    const groups = await screen.findAllByRole("region");
    expect(groups.map((g) => within(g).getByRole("heading").textContent)).toEqual(["Regulation", "Technology", "Demand", "Economics"]);
    expect(groups.map((g) => within(g).getAllByRole("row").length)).toEqual([2, 2, 2, 2]);
    expect(screen.getByRole("link", { name: "FTW-R1, European Union: Supports" }).getAttribute("href")).toBe("#/transition/pathways/cell/FTW-R1/European%20Union?fw=fw_f2");
    expect(screen.getByRole("link", { name: "FTW-R1, United States: Blocks" })).toBeTruthy();
    expect(screen.getAllByRole("link", { name: /FTW-R1, China: Not rated/ })).toHaveLength(1);
  });

  it("opens on Climate transition without ?fw= (AC-261)", async () => {
    rows = [crit("STL-D1", "demand", { status: "bundled" })];
    renderAt("/transitionBarrier");
    const group = (await screen.findByRole("region", { name: "Demand" }));
    expect(within(group).getByRole("button", { name: "STL-D1" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Climate transition" }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByRole("heading", { name: "Source refresh" })).toBeTruthy();
  });

  it("adds a criterion in the framework's sectors and shows it as To ratify (AC-262)", async () => {
    renderAt("/transitionBarrier?fw=fw_f2");
    fireEvent.click(await screen.findByRole("button", { name: "Add criterion" }));
    expect(within(screen.getByLabelText("Sector")).getAllByRole("option").map((o) => o.textContent)).toEqual(["Steel", "Cement"]);
    fireEvent.change(screen.getByLabelText("Pillar"), { target: { value: "economics" } });
    fireEvent.change(screen.getByLabelText("Criterion"), { target: { value: "Payback" } });
    fireEvent.click(screen.getByRole("button", { name: "Save criterion" }));
    await screen.findByText("WAT-E1 text");
    expect(calls.find((c) => c.method === "POST" && c.url.endsWith("/frameworks/fw_f2/barriers/criteria"))?.body).toEqual({ pillar: "economics", sector: "Steel", criterion: "Payback" });
    expect(within(screen.getByText("WAT-E1 text").closest("tr")!).getByText("To ratify")).toBeTruthy();
  });

  it("offers Ratify to an approver for a criterion somebody else proposed (AC-263)", async () => {
    role = "approver";
    rows = [crit("WAT-E1", "economics", { status: "proposed", proposed: { by: "analyst1" } }), crit("WAT-R1", "regulation", { status: "proposed", proposed: { by: "approver1" } })];
    cells = {};
    renderAt("/transitionBarrier?fw=fw_f2");
    const button = await screen.findByRole("button", { name: "Ratify" });
    expect(screen.getAllByRole("button", { name: "Ratify" })).toHaveLength(1);
    fireEvent.click(button);
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url.endsWith("/api/transition-projects/prj_f2/barriers/criteria/WAT-E1/ratify"))).toBe(true));
  });

  it("gives a viewer no Add criterion", async () => {
    role = "viewer";
    renderAt("/transitionBarrier?fw=fw_f2");
    await screen.findByRole("region", { name: "Regulation" });
    expect(screen.queryByRole("button", { name: "Add criterion" })).toBeNull();
  });

  it("reads the cell page's matrix from the framework's project", async () => {
    renderAt("/transition/pathways/cell/FTW-R1/European%20Union?fw=fw_f2");
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/api/transition-projects/prj_f2/barriers/matrix"))).toBe(true));
    expect(calls.some((c) => c.url.includes("/climate_transition/"))).toBe(false);
  });
});

describe("groupByPillar", () => {
  it("lists the four pillars always and a group for criteria without one only when there are any", () => {
    expect(groupByPillar([crit("A", "demand")]).map((g) => [g.label, g.rows.length])).toEqual([["Regulation", 0], ["Technology", 0], ["Demand", 1], ["Economics", 0]]);
    expect(groupByPillar([crit("A", null)]).at(-1)).toMatchObject({ label: "No pillar", key: null });
  });
});
