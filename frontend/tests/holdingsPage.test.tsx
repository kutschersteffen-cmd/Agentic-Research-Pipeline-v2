// @vitest-environment jsdom
// The tabs that stay until their slice of the spec portfolios-workspace replaces them.
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";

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

afterEach(cleanup);

it("names the page alone, not Design Studio, in the head of the other tabs", async () => {
  render(<PortfolioRiskMonitoringTool initialSub="ask" />);
  expect(document.querySelector(".page-bar")!.textContent).toBe("Portfolio analytics");
  expect(await screen.findByLabelText("Alpha Equity")).toBeTruthy();
});
