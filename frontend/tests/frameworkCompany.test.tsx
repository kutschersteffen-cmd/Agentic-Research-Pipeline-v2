// Company screen per framework (spec design-studio-part2, slice 9): the Overview and Actions and barriers tabs against a
// stand-in for /api/design-studio/frameworks/<id>/companies/<ref>.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AppEntry } from "../src/App";
import { setToken } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import type { CompanyDetail } from "../src/lib/frameworkAssess";
import type { FrameworkSummary } from "../src/lib/frameworks";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const urlOf = (i: RequestInfo | URL) => (typeof i === "string" ? i : i instanceof URL ? i.toString() : i.url);
const summary = (framework_id: string, name: string, live_version: number | null) => ({ framework_id, name, live_version }) as FrameworkSummary;
const FRAMEWORKS = [summary("fw_f2", "F2 test", 1), summary("fw_climate_transition", "Climate transition", 1)];

const pillar = (rating: "supports" | "partly" | "blocks" | null, criterion_code: string | null) => ({ rating, criterion_code });
const alpha: CompanyDetail = {
  issuer_ref: "f2a", company: "F2 Alpha", sector: "Steel", region: "European Union", credibility: 70, credibility_tier: "Intermediate", feasibility: 39.9,
  feasibility_tier: "Low", blocked_share_pct: 100, final_score: 55, capped: true, grade: "B", stewardiq_grade: "B", provisional: true,
  conclusion: "High risk, weak plan meets hard barriers",
  pillars: { regulation: "blocks", technology: "partly", demand: "partly", economics: "blocks", any_pillar: "blocks" },
  components: [{ id: "c1", name: "Targets", weight: 0.6, score: 80 }, { id: "c2", name: "Governance", weight: 0.4, score: null }],
  rules: [
    { index: 0, text: "Cap at 55 when any pillar blocks", fired: true, score_before: 70, score_after: 55 },
    { index: 1, text: "Floor at 20", fired: false, score_before: 55, score_after: 55 },
  ],
  actions: [{
    name: "Hydrogen DRI", region: "European Union", status: "planned", promised_abatement_share: 60, funded: false, environment: 0.3, readiness: 1, feasibility: 39.9,
    pillars: { regulation: pillar("blocks", "STL-R1"), technology: pillar("partly", "STL-T1"), demand: pillar("partly", null), economics: pillar("blocks", "STL-E1") },
  }],
} as CompanyDetail;

let detail: CompanyDetail;

function renderAt(path: string) {
  setToken(`t_analyst_${Math.random()}`);
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter initialEntries={[path]}><AppEntry /></MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  detail = alpha;
  vi.stubGlobal("scrollTo", vi.fn());
  vi.stubGlobal("matchMedia", vi.fn().mockImplementation((q: string) => ({ matches: false, media: q, addEventListener: vi.fn(), removeEventListener: vi.fn(), addListener: vi.fn(), removeListener: vi.fn() })));
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL) => {
    const u = urlOf(input).replace(/^https?:\/\/[^/]+/, "");
    if (u.includes("/api/me")) return json({ user_id: "a1", name: "a", role: "analyst" });
    if (u.endsWith("/api/design-studio/frameworks")) return json({ frameworks: FRAMEWORKS });
    if (u.endsWith("/frameworks/fw_f2/companies/f2a")) return json(detail);
    if (u.endsWith("/frameworks/fw_f2/companies")) return json({ framework_id: "fw_f2", version: 1, companies: [{ ...alpha }, { ...alpha, issuer_ref: "f2b", company: "F2 Beta" }] });
    return json({});
  }));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Company screen, Overview", () => {
  it("opens on Overview and shows credibility, the fired rule, the final score, the grade and the components (AC-250, AC-251)", async () => {
    renderAt("/transition/company/f2a?fw=fw_f2");
    const score = await screen.findByRole("list", { name: "Score" });
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("F2 Alpha");
    expect(within(score).getAllByRole("listitem").map((l) => l.textContent)).toEqual(["Credibility 70.0", "Cap at 55 when any pillar blocks: 70.0 → 55.0", "Final 55.0"]);
    expect(screen.getByText(/Grade B · High risk, weak plan meets hard barriers/)).toBeTruthy();
    expect(screen.getByText("Provisional")).toBeTruthy();
    expect(screen.getByText("No score")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Scorecard Builder" })).toBeNull();
    expect(screen.getByText(/Component points come from the framework's metrics\./)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open Scoring" }).getAttribute("href")).toMatch(/^#\/transition\/scorecard/);
    expect(screen.getAllByRole("tab").map((t) => t.textContent)).toEqual(["Overview", "Actions and barriers"]);
    expect(screen.getByRole("tab", { name: "Overview" }).getAttribute("aria-selected")).toBe("true");
  });

  it("says so when no component has points (AC-251)", async () => {
    detail = { ...alpha, components: [{ id: "c1", name: "Targets", weight: 1, score: null }] };
    renderAt("/transition/company/f2a?fw=fw_f2");
    expect(await screen.findByText("No component has points yet; credibility uses walk and talk.")).toBeTruthy();
  });
});

describe("Company screen, Actions and barriers", () => {
  it("lists the action with pillar dot, word and criterion link, and the feasibility line (AC-252)", async () => {
    renderAt("/transition/company/f2a?fw=fw_f2&tab=actions");
    const row = (await screen.findByText("Hydrogen DRI")).closest("tr")!;
    expect(within(row).getAllByRole("link").map((a) => [a.textContent, a.getAttribute("href")])).toEqual([
      ["STL-R1", "#/transition/pathways/cell/STL-R1/European%20Union?fw=fw_f2"],
      ["STL-T1", "#/transition/pathways/cell/STL-T1/European%20Union?fw=fw_f2"],
      ["STL-E1", "#/transition/pathways/cell/STL-E1/European%20Union?fw=fw_f2"],
    ]);
    expect(row.textContent).toContain("Blocks");
    expect(row.textContent).toContain("Partly");
    expect(row.textContent).toContain("1.0");
    expect(screen.getByText("Feasibility 39.9 (Low), 100.0 % of promised abatement faces a blocking barrier.")).toBeTruthy();
  });

  it("says when there are no plan actions (AC-252)", async () => {
    detail = { ...alpha, actions: [] };
    renderAt("/transition/company/f2a?fw=fw_f2&tab=actions");
    expect(await screen.findByText("No plan actions recorded.")).toBeTruthy();
  });

  it("falls back to Overview for a tab key the framework has no page for, and switches by tab click (AC-253)", async () => {
    renderAt("/transition/company/f2a?fw=fw_f2&tab=walk-talk");
    await screen.findByRole("list", { name: "Score" });
    fireEvent.click(screen.getByRole("tab", { name: "Actions and barriers" }));
    expect(await screen.findByText("Hydrogen DRI")).toBeTruthy();
  });
});
