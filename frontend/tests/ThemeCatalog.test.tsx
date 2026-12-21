// Theme catalog slice 6 (spec theme-catalog): AC-36, AC-37, AC-39, AC-50, AC-51 against a stubbed API.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { api } from "../src/api/client";
import { createQueryClient } from "../src/lib/queryClient";
import { TaxonomyLibrary } from "../src/pages/TaxonomyLibrary";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const urlOf = (i: RequestInfo | URL) => (typeof i === "string" ? i : i instanceof URL ? i.toString() : i.url);

const candidate = (candidate_id: string, name: string, status: string, taxonomy_id: string | null, sources: number, tracked = false) => ({
  tracked, candidate_id, name, description: "", wikidata_id: null, status, taxonomy_id, merged_into: null, error: null, created_at: "2026-12-05T10:00:00Z",
  sources: Array.from({ length: sources }, (_, i) => ({ source: `S${i}`, url: "" })),
});
const CANDIDATES = [
  candidate("tc_1", "Hydrogen", "candidate", null, 2, true),
  candidate("tc_2", "Offshore wind", "drafted", "tax_wind", 1),
  candidate("tc_3", "Heat pumps", "drafted", "tax_heat", 3),
];
const GAPS = {
  uncovered: [{ sector: "Air transport (62)", nace2_codes: ["51"] }, { sector: "Fishing", nace2_codes: ["03"] }],
  covered: 161, total: 163,
};
const TRACKING = {
  periods: ["2026-W49"],
  themes: [{
    candidate_id: "tc_1", name: "Hydrogen", taxonomy_id: null, flag: "new", share: 0.4, baseline_share: 0, burst: 0, mention_count: 2, company_count: 2, activities: [], history: [],
  }],
};
const DETAIL = {
  candidate_id: "tc_1", name: "Hydrogen", flag: "new", period: "2026-W49",
  activities: [
    { activity_id: "a1", name: "Electrolyser manufacturing", flag: "new", share: 0.25, mention_count: 1 },
    { activity_id: "a2", name: "Green hydrogen production", flag: "steady", share: 0.15, mention_count: 1 },
  ],
  companies: [
    { company_id: "u1", company_uuid: "uuid-acme", name: "Acme", mention_count: 1, role: null, role_rationale: null, in_company_search: true, evidence: [] },
    { company_id: "u2", company_uuid: null, name: "Beta", mention_count: 1, role: null, role_rationale: null, in_company_search: false, evidence: [] },
  ],
  evidence: [
    { activity_id: "a1", content_hash: "h1", keyword: "electrolyser", published_at: null, snippet: "Acme ships electrolysers.", title: "Acme news", url: "https://news.example/acme" },
    { activity_id: "a2", content_hash: "h2", keyword: "green hydrogen", published_at: null, snippet: "Beta plans green hydrogen.", title: "Beta plans", url: "https://news.example/beta" },
  ],
};
const TAXONOMY = {
  taxonomy_id: "tax_wind", name: "Offshore wind", derivation_method: "manual", version: 1, status: "draft", ratified_by: null,
  source_notes: "From theme catalog tc_2", theme: { name: "Offshore wind", description: "", activities: [] },
};

beforeEach(() => {
  vi.spyOn(api, "listTaxonomies").mockResolvedValue({ taxonomies: [TAXONOMY] } as never);
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL) => {
    const url = new URL(urlOf(input), "http://localhost");
    if (url.pathname === "/api/theme-catalog/gaps") return json(GAPS);
    if (url.pathname === "/api/theme-tracking") return json(TRACKING);
    if (url.pathname === "/api/theme-tracking/themes/tc_1") return json(DETAIL);
    const status = url.searchParams.get("status");
    return json({ candidates: CANDIDATES.filter((c) => !status || c.status === status) });
  }));
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const renderCatalog = () => render(<QueryClientProvider client={createQueryClient()}><TaxonomyLibrary catalog /></QueryClientProvider>);

