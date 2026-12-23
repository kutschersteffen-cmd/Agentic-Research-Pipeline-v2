import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../src/api/client";
import { cascadeRule, latestCompletedRun, matchRows, unmatchedRows } from "../src/lib/themeLab";
import { WorkbenchShell } from "../src/components/workbench/WorkbenchShell";
import { ThemeLab } from "../src/pages/ThemeLab";
import { PanelHost } from "./PanelHost";

// Theme Lab Step 3 and Step 4 read the saved universe, the server's cascade and the latest completed run (spec theme-lab-real-data, slice 1).

const mockGet = vi.fn();
const mockPost = vi.fn();

const taxonomy = (id: string, name: string) => ({
  taxonomy_id: id, name, version: 1, status: "draft", derivation_method: "manual",
  theme: { description: name, activities: [{ activity_id: "a1", name: "Activity", in_scope_description: "x", out_of_scope_description: "y", seed_keywords: [] }] },
});

vi.mock("../src/api/client", () => ({
  api: {
    listTaxonomies: vi.fn(),
    getEmergingThemesRadar: vi.fn().mockResolvedValue({ themes: [] }),
    listRuns: vi.fn(),
    getThemeResults: vi.fn(),
    getThemeGraph: vi.fn().mockResolvedValue({ nodes: [], edges: [] }),
  },
}));

vi.mock("../src/api/typedClient", () => ({
  typedApi: { GET: (...a: unknown[]) => mockGet(...a), POST: (...a: unknown[]) => mockPost(...a), PUT: vi.fn() },
  unwrap: <T,>(res: { data?: T; error?: unknown }): T => {
    if (res.error) throw res.error;
    return res.data as T;
  },
}));
vi.mock("../src/lib/reviewer", () => ({ useMe: () => ({ user_id: "analyst-1", role: "analyst" }) }));

const COMPANIES = [
  { company_id: "c1", name: "Nel ASA", region: "Europe", sector: "Industrials" },
  { company_id: "c2", name: "Plug Power", region: "North America", sector: "Industrials" },
  { company_id: "c3", name: "ITM Power", region: "Europe", sector: "Industrials" },
];
const REMAINING: Record<string, string[]> = { tax_a: ["c1", "c3"], tax_b: ["c2"] };

const match = (id: string, name: string, estimate: string, confidence: number, share: number | null) => ({
  company_id: id, name, activity_id: "a1", exposure_estimate: estimate, confidence, adjudicator_rationale: `${name} rationale`,
  revenue_exposure: share === null ? null : { revenue: { value_pct: share } },
});

beforeEach(() => {
  mockGet.mockReset();
  mockPost.mockReset();
  vi.mocked(api.listTaxonomies).mockResolvedValue({ taxonomies: [taxonomy("tax_a", "Theme A"), taxonomy("tax_b", "Theme B"), taxonomy("tax_c", "Theme C")] } as never);
  vi.mocked(api.listRuns).mockResolvedValue({ runs: [] });
  mockGet.mockImplementation(async (path: string, opts: { params?: { path?: Record<string, string> } }) => {
    if (path === "/api/rd-lab/universe-sources") return { data: { sources: [{ source_id: "portfolio:p1", name: "P1", company_count: 3 }] } };
    if (path === "/api/rd-lab/universe-sources/{source_id}/companies") return { data: COMPANIES };
    if (path.includes("/api/theme-graph/")) return { data: { nodes: [], edges: [] } };
    return {
      data: {
        taxonomy_id: opts.params?.path?.taxonomy_id, version: 1, sources: [], graph_enabled: true, roles: [], depth: 2, descoped_activity_ids: [],
        regions_excluded: [], sectors_excluded: [], data_rules: [], lifecycle_state: "draft", taxonomy_version: 1, reuse_cached_filings: true,
        universe_source_id: opts.params?.path?.taxonomy_id === "tax_c" ? null : "portfolio:p1", thesis_text: "t",
        market_cap_min_usd_m: opts.params?.path?.taxonomy_id === "tax_a" ? 100 : null,
      },
    };
  });
  mockPost.mockImplementation(async (path: string, opts: { params: { path: { taxonomy_id: string } } }) => {
    const remaining = REMAINING[opts.params.path.taxonomy_id] ?? [];
    if (path.endsWith("/prefilter-cascade")) {
      return { data: { remaining_company_ids: remaining, steps: [{ step_id: "universe", label: "Universe pool", removed_count: 0, remaining_count: 3 }] } };
    }
    return { data: { total_companies: 3, excluded_pre_funnel: 3 - remaining.length, db_reused: 0, entering_funnel: remaining.length, impacts: [] } };
  });
});

