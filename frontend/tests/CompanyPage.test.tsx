// The company page (spec research-workbench, slice 3): key figures, four tabs, Transition indicators and barriers, Stewardship; stubbed API.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { createQueryClient } from "../src/lib/queryClient";
import { PanelHost } from "./PanelHost";
import { CompanyPage } from "../src/features/data_hub/companies/CompanyPage";
import { companyTabOf, type CompanyTab } from "../src/features/data_hub/companies/companyTabs";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const urlOf = (i: RequestInfo | URL) => (typeof i === "string" ? i : i instanceof URL ? i.toString() : i.url);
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

let calls: string[] = [];
let projects: unknown[] = [{ project_id: "climate_transition" }];
let detailStatus = 200;
let providerless = false; // the demo pack: no Trends, only Argus values on the Transition tab
let plan: unknown = null; // the company's older plan-alignment answer; null is a 404
beforeEach(() => {
  calls = [];
  projects = [{ project_id: "climate_transition" }];
  detailStatus = 200;
  providerless = false;
  plan = null;
  Element.prototype.scrollIntoView = vi.fn();
  vi.stubGlobal("matchMedia", (query: string) => ({ matches: false, media: query, addEventListener() {}, removeEventListener() {} }));
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL) => {
    const url = new URL(urlOf(input), "http://localhost");
    calls.push(url.pathname + url.search);
    const p = url.pathname;
    if (p.endsWith("/ledger")) {
      const tab = url.searchParams.get("tab") ?? "profile";
      const content: Record<string, unknown> = {
        profile: { risks: [], risk_count: 0, concentration: { top_segment: null } },
        trends: { years: [2024, 2025], cagr_pct: null, series: { revenue: [{ fact_id: 1, field_id: "r", label: "Revenue", fy: 2024, value: 26000, unit: "USD million", marks: [] }, { fact_id: 2, field_id: "r", label: "Revenue", fy: 2025, value: 28000, unit: "USD million", marks: [] }], capex: [null, { fact_id: 3, field_id: "c", label: "Capex", fy: 2025, value: 5300, unit: "USD million", marks: [] }] } },
        holdings: { holders: [{ kind: "portfolio", holder_id: "pf_1", weight_pct: 1.5, as_of_date: "2026-11-30" }], holders_available: true },
        stewardship: { engagements: [{ engagement_id: "E1", status: "open", theme: "Coal exit" }, { engagement_id: "E2", status: "closed", theme: "Old" }], votes: [] },
        sources: { documents: [{ doc_id: "d1", doc_type: "10-K", title: "RWE annual report", published_at: "2026-03-10" }], runs: [], provider_loads: [], argus_ledger: null },
      };
      if (providerless) {
        const row = (fact_id: number, fy: number, value: number) => ({ fact_id, field_id: "tp_capex", label: "Total capex", fy, value, unit: "USD million", marks: [] });
        content.trends = { years: [], cagr_pct: null, series: { revenue: [], capex: [], rnd: [] } };
        content.transition = { rows: [row(7, 2025, 3422), row(8, 2024, 3173), { ...row(9, 2025, 1), field_id: "tp_flag", label: "New blast furnace", value: true }] };
      }
      return json({ head: HEAD, tab, content: content[tab] ?? {} });
    }
    if (p === "/api/ratings/by-company/isin_DE0007037129") return json([{ rating_id: "rt1", name: "Transition rating", version: 2, letter: "BB", score: 55, provisional: false }]);
    if (p === "/api/portfolio/groups") return json([{ group_id: "g2", name: "Utilities watch", kind: "companies", members: ["c-rwe"] }]);
    if (p === "/api/documents/c-rwe") return json({ documents: [] });
    if (p === "/api/companies/c-rwe/transition") return plan ? json(plan) : json({ detail: "unknown" }, 404);
    if (p === "/api/transition-projects") return json(projects);
    if (p.endsWith("/companies/isin_DE0007037129/detail")) return detailStatus === 200 ? json(DETAIL) : json({ detail: "no inputs" }, 404);
    if (p.endsWith("/barriers/matrix")) return json(MATRIX);
    if (p.endsWith("/evidence-audit")) return json({ indicators: [{ id: "ind_0_0", evidence: { quote: "We will exit coal by 2030.", page: 12, doc_id: "d1", title: "RWE annual report", doc_type: "10-K", company_id: "c-rwe", filename: null, source_url: "https://sec.example/rwe.pdf" } }] });
    if (p === "/api/stewardship/issuers/c-rwe/warroom") return json(WARROOM);
    if (p === "/api/stewardship/issuers/c-rwe/history") return json({ items: [] });
    if (p === "/api/voting/meetings" || p.startsWith("/api/stewardship/voting")) return json([]);
    return json({ detail: "unexpected " + p }, 500);
  }));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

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

