import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ThemeLab } from "../src/pages/ThemeLab";

const mockGet = vi.fn();
const mockPost = vi.fn();
const mockPut = vi.fn();

vi.mock("../src/api/client", () => ({
  api: {
    listTaxonomies: vi.fn().mockResolvedValue({
      taxonomies: [
        {
          taxonomy_id: "tax_h2",
          name: "Clean Hydrogen Economy",
          version: 1,
          status: "draft",
          derivation_method: "manual",
          theme: {
            description: "Green hydrogen electrolysers and storage.",
            activities: [
              { activity_id: "a1", name: "Electrolyser OEM", in_scope_description: "PEM", out_of_scope_description: "Grey", seed_keywords: ["PEM"] },
            ],
          },
        },
      ],
    }),
    getEmergingThemesRadar: vi.fn().mockResolvedValue({
      themes: [
        { radar_id: "r1", label: "Solid-state batteries", flag: "accelerating", burst: 3.1, company_count: 14, status: "candidate", labels: ["Battery"], counts: [] },
      ],
    }),
    getThemeGraph: vi.fn().mockResolvedValue({
      nodes: [{ node_id: "n1", label: "Electrolyser OEM", kind: "Activity", status: "approved", description: "PEM & Alkaline" }],
      edges: [],
    }),
  },
}));

vi.mock("../src/api/typedClient", () => ({
  typedApi: {
    GET: (...args: unknown[]) => mockGet(...args),
    POST: (...args: unknown[]) => mockPost(...args),
    PUT: (...args: unknown[]) => mockPut(...args),
  },
  unwrap: <T,>(res: { data?: T; error?: unknown }): T => {
    if (res.error) throw res.error;
    return res.data as T;
  },
}));

vi.mock("../src/lib/reviewer", () => ({
  useMe: () => ({ user_id: "analyst-1", role: "analyst" }),
}));

beforeEach(() => {
  mockGet.mockReset();
  mockPost.mockReset();
  mockPut.mockReset();
  mockGet.mockImplementation(async (path: string) => {
    if (path === "/api/rd-lab/universe-sources") {
      return { data: { sources: [{ source_id: "msci_acwi", name: "MSCI ACWI IMI", company_count: 2500, as_of: "2026-12-01" }] } };
    }
    if (path === "/api/boms/{taxonomy_id}/{version}") {
      return { data: { boms: [{ lines: [{ line_id: "b1", kind: "material", component: "Platinum", low: 0.3, central: 0.45, high: 0.6, unit: "kg/MW", status: "approved", year: 2025 }] }] } };
    }
    if (path.includes("/api/theme-graph/")) {
      return {
        data: {
          nodes: [{ node_id: "n1", label: "Electrolyser OEM", kind: "Activity", status: "approved", description: "PEM & Alkaline" }],
          edges: [],
        },
      };
    }
    return {
      data: {
        taxonomy_id: "tax_h2",
        version: 1,
        sources: ["Filings"],
        graph_enabled: true,
        roles: ["Core"],
        depth: 2,
        descoped_activity_ids: [],
        regions_excluded: [],
        sectors_excluded: [],
        market_cap_min_usd_m: null,
        market_cap_max_usd_m: null,
        universe_source_id: null,
        data_rules: [],
      },
    };
  });
  mockPut.mockResolvedValue({ data: { version: 2 } });
});

afterEach(() => {
  cleanup();
});

function renderWorkbench() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <MemoryRouter initialEntries={["/rdLab"]}>
      <QueryClientProvider client={qc}>
        <ThemeLab canAsk />
      </QueryClientProvider>
    </MemoryRouter>,
  );
}

