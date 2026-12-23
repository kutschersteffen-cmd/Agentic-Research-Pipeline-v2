// Transition Intel workbench, slice 5: Screen 4 (Evidence & Action-Barriers)
// against a stubbed API, as analyst and approver (AC-74, AC-75).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AppEntry } from "../src/App";
import { setToken } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { factCitation } from "../src/lib/transitionWorkbench";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const urlOf = (i: RequestInfo | URL) => (typeof i === "string" ? i : i instanceof URL ? i.toString() : i.url);

const lever = (name: string, verdict: string, tech: string, over: Record<string, unknown> = {}) => ({
  name, status: "FID Approved", region: "European Union", promised_abatement_share: 40, capex_allocated: 100, capex_needed: 100,
  criterion_code: "PWR-T1", matched_criterion: "PWR-T1", tech_rating: tech, funding_ratio: 1,
  barriers: { tech: { criterion_code: "PWR-T1", rating: tech }, regulatory: { criterion_code: "PWR-R1", rating: "M" }, demand: null }, verdict, ...over,
});
const AUDIT = {
  issuer_ref: "iss_volt", company: "Volt Power AG", sector: "Power & Utilities", region: "European Union",
  levers: [lever("Offshore wind", "credible", "H"), lever("Grid storage", "tech_barrier_dependent", "M", { region: "United States" }), lever("CN solar", "tech_barrier_dependent", "L", { region: "China" })],
  abatement_on_l_or_m_tech_pct: 60,
  indicators: [
    { id: "tp_a_ambition_3", identifier: null, category: "target", classification: "walk", value: true, review_status: "approved", rule_check: null,
      evidence: { quote: "We aim to reach net zero by 2050.", page: 25, doc_id: "P1", title: "Transition Plan 2025", doc_type: "transition_plan", company_id: "volt", filename: "plan.pdf", source_url: null } },
    { id: "tp_a_ambition_4", identifier: null, category: "target", classification: "walk", value: true, review_status: "analyst_assessment", rule_check: "fail", evidence: null },
    { id: "tp_g_1", identifier: null, category: "governance", classification: "talk", value: null, review_status: "missing", rule_check: null, evidence: null },
  ],
};

let role = "analyst";
let auditCompanies: string[];

function renderAt(path: string) {
  setToken(`t_${role}_${Math.random()}`);
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <AppEntry />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  role = "analyst";
  auditCompanies = [];
  vi.stubGlobal("scrollTo", vi.fn());
  vi.stubGlobal("matchMedia", vi.fn().mockImplementation((q: string) => ({ matches: false, media: q, addEventListener: vi.fn(), removeEventListener: vi.fn(), addListener: vi.fn(), removeListener: vi.fn() })));
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: vi.fn(() => "blob:doc"), revokeObjectURL: vi.fn() }));
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const u = urlOf(input);
    const method = (input instanceof Request ? input.method : init?.method) ?? "GET";
    if (u.includes("/api/me")) return json({ user_id: role + "1", name: role, role });
    if (u.includes("/api/waiting")) return json({ total: 0, by_type: {} });
    if (u.includes("/api/runs")) return json({ runs: [] });
    if (u.endsWith("/research/sessions/latest")) return json({ session_id: null, approved: [] });
    if (u.endsWith("/analysis")) return json({ tiles: {}, sectors: [], companies: [{ issuer_ref: "iss_volt", company: "Volt Power AG" }, { issuer_ref: "iss_steel", company: "Nordstahl AG" }] });
    if (u.endsWith("/evidence-audit")) {
      const ref = decodeURIComponent(u.split("/companies/")[1].replace("/evidence-audit", ""));
      auditCompanies.push(ref);
      return ref === "iss_volt" ? json(AUDIT) : json({ ...AUDIT, issuer_ref: ref, company: "Nordstahl AG", levers: [], abatement_on_l_or_m_tech_pct: null, indicators: [] });
    }
    if (u.includes("/api/documents/")) return new Response(new Blob(["%PDF-1.4"], { type: "application/pdf" }), { status: 200 });
    return json([]);
  }));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Evidence & Action-Barriers", () => {
  it("shows the three verdicts and 60.0% dependent on L/M tech barriers (AC-74)", async () => {
    renderAt("/transition/evidence/iss_volt");
    expect((await screen.findByTestId("abatement-at-risk")).textContent).toContain("60.0%");
    expect(screen.getByText("Credible")).toBeTruthy();
    expect(screen.getAllByText("Tech-barrier dependent").length).toBe(2);
    expect(screen.getByText("Approved")).toBeTruthy();
    expect(screen.getByText("Analyst input")).toBeTruthy();
    expect(screen.getByText("Missing")).toBeTruthy();
    fireEvent.click(screen.getByLabelText("Answered only"));
    expect(screen.queryByText("Missing")).toBeNull();
  });

  it("opens the cited page in the side viewer from Section B (AC-75)", async () => {
    renderAt("/transition/evidence/iss_volt");
    fireEvent.click(await screen.findByRole("button", { name: "p. 25" }));
    expect((await screen.findByTestId("viewer-page")).textContent).toBe("Page 25");
    expect(screen.getByText("We aim to reach net zero by 2050.", { selector: "mark" })).toBeTruthy();
  });

  it("defaults to the first company and switches companies", async () => {
    renderAt("/transition/evidence");
    await screen.findByText("Credible");
    expect(auditCompanies[0]).toBe("iss_volt");
    fireEvent.change(screen.getByLabelText("Company"), { target: { value: "iss_steel" } });
    expect(window.location.hash).toBe("#/transition/evidence/iss_steel");
  });

  it("builds a viewer citation only for an openable document", () => {
    const e = AUDIT.indicators[0].evidence!;
    expect(factCitation(e)?.url).toMatch(/\/api\/documents\/volt\/transition_plan\/plan\.pdf\/raw$/);
    expect(factCitation({ ...e, filename: null, source_url: "https://x/plan.pdf" })?.url).toBe("https://x/plan.pdf");
    expect(factCitation({ ...e, filename: null })).toBeNull();
    expect(factCitation({ ...e, page: null })).toBeNull();
    expect(factCitation(null)).toBeNull();
  });
});
