// Plan assessment (spec design-studio-part2, slice 8): the framework switch, the chart, the tabs, the table and the run
// buttons against an in-memory stand-in for /api/design-studio/frameworks/<id>/companies and /assessments.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AppEntry } from "../src/App";
import { setToken } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { companyScreenHref, liveFrameworks, type CompanyRow } from "../src/lib/frameworkAssess";
import type { FrameworkSummary } from "../src/lib/frameworks";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const urlOf = (i: RequestInfo | URL) => (typeof i === "string" ? i : i instanceof URL ? i.toString() : i.url);

const summary = (framework_id: string, name: string, live_version: number | null) => ({ framework_id, name, live_version }) as FrameworkSummary;
const FRAMEWORKS = [summary("fw_f2", "F2 test", 1), summary("fw_climate_transition", "Climate transition", 1), summary("fw_draft", "Only a draft", null)];

const alpha: CompanyRow = {
  issuer_ref: "f2a", company: "F2 Alpha", sector: "Steel", region: "European Union", credibility: 70, credibility_tier: "Intermediate", feasibility: 39.9,
  feasibility_tier: "Low", blocked_share_pct: 100, pillars: { regulation: "blocks", technology: "partly", demand: "partly", economics: "blocks", any_pillar: "blocks" },
  final_score: 55, capped: true, grade: "B", stewardiq_grade: "B", conclusion: "High risk, weak plan meets hard barriers", provisional: true,
};
const beta: CompanyRow = {
  ...alpha, issuer_ref: "f2b", company: "F2 Beta", credibility: 90, credibility_tier: "Advanced", feasibility: null, feasibility_tier: null, blocked_share_pct: null,
  pillars: { regulation: "supports", technology: "partly", demand: "supports", economics: "blocks", any_pillar: "blocks" }, conclusion: "Not placed",
};

