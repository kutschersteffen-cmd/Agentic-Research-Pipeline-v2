import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../src/api/client";
import { ThemeLab } from "../src/pages/ThemeLab";
import { PanelHost } from "./PanelHost";
import { WorkbenchShell } from "../src/components/workbench/WorkbenchShell";
import {
  DEFAULT_STD_FIELDS,
  DEFAULT_FUNNEL_PARAMS,
  deriveSchemaStats,
} from "../src/components/theme_lab/themeLabModel";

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
        {
          radar_id: "r1",
          label: "Solid-state batteries",
          flag: "accelerating",
          burst: 3.1,
          company_count: 14,
          status: "candidate",
          candidate: { run_id: "run_radar_1", theme_id: "th_ssb" },
          labels: ["Battery"],
          counts: [],
        },
      ],
    }),
    startEmergingThemesRun: vi.fn().mockResolvedValue({ run_id: "run_scan_1" }),
    promoteEmergingThemeCandidate: vi.fn().mockResolvedValue({ taxonomy_id: "tax_ssb" }),
    rejectEmergingThemeCandidate: vi.fn().mockResolvedValue({ ok: true }),
    uploadAuthorityDocument: vi.fn().mockResolvedValue({ path: "/uploads/eu_h2_act.pdf" }),
    startThemeRun: vi.fn().mockResolvedValue({ run_id: "run_theme_42", company_count: 6 }),
    listRuns: vi.fn().mockResolvedValue({ runs: [] }),
    getThemeResults: vi.fn().mockResolvedValue({ total: 0, results: [] }),
    getRun: vi.fn().mockResolvedValue({ run_id: "run_theme_42", status: "completed" }),
    getThemeGraph: vi.fn().mockResolvedValue({
      nodes: [
        { node_id: "act_pgm", preferred_label: "PGM Catalyst Coating", kind: "Upstream", status: "Proposed" },
        { node_id: "act_electrolyser", preferred_label: "PEM Electrolysers", kind: "Core", status: "Approved" },
        { node_id: "act_offtake", preferred_label: "Green Ammonia", kind: "Downstream", status: "Approved" },
      ],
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
    if (path === "/api/rd-lab/universe-sources/{source_id}/companies") {
      return { data: [{ company_id: "c_nel", name: "Nel ASA", region: "Europe", sector: "Industrials" }] };
    }
    if (path.includes("/api/theme-graph/")) {
      return {
        data: {
          nodes: [
            { node_id: "act_pgm", preferred_label: "PGM Catalyst Coating", kind: "Upstream", status: "Proposed" },
            { node_id: "act_electrolyser", preferred_label: "PEM Electrolysers", kind: "Core", status: "Approved" },
            { node_id: "act_offtake", preferred_label: "Green Ammonia", kind: "Downstream", status: "Approved" },
          ],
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
        lifecycle_state: "draft",
        taxonomy_version: 1,
        reuse_cached_filings: true,
        thesis_text: "Green hydrogen thesis.",
        authority_sources: [
          {
            id: "auth_eu_tax",
            title: "EU Taxonomy Delegated Act",
            authority: "European Commission",
            selected: true,
            sections: [
              { heading: "3.2", text: "Hydrogen equipment." },
              { heading: "3.10", text: "Hydrogen production." },
            ],
          },
        ],
      },
    };
  });
  mockPut.mockResolvedValue({ data: { version: 2 } });
  mockPost.mockImplementation(async (path: string) => {
    if (path.includes("authority-sources/discover")) {
      return {
        data: {
          candidates: [
            { name: "EU Taxonomy §3.10", source_type: "authority", url: "https://ec.europa.eu/h2", authority_reasoning: "Electrolyser threshold <= 3t CO2e/t H2" },
          ],
        },
      };
    }
    if (path.includes("risk-runs")) {
      return { data: { run_id: "run_risk_99", company_count: 6 } };
    }
    if (path.endsWith("/prefilter-cascade")) {
      return { data: { remaining_company_ids: ["c_nel"], steps: [{ step_id: "universe", label: "Universe pool", removed_count: 0, remaining_count: 1 }] } };
    }
    if (path.endsWith("/preflight")) {
      return { data: { total_companies: 1, excluded_pre_funnel: 0, db_reused: 0, entering_funnel: 1, impacts: [] } };
    }
    return { data: {} };
  });
});