describe("theme catalog page", () => {
  it("AC-36: one row per candidate with name, status and source count", async () => {
    renderCatalog();
    const rows = await screen.findAllByRole("row");
    const cells = (r: HTMLElement) => ["Name", "Status", "Sources"].map((label) => r.querySelector(`td[data-label="${label}"]`)!.textContent);
    expect(rows.slice(1).map(cells)).toEqual([
      ["Hydrogen", "candidate", "2"],
      ["Offshore wind", "drafted", "1"],
      ["Heat pumps", "drafted", "3"],
    ]);
  });

  it("AC-37: the status filter keeps the drafted rows", async () => {
    renderCatalog();
    await screen.findByText("Hydrogen");
    fireEvent.change(screen.getByLabelText("Status"), { target: { value: "drafted" } });
    await waitFor(() => expect(screen.queryByText("Hydrogen")).toBeNull());
    expect(screen.getAllByRole("row")).toHaveLength(3);
  });

  it("AC-50: a drafted row links to its taxonomy, a candidate row has no link", async () => {
    renderCatalog();
    const wind = (await screen.findByText("Offshore wind")).closest("tr")!;
    expect(within(wind).getByRole("link").getAttribute("href")).toBe("#/taxonomy/open/tax_wind");
    expect(within(screen.getByText("Hydrogen").closest("tr")!).queryByRole("link")).toBeNull();
  });

  it("AC-51: one entry per uncovered sector with its NACE codes, then the covered line", async () => {
    renderCatalog();
    const list = await screen.findByRole("list", { name: "Uncovered sectors" });
    expect(Array.from(list.querySelectorAll("li")).map((li) => li.textContent)).toEqual(["Air transport (62) NACE 51", "Fishing NACE 03"]);
    expect(screen.getByText("161 of 163 sectors covered")).toBeTruthy();
  });
});

