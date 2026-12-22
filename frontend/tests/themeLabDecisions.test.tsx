import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../src/api/client";
import { applyOverrides, matchRows } from "../src/lib/themeLab";
import { WorkbenchShell } from "../src/components/workbench/WorkbenchShell";
import { ThemeLab } from "../src/pages/ThemeLab";
import { PanelHost } from "./PanelHost";

// Theme Lab decisions are stored by the server: the review queue, audited overrides and Approve Node (spec theme-lab-real-data, slice 2).

const mockGet = vi.fn();
const mockPost = vi.fn();
let role = "analyst";

vi.mock("../src/api/client", () => ({
  api: {
    listTaxonomies: vi.fn(),
    getEmergingThemesRadar: vi.fn().mockResolvedValue({ themes: [] }),
    listRuns: vi.fn(),
    getThemeResults: vi.fn(),
    getThemeGraph: vi.fn().mockResolvedValue({ nodes: [], edges: [] }),
    getThemeReviewQueue: vi.fn(),
    submitThemeReview: vi.fn(),
  },
}));
vi.mock("../src/api/typedClient", () => ({
  typedApi: { GET: (...a: unknown[]) => mockGet(...a), POST: (...a: unknown[]) => mockPost(...a), PUT: vi.fn() },
  unwrap: <T,>(res: { data?: T; error?: unknown }): T => {
    if (res.error) throw res.error;
    return res.data as T;
  },
}));
vi.mock("../src/lib/reviewer", () => ({ useMe: () => ({ user_id: "analyst1", role }) }));

const row = (item_key: string, name: string) => ({ item_key, company_id: item_key.split(":")[0], name, activity_name: "Electrolysers", exposure_estimate: "significant", confidence: 0.7, adjudicator_rationale: `${name} text` });
let pending: ReturnType<typeof row>[];
let decided: { item: ReturnType<typeof row>; decision: Record<string, unknown> }[];
let overrideLog: Record<string, unknown>[];
let version: number;
let graphStatus: string;
let graphSources: { title: string; quote: string }[];

const workspace = () => ({
  taxonomy_id: "tax_a", version, sources: [], graph_enabled: true, roles: [], depth: 2, descoped_activity_ids: [], regions_excluded: [],
  sectors_excluded: [], data_rules: [], lifecycle_state: "draft", taxonomy_version: 1, reuse_cached_filings: true, universe_source_id: null,
  thesis_text: "t", override_log: overrideLog,
});

