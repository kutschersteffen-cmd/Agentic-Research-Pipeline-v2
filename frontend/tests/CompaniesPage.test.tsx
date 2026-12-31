// Companies (spec research-workbench, slice 3): the list page, its scopes, search, Filter and paging, and the list pane; stubbed API.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import { createQueryClient } from "../src/lib/queryClient";
import { CompaniesPage } from "../src/features/data_hub/companies/CompaniesPage";
import { CompaniesListPane } from "../src/features/data_hub/companies/CompaniesListPane";
import { bySector, filterRows, type CompanyRow } from "../src/features/data_hub/companies/companyRows";
import AppRoot, { AppEntry } from "../src/App";
import { typeAndPick } from "./pick";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const urlOf = (i: RequestInfo | URL) => (typeof i === "string" ? i : i instanceof URL ? i.toString() : i.url);

const money = (value: number) => ({ value, unit: "USD million", fy: 2025 });
const listRow = (n: number, name = `Company ${n}`) => ({
  id: `c-${n}`, name, ticker: `T${n}`, country: "Germany", sector: "Utilities", latest_filing: null,
  revenue: money(1000 + n), capex: null, rnd: null, capex_pct: 12.5, rnd_pct: null, top_segment: null,
});
const page = (from: number, count: number, total: number) => ({ total, rows: Array.from({ length: count }, (_, i) => listRow(from + i)), countries: ["Germany", "France"] });
const head = (id: string, name: string, sector: string) => ({ id, name, ticker: null, sector, country: "Germany", identifiers: [], parent: null, latest_filing: null, revenue: null, capex: null, rnd: null, capex_pct: null, rnd_pct: null });

let groups: unknown[] = [];
let calls: { method: string; path: string; search: URLSearchParams; body: unknown }[] = [];
let listAnswer: (q: URLSearchParams) => unknown;

beforeEach(() => {
  groups = [];
  calls = [];
  listAnswer = (q) => (q.get("q") === "RWE" ? page(1, 3, 3) : q.get("nace") === "D" ? page(1, 12, 12) : page(Number(q.get("offset") ?? 0) + 1, 100, 250));
  vi.stubGlobal("matchMedia", (query: string) => ({ matches: false, media: query, addEventListener() {}, removeEventListener() {} }));
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(urlOf(input), "http://localhost");
    const req = input instanceof Request ? input : null;
    const method = req?.method ?? init?.method ?? "GET";
    const body = req && method !== "GET" ? await req.clone().json() : init?.body ? JSON.parse(String(init.body)) : null;
    calls.push({ method, path: url.pathname, search: url.searchParams, body });
    if (url.pathname === "/api/company-list") return json(listAnswer(url.searchParams));
    if (url.pathname === "/api/portfolio/groups") return method === "POST" ? json({ ...body, group_id: "g1" }) : json(groups);
    if (url.pathname === "/api/portfolio/monitor") return json({ issuers: [{ company_id: "h-1", issuer_name: "Held One", sector: "Utilities", region: "EU" }] });
    const ledger = url.pathname.match(/^\/api\/companies\/([^/]+)\/ledger$/);
    if (ledger) return json({ head: head(ledger[1], ledger[1] === "c-1" ? "Alpha" : "Beta", ledger[1] === "c-1" ? "Utilities" : "Materials"), tab: "profile", content: {} });
    return json({ detail: "unexpected " + url.pathname }, 500);
  }));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const client = createQueryClient();
const renderPage = (path = "/companies") =>
  render(<QueryClientProvider client={createQueryClient()}><MemoryRouter initialEntries={[path]}><CompaniesPage /></MemoryRouter></QueryClientProvider>);
const listCalls = () => calls.filter((c) => c.path === "/api/company-list");
const rowsOf = () => within(screen.getByRole("table")).getAllByRole("row").slice(1);
void client;