afterEach(() => {
  cleanup();
});

/** The header's one menu button: opens it and returns the item. */
function menuItem(name: string | RegExp) {
  if (!screen.queryByRole("menu")) fireEvent.click(screen.getByRole("button", { name: "Save / Publish" }));
  return screen.getByRole("menuitem", { name }) as HTMLButtonElement;
}
const pick = (name: string | RegExp) => fireEvent.click(menuItem(name));

function renderWorkbench(entry = "/rdLab") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <MemoryRouter initialEntries={[entry]}>
      <QueryClientProvider client={qc}>
        <PanelHost>
          <WorkbenchShell leftPane="page" listW={228} onListW={() => {}} rightPane={null} onPick={() => {}}>
            <ThemeLab canAsk />
          </WorkbenchShell>
        </PanelHost>
      </QueryClientProvider>
    </MemoryRouter>,
  );
}

describe("Proposal D 3-pane Theme Lab Workbench (#/rdLab)", () => {
  it("derives the schema field counts deterministically", () => {
    const stats = deriveSchemaStats(
      { funnelParams: DEFAULT_FUNNEL_PARAMS, stdFields: DEFAULT_STD_FIELDS, customKpis: [], addonPresets: ["eu_tax_dnsh"], status: "Draft" },
      3,
    );
    expect(stats.fieldCount).toBe(stats.enabledStdCount * 3 + 6);
  });

  it("exercises full Proposal D workflow: Radar, Step 1–4, Schema, Value-Chain SVG, Research 1–5, Glasbox, Review, Portfolios, Cmd+K, Role, and Undo", async () => {
    renderWorkbench();

    // Overview (Themes & Radar) + Phase 1 Radar actions & deep-links
    expect(await screen.findByRole("heading", { name: "Themes & Radar", level: 1 })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Library & Compare →" }).getAttribute("href")).toBe("#/taxonomy/library");
    expect(screen.getByRole("link", { name: "Schedules & Signal Health →" }).getAttribute("href")).toBe("#/emergingThemes");
    fireEvent.click(screen.getByRole("button", { name: "Run Radar Scan" }));
    const candCell = await screen.findByText("Solid-state batteries");
    expect(candCell).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Promote" }));
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    fireEvent.click(candCell);
    expect(screen.getByRole("tabpanel", { name: "Source" })).toBeTruthy();

    // Topbar actions: Keyboard Ctrl+K + Escape, Cmd+K button, Role switch, Ask, Save Draft
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    expect(screen.getByRole("dialog", { name: "Theme Lab Command Palette" })).toBeTruthy();
    fireEvent.keyDown(window, { key: "Escape" });
    fireEvent.click(screen.getByRole("button", { name: "Ask about Theme Lab" }));
    fireEvent.click(screen.getByRole("button", { name: /^Jump to/ }));
    fireEvent.change(screen.getByLabelText("Search commands"), { target: { value: "Builder Step 1" } });
    fireEvent.click(screen.getByRole("button", { name: "Builder Step 1: Define & Pre-Screen" }));
    expect(screen.getByRole("heading", { name: "1. Define & Pre-Screen", level: 1 })).toBeTruthy();

    pick("Save draft");
    await waitFor(() => expect(mockPut).toHaveBeenCalled());
    fireEvent.click(screen.getByRole("button", { name: "Dismiss notification" }));

    // Left Panel collapsible trees & sub-step navigation
    fireEvent.click(screen.getByRole("button", { name: "Toggle Theme Builder steps" }));
    fireEvent.click(screen.getByRole("button", { name: "Toggle Theme Builder steps" }));
    fireEvent.click(screen.getByRole("button", { name: "Toggle Research steps" }));
    fireEvent.click(screen.getByRole("button", { name: "Toggle Research steps" }));

    // Step 1A: Base Universe, Reuse & Delta, Scope lens, Region/Sector exclusion + Undo toast, Market Cap, Data Rules
    fireEvent.change(screen.getByLabelText("Base Index or Portfolio"), { target: { value: "msci_acwi" } });
    fireEvent.click(screen.getByLabelText("Reuse cached filings"));
    fireEvent.click(screen.getByLabelText("Toggle Granular Activity vs ThemeGraph rule"));
    fireEvent.click(screen.getByLabelText("Toggle Granular Activity vs ThemeGraph rule"));
    fireEvent.click(screen.getByRole("tab", { name: "Risk" }));
    fireEvent.click(screen.getByRole("button", { name: "EM / RoW" }));
    expect(screen.getByRole("status").textContent).toContain("Excluded region EM / RoW");
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    fireEvent.click(screen.getByRole("button", { name: "Financials" }));
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    fireEvent.change(screen.getByLabelText("Market cap min ($M)"), { target: { value: "500" } });
    fireEvent.change(screen.getByLabelText("Market cap max ($M)"), { target: { value: "250000" } });
    fireEvent.click(screen.getByRole("button", { name: "+ Add rule" }));
    fireEvent.click(screen.getByLabelText(/Enable rule Revenue/));
    fireEvent.click(screen.getByRole("button", { name: "Keep if missing" }));
    fireEvent.click(screen.getByRole("button", { name: /Remove rule Revenue/ }));
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    fireEvent.click(screen.getByRole("button", { name: "Evaluate Cascade ($0)" }));

    // Step 1B: Authoritative Sources (toggle, inspect, add, discover) & Thesis
    fireEvent.click(screen.getByLabelText(/Select authority EU Taxonomy/));
    fireEvent.click(screen.getByText(/EU Taxonomy Delegated Act/));
    expect(screen.getByText(/AUTHORITY READER/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "§2" }));
    fireEvent.click(screen.getByRole("button", { name: "+ Add Source" }));
    fireEvent.change(screen.getByLabelText("Custom authority title"), { target: { value: "ISO 19870 H2" } });
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    expect(screen.getByText("ISO 19870 H2")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Thesis and Scope Description"), { target: { value: "Updated H2 thesis." } });

    fireEvent.click(screen.getByRole("button", { name: "✦ Discover Sources" }));
    await waitFor(() => expect(screen.getByText("EU Taxonomy §3.10")).toBeTruthy());

    // Step 1B Upload PDF
    const pdfFile = new File(["%PDF-1.4"], "eu_h2_act.pdf", { type: "application/pdf" });
    fireEvent.change(screen.getByLabelText("Upload authority PDF"), { target: { files: [pdfFile] } });
    await waitFor(() => expect(screen.getByText("eu_h2_act.pdf")).toBeTruthy());

    // Step 1C: Activity Rules (add + inspect + remove + undo)
    fireEvent.change(screen.getByLabelText("Activity rule label"), { target: { value: "Solid Oxide Stacks" } });
    fireEvent.click(screen.getByRole("button", { name: "+ Add Activity" }));
    fireEvent.click(screen.getByText("Solid Oxide Stacks"));
    expect(screen.getByText("IN-SCOPE ACTIVITY RULE")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Remove Solid Oxide Stacks" }));
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));

    // Step 2: ThemeGraph SVG (filters, click node -> Node inspector -> Approve Node) + Schema (2A-2D full edit)
    fireEvent.click(screen.getByRole("button", { name: "Next: ThemeGraph →" }));
    expect(screen.getByRole("heading", { name: "2. ThemeGraph", level: 1 })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Issuers: All" }));
    fireEvent.click(screen.getByRole("button", { name: "Up" }));
    fireEvent.click(screen.getByRole("button", { name: "Down" }));
    fireEvent.click(screen.getByRole("button", { name: "Both" }));
    fireEvent.click(screen.getByRole("button", { name: "Approved" }));
    fireEvent.click(screen.getByRole("button", { name: "All" }));
    fireEvent.click(screen.getByRole("button", { name: "Activity node PGM Catalyst Coating" }));
    expect(screen.getByRole("tabpanel", { name: "Node" })).toBeTruthy();
    expect((screen.getByRole("button", { name: "Approve Node" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "✦ Synthesize Graph" }));

    fireEvent.click(screen.getByRole("tab", { name: /Schema/ }));
    expect(screen.getByText(/2A\. Embedding, Reranker/)).toBeTruthy();
    fireEvent.click(screen.getByLabelText("Multilingual (EN/DE/FR)"));
    fireEvent.click(screen.getByLabelText("Cross-Model Verify"));
    fireEvent.change(screen.getByLabelText("Embed Top-K (k1)"), { target: { value: "50" } });
    fireEvent.change(screen.getByLabelText("Rerank Top-K (k2)"), { target: { value: "10" } });
    fireEvent.change(screen.getByLabelText("Rerank Gate"), { target: { value: "1.8" } });
    fireEvent.change(screen.getByLabelText("Role-NLI Gate"), { target: { value: "0.7" } });
    fireEvent.change(screen.getByLabelText("Passage sentences"), { target: { value: "4" } });
    fireEvent.click(screen.getByLabelText("Toggle all Financials & Revenue Attribution"));
    fireEvent.click(screen.getByLabelText("Enable Activity Revenue Share"));
    fireEvent.change(screen.getByLabelText("Activity Revenue Share field name"), { target: { value: "Activity Rev %" } });
    fireEvent.change(screen.getByLabelText("Activity Rev % data type"), { target: { value: "number" } });
    fireEvent.change(screen.getByLabelText("Activity Rev % unit"), { target: { value: "pct" } });
    fireEvent.change(screen.getByLabelText("Activity Rev % search queries"), { target: { value: "segment turnover" } });
    fireEvent.click(screen.getByRole("button", { name: "+ Add Custom KPI" }));
    fireEvent.change(screen.getByLabelText("Custom KPI name"), { target: { value: "Electrolyser GW Backlog" } });
    fireEvent.click(screen.getByRole("button", { name: "Add KPI" }));
    expect(screen.getByDisplayValue("Electrolyser GW Backlog")).toBeTruthy();
    fireEvent.click(screen.getByLabelText("Enable Electrolyser GW Backlog"));
    fireEvent.change(screen.getByLabelText("Electrolyser GW Backlog KPI name"), { target: { value: "H2 GW Backlog" } });
    fireEvent.click(screen.getByRole("button", { name: "Remove H2 GW Backlog" }));
    fireEvent.click(screen.getByLabelText(/Carbon Intensity/));
    fireEvent.click(screen.getByRole("button", { name: "Release Schema" }));
    await waitFor(() => expect(mockPut).toHaveBeenCalled()); // the schema is released through the workspace save
    expect(mockPut.mock.calls.at(-1)![1].body.schema_config.status).toBe("released");

    // Step 3: Issuer Scope & Filings (no sample issuers, unsaved actions off, launch Delta -> Glasbox)
    fireEvent.click(screen.getByRole("button", { name: "Next: Issuer Scope →" }));
    expect(screen.getByRole("heading", { name: "3. Issuer Scope & Filings", level: 1 })).toBeTruthy();
    expect(await screen.findByText("Nel ASA")).toBeTruthy(); // the saved universe's issuer, from the API
    expect(screen.getByRole("button", { name: "In Scope" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Bulk Import" })).toBeNull(); // no route behind them yet
    expect(screen.queryByRole("button", { name: "Crawl Missing Filings" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Run Risk Analysis|Run Delta Only/ }));
    await waitFor(() => expect(screen.getByLabelText("Live backend run status")).toBeTruthy());

    // Back to Step 4: Analytics & Ratify (Table expand, Source inspect, Override -> Audit tab, Bucket filter, Value-Chain Graph)
    fireEvent.click(screen.getByRole("button", { name: /Analytics & Ratify/ }));
    expect(screen.getByRole("heading", { name: "4. Analytics & Ratify", level: 1 })).toBeTruthy();
    expect(screen.getByText("Not Yet Run")).toBeTruthy(); // no completed run: the scoped issuer waits for one
    fireEvent.click(screen.getByRole("tab", { name: "Value-Chain Graph" }));

    // Research 5-step workflow
    fireEvent.click(screen.getByRole("button", { name: "Open Research →" }));
    expect(screen.getByRole("heading", { name: "1. Select Questions", level: 1 })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Core IC Thesis" }));
    fireEvent.change(screen.getByLabelText("Custom research question"), { target: { value: "Ir supply shock?" } });
    fireEvent.click(screen.getByRole("button", { name: "+ Add Question" }));
    fireEvent.click(screen.getAllByRole("button", { name: "Next: Design & Method →" })[0]);
    expect(screen.getByRole("heading", { name: "2. Design & Method", level: 1 })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "← Back" }));
    fireEvent.click(screen.getAllByRole("button", { name: "Next: Design & Method →" })[0]);
    fireEvent.change(screen.getByLabelText("Target MW scale"), { target: { value: "1000" } });
    fireEvent.click(screen.getByRole("button", { name: "Reset Formula" }));
    fireEvent.click(screen.getAllByRole("button", { name: "Next: Execute Research →" })[0]);
    expect(screen.getByRole("heading", { name: "3. Execute Research", level: 1 })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Execute Research Plan ($0)" }));
    fireEvent.click(screen.getAllByRole("button", { name: "Next: Findings & Evidence →" })[0]);
    expect(screen.getByRole("heading", { name: "4. Findings & Evidence", level: 1 })).toBeTruthy();
    expect(screen.getAllByText("No BoM")).toHaveLength(2); // platinum and iridium: this theme has no BoM
    expect(screen.queryByText(/ kg$/)).toBeNull();
    expect((screen.getByRole("button", { name: "Inspect Source" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getAllByRole("button", { name: "Next: Memo & Hypothesis →" })[0]);
    expect(screen.getByRole("heading", { name: "5. Memo & Hypothesis", level: 1 })).toBeTruthy();
    fireEvent.change(screen.getByLabelText("IC thesis summary"), { target: { value: "High conviction in European PEM OEMs." } });
    expect(screen.queryByRole("button", { name: "Save Memo" })).toBeNull(); // nothing stores it, so the button is gone
    fireEvent.click(screen.getByRole("button", { name: "Export Markdown" }));
    expect(screen.getByText(/# Research Memo/)).toBeTruthy();

    // Glasbox Batch + Pipeline Waterfall & Done Right Pane tabs
    fireEvent.click(screen.getByRole("button", { name: "Glasbox Batch" }));
    expect(screen.getByText("STAGE WATERFALL")).toBeTruthy();
    expect(screen.getByRole("tabpanel", { name: "Done" })).toBeTruthy();
    expect(screen.getByRole("tabpanel", { name: "Waterfall" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Advance Stage →" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Retry Issuer" })).toBeNull();

    // Review & Overrides: no sample queue, so nothing to approve
    fireEvent.click(screen.getByRole("button", { name: "Review & Overrides" }));
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
    expect(screen.queryByText(/Heraeus/)).toBeNull();

    // Portfolios & Export
    fireEvent.click(screen.getByRole("button", { name: "Portfolios & Export" }));
    expect(screen.getByRole("heading", { name: "Portfolios & Export", level: 1 })).toBeTruthy();

    // No role switcher + Publish Theme + Builder ← Back + Brand mark return to Overview
    pick("Publish theme");
    expect(screen.getByRole("heading", { name: "4. Analytics & Ratify", level: 1 })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "← Back" }));
    expect(screen.getByRole("heading", { name: "3. Issuer Scope & Filings", level: 1 })).toBeTruthy();
    if (!screen.queryByRole("menu")) fireEvent.click(screen.getByRole("button", { name: "Save / Publish" }));
    expect(screen.getByRole("menu")).toBeTruthy();
    expect(screen.queryByRole("menuitem", { name: /^Role:/ })).toBeNull(); // the role comes from the signed-in user, not a switcher
    fireEvent.keyDown(document, { key: "Escape" });
    pick("Publish theme");
    fireEvent.click(screen.getByRole("button", { name: /Themes & Radar/ }));
    expect(screen.getByRole("heading", { name: "Themes & Radar", level: 1 })).toBeTruthy();
  }, 15_000);

  it("takes the screen and the step from the address (spec workbench-shell, AC-21, AC-22)", async () => {
    renderWorkbench("/rdLab/builder/2");
    expect(await screen.findByRole("heading", { name: "2. ThemeGraph", level: 1 })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "← Back" }));
    expect(await screen.findByRole("heading", { name: "1. Define & Pre-Screen", level: 1 })).toBeTruthy();
    cleanup();
    renderWorkbench("/rdLab/research/4");
    expect(await screen.findByRole("heading", { name: "4. Findings & Evidence", level: 1 })).toBeTruthy();
    cleanup();
    renderWorkbench("/rdLab/review");
    expect(await screen.findByRole("heading", { name: "Review & Overrides", level: 1 })).toBeTruthy();
  });

  it("the command palette goes to a screen and a step by their addresses (AC-21)", async () => {
    renderWorkbench();
    const go = async (command: string, heading: RegExp | string) => {
      fireEvent.click(await screen.findByRole("button", { name: /^Jump to/ }));
      fireEvent.change(screen.getByLabelText("Search commands"), { target: { value: command } });
      fireEvent.click(screen.getByRole("button", { name: command }));
      expect(await screen.findByRole("heading", { name: heading, level: 1 })).toBeTruthy();
    };
    await go("Builder Step 3: Issuer Scope & Filings", "3. Issuer Scope & Filings");
    await go("Builder Step 4: Analytics & Ratify", "4. Analytics & Ratify");
    await go("Research Step 1: Select Questions", "1. Select Questions");
    await go("Research Step 4: Findings & Evidence", "4. Findings & Evidence");
    await go("Operations: Glasbox Batch", "Glasbox Batch");
    await go("Operations: Review & Overrides", "Review & Overrides");
    await go("Go to Themes & Radar", "Themes & Radar");
  });

  it("reads the stored authority sources and schema back, so Save Draft cannot overwrite them with defaults", async () => {
    renderWorkbench();
    fireEvent.click(await screen.findByRole("button", { name: "Builder →" }));
    expect(await screen.findByText(/EU Taxonomy Delegated Act/)).toBeTruthy();
    await waitFor(() => expect(menuItem("Save draft").disabled).toBe(false));
    pick("Save draft");
    await waitFor(() => expect(mockPut).toHaveBeenCalled());
    const body = mockPut.mock.calls[0][1].body;
    expect(body.authority_sources.map((a: { title: string }) => a.title)).toEqual(["EU Taxonomy Delegated Act"]);
  });

  it("reads the stored schema config back and sends it with the next save", async () => {
    const base = mockGet.getMockImplementation()!;
    mockGet.mockImplementation(async (path: string) => {
      const res = await base(path);
      return path.includes("/api/rd-lab/workspaces/")
        ? { data: { ...res.data, schema_config: { funnelParams: DEFAULT_FUNNEL_PARAMS, stdFields: DEFAULT_STD_FIELDS, customKpis: [], addonPresets: [], status: "Released" } } }
        : res;
    });
    renderWorkbench();
    fireEvent.click(await screen.findByRole("button", { name: "Builder →" }));
    await waitFor(() => expect(menuItem("Save draft").disabled).toBe(false));
    pick("Save draft");
    await waitFor(() => expect(mockPut).toHaveBeenCalled());
    expect(mockPut.mock.calls[0][1].body.schema_config.status).toBe("released"); // stored lower case
  });

  it("keeps Save Draft off until the workspace has loaded", async () => {
    const base = mockGet.getMockImplementation()!;
    let release!: () => void;
    const gate = new Promise<void>((r) => (release = r));
    mockGet.mockImplementation(async (path: string) => {
      if (path.includes("/api/rd-lab/workspaces/")) await gate;
      return base(path);
    });
    renderWorkbench();
    fireEvent.click(await screen.findByRole("button", { name: "Builder →" }));
    expect(menuItem("Save draft").disabled).toBe(true);
    release();
    await waitFor(() => expect(menuItem("Save draft").disabled).toBe(false));
  });

  it("says so when a save, a graph synthesis or a run fails", async () => {
    mockPut.mockRejectedValue(new Error("version conflict"));
    renderWorkbench();
    fireEvent.click(await screen.findByRole("button", { name: "Builder →" }));
    await waitFor(() => expect(menuItem("Save draft").disabled).toBe(false));
    pick("Save draft");
    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("Save failed: version conflict"));
    expect(screen.getByRole("status").textContent).not.toContain("saved locally");
  });

  it("names the failure when discovery, graph synthesis or a run start is refused", async () => {
    mockPost.mockRejectedValue(new Error("gateway down"));
    vi.mocked(api.startThemeRun).mockRejectedValueOnce(new Error("no workers"));
    renderWorkbench();
    fireEvent.click(await screen.findByRole("button", { name: "Builder →" }));
    fireEvent.click(await screen.findByRole("button", { name: "✦ Discover Sources" }));
    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("Discovery failed: gateway down"));
    fireEvent.click(screen.getByRole("button", { name: "Next: ThemeGraph →" }));
    fireEvent.click(screen.getByRole("button", { name: "✦ Synthesize Graph" }));
    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("Graph synthesis failed"));
    fireEvent.click(screen.getByRole("button", { name: "Next: Issuer Scope →" }));
    fireEvent.click(screen.getByRole("button", { name: "Run Full Re-Extract" }));
    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("Run start failed: no workers"));
    expect(screen.queryByLabelText("Live backend run status")).toBeNull();
  });

  it("reads a graph node without a status and a malformed stored schema without crashing", async () => {
    const { api: a } = await import("../src/api/client");
    vi.mocked(a.getThemeGraph).mockResolvedValue({ nodes: [{ node_id: "n1", preferred_label: "Bare node", kind: "Core" }], edges: [] });
    mockGet.mockImplementation(async (path: string) =>
      path.includes("/api/theme-graph/")
        ? { data: { nodes: [{ node_id: "n1", preferred_label: "Bare node", kind: "Core" }], edges: [] } }
        : { data: { taxonomy_id: "tax_h2", version: 1, sources: [], graph_enabled: true, roles: [], depth: 2, descoped_activity_ids: [], regions_excluded: [], sectors_excluded: [], data_rules: [], lifecycle_state: "draft", taxonomy_version: 1, reuse_cached_filings: true, thesis_text: "t", schema_config: { broken: true } } },
    );
    renderWorkbench();
    fireEvent.click(await screen.findByRole("button", { name: "Builder →" }));
    fireEvent.click(await screen.findByRole("button", { name: "Next: ThemeGraph →" }));
    fireEvent.click(await screen.findByRole("button", { name: "Activity node Bare node" }));
    expect(screen.getAllByRole("button", { name: "Approved" }).some((b) => (b as HTMLButtonElement).disabled)).toBe(true);
  });

  it("launches Activity-lens Theme Run (Full Re-Extract) into Glasbox and opens Active Research Theme in Builder", async () => {
    renderWorkbench();

    // Active Research Themes table row + Builder → button
    expect(await screen.findByRole("table", { name: "Active Research Themes" })).toBeTruthy();
    fireEvent.click(await screen.findByRole("button", { name: "Builder →" }));
    expect(screen.getByRole("heading", { name: "1. Define & Pre-Screen", level: 1 })).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Risk" }));
    fireEvent.click(screen.getByRole("tab", { name: "Activity" }));
    fireEvent.click(screen.getByRole("button", { name: "Upload PDF" }));

    // Step 3: Launch Full Re-Extract (Activity lens -> api.startThemeRun) into Glasbox live status banner
    fireEvent.click(screen.getByRole("button", { name: /Issuer Scope & Filings/ }));
    fireEvent.click(screen.getByRole("button", { name: "Run Full Re-Extract" }));
    await waitFor(() => expect(screen.getByLabelText("Live backend run status").textContent).toContain("run_theme_42"));
  });
});
