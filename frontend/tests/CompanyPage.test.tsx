// The company page (spec research-workbench, slice 3): key figures, four tabs, Transition indicators and barriers, Stewardship; stubbed API.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { setMe } from "../src/lib/auth";
import { dayText } from "../src/lib/day";
import { createQueryClient } from "../src/lib/queryClient";
import { PanelHost } from "./PanelHost";
import { CompanyPage } from "../src/features/data_hub/companies/CompanyPage";
import { ContactPage } from "../src/features/data_hub/companies/ContactPage";
import { sharesText } from "../src/features/data_hub/companies/ledgerFormat";
import { blocksOf, cutAtMatches, evenRows, firstParagraph, reportText, wordsText } from "../src/features/data_hub/companies/secFilings";
import { companyTabOf, type CompanyTab } from "../src/features/data_hub/companies/companyTabs";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const urlOf = (i: RequestInfo | URL) => (typeof i === "string" ? i : i instanceof URL ? i.toString() : i.url);
const value = (fact_id: number, v: number) => ({ fact_id, field_id: "f", label: "f", fy: 2025, value: v, unit: "USD million", marks: [] });
const money = (value: number) => ({ value, unit: "USD million", fy: 2025 });

const FILING = { doc_id: "d1", doc_type: "10-K", fiscal_year: 2025, source_url: "https://sec.example/rwe" };
const HEAD = {
  id: "c-rwe", name: "RWE AG", ticker: "RWE", sector: "Utilities", country: "Germany", parent: null, latest_filing: FILING,
  identifiers: [{ scheme: "ISIN", value: "DE0007037129", valid_from: "2026-01-01", valid_to: null }],
  revenue: money(28000), capex: money(5300), rnd: null, capex_pct: 18.9, rnd_pct: null,
};
const INDICATORS = ["target", "governance", "strategy", "tracking"].flatMap((category, p) =>
  Array.from({ length: 16 }, (_, i) => ({ id: `ind_${p}_${i}`, identifier: `${category.toUpperCase()}${i}`, category, classification: i % 2 ? "walk" : "talk", question: `Question ${p}.${i}`, guideline: "", answer: i % 3 === 0 ? true : i }))); // 64
const DETAIL = { sector: "Power", walk_talk_indicators: INDICATORS };
const MATRIX = {
  regions: ["European Union", "United States"],
  criteria: [
    ...[1, 2, 3].map((n) => ({ code: `P${n}`, sector: "Power", category: "tech", criterion: `Barrier ${n}`, status: "bundled" })),
    { code: "S1", sector: "Steel", category: "tech", criterion: "Steel barrier", status: "bundled" },
  ],
  cells: { P1: { "European Union": { rating: "H" } }, P2: { "United States": { rating: "L" } } },
};
const WARROOM = {
  issuer_name: "RWE AG", sector: "Utilities", country: "Germany", identifiers: { ISIN: "DE0007037129" }, programmes: [], engagements: [], objectives: [],
  watchdog: { commitments: [], counts: { open: 0, fulfilled: 0, broken: 0 } }, voice_assessments: [], sector_barriers: { barriers: [] }, votes: [],
};

const CONTACT = { id: "a1", kind: "dialogue", occurred_at: "2026-11-27T00:00:00+00:00", summary: "Call with IR", actor: null, engagement_id: "E1" };
let warRoom: unknown = WARROOM;
let warRoomFails = false;
let meetings: unknown[] = [];
let stewardship: Record<string, unknown> = {};
let holdersReadable = true; // the user may read holdings
let contacts: unknown[] = [];
let calls: string[] = [];
let projects: unknown[] = [{ project_id: "climate_transition" }];
let failing: RegExp | null = null; // these addresses answer 500
let waiting: RegExp | null = null; // these never answer
let posts: [path: string, body: Record<string, unknown>][] = [];
let postError: string | null = null; // a POST answers 409 with this
let gaps: { document: unknown; gaps: Record<string, unknown>[] };
let profile: Record<string, unknown> = {};
let detailStatus = 200;
let providerless = false; // the demo pack: no Trends, only Argus values on the Transition tab
let plan: unknown = null; // the company's older plan-alignment answer; null is a 404
let company360: Record<string, unknown> = {};
let secNumber = false; // the company reports to SEC
let storedFilings: Record<string, unknown> = {};
let report: { filing: unknown; sections: { name: string; text: string; status: string; characters: number }[] } = { filing: null, sections: [] };
let statements: Record<string, unknown> = {};
beforeEach(() => {
  calls = [];
  failing = null;
  waiting = null;
  posts = [];
  postError = null;
  warRoom = WARROOM;
  warRoomFails = false;
  meetings = [];
  stewardship = { programmes: [], engagements: [], contacts: [] };
  holdersReadable = true;
  contacts = [CONTACT];
  projects = [{ project_id: "climate_transition" }];
  gaps = { document: { filename: "rwe-2025.pdf", title: "RWE annual report 2025" }, gaps: [] };
  profile = {};
  detailStatus = 200;
  providerless = false;
  plan = null;
  secNumber = false;
  storedFilings = { as_of: null, since: null, filings: [], vote_on_pay: null };
  report = { filing: null, sections: [] };
  statements = { years: [], series: {} };
  company360 = { isin: "DE0007037129", holding: { financed_t: null, financed_share_pct: null }, next_meeting: null, votes: [], planned: [], tracker: { missing: [], upcoming: null } };
  Element.prototype.scrollIntoView = vi.fn();
  vi.stubGlobal("matchMedia", (query: string) => ({ matches: false, media: query, addEventListener() {}, removeEventListener() {} }));
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(urlOf(input), "http://localhost");
    calls.push(url.pathname + url.search);
    const p = url.pathname;
    if (failing?.test(p + url.search)) return json({ detail: "broken" }, 500);
    if (waiting?.test(p + url.search)) return new Promise(() => undefined);
    if ((input instanceof Request ? input.method : init?.method) === "POST") {
      const sent = input instanceof Request ? await input.text() : init!.body;
      posts.push([p, sent instanceof FormData ? Object.fromEntries(sent) : JSON.parse(String(sent)) as Record<string, unknown>]);
      if (postError) return json({ detail: postError }, 409);
      if (p.endsWith("/gaps/extract")) {
        const asked = posts.at(-1)![1].gaps as string[];
        gaps = { ...gaps, gaps: gaps.gaps.map((g) => (asked.includes(g.id as string) ? { ...g, state: "running", run_id: "run_1" } : g)) };
        return json({ runs: { segments: "run_1" } }, 202);
      }
      if (p === "/api/documents/upload") {
        gaps = { ...gaps, document: { filename: "up.pdf", title: "up.pdf" } };
        return json({ path: "x" });
      }
      if (p.endsWith("/export")) return new Response("file");
      if (p === "/api/reports/standard/company") return new Response("file", { headers: { "Content-Disposition": 'attachment; filename="company.xlsx"' } });
      if (p.endsWith("/objectives")) {
        const { theme, description, target_date } = posts.at(-1)![1];
        stewardship = { ...stewardship, engagements: (stewardship.engagements as Record<string, unknown>[]).map((e) => (e.theme === theme ? { ...e, objectives: [{ objective_id: "o1", description, target_date, measured_by: null }] } : e)) };
        return json({ engagement_id: "E9", objective_id: "o1" }, 201);
      }
      if (p.endsWith("/contacts")) return json({ contact_id: "a9" }, 201);
      if (p.endsWith("/escalate")) return json({});
      if (p.endsWith("/vote-gaps")) return json({ item_id: posts.at(-1)![1].item_id }, 201);
      warRoom = { ...WARROOM, engagements: [{ engagement_id: "E9", theme: "Board elections", status: "open", started_at: "2020-01-01T00:00:00+00:00", reason: "r", stage: null, priority: "high" }, ...((warRoom as typeof WARROOM).engagements)] };
      stewardship = { ...stewardship, engagements: [{ engagement_id: "E9", company_id: "acme", theme: "Board elections", open: true, simulated: false, lead: null, reason: "r", started_at: "2020-01-01", step: "Goal set", steps: [], next_step: null, objectives: [], promises: [], purpose: "change", escalation_stage: "private_engagement", escalation: [], commitments: [] }] };
      return json({ engagement_id: "E9" }, 201);
    }
    if (p.endsWith("/ledger")) {
      const tab = url.searchParams.get("tab") ?? "profile";
      const content: Record<string, unknown> = {
        profile: { risks: [], risk_count: 0, concentration: { top_segment: null }, ...profile },
        trends: { years: [2024, 2025], cagr_pct: 7.7, series: { revenue: [{ fact_id: 1, field_id: "r", label: "Revenue", fy: 2024, value: 26000, unit: "USD million", marks: [] }, { fact_id: 2, field_id: "r", label: "Revenue", fy: 2025, value: 28000, unit: "USD million", marks: [] }], capex: [null, { fact_id: 3, field_id: "c", label: "Capex", fy: 2025, value: 5300, unit: "USD million", marks: [] }] } },
        finances: { years: [2024, 2025], series: { operating_income: [null, value(4, 5600)], net_debt: [null, value(5, -2000)], free_cash_flow: [null, null] } },
        statements,
        segments: { fy: 2025, axes: [
          { axis: "geography", fy: 2025, items: [{ name: "Germany", value: 9000, share_pct: 32.1 }] }, { axis: "operating_segment", fy: 2025, items: [{ name: "Grids", value: 16660, share_pct: 59.5 }] },
          { axis: "product_company", fy: 2025, items: [{ name: "Power", value: 8000, share_pct: 28.6 }] }, { axis: "product_standard", fy: 2025, items: [{ name: "Service", value: 7000, share_pct: 25 }] }] },
        activities: { classifications: [{ scheme: "GICS", code: "551010", title: "Electric Utilities", share_pct: null, basis: "reported", source: "x", marks: [] }], themes: [] },
        holdings: { holders: holdersReadable ? [{ kind: "portfolio", holder_id: "pf_1", weight_pct: 1.5, as_of_date: "2026-11-30" }] : [], holders_available: holdersReadable },
        sources: { documents: [{ doc_id: "d1", doc_type: "10-K", title: "RWE annual report", published_at: "2026-03-10" }], runs: [], provider_loads: [] },
      };
      if (providerless) {
        const row = (fact_id: number, fy: number, value: number) => ({ fact_id, field_id: "tp_capex", label: "Total capex", fy, value, unit: "USD million", marks: [] });
        content.segments = { fy: null, axes: [] };
        content.finances = { years: [], series: {} };
        content.trends = { years: [], cagr_pct: null, series: { revenue: [], capex: [], rnd: [] } };
        content.transition = { rows: [row(7, 2025, 3422), row(8, 2024, 3173), { ...row(9, 2025, 1), field_id: "tp_flag", label: "New blast furnace", value: true }] };
      }
      return json({ head: secNumber ? { ...HEAD, identifiers: [...HEAD.identifiers, { scheme: "CIK", value: "1045810", valid_from: "2026-01-01", valid_to: null }] } : HEAD, tab, content: content[tab] ?? {} });
    }
    if (p === "/api/companies/c-rwe/sec/filings/stored") return json(storedFilings);
    if (p === "/api/companies/c-rwe/sec/annual-report") return json({ ...report, sections: report.sections.map((s) => (s.name === url.searchParams.get("section") ? s : { ...s, text: "" })) });
    if (p === "/api/companies/c-rwe/gaps") return json(gaps);
    if (p === "/api/data-hub/states") return json({ states: [] });
    if (p === "/api/data-hub/datasets/values") return json({ values: [] });
    if (p === "/api/ratings/by-company/isin_DE0007037129") return json([{ rating_id: "rt1", name: "Transition rating", version: 2, letter: "BB", score: 55, provisional: false }]);
    if (p === "/api/companies/c-rwe/risk-factors") return json({ filing: null, risks: ["market", "cyber_security", "cyber_security", "other", "geopolitical"].map((theme, i) => ({ risk_id: `r${i}`, heading: `Risk ${i}`, theme, category: null, mitigations: [] })) });
    if (p === "/api/portfolio/portfolios") return json([{ portfolio_id: "pf_1", name: "Test Fund" }]);
    if (p === "/api/portfolio/groups") return json([{ group_id: "g2", name: "Utilities watch", kind: "companies", members: ["c-rwe"] }]);
    if (p === "/api/documents/c-rwe") return json({ documents: [] });
    if (p === "/api/companies/c-rwe/transition") return plan ? json(plan) : json({ detail: "unknown" }, 404);
    if (p === "/api/transition-projects") return json(projects);
    if (p.endsWith("/companies/isin_DE0007037129/detail")) return detailStatus === 200 ? json(DETAIL) : json({ detail: "no inputs" }, 404);
    if (p.endsWith("/barriers/matrix")) return json(MATRIX);
    if (p.endsWith("/evidence-audit")) return json({ indicators: [{ id: "ind_0_0", evidence: { quote: "We will exit coal by 2030.", page: 12, doc_id: "d1", title: "RWE annual report", doc_type: "10-K", company_id: "c-rwe", filename: null, source_url: "https://sec.example/rwe.pdf" } }] });
    if (p === "/api/stewardship/issuers/c-rwe/warroom") return warRoomFails ? json({ detail: "The war room is not available." }, 500) : json(warRoom);
    if (p === "/api/stewardship/issuers/c-rwe/brief") return new Response("# Stage gap briefing\nRWE AG", { headers: { "Content-Type": "text/markdown" } });
    if (p === "/api/stewardship/issuers/c-rwe/stewardship") return json(stewardship);
    if (p === "/api/stewardship/issuers/c-rwe/company-360") return json(company360);
    if (p === "/api/stewardship/issuers/c-rwe/history") return json({ items: contacts });
    if (p === "/api/stewardship/issuers/c-rwe/meetings") return json({ meetings });
    if (p === "/api/rfp/case-studies") return json({ released: [], engagements: [] });
    if (p === "/api/rfp/projects") return json([]);
    if (p === "/api/voting/meetings" || p.startsWith("/api/stewardship/voting")) return json([]);
    return json({ detail: "unexpected " + p }, 500);
  }));
});
afterEach(() => {
  cleanup();
  setMe(null);
  vi.unstubAllGlobals();
});

