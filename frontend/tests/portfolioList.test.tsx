// @vitest-environment jsdom
// The Portfolios list and its left pane (spec portfolios-workspace, slice 3), on the answers of the API for Fixture P.
import { readFileSync } from "node:fs";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactElement } from "react";

const api = vi.hoisted(() => ({ GET: vi.fn() }));
const client = vi.hoisted(() => ({ listPortfolios: vi.fn() }));
vi.mock("../src/api/typedClient", () => ({
  typedApi: api,
  unwrap: (r: { data?: unknown; error?: string }) => { if (r.error) throw new Error(r.error); return r.data; },
}));
vi.mock("../src/api/client", () => ({ api: client }));

import { PortfolioListPane } from "../src/components/workbench/PortfolioListPane";
import { PanelSelectionContext, type PanelSelection } from "../src/lib/contextPanel";
import { PortfolioListPage } from "../src/features/data_hub/portfolios/PortfolioListPage";
import { rememberPortfolio } from "../src/features/data_hub/portfolios/lastPortfolio";
import { NO_FILTERS, filterValues, joined, listFigure, listRows, matching, MEASURES, type Portfolio } from "../src/features/data_hub/portfolios/listRows";
import { totals } from "../src/features/data_hub/portfolios/figures";

const STORED = JSON.parse(readFileSync("tests/fixtures/portfolioFixtureP.json", "utf8"));
const SUMMARY: Portfolio[] = STORED.summary;
const NAMES = [
  { portfolio_id: "P0", name: "Empty Fund", tags: [] },
  { portfolio_id: "P1", name: "Fund One", tags: ["entity:AM Deutschland GmbH", "style:passive"] },
  { portfolio_id: "P2", name: "Fund Two", tags: ["mandate:equity"] },
];

const answer = (summary: { data?: unknown; error?: string }) => api.GET.mockResolvedValue(summary);
beforeEach(() => { client.listPortfolios.mockResolvedValue(NAMES); answer({ data: SUMMARY }); });
afterEach(() => { cleanup(); vi.clearAllMocks(); sessionStorage.clear(); window.location.hash = ""; });

const show = (ui: ReactElement) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);
const cells = (name: string) => within(screen.getByRole("cell", { name }).closest("tr")!).getAllByRole("cell").map((c) => c.textContent);
const figureOf = (label: string) => screen.getAllByText(label).find((e) => e.tagName === "DT")!.nextElementSibling!.textContent;

describe("the rows", () => {
  it("joins portfolios into the figures of all their holdings", () => {
    const together = totals([...STORED.positions.P1, ...STORED.positions.P2]);
    for (const [figure, value] of Object.entries(joined(SUMMARY)))
      expect(value, figure).toBeCloseTo(together[figure as keyof typeof together]!, 6);
  });
  it("has no mean and no emissions where nothing is known", () => {
    expect(joined([SUMMARY[2]])).toEqual({ market_value_eur: 0, holdings: 0, esg: null, waci: null, financed_emissions_tco2e: null, financed_per_eur_m: null });
  });
  it("finds portfolios without a label under Not set, which comes last", () => {
    expect(filterValues(SUMMARY, "legal_entity")).toEqual(["AM Deutschland GmbH", "Not set"]);
    expect(matching(SUMMARY, { ...NO_FILTERS, style: "Not set" }).map((p) => p.portfolio_id)).toEqual(["P2", "P0"]);
    expect(matching(SUMMARY, { ...NO_FILTERS, search: " two" }).map((p) => p.portfolio_id)).toEqual(["P2"]);
  });
  it("orders a chart by its measure and splits the volume by sector", () => {
    const rows = listRows(SUMMARY, "portfolio");
    expect(listFigure(rows, MEASURES.find((m) => m.id === "esg")!, null).rows.map((r) => r.label)).toEqual(["Fund Two", "Fund One", "Empty Fund"]);
    const split = listFigure(rows, MEASURES[0], "sector");
    expect(split.series.map((s) => s.name)).toEqual(["Utilities", "Materials", "Information Technology", "Cash and other"]);
    expect(split.rows[0].values).toEqual([100e6, 50e6, 0, 10e6]);
  });
});