let role = "analyst";
let climate: CompanyRow[] = [];
let handoff: { sent: Record<string, string>; skipped: unknown[] };
const calls: string[] = [];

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
  climate = [];
  handoff = { sent: { f2a: "B", f2b: "B" }, skipped: [] };
  calls.length = 0;
  vi.stubGlobal("scrollTo", vi.fn());
  vi.stubGlobal("matchMedia", vi.fn().mockImplementation((q: string) => ({ matches: false, media: q, addEventListener: vi.fn(), removeEventListener: vi.fn(), addListener: vi.fn(), removeListener: vi.fn() })));
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const u = urlOf(input).replace(/^https?:\/\/[^/]+/, "");
    const method = (input instanceof Request ? input.method : init?.method) ?? "GET";
    calls.push(`${method} ${u}`);
    if (u.includes("/api/me")) return json({ user_id: `${role}1`, name: role, role });
    if (u.endsWith("/api/design-studio/frameworks")) return json({ frameworks: FRAMEWORKS });
    if (u.endsWith("/companies")) return json({ framework_id: u.includes("fw_f2") ? "fw_f2" : "fw_climate_transition", version: 1, companies: u.includes("fw_f2") ? [alpha, beta] : climate });
    if (u.endsWith("/assessments") && method === "POST") return json({ assessment_id: "fwa_0123456789ab", framework_id: "fw_f2", version: 1, created_by: "analyst1", created_at: "t", companies: [alpha, beta] }, 201);
    if (u.endsWith("/handoff")) return json({ handoff_id: "h1", ...handoff }, 201);
    return json({});
  }));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Plan assessment", () => {
  it("shows the chosen framework, the chart point, the tabs and the row (AC-240 to AC-243)", async () => {
    renderAt("/transition/plans?fw=fw_f2");
    expect((await screen.findByRole("heading", { level: 1 })).textContent).toBe("Plan assessment");
    const group = screen.getByRole("group", { name: "Framework" });
    await within(group).findByRole("button", { name: "F2 test" });
    expect(within(group).getAllByRole("button").map((b) => b.textContent)).toEqual(["Climate transition", "F2 test"]);
    expect(within(group).getByRole("button", { name: "F2 test" }).getAttribute("aria-pressed")).toBe("true");
    await screen.findByLabelText("F2 Alpha: credibility 70.0, feasibility 39.9");
    expect(screen.queryByLabelText(/^F2 Beta:/)).toBeNull();
    expect(screen.getByText("1 not placed")).toBeTruthy();
    expect(screen.getAllByRole("tab").map((t) => t.textContent)).toEqual(["All 2", "Credible and feasible 0", "Blocked 1", "Weak plan 0", "Not placed 1"]);
    const rowOf = (name: string) => screen.getByRole("link", { name }).closest("tr")!;
    const alphaRow = rowOf("F2 Alpha");
    expect(within(alphaRow).getAllByRole("img").map((d) => d.getAttribute("aria-label"))).toEqual(["Regulation: Blocks", "Technology: Partly", "Demand: Partly", "Economics: Blocks"]);
    expect(alphaRow.textContent).toContain("70.0");
    expect(alphaRow.textContent).toContain("39.9");
    expect(alphaRow.textContent).toContain("55.0capped");
    expect(alphaRow.textContent).toContain("Provisional");
    expect(screen.getByRole("link", { name: "F2 Alpha" }).getAttribute("href")).toBe("#/transition/company/f2a?fw=fw_f2");
    fireEvent.click(screen.getByRole("tab", { name: "Blocked 1" }));
    expect(screen.queryByRole("link", { name: "F2 Beta" })).toBeNull();
    fireEvent.click(screen.getByRole("tab", { name: "Not placed 1" }));
    expect(screen.getByRole("link", { name: "F2 Beta" })).toBeTruthy();
  });

  it("runs an assessment and sends the grades (AC-244, AC-244b)", async () => {
    renderAt("/transition/plans?fw=fw_f2");
    fireEvent.click(await screen.findByRole("button", { name: "Run assessment" }));
    expect((await screen.findByText(/^Assessment fwa_[0-9a-f]{12} saved\.$/)).textContent).toBe("Assessment fwa_0123456789ab saved.");
    expect(screen.getByRole("link", { name: "Export CSV" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Send grades to StewardIQ" }));
    expect(await screen.findByText("2 grades sent to StewardIQ, 0 skipped.")).toBeTruthy();
    handoff = { sent: {}, skipped: [{ issuer_ref: "f2a", reason: "No grade." }] };
    fireEvent.click(screen.getByRole("button", { name: "Send grades to StewardIQ" }));
    expect(await screen.findByText("0 grades sent to StewardIQ, 1 skipped.")).toBeTruthy();
  });

  it("does not carry a saved assessment over to another framework whose companies are cached (review of #589)", async () => {
    climate = [{ ...alpha, issuer_ref: "c1", company: "Climate One" }];
    renderAt("/transition/plans");
    await screen.findByRole("link", { name: "Climate One" });
    fireEvent.click(screen.getByRole("button", { name: "F2 test" }));
    fireEvent.click(await screen.findByRole("button", { name: "Run assessment" }));
    await screen.findByText("Assessment fwa_0123456789ab saved.");
    fireEvent.click(screen.getByRole("button", { name: "Climate transition" }));
    await screen.findByRole("link", { name: "Climate One" });
    expect(screen.queryByText(/^Assessment fwa_/)).toBeNull();
    expect(screen.queryByRole("link", { name: "Export CSV" })).toBeNull();
  });

  it("labels the chart axes and shows the focused point's label (review of #589)", async () => {
    renderAt("/transition/plans?fw=fw_f2");
    const point = await screen.findByLabelText("F2 Alpha: credibility 70.0, feasibility 39.9");
    const svg = point.closest("svg")!;
    expect([...svg.querySelectorAll(".pa-tick")].map((t) => t.textContent)).toEqual(["0", "45", "75", "100", "0", "45", "70", "100"]);
    expect(svg.querySelector(".pa-label")).toBeNull();
    fireEvent.focus(point);
    expect(svg.querySelector(".pa-label")?.textContent).toBe("F2 Alpha");
  });

  it("opens on Climate transition and offers no run button to a viewer (AC-245)", async () => {
    role = "viewer";
    renderAt("/transition/plans");
    await screen.findByText("No company has plan inputs in this framework yet.");
    expect(screen.getByRole("button", { name: "Climate transition" }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.queryByRole("button", { name: "Run assessment" })).toBeNull();
    expect(calls.some((c) => c.includes("/frameworks/fw_climate_transition/companies"))).toBe(true);
  });

  it("switching framework changes the address and reloads the companies", async () => {
    renderAt("/transition/plans");
    fireEvent.click(await screen.findByRole("button", { name: "F2 test" }));
    await screen.findByLabelText("F2 Alpha: credibility 70.0, feasibility 39.9");
    await waitFor(() => expect(calls.some((c) => c.includes("/frameworks/fw_f2/companies"))).toBe(true));
  });
});

describe("framework choice helpers", () => {
  it("lists live frameworks with Climate transition first, then by name", () => {
    expect(liveFrameworks([...FRAMEWORKS]).map((f) => f.framework_id)).toEqual(["fw_climate_transition", "fw_f2"]);
  });
  it("keeps Climate transition out of the company address", () => {
    expect(companyScreenHref("a b", "fw_climate_transition")).toBe("#/transition/company/a%20b");
    expect(companyScreenHref("x", "fw_f2", "actions")).toBe("#/transition/company/x?tab=actions&fw=fw_f2");
  });
});
