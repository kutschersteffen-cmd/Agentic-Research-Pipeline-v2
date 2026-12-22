// @vitest-environment jsdom
// The Portfolios pages (spec research-workbench, slice 4): list head, new-group zone, the page and its tabs, the old addresses.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const api = vi.hoisted(() => ({ GET: vi.fn(), POST: vi.fn() }));
const client = vi.hoisted(() => ({ listPortfolios: vi.fn(), listAlerts: vi.fn(), createPortfolioGroup: vi.fn() }));
vi.mock("../src/api/typedClient", () => ({ typedApi: api, unwrap: (r: { data?: unknown }) => r.data }));
vi.mock("../src/api/client", () => ({ api: client }));

import { Portfolios } from "../src/pages/portfolios/Portfolios";
import { PortfolioPage } from "../src/pages/portfolios/PortfolioPage";
import { PortfolioListPane } from "../src/components/workbench/PortfolioListPane";
import { applyFilters, liveAlertCounts, sections, strategyOf, clientOf, scopeMembers, type PortfolioGroup, type PortfolioRef } from "../src/pages/portfolios/portfolioRows";
import { redirectHash } from "../src/lib/nav";
import { areaOf, listOf } from "../src/lib/workbench";

afterEach(() => { cleanup(); vi.clearAllMocks(); window.location.hash = ""; });

const P: PortfolioRef[] = [
  { portfolio_id: "p1", name: "Alpha Equity", tags: ["mandate:equity", "client:institutional"] },
  { portfolio_id: "p2", name: "Beta Bonds", tags: ["mandate:fixed_income", "client:retail"] },
  { portfolio_id: "p3", name: "Gamma Mix" },
];
const GROUPS: PortfolioGroup[] = [
  { group_id: "g1", kind: "portfolios", name: "My portfolios", members: ["p1"] },
  { group_id: "g2", kind: "portfolios", name: "Pilot", members: ["p2", "p3"] },
  { group_id: "g3", kind: "companies", name: "My coverage", members: ["c1"] },
];

function stub(groups = GROUPS) {
  client.listPortfolios.mockResolvedValue(P);
  client.listAlerts.mockResolvedValue([
    { alert_id: "a1", scope_id: "s", portfolio_id: "p1", status: "open", category: "threshold" },
    { alert_id: "a2", scope_id: "s", portfolio_id: "p1", status: "resolved", category: "threshold" },
  ]);
  api.GET.mockImplementation((path: string) => {
    if (path === "/api/portfolio/groups") return Promise.resolve({ data: groups });
    return Promise.resolve({ data: monitor });
  });
}

const monitor = {
  as_of_date: "2026-10-31",
  kpis: { exposure_eur: 3e6, equity_eur: 3e6, fixed_income_eur: 0, financed_emissions_ktco2e: 2, waci_tco2e_per_eur_m: null, waci_coverage_pct: 90, issuer_count: 2, hotspot_count: 1, engaged_exposure_pct: 50 },
  by_sector: [{ label: "Utilities", exposure_eur: 3e6, weight_pct: 100, financed_emissions_ktco2e: 2, issuer_count: 2 }],
  by_region: [{ label: "DE", exposure_eur: 3e6, weight_pct: 100, financed_emissions_ktco2e: 2, issuer_count: 2 }],
  programme_gaps: [{ programme_id: "climate", label: "Climate", assessed_issuers: 2, flagged_issuers: 1, avg_gap_score: 40 }],
  portfolios: [{ portfolio_id: "p1", name: "Alpha Equity" }],
  charts: [],
  issuers: [
    { company_id: "rwe", issuer_name: "RWE", sector: "Utilities", region: "DE", exposure_eur: 2e6, financed_emissions_ktco2e: 1, waci_tco2e_per_eur_m: 10, composite_risk_score: 50 },
    { company_id: "eon", issuer_name: "E.ON", sector: "Utilities", region: "DE", exposure_eur: 1e6, financed_emissions_ktco2e: 1, waci_tco2e_per_eur_m: null, composite_risk_score: null },
  ],
};

const wrap = (ui: React.ReactElement) =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);

