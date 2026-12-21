import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, useLocation, useNavigate } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../src/api/client";
import { readStoredDataRules, storedDataRules } from "../src/lib/themeLab";
import { readThemeGraph } from "../src/lib/useThemeGraph";
import { WorkbenchShell } from "../src/components/workbench/WorkbenchShell";
import { ThemeLab } from "../src/pages/ThemeLab";
import { PanelHost } from "./PanelHost";

// Theme Lab's address, what Save Draft reads back and writes, the empty graph and the BoM cells (spec theme-lab-real-data, slice 4).

const mockGet = vi.fn();
const mockPost = vi.fn();
const mockPut = vi.fn();

vi.mock("../src/api/client", () => ({
  api: {
    listTaxonomies: vi.fn(),
    getEmergingThemesRadar: vi.fn().mockResolvedValue({ themes: [] }),
    listRuns: vi.fn().mockResolvedValue({ runs: [] }),
    getRun: vi.fn(),
    getThemeResults: vi.fn().mockResolvedValue({ results: [] }),
    getThemeReviewQueue: vi.fn().mockResolvedValue({ pending: [], decided: [] }),
    listDocuments: vi.fn().mockResolvedValue({ documents: [], registered: [] }),
    uploadDocument: vi.fn(),
  },
}));
vi.mock("../src/api/typedClient", () => ({
  typedApi: { GET: (...a: unknown[]) => mockGet(...a), POST: (...a: unknown[]) => mockPost(...a), PUT: (...a: unknown[]) => mockPut(...a) },
  unwrap: <T,>(res: { data?: T; error?: unknown }): T => {
    if (res.error) throw res.error;
    return res.data as T;
  },
}));
vi.mock("../src/lib/reviewer", () => ({ useMe: () => ({ user_id: "analyst1", role: "analyst" }) }));

const theme = (id: string, name: string) => ({
  taxonomy_id: id, name, version: 1, status: "draft", derivation_method: "manual", theme: { description: name, activities: [] },
});
const workspace = (over: Record<string, unknown> = {}) => ({
  taxonomy_id: "tax_a", version: 1, sources: [], graph_enabled: true, roles: [], depth: 2, descoped_activity_ids: [], regions_excluded: [],
  sectors_excluded: [], data_rules: [], inclusion_rules: [], exclusion_rules: [], lifecycle_state: "draft", taxonomy_version: 1,
  reuse_cached_filings: true, universe_source_id: null, thesis_text: "", ...over,
});
const dataRule = (id: string, over: Record<string, unknown> = {}) => ({
  rule_id: id, label: `Rule ${id}`, field: "Revenue ($M)", operator: "gte", value: 100, keep_missing: false, enabled: true, coverage_mode: "rev_100", ...over,
});

let workspaces: Record<string, ReturnType<typeof workspace>>;
let boms: unknown[];
let bomAnswer: { data?: unknown; error?: unknown; response?: { status: number } } | null;

beforeEach(() => {
  workspaces = { tax_a: workspace(), tax_b: workspace({ taxonomy_id: "tax_b" }) };
  boms = [];
  bomAnswer = null;
  mockGet.mockReset();
  mockPost.mockReset();
  mockPut.mockReset();
  vi.mocked(api.listTaxonomies).mockResolvedValue({ taxonomies: [theme("tax_a", "Theme A"), theme("tax_b", "Theme B")] } as never);
  mockGet.mockImplementation(async (path: string, init?: { params?: { path?: { taxonomy_id?: string } } }) => {
    if (path === "/api/rd-lab/universe-sources") return { data: { sources: [] } };
    if (path.startsWith("/api/theme-graph/")) return { data: { taxonomy_id: "tax_a", version: 1, taxonomy_status: "draft", nodes: [], edges: [], entries: [] } };
    if (path.startsWith("/api/boms/")) return bomAnswer ?? { data: boms };
    return { data: workspaces[init?.params?.path?.taxonomy_id ?? "tax_a"] };
  });
  mockPost.mockResolvedValue({ data: { remaining_company_ids: [], steps: [] } });
  mockPut.mockResolvedValue({ data: workspace() });
});

afterEach(cleanup);

function Probe() {
  const location = useLocation();
  const navigate = useNavigate();
  return (
    <>
      <output data-testid="address">{location.pathname + location.search}</output>
      <button type="button" onClick={() => navigate(-1)}>history back</button>
    </>
  );
}
const address = () => screen.getByTestId("address").textContent;

function renderLab(entry = "/rdLab") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <MemoryRouter initialEntries={[entry]}>
      <QueryClientProvider client={qc}>
        <PanelHost>
          <Probe />
          <WorkbenchShell leftPane="page" listW={228} onListW={() => {}} rightPane={null} onPick={() => {}}>
            <ThemeLab canAsk />
          </WorkbenchShell>
        </PanelHost>
      </QueryClientProvider>
    </MemoryRouter>,
  );
}
async function save() {
  if (!screen.queryByRole("menu")) fireEvent.click(await screen.findByRole("button", { name: "Save / Publish" }));
  fireEvent.click(await screen.findByRole("menuitem", { name: "Save draft" }));
  await waitFor(() => expect(mockPut).toHaveBeenCalled());
  return mockPut.mock.calls.at(-1)![1] as { params: { path: { taxonomy_id: string } }; body: Record<string, unknown> };
}

