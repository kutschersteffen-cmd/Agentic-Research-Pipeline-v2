// @vitest-environment jsdom
// The monthly run at the foot of the Feeds page (spec portfolios-workspace, slice 3): why a month cannot run, and what a run did.
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const client = vi.hoisted(() => ({ monthlyRunStatus: vi.fn(), runMonth: vi.fn(), listPortfolios: vi.fn(async () => [{ portfolio_id: "P1", name: "Fund One", tags: [] }]) }));
vi.mock("../src/api/client", () => ({ api: client }));

import { MonthlyRun } from "../src/features/data_hub/portfolios/MonthlyRun";
import { askContext } from "../src/lib/askContext";

afterEach(() => { cleanup(); vi.clearAllMocks(); });

it("shows why a month cannot run, and what a run did", async () => {
  client.runMonth.mockResolvedValue({ status: "blocked", blocked_reasons: ["ESG data is missing"], alerts: 0, triggers: 0 });
  client.monthlyRunStatus.mockResolvedValue({ month: "2026-11", holdings: { P1: "ok" }, esg: { provider: "default", status: "missing" }, blocked_reasons: ["ESG data is missing"] });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MonthlyRun /></QueryClientProvider>);
  expect(await screen.findByText("ESG data is missing")).toBeTruthy();
  expect(await screen.findByRole("row", { name: "Holdings: Fund One Loaded" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Run now" }));
  expect(await screen.findByText(/^Month \d{4}-\d{2} is blocked$/)).toBeTruthy();
});

it("names Portfolios as the page Ask is about", () => {
  expect(askContext("#/portfolios/alerts", "Portfolios").label).toBe("Portfolios");
});
