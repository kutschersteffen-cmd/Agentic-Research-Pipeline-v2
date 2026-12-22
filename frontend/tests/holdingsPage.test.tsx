// @vitest-environment jsdom
// Holdings Intake belongs to Portfolios: same head and tab row as the list, nothing on it says Design Studio.
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";

const client = vi.hoisted(() => ({
  listPortfolios: vi.fn(async () => [{ portfolio_id: "p1", name: "Alpha Equity" }]),
  getClimateSchema: vi.fn(async () => null),
  listHolders: vi.fn(async () => ({ holders: [] })),
  monthlyRunStatus: vi.fn(async () => ({ holdings: { p1: "ok" }, esg: { provider: "default", status: "ok" }, blocked_reasons: [] })),
  holdingsTemplateUrl: vi.fn(() => "/t"),
  esgTemplateUrl: vi.fn(() => "/e"),
  askPortfolio: vi.fn(),
}));
vi.mock("../src/api/client", () => ({ api: client }));

import { PortfolioRiskMonitoringTool } from "../src/pages/PortfolioRiskMonitoringTool";
import { askContext } from "../src/lib/askContext";

afterEach(cleanup);

it("opens under the Portfolios head with its tab current, the upload on it, and the hand-over below", async () => {
  render(<PortfolioRiskMonitoringTool initialSub="holdings" onSendUniverse={vi.fn()} />);
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Portfolios");
  const tabs = within(screen.getByRole("navigation", { name: "Portfolio tools" }));
  expect(tabs.getByRole("link", { name: "Holdings Intake" }).getAttribute("aria-current")).toBe("page");
  expect(tabs.getByRole("link", { name: "All portfolios" }).getAttribute("aria-current")).toBeNull();
  expect(screen.getByRole("heading", { name: "Upload holdings" })).toBeTruthy();
  expect(await screen.findByRole("button", { name: /Extract data/ })).toBeTruthy();
  expect(screen.queryByText(/Design Studio|Portfolio analytics/)).toBeNull();
});

it("shows Portfolios, not Design Studio, in the breadcrumb of the other tabs", async () => {
  render(<PortfolioRiskMonitoringTool initialSub="ask" />);
  const crumbs = within(screen.getByRole("navigation", { name: "Breadcrumb" }));
  expect(crumbs.getByRole("link", { name: "Portfolios" }).getAttribute("href")).toBe("#/portfolios");
  expect(await screen.findByLabelText("Alpha Equity")).toBeTruthy();
});

it("names Portfolios as the page Ask is about", () => {
  expect(askContext("#/portfolio-monitoring/holdings", "Portfolios").label).toBe("Portfolios");
});