describe("theme tracking columns (spec theme-tracking, slice 4)", () => {
  const cellsOf = (row: HTMLElement) => ["Tracked", "Trend", "Share", "Companies"].map((label) => row.querySelector(`td[data-label="${label}"]`)!.textContent);

  it("AC-43: a tracked row shows yes, its trend, share and companies; an untracked row shows dashes", async () => {
    renderCatalog();
    expect(cellsOf((await screen.findByText("Hydrogen")).closest("tr")!)).toEqual(["yes", "new", "40.0%", "2"]);
    expect(cellsOf(screen.getByText("Offshore wind").closest("tr")!)).toEqual(["", "—", "—", "—"]);
  });

  it("AC-47: a tracked row without stored weeks shows yes and dashes, with no error", async () => {
    vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL) => {
      const path = new URL(urlOf(input), "http://localhost").pathname;
      if (path === "/api/theme-tracking") return json({ periods: [], themes: [] });
      return json(path.endsWith("/gaps") ? GAPS : { candidates: CANDIDATES });
    }));
    renderCatalog();
    expect(cellsOf((await screen.findByText("Hydrogen")).closest("tr")!)).toEqual(["yes", "—", "—", "—"]);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.queryByRole("button", { name: /^Details for/ })).toBeNull(); // the details endpoint answers 404 without matched texts
  });

  it("only a tracked row with matched texts has a Details button", async () => {
    vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL) => {
      const path = new URL(urlOf(input), "http://localhost").pathname;
      if (path === "/api/theme-tracking") return json({ periods: ["2026-W49"], themes: [TRACKING.themes[0], { ...TRACKING.themes[0], candidate_id: "tc_2", mention_count: 0 }] });
      return json(path.endsWith("/gaps") ? GAPS : { candidates: CANDIDATES });
    }));
    renderCatalog();
    await screen.findByText("Hydrogen");
    expect(screen.getAllByRole("button", { name: /^Details for/ }).map((b) => b.getAttribute("aria-label"))).toEqual(["Details for Hydrogen"]);
  });

  it("an evidence title is only a link when its url is http(s)", async () => {
    const evidence = [{ ...DETAIL.evidence[0], url: "javascript:alert(1)" }, DETAIL.evidence[1]]; // eslint-disable-line no-script-url
    vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL) => {
      const path = new URL(urlOf(input), "http://localhost").pathname;
      if (path === "/api/theme-tracking") return json(TRACKING);
      if (path.startsWith("/api/theme-tracking/themes/")) return json({ ...DETAIL, evidence });
      return json(path.endsWith("/gaps") ? GAPS : { candidates: CANDIDATES });
    }));
    renderCatalog();
    fireEvent.click(await screen.findByRole("button", { name: "Details for Hydrogen" }));
    await screen.findByText("Beta plans");
    expect(screen.queryByRole("link", { name: "Acme news" })).toBeNull();
    expect(screen.getByText(/Acme news/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Beta plans" })).toBeTruthy();
  });

  it("AC-44: Details expands activities, linked companies with roles, and linked evidence; a second click collapses", async () => {
    renderCatalog();
    const button = await screen.findByRole("button", { name: "Details for Hydrogen" });
    fireEvent.click(button);
    expect(button.getAttribute("aria-expanded")).toBe("true");
    await screen.findByText("Electrolyser manufacturing");
    expect(screen.getByText("Green hydrogen production")).toBeTruthy();
    const acme = screen.getByRole("link", { name: "Acme" });
    expect(acme.getAttribute("href")).toBe("#/companies/uuid-acme");
    expect(acme.parentElement!.textContent).toContain("no role · also in company search");
    expect(screen.queryByRole("link", { name: "Beta" })).toBeNull();
    expect(screen.getByText("Beta").textContent).toBe("Beta no role");
    expect(screen.getByRole("link", { name: "Acme news" }).getAttribute("href")).toBe("https://news.example/acme");
    expect(screen.getByRole("link", { name: "Beta plans" }).getAttribute("href")).toBe("https://news.example/beta");
    fireEvent.click(button);
    expect(screen.queryByText("Electrolyser manufacturing")).toBeNull();
  });

  it("says so while the details load, and when a company-less theme names none", async () => {
    renderCatalog();
    fireEvent.click(await screen.findByRole("button", { name: "Details for Hydrogen" }));
    expect(screen.getByText("Loading the details…")).toBeTruthy();
    await screen.findByText("Electrolyser manufacturing");
    cleanup();
    vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL) => {
      const path = new URL(urlOf(input), "http://localhost").pathname;
      if (path === "/api/theme-tracking") return json(TRACKING);
      if (path.startsWith("/api/theme-tracking/themes/")) return json({ ...DETAIL, companies: [] });
      return json(path.endsWith("/gaps") ? GAPS : { candidates: CANDIDATES });
    }));
    renderCatalog();
    fireEvent.click(await screen.findByRole("button", { name: "Details for Hydrogen" }));
    expect(await screen.findByText("No companies named yet.")).toBeTruthy();
  });

  it("shows an error when the details cannot be loaded", async () => {
    vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL) => {
      const path = new URL(urlOf(input), "http://localhost").pathname;
      if (path === "/api/theme-tracking") return json(TRACKING);
      if (path.startsWith("/api/theme-tracking/themes/")) return json({ detail: "boom" }, 500);
      return json(path.endsWith("/gaps") ? GAPS : { candidates: CANDIDATES });
    }));
    renderCatalog();
    fireEvent.click(await screen.findByRole("button", { name: "Details for Hydrogen" }));
    expect((await screen.findByText(/The details could not be loaded/)).textContent).toContain("boom");
  });

  it("says so while the tracking list loads, and when it fails the table still renders", async () => {
    renderCatalog();
    expect(screen.getByText("Loading the theme tracking…")).toBeTruthy();
    cleanup();
    vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL) => {
      const path = new URL(urlOf(input), "http://localhost").pathname;
      if (path === "/api/theme-tracking") return json({ detail: "boom" }, 500);
      return json(path.endsWith("/gaps") ? GAPS : { candidates: CANDIDATES });
    }));
    renderCatalog();
    expect((await screen.findByText(/The theme tracking could not be loaded/)).textContent).toContain("boom");
    expect(cellsOf(screen.getByText("Hydrogen").closest("tr")!)).toEqual(["yes", "—", "—", "—"]);
  });
});