const signIn = (role: string) => setMe({ user_id: "u", name: "U", role, roles: [] } as never);

const AGM = { meeting_id: "m", meeting_date: "2026-05-20T00:00:00+00:00", meeting_type: "Annual", source: "vds", items: [true, false].map((against_management, i) => ({ item_number: `${i}`, description: "x", proponent: null, management_recommendation: null, vote: "for", against_management, rationale: null })) };

function renderPage(tab: CompanyTab, show?: (t?: string) => void) {
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter initialEntries={[`/companies/c-rwe/${tab}`]}>
        <PanelHost show={show as never}>
          <div id="main"><CompanyPage companyRef="c-rwe" tab={tab} /></div>
        </PanelHost>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}
const h2s = () => [...document.querySelectorAll("#main h2")].map((h) => h.textContent);
const nameCount = () => (document.getElementById("main")!.textContent!.match(/RWE AG/g) ?? []).length;

const figures = () => [...document.querySelectorAll(".key-figures > div")].map((d) => [...d.children].map((c) => c.textContent));

describe("the company page header (company-page AC-1)", () => {
  it("the name is the h1 and the tabs are the five routes", async () => {
    renderPage("overview");
    expect(await screen.findByRole("heading", { level: 1, name: "RWE AG" })).toBeTruthy();
    const tabs = screen.getAllByRole("tab");
    expect(tabs.map((t) => t.textContent)).toEqual(["Overview", "Ledger", "Filings", "Transition", "Stewardship"]);
    expect(tabs.map((t) => t.getAttribute("href"))).toEqual(["#/companies/c-rwe/overview", "#/companies/c-rwe/ledger", "#/companies/c-rwe/filings", "#/companies/c-rwe/transition", "#/companies/c-rwe/stewardship"]);
    expect(tabs.filter((t) => t.getAttribute("aria-selected") === "true").map((t) => t.textContent)).toEqual(["Overview"]);
  });

  it("without financials the Ledger opens its first block", async () => {
    providerless = true;
    renderPage("ledger");
    await screen.findByRole("searchbox");
    expect([...document.querySelectorAll("details[open] b")].map((b) => b.textContent)).toEqual(["Company"]);
  });

  it("opens the overview for a missing or unknown tab", () => {
    expect([companyTabOf(undefined), companyTabOf("nope"), companyTabOf("ledger")]).toEqual(["overview", "overview", "ledger"]);
  });

  it("says so when the company is not found", async () => {
    vi.stubGlobal("fetch", vi.fn().mockImplementation(async () => json({ detail: "Company not found" }, 404)));
    renderPage("overview");
    expect((await screen.findByRole("alert")).textContent).toContain("Company not found.");
  });
});

describe("the buttons (company-page AC-34 to AC-36, AC-38)", () => {
  const button = (name: string) => screen.findByRole("button", { name });
  const panel = () => within(document.querySelector<HTMLElement>(".ctx-panel")!);

  it("a viewer sees none of them", async () => {
    signIn("viewer");
    renderPage("overview");
    await screen.findByText("At a glance");
    expect(screen.queryByRole("button", { name: /engagement|fact sheet/ })).toBeNull();
  });

  it("starts an engagement, with the last votes as the reason, and opens it on the Stewardship tab", async () => {
    signIn("analyst");
    meetings = [AGM];
    warRoom = { ...WARROOM, engagements: [{ engagement_id: "E1", theme: "Pay", status: "open", started_at: "2026-01-01T00:00:00+00:00", reason: null, stage: null, priority: null }] };
    const client = createQueryClient();
    const page = (tab: CompanyTab) => <QueryClientProvider client={client}><MemoryRouter><PanelHost show={() => undefined}><div id="main"><CompanyPage companyRef="c-rwe" tab={tab} /></div></PanelHost></MemoryRouter></QueryClientProvider>;
    const { rerender } = render(page("overview"));
    fireEvent.click(await button("Start engagement"));
    expect((await screen.findByLabelText<HTMLTextAreaElement>("Reason")).value).toBe("1 of 2 votes against management at the AGM on 20 May 2026.");
    fireEvent.change(screen.getByLabelText("Theme"), { target: { value: "Board elections" } });
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "New chair" } });
    fireEvent.click(screen.getByRole("radio", { name: "High" }));
    fireEvent.click(panel().getByRole("button", { name: "Start engagement" }));
    await waitFor(() => expect(window.location.hash).toBe("#/companies/c-rwe/stewardship"));
    expect(posts).toEqual([["/api/engagement/companies/c-rwe/issues", { theme: "Board elections", reason: "New chair", severity: "high" }]]);
    expect(document.querySelector(".ctx-panel")).toBeNull();
    rerender(page("stewardship"));
    const topic = await screen.findByRole("article", { name: "Board elections" });
    expect(within(topic).getByText("No objective yet")).toBeTruthy();
    expect(within(topic).getByRole("button", { name: "Set objective" })).toBeTruthy();
    window.location.hash = "";
  });

  it("keeps what was typed when the start fails, and Cancel closes the panel", async () => {
    signIn("analyst");
    postError = "No.";
    renderPage("overview");
    fireEvent.click(await button("Start engagement"));
    const theme = await screen.findByLabelText<HTMLInputElement>("Theme");
    expect(screen.getByLabelText<HTMLTextAreaElement>("Reason").value).toBe("");
    expect(theme.required && new RegExp(`^${theme.pattern}$`).test("a b") && !new RegExp(`^${theme.pattern}$`).test("  ")).toBe(true);
    fireEvent.change(theme, { target: { value: "Pay" } });
    fireEvent.click(panel().getByRole("button", { name: "Start engagement" }));
    expect((await panel().findByRole("alert")).textContent).toContain("No.");
    expect(theme.value).toBe("Pay");
    fireEvent.click(panel().getByRole("button", { name: "Cancel" }));
    expect(document.querySelector(".ctx-panel")).toBeNull();
  });

  it("saves the fact sheet under the company's name in the chosen format", async () => {
    signIn("analyst");
    const saved: string[] = [];
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => undefined }));
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { saved.push(this.download); });
    renderPage("overview");
    fireEvent.click(await button("Export fact sheet"));
    expect(screen.getAllByRole("radio").map((r) => r.closest("label")!.textContent)).toEqual(["PowerPoint", "Word", "PDF", "Excel"]);
    fireEvent.click(screen.getByRole("radio", { name: "Excel" }));
    fireEvent.click(screen.getByRole("button", { name: "Download" }));
    await waitFor(() => expect(saved).toEqual(["RWE AG fact sheet.xlsx"]));
    expect(posts).toEqual([["/api/reports/standard/company", { format: "xlsx", scope: { company: "c-rwe" }, one_page: true }]]);
    postError = "2 figures do not match the data.";
    fireEvent.click(screen.getByRole("button", { name: "Download" }));
    expect((await panel().findByRole("alert")).textContent).toContain("2 figures do not match the data.");
    fireEvent.click(panel().getByRole("button", { name: "Cancel" }));
    expect(document.querySelector(".ctx-panel")).toBeNull();
    click.mockRestore();
  });
});

