import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../src/api/client";
import { latestRun } from "../src/lib/themeLab";
import { WorkbenchShell } from "../src/components/workbench/WorkbenchShell";
import { ThemeLab } from "../src/pages/ThemeLab";
import { PanelHost } from "./PanelHost";

// Glasbox shows a run's stored status and stage rows, Attach PDF stores a filing, Release Schema goes through the save (spec theme-lab-real-data, slice 3).

const mockGet = vi.fn();
const mockPost = vi.fn();
const mockPut = vi.fn();

vi.mock("../src/api/client", () => ({
  api: {
    listTaxonomies: vi.fn(),
    getEmergingThemesRadar: vi.fn().mockResolvedValue({ themes: [] }),
    listRuns: vi.fn(),
    getRun: vi.fn(),
    getThemeResults: vi.fn(),
    getThemeGraph: vi.fn().mockResolvedValue({ nodes: [], edges: [] }),
    getThemeReviewQueue: vi.fn().mockResolvedValue({ pending: [], decided: [] }),
    listDocuments: vi.fn(),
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

const stage = (status: string) => ({ status, done_fields: 0, total_fields: null });
const company = (id: string, ...done: string[]) => ({
  company_id: id, name: `Co ${id}`, percent: null,
  stages: Object.fromEntries(["read", "find", "extract", "check", "combine"].map((s) => [s, stage(done.includes(s) ? "done" : "not_reached")])),
});
let progress: { companies: ReturnType<typeof company>[] };

const workspace = (over: Record<string, unknown> = {}) => ({
  taxonomy_id: "tax_a", version: 1, sources: [], graph_enabled: true, roles: [], depth: 2, descoped_activity_ids: [], regions_excluded: [],
  sectors_excluded: [], data_rules: [], lifecycle_state: "draft", taxonomy_version: 1, reuse_cached_filings: true, universe_source_id: "u1",
  thesis_text: "t", ...over,
});

beforeEach(() => {
  progress = { companies: [] };
  mockGet.mockReset();
  mockPost.mockReset();
  mockPut.mockReset();
  vi.mocked(api.listTaxonomies).mockResolvedValue({
    taxonomies: [{ taxonomy_id: "tax_a", name: "Theme A", version: 1, status: "draft", derivation_method: "manual", theme: { description: "A", activities: [] } }],
  } as never);
  vi.mocked(api.listRuns).mockResolvedValue({ runs: [{ run_id: "run_1", status: "completed", created_at: "2026-12-01", failed_count: 0, params: { taxonomy_id: "tax_a" } }] });
  vi.mocked(api.getRun).mockResolvedValue({ run_id: "run_1", status: "completed", company_count: 3, failed_count: 0 } as never);
  vi.mocked(api.getThemeResults).mockResolvedValue({ results: [] } as never);
  vi.mocked(api.listDocuments).mockResolvedValue({ documents: [], registered: [] });
  mockGet.mockImplementation(async (path: string) => {
    if (path === "/api/rd-lab/universe-sources") return { data: { sources: [{ source_id: "u1", name: "U1", company_count: 1 }] } };
    if (path === "/api/rd-lab/universe-sources/{source_id}/companies") return { data: [{ company_id: "c1", name: "Nel ASA", region: "Europe", sector: "Industrials" }] };
    if (path.includes("/api/theme-graph/")) return { data: { nodes: [], edges: [] } };
    if (path === "/api/runs/{run_id}/progress") return { data: progress };
    return { data: workspace() };
  });
  mockPost.mockImplementation(async (path: string) =>
    path.endsWith("/prefilter-cascade")
      ? { data: { remaining_company_ids: ["c1"], steps: [] } }
      : { data: { total_companies: 1, excluded_pre_funnel: 0, db_reused: 0, entering_funnel: 1, impacts: [] } });
  mockPut.mockResolvedValue({ data: workspace() });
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
async function open(name: string | RegExp) {
  fireEvent.click((await screen.findAllByRole("button", { name: /^Theme [A-C]$/ }))[0]);
  fireEvent.click(await screen.findByRole("button", { name }));
}

describe("latestRun", () => {
  it("is the newest run of the taxonomy, whatever its status", () => {
    const r = (run_id: string, status: string, created_at: string, taxonomy_id = "t") => ({ run_id, status, created_at, failed_count: 0, params: { taxonomy_id } });
    expect(latestRun([r("a", "completed", "2026-12-01"), r("b", "running", "2026-12-02"), r("c", "completed", "2026-12-03", "x")], "t")?.run_id).toBe("b");
    expect(latestRun([], "t")).toBeNull();
  });
});

describe("Glasbox from the run", () => {
  it("counts the companies that finished each of the five stages", async () => {
    progress = { companies: [company("a", "read", "find", "extract"), company("b", "read", "find"), company("c", "read")] };
    renderLab();
    fireEvent.click(await screen.findByRole("button", { name: "Glasbox Batch" }));
    await screen.findByText("Latest run", { exact: false });
    const counts = ["read", "find", "extract", "check", "combine"].map((s) => document.querySelector(`[data-stage="${s}"] .val`)?.textContent);
    expect(counts).toEqual(["3", "2", "1", "0", "0"]);
  });

  it("says there is no stage detail for a run without stage rows, next to its status and company count", async () => {
    renderLab();
    fireEvent.click(await screen.findByRole("button", { name: "Glasbox Batch" }));
    expect(await screen.findByText("No stage detail for this run.")).toBeTruthy();
    const status = within(screen.getByRole("status", { name: "Live backend run status" }));
    expect(status.getByText("completed")).toBeTruthy();
    expect(status.getByText("3 companies")).toBeTruthy();
    expect(screen.queryByText("not_reached")).toBeNull();
  });

  it("shows no stage detail for a completed run whose stages the endpoint filled in as all done", async () => {
    const all = ["read", "find", "extract", "check", "combine"];
    progress = { companies: [company("a", ...all), company("b", ...all), company("c", ...all)] };
    renderLab();
    fireEvent.click(await screen.findByRole("button", { name: "Glasbox Batch" }));
    expect(await screen.findByText("No stage detail for this run.")).toBeTruthy();
    expect(document.querySelector("[data-stage]")).toBeNull();
  });

  it("shows no stage detail for a running run whose stages the endpoint filled in as not reached", async () => {
    vi.mocked(api.getRun).mockResolvedValue({ run_id: "run_1", status: "running", company_count: 3, failed_count: 0 } as never);
    progress = { companies: [company("a"), company("b"), company("c")] };
    renderLab();
    fireEvent.click(await screen.findByRole("button", { name: "Glasbox Batch" }));
    expect(await screen.findByText("No stage detail for this run.")).toBeTruthy();
    expect(screen.queryByText("not_reached")).toBeNull();
  });

  it("shows the stages of a completed run that stored real events", async () => {
    progress = { companies: [company("a", "read", "find", "extract", "check", "combine"), company("b", "read", "find", "extract", "check")] };
    renderLab();
    fireEvent.click(await screen.findByRole("button", { name: "Glasbox Batch" }));
    await screen.findByText("Latest run", { exact: false });
    expect(document.querySelector('[data-stage="combine"] .val')?.textContent).toBe("1");
  });

  it("has no Advance Stage or Retry Issuer, and nothing on any screen says it is not connected", async () => {
    renderLab();
    fireEvent.click(await screen.findByRole("button", { name: "Glasbox Batch" }));
    await screen.findByText("No stage detail for this run.");
    expect(screen.queryByRole("button", { name: /Advance Stage/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Retry Issuer/ })).toBeNull();
    for (const name of ["Review & Overrides", "Portfolios & Export"]) {
      fireEvent.click(screen.getByRole("button", { name }));
      expect(document.querySelector('[title^="Not connected yet"]')).toBeNull();
    }
  });

  it("says so for a theme with no run", async () => {
    vi.mocked(api.listRuns).mockResolvedValue({ runs: [] });
    renderLab();
    fireEvent.click(await screen.findByRole("button", { name: "Glasbox Batch" }));
    expect(await screen.findByText(/No run for this theme yet/)).toBeTruthy();
  });
});

describe("Step 3 filings", () => {
  const pdf = () => new File(["%PDF"], "annual-report.pdf", { type: "application/pdf" });

  it("has no Bulk Import or Crawl Missing Filings, and nothing marked not connected", async () => {
    renderLab();
    await open(/Issuer Scope & Filings/);
    await screen.findByText("Nel ASA");
    expect(screen.queryByRole("button", { name: /Bulk Import|Crawl Missing/ })).toBeNull();
    expect(document.querySelector('[title^="Not connected yet"]')).toBeNull();
  });

  it("uploads the file under the row's company and shows the stored name", async () => {
    const stored: { doc_type: string; filename: string }[] = [];
    vi.mocked(api.listDocuments).mockImplementation(async () => ({ documents: stored, registered: [] }));
    vi.mocked(api.uploadDocument).mockImplementation(async () => {
      stored.push({ doc_type: "10-K", filename: "annual-report.pdf" });
      return { path: "/data/documents/c1/10-K/annual-report.pdf" };
    });
    renderLab();
    await open(/Issuer Scope & Filings/);
    await screen.findByText("Nel ASA");
    fireEvent.change(screen.getByLabelText("Attach PDF for Nel ASA"), { target: { files: [pdf()] } });
    expect(await screen.findByText("annual-report.pdf")).toBeTruthy();
    expect(api.uploadDocument).toHaveBeenCalledWith("c1", "10-K", expect.objectContaining({ name: "annual-report.pdf" }));
  });

  it("shows the name of a filing stored earlier", async () => {
    vi.mocked(api.listDocuments).mockResolvedValue({ documents: [{ doc_type: "10-K", filename: "stored.pdf" }], registered: [] });
    renderLab();
    await open(/Issuer Scope & Filings/);
    expect(await screen.findByText("stored.pdf")).toBeTruthy();
    expect(api.listDocuments).toHaveBeenCalledWith("c1");
  });

  it("shows the server's refusal verbatim and no file name", async () => {
    vi.mocked(api.uploadDocument).mockRejectedValue(new Error("413: File is larger than the 50 MB upload limit."));
    renderLab();
    await open(/Issuer Scope & Filings/);
    await screen.findByText("Nel ASA");
    fireEvent.change(screen.getByLabelText("Attach PDF for Nel ASA"), { target: { files: [pdf()] } });
    expect((await screen.findByRole("alert")).textContent).toBe("File is larger than the 50 MB upload limit.");
    expect(screen.queryByText("annual-report.pdf")).toBeNull();
  });
});

describe("Release Schema", () => {
  it("saves the schema as released and says so only after the server answered", async () => {
    let answer!: () => void;
    mockPut.mockImplementation(() => new Promise((r) => (answer = () => r({ data: workspace() }))));
    renderLab();
    await open("Next: Theme Graph");
    fireEvent.click(screen.getByRole("tab", { name: /Schema/ }));
    fireEvent.click(screen.getByRole("button", { name: "Release Schema" }));
    await waitFor(() => expect(mockPut).toHaveBeenCalled());
    expect(mockPut.mock.calls[0][1].body.schema_config.status).toBe("released");
    expect(screen.queryByText("Schema released.")).toBeNull();
    answer();
    expect(await screen.findByText("Schema released.")).toBeTruthy();
  });

  it("sends one PUT for a double click", async () => {
    mockPut.mockImplementation(() => new Promise(() => {}));
    renderLab();
    await open("Next: Theme Graph");
    fireEvent.click(screen.getByRole("tab", { name: /Schema/ }));
    const button = screen.getByRole("button", { name: "Release Schema" });
    fireEvent.click(button);
    await waitFor(() => expect((button as HTMLButtonElement).disabled).toBe(true));
    fireEvent.click(button);
    expect(mockPut).toHaveBeenCalledTimes(1);
  });

  it("reads a stored released schema back as Released", async () => {
    const base = mockGet.getMockImplementation()!;
    mockGet.mockImplementation(async (path: string) => {
      const res = await base(path);
      return path.includes("/api/rd-lab/workspaces/")
        ? { data: workspace({ schema_config: { funnelParams: { k1: 1 }, stdFields: [], customKpis: [], addonPresets: [], status: "released" } }) }
        : res;
    });
    renderLab();
    await open("Next: Theme Graph");
    expect(await screen.findByText("Schema: Released")).toBeTruthy();
  });
});