describe("the rows (portfolioRows)", () => {
  it("reads strategy and client from the tags, '' when absent", () => {
    expect([strategyOf(P[0]), clientOf(P[0]), strategyOf(P[2]), clientOf(P[2])]).toEqual(["equity", "institutional", "", ""]);
  });
  it("filters by tag, counts only live alerts, and reads the scope groups", () => {
    expect(applyFilters(P, { strategy: "equity", client: null }).map((p) => p.portfolio_id)).toEqual(["p1"]);
    expect(applyFilters(P, { strategy: null, client: "retail" }).map((p) => p.portfolio_id)).toEqual(["p2"]);
    expect(liveAlertCounts([{ portfolio_id: "p1", status: "open" }, { portfolio_id: "p1", status: "false_positive" }, { portfolio_id: "p2", status: "escalated" }] as never)).toEqual(new Map([["p1", 1], ["p2", 1]]));
    expect(scopeMembers(GROUPS, "mine")).toEqual(["p1"]);
    expect(scopeMembers([], "team")).toEqual([]);
  });
  it("groups by strategy and by saved group, the rest under '—' or 'Not in a group'", () => {
    expect(sections(P, "strategy", []).map((s) => [s.label, s.rows.length])).toEqual([["equity", 1], ["fixed_income", 1], ["—", 1]]);
    expect(sections(P, "groups", GROUPS).map((s) => [s.label, s.rows.map((r) => r.portfolio_id)])).toEqual([["Pilot", ["p2", "p3"]], ["Not in a group", ["p1"]]]);
    expect(sections(P, "none", [])).toHaveLength(1);
  });
});

