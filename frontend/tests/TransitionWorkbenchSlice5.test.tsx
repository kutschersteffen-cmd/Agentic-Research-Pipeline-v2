// Transition Intel workbench, slice 5: Evidence & Action-Barriers against a stubbed API (AC-74, AC-75). Since spec new-screens, slice 6, its Section A
// is the tab Actions of the company page and its Section B the tab Questions; the old address opens the latter.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AppEntry } from "../src/App";
import { setToken } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { factCitation } from "../src/lib/transitionWorkbench";
import { pickIn } from "./pick";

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

const detail = (ref: string, company: string) => ({
  issuer_ref: ref, company, sector: "Power & Utilities", region: "European Union",
  walk_talk: { walk_pct: 40, talk_pct: 60 }, capex: { actual_pct: null, benchmark_pct: 95, gap_pp: null, benchmark_status: "bundled" },
  redlines: { breached: 0, rules: 1, checked: 1, entered: false, flags: 0, barrier_rating: null }, abatement_on_l_or_m_tech_pct: 60, lever_count: 3, coverage: { pct: 50, presets },
  walk_talk_indicators: AUDIT.indicators.map((i) => ({ id: i.id, identifier: null, category: i.category, classification: i.classification, question: `Question ${i.id}`, guideline: i.classification === "talk" ? "Counts only with a date." : "", answer: i.value })),
  capex_detail: { ry_pct: null, ry1_pct: null, benchmark: { low_carbon_capex_pct: 95, status: "bundled", proposed: null }, rd_tests: [], delivery_kpis: [] },
  redline_checks: [], internal_carbon_price: null, scenario_prices: [], barrier_exposure: [], levers: [],
  companies: [{ issuer_ref: "iss_volt", company: "Volt Power AG" }, { issuer_ref: "iss_steel", company: "Nordstahl AG" }],
});

