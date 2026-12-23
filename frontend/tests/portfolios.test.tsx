// @vitest-environment jsdom
// One portfolio's page and its tabs (spec research-workbench, slice 4), and the old addresses. The list: portfolioList.test.tsx.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const api = vi.hoisted(() => ({ GET: vi.fn(), POST: vi.fn() }));
const client = vi.hoisted(() => ({ listPortfolios: vi.fn(), listAlerts: vi.fn() }));
vi.mock("../src/api/typedClient", () => ({ typedApi: api, unwrap: (r: { data?: unknown }) => r.data }));
vi.mock("../src/api/client", () => ({ api: client }));

import { PortfolioPage } from "../src/pages/portfolios/PortfolioPage";
import { redirectHash } from "../src/lib/nav";
import { areaOf, listOf } from "../src/lib/workbench";

afterEach(() => { cleanup(); vi.clearAllMocks(); window.location.hash = ""; });

const P = [
  { portfolio_id: "p1", name: "Alpha Equity", tags: ["mandate:equity", "client:institutional"] },
  { portfolio_id: "p2", name: "Beta Bonds", tags: ["mandate:fixed_income", "client:retail"] },
  { portfolio_id: "p3", name: "Gamma Mix" },
];
function stub() {
  client.listPortfolios.mockResolvedValue(P);
  client.listAlerts.mockResolvedValue([
    { alert_id: "a1", scope_id: "s", portfolio_id: "p1", status: "open", category: "threshold" },
    { alert_id: "a2", scope_id: "s", portfolio_id: "p1", status: "resolved", category: "threshold" },
  ]);
  api.GET.mockResolvedValue({ data: monitor });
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
    api.GET.mockImplementation(() => Promise.resolve({
      data: {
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
    api.GET.mockImplementation(() => Promise.resolve({
      data: {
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
    api.GET.mockImplementation(() => Promise.resolve({ data: { ...monitor, issuers: [] } }));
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
    expect(redirectHash("#/portfolio-monitoring/holdings")).toBe("#/portfolios/load");
    expect(["#/portfolio-monitoring/monitoring", "#/portfolio-monitoring/analytics", "#/portfolio-monitoring/emissions", "#/portfolio-monitoring/profiles", "#/portfolio-monitoring/ask"].map(redirectHash))
      .toEqual([null, null, null, null, null]);
  });
  it("counts Portfolios as an area with its own Left Panel, and the old tool stays in it", () => {
    expect([areaOf("#/portfolios"), areaOf("#/portfolios/p1/climate"), areaOf("#/portfolio-monitoring/holdings")]).toEqual(["portfolios", "portfolios", "portfolios"]);
    expect(listOf("portfolios")).toEqual({ root: "#/portfolios", workspace: null });
  });
});