describe("Extract missing values (company-page AC-45 to AC-47, AC-68 to AC-70, AC-72)", () => {
  const gap = (id: string, label: string, extra = {}) => ({ id, label, state: "missing", note: null, run_id: null, schema_name: label, released: true, ...extra });
  const PROFILE = gap("profile", "Company profile");
  const SEGMENTS = gap("segments", "Revenue by segment");
  const panel = () => within(document.querySelector<HTMLElement>(".ctx-panel")!);
  const boxes = () => panel().getAllByRole("checkbox").map((b) => [(b as HTMLInputElement).labels![0].textContent, (b as HTMLInputElement).checked, (b as HTMLInputElement).disabled]);
  const open = async (name = "Extract missing values") => fireEvent.click(await screen.findByRole("button", { name }));
  beforeEach(() => {
    providerless = true;
    setMe({ user_id: "u", name: "U", role: "analyst", roles: [] } as never);
  });

  it("ticks what is missing, starts it and shows that it runs", async () => {
    gaps.gaps = [PROFILE, { ...SEGMENTS, note: "Last extraction failed." }, gap("transition", "Transition values", { released: false, schema_name: "Transition plan indicators" })];
    renderPage("overview");
    await open();
    await waitFor(() => expect(boxes()).toEqual([["Company profile", true, false], ["Revenue by segment", true, false], ["Transition values", false, true]]));
    expect(panel().getByText("An approver must release the schema Transition plan indicators first.")).toBeTruthy();
    expect(panel().getByText("Last extraction failed.")).toBeTruthy();
    expect(panel().getByText("RWE annual report 2025")).toBeTruthy();
    expect(panel().getByRole("button", { name: "Extract 2 values" })).toBeTruthy();
    fireEvent.click(panel().getByRole("checkbox", { name: "Company profile" }));
    fireEvent.click(panel().getByRole("button", { name: "Extract 1 value" }));
    expect(await panel().findByText("Extracting from the annual report.")).toBeTruthy();
    expect(posts).toEqual([["/api/companies/c-rwe/gaps/extract", { gaps: ["segments"] }]]);
    expect(boxes()[1]).toEqual(["Revenue by segment", false, true]);
    expect(within(document.getElementById("main")!).getByText("Extracting from the annual report.")).toBeTruthy();
  });

  it("a refused start stays in the panel with its reason", async () => {
    gaps.gaps = [SEGMENTS];
    postError = "This extraction is already running.";
    renderPage("overview");
    await open();
    fireEvent.click(await panel().findByRole("button", { name: "Extract 1 value" }));
    expect((await panel().findByRole("alert")).textContent).toContain("This extraction is already running.");
  });

  it("the link in an empty block ticks only that value", async () => {
    gaps.gaps = [PROFILE, SEGMENTS];
    renderPage("overview");
    fireEvent.click((await screen.findAllByRole("button", { name: "Extract from the annual report" }))[1]);
    await waitFor(() => expect(boxes().map((b) => b[1])).toEqual([false, true]));
  });

  it("the ledger's last line leads there too", async () => {
    gaps.gaps = [PROFILE, SEGMENTS];
    renderPage("ledger");
    fireEvent.click(await screen.findByRole("button", { name: "extract" }));
    await waitFor(() => expect(boxes().map((b) => b[1])).toEqual([false, true]));
  });

  it("a value in review links to it, and a viewer gets no link to extract", async () => {
    setMe({ user_id: "v", name: "V", role: "viewer", roles: [] } as never);
    gaps.gaps = [PROFILE, { ...SEGMENTS, state: "review", run_id: "run 1" }];
    renderPage("overview");
    const review = await screen.findByRole("link", { name: "Review" });
    expect([review.closest("p")!.textContent, review.getAttribute("href")]).toEqual(["Extracted, waiting for your review. Review", "#/argus/review/run%201"]);
    expect(screen.queryByRole("button", { name: /extract/i })).toBeNull();
  });

  it("without a report it asks for one, then offers the list", async () => {
    gaps = { document: null, gaps: [PROFILE] };
    renderPage("overview");
    await open();
    fireEvent.change(await panel().findByLabelText("Annual report (PDF)"), { target: { files: [new File(["x"], "up.pdf", { type: "application/pdf" })] } });
    expect(await panel().findByText("up.pdf")).toBeTruthy();
    expect(posts[0][1]).toMatchObject({ company_id: "c-rwe", doc_type: "annual_report" });
    expect(panel().getByRole("button", { name: "Extract 1 value" })).toBeTruthy();
  });

  it("says when nothing is missing", async () => {
    renderPage("overview");
    await open();
    expect(await panel().findByText("Nothing to extract. Every value we can extract is stored.")).toBeTruthy();
  });

  it("the description and the employees name their source", async () => {
    const row = (fact_id: number, value: unknown) => ({ fact_id, field_id: "f", label: "f", fy: 2025, value, unit: null, marks: [], source_label: "RWE annual report p.3" });
    profile = { description: row(21, "Makes power."), employees: row(22, 20985) };
    renderPage("overview");
    expect(await screen.findByText("Makes power.")).toBeTruthy();
    expect(screen.getByText(/^Source:/).textContent).toBe("Source: RWE annual report, p. 3");
    fireEvent.click(screen.getByRole("button", { name: "20,985" }));
    await waitFor(() => expect(calls).toContain("/api/facts/22/trail"));
  });

  it("a profile that could not be read is not called missing", async () => {
    gaps.gaps = [PROFILE];
    failing = /c-rwe\/ledger\?tab=profile/;
    render(<QueryClientProvider client={createQueryClient()}><MemoryRouter><PanelHost show={() => undefined}><CompanyPage companyRef="DE0007037129" tab="overview" /></PanelHost></MemoryRouter></QueryClientProvider>);
    expect(await screen.findByText("The description could not be loaded.", undefined, { timeout: 5000 })).toBeTruthy();
    expect(screen.queryByText(/No description stored yet/)).toBeNull();
  }, 15_000);
});

describe("Overview (company-page AC-3 to AC-10, AC-59 to AC-61)", () => {
  it("shows the six key figures with their notes, and a profile in two columns", async () => {
    renderPage("overview");
    await screen.findByText("Transition rating");
    expect(figures()).toEqual([
      ["Revenue", "28.0 USD bn", "FY2025"], ["Revenue growth", "+7.7%", "a year, 2024–2025"], ["Operating income", "5.60 USD bn", "20.0% margin"],
      ["Capex", "5.30 USD bn", "18.9% of revenue"], ["Net cash", "2.00 USD bn", "FY2025"], ["Rating", "BB", "Transition rating"],
    ]);
    await screen.findByRole("heading", { level: 2, name: "Held in" });
    await screen.findByRole("heading", { level: 2, name: "Main risks" });
    expect(h2s()).toEqual(["What the company does", "Where the revenue comes from", "Financials", "At a glance", "Stewardship", "Main risks", "Held in"]);
    expect(nameCount()).toBe(1);
  });

  it("lists segments, regions and product lines in this order, and leaves other axes to the ledger", async () => {
    renderPage("overview");
    await screen.findByText("Grids");
    expect([...document.querySelectorAll(".ov-bars h3")].map((h) => h.textContent)).toEqual(["By segment, FY2025", "By region, FY2025", "By product line, FY2025"]);
    expect(screen.getByText("16.7 USD bn 59.5%")).toBeTruthy();
    expect(screen.queryByText("Service")).toBeNull();
  });

  it("a figure of the Financials table opens its fact in the panel", async () => {
    const show = vi.fn();
    renderPage("overview", show);
    const table = await screen.findByRole("table", { name: "Financials" });
    expect(within(table).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["USD", "FY2024", "FY2025"]);
    expect(within(table).getAllByRole("rowheader").map((h) => h.textContent)).toEqual(["Revenue", "Growth", "Operating income", "Operating margin", "Capex", "Capex, share of revenue", "Net debt (minus: net cash)"]);
    fireEvent.click(within(table).getByRole("button", { name: "28.0 bn" }));
    expect(show).toHaveBeenCalledWith("source");
    await waitFor(() => expect(calls).toContain("/api/facts/2/trail"));
  });

  it("names the industry, the portfolio, the last contact, the last AGM and the largest risk themes", async () => {
    const agm = (meeting_date: string) => ({ meeting_id: meeting_date, meeting_date, meeting_type: "Annual", source: "vds", items: [{ item_number: "1", description: null, proponent: null, management_recommendation: null, vote: "FOR", against_management: false, rationale: null }] });
    meetings = [agm("2099-05-01T00:00:00Z"), agm("2026-04-30T00:00:00Z")];
    warRoom = { ...WARROOM, engagements: [{ engagement_id: "E1", theme: "Coal exit", status: "open", started_at: null }] };
    renderPage("overview");
    await screen.findByText("Test Fund");
    const facts = (await screen.findByRole("heading", { level: 2, name: "Main risks" })).closest("section")!;
    expect([...facts.querySelectorAll("dt")].map((d) => d.textContent)).toEqual(["Cyber security", "Market", "Geopolitics"]); // "Other" names no risk
    expect(within(facts).getByRole("link", { name: "All 5" })).toBeTruthy();
    expect(screen.getByText("Electric Utilities")).toBeTruthy();
    expect(screen.getByText("1.50%")).toBeTruthy();
    const stewardship = screen.getByRole("heading", { level: 2, name: "Stewardship" }).closest("section")!;
    await waitFor(() => expect([...stewardship.querySelectorAll("dd")].map((d) => d.textContent)).toEqual(["27 Nov 2026", "30 Apr 2026", "1 for"])); // not the AGM in 2099
  });

  it("a call that runs or failed is not read as nothing stored", async () => {
    const OPTIONAL = /ratings|risk-factors|tab=(activities|transition|holdings)|stewardship.issuers/;
    waiting = OPTIONAL;
    renderPage("overview");
    await screen.findByText("At a glance");
    const main = () => document.getElementById("main")!.textContent!;
    expect(figures()[5]).toEqual(["Rating", "…"]);
    expect(main()).toContain("Last engagement…Last AGM…");
    expect(main()).not.toMatch(/not rated yet|none yet/);
    cleanup();
    [waiting, failing] = [null, OPTIONAL];
    renderPage("overview");
    await waitFor(() => expect(figures()[5]).toEqual(["Rating", "—", "could not be loaded"]), { timeout: 5000 });
    expect(await screen.findByText("The risk factors could not be loaded.", undefined, { timeout: 5000 })).toBeTruthy();
    expect(main()).toContain("Last engagementcould not be loadedLast AGMcould not be loaded");
    expect(main()).toContain("The transition values could not be loaded.");
    expect(main()).toContain("The portfolios could not be loaded.");
    expect(main()).not.toMatch(/not rated yet|none yet/);
  }, 15_000);

  it("the latest report opens the filing in the panel", async () => {
    const show = vi.fn();
    renderPage("overview", show);
    fireEvent.click(await screen.findByRole("button", { name: "10-K FY2025" }));
    const panel = await screen.findByRole("complementary", { name: "Context" });
    expect(await within(panel).findByRole("link", { name: /Open the filing/ })).toBeTruthy();
  });

  it("says what is not stored for a company without figures", async () => {
    providerless = true;
    renderPage("overview");
    expect(await screen.findByText("No financials stored yet.")).toBeTruthy();
    expect(screen.getByText("No description stored yet.")).toBeTruthy();
    expect(screen.getByText("Not stored yet.")).toBeTruthy();
    expect(figures().map((f) => f[0])).toEqual(["Rating"]); // a row of dashes says nothing
    expect(await screen.findByText("Stored indicators")).toBeTruthy();
  });
});