describe("the company list (AC-21..24)", () => {
  it("AC-24: no coverage group: My coverage · 0, and All companies is selected", async () => {
    renderPage();
    expect(await screen.findByRole("radio", { name: "All companies · 250" })).toHaveProperty("checked", true);
    expect(screen.getByRole("radio", { name: "My coverage · 0" })).toHaveProperty("checked", false);
    expect(rowsOf()).toHaveLength(100);
    expect(listCalls()[0].search.get("offset")).toBe("0");
    expect(listCalls()[0].search.get("limit")).toBe("100");
    expect(screen.getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Company", "Sector", "Country", "Ticker", "Revenue", "Capex %"]); // no company has an R&D figure: no column
    expect(rowsOf()[0].textContent).toContain("1.00 USD bn");
    expect(rowsOf()[0].textContent).toContain("12.5%");
  });

  it("AC-21: search sends one request, 300 ms after the last keystroke", async () => {
    renderPage();
    await screen.findByRole("table");
    const box = screen.getByRole("searchbox", { name: "Search companies" });
    fireEvent.change(box, { target: { value: "R" } });
    fireEvent.change(box, { target: { value: "RW" } });
    fireEvent.change(box, { target: { value: "RWE" } });
    await waitFor(() => expect(rowsOf()).toHaveLength(3), { timeout: 2000 });
    expect(listCalls().filter((c) => c.search.get("q") === "RWE")).toHaveLength(1);
    expect(box.parentElement?.textContent).toMatch(/^[\d,]+ compan(y|ies)$/); // how many match, inside the field
    expect(listCalls().filter((c) => c.search.get("q") && c.search.get("q") !== "RWE")).toHaveLength(0);
  });

  it("nine-medium-ux-findings AC-14, AC-15: the search stands in the address after a pause and fills the field again from it", async () => {
    const Where = () => <output aria-label="address">{useLocation().search}</output>;
    const { unmount } = render(<QueryClientProvider client={createQueryClient()}><MemoryRouter initialEntries={["/companies?scope=all"]}><CompaniesPage /><Where /></MemoryRouter></QueryClientProvider>);
    await screen.findByRole("table");
    fireEvent.change(screen.getByRole("searchbox", { name: "Search companies" }), { target: { value: "RWE" } });
    await waitFor(() => expect(screen.getByLabelText("address").textContent).toBe("?scope=all&q=RWE"), { timeout: 2000 });
    unmount();
    renderPage("/companies?scope=all&q=RWE");
    expect((screen.getByRole("searchbox", { name: "Search companies" }) as HTMLInputElement).value).toBe("RWE");
    await waitFor(() => expect(rowsOf()).toHaveLength(3), { timeout: 2000 });
  });

  it("with no company loaded it names the next step; a search without a hit says so", async () => {
    listAnswer = () => page(0, 0, 0);
    renderPage("/companies?scope=all");
    expect(await screen.findByText("No companies loaded yet")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open Feeds" }).getAttribute("href")).toBe("#/feeds");
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "xyz" } });
    expect(screen.getByText("No company matches.")).toBeTruthy();
    expect(screen.queryByText("No companies loaded yet")).toBeNull();
  });

  it("does not call the list empty while a cleared search without a hit is read again", async () => {
    listAnswer = (q) => (q.get("q") ? page(0, 0, 0) : page(1, 3, 3));
    renderPage("/companies?scope=all");
    await screen.findByRole("table");
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "zzqq" } });
    await screen.findByText("No company matches.");
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "" } });
    expect(screen.queryByText("No companies loaded yet")).toBeNull();
    await screen.findByRole("table");
  });

  it("AC-22: reaching the end of the table asks for the next 100 rows, once", async () => {
    let reachEnd: () => void = () => undefined;
    vi.stubGlobal("IntersectionObserver", class {
      constructor(cb: (e: { isIntersecting: boolean }[]) => void) { reachEnd = () => cb([{ isIntersecting: true }]); }
      observe() {} unobserve() {} disconnect() {}
    });
    renderPage();
    await screen.findByRole("table");
    act(() => reachEnd());
    await waitFor(() => expect(rowsOf()).toHaveLength(200));
    expect(listCalls().filter((c) => c.search.get("offset") === "100")).toHaveLength(1);
  });

  it("sorts All companies on the server: A to Z, Z to A, then by revenue again", async () => { // shadcn-look AC-27 to AC-27c
    renderPage("/companies?scope=all");
    const head = await screen.findByRole("columnheader", { name: "Company" });
    expect(head.getAttribute("aria-sort")).toBe("none");
    const steps: [string | null, string | null, string][] = [["name", null, "ascending"], ["name", "true", "descending"], [null, null, "none"]];
    for (const [sort, desc, state] of steps) {
      fireEvent.click(within(screen.getByRole("table")).getByRole("button", { name: "Company" }));
      expect(screen.getByRole("columnheader", { name: "Company" }).getAttribute("aria-sort")).toBe(state);
      if (sort) await waitFor(() => expect([listCalls().at(-1)!.search.get("sort"), listCalls().at(-1)!.search.get("desc")]).toEqual([sort, desc]));
    }
  });

  it("AC-23: Filter by sector sends the letter, shows a chip, and × brings the 100 rows back", async () => {
    renderPage();
    await screen.findByRole("table");
    fireEvent.click(screen.getByRole("button", { name: "Filter" }));
    await typeAndPick(screen.getByLabelText("Sector"), "electr", "Electricity, gas, steam and air conditioning supply");
    await waitFor(() => expect(rowsOf()).toHaveLength(12));
    expect(listCalls().filter((c) => c.search.get("nace") === "D")).toHaveLength(1);
    expect(screen.getByText(/^Sector:/).textContent).toContain("Electricity");
    fireEvent.click(screen.getByRole("button", { name: /^Remove Sector/ }));
    await waitFor(() => expect(rowsOf()).toHaveLength(100));
    expect(screen.queryByText(/^Sector:/)).toBeNull();
  });

  it("My coverage is loaded whole from the group's ledger heads, and search runs on it without a request", async () => {
    groups = [{ group_id: "g1", name: "My coverage", kind: "companies", members: ["c-1", "c-2"] }];
    renderPage();
    expect(await screen.findByRole("radio", { name: "My coverage · 2" })).toHaveProperty("checked", true);
    await waitFor(() => expect(rowsOf()).toHaveLength(2));
    expect(listCalls()).toHaveLength(0);
    fireEvent.change(screen.getByRole("searchbox", { name: "Search companies" }), { target: { value: "alp" } });
    expect(rowsOf()).toHaveLength(1);
    expect(rowsOf()[0].textContent).toContain("Alpha");
  });

  it("Held lists the issuers the portfolios hold", async () => {
    renderPage("/companies?scope=held");
    expect(await screen.findByRole("radio", { name: "Held · 1" })).toHaveProperty("checked", true);
    expect(rowsOf()[0].textContent).toContain("Held One");
    expect(rowsOf()[0].querySelector("a")!.getAttribute("href")).toBe("#/companies/h-1");
  });

  it.each([["held", "Held One", "/api/portfolio/monitor"], ["coverage", "Alpha", "/api/portfolio/groups"]])("does not call %s empty while it is read, and its hidden line stands above the table", async (scope, name, slow) => {
    groups = [{ group_id: "g1", name: "My coverage", kind: "companies", members: ["c-1", "c-2"] }];
    const answer = globalThis.fetch;
    let come = () => {};
    const wait = new Promise<void>((done) => { come = done; });
    vi.stubGlobal("fetch", async (i: RequestInfo | URL, init?: RequestInit) => { if (urlOf(i).includes(slow)) await wait; return answer(i, init); });
    renderPage(`/companies?scope=${scope}`);
    expect((await screen.findByText("Loading…")).closest("[role=status]")).not.toBeNull();
    expect(screen.queryByText(/yet\.$/)).toBeNull();
    expect(screen.queryByText("0")).toBeNull();
    come();
    expect(await screen.findByText(name)).toBeTruthy();
    expect(screen.queryByText("Loading…")).toBeNull();
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: name } });
    if (scope === "held") return;
    const line = await screen.findByText(/hidden by filters/);
    expect(line.compareDocumentPosition(screen.getByRole("table")) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Show all" }));
    expect(rowsOf()).toHaveLength(2);
  });
  it("Held says so when the user has no holdings grant, instead of an empty table", async () => {
    vi.stubGlobal("fetch", vi.fn().mockImplementation(async () => json({ detail: "Requires role 'holdings_reader'" }, 403)));
    renderPage("/companies?scope=held");
    expect((await screen.findByRole("alert")).textContent).toContain("no access to holdings");
  });

  it("shows the API error", async () => {
    vi.stubGlobal("fetch", vi.fn().mockImplementation(async () => json({ detail: "boom" }, 500)));
    renderPage();
    expect((await screen.findByRole("alert")).textContent).toContain("boom");
  });
});