let role = "analyst";
let presets: Record<string, { pct: number }> = {};
let auditCompanies: string[];
const calls: string[] = [];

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
  presets = {};
  calls.length = 0;
  vi.stubGlobal("scrollTo", vi.fn());
  vi.stubGlobal("matchMedia", vi.fn().mockImplementation((q: string) => ({ matches: false, media: q, addEventListener: vi.fn(), removeEventListener: vi.fn(), addListener: vi.fn(), removeListener: vi.fn() })));
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: vi.fn(() => "blob:doc"), revokeObjectURL: vi.fn() }));
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL) => {
    const u = urlOf(input);
    calls.push(u);
    if (u.endsWith("/detail")) return json(u.includes("iss_steel") ? detail("iss_steel", "Nordstahl AG") : detail("iss_volt", "Volt Power AG"));
    if (/\/api\/originals\/.*\/place/.test(u)) return json({ kind: "pdf", page: 25, pages: 40, found: true });
    if (/\/api\/originals\/.*\/boxes/.test(u)) return json({ boxes: [] });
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

describe("Evidence & Action-Barriers, as tabs of the company page", () => {
  it("shows the three verdicts and 60.0% dependent on L/M tech barriers (AC-74)", async () => {
    renderAt("/transition/company/iss_volt?tab=actions");
    expect((await screen.findByTestId("abatement-at-risk")).textContent).toContain("60.0%");
    expect(screen.getByText("Credible")).toBeTruthy();
    expect(screen.getAllByText("Tech-barrier dependent").length).toBe(2);
    expect(screen.getAllByRole("row").length).toBe(4); // the head and one row per lever of the answer (AC-63)
  });

  it("lists the questions with their review state, and Answered only drops the missing ones", async () => {
    renderAt("/transition/evidence/iss_volt"); // the old address opens the tab Questions
    expect((await screen.findByRole("tab", { name: "Questions" })).getAttribute("aria-selected")).toBe("true");
    await screen.findByText("Analyst input");
    expect(screen.getByText("Approved")).toBeTruthy();
    expect(screen.getByText("Missing")).toBeTruthy();
    fireEvent.click(screen.getByRole("switch", { name: "Answered only" }));
    expect(screen.queryByText("Missing")).toBeNull();
  });

  it("opens the cited page in the side viewer from the panel of a question (AC-75)", async () => {
    renderAt("/transition/company/iss_volt?tab=questions");
    fireEvent.click(await screen.findByRole("button", { name: "Question tp_a_ambition_3" }));
    const panel = await screen.findByRole("complementary", { name: "Context" });
    expect(within(panel).getByText("We aim to reach net zero by 2050.")).toBeTruthy();
    fireEvent.click(within(panel).getByRole("button", { name: "p. 25" }));
    expect(await screen.findByText("p. 25 / 40")).toBeTruthy(); // the original stands first, at the cited page
    fireEvent.click(screen.getByRole("button", { name: "Passage" }));
    expect(screen.getByText("“We aim to reach net zero by 2050.”", { selector: "blockquote" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Close source" }));
    expect(await screen.findByText("Rule check")).toBeTruthy(); // the question is back in the panel
  });

  it("opens the question's panel with its answer, review state, rule check and quote (AC-30)", async () => {
    renderAt("/transition/company/iss_volt?tab=questions");
    fireEvent.click(await screen.findByRole("button", { name: "Question tp_a_ambition_4" }));
    const panel = await screen.findByRole("complementary", { name: "Context" });
    expect(within(panel).getByText("Analyst input")).toBeTruthy();
    expect(within(panel).getByText("Failed")).toBeTruthy();
    // the long guideline comes last, after the review, the rule check and the quote
    expect([...panel.querySelectorAll("dt")].map((t) => t.textContent)).toEqual(["Answer", "Review", "Rule check", "Quote", "How it is judged"]);
  });

  it("draws the walk and talk points and one bar per data set on the Overview", async () => {
    presets = { transition_plan_indicators: { pct: 56.9 }, sch_transition_capex: { pct: 6.7 }, sch_transition_plan_actions: { pct: 0 }, sch_transition_delivery_kpis: { pct: 0 }, other_set: { pct: 12 } };
    renderAt("/transition/company/iss_volt?tab=overview");
    expect((await screen.findByRole("img", { name: "Does 40.0%, says 60.0%" })).className).toBe("ti-line");
    const bars = screen.getAllByRole("progressbar");
    expect(bars.map((b) => b.getAttribute("aria-label"))).toEqual(["Plan questions: 56.9%", "Capital spending: 6.7%", "Actions: 0.0%", "Key figures: 0.0%", "other_set: 12.0%"]);
    expect(screen.getByText("56.9%")).toBeTruthy();
  });

  it("opens the tab Questions and the tab Money from the two cards of the Overview", async () => {
    renderAt("/transition/company/iss_volt?tab=overview");
    fireEvent.click(await screen.findByRole("button", { name: "See the questions" }));
    expect((await screen.findByRole("tab", { name: "Questions" })).getAttribute("aria-selected")).toBe("true");
    fireEvent.click(screen.getByRole("tab", { name: "Overview" }));
    fireEvent.click(await screen.findByRole("button", { name: "Open" }));
    expect((await screen.findByRole("tab", { name: "Money" })).getAttribute("aria-selected")).toBe("true");
  });

  it("says in the panel that a talk question counts as what the company says, with its guideline", async () => {
    renderAt("/transition/company/iss_volt?tab=questions");
    fireEvent.click(await screen.findByRole("button", { name: "Question tp_g_1" }));
    const panel = await screen.findByRole("complementary", { name: "Context" });
    expect(within(panel).getByText(/Counts as what the company says \(talk\)\. Counts only with a date\./)).toBeTruthy();
  });

  it("switches companies on the page", async () => {
    renderAt("/transition/company/iss_volt?tab=actions");
    await screen.findByText("Credible");
    expect(auditCompanies[0]).toBe("iss_volt");
    await pickIn(screen.getByRole("combobox", { name: "Company" }), "Nordstahl AG");
    await screen.findByText("No levers recorded for this company.");
    expect(calls.some((c) => c.includes("/companies/iss_steel/evidence-audit"))).toBe(true);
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