describe("writing on the Stewardship tab (company-stewardship-page AC-39 to AC-43, AC-65, AC-67)", () => {
  const engagement = (id: string, theme: string, more = {}) => ({ engagement_id: id, company_id: "acme", theme, open: true, simulated: false, lead: null, reason: null, started_at: "2026-01-01", step: "Goal set", steps: [], next_step: null, objectives: [], promises: [], purpose: "change", escalation_stage: "private_engagement", escalation: [], commitments: [], ...more });
  const press = async (name: string) => fireEvent.click(await screen.findByRole("button", { name }));
  const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
  const field = (label: string) => screen.getByLabelText<HTMLInputElement>(label);
  afterEach(() => { window.location.hash = ""; });

  it("a viewer sees none of the buttons", async () => {
    signIn("viewer");
    stewardship = { ...stewardship, engagements: [engagement("E9", "Pay")] };
    renderPage("stewardship");
    await screen.findByText("No objective yet");
    expect(screen.queryByRole("button", { name: /engagement|Log |Set objective|Export|Use in RFP|Document escalation|Acknowledge/ })).toBeNull();
  });

  it("an analyst opens Use in RFP Q&A beside the other buttons of the Stewardship tab, and only there (rfp-live-figures AC-58)", async () => {
    signIn("analyst");
    stewardship = { ...stewardship, engagements: [engagement("E9", "Pay")] };
    renderPage("stewardship");
    await press("Use in RFP Q&A");
    expect(await screen.findByText("No case study of this company is released yet.")).toBeTruthy();
    cleanup();
    renderPage("overview");
    await screen.findByRole("heading", { level: 1, name: "RWE AG" });
    expect(screen.queryByRole("button", { name: "Use in RFP Q&A" })).toBeNull();
  });

  it("sets an objective on the engagement of its line and shows it at once", async () => {
    signIn("analyst");
    stewardship = { ...stewardship, engagements: [engagement("E9", "Pay")] };
    renderPage("stewardship");
    await press("Set objective");
    expect(field("Theme").readOnly && field("Theme").value).toBe("Pay");
    type("Objective", "Tie pay to the climate target");
    type("Target date", "2027-12-31");
    await press("Save");
    expect((await screen.findByText("31 Dec 2027")).closest("article")!.textContent).toContain("Tie pay to the climate target");
    expect(posts).toEqual([["/api/engagement/companies/c-rwe/objectives", { theme: "Pay", engagement_id: "E9", description: "Tie pay to the climate target", target_date: "2027-12-31", measured_by: null, next_step: null, next_step_due: null }]]);
    expect(document.querySelector(".ctx-panel")).toBeNull();
  });

  it("sends no engagement for the line of a programme", async () => {
    signIn("analyst");
    stewardship = { ...stewardship, programmes: [{ programme_id: "nature", label: "Nature", covered: false }] };
    renderPage("stewardship");
    await press("Set objective");
    type("Objective", "Publish water use");
    type("Target date", "2027-12-31");
    await press("Save");
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0][1]).not.toHaveProperty("engagement_id");
  });

  it("logs a call on the engagement with the newest contact and opens the contact's page", async () => {
    signIn("analyst");
    stewardship = {
      programmes: [], engagements: [engagement("E1", "Pay"), engagement("E2", "Water"), engagement("E3", "Old", { open: false })],
      contacts: [{ contact_id: "a1", engagement_id: "E2", theme: "Water", kind: "letter", date: "2026-05-01", title: "Letter", summary: null, with_whom: null, simulated: false, points: [] }],
    };
    renderPage("stewardship");
    await press("Log contact");
    expect([...(await screen.findByLabelText<HTMLSelectElement>("Theme")).options].map((o) => o.text)).toEqual(["Water", "Pay", "New topic"]);
    expect(field("Date").value).toBe(dayText(new Date().toISOString().slice(0, 10)));
    expect(screen.queryByLabelText("The company answered")).toBeNull();
    type("Title", "Call with IR");
    type("Summary", "They answered.");
    type("Question 1", "When?");
    type("Answer 1", "In spring.");
    await press("Add question");
    type("Promise", "Plan in spring");
    type("Promise due", "2027-03-31");
    type("Minutes", "45");
    await press("Save");
    await waitFor(() => expect(window.location.hash).toBe("#/companies/c-rwe/stewardship/a9"));
    expect(posts[0]).toEqual(["/api/engagement/companies/c-rwe/contacts", expect.objectContaining({
      engagement_id: "E2", kind: "call", title: "Call with IR", points: [{ question: "When?", answer: "In spring." }], answered: false, sent_text: null,
      promise: { text: "Plan in spring", due: "2027-03-31" }, next_step: null, minutes: 45,
    })]);
  });

  it("logs a shareholder meeting on the day of the last one, and an error keeps what was typed", async () => {
    signIn("analyst");
    meetings = [AGM];
    stewardship = { ...stewardship, engagements: [engagement("E1", "Pay")] };
    postError = "This engagement is closed.";
    renderPage("stewardship");
    await press("Log questions and statement");
    expect((await screen.findByLabelText<HTMLSelectElement>("Kind")).value).toBe("shareholder_meeting");
    expect(field("Date").value).toBe("20 May 2026");
    type("Title", "AGM");
    type("Summary", "We asked about pay.");
    type("Our statement", "Pay must follow results.");
    fireEvent.click(field("The company answered"));
    await press("Save");
    expect((await screen.findByRole("alert")).textContent).toContain("This engagement is closed.");
    expect(field("Our statement").value).toBe("Pay must follow results.");
    expect(posts[0][1]).toMatchObject({ sent_text: "Pay must follow results.", answered: true });
  });

  it("says who started a letter, at which level, and whether it asks for an answer (spec voice-influence, AC-49)", async () => {
    signIn("analyst");
    stewardship = { ...stewardship, engagements: [engagement("E1", "Pay")] };
    renderPage("stewardship");
    await press("Log contact");
    await screen.findByLabelText("Title");
    type("Title", "Letter"); type("Summary", "We asked for a target.");
    expect(screen.queryByLabelText("We asked for an answer")).toBeNull(); // a call is an exchange by itself
    type("Kind", "letter"); type("Level of the contact person", "Investor Relations"); type("Started by", "us");
    fireEvent.click(field("We asked for an answer"));
    await press("Save");
    await waitFor(() => expect(posts[0][1]).toMatchObject({ kind: "letter", level: "Investor Relations", started_by: "us", answer_requested: true }));
  });

  it("keeps an unsaved contact while the panel or the page shows something else, and drops it on Cancel", async () => {
    signIn("analyst");
    stewardship = { ...stewardship, engagements: [engagement("E1", "Pay")] };
    const { unmount } = renderPage("stewardship");
    await press("Log contact");
    await screen.findByLabelText("Title");
    type("Title", "Call with IR");
    type("Question 1", "When?");
    await press("Export");
    expect(screen.queryByLabelText("Title")).toBeNull();
    await press("Log contact");
    await waitFor(() => expect(field("Title").value).toBe("Call with IR"));
    expect(field("Question 1").value).toBe("When?");
    unmount(); // as when a contact's page is opened
    renderPage("stewardship");
    await press("Log contact");
    await waitFor(() => expect(field("Title").value).toBe("Call with IR"));
    await press("Cancel");
    await press("Log contact");
    expect((await screen.findByLabelText<HTMLInputElement>("Title")).value).toBe("");
  });

  it("ends the step planned before, ticked when it was due", async () => {
    signIn("analyst");
    stewardship = { ...stewardship, engagements: [{ ...engagement("E1", "Pay"), next_step: { text: "Call the chair", due: "2026-01-02" } }] };
    renderPage("stewardship");
    await press("Log contact");
    expect((await screen.findByLabelText<HTMLInputElement>("Planned step “Call the chair” is done")).checked).toBe(true);
    type("Next step", "Write");
    expect(screen.queryByLabelText(/is done$/)).toBeNull(); // the new step takes its place
    type("Next step", "");
    type("Title", "Call"); type("Summary", "They answered.");
    await press("Save");
    await waitFor(() => expect(posts[0][1]).toMatchObject({ next_step: null, next_step_done: true }));
  });

  it("forgets a tick set by hand when another theme is chosen", async () => {
    signIn("analyst");
    const step = (text: string) => ({ next_step: { text, due: "2999-01-02" } });
    stewardship = { ...stewardship, engagements: [{ ...engagement("E1", "Pay"), ...step("Call the chair") }, { ...engagement("E2", "Nature"), ...step("Read the plan") }] };
    renderPage("stewardship");
    await press("Log contact");
    const tick = await screen.findByLabelText<HTMLInputElement>(/is done$/);
    const other = field("Theme").value === "E1" ? "E2" : "E1";
    fireEvent.click(tick);
    expect(tick.checked).toBe(true);
    type("Theme", other);
    expect(screen.getByLabelText<HTMLInputElement>(/is done$/).checked).toBe(false);
  });

  it("without an open topic the form starts on a new one, saves its goal first, and a refused contact does not make a second topic", async () => {
    signIn("analyst");
    renderPage("stewardship");
    await press("Log contact");
    expect((await screen.findByLabelText<HTMLSelectElement>("Theme")).value).toBe("new");
    expect([...screen.getByLabelText<HTMLSelectElement>("New theme").options].map((o) => o.text)).toContain("Nature");
    type("New theme", "Nature");
    type("Goal", "Publish water use");
    type("Target date", "2027-12-31");
    type("Title", "Call with IR");
    type("Summary", "They answered.");
    failing = /\/contacts$/;
    await press("Save");
    expect((await screen.findByRole("alert")).textContent).toContain("broken");
    expect(screen.getByText("Topic created; save again to log the contact.")).toBeTruthy();
    failing = null;
    await press("Save");
    await waitFor(() => expect(window.location.hash).toBe("#/companies/c-rwe/stewardship/a9"));
    expect(posts.map(([path]) => path)).toEqual(["/api/engagement/companies/c-rwe/objectives", "/api/engagement/companies/c-rwe/contacts"]);
    expect(posts[0][1]).toMatchObject({ theme: "Nature", description: "Publish water use", target_date: "2027-12-31" });
    expect(posts[1][1]).toMatchObject({ engagement_id: "E9", title: "Call with IR" });
  });

  it("a kept draft of a topic that is closed by now starts on a new topic", async () => {
    signIn("analyst");
    stewardship = { ...stewardship, engagements: [engagement("E1", "Pay")] };
    const view = renderPage("stewardship");
    await press("Log contact");
    type("Title", "Kept draft");
    expect(field("Theme").value).toBe("E1");
    view.unmount();
    stewardship = { ...stewardship, engagements: [] };
    renderPage("stewardship");
    await press("Log contact");
    expect((await screen.findByLabelText<HTMLSelectElement>("Theme")).value).toBe("new");
    expect(screen.getByLabelText("New theme")).toBeTruthy();
  });

  it("documents an escalation: stages at or below the current one are disabled, the items show their forecast, and it is recorded on the topic", async () => {
    signIn("analyst");
    stewardship = {
      programmes: [], contacts: [],
      engagements: [engagement("E1", "Pay", { escalation_stage: "escalation_to_chair", lead: "M. Test", objectives: [{ objective_id: "o1", description: "Tie pay", target_date: "2030-01-01", measured_by: null }] })],
    };
    company360 = {
      ...company360, next_meeting: { meeting_id: "m9", date: "2027-05-07", meeting_type: "Annual", cutoff: null, items: [
        { item_id: "i1", item_number: "1", description: "Elect the chair", proponent: "issuer", expected: "for", because: "guidelines", reason: null, rule: null, recommendation: "for", engagement_ids: [] },
        { item_id: "i2", item_number: "2", description: "Approve pay", proponent: null, expected: null, because: null, reason: null, rule: null, recommendation: null, engagement_ids: [] },
        { item_id: "i3", item_number: "3", description: "Shareholder proposal", proponent: "Shareholder", expected: null, because: null, reason: null, rule: null, recommendation: null, engagement_ids: [] },
      ] },
    };
    renderPage("stewardship");
    await press("Document escalation");
    const stage = (name: string) => screen.getByRole<HTMLInputElement>("radio", { name });
    expect(["Stage 1\u2003Private Engagement", "Stage 3\u2003Escalation to Chair"].map((n) => stage(n).disabled)).toEqual([true, true]);
    expect(stage("Stage 4\u2003Vote Against Management").checked).toBe(true);
    expect(field("Steward owner").value).toBe("M. Test");
    expect(screen.getByText("ARP recommends a vote, it never casts one.")).toBeTruthy();
    expect(screen.getByText("No change.")).toBeTruthy();
    expect(screen.queryByLabelText(/Shareholder proposal/)).toBeNull(); // not the company's own item
    fireEvent.click(screen.getByLabelText("Item 1 Elect the chair"));
    fireEvent.click(screen.getByLabelText("Item 2 Approve pay"));
    expect(screen.getByText("Item 1 For → Against")).toBeTruthy();
    expect(screen.getByText("Item 2 Not evaluated yet → Against")).toBeTruthy();
    type("Documented rationale & evidence", "No plan for 2030");
    await press("Record escalation");
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0]).toEqual(["/api/engagement/desk/engagements/E1/escalate", { step: "vote_against_management", reason: "No plan for 2030", owner: "M. Test", meeting_id: "m9", against_item_ids: ["i1", "i2"] }]);
    await waitFor(() => expect(document.querySelector(".ctx-panel")).toBeNull());
  });

  it("an information talk, a topic at the last stage and a viewer have no Document escalation", async () => {
    signIn("analyst");
    stewardship = { programmes: [], contacts: [], engagements: [engagement("E1", "Pay", { purpose: "information" }), engagement("E2", "Water", { escalation_stage: "public_statement" })] };
    renderPage("stewardship");
    await screen.findByRole("article", { name: "Pay" });
    expect(screen.queryByRole("button", { name: "Document escalation" })).toBeNull();
  });

  it("acknowledges a gap with a reason, linked to an item of the next meeting", async () => {
    signIn("analyst");
    stewardship = { programmes: [], contacts: [], engagements: [engagement("E1", "Pay")] };
    company360 = {
      ...company360,
      next_meeting: { meeting_id: "m9", date: "2027-05-07", meeting_type: "Annual", cutoff: null, items: [
        { item_id: "i9", item_number: "9", description: "Climate report", proponent: "issuer", expected: null, because: null, reason: null, rule: null, recommendation: null, engagement_ids: [] },
      ] },
      votes: [{ item_id: "v1", meeting_id: "m1", date: "2026-05-07", meeting_type: "Annual", item_number: "1", description: "Approve pay", vote: "for", against_management: false, rationale: null, link: "gap", engagement_ids: ["E1"], gap_engagement_ids: ["E1"], gap_reason: "Promise overdue since 31 Dec 2025", reviewed: null }],
    };
    render(<QueryClientProvider client={createQueryClient()}><MemoryRouter initialEntries={["/companies/c-rwe/stewardship?view=timeline"]}><PanelHost show={() => undefined}><div id="main"><CompanyPage companyRef="c-rwe" tab="stewardship" /></div></PanelHost></MemoryRouter></QueryClientProvider>);
    fireEvent.click(await screen.findByRole("button", { name: /Approve pay/ }));
    await press("Acknowledge & link to 2027 AGM");
    expect(screen.queryByLabelText("Topic")).toBeNull(); // one topic only
    type("Link to 2027 AGM", "i9");
    type("Reason", "Plan was announced");
    await press("Save");
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0]).toEqual(["/api/engagement/companies/c-rwe/vote-gaps", { item_id: "v1", engagement_id: "E1", reason: "Plan was announced", next_item_id: "i9" }]);
  });
});