describe("the list", () => {
  it("shows the key figures and one row per portfolio (AC-25, AC-26)", async () => {
    show(<PortfolioListPage />);
    await screen.findByRole("link", { name: "Fund One" });
    expect(["Portfolios", "Volume", "Active", "Passive", "Legal entities"].map(figureOf)).toEqual(["3", "EUR 210.0m", "0", "1", "1"]);
    expect(screen.getAllByRole("columnheader").map((h) => h.textContent)).toEqual(
      ["Portfolio", "Legal entity", "Style", "Volume", "Holdings", "ESG score", "WACI", "Financed emissions", "Data as of"]);
    expect(cells("Fund One")).toEqual(["Fund One", "AM Deutschland GmbH", "Passive", "EUR 160.0m", "3", "4.00", "333.3", "12,500 t", "30 Sep 2026"]);
    expect(cells("Empty Fund")).toEqual(["Empty Fund", "–", "–", "EUR 0.0m", "0", "–", "–", "–", "–"]);
    expect(screen.queryByText("ESG and climate values are simulated.")).toBeNull();
    fireEvent.click(screen.getByText("EUR 160.0m"));
    expect(window.location.hash).toBe("#/portfolios/P1/overview");
  });

  it("groups by legal entity (AC-28) and filters by style", async () => {
    show(<PortfolioListPage />);
    fireEvent.change(await screen.findByLabelText("Group by"), { target: { value: "legal_entity" } });
    expect(cells("AM Deutschland GmbH").slice(0, 3)).toEqual(["AM Deutschland GmbH", "1", "EUR 160.0m"]);
    expect(cells("Not set").slice(0, 3)).toEqual(["Not set", "2", "EUR 50.0m"]);
    fireEvent.change(screen.getByLabelText("Style"), { target: { value: "Passive" } });
    expect(screen.getAllByRole("row")).toHaveLength(2);
    fireEvent.change(screen.getByLabelText("Search"), { target: { value: "two" } });
    expect(screen.getByText("No portfolios match.")).toBeTruthy();
  });

  it("draws the chart, and Edit puts its settings into the right panel (AC-27)", async () => {
    let selection: PanelSelection | null = null;
    show(<PanelSelectionContext.Provider value={(s) => { selection = s; }}><PortfolioListPage /></PanelSelectionContext.Provider>);
    fireEvent.click(await screen.findByRole("button", { name: "Chart" }));
    for (const value of ["nobody", ""]) fireEvent.change(screen.getByLabelText("Search"), { target: { value } });
    expect(screen.getByRole("group", { name: "Volume by portfolio" })).toBeTruthy(); // a search without a match keeps the settings
    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    const panel = render(<>{selection!.panes![0].content}</>);
    fireEvent.click(panel.getByRole("button", { name: "Donut" }));
    expect(screen.getByRole("group", { name: "Volume by portfolio" })).toBeTruthy();
    panel.rerender(<>{selection!.panes![0].content}</>);
    expect(within(panel.getByLabelText("Measure")).getAllByRole("option").map((o) => o.textContent)).toEqual(["Volume", "Financed emissions", "Holdings"]);
    expect((panel.getByRole("button", { name: "Line" }) as HTMLButtonElement).title).toBe("For figures over time");
  });

  it("says when values are simulated (AC-81)", async () => {
    answer({ data: SUMMARY.map((p) => ({ ...p, simulated: p.portfolio_id === "P2" })) });
    show(<PortfolioListPage />);
    expect(await screen.findByText("ESG and climate values are simulated.")).toBeTruthy();
  });

  it("shows the names and no figure without holdings access (AC-31)", async () => {
    answer({ error: "403: Requires role 'holdings_reader'" });
    show(<PortfolioListPage />);
    expect((await screen.findByRole("alert")).textContent).toBe("Portfolio figures need holdings access. Ask an admin for the holdings_reader grant.");
    await screen.findByText("Fund Two");
    expect(cells("Fund One")).toEqual(["Fund One", "AM Deutschland GmbH", "Passive"]);
    expect(document.body.textContent).not.toContain("EUR");
  });

  it("offers a second try after a failure, and a first file when there is no portfolio", async () => {
    answer({ error: "500: broken" });
    show(<PortfolioListPage />);
    const again = await screen.findByRole("button", { name: "Try again" });
    answer({ data: [] });
    fireEvent.click(again);
    expect((await screen.findByRole("link", { name: "Load holdings" })).getAttribute("href")).toBe("#/feeds/load/holdings");
  });
});

describe("the left pane", () => {
  const links = () => screen.getAllByRole("link").map((a) => [a.textContent, a.getAttribute("href"), a.getAttribute("aria-current")]);

  it("has exactly three links; Portfolio Analytics opens the largest portfolio (AC-24)", async () => {
    show(<PortfolioListPane hash="#/portfolios" onPick={() => {}} />);
    await vi.waitFor(() => expect(links()).toEqual([
      ["Portfolios", "#/portfolios", "page"], ["Portfolio Analytics", "#/portfolios/P1/overview", null], ["Alerts & Rules", "#/portfolios/alerts", null],
    ]));
    expect(screen.getByRole("list").textContent).toBe("PortfoliosPortfolio AnalyticsAlerts & Rules"); // names only, no second line
  });

  it("opens the portfolio opened last in this tab, unless it is gone", async () => {
    rememberPortfolio("P2");
    const { unmount } = show(<PortfolioListPane hash="#/portfolios" onPick={() => {}} />);
    await vi.waitFor(() => expect(links().slice(0, 2)).toEqual([["Portfolios", "#/portfolios", "page"], ["Portfolio Analytics", "#/portfolios/P2/overview", null]]));
    expect(api.GET).not.toHaveBeenCalled();
    unmount();
    rememberPortfolio("GONE");
    show(<PortfolioListPane hash="#/portfolios" onPick={() => {}} />);
    await vi.waitFor(() => expect(links()[1][1]).toBe("#/portfolios/P1/overview"));
  });

  it("marks Portfolio Analytics on a portfolio's page and Alerts & Rules on its own", async () => {
    const { unmount } = show(<PortfolioListPane hash="#/portfolios/P1/holdings" onPick={() => {}} />);
    expect(links().map((l) => l[2])).toEqual([null, "true", null]);
    unmount();
    show(<PortfolioListPane hash="#/portfolios/alerts" onPick={() => {}} />);
    expect(links().map((l) => l[2])).toEqual([null, null, "page"]);
  });
});
