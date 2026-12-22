import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PortfolioConcentration } from "../src/components/PortfolioConcentration";

// The Portfolios & Export screen reads a portfolio's holdings and the themes' exposures (review finding S3-09).

const mockGet = vi.fn();
vi.mock("../src/api/client", () => ({ api: { listPortfolios: vi.fn().mockResolvedValue([{ portfolio_id: "p1", name: "Core Fund" }, { portfolio_id: "p2", name: "Second Fund" }]) } }));
vi.mock("../src/api/typedClient", () => ({
  typedApi: { GET: (...a: unknown[]) => mockGet(...a) },
  unwrap: <T,>(res: { data?: T; error?: unknown }): T => {
    if (res.error) throw res.error;
    return res.data as T;
  },
}));

const mount = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><PortfolioConcentration /></QueryClientProvider>);
afterEach(() => {
  cleanup();
  mockGet.mockReset();
});

describe("cross-theme concentration of a portfolio", () => {
  it("shows the weights of the first portfolio and follows the one picked", async () => {
    mockGet.mockImplementation(async (_: string, opts: { params: { path: { portfolio_id: string } } }) => ({
      data: {
        portfolio_name: opts.params.path.portfolio_id === "p1" ? "Core Fund" : "Second Fund", as_of: "2026-12-01",
        holdings: [{ company_id: "c1", name: "Nel ASA", weight_pct: 60 }, { company_id: "c2", name: "Other", weight_pct: 40 }],
        exposures: [{ theme_id: "t1", theme_name: "Hydrogen", company_id: "c1", exposure_pct: 50, status: "verified" }],
      },
    }));
    mount();
    expect(await screen.findByRole("heading", { name: "Core Fund" })).toBeTruthy();
    expect(screen.getByRole("table", { name: "Concentration by theme" }).textContent).toContain("Hydrogen");
    fireEvent.change(screen.getByLabelText("Portfolio"), { target: { value: "p2" } });
    expect(await screen.findByRole("heading", { name: "Second Fund" })).toBeTruthy();
    expect(mockGet).toHaveBeenLastCalledWith("/api/rd-lab/portfolio-concentration/{portfolio_id}", { params: { path: { portfolio_id: "p2" } } });
  });

  it("says why the holdings cannot be read instead of reporting none", async () => {
    mockGet.mockResolvedValue({ error: { detail: "Missing grant: holdings_reader" } });
    mount();
    expect((await screen.findByRole("alert")).textContent).toContain("Could not read the portfolio's holdings");
  });
});