describe("Export on the Stewardship tab and on a contact (company-stewardship-page AC-42, AC-50, AC-68)", () => {
  let saved: string[];
  beforeEach(() => {
    saved = [];
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => undefined }));
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { saved.push(this.download); });
  });
  afterEach(() => { vi.restoreAllMocks(); });
  const tick = (label: string) => fireEvent.click(screen.getByLabelText(label));

  it("saves the page with the ticked parts in the chosen format; names stay out until ticked", async () => {
    signIn("analyst");
    renderPage("stewardship");
    fireEvent.click(await screen.findByRole("button", { name: "Export" }));
    tick("Votes with our reasons");
    tick("Excel");
    fireEvent.click(screen.getByRole("button", { name: "Download" }));
    await waitFor(() => expect(saved).toEqual(["RWE AG stewardship.xlsx"]));
    expect(posts).toEqual([["/api/engagement/companies/c-rwe/export", { format: "xlsx", parts: ["objectives", "interactions"] }]]);
  });

  it("needs one part besides the names", async () => {
    signIn("analyst");
    renderPage("stewardship");
    fireEvent.click(await screen.findByRole("button", { name: "Export" }));
    ["Objectives, steps and promises", "Interactions since 2024", "Votes with our reasons", "Names of contact persons"].forEach(tick);
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Download" }).disabled).toBe(true);
  });

  it("saves one contact as Word or PDF, without its notes, and a viewer has no button", async () => {
    signIn("analyst");
    const c = { contact_id: "a1", engagement_id: "E1", objective_id: null, theme: "Pay", simulated: false, date: "2026-09-24", kind: "call", title: "Call with IR", summary: null, with_whom: null, points: [], notes: "n" };
    stewardship = { ...stewardship, engagements: [{ engagement_id: "E1", company_id: "acme", theme: "Pay", open: true, steps: [], objectives: [], promises: [] }], contacts: [c] };
    const page = () => <QueryClientProvider client={createQueryClient()}><MemoryRouter><PanelHost show={() => undefined}><div id="main"><ContactPage companyRef="c-rwe" contactId="a1" /></div></PanelHost></MemoryRouter></QueryClientProvider>;
    const { unmount } = render(page());
    fireEvent.click(await screen.findByRole("button", { name: "Export" }));
    expect(screen.getAllByRole("radio")).toHaveLength(2);
    fireEvent.click(screen.getByRole("button", { name: "Download" }));
    await waitFor(() => expect(saved).toEqual(["RWE AG contact 2026-09-24.docx"]));
    expect(posts[0][1]).toEqual({ format: "docx", parts: ["points", "followed"], contact_id: "a1" });
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("button", { name: "Download" })).toBeNull();
    unmount();
    signIn("viewer");
    render(page());
    await screen.findByRole("heading", { name: "Call with IR" });
    expect(screen.queryByRole("button", { name: "Export" })).toBeNull();
  });
});