afterEach(cleanup);

function renderLab() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <MemoryRouter initialEntries={["/rdLab"]}>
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

async function openStep(step: 3 | 4) {
  fireEvent.click((await screen.findAllByRole("button", { name: /^Theme [A-C]$/ }))[0]);
  if (step === 3) {
    fireEvent.click(await screen.findByRole("button", { name: "Next: Theme Graph" }));
    fireEvent.click(screen.getByRole("button", { name: "Next: Schema" }));
    fireEvent.click(screen.getByRole("button", { name: "Next: Issuer Scope" }));
  } else {
    fireEvent.click(screen.getByRole("button", { name: /Analytics & Ratify/ }));
  }
}

const rowIds = () => [...document.querySelectorAll("tr[data-company-id]")].map((r) => r.getAttribute("data-company-id"));
const cells = (key: string) => [...document.querySelectorAll(`tr[data-company-id]`)].map((r) => r.textContent).filter((t) => t?.includes(key));

describe("Theme Lab data helpers", () => {
  it("picks the newest completed run of the taxonomy", () => {
    const run = (run_id: string, status: string, created_at: string, taxonomy_id = "t") => ({ run_id, status, created_at, failed_count: 0, params: { taxonomy_id } });
    const runs = [run("old", "completed", "2026-12-01"), run("new", "completed", "2026-12-03"), run("live", "running", "2026-12-04"), run("other", "completed", "2026-12-05", "x")];
    expect(latestCompletedRun(runs, "t")?.run_id).toBe("new");
    expect(latestCompletedRun(runs, "none")).toBeNull();
  });

  it("reads each match as bucket, share and confidence, and never turns a missing share into 0%", () => {
    const rows = matchRows([match("c1", "A", "pure_play", 0.91, 0.96), match("c2", "B", "none", 0.7, null), match("c3", "C", "weird", 0.5, 0)]);
    expect(rows.map((r) => [r.bucket, r.revenueLabel, r.confidenceLabel])).toEqual([
      ["High", "96%", "0.91"],
      ["None", "Not Disclosed", "0.70"],
      ["None", "0%", "0.50"],
    ]);
    expect(unmatchedRows([{ id: "c1", name: "A", region: "", sector: "", mcapM: null }])[0]).toMatchObject({ bucket: null, revenueLabel: "Not Yet Run" });
  });

  it("sends a Step 1 data rule in the backend's rule shape", () => {
    expect(cascadeRule({ id: "r1", field: "Revenue ($M)", op: ">=", value: 100, unit: "$M", enabled: true, missingPolicy: "exclude" })).toMatchObject({
      rule_id: "r1", operator: "gte", value: 100, keep_missing: false, enabled: true,
    });
  });
});