describe("the address", () => {
  it("holds the theme, screen and step, and Back goes to the step before", async () => {
    renderLab();
    fireEvent.click((await screen.findAllByRole("button", { name: "Builder →" }))[1]);
    await waitFor(() => expect(address()).toBe("/rdLab?theme=tax_b&screen=builder&step=1"));
    fireEvent.click(await screen.findByRole("button", { name: /Next: ThemeGraph/ }));
    await waitFor(() => expect(address()).toBe("/rdLab?theme=tax_b&screen=builder&step=2"));
    fireEvent.click(screen.getAllByRole("button", { name: /Issuer Scope/ })[0]);
    await waitFor(() => expect(address()).toBe("/rdLab?theme=tax_b&screen=builder&step=3"));
    expect(screen.getByRole("heading", { name: /3\. Issuer Scope/, level: 1 })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "history back" }));
    await waitFor(() => expect(address()).toBe("/rdLab?theme=tax_b&screen=builder&step=2"));
  });

  it("opens the screen and step it names, for the theme it names", async () => {
    renderLab("/rdLab?theme=tax_b&screen=research&step=2");
    expect(await screen.findByRole("heading", { name: "2. Design & Method", level: 1 })).toBeTruthy();
    await waitFor(() => expect((screen.getByLabelText("Active theme") as HTMLSelectElement).value).toBe("tax_b"));
  });

  it("still opens an older address that names the screen in the path", async () => {
    renderLab("/rdLab/research/2");
    expect(await screen.findByRole("heading", { name: "2. Design & Method", level: 1 })).toBeTruthy();
  });
});

describe("Save Draft and a theme's stored values", () => {
  it("shows the stored thesis and no hydrogen rule, and writes the stored rules back", async () => {
    workspaces.tax_a = workspace({
      thesis_text: "Grid batteries.",
      inclusion_rules: ["Cell manufacturing", "Pack assembly", "Recycling"],
      exclusion_rules: ["Coal power"],
      data_rules: [dataRule("r1"), dataRule("r2", { field: "Market cap ($M)", operator: "lte", value: 5000, keep_missing: true, coverage_mode: "rev_capex_100" })],
    });
    renderLab("/rdLab?theme=tax_a&screen=builder&step=1");
    await waitFor(() => expect((screen.getByLabelText("Thesis and Scope Description") as HTMLTextAreaElement).value).toBe("Grid batteries."));
    expect(screen.queryByText("PEM & Alkaline Electrolysers")).toBeNull();
    expect(screen.getByText("Cell manufacturing")).toBeTruthy();
    const { body } = await save();
    expect(body.inclusion_rules).toEqual(["Cell manufacturing", "Pack assembly", "Recycling"]);
    expect(body.exclusion_rules).toEqual(["Coal power"]);
    expect(body.thesis_text).toBe("Grid batteries.");
    expect(body.data_rules).toEqual([dataRule("r1"), dataRule("r2", { field: "Market cap ($M)", operator: "lte", value: 5000, keep_missing: true, coverage_mode: "rev_capex_100" })]);
  });

  it("saves a rule added in Theme Lab in the backend rule shape", async () => {
    workspaces.tax_a = workspace({ thesis_text: "Loaded." });
    renderLab("/rdLab?theme=tax_a&screen=builder&step=1");
    await waitFor(() => expect((screen.getByLabelText("Thesis and Scope Description") as HTMLTextAreaElement).value).toBe("Loaded."));
    fireEvent.change(screen.getByLabelText("Rule value"), { target: { value: "250" } });
    fireEvent.click(screen.getByRole("button", { name: /Add rule/ }));
    const { body } = await save();
    const [rule] = body.data_rules as Record<string, unknown>[];
    expect(rule).toMatchObject({ operator: "gte", value: 250, keep_missing: true, enabled: true, coverage_mode: "rev_capex_100" });
    expect(typeof rule.rule_id).toBe("string");
    expect(typeof rule.label).toBe("string");
    expect(rule).not.toHaveProperty("op");
    expect(rule).not.toHaveProperty("missingPolicy");
  });

  it("shows no region excluded for a theme that has none after switching from one that has", async () => {
    workspaces.tax_a = workspace({ regions_excluded: ["Europe"], sectors_excluded: ["Energy"], market_cap_min_usd_m: 500, reuse_cached_filings: false });
    renderLab("/rdLab?theme=tax_a&screen=builder&step=1");
    await waitFor(() => expect(screen.getByRole("button", { name: "Europe" }).getAttribute("aria-pressed")).not.toBe(null));
    await screen.findByRole("option", { name: "Theme B (v1)" });
    fireEvent.change(screen.getByLabelText("Active theme"), { target: { value: "tax_b" } });
    await waitFor(() => expect(address()).toContain("theme=tax_b"));
    await waitFor(() => expect((screen.getByLabelText("Market cap min ($M)") as HTMLInputElement).value).toBe(""));
    const { params, body } = await save();
    expect(params.path.taxonomy_id).toBe("tax_b");
    expect(body.regions_excluded).toEqual([]);
    expect(body.sectors_excluded).toEqual([]);
    expect(body.reuse_cached_filings).toBe(true);
  });
});