describe("the tabs (AC-27)", () => {
  it("Ledger: topics that open and close, documents with an upload, no tabs of its own", async () => {
    renderPage("ledger");
    expect(await screen.findByText("RWE annual report", { selector: "li span" })).toBeTruthy();
    expect(screen.getAllByRole("tab")).toHaveLength(5);
    expect(screen.getByText("no file stored")).toBeTruthy();
    expect(screen.getByLabelText("Upload a file for RWE annual report")).toBeTruthy();
    expect(nameCount()).toBe(1);
  });

  const engagement = (e: Record<string, unknown>) => ({
    engagement_id: "E1", company_id: "acme", theme: "Scope 3", open: true, simulated: false, lead: "M. Test", reason: null, started_at: "2026-02-01", step: "Contacted",
    steps: ["Goal set", "Contacted", "Acknowledged", "Promised", "Delivered"].map((name, i) => ({ name, date: i === 1 ? "2026-03-11" : null })),
    next_step: { text: "Call the chair", due: "2026-01-05" }, objectives: [{ objective_id: "o1", description: "Set a target", target_date: "2027-05-05", measured_by: "Published plan" }],
    promises: [{ commitment_id: "k1", text: "Plan in spring", made_at: "2026-09-24", due: "2099-03-31", contact_id: "a2" }],
    purpose: "change", escalation_stage: "private_engagement", escalation: [],
    commitments: [{ commitment_id: "k1", text: "Plan in spring", made_at: "2026-09-24", due: "2099-03-31", status: "open", contact_id: "a2" }], ...e,
  });
  const contactRow = (contact_id: string, c: Record<string, unknown>) => ({
    contact_id, engagement_id: "E1", objective_id: null, theme: "Scope 3", simulated: false, date: "2026-09-24", kind: "call", title: null, summary: null, with_whom: null, our_side: null,
    place: null, minutes: null, answered: true, notes: null, points: [], sent_text: null, step_before: null, step_after: null, logged_by: "m.test", file: null, ...c,
  });

  it("Stewardship: programmes, facts, goals, contacts and meetings in the order of the spec", async () => {
    signIn("analyst");
    const show = vi.fn();
    warRoom = { ...WARROOM, programmes: [{ programme_id: "climate", label: "Climate", status: "engaged", objective_count: 2 }, { programme_id: "nature", label: "Nature", status: "none", objective_count: 0 }, { programme_id: "social", label: "Social", status: "monitoring", objective_count: 0 }] };
    stewardship = {
      programmes: [{ programme_id: "climate", label: "Climate", covered: true }, { programme_id: "nature", label: "Nature", covered: false }],
      engagements: [engagement({})],
      contacts: [
        contactRow("a3", { date: "2099-01-01", kind: "meeting", title: "Planned" }),
        contactRow("a2", { title: "Call with IR", summary: "They plan it.", with_whom: "Jane Roe", step_after: "Promised" }),
        contactRow("a1", { date: "2023-05-01", kind: "letter", summary: "Sent a letter", with_whom: "Jane Roe", simulated: true }),
      ],
    };
    const item = (item_number: string, vote: string | null, against_management: boolean, proponent = "issuer", rationale: string | null = null) => ({ item_number, description: `Resolution ${item_number}`, proponent, management_recommendation: "FOR", vote, against_management, rationale });
    meetings = [
      { meeting_id: "m3", meeting_date: "2099-05-01T00:00:00Z", meeting_type: "Annual", source: "vds", items: [item("1", null, false)] },
      { meeting_id: "m2", meeting_date: "2026-05-20T00:00:00Z", meeting_type: "Annual", source: "vds", items: [item("1", "FOR", false), item("2", "AGAINST", true, "shareholder", "No target")] },
      { meeting_id: "m1", meeting_date: "2025-05-21T00:00:00Z", meeting_type: null, source: "npx_urth_demo", items: [] },
    ];
    renderPage("stewardship", show);
    const facts = () => within(document.querySelector<HTMLElement>(".key-figures")!);
    const fact = async (label: string) => { await screen.findByText("Planned engagement"); return facts().getByText(label, { selector: "dt" }).parentElement!.textContent; };
    expect(await fact("Portfolio weight")).toBe("Portfolio weight1.50%1 portfolio");
    expect(await fact("Lead steward")).toBe("Lead stewardM. Test");
    expect(await fact("Contacts")).toBe("Contacts3since 2023");
    expect(await fact("Financed emissions")).toBe("Financed emissionsNo value");
    expect(h2s()).toEqual(["Planned engagement", "Next shareholder meeting"]);
    expect(screen.getByText("No engagement planned.")).toBeTruthy();
    expect(screen.getByText("Agenda from open topics").nextElementSibling?.textContent).toBe("Set a target");

    const topic = screen.getByRole("article", { name: "Scope 3" });
    const row = (label: string) => within(topic).getByText(label, { selector: "dt" }).nextElementSibling!.textContent;
    expect(row("Goal")).toBe("Set a target");
    expect(row("Target date")).toBe("5 May 2027");
    expect(row("Measured by")).toBe("Published plan");
    expect(row("Next step")).toBe("Call the chair\u2003Late since 5 Jan 2026");
    expect(row("Escalation level")).toBe("Stage 1\u2003Private Engagement");
    expect(row("Escalation log")).toBe("No escalation.");
    const promise = within(topic).getByText("Plan in spring").closest("li")!;
    expect([...promise.children].map((c) => c.textContent)).toEqual(["24 Sep 2026", "Plan in spring", "Open, due 31 Mar 2099"]);
    expect(row("Contacts")).toContain("Call with IR");
    expect(within(topic).getByRole("link", { name: /Call with IR/ }).getAttribute("href")).toBe("#/companies/c-rwe/stewardship/a2");
    expect(topic.querySelector('[aria-current="step"]')?.textContent).toBe("Contacted11 Mar 2026");
    const line = screen.getByText("Nature", { selector: "h3" }).parentElement!;
    expect(line.textContent).toBe("NatureNo objective yet Set objective");
    expect(screen.getByRole("tab", { name: "Topics, targets & escalations (1)" })).toBeTruthy();

    // closed at first: the votes of every meeting, people, the holding, the VOICE assessments and the barriers of the sector
    const folds = [...document.querySelectorAll(".c3-folds > details")];
    expect(folds.map((d) => [d.hasAttribute("open"), d.querySelector("summary > b")?.textContent])).toEqual([
      [false, "All votes per shareholder meeting"], [false, "People"], [false, "Holding per portfolio"], [false, "VOICE assessments"], [false, "Sector barriers"],
    ]);
    expect([...folds[1].querySelectorAll("tbody td:first-child")].map((td) => td.textContent)).toEqual(["JRJane Roe"]);
    expect(folds[1].querySelector(".ui-avatar")?.getAttribute("aria-hidden")).toBe("true");
    // the card Programmes lists each programme of the war room whose state is not none (new-screens AC-44)
    const programmes = within(screen.getByRole("region", { name: "Programmes" }));
    expect(programmes.getAllByRole("listitem").map((li) => li.textContent)).toEqual(["Climate\u2003Engaged", "Social\u2003Monitoring"]);
    expect(programmes.getByRole("button", { name: "Stage gap briefing" })).toBeTruthy();
    const lines = [...folds[0].querySelectorAll("details")];
    expect(lines.map((d) => [d.open, d.querySelector("summary")?.textContent])).toEqual([
      [false, "1 May 2099Annual general meetingupcoming"], [true, "20 May 2026Annual general meeting1 of 2 against management"], [false, "21 May 2025Shareholder meeting, from the fund filing0 for"],
    ]);
    expect([...lines[1].querySelectorAll("h3")].map((h) => h.textContent)).toEqual(["We voted against management, 1", "Other items, 1"]);
    expect(within(lines[1]).getAllByRole("row")[1].textContent).toBe("2Resolution 2\u2003shareholder proposalNo targetforagainst");
    fireEvent.click(within(lines[1]).getByRole("button", { name: "Resolution 1" }));
    expect((await screen.findByText("Our reason", { selector: "dt" })).nextSibling?.textContent).toBe("No reason stored");

    expect(screen.queryByRole("button", { name: "Extract missing values" })).toBeNull();
    expect(screen.getByText(/Some entries are example data/)).toBeTruthy();
    expect(screen.queryByText(/Issuer 360/)).toBeNull(); // the page is the one place of the company (new-screens AC-67)
    expect(nameCount()).toBe(1);
  });

  it("Stewardship: when the programmes cannot be read, the page says so and the rest stays", async () => {
    signIn("analyst");
    warRoomFails = true;
    renderPage("stewardship", vi.fn());
    expect((await screen.findAllByRole("alert")).some((a) => a.textContent?.includes("The programmes and the briefing"))).toBe(true);
    expect(screen.getByText("Planned engagement")).toBeTruthy();
    expect(screen.queryByRole("region", { name: "Programmes" })).toBeNull();
  });

  const daysAgo = (n: number) => new Date(Date.now() - n * 864e5).toISOString().slice(0, 10);

  it("overdue promises and missed target dates open the topic's list and are counted in amber", async () => {
    stewardship = {
      programmes: [],
      engagements: [
        engagement({ engagement_id: "E2", theme: "Water", objectives: [], promises: [], commitments: [], next_step: null }),
        engagement({
          objectives: [{ objective_id: "o1", description: "Set a target for 2030", target_date: daysAgo(10), measured_by: "Published plan" }],
          promises: [{ commitment_id: "k1", text: "Plan in spring", made_at: "2026-09-24", due: daysAgo(5), contact_id: "a2" }],
          commitments: [{ commitment_id: "k1", text: "Plan in spring", made_at: "2026-09-24", due: daysAgo(5), status: "open", contact_id: "a2" }],
        }),
      ],
      contacts: [],
    };
    renderPage("stewardship");
    const topic = await screen.findByRole("article", { name: "Scope 3" });
    expect(screen.getAllByRole("article").map((a) => a.getAttribute("aria-label"))).toEqual(["Scope 3", "Water"]); // overdue first
    expect(within(topic).getByText("Missed by 10 days").className).toBe("st-late");
    expect(within(topic).getByText("Overdue 5 days").className).toBe("st-late");
    expect(screen.getByRole("tab", { name: /Topics, targets & escalations \(2\)2 overdue/ })).toBeTruthy();
  });

  const daysAhead = (n: number) => daysAgo(-n);
  const meetingItem = (item_id: string, more: Record<string, unknown> = {}) => ({
    item_id, item_number: item_id.slice(1), description: `Resolution ${item_id}`, proponent: "issuer", expected: null, because: null, reason: null, rule: null, recommendation: null, engagement_ids: [], ...more,
  });

  it("a meeting of the tracker that is missing leads the tab, with its date, title and the link to log it", async () => {
    stewardship = { programmes: [], engagements: [engagement({})], contacts: [] };
    company360 = { ...company360, tracker: { missing: [{ date: "2026-12-01", title: "Call with IR" }, { date: "2026-11-01", title: "Old call" }], upcoming: null } };
    renderPage("stewardship");
    const line = (await screen.findByText(/meetings are not in the Engagement Tracker/)).parentElement!;
    expect(line.textContent).toContain("2 meetings are not in the Engagement Tracker");
    expect(line.textContent).toContain("Call with IR");
    expect(line.querySelector("a")!.getAttribute("href")).toBe("#/stewardiq/tracker");
  });

  it("without a connection to the tracker the tab says nothing of it", async () => {
    stewardship = { programmes: [], engagements: [engagement({})], contacts: [] };
    renderPage("stewardship");
    await screen.findByText("Planned engagement");
    expect(screen.queryByText(/not in the Engagement Tracker/)).toBeNull();
    expect(screen.queryByText("Log now")).toBeNull();
  });

  it("the earliest coming meeting of the tracker is the planned engagement, with its people, time and link", async () => {
    stewardship = { programmes: [], engagements: [engagement({})], contacts: [] };
    company360 = {
      ...company360, planned: [{ engagement_id: "E1", date: daysAhead(5), text: "Set a target", with_whom: null }],
      tracker: { missing: [], upcoming: { date: daysAhead(1), time: `${daysAhead(1)}T13:00:00Z`, title: "Strategy call", people: ["Jane Roe"], web_link: "https://outlook.example/item" } },
    };
    renderPage("stewardship");
    await screen.findByText("Planned engagement");
    const planned = screen.getByRole("heading", { name: "Planned engagement" }).parentElement!;
    expect(planned.textContent).toContain("tomorrow");
    expect(planned.textContent).toContain("Strategy call");
    expect(planned.textContent).toContain("With Jane Roe");
    expect(planned.textContent).toContain(new Date(`${daysAhead(1)}T13:00:00Z`).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" }));
    expect(within(planned).getByText("Agenda from open topics").nextElementSibling?.textContent).toBe("Set a target");
    expect(within(planned).getByText("Open in Outlook").getAttribute("href")).toBe("https://outlook.example/item");
  });

  it("financed emissions below 1 kt are shown in tonnes, not as 0 kt", async () => {
    stewardship = { programmes: [], engagements: [engagement({})], contacts: [] };
    company360 = { ...company360, holding: { financed_t: 196, financed_share_pct: 0.1 } };
    renderPage("stewardship");
    await screen.findByText("Planned engagement");
    expect(within(document.querySelector<HTMLElement>(".key-figures")!).getByText("Financed emissions", { selector: "dt" }).parentElement!.textContent).toBe("Financed emissions196 t CO₂e0.1 % of total");
  });

  it("the facts, the planned engagement and the next shareholder meeting say what is expected and why", async () => {
    stewardship = { programmes: [], engagements: [engagement({})], contacts: [contactRow("a1", { date: "2024-03-01" }), contactRow("a2", {})] };
    company360 = {
      ...company360, holding: { financed_t: 1_200_000, financed_share_pct: 2.54 },
      planned: [{ engagement_id: "E1", date: daysAhead(3), text: "Set a target", with_whom: null }],
      next_meeting: {
        meeting_id: "m9", date: daysAhead(30), meeting_type: "Annual", cutoff: daysAhead(20),
        items: [
          meetingItem("i2"),
          meetingItem("i1", { expected: "against", because: "escalation", reason: "No plan", rule: "stewardship.engagement_escalation", recommendation: "for", engagement_ids: ["E1"] }),
          meetingItem("i3", { expected: "against", because: "escalation", reason: "No plan", rule: "stewardship.engagement_escalation", recommendation: "withhold", engagement_ids: ["E1"] }),
        ],
      },
    };
    renderPage("stewardship");
    const figure = async (label: string) => { await screen.findByText("Planned engagement"); return within(document.querySelector<HTMLElement>(".key-figures")!).getByText(label, { selector: "dt" }).parentElement!.textContent; };
    expect(await figure("Financed emissions")).toBe("Financed emissions1.2 Mt CO₂e2.5 % of total");
    expect(await figure("Contacts")).toBe("Contacts2since 2024");
    const planned = screen.getByRole("heading", { name: "Planned engagement" }).parentElement!;
    expect(planned.textContent).toContain("in 3 days");
    expect(planned.textContent).toContain("Set a target");
    const next = screen.getByRole("heading", { name: "Next shareholder meeting" }).parentElement!;
    expect(next.textContent).toContain("in 30 days");
    expect(next.textContent).toContain("Ballot cutoff");
    const items = [...next.querySelectorAll("li")].map((li) => li.textContent);
    expect(items).toEqual([ // those a topic touches or that are not "for" first, then by number
      "Item 1\u2003Resolution i1Against\u2003No plan\u2003Rule Engagement escalatedProxy Desk still recommends For.",
      "Item 2\u2003Resolution i2Not evaluated yet",
      "Item 3\u2003Resolution i3Against\u2003No plan\u2003Rule Engagement escalated",
    ]);
  });

  it("a check's reason and rule are written as the Proxy Desk names them", async () => {
    stewardship = { programmes: [], engagements: [engagement({})], contacts: [] };
    company360 = { ...company360, next_meeting: { meeting_id: "m9", date: daysAhead(30), meeting_type: "Annual", cutoff: null,
      items: [meetingItem("i1", { expected: "against", because: "guidelines", reason: "auditor_tenure_years 37 is above the limit 20", rule: "audit.auditor_tenure", recommendation: "against" })] } };
    renderPage("stewardship");
    const next = (await screen.findByRole("heading", { name: "Next shareholder meeting" })).parentElement!;
    expect(next.textContent).toContain("Years with the same auditor 37 is above the limit 20");
    expect(next.textContent).toContain("Rule Auditor tenure");
    expect(next.textContent).not.toContain("auditor_tenure");
  });

  it("a check's reason with an ordinary-word key is named as in the Proxy Desk", async () => {
    stewardship = { programmes: [], engagements: [engagement({})], contacts: [] };
    company360 = { ...company360, next_meeting: { meeting_id: "m9", date: daysAhead(30), meeting_type: "Annual", cutoff: null,
      items: [meetingItem("i1", { expected: "against", because: "guidelines", reason: "mandates 6 is above the limit 5", rule: "board.overboarding.non_executive", recommendation: "against" })] } };
    renderPage("stewardship");
    const next = (await screen.findByRole("heading", { name: "Next shareholder meeting" })).parentElement!;
    expect(next.textContent).toContain("Board seats, this company included 6 is above the limit 5");
  });

  it("a person's own reason of an escalation is shown as written, also when it uses a word that is a fact key", async () => {
    stewardship = { programmes: [], engagements: [engagement({})], contacts: [] };
    company360 = { ...company360, next_meeting: { meeting_id: "m9", date: daysAhead(30), meeting_type: "Annual", cutoff: null,
      items: [meetingItem("i1", { expected: "against", because: "escalation", reason: "Too many mandates for the chair", rule: "stewardship.engagement_escalation", recommendation: "for" })] } };
    renderPage("stewardship");
    const next = (await screen.findByRole("heading", { name: "Next shareholder meeting" })).parentElement!;
    expect(next.textContent).toContain("Too many mandates for the chair");
  });

  it("a person's own reason for a changed recommendation is shown as written, also when it uses a word that is a fact key", async () => {
    stewardship = { programmes: [], engagements: [engagement({})], contacts: [] };
    company360 = { ...company360, next_meeting: { meeting_id: "m9", date: daysAhead(30), meeting_type: "Annual", cutoff: null,
      items: [meetingItem("i1", { expected: "against", because: "guidelines", reason: "Too many mandates for the chair", rule: null, recommendation: "for" })] } };
    renderPage("stewardship");
    const next = (await screen.findByRole("heading", { name: "Next shareholder meeting" })).parentElement!;
    expect(next.textContent).toContain("Too many mandates for the chair");
  });

  it("the timeline counts votes and gaps, filters them and opens one event at a time", async () => {
    const vote = (item_id: string, link: string, more: Record<string, unknown> = {}) => ({
      item_id, meeting_id: "m1", date: "2026-05-07", meeting_type: "Annual", item_number: item_id.slice(1), description: `Resolution ${item_id}`, vote: "for", against_management: false, rationale: null,
      link, engagement_ids: [], gap_engagement_ids: [], gap_reason: null, reviewed: null, ...more,
    });
    stewardship = {
      programmes: [], contacts: [contactRow("a1", { date: "2026-09-24", title: "Call with IR" })],
      engagements: [engagement({ escalation_stage: "written_escalation_to_board", escalation: [{ step: "written_escalation_to_board", reason: "No reply since May", owner: "M. Test", agreed_with: null, meeting: null, at: "2026-06-01", by: null }] })],
    };
    company360 = {
      ...company360, votes: [
        vote("i1", "gap", { engagement_ids: ["E1"], gap_engagement_ids: ["E1"], gap_reason: "Promise overdue since 31 Dec 2025", rationale: "No target for 2030" }),
        vote("i2", "aligned", { engagement_ids: ["E1"], vote: "against", against_management: true }),
        ...["i3", "i4", "i5"].map((id) => vote(id, "standalone")),
      ],
    };
    render(<QueryClientProvider client={createQueryClient()}><MemoryRouter initialEntries={["/companies/c-rwe/stewardship?view=timeline"]}><PanelHost show={() => undefined}><div id="main"><CompanyPage companyRef="c-rwe" tab="stewardship" /></div></PanelHost></MemoryRouter></QueryClientProvider>);
    await screen.findByText("1 linked & aligned vote");
    expect(screen.getByText("1 engagement–vote gap")).toBeTruthy();
    expect(screen.getByText("3 standalone votes")).toBeTruthy();
    expect(screen.getByRole("tab", { name: /Engagement & voting timeline1 gap/ })).toBeTruthy();
    expect(screen.getByRole("tab", { name: /Engagement & voting timeline/ }).getAttribute("aria-selected")).toBe("true");
    const headlines = () => [...document.querySelectorAll(".c3-event .c3-headline")].map((h) => h.textContent);
    expect(headlines()).toEqual(["Call with IR", "Escalated: Written Escalation to BoardStage 2 of 6", "Resolution i1Voted forGap", "Resolution i2Voted against", "Voted with management on 3 other items"]);
    fireEvent.click(screen.getByRole("button", { name: "Gaps (1)" }));
    expect(headlines()).toEqual(["Resolution i1Voted forGap"]);
    fireEvent.click(screen.getByRole("button", { name: "Engagements & escalations" }));
    expect(headlines().some((h) => h?.startsWith("Resolution"))).toBe(false);
    expect(headlines()).toContain("Escalated: Written Escalation to BoardStage 2 of 6");
    fireEvent.click(screen.getByRole("button", { name: "AGM votes" }));
    fireEvent.click(screen.getByRole("button", { name: /Voted with management on 3 other items/ }));
    expect(screen.getByText(/Resolution i4/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Resolution i1/ }));
    expect(screen.queryByText(/Resolution i4/)).toBeNull(); // one event at a time
    const detail = within(document.querySelector<HTMLElement>(".c3-detail")!);
    expect(detail.getByText("No target for 2030")).toBeTruthy();
    expect(detail.getByText("Promise overdue since 31 Dec 2025")).toBeTruthy();
  });

  it("saves the Stage gap briefing as a file of the same text (new-screens AC-43)", async () => {
    signIn("analyst");
    const saved: { name: string; blob: Blob }[] = [];
    URL.createObjectURL = vi.fn((b: Blob) => { saved.push({ name: "", blob: b }); return "blob:brief"; });
    URL.revokeObjectURL = vi.fn();
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { saved[saved.length - 1].name = this.download; });
    renderPage("stewardship");
    fireEvent.click(await screen.findByRole("button", { name: "Stage gap briefing" }));
    await waitFor(() => expect(saved).toHaveLength(1));
    expect(saved[0].name).toBe("RWE AG briefing.md");
    expect(await saved[0].blob.text()).toBe("# Stage gap briefing\nRWE AG");
  });

  it("Stewardship without an engagement and a meeting says so", async () => {
    holdersReadable = false;
    company360 = { ...company360, holding: null };
    renderPage("stewardship");
    await screen.findByText("No open topic.");
    expect(within(document.querySelector<HTMLElement>(".key-figures")!).getByText("Contacts").parentElement?.textContent).toBe("ContactsNone yet");
    expect(screen.getByText("No open topic.")).toBeTruthy();
    expect(screen.getByText("No engagement planned.")).toBeTruthy();
    expect(screen.getByText("No shareholder meeting on file.")).toBeTruthy();
    expect(screen.queryByText("Portfolio weight")).toBeNull();
    expect(screen.queryByText("Financed emissions")).toBeNull();
    expect(screen.queryByText("Holding per portfolio")).toBeNull();
    expect(screen.getByText("Not in a programme.")).toBeTruthy();
  });

  it.each([
    ["its own objective", "o2", 2, "Second"], ["none when its objective is closed", "o9", 1, null], ["none when it could be either", null, 2, null], ["the only one", null, 1, "First"],
  ])("a contact shows %s", async (_, objective_id, count, shown) => {
    const objectives = ["First", "Second"].slice(0, count).map((description, i) => ({ objective_id: `o${i + 1}`, description, target_date: null, measured_by: null }));
    stewardship = { programmes: [], engagements: [engagement({ objectives })], contacts: [contactRow("a2", { title: "Call with IR", objective_id })] };
    render(<QueryClientProvider client={createQueryClient()}><MemoryRouter><PanelHost show={() => undefined}><div id="main"><ContactPage companyRef="c-rwe" contactId="a2" /></div></PanelHost></MemoryRouter></QueryClientProvider>);
    await screen.findByText("Written by");
    expect(screen.queryByText("Objective")?.nextElementSibling?.textContent ?? null).toBe(shown);
  });

  it("the timeline keeps its search field when a filter leaves few events, and a click opens one event", async () => {
    stewardship = { programmes: [], engagements: [engagement({})], contacts: Array.from({ length: 11 }, (_, i) => contactRow(`a${i}`, { title: `Contact ${i}`, kind: i ? "call" : "letter", notes: i ? null : "Full text of the letter." })) };
    window.history.pushState({}, "", "/?view=timeline");
    render(<QueryClientProvider client={createQueryClient()}><MemoryRouter initialEntries={["/companies/c-rwe/stewardship?view=timeline"]}><PanelHost show={() => undefined}><div id="main"><CompanyPage companyRef="c-rwe" tab="stewardship" /></div></PanelHost></MemoryRouter></QueryClientProvider>);
    fireEvent.click(await screen.findByRole("button", { name: "Engagements & escalations" }));
    expect(document.querySelectorAll(".c3-event")).toHaveLength(11);
    fireEvent.change(screen.getByRole("searchbox", { name: "Search the timeline" }), { target: { value: "full text" } });
    expect(document.querySelectorAll(".c3-event")).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: /Contact 0/ }));
    expect(screen.getByText("Open contact").getAttribute("href")).toBe("#/companies/c-rwe/stewardship/a0");
    window.history.pushState({}, "", "/");
  });

  it("a contact's page shows everything stored on it, and nothing that is not", async () => {
    stewardship = {
      programmes: [], engagements: [engagement({})],
      contacts: [
        contactRow("a2", { title: "Call with IR", notes: "First line\nSecond line", points: [{ question: "Q1", answer: "A1" }, { question: "Q2", answer: null }], step_before: "Contacted", step_after: "Promised", minutes: 40 }),
        contactRow("a1", { date: "2026-05-20", kind: "shareholder_meeting", summary: "We spoke", sent_text: "Dear shareholders" }),
      ],
    };
    meetings = [{ ...AGM, meeting_date: "2026-05-20T00:00:00Z" }];
    const page = (id: string) => <QueryClientProvider client={createQueryClient()}><MemoryRouter><PanelHost show={() => undefined}><div id="main"><ContactPage companyRef="c-rwe" contactId={id} /></div></PanelHost></MemoryRouter></QueryClientProvider>;
    const { rerender } = render(page("a2"));
    await screen.findByRole("heading", { name: "Call with IR" });
    expect(h2s()).toEqual(["Call with IR", "Points discussed", "Notes", "What followed"]);
    expect(document.querySelector(".st-text")?.textContent).toBe("First line\nSecond line");
    expect(screen.getByRole("row", { name: "Q2 Not answered" })).toBeTruthy();
    expect(screen.getByText("Contacted, now Promised")).toBeTruthy();
    expect(screen.getByText("Plan in spring. Due 31 Mar 2099")).toBeTruthy();
    expect(screen.getByText("40 minutes")).toBeTruthy();
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Later" }).disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Earlier" }));
    expect(window.location.hash).toBe("#/companies/c-rwe/stewardship/a1");
    rerender(page("a1"));
    await screen.findByRole("heading", { name: "We spoke" });
    expect(h2s()).toEqual(["We spoke", "Our statement", "How we voted", "What followed"]);
    expect(screen.getByText("1 other item")).toBeTruthy();
    rerender(page("nope"));
    expect(await screen.findByText(/Contact not found/)).toBeTruthy();
    window.location.hash = "";
  });
});