describe("Proposal D 3-pane Theme Lab Workbench (#/rdLab)", () => {
  it("navigates Themes & Radar, Theme Builder Steps 1–4, Research Steps 1–5, Glasbox, Review, Portfolios, and Right Panel tabs", async () => {
    mockPost.mockImplementation(async (path: string) => {
      if (path.includes("prefilter-cascade")) {
        return {
          data: {
            total_companies: 2500,
            final_remaining_count: 420,
            steps: [{ step_id: "s1", kind: "metadata", label: "Regions", removed_count: 800, remaining_count: 1700, status: "applied" }],
          },
        };
      }
      if (path.includes("authority-sources/discover")) {
        return {
          data: {
            candidates: [{ candidate_id: "c1", name: "EU Taxonomy §3.10", url: "https://ec.europa.eu/h2", snippet: "Electrolyser threshold <= 3t CO2e/t H2", authority_score: 0.96 }],
          },
        };
      }
      if (path.includes("synthesize")) {
        return { data: { nodes: [] } };
      }
      return { data: {} };
    });

    renderWorkbench();

    // Overview (Themes & Radar)
    expect((await screen.findAllByText("Clean Hydrogen Economy")).length).toBeGreaterThanOrEqual(2);
    expect(screen.getByRole("heading", { name: "Theme Lab", level: 1 })).toBeTruthy();
    expect(screen.getByRole("button", { name: "New theme" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Ask about Theme Lab" })).toBeTruthy();

    // Open Builder Step 1
    fireEvent.click(screen.getByRole("button", { name: "Build →" }));
    expect(screen.getByRole("heading", { name: "1. Define & Pre-Screen", level: 1 })).toBeTruthy();

    // Toggle Kind, Region exclusion, Sector exclusion, Market Cap, Add Rule, Evaluate Cascade, Discover Sources, 1C tags
    fireEvent.click(screen.getByRole("button", { name: "Risk" }));
    fireEvent.click(screen.getByRole("button", { name: "EM / RoW" }));
    fireEvent.click(screen.getByRole("button", { name: "Financials" }));
    fireEvent.change(screen.getByLabelText("Min market cap"), { target: { value: "5000" } });
    fireEvent.change(screen.getByLabelText("Max market cap"), { target: { value: "90000" } });
    fireEvent.click(screen.getByRole("button", { name: "+ Add rule" }));
    fireEvent.click(screen.getByRole("button", { name: "Evaluate Cascade ($0)" }));
    await waitFor(() => {
      expect(screen.getByText("Reduced-Universe Cascade ($0)")).toBeTruthy();
    });

    fireEvent.click(screen.getByRole("button", { name: "✦ Discover Sources" }));
    await waitFor(() => {
      expect(screen.getAllByText("EU Taxonomy §3.10").length).toBeGreaterThanOrEqual(1);
    });
    // Right panel switched to warm-paper Source reader
    expect(screen.getByText(/Electrolyser threshold/)).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Add included activity"), { target: { value: "PEM Stack" } });
    fireEvent.keyDown(screen.getByLabelText("Add included activity"), { key: "Enter" });
    expect(screen.getByText("PEM Stack")).toBeTruthy();

    // Step 2: ThemeGraph (Graph | Schema) + Node Inspector + Cited BoM
    fireEvent.click(screen.getByRole("button", { name: "Next: ThemeGraph →" }));
    expect(screen.getByRole("heading", { name: "2. ThemeGraph", level: 1 })).toBeTruthy();
    fireEvent.click(screen.getByText("Electrolyser OEM"));
    expect(screen.getByText("Cited Bill of Materials (bom_lines)")).toBeTruthy();
    expect(await screen.findByText("Platinum")).toBeTruthy();

    fireEvent.click(screen.getByRole("tab", { name: /Schema/ }));
    expect(screen.getByText("Activity Revenue Share")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "✦ Synthesize Graph" }));

    // Step 3: Issuer Scope & Filings (Settings-Free)
    fireEvent.click(screen.getByRole("button", { name: "Next: Issuer Scope →" }));
    expect(screen.getByRole("heading", { name: "3. Issuer Scope & Filings", level: 1 })).toBeTruthy();
    expect(screen.getByText("Universe Pool")).toBeTruthy();

    // Step 4: Analytics & Ratify (Table | Value-Chain Graph)
    fireEvent.click(screen.getByRole("button", { name: "Next: Analytics & Ratify →" }));
    expect(screen.getByRole("heading", { name: "4. Analytics & Ratify", level: 1 })).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Value-Chain Graph" }));
    expect(screen.getByText(/No completed batch run yet/)).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Table" }));

    // Research 5-step workflow
    fireEvent.click(screen.getByRole("button", { name: "Open Research →" }));
    expect(screen.getByRole("heading", { name: "1. Select Questions", level: 1 })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Next Step →" }));
    expect(screen.getByRole("heading", { name: "2. Design & Method", level: 1 })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Next Step →" }));
    fireEvent.click(screen.getByRole("button", { name: /Execute Selected Research/ }));
    expect(screen.getByText(/Completed 7 modules at \$0\.00/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Next Step →" }));
    expect(screen.getByText(/450 kg Pt/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Next Step →" }));
    fireEvent.change(screen.getByLabelText(/Q16 Thesis/), { target: { value: "High conviction in European OEMs." } });
    fireEvent.click(screen.getByRole("button", { name: "Save Hypothesis" }));
    expect(screen.getByText("High conviction in European OEMs.")).toBeTruthy();

    // Operations screens: Glasbox, Review & Overrides, Portfolios & Export, Right Panel Audit
    fireEvent.click(screen.getByRole("button", { name: "Glasbox Batch" }));
    expect(screen.getByText("6-Stage Transparent Batch Engine")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Review & Overrides" }));
    expect(screen.getByRole("heading", { name: "Review & Overrides", level: 1 })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Portfolios & Export" }));
    expect(screen.getByRole("heading", { name: "Portfolios & Export", level: 1 })).toBeTruthy();

    fireEvent.click(screen.getByRole("tab", { name: "Audit" }));
    expect(screen.getByText("Override & Ratification Audit")).toBeTruthy();
  });
});