describe("the company page header (AC-25, AC-26)", () => {
  it("AC-25: the name is the h1, the key figures read Revenue, Capex, Capex %, R&D %, Rating, and the tabs are the four routes", async () => {
    renderPage("overview");
    expect(await screen.findByRole("heading", { level: 1, name: "RWE AG" })).toBeTruthy();
    expect([...document.querySelectorAll(".key-figures dt")].map((d) => d.textContent)).toEqual(["Revenue", "Capex", "Capex %", "R&D %", "Rating"]);
    await waitFor(() => expect(document.querySelectorAll(".key-figures dd")[4].textContent).toBe("BB"));
    expect(document.querySelectorAll(".key-figures dd")[0].textContent).toBe("28.0 USD bn");
    expect(document.querySelectorAll(".key-figures dd")[0].getAttribute("title")).toBe("28,000 USD million");
    expect(document.querySelectorAll(".key-figures dd")[3].textContent).toBe("—"); // no R&D: a dash, and no Source link
    const tabs = screen.getAllByRole("tab");
    expect(tabs.map((t) => t.textContent)).toEqual(["Overview", "Data and documents", "Transition", "Stewardship"]);
    expect(tabs.map((t) => t.getAttribute("href"))).toEqual(["#/companies/c-rwe/overview", "#/companies/c-rwe/data", "#/companies/c-rwe/transition", "#/companies/c-rwe/stewardship"]);
    expect(tabs.filter((t) => t.getAttribute("aria-selected") === "true").map((t) => t.textContent)).toEqual(["Overview"]);
  });

  it("without Trends the Overview's Values are the Transition numbers, latest first, and the Data tab opens on Transition", async () => {
    providerless = true;
    renderPage("overview");
    expect(await screen.findByText("3.42 USD bn")).toBeTruthy();
    const rows = [...document.querySelectorAll("#main .co-table tbody tr")].map((r) => r.textContent);
    expect(rows).toHaveLength(1); // the yes/no row is not a number
    expect(rows[0]).toContain("Total capex");
    expect(rows[0]).toContain("FY2025");
    cleanup();
    renderPage("data");
    await waitFor(() => expect(within(screen.getByRole("group", { name: "Ledger section" })).getByRole("button", { name: "Transition" }).getAttribute("aria-pressed")).toBe("true"));
  });

  it("AC-26: a figure's Source link opens the filing in the panel's Source tab", async () => {
    const show = vi.fn();
    renderPage("overview", show);
    await screen.findByRole("heading", { level: 1 });
    const sources = screen.getAllByRole("link", { name: "Source" });
    expect(sources).toHaveLength(3); // Revenue, Capex, Capex %: not R&D %, which has no value
    fireEvent.click(sources[0]);
    expect(show).toHaveBeenCalledWith("source");
    const panel = await screen.findByRole("complementary", { name: "Context" });
    expect(within(panel).getByRole("heading", { name: "10-K FY2025" })).toBeTruthy();
    expect(await within(panel).findByRole("link", { name: /Open the filing/ })).toBeTruthy();
  });

  it("opens the overview for a missing or unknown tab", () => {
    expect([companyTabOf(undefined), companyTabOf("nope"), companyTabOf("data")]).toEqual(["overview", "overview", "data"]);
  });

  it("says so when the company is not found", async () => {
    vi.stubGlobal("fetch", vi.fn().mockImplementation(async () => json({ detail: "Company not found" }, 404)));
    renderPage("overview");
    expect((await screen.findByRole("alert")).textContent).toContain("Company not found.");
  });
});

describe("the four tabs (AC-27)", () => {
  it("Overview: Values, Ratings, Notes, Connections; a sparkline where the ledger has two years; the name once", async () => {
    renderPage("overview");
    await screen.findByRole("heading", { level: 1 });
    await screen.findByRole("link", { name: "Transition rating" });
    expect(h2s()).toEqual(["Values", "Ratings", "Notes", "Connections"]);
    const values = await screen.findByRole("table", { name: "Values" });
    const rows = within(values).getAllByRole("row").slice(1);
    expect(rows.map((r) => r.querySelector("td")!.textContent)).toEqual(["Revenue", "Capex"]);
    expect(rows[0].querySelector("svg")).toBeTruthy();
    expect(rows[1].querySelector("svg")).toBeNull(); // one year only
    expect(rows[0].textContent).toContain("28.0 USD bn");
    expect(screen.getByRole("link", { name: "Transition rating" }).getAttribute("href")).toBe("#/argus/ratings/rt1/v/2");
    await screen.findByText("pf_1");
    expect(screen.getByRole("link", { name: "Utilities watch" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Coal exit" })).toBeTruthy();
    expect(screen.queryByText("Old")).toBeNull(); // closed engagement
    expect(nameCount()).toBe(1);
  });

  it("Data and documents: Ledger with its ten tabs as chips, then Documents as plain lines", async () => {
    renderPage("data");
    await screen.findByRole("heading", { level: 1 });
    expect(await screen.findByText("RWE annual report")).toBeTruthy();
    expect(h2s()).toEqual(["Ledger", "Documents"]);
    const chips = within(screen.getByRole("group", { name: "Ledger section" })).getAllByRole("button");
    expect(chips).toHaveLength(10);
    expect(chips[0].getAttribute("aria-pressed")).toBe("true");
    expect(await screen.findByText("no file stored")).toBeTruthy();
    expect(screen.getByLabelText("Upload a file for RWE annual report")).toBeTruthy();
    expect(nameCount()).toBe(1);
  });

  it("Stewardship: the dossier's sections are h2, in the dossier's order, with no second name and an Open in ProxyBeacon link", async () => {
    renderPage("stewardship");
    await screen.findByRole("heading", { level: 1 });
    await screen.findByRole("heading", { level: 2, name: "Identifiers" });
    expect(h2s()).toEqual(["Identifiers", "Programmes", "Meetings and recommendations", "Engagements", "Engagement objectives", "Commitments", "VOICE assessments", "Sector barriers", "Votes filed", "Timeline"]);
    expect(screen.getByRole("link", { name: "Open in ProxyBeacon" }).getAttribute("href")).toBe("#/proxybeacon");
    expect(nameCount()).toBe(1);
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
    const barriers = await screen.findByRole("table", { name: "Sector barriers" });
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