describe("Transition (AC-27, AC-28)", () => {
  it("AC-28: 64 indicators under four pillars, 3 barriers of the sector, and a click opens the Source tab", async () => {
    const show = vi.fn();
    renderPage("transition", show);
    await screen.findByRole("heading", { level: 1 });
    await screen.findByRole("heading", { level: 3, name: "Target" });
    expect(h2s()).toEqual(["Indicators", "Sector barriers"]);
    expect([...document.querySelectorAll("#main h3")].map((h) => h.textContent)).toEqual(["Target", "Governance", "Strategy", "Tracking"]);
    const barriers = await screen.findByRole("table", { name: "How feasible the transition is in each region" });
    const tables = screen.getAllByRole("table");
    expect(tables).toHaveLength(5);
    expect(tables.slice(0, 4).flatMap((t) => within(t).getAllByRole("row").slice(1))).toHaveLength(64);
    expect(within(barriers).getAllByRole("row").slice(1)).toHaveLength(3);
    expect(within(barriers).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Criterion", "Pillar", "European Union", "United States", "Status"]);
    expect(within(barriers).getAllByRole("row")[1].textContent).toContain("H");
    await waitFor(() => expect(screen.getAllByText("p. 12")).toHaveLength(1)); // the evidence audit named a page for indicator 1
    fireEvent.click(within(tables[0]).getAllByRole("row")[1]);
    expect(show).toHaveBeenCalledWith("source");
    const panel = await screen.findByRole("complementary", { name: "Context" });
    expect(within(panel).getByRole("heading", { name: "Question 0.0" })).toBeTruthy();
    expect(nameCount()).toBe(1);
  });

  it("a value with no recorded page still opens the Source tab, and says there is none", async () => {
    const show = vi.fn();
    renderPage("transition", show);
    await screen.findByRole("heading", { level: 3, name: "Target" });
    fireEvent.click(within(screen.getAllByRole("table")[0]).getAllByRole("row")[2]);
    expect(show).toHaveBeenCalledWith("source");
    expect(await screen.findByText("No source page is recorded for this value.")).toBeTruthy();
  });

  it("tries the next project when the newest has no assessment of the company, and says so when none has", async () => {
    projects = [{ project_id: "climate_transition" }, { project_id: "prj_new" }];
    renderPage("transition");
    await screen.findByRole("heading", { level: 3, name: "Target" });
    const detailCalls = calls.filter((c) => c.endsWith("/detail"));
    expect(detailCalls[0]).toContain("prj_new"); // newest first
    cleanup();
    detailStatus = 404;
    renderPage("transition");
    expect((await screen.findAllByText("No transition assessment yet.")).length).toBe(2);
    expect(h2s()).toEqual(["Indicators", "Sector barriers"]);
  });

  it("keeps the older plan alignment under the indicators as an h3, and shows nothing for a company the API does not know", async () => {
    plan = { in_scope: false, reason: "no benchmark for the sector", sector: null, benchmarks_version: "1", capex: null };
    renderPage("transition");
    expect(await screen.findByRole("heading", { level: 3, name: "Plan alignment" })).toBeTruthy();
    expect(screen.getByText("Not in scope: no benchmark for the sector")).toBeTruthy();
    expect(h2s()).toEqual(["Indicators", "Sector barriers"]);
  });

  it("says when the sector has no barriers", async () => {
    vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL) => {
      const p = new URL(urlOf(input), "http://localhost").pathname;
      if (p.endsWith("/ledger")) return json({ head: HEAD, tab: "profile", content: {} });
      if (p === "/api/transition-projects") return json(projects);
      if (p.endsWith("/detail")) return json({ ...DETAIL, sector: "Cement" });
      if (p.endsWith("/barriers/matrix")) return json(MATRIX);
      return json({ detail: "x" }, 404);
    }));
    renderPage("transition");
    expect(await screen.findByText("No sector barriers for this sector.")).toBeTruthy();
  });
});