describe("the list pane (AC-24, AC-29)", () => {
  const renderPane = () => render(<QueryClientProvider client={createQueryClient()}><CompaniesListPane hash="#/companies" onPick={() => undefined} /></QueryClientProvider>);

  it("AC-29: without a coverage group it says so; Create sends the group once", async () => {
    renderPane();
    expect(await screen.findByText("No coverage group yet.")).toBeTruthy();
    groups = [{ group_id: "g1", name: "My coverage", kind: "companies", members: [] }];
    fireEvent.click(screen.getByRole("button", { name: "Create" }));
    await waitFor(() => expect(screen.queryByText("No coverage group yet.")).toBeNull());
    const posts = calls.filter((c) => c.method === "POST");
    expect(posts).toHaveLength(1);
    expect(posts[0].body).toEqual({ name: "My coverage", kind: "companies", members: [] });
  });

  it("lists All companies first with the total, My coverage by sector, and the other groups as Saved", async () => {
    groups = [
      { group_id: "g1", name: "My coverage", kind: "companies", members: ["c-1", "c-2"] },
      { group_id: "g2", name: "Watchlist", kind: "companies", members: [] },
      { group_id: "g3", name: "Funds", kind: "portfolios", members: [] },
    ];
    renderPane();
    await screen.findByRole("link", { name: "Alpha" });
    const links = screen.getAllByRole("link").map((a) => a.textContent);
    expect(links[0]).toContain("All companies");
    expect(screen.getByRole("link", { name: /All companies/ }).textContent).toContain("250");
    expect(links.slice(1)).toEqual(["Beta", "Alpha", "Watchlist"]); // Materials before Utilities, then Saved
    expect(screen.getByRole("link", { name: "Watchlist" }).getAttribute("href")).toBe("#/companies?group=g2");
    expect(screen.getByRole("link", { name: "Alpha" }).getAttribute("href")).toBe("#/companies/c-1");
  });
});