describe("Theme Lab Step 3 and Step 4 from the API", () => {
  it("Step 3 lists the issuers that pass the cascade and reads the Impact Bar from preflight, per theme", async () => {
    renderLab();
    await openStep(3);
    await waitFor(() => expect(rowIds()).toEqual(["c1", "c3"]));
    const bar = within(screen.getByLabelText("Pre-flight impact"));
    expect(bar.getByText("Filtered out").nextSibling?.textContent).toBe("1");
    expect(bar.getByText("To be read").nextSibling?.textContent).toBe("2");

    fireEvent.change(screen.getByLabelText("Active theme"), { target: { value: "tax_b" } });
    await waitFor(() => expect(rowIds()).toEqual(["c2"]));
    expect(within(screen.getByLabelText("Pre-flight impact")).getByText("Filtered out").nextSibling?.textContent).toBe("2");
  });

  it("Step 3 applies an unsaved region edit to the rows and asks for a save instead of showing stale pre-flight counts", async () => {
    renderLab();
    fireEvent.click((await screen.findAllByRole("button", { name: /^Theme [A-C]$/ }))[0]);
    fireEvent.click(await screen.findByRole("button", { name: "Europe" }));
    fireEvent.click(await screen.findByRole("button", { name: "Next: Theme Graph" }));
    fireEvent.click(screen.getByRole("button", { name: "Next: Schema" }));
    fireEvent.click(screen.getByRole("button", { name: "Next: Issuer Scope" }));
    await waitFor(() => expect(rowIds()).toEqual(["c1", "c3"]));
    expect(await screen.findByText("Save Draft to update the pre-flight counts.")).toBeTruthy();
    expect(screen.queryByLabelText("Pre-flight impact")).toBeNull();
    const cascadeCalls = mockPost.mock.calls.filter(([path]) => String(path).endsWith("/prefilter-cascade"));
    expect(cascadeCalls.at(-1)?.[1].body.regions_excluded).toEqual(["Europe"]);
    expect(mockPost.mock.calls.filter(([path]) => String(path).endsWith("/preflight"))).toHaveLength(1);
  });

  it("Step 3 shows no value of the theme viewed before: a theme without a market cap or universe starts empty", async () => {
    renderLab();
    await openStep(3);
    await waitFor(() => expect(rowIds()).toEqual(["c1", "c3"]));
    fireEvent.change(screen.getByLabelText("Active theme"), { target: { value: "tax_b" } });
    await waitFor(() => expect(rowIds()).toEqual(["c2"]));
    expect(await screen.findByLabelText("Pre-flight impact")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Active theme"), { target: { value: "tax_c" } });
    await screen.findByText("Pick a base index or portfolio in Define & Pre-Screen to list its issuers.");
    expect(rowIds()).toEqual([]);
  });

  it("Step 3 says why there are no issuers when the universe cannot be read", async () => {
    const base = mockGet.getMockImplementation()!;
    mockGet.mockImplementation(async (path: string, opts: never) => {
      if (path === "/api/rd-lab/universe-sources/{source_id}/companies") throw new Error("404: Unknown universe source: portfolio:p1");
      return base(path, opts);
    });
    renderLab();
    await openStep(3);
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("Unknown universe source"));
    expect(rowIds()).toEqual([]);
  });

  it("Step 4 lists the newest completed run's matches in order, with buckets, shares and the failed count", async () => {
    vi.mocked(api.listRuns).mockResolvedValue({
      runs: [
        { run_id: "r_old", status: "completed", created_at: "2026-12-01T00:00:00Z", failed_count: 0, params: { taxonomy_id: "tax_a" } },
        { run_id: "r_new", status: "completed", created_at: "2026-12-02T00:00:00Z", failed_count: 2, params: { taxonomy_id: "tax_a" } },
        { run_id: "r_live", status: "running", created_at: "2026-12-03T00:00:00Z", failed_count: 0, params: { taxonomy_id: "tax_a" } },
      ],
    });
    vi.mocked(api.getThemeResults).mockImplementation(async (id: string) => ({
      total: 3,
      results: id === "r_new"
        ? [match("c1", "Nel ASA", "pure_play", 0.91, 0.96), match("c3", "ITM Power", "significant", 0.7, null), match("c2", "Plug Power", "minor", 0.55, 0.1)]
        : [],
    }));
    renderLab();
    await openStep(4);
    await waitFor(() => expect(rowIds()).toEqual(["c1", "c3", "c2"]));
    expect(screen.getByText("2 failed in this run")).toBeTruthy();
    expect([...document.querySelectorAll("tr[data-company-id]")].map((r) => r.getAttribute("data-bucket"))).toEqual(["High", "Medium", "Low"]);
    expect(cells("Nel ASA")[0]).toContain("96%");
    expect(cells("Nel ASA")[0]).toContain("0.91");
    expect(cells("ITM Power")[0]).toContain("Not Disclosed");
    expect(api.getThemeResults).toHaveBeenCalledWith("r_new");
  });

  it("Step 4 reads Not Yet Run in every revenue-share cell while the theme has no completed run", async () => {
    renderLab();
    await openStep(4);
    await waitFor(() => expect(rowIds()).toEqual(["c1", "c3"]));
    expect(cells("").every((t) => t?.includes("Not Yet Run"))).toBe(true);
    expect(screen.queryByText(/failed in this run/)).toBeNull();
  });

  it("Step 4 says so when the run cannot be read", async () => {
    vi.mocked(api.listRuns).mockRejectedValue(new Error("500: runs unavailable"));
    renderLab();
    await openStep(4);
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("runs unavailable"));
  });
});