describe("the list (AC-31..33)", () => {
  it("has a head of three scope radios, one Filter button and one Group by select (AC-33)", async () => {
    stub();
    wrap(<Portfolios group={null} />);
    const head = (await screen.findByRole("heading", { name: "Portfolios", level: 1 })).closest("header")!;
    await waitFor(() => expect(within(head).getAllByRole("radio").map((r) => r.parentElement!.textContent)).toEqual(["My portfolios · 1", "My team · 0", "All portfolios · 3"]));
    expect(within(head).getAllByRole("button").map((b) => b.textContent)).toEqual(["Filter"]);
    expect(within(head).getAllByRole("combobox").map((s) => s.getAttribute("value") ?? (s as HTMLSelectElement).value)).toEqual(["none"]);
    await waitFor(() => expect(screen.getAllByRole("row")).toHaveLength(4));
  });

  it("scopes to a group and shows the live alert count per portfolio", async () => {
    stub();
    wrap(<Portfolios group={null} />);
    await screen.findByText("Alpha Equity");
    const alphaRow = screen.getByText("Alpha Equity").closest("tr")!;
    expect(within(alphaRow).getAllByRole("cell").map((c) => c.textContent)).toEqual(["Alpha Equity", "equity", "institutional", "1"]);
    fireEvent.click(alphaRow);
    fireEvent.click(screen.getByRole("radio", { name: /My portfolios/ }));
    await waitFor(() => expect(screen.queryByText("Beta Bonds")).toBeNull());
    expect(screen.getByText("Alpha Equity")).toBeTruthy();
  });

  it("adds portfolios, names the group and posts it once (AC-31)", async () => {
    stub();
    client.createPortfolioGroup.mockResolvedValue({});
    wrap(<Portfolios group={null} />);
    await screen.findByText("Alpha Equity");
    fireEvent.click(screen.getByRole("button", { name: "Show portfolios" }));
    const list = screen.getByRole("list", { name: "Matching portfolios" });
    fireEvent.click(within(list).getAllByRole("button", { name: "Add" })[0]);
    fireEvent.click(within(list).getAllByRole("button", { name: "Add" })[0]);
    const zone = screen.getByRole("region", { name: "New group" });
    expect(within(zone).getAllByRole("listitem").map((li) => li.textContent)).toEqual(["Alpha Equity×", "Beta Bonds×"]);
    const save = within(zone).getByRole("button", { name: "Save group" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    fireEvent.change(within(zone).getByRole("textbox", { name: "Group name" }), { target: { value: "Pilot2" } });
    fireEvent.click(save);
    await waitFor(() => expect(client.createPortfolioGroup).toHaveBeenCalledTimes(1));
    expect(client.createPortfolioGroup).toHaveBeenCalledWith({ name: "Pilot2", kind: "portfolios", members: ["p1", "p2"] });
    await waitFor(() => expect(within(zone).queryAllByRole("listitem")).toHaveLength(0));
  });

  it("takes a dropped table row into the zone (AC-32)", async () => {
    stub();
    wrap(<Portfolios group={null} />);
    const row = (await screen.findByText("Alpha Equity")).closest("tr")!;
    const data: Record<string, string> = {};
    const dataTransfer = { setData: (k: string, v: string) => { data[k] = v; }, getData: (k: string) => data[k] };
    fireEvent.dragStart(row, { dataTransfer });
    fireEvent.drop(screen.getByRole("region", { name: "New group" }), { dataTransfer });
    expect(within(screen.getByRole("region", { name: "New group" })).getByText(/Alpha Equity/)).toBeTruthy();
  });

  it("shows only the members of an open group", async () => {
    stub();
    wrap(<Portfolios group="g2" />);
    await screen.findByText("Beta Bonds");
    expect(screen.queryByText("Alpha Equity")).toBeNull();
    expect(screen.getByText(/Group Pilot: 2 portfolios/)).toBeTruthy();
  });
});

describe("the list pane", () => {
  it("lists All portfolios and the saved groups, not the two scope groups", async () => {
    stub();
    wrap(<PortfolioListPane hash="#/portfolios" search="?group=g2" onPick={() => {}} />);
    const pane = await screen.findByRole("complementary", { name: "Portfolios" });
    await within(pane).findByRole("link", { name: "All portfolios · 3" });
    const links = within(pane).getAllByRole("link");
    expect(links.map((a) => [a.textContent, a.getAttribute("href"), a.getAttribute("aria-current")])).toEqual([
      ["All portfolios · 3", "#/portfolios", null],
      ["Alerts & Rules", "#/portfolio-monitoring/monitoring", null],
      ["Pilot", "#/portfolios?group=g2", "page"],
    ]);
    expect(within(pane).getByRole("heading", { name: "Saved groups" })).toBeTruthy();
  });

  it("marks All portfolios as where a portfolio's page sits", async () => {
    stub();
    wrap(<PortfolioListPane hash="#/portfolios/p1/holdings" search="" onPick={() => {}} />);
    expect((await screen.findByRole("link", { name: /All portfolios/ })).getAttribute("aria-current")).toBe("true");
  });
});

describe("the page (AC-35)", () => {
  it("shows the name once, key figures and the three tabs; a holdings row opens the company", async () => {
    stub();
    wrap(<PortfolioPage portfolioId="p1" tab="holdings" />);
    expect(await screen.findByRole("heading", { name: "Alpha Equity", level: 1 })).toBeTruthy();
    expect(screen.getAllByRole("tab").map((t) => t.textContent)).toEqual(["Holdings", "Exposure and climate", "Engagement and alerts"]);
    expect(screen.getAllByRole("tab").map((t) => t.getAttribute("aria-selected"))).toEqual(["true", "false", "false"]);
    expect(document.querySelector(".key-figures")!.textContent).toContain("2 ktCO2e");
    await waitFor(() => expect(screen.getAllByRole("row")).toHaveLength(3));
    fireEvent.click(screen.getByText("RWE").closest("tr")!);
    expect(window.location.hash).toBe("#/companies/rwe/overview");
  });

  it("draws only the holdings in view and keeps the scrollbar true to all 1,249 (F2-24)", async () => {
    stub();
    const many = Array.from({ length: 1249 }, (_, n) => ({ ...monitor.issuers[0], company_id: `c${n + 1}`, issuer_name: `Issuer ${String(n + 1).padStart(4, "0")}` }));
    api.GET.mockImplementation((path: string) => Promise.resolve({ data: path === "/api/portfolio/groups" ? GROUPS : { ...monitor, issuers: many } }));
    wrap(<PortfolioPage portfolioId="p1" tab="holdings" />);
    await screen.findByRole("link", { name: "Issuer 0001" });
    const box = screen.getByRole("region", { name: "Holdings table" });
    const drawn = () => within(box).getAllByRole("row").length - 1;
    expect(drawn()).toBeLessThanOrEqual(60);
    expect(within(box).getByRole("table").getAttribute("aria-rowcount")).toBe("1250");
    expect(screen.queryByRole("link", { name: "Issuer 1249" })).toBeNull();
    const heights = Array.from(box.querySelectorAll<HTMLElement>("tr.pm-spacer")).map((tr) => Number.parseInt(tr.style.height, 10));
    expect(heights[0] + heights[1] + drawn() * 40).toBe(1249 * 40);
    box.scrollTop = 1249 * 40;
    fireEvent.scroll(box);
    const last = await screen.findByRole("link", { name: "Issuer 1249" });
    expect(last.closest("tr")?.getAttribute("aria-rowindex")).toBe("1250");
    expect(drawn()).toBeLessThanOrEqual(60);
  });

  it("shows a dash, not 0, for financed emissions nobody measured", async () => {  // S5-01
    stub();
    api.GET.mockImplementation((path: string) => Promise.resolve({
      data: path === "/api/portfolio/groups" ? [] : {
        ...monitor,
        kpis: { ...monitor.kpis, financed_emissions_ktco2e: null },
        issuers: monitor.issuers.map((i) => ({ ...i, financed_emissions_ktco2e: null })),
      },
    }));
    wrap(<PortfolioPage portfolioId="p1" tab="holdings" />);
    await waitFor(() => expect(screen.getAllByRole("row")).toHaveLength(3));
    expect(document.querySelector(".key-figures")!.textContent).not.toContain("ktCO2e");
    expect(screen.getByText("RWE").closest("tr")!.textContent).not.toContain("kt");
  });

  it("says Simulated next to figures built on simulated data, and shows small issuers in tonnes", async () => {  // review of R5
    stub();
    api.GET.mockImplementation((path: string) => Promise.resolve({
      data: path === "/api/portfolio/groups" ? [] : {
        ...monitor,
        kpis: { ...monitor.kpis, waci_tco2e_per_eur_m: 49.1, simulated: true },
        issuers: monitor.issuers.map((i) => ({ ...i, financed_emissions_ktco2e: 0.826, simulated: true })),
      },
    }));
    wrap(<PortfolioPage portfolioId="p1" tab="holdings" />);
    await waitFor(() => expect(screen.getAllByRole("row")).toHaveLength(3));
    expect(document.querySelector(".key-figures")!.textContent).toContain("49.1 tCO2e/EUR m · Simulated");
    expect(screen.getByText("RWE").closest("tr")!.textContent).toContain("826 t · Simulated");
  });

  it("keeps the Holdings h2 when there are no holdings, and right-aligns only the number columns of Alerts", async () => {
    stub();
    api.GET.mockImplementation((path: string) => Promise.resolve({ data: path === "/api/portfolio/groups" ? GROUPS : { ...monitor, issuers: [] } }));
    wrap(<PortfolioPage portfolioId="p1" tab="holdings" />);
    expect(await screen.findByRole("heading", { name: "Holdings", level: 2 })).toBeTruthy();
    expect(screen.getByText("No registry-linked holdings yet.")).toBeTruthy();
    cleanup();
    stub();
    client.listAlerts.mockResolvedValue([{ alert_id: "a1", scope_id: "s", portfolio_id: "p1", status: "open", category: "threshold", observed_value: 3, threshold_value: 2 }]);
    wrap(<PortfolioPage portfolioId="p1" tab="engagement" />);
    await screen.findByText("threshold");
    const cells = within(screen.getByText("threshold").closest("tr")!).getAllByRole("cell");
    expect(cells.map((c) => c.className)).toEqual(["", "", "", "r", "r", ""]);
  });

  it("opens an address without a tab on holdings", async () => {
    stub();
    wrap(<PortfolioPage portfolioId="p1" tab={undefined} />);
    await waitFor(() => expect(window.location.hash).toBe("#/portfolios/p1/holdings"));
  });

  it("names the h2s of the other two tabs", async () => {
    stub();
    wrap(<PortfolioPage portfolioId="p1" tab="climate" />);
    await screen.findByRole("heading", { name: "By sector" });
    expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual(["By sector", "By region", "Charts"]);
    cleanup();
    wrap(<PortfolioPage portfolioId="p1" tab="engagement" />);
    await screen.findByRole("heading", { name: "Alerts" });
    expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual(["Programme gaps", "Alerts"]);
  });
});

describe("the old addresses (AC-34)", () => {
  it("sends bare Portfolio analytics and unknown sub-paths to #/portfolios, while keeping every named Portfolio Monitoring sub-tab routable", () => {
    expect(["#/portfolio-monitoring", "#/portfolio-monitoring/exposure"].map(redirectHash)).toEqual(["#/portfolios", "#/portfolios"]);
    expect(["#/portfolio-monitoring/holdings", "#/portfolio-monitoring/monitoring", "#/portfolio-monitoring/analytics", "#/portfolio-monitoring/emissions", "#/portfolio-monitoring/profiles", "#/portfolio-monitoring/ask"].map(redirectHash))
      .toEqual([null, null, null, null, null, null]);
  });
  it("counts Portfolios as an area with its own Left Panel, and the old tool stays in it", () => {
    expect([areaOf("#/portfolios"), areaOf("#/portfolios/p1/climate"), areaOf("#/portfolio-monitoring/holdings")]).toEqual(["portfolios", "portfolios", "portfolios"]);
    expect(listOf("portfolios")).toEqual({ root: "#/portfolios", workspace: null });
  });
});
