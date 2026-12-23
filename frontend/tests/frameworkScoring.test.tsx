// Scoring screen (spec design-studio-part2, slice 11): the live scoring of the chosen framework, read-only, the
// try-out on a company, Edit as new version and the link to the Scorecard Builder.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AppEntry } from "../src/App";
import { setToken } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const urlOf = (i: RequestInfo | URL) => (typeof i === "string" ? i : i instanceof URL ? i.toString() : i.url);

const SCORING = {
  components: [{ id: "ambition", name: "Ambition", weight: 60, metrics: [] }, { id: "levers", name: "Levers", weight: 40, metrics: [] }],
  rules: [{ reads: "barrier", field: "any_pillar", comparator: "eq", value: "blocks", action: "cap", amount: 55 }],
  grades: [{ grade: "A", min: 80 }, { grade: "B", min: 50 }],
};
const VERSION = { framework_id: "fw_f2", version: 3, status: "live", name: "F2 test", author: "analyst1", description: "", standards: [], sectors: [], regions: [], unit: "", schema_id: null, theme: { source: "blank" }, rule_ids: [], pillar_map: {}, pillars: {}, scoring: SCORING };
const TRIED = {
  issuer_ref: "f2a", company: "F2 Alpha", credibility: 70, final_score: 55, grade: "B", conclusion: "Weak plan", provisional: false, components: [], actions: [], pillars: {},
  rules: [{ index: 0, text: "Cap at 55", fired: true, score_before: 70, score_after: 55 }],
};

let role = "analyst";
const calls: string[] = [];
const bodies: Record<string, unknown> = {};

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
  calls.length = 0;
  vi.stubGlobal("scrollTo", vi.fn());
  vi.stubGlobal("matchMedia", vi.fn().mockImplementation((q: string) => ({ matches: false, media: q, addEventListener: vi.fn(), removeEventListener: vi.fn(), addListener: vi.fn(), removeListener: vi.fn() })));
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const u = urlOf(input).replace(/^https?:\/\/[^/]+/, "");
    const method = (input instanceof Request ? input.method : init?.method) ?? "GET";
    const text = input instanceof Request ? await input.clone().text() : init?.body ? String(init.body) : "";
    calls.push(`${method} ${u}`);
    if (u.includes("/api/me")) return json({ user_id: `${role}1`, name: role, role });
    if (u.endsWith("/api/design-studio/frameworks")) return json({ frameworks: [{ framework_id: "fw_f2", name: "F2 test", live_version: 3 }, { framework_id: "fw_draft", name: "Only a draft", live_version: null }] });
    if (u.startsWith("/api/design-studio/frameworks/fw_f2?version=3")) return json(VERSION);
    if (u.endsWith("/fw_f2/versions") && method === "POST") return json({ ...VERSION, version: 4, status: "draft" }, 201);
    if (u.endsWith("/fw_f2/companies")) return json({ framework_id: "fw_f2", version: 3, companies: [{ issuer_ref: "f2a", company: "F2 Alpha" }] });
    if (u.endsWith("/companies/f2a/try")) { bodies.try = JSON.parse(text); return json(TRIED); }
    if (u.endsWith("/api/semantic/metrics")) return json([]);
    return json({});
  }));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Scoring screen", () => {
  it("shows the live components, rules and grades read-only with the framework switch and the builder link (AC-270, AC-272)", async () => {
    renderAt("/transition/scorecard?fw=fw_f2");
    await screen.findByLabelText("Ambition weight");
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Scoring");
    expect(within(screen.getByRole("group", { name: "Framework" })).getAllByRole("button").map((b) => b.textContent)).toEqual(["F2 test"]);
    expect((screen.getByLabelText("Ambition weight") as HTMLInputElement).disabled).toBe(true);
    expect(screen.queryByRole("button", { name: "Add rule" })).toBeNull();
    expect(within(screen.getByRole("table", { name: "Scoring rules" })).getByText("Cap the score at 55")).toBeTruthy();
    expect(screen.queryByRole("link", { name: /Scorecard Builder/ })).toBeNull();
  });

  it("has no rating-scale heading of its own and links to the framework's step 4 (AC-36)", async () => {
    renderAt("/transition/scorecard?fw=fw_f2");
    await screen.findByLabelText("Ambition weight");
    expect(screen.queryByRole("heading", { name: "Rating Architecture" })).toBeNull();
    expect(screen.getByRole("link", { name: /rating scale \(framework step 4\)/ }).getAttribute("href")).toBe("#/transition/frameworks/fw_f2/4");
  });

  it("tries the live scoring on a chosen company and stores nothing (AC-270)", async () => {
    renderAt("/transition/scorecard?fw=fw_f2");
    fireEvent.click(await screen.findByRole("button", { name: "Open What-If" }));
    await screen.findByRole("option", { name: "F2 Alpha" });
    fireEvent.change(await screen.findByLabelText("Try it on a company"), { target: { value: "f2a" } });
    const score = await screen.findByRole("list", { name: "Score" });
    expect(within(score).getAllByRole("listitem").map((l) => l.textContent)).toEqual(["Credibility 70.0", "Cap at 55: 70.0 → 55.0", "Final 55.0"]);
    expect(bodies.try).toEqual({ scoring: SCORING });
    expect(calls.filter((c) => c.startsWith("PUT"))).toEqual([]);
  });

  it("starts a new version for editing and opens the builder", async () => {
    renderAt("/transition/scorecard?fw=fw_f2");
    fireEvent.click(await screen.findByRole("button", { name: "Edit as new version" }));
    await waitFor(() => expect(calls).toContain("POST /api/design-studio/frameworks/fw_f2/versions"));
  });

  it("has no builder tab and sends the old Assessments address to Plan assessment (AC-25)", async () => {
    renderAt("/transition/scorecard?fw=fw_f2&tab=builder");
    await screen.findByLabelText("Ambition weight");
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Scoring");
    expect(screen.queryByRole("tab", { name: /builder/i })).toBeNull();
    expect(screen.queryByRole("link", { name: "Assessments & Rankings" })).toBeNull();
    cleanup();
    renderAt("/transition/assessments");
    expect((await screen.findByRole("heading", { level: 1 })).textContent).toBe("Plan Assessments");
  });

  it("offers no editing to a viewer", async () => {
    role = "viewer";
    renderAt("/transition/scorecard?fw=fw_f2");
    await screen.findByLabelText("Ambition weight");
    expect(screen.queryByRole("button", { name: "Edit as new version" })).toBeNull();
  });
});