describe("a theme without a graph", () => {
  it("says so in Step 2 and asks for no 404", async () => {
    renderLab("/rdLab?theme=tax_a&screen=builder&step=2");
    expect(await screen.findByText("No graph yet. Synthesize one from Step 1.")).toBeTruthy();
  });

  it("reads an empty answer as no graph for the pages that tell the two apart", async () => {
    await expect(readThemeGraph("tax_a", 1)).rejects.toThrow("no graph");
    mockGet.mockResolvedValueOnce({ data: { nodes: [{ node_id: "n" }], edges: [], entries: [] } });
    await expect(readThemeGraph("tax_a", 1)).resolves.toMatchObject({ nodes: [{ node_id: "n" }] });
  });
});

describe("Research step 4", () => {
  const line = (component: string, central: number, unit: string, status = "approved") => ({ kind: "material", component, central, low: null, high: null, unit, status });

  it("reads Platinum and Iridium from the theme's BoM", async () => {
    boms = [{ bom_id: "b1", node_id: "n1", product: "PEM", label: "PEM stack", lines: [line("Platinum", 0.45, "kg/MW"), line("Iridium", 0.12, "g/kW")] }];
    renderLab("/rdLab?theme=tax_a&screen=research&step=4");
    expect(await screen.findByText("450 kg")).toBeTruthy();
    expect(screen.getByText("120 kg")).toBeTruthy();
  });

  it("shows a range as a range, not as its midpoint", async () => {
    boms = [{ bom_id: "b1", node_id: "n1", product: "PEM", label: "PEM stack", lines: [{ ...line("Iridium", 0, "kg/MW"), central: null, low: 1, high: 2.5 }] }];
    renderLab("/rdLab?theme=tax_a&screen=research&step=4");
    expect(await screen.findByText("1000–2500 kg")).toBeTruthy();
  });

  it("says the BoM could not be loaded when the request failed, and No BoM only for a 404", async () => {
    bomAnswer = { error: new Error("500: BoM service down"), response: { status: 500 } };
    renderLab("/rdLab?theme=tax_a&screen=research&step=4");
    await waitFor(() => expect(screen.getAllByText("BoM could not be loaded")).toHaveLength(2));
    expect(screen.queryByText("No BoM")).toBeNull();
    cleanup();
    bomAnswer = { error: new Error("404: no graph"), response: { status: 404 } };
    renderLab("/rdLab?theme=tax_a&screen=research&step=4");
    await waitFor(() => expect(screen.getAllByText("No BoM")).toHaveLength(2));
  });

  it("reads exactly No BoM for a theme without one", async () => {
    renderLab("/rdLab?theme=tax_a&screen=research&step=4");
    await waitFor(() => expect(screen.getAllByText("No BoM")).toHaveLength(2));
    expect(screen.queryByText(/ kg$/)).toBeNull();
  });

  it("has no Save Memo button in step 5", async () => {
    renderLab("/rdLab?theme=tax_a&screen=research&step=5");
    await screen.findByLabelText("IC thesis summary");
    expect(screen.queryByRole("button", { name: "Save Memo" })).toBeNull();
  });
});

describe("stored data rules", () => {
  it("reads the backend shape and the older Theme Lab shape, and keeps what Step 1 cannot edit", () => {
    const granular = { rule_id: "r_granular_graph", label: "Granular", field: "granular_activity", operator: "granular_graph_screen", value: null, keep_missing: true, enabled: false, coverage_mode: "rev_capex_100" };
    const old = { id: "old1", field: "Revenue ($M)", op: ">=", value: 10, unit: "$M", enabled: true, missingPolicy: "exclude" };
    const sets = { rule_id: "r_in", label: "Sector in", field: "sector", operator: "in", value: ["Energy"], keep_missing: true, enabled: true, coverage_mode: "rev_capex_100" };
    const read = readStoredDataRules([dataRule("r1"), old, granular, sets, null]);
    expect(read.rules.map((r) => [r.id, r.op, r.value, r.missingPolicy])).toEqual([["r1", ">=", 100, "exclude"], ["old1", ">=", 10, "exclude"]]);
    expect(read.granular).toBe(granular);
    expect(read.other).toEqual([sets]);
    const out = storedDataRules(read.rules, { raw: read.granular, active: false }, read.other);
    expect(out.map((r) => r.rule_id)).toEqual(["r_granular_graph", "r1", "old1", "r_in"]);
    expect(out[0]).toMatchObject({ enabled: false, operator: "granular_graph_screen" });
    expect(out[2]).toMatchObject({ operator: "gte", value: 10, keep_missing: false });
  });

  it("writes nothing for a theme with no rules and the Granular rule untouched", () => {
    expect(storedDataRules([], { raw: null, active: true }, [])).toEqual([]);
    expect(storedDataRules([], { raw: null, active: false }, [])).toHaveLength(1);
  });
});