describe("rows and sectors", () => {
  const rows = (...r: Partial<CompanyRow>[]): CompanyRow[] => r.map((x, i) => ({ id: `${i}`, name: `N${i}`, ticker: null, sector: null, country: null, revenue: null, capexPct: null, rndPct: null, ...x }));
  it("filterRows searches name and ticker, and filters sector and country", () => {
    const all = rows({ name: "Linde", ticker: "LIN", sector: "Manufacturing", country: "IE" }, { name: "RWE", ticker: "RWE", sector: "Electricity, gas, steam and air conditioning supply", country: "DE" }, { name: "Zed" });
    expect(filterRows(all, { q: "lin", country: null, nace: null }).map((r) => r.name)).toEqual(["Linde"]);
    expect(filterRows(all, { q: "", country: "DE", nace: null }).map((r) => r.name)).toEqual(["RWE"]);
    expect(filterRows(all, { q: "", country: null, nace: "D" }).map((r) => r.name)).toEqual(["RWE"]);
    expect(filterRows(all, { q: "", country: null, nace: "C" }).map((r) => r.name)).toEqual(["Linde"]);
  });
  it("bySector orders the sectors, companies by name, and no sector last", () => {
    const grouped = bySector(rows({ name: "B", sector: "Utilities" }, { name: "A", sector: "Utilities" }, { name: "C" }, { name: "D", sector: "Materials" }));
    expect(grouped.map(([s, r]) => [s, r.map((x) => x.name)])).toEqual([["Materials", ["D"]], ["Utilities", ["A", "B"]], ["Unclassified", ["C"]]]);
  });
});

describe("on a phone (AC-5)", () => {
  it("opens the dedicated Companies list pane on phone at /companies", async () => {
    vi.stubGlobal("scrollTo", vi.fn());
    void AppRoot;
    render(<QueryClientProvider client={createQueryClient()}><MemoryRouter initialEntries={["/companies"]}><AppEntry /></MemoryRouter></QueryClientProvider>);
    const shell = document.querySelector(".app-shell")!;
    expect(shell.getAttribute("data-phone")).toBe("list");
    expect(await screen.findByRole("heading", { level: 1, name: "Companies" })).toBeTruthy();
    expect(screen.getByRole("complementary", { name: "Companies" })).toBeTruthy();
  });
});