describe("taxonomy library routes", () => {
  it("AC-39: the library list renders as before and the catalog is only a tab", async () => {
    render(<QueryClientProvider client={createQueryClient()}><TaxonomyLibrary /></QueryClientProvider>);
    expect(await screen.findByText("Offshore wind")).toBeTruthy();
    expect(screen.queryByText("Theme candidates")).toBeNull();
    expect(screen.getByRole("button", { name: "Theme catalog" })).toBeTruthy();
  });

  it("AC-50: a library row's name links to that taxonomy's stepper and the row does not expand", async () => {
    render(<QueryClientProvider client={createQueryClient()}><TaxonomyLibrary /></QueryClientProvider>);
    expect((await screen.findByRole("link", { name: "Offshore wind" })).getAttribute("href")).toBe("#/taxonomy/theme/tax_wind");
    expect(screen.queryByLabelText("Version notes")).toBeNull();
  });
});

describe("catalog states and tabs", () => {
  it("only a drafted row links to its taxonomy, and the link names the candidate", async () => {
    vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL) =>
      json(urlOf(input).includes("/gaps") ? { uncovered: [], covered: 0, total: 0 } : { candidates: [candidate("tc_9", "Old name", "merged", "tax_old", 1), CANDIDATES[1]] })));
    renderCatalog();
    expect((await screen.findByRole("link", { name: "Open taxonomy Offshore wind" })).getAttribute("href")).toBe("#/taxonomy/open/tax_wind");
    // the head's "R&D Lab" breadcrumb is a link too; only taxonomy links count here
    expect(screen.getAllByRole("link").filter((a) => a.getAttribute("href")?.startsWith("#/taxonomy/"))).toHaveLength(1);
  });

  it("says so while loading and when the catalog is empty", async () => {
    vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL) =>
      json(urlOf(input).includes("/gaps") ? { uncovered: [], covered: 0, total: 0 } : { candidates: [] })));
    renderCatalog();
    expect(screen.getByText("Loading the catalog…")).toBeTruthy();
    expect(screen.getByText("Loading the sector gaps…")).toBeTruthy();
    expect(await screen.findByText(/No candidates yet/)).toBeTruthy();
  });

  it("shows an error for each list that fails to load", async () => {
    vi.stubGlobal("fetch", vi.fn().mockImplementation(async () => json({ detail: "boom" }, 500)));
    renderCatalog();
    expect((await screen.findByText(/The catalog could not be loaded/)).textContent).toContain("boom");
    expect((await screen.findByText(/The sector gaps could not be loaded/)).textContent).toContain("boom");
  });

  it("the tabs move the address: each tab has its own #/taxonomy/<tab> address, the Library tab is #/taxonomy/library", async () => {
    window.location.hash = "#/taxonomy";
    const view = render(<QueryClientProvider client={createQueryClient()}><TaxonomyLibrary /></QueryClientProvider>);
    fireEvent.click(screen.getByRole("button", { name: "Theme catalog" }));
    expect(window.location.hash).toBe("#/taxonomy/catalog");
    expect(await screen.findByText("Theme candidates")).toBeTruthy();
    view.rerender(<QueryClientProvider client={createQueryClient()}><TaxonomyLibrary catalog /></QueryClientProvider>);
    fireEvent.click(screen.getByRole("button", { name: "Compare & merge" }));
    expect(window.location.hash).toBe("#/taxonomy/compare");
    expect(screen.queryByText("Theme candidates")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "New taxonomy" }));
    expect(window.location.hash).toBe("#/taxonomy/draft"); // #/taxonomy/new is New theme
  });

  it("#/taxonomy/draft opens the New taxonomy tab", async () => {
    window.location.hash = "#/taxonomy/draft";
    render(<QueryClientProvider client={createQueryClient()}><TaxonomyLibrary tab="draft" /></QueryClientProvider>);
    expect(await screen.findByRole("button", { name: "Draft & save taxonomy" })).toBeTruthy();
  });

  it("leaving the catalog address (Back) returns to the Library tab", async () => {
    const tree = (catalog: boolean) => <QueryClientProvider client={createQueryClient()}><TaxonomyLibrary catalog={catalog} /></QueryClientProvider>;
    const view = render(tree(true));
    expect(await screen.findByText("Theme candidates")).toBeTruthy();
    view.rerender(tree(false));
    await waitFor(() => expect(screen.queryByText("Theme candidates")).toBeNull());
    expect(screen.getByRole("button", { name: "Library" }).getAttribute("aria-pressed")).toBe("true");
  });
});
