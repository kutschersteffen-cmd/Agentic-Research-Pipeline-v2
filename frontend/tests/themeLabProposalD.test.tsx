import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ThemeSetup } from "../src/components/workbench/ThemeSetup";

vi.mock("../src/api/client", () => ({
  api: {
    listTaxonomies: vi.fn().mockResolvedValue({
      taxonomies: [
        {
          taxonomy_id: "tax_h2",
          name: "Clean Hydrogen Economy",
          version: 2,
          status: "ratified",
          derivation_method: "manual",
          theme: { description: "Green H2", activities: [] },
        },
      ],
    }),
  },
}));

afterEach(() => {
  cleanup();
});

describe("Proposal D: docked Live Theme Summary in ThemeSetup", () => {
  it("renders live universe, exclusion counts, market cap range, and Pending Step 2 status", () => {
    render(
      <ThemeSetup
        values={{
          sources: ["Theme catalog", "Filings"],
          graph: true,
          roles: ["Core"],
          depth: 2,
          descoped_activity_ids: [],
          regions_excluded: ["EM / RoW"],
          sectors_excluded: ["Financials", "Consumer Staples"],
          market_cap_min_usd_m: 5000,
          market_cap_max_usd_m: 100000,
          universe_source_id: "msci_acwi",
          data_rules: [{ rule_id: "r1", operator: "granular_graph_screen", enabled: true }],
        }}
        onChange={() => {}}
        version={3}
        synced
        hasGraph={false}
      />,
    );

    const summary = screen.getByRole("region", { name: "Live theme summary" });
    expect(summary.textContent).toContain("msci_acwi");
    expect(summary.textContent).toContain("5000 – 100000 $M");
    expect(summary.textContent).toContain("1 active · Pending Step 2");
  });

  it("shows defaults cleanly when no pre-filters or graph rules are active", () => {
    render(
      <ThemeSetup
        values={{
          sources: ["Filings"],
          graph: true,
          roles: ["Core"],
          depth: 1,
          descoped_activity_ids: [],
          regions_excluded: [],
          sectors_excluded: [],
          market_cap_min_usd_m: null,
          market_cap_max_usd_m: null,
          universe_source_id: null,
          data_rules: [],
        }}
        onChange={() => {}}
        hasGraph
      />,
    );

    const summary = screen.getByRole("region", { name: "Live theme summary" });
    expect(summary.textContent).toContain("Unselected");
    expect(summary.textContent).toContain("No limit");
    expect(summary.textContent).toContain("Default graph screen");
  });
});
