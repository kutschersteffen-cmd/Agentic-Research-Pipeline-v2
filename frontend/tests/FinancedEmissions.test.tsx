import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";

const pane = vi.hoisted(() => ({ selectedPortfolioIds: [] as string[] }));
vi.mock("../src/context/usePortfolioPane", () => ({ usePortfolioPane: () => pane }));
vi.mock("../src/pages/portfolio-monitoring/monitor/PortfolioMonitor", () => ({
  PortfolioMonitor: ({ portfolioId }: { portfolioId?: string }) => <p>monitor for [{portfolioId}]</p>,
}));

import { FinancedEmissions } from "../src/pages/portfolio-monitoring/FinancedEmissions";

afterEach(cleanup);

describe("FinancedEmissions", () => {
  it("sends the pane's portfolio when exactly one is selected, else none", async () => {
    pane.selectedPortfolioIds = ["p1"];
    render(<FinancedEmissions />);
    expect(await screen.findByText("monitor for [p1]")).toBeTruthy();
    cleanup();
    for (const ids of [[], ["p1", "p2"]]) {
      pane.selectedPortfolioIds = ids;
      render(<FinancedEmissions />);
      expect(await screen.findByText("monitor for []")).toBeTruthy();
      cleanup();
    }
  });
});