beforeEach(() => {
  role = "analyst";
  pending = [row("c1:a1", "Nel ASA"), row("c2:a1", "Plug Power")];
  decided = [];
  overrideLog = [];
  version = 4;
  graphStatus = "proposed";
  graphSources = [{ title: "IEA", quote: "Stack intensity is 0.45 kg Pt/MW." }];
  mockGet.mockReset();
  mockPost.mockReset();
  vi.mocked(api.listTaxonomies).mockResolvedValue({
    taxonomies: [{ taxonomy_id: "tax_a", name: "Theme A", version: 1, status: "draft", derivation_method: "manual", theme: { description: "A", activities: [] } }],
  } as never);
  vi.mocked(api.listRuns).mockResolvedValue({ runs: [{ run_id: "run_1", status: "completed", created_at: "2026-12-01", failed_count: 0, params: { taxonomy_id: "tax_a" } }] });
  vi.mocked(api.getThemeResults).mockResolvedValue({
    results: [{ company_id: "c1", name: "Nel ASA", activity_id: "a1", exposure_estimate: "significant", confidence: 0.7, revenue_exposure: { revenue: { value_pct: 0.4 } } }],
  } as never);
  vi.mocked(api.getThemeReviewQueue).mockImplementation(async () => ({ pending, decided }) as never);
  vi.mocked(api.submitThemeReview).mockImplementation((async (_run: string, body: { item_key: string; decision: string; comment: string }) => {
    const item = pending.find((p) => p.item_key === body.item_key)!;
    pending = pending.filter((p) => p !== item);
    decided = [...decided, { item, decision: { decision: body.decision, comment: body.comment, user_id: "analyst1" } }];
    return { status: "recorded" };
  }) as never);
  mockGet.mockImplementation(async (path: string) => {
    if (path === "/api/rd-lab/universe-sources") return { data: { sources: [] } };
    if (path.includes("/api/theme-graph/")) return { data: { nodes: [{ node_id: "n1", preferred_label: "Stack", kind: "Core", status: graphStatus, sources: graphSources }], edges: [] } };
    return { data: workspace() };
  });
  mockPost.mockImplementation(async (path: string, opts: { body: Record<string, unknown> }) => {
    if (path.endsWith("/override")) {
      if (opts.body.expected_version !== version) throw new Error("409: Workspace changed since you loaded it (version 5). Reload.");
      overrideLog = [...overrideLog, { override_id: "o1", actor: "analyst1", at: "2026-12-21T06:00:00Z", ...opts.body }];
      version += 1;
      return { data: workspace() };
    }
    if (path.endsWith("/review")) {
      graphStatus = "approved";
      return { data: {} };
    }
    return { data: {} };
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

async function openReview() {
  fireEvent.click((await screen.findAllByRole("button", { name: /^Theme [A-C]$/ }))[0]);
  fireEvent.click(await screen.findByRole("button", { name: "Review & Overrides" }));
}
async function openStep4() {
  fireEvent.click((await screen.findAllByRole("button", { name: /^Theme [A-C]$/ }))[0]);
  fireEvent.click(await screen.findByRole("button", { name: /Analytics & Ratify/ }));
}
const btn = (name: string | RegExp) => screen.getByRole("button", { name }) as HTMLButtonElement;

describe("audited overrides in the rows", () => {
  it("shows the latest override of a company and activity as its bucket", () => {
    const rows = matchRows([{ company_id: "c1", name: "A", activity_id: "a1", exposure_estimate: "significant", confidence: 0.5 }]);
    const log = [
      { company_id: "c1", activity_id: "a1", new_tier: "High" },
      { company_id: "c1", activity_id: "a1", new_tier: "Low" },
      { company_id: "c9", activity_id: "a1", new_tier: "None" },
      { company_id: "c1", activity_id: "a1", new_tier: "weird" },
    ];
    expect(applyOverrides(rows, log)[0]).toMatchObject({ bucket: "Low", overridden: true });
    expect(applyOverrides(rows, [])[0]).toMatchObject({ bucket: "Medium" });
  });

  it("lets the later of an audited override and a reviewer's decision win", () => {
    const log = [{ company_id: "c1", activity_id: "a1", new_tier: "High", at: "2026-12-22T10:00:00Z" }];
    const match = { company_id: "c1", name: "A", activity_id: "a1", exposure_estimate: "none", confidence: 0.5 };
    const decidedAfter = matchRows([{ ...match, decided_at: "2026-12-22T11:00:00+00:00" }]);
    const decidedBefore = matchRows([{ ...match, decided_at: "2026-12-22T09:00:00+00:00" }]);
    expect(applyOverrides(decidedAfter, log)[0]).toMatchObject({ bucket: "None" });
    expect(applyOverrides(decidedBefore, log)[0]).toMatchObject({ bucket: "High", overridden: true });
  });
});

describe("Theme Lab Review screen", () => {
  it("posts one decision with the comment, then lists the item as decided with who decided it", async () => {
    renderLab();
    await openReview();
    expect(await screen.findByText("Nel ASA")).toBeTruthy();
    expect(btn("Approve").disabled).toBe(true); // no comment yet
    fireEvent.change(screen.getByLabelText("Review rationale"), { target: { value: "Checked the filing." } });
    fireEvent.click(btn("Approve"));
    await waitFor(() => expect(api.submitThemeReview).toHaveBeenCalledTimes(1));
    expect(api.submitThemeReview).toHaveBeenCalledWith("run_1", { item_key: "c1:a1", decision: "approve", comment: "Checked the filing.", edited_value: null });
    await waitFor(() => expect(screen.getByRole("button", { name: /Nel · approve/ })).toBeTruthy());
    expect(screen.getByRole("button", { name: /Plug · pending/ })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Nel · approve/ }));
    expect(screen.getByText("analyst1")).toBeTruthy();
    expect(screen.getByText("Checked the filing.")).toBeTruthy();
  });

  it("sends the edited value of an override and a reject", async () => {
    renderLab();
    await openReview();
    await screen.findByText("Nel ASA");
    fireEvent.change(screen.getByLabelText("Review rationale"), { target: { value: "Too high." } });
    expect(btn("Override").disabled).toBe(true); // an override needs the edited value
    fireEvent.change(screen.getByLabelText("Edited value"), { target: { value: "Low" } });
    fireEvent.click(btn("Override"));
    await waitFor(() => expect(api.submitThemeReview).toHaveBeenCalledWith("run_1", { item_key: "c1:a1", decision: "edit", comment: "Too high.", edited_value: { value: "Low" } }));
    await waitFor(() => expect(screen.getByText("Plug Power")).toBeTruthy());
    fireEvent.change(screen.getByLabelText("Review rationale"), { target: { value: "Wrong activity." } });
    fireEvent.click(btn("Reject"));
    await waitFor(() => expect(api.submitThemeReview).toHaveBeenLastCalledWith("run_1", { item_key: "c2:a1", decision: "reject", comment: "Wrong activity.", edited_value: null }));
  });

  it("shows the server's refusal and keeps the item pending", async () => {
    vi.mocked(api.submitThemeReview).mockRejectedValue(new Error("400: decide sector codes through the review workbench"));
    renderLab();
    await openReview();
    await screen.findByText("Nel ASA");
    fireEvent.change(screen.getByLabelText("Review rationale"), { target: { value: "ok" } });
    fireEvent.click(btn("Approve"));
    expect((await screen.findByRole("alert")).textContent).toBe("decide sector codes through the review workbench");
    expect(screen.queryByText(/Recorded approve/)).toBeNull();
    expect(screen.getByRole("button", { name: /Nel · pending/ })).toBeTruthy();
  });

  it("disables every decision for a viewer and sends nothing", async () => {
    role = "viewer";
    renderLab();
    await openReview();
    await screen.findByText("Nel ASA");
    expect((screen.getByLabelText("Review rationale") as HTMLTextAreaElement).disabled).toBe(true);
    for (const name of ["Approve", "Override", "Reject"]) expect(btn(name).disabled).toBe(true);
    expect(api.submitThemeReview).not.toHaveBeenCalled();
  });

  it("says so when the theme has no completed run", async () => {
    vi.mocked(api.listRuns).mockResolvedValue({ runs: [] });
    renderLab();
    await openReview();
    expect(await screen.findByText(/No completed run for this theme yet/)).toBeTruthy();
    expect(api.getThemeReviewQueue).not.toHaveBeenCalled();
  });
});

describe("Theme Lab Step 4 override", () => {
  async function openOverrideForm() {
    await openStep4();
    await screen.findByText(/Nel ASA/);
    fireEvent.click(btn("Override"));
    await screen.findByRole("tabpanel", { name: "Audit" });
  }
  const audit = () => within(screen.getByRole("tabpanel", { name: "Audit" }));

  it("posts the override with the workspace version and activity, then reads it back from the override log", async () => {
    renderLab();
    await openOverrideForm();
    expect((audit().getByRole("button", { name: "Save Audited Override" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(audit().getByLabelText("Override exposure bucket"), { target: { value: "High" } });
    expect((audit().getByRole("button", { name: "Save Audited Override" }) as HTMLButtonElement).disabled).toBe(true); // blank rationale
    fireEvent.change(audit().getByLabelText("Override rationale"), { target: { value: "Verified 96% pure play." } });
    fireEvent.click(audit().getByRole("button", { name: "Save Audited Override" }));
    await waitFor(() => expect(mockPost).toHaveBeenCalledWith("/api/rd-lab/workspaces/{taxonomy_id}/override", expect.anything()));
    const body = mockPost.mock.calls.find((c) => String(c[0]).endsWith("/override"))![1].body;
    expect(body).toMatchObject({ expected_version: 4, company_id: "c1", activity_id: "a1", old_tier: "Medium", new_tier: "High", rationale: "Verified 96% pure play." });
    expect(await audit().findByText(/Medium → High/)).toBeTruthy();
    expect(audit().getByText("Verified 96% pure play.")).toBeTruthy();
    expect(screen.getByText("High (overridden)")).toBeTruthy();
  });

  it("shows the server's conflict text with a Reload button, and Reload reads the workspace again", async () => {
    renderLab();
    await openOverrideForm();
    version = 5; // another session saved
    fireEvent.change(audit().getByLabelText("Override exposure bucket"), { target: { value: "High" } });
    fireEvent.change(audit().getByLabelText("Override rationale"), { target: { value: "Verified." } });
    fireEvent.click(audit().getByRole("button", { name: "Save Audited Override" }));
    expect((await audit().findByRole("alert")).textContent).toContain("Workspace changed since you loaded it");
    const before = mockGet.mock.calls.length;
    fireEvent.click(audit().getByRole("button", { name: "Reload" }));
    await waitFor(() => expect(mockGet.mock.calls.length).toBeGreaterThan(before));
    expect(audit().queryByRole("alert")).toBeNull();
  });

  it("leaves Override off for a viewer", async () => {
    role = "viewer";
    renderLab();
    await openStep4();
    await screen.findByText(/Nel ASA/);
    expect(btn("Override").disabled).toBe(true);
  });
});

describe("Theme Lab Approve Node", () => {
  async function selectNode() {
    fireEvent.click((await screen.findAllByRole("button", { name: /^Theme [A-C]$/ }))[0]);
    fireEvent.click(await screen.findByRole("button", { name: "Next: Theme Graph" }));
    fireEvent.click(await screen.findByText("Stack"));
  }

  it("lets an approver approve a proposed node through the graph review route", async () => {
    role = "approver";
    renderLab();
    await selectNode();
    fireEvent.click(await screen.findByRole("button", { name: "Approve Node" }));
    await waitFor(() => expect(mockPost).toHaveBeenCalledWith("/api/theme-graph/{taxonomy_id}/{version}/review", expect.anything()));
    const body = mockPost.mock.calls.find((c) => String(c[0]).endsWith("/review"))![1].body;
    expect(body).toMatchObject({ item_id: "n1", decision: "approve" });
    await waitFor(() => expect(screen.getByText("Approved", { selector: ".tl-pd-pill" })).toBeTruthy());
  });

  it("keeps Approve Node off for a node without a quoted source, which the server would refuse", async () => {
    role = "approver";
    graphSources = [{ title: "IEA", quote: "  " }];
    renderLab();
    await selectNode();
    const button = (await screen.findByRole("button", { name: "Approve Node" })) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    expect(button.title).toBe("Approving needs a source with a quote.");
  });

  it("keeps Approve Node off for an analyst", async () => {
    renderLab();
    await selectNode();
    expect(((await screen.findByRole("button", { name: "Approve Node" })) as HTMLButtonElement).disabled).toBe(true);
  });
});