describe("filings with SEC (spec sec-filings, slice 2)", () => {
  const filing = (accession: string, form: string, kind: string, filed_at: string, items = "") => ({ accession, form, kind, filed_at, report_date: "2026-01-25", items, url: `https://www.sec.gov/${accession}` });
  const BUSINESS = "Item 1. Business\nOur Company\nNVIDIA pioneered accelerated computing. Graphics came first. It now sells whole data centers to cloud providers, to makers of models and to governments around the world.\n12\n | $ | 2026 | $ | 2025\n--- | ---\nGraphics | $ | 22.5 | % | $ | 17 | %\nWe sell graphics to many.";
  beforeEach(() => {
    secNumber = true;
    storedFilings = {
      as_of: "2026-12-27", since: "2024-01-01", vote_on_pay: { accession: "a2", support_pct: 91.26, votes_for: 9126, votes_against: 874 },
      filings: [filing("a1", "10-Q", "interim", "2026-08-26"), filing("a2", "8-K", "event", "2026-06-30", "5.07,9.01"), filing("a3", "10-K", "annual", "2026-02-25")],
    };
    report = { filing: filing("a3", "10-K", "annual", "2026-02-25"), sections: [
      { name: "business", text: BUSINESS, status: "found", characters: 48000 }, { name: "risk_factors", text: "Demand may fall.", status: "found", characters: 610 },
      { name: "legal_proceedings", text: "", status: "not_found", characters: 0 }, { name: "management_discussion", text: "Revenue rose.", status: "found", characters: 100 }] };
  });
  const open = (query = "") => render(
    <QueryClientProvider client={createQueryClient()}><MemoryRouter initialEntries={[`/companies/c-rwe/filings${query}`]}><PanelHost show={() => undefined}><div id="main"><CompanyPage companyRef="c-rwe" tab="filings" /></div></PanelHost></MemoryRouter></QueryClientProvider>);

  it("the annual report opens at Business, with its source and a search through the section", async () => {
    open();
    const text = await screen.findByRole("region", { name: "Section text" });
    expect(within(text).getByText("Our Company").tagName).toBe("H3");
    expect(screen.getByRole("heading", { level: 2, name: "Business" }).classList.contains("visually-hidden")).toBe(true); // ten-small-ux-findings AC-55: 1 company, 2 section, 3 the text
    expect(within(text).queryByText("12")).toBeNull(); // a page number
    expect([...text.querySelectorAll("tr")].map((r) => [...r.children].map((c) => c.textContent))).toEqual([["", "$2026", "$2025"], ["Graphics", "$22.5%", "$17%"]]);
    expect(screen.getByText(/10-K of 25 Feb 2026, year to 25 Jan 2026/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open at SEC" }).getAttribute("href")).toBe("https://www.sec.gov/a3");
    const search = screen.getByLabelText("Search in this section");
    fireEvent.change(search, { target: { value: "graphics" } });
    expect(await screen.findByText("1 of 3")).toBeTruthy();
    for (const place of ["2 of 3", "3 of 3", "1 of 3"]) {
      fireEvent.click(screen.getByRole("button", { name: "Next" }));
      expect(await screen.findByText(place)).toBeTruthy();
    }
    fireEvent.change(search, { target: { value: "copper" } });
    expect(await screen.findByText("No match")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Next" })).toBeNull();
  });

  it("another section is read when it is chosen, and one the report does not have says so", async () => {
    open();
    fireEvent.click(await screen.findByRole("button", { name: /^Risk factors/ }));
    expect(await screen.findByText("Demand may fall.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /^Legal proceedings/ }));
    expect(await screen.findByText("This report has no section of its own for legal proceedings.")).toBeTruthy();
  });

  it("lists every filing in words, filters by kind and shows last year's vote on pay", async () => {
    open("?view=list");
    const list = await screen.findByRole("region", { name: "Filings" });
    const rows = () => [...list.querySelectorAll("tbody tr")].map((r) => [...r.children].slice(0, 3).map((c) => c.textContent));
    expect(rows()).toEqual([["26 Aug 2026", "10-Q", "Quarterly report"], ["30 Jun 2026", "8-K", "Shareholder votesVote on executive pay: 91.3% for"], ["25 Feb 2026", "10-K", "Annual report"]]);
    expect(screen.queryByRole("button", { name: /^Proxy/ })).toBeNull(); // no filing of this kind
    fireEvent.click(screen.getByRole("button", { name: "Annual reports 1" }));
    expect(rows().map((r) => r[1])).toEqual(["10-K"]);
    expect(screen.getByText("Since 1 Jan 2024. List of 27 Dec 2026.")).toBeTruthy();
  });

  it("says what is missing: no SEC number, nothing stored", async () => {
    secNumber = false;
    open();
    expect(await screen.findByRole("heading", { name: "No SEC filings" })).toBeTruthy();
    expect(calls.some((c) => c.includes("/sec/"))).toBe(false);
    cleanup();
    secNumber = true;
    storedFilings = { as_of: null, since: null, filings: [], vote_on_pay: null };
    report = { filing: null, sections: [] };
    open();
    expect(await screen.findByText("No annual report stored yet.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "All filings" }));
    expect(await screen.findByText("No filings stored yet.")).toBeTruthy();
  });

  it("the Overview takes the description from the report, and links the latest filings and the sections", async () => {
    renderPage("overview");
    expect(await screen.findByText("NVIDIA pioneered accelerated computing. Graphics came first. It now sells whole data centers to cloud providers, to makers of models and to governments around the world.")).toBeTruthy();
    expect(screen.getByText(/First paragraph of “Business”, 10-K of 25 Feb 2026/)).toBeTruthy();
    expect((await screen.findByRole("link", { name: "All 3" })).getAttribute("href")).toBe("#/companies/c-rwe/filings?view=list");
    expect(screen.getByRole("link", { name: "Risk factors" }).getAttribute("href")).toBe("#/companies/c-rwe/filings?section=risk_factors");
    expect(screen.queryByRole("link", { name: "Legal proceedings" })).toBeNull();
  });

  it("the Overview says when SEC data cannot be read", async () => {
    failing = /c-rwe\/sec\//;
    renderPage("overview");
    expect(await screen.findByText("The description could not be loaded.")).toBeTruthy();
    expect(screen.getByText("The filings could not be loaded.")).toBeTruthy();
  });

  it("the financials open to all figures of the statements and close again", async () => {
    statements = { years: [2024, 2025], series: { revenue: [value(1, 26000), value(2, 28000)], income_tax: [value(3, 189), value(4, 4060)], eps_diluted: [null, { ...value(8, 2.5), unit: "USD per share" }], diluted_shares: [null, { ...value(9, 24514), unit: "million shares" }] } };
    renderPage("overview");
    fireEvent.click(await screen.findByRole("button", { name: "Show all 26 figures" }));
    const line = (name: string) => [...screen.getByRole("rowheader", { name }).parentElement!.children].map((c) => c.textContent);
    expect(line("Revenue")).toEqual(["Revenue", "26.0 bn", "28.0 bn"]); // the head of the table names the currency
    expect(line("Income tax")).toEqual(["Income tax", "0.19 bn", "4.06 bn"]); // one unit in a row
    expect(line("Diluted earnings per share")).toEqual(["Diluted earnings per share", "—", "2.50"]);
    expect(line("Diluted shares")).toEqual(["Diluted shares", "—", "24.51 bn"]);
    expect(line("Goodwill")).toEqual(["Goodwill", "—", "—"]);
    expect(screen.getAllByRole("rowheader")).toHaveLength(30); // 26 figures in 4 groups
    fireEvent.click(screen.getByRole("button", { name: "Show main figures" }));
    expect(screen.queryByRole("rowheader", { name: "Goodwill" })).toBeNull();
  });

  it("puts forms, lengths and text into words", () => {
    expect([reportText({ form: "8-K", items: "9.01" }), reportText({ form: "10-K/A", items: "" }), reportText({ form: "XYZ", items: "" })]).toEqual(["Exhibits only", "Annual report, amended", "XYZ"]);
    expect([wordsText(300), wordsText(48000)]).toEqual(["under 100 words", "7,900 words"]);
    expect(cutAtMatches("Gross\nMargin (a+b)", "gross margin (a+")).toEqual(["", "Gross\nMargin (a+", "b)"]);
    expect(cutAtMatches("a b", "a")).toEqual(["a b"]);
    expect(evenRows([["a", "b"], ["c"], ["d", "e", "f"]])).toEqual([["", "a", "b"], ["c"], ["d", "e", "f"]]);
    expect(blocksOf("## Trends\nIt rose.")).toEqual([{ kind: "heading", text: "Trends" }, { kind: "text", text: "It rose." }]);
    expect(blocksOf("We make cereal and snacks,\npet food (dry and wet) in\n(among others) Ohio.\nItem 2").map((b) => b.kind)).toEqual(["text", "heading"]); // broken where the page was
    expect(firstParagraph("Item 1\nSee note.")).toBeUndefined();
    const says = (start: string) => `${start} ${"and so on ".repeat(20)}`.trim();
    expect(firstParagraph([says("This report contains forward-looking statements"), says("In this document “we” refers to Alpha"), says("• a point"), says("Item 1. Business"), says("pursuant to which Alpha paid"), says("We sell steel")].join(".\n"))).toBe(`${says("We sell steel")}`);
    expect(sharesText(1.5e7)).toBe("15.0 m");
  });
});
