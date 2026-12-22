// Saved runs on Plan assessment (spec one-verdict-engine, slice 3): the Saved run picker, override proposal and ratification,
// and the programme push, against an in-memory stand-in for the assessments routes.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AppEntry } from "../src/App";
import { setToken } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const urlOf = (i: RequestInfo | URL) => (typeof i === "string" ? i : i instanceof URL ? i.toString() : i.url);

const row = (ref: string, name: string, grade: string, over: object[] = []) => ({
  issuer_ref: ref, company: name, sector: "Steel", region: "EU", credibility: 50, credibility_tier: "Low", feasibility: 50, feasibility_tier: "Low", blocked_share_pct: 0,
  pillars: {}, final_score: 50, capped: false, grade, stewardiq_grade: grade, conclusion: "", provisional: false,
  computed_grade: "C", override_status: over.length ? (over[0] as { status: string }).status : null, overrides: over, asks: [],
});
const proposal = { override_id: "ovr_1", issuer_ref: "x", grade: "B", rationale: "r", evidence_url: null, status: "proposed", proposed_by: "analyst1", proposed_at: "t", ratified_by: null, ratified_at: null };
const run = (id: string, created_at: string, companies: object[]) => ({ assessment_id: id, framework_id: "fw_f2", version: 1, created_by: "analyst1", created_at, companies });

let role = "analyst";
let runs: ReturnType<typeof run>[] = [];
const posts: { url: string; body: unknown }[] = [];

function renderPlans() {
  setToken(`t_${role}_${Math.random()}`);
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter initialEntries={["/transition/plans?fw=fw_f2"]}><AppEntry /></MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  role = "analyst";
  posts.length = 0;
  runs = [run("fwa_new", "2026-12-22T10:00", [row("x", "X Corp", "C", [proposal]), row("y", "Y Corp", "A")]), run("fwa_old", "2026-12-21T10:00", [row("x", "X Corp", "C")])];
  vi.stubGlobal("scrollTo", vi.fn());
  vi.stubGlobal("matchMedia", vi.fn().mockImplementation((q: string) => ({ matches: false, media: q, addEventListener: vi.fn(), removeEventListener: vi.fn(), addListener: vi.fn(), removeListener: vi.fn() })));
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const u = urlOf(input).replace(/^https?:\/\/[^/]+/, "");
    const method = (input instanceof Request ? input.method : init?.method) ?? "GET";
    const body = input instanceof Request ? await input.clone().json().catch(() => null) : init?.body ? JSON.parse(String(init.body)) : null;
    if (method === "POST") posts.push({ url: u, body });
    if (u.includes("/api/me")) return json({ user_id: `${role}1`, name: role, role });
    if (u.endsWith("/api/design-studio/frameworks")) return json({ frameworks: [{ framework_id: "fw_f2", name: "F2 test", live_version: 1 }] });
    if (u.split("?")[0].endsWith("/frameworks/fw_f2")) return json({ framework_id: "fw_f2", version: 1, scoring: { components: [], rules: [], grades: [{ grade: "A", min_score: 75 }, { grade: "B", min_score: 55 }, { grade: "C", min_score: 0 }] } });
    if (u.endsWith("/companies")) return json({ framework_id: "fw_f2", version: 1, companies: [] });
    if (u.endsWith("/assessments")) return json({ assessments: runs.map((r) => ({ assessment_id: r.assessment_id, version: 1, created_by: "analyst1", created_at: r.created_at, company_count: r.companies.length })) });
    if (u.endsWith("/overrides") && method === "POST") return json(runs[0], 201);
    if (u.endsWith("/ratify")) {
      runs[0] = run("fwa_new", "2026-12-22T10:00", [row("x", "X Corp", "B", [{ ...proposal, status: "ratified", ratified_by: "approver1" }]), row("y", "Y Corp", "A")]);
      return json(runs[0]);
    }
    if (u.endsWith("/programme")) return json({ programme_id: "p1", issuer_ids: ["x"], asks: {} }, 201);
    const found = runs.find((r) => u.endsWith(`/assessments/${r.assessment_id}`));
    return json(found ?? {});
  }));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const rowOf = (name: string) => screen.getByRole("link", { name }).closest("tr")!;

describe("Saved runs on Plan assessment", () => {
  it("lists the runs newest first and shows the picked run's companies", async () => {
    renderPlans();
    const picker = (await screen.findByLabelText("Saved run")) as HTMLSelectElement;
    await waitFor(() => expect([...picker.options].map((o) => o.textContent)).toEqual(["2026-12-22T10:00 · v1 · analyst1", "2026-12-21T10:00 · v1 · analyst1"]));
    await screen.findByRole("link", { name: "Y Corp" });
    fireEvent.change(picker, { target: { value: "fwa_old" } });
    await waitFor(() => expect(screen.queryByRole("link", { name: "Y Corp" })).toBeNull());
    await screen.findByRole("link", { name: "X Corp" });
    expect(rowOf("X Corp").textContent).toContain("C");
  });

  it("an analyst proposes an override and sees it as proposed, with no Ratify", async () => {
    renderPlans();
    await screen.findByRole("link", { name: "X Corp" });
    expect(rowOf("X Corp").textContent).toContain("C proposed");
    expect(screen.queryByRole("button", { name: "Ratify" })).toBeNull();
    fireEvent.click(within(rowOf("Y Corp")).getByRole("button", { name: "Propose override" }));
    fireEvent.change(screen.getByLabelText("Grade"), { target: { value: "B" } });
    fireEvent.change(screen.getByLabelText("Rationale"), { target: { value: "r" } });
    fireEvent.click(screen.getByRole("button", { name: "Submit override" }));
    await waitFor(() => expect(posts.find((p) => p.url.endsWith("/overrides"))?.body).toEqual({ issuer_ref: "y", grade: "B", rationale: "r" }));
  });

  it("an approver ratifies another person's proposal; the row then shows the grade and computed grade", async () => {
    role = "approver";
    renderPlans();
    await screen.findByRole("link", { name: "X Corp" });
    expect(within(rowOf("Y Corp")).queryByRole("button", { name: "Ratify" })).toBeNull();
    fireEvent.click(within(rowOf("X Corp")).getByRole("button", { name: "Ratify" }));
    await waitFor(() => expect(rowOf("X Corp").textContent).toContain("B computed C ratified"));
    expect(rowOf("X Corp").textContent).toContain("B");
    expect(rowOf("X Corp").textContent).toContain("ratified");
  });

  it("pushes the ticked companies to a named programme and says which", async () => {
    renderPlans();
    await screen.findByRole("link", { name: "X Corp" });
    fireEvent.click(screen.getByLabelText("Select X Corp"));
    fireEvent.change(screen.getByLabelText("Programme name"), { target: { value: "Laggards" } });
    fireEvent.click(screen.getByRole("button", { name: "Push selected to StewardIQ programme" }));
    expect((await screen.findByText(/Laggards/)).textContent).toContain("1 company proposed for the StewardIQ programme Laggards");
    expect(posts.find((p) => p.url.endsWith("/programme"))?.body).toEqual({ issuer_refs: ["x"], programme_name: "Laggards" });
  });
});
