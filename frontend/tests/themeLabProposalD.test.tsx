import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ThemeSetup } from "../src/components/workbench/ThemeSetup";
import { ThemeLabResearch } from "../src/pages/ThemeLabResearch";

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

describe("Proposal D: dedicated 5-step Theme Lab Research screen (#/rdLab/research)", () => {
  it("walks through all 5 steps: 16 questions + custom question, parameters, $0 execution, MW scaler findings, and Q16 Markdown memo", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <ThemeLabResearch />
      </QueryClientProvider>,
    );

    expect(screen.getByRole("heading", { name: "Theme Lab Research" })).toBeTruthy();
    expect(screen.getByText(/Q1 · Which value-chain activities/)).toBeTruthy();
    expect(screen.getByText(/Q16 · What IC-ready thesis/)).toBeTruthy();

    // Toggle an existing question and add a custom question
    const checkboxes = screen.getAllByRole("checkbox");
    fireEvent.click(checkboxes[0]);
    fireEvent.change(screen.getByLabelText("Custom research question"), {
      target: { value: "Which EU OEMs have sovereign grant backing?" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Add question" }));
    expect(screen.getByText(/C1 · Which EU OEMs have sovereign grant backing/)).toBeTruthy();

    // Step 2: Design & Method
    fireEvent.click(screen.getByRole("button", { name: /Next: Design & Method/ }));
    fireEvent.change(screen.getByLabelText("Period pair"), { target: { value: "FY2023 → FY2024" } });
    fireEvent.change(screen.getByLabelText("Book-to-Bill gate"), { target: { value: "1.25" } });
    fireEvent.change(screen.getByLabelText("CapEx spread gate"), { target: { value: "8" } });
    fireEvent.change(screen.getByLabelText("Shock trace depth"), { target: { value: "3" } });
    fireEvent.change(screen.getByLabelText("BoM scenario scale MW"), { target: { value: "2000" } });

    // Step 3: Execute Research ($0)
    fireEvent.click(screen.getByRole("button", { name: /Next: Execute Research/ }));
    fireEvent.click(screen.getByRole("button", { name: /Run selected research/ }));
    expect(screen.getByRole("list", { name: "Execution audit log" }).textContent).toContain("Completed ($0)");

    // Step 4: Findings & Evidence (verify 2000 MW linear BoM scale: 900 kg Pt, 240 kg Ir)
    fireEvent.click(screen.getByRole("button", { name: /View Findings & Evidence/ }));
    const table = screen.getByRole("table", { name: "Research findings" });
    expect(table.textContent).toContain("900 kg Pt");
    expect(table.textContent).toContain("240 kg Ir");

    // Step 5: Memo & Hypothesis (Q16)
    fireEvent.click(screen.getByRole("button", { name: /Next: Memo & Hypothesis/ }));
    fireEvent.change(screen.getByLabelText("Conclusion and investment thesis"), {
      target: { value: "Electrolyser OEMs show rising order books with manageable iridium exposure." },
    });
    fireEvent.change(screen.getByLabelText("Explicit caveats and data gaps"), {
      target: { value: "Two private peers lack FY2025 segment splits." },
    });
    fireEvent.click(screen.getByRole("button", { name: /Save hypothesis/ }));
    expect(screen.getByLabelText("Exported markdown memo").textContent).toContain("# Research Memo");
    expect(screen.getByRole("list", { name: "Saved hypotheses" }).textContent).toContain("Electrolyser OEMs");
  });
});
