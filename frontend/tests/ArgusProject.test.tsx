// Argus projects, slice 3 (spec argus-projects): the list pane group, the overview, results, settings, and the project's Runs and Review.
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { PanelHost } from "./PanelHost";
import { SETUP, STANDARD } from "./projectSetup";
import { ArgusMeridianLeftPane } from "../src/components/argus_workbench/ArgusMeridianLeftPane";
import { WorkbenchShell } from "../src/components/workbench/WorkbenchShell";
import { setMe } from "../src/lib/auth";
import { canLeave, setLeaveGuard } from "../src/lib/leaveGuard";
import { createQueryClient } from "../src/lib/queryClient";
import { deviates, isProjectRun, withSetting } from "../src/lib/argusProjects";
import { ArgusProject } from "../src/pages/ArgusProject";
import { ProjectOverview } from "../src/features/argus/projects/ProjectOverview";
import { ArgusReview } from "../src/pages/ArgusReview";
import type { ArgusProfileOverrides, ArgusProfileSettings, Project, ProjectResults, ProjectSummary, ReviewItem } from "../src/types";

const leave = () => { let ok = true; act(() => { ok = canLeave(); }); return ok; };
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const NONE = { mode: null, passages_per_field: null, batch_size: null, send_below_score: null, model: null, ocr: null, cost_limit_usd: null, parser: null, search: null, reranker: null, rerank_candidates: null, verifier_model: null, adjudicator_model: null } as ArgusProfileOverrides;
const SUMMARIES: ProjectSummary[] = [
  { project_id: "proxy-usa", name: "Proxy USA", runs: 0, open_review: 0, companies: 0, covered: 0, rev: 1 },
  { project_id: "esg", name: "ESG", runs: 1, open_review: 3, companies: 2, covered: 1, rev: 2 },
  { project_id: "green-bonds", name: "Green Bonds", runs: 0, open_review: 0, companies: 0, covered: 0, rev: 1 },
  { project_id: "themes", name: "Themes", runs: 0, open_review: 0, companies: 0, covered: 0, rev: 1 },
];
const project = (over: Partial<Project> = {}): Project => ({ project_id: "esg", name: "ESG", universe: ["c1", "c2"], document_kinds: [], settings: NONE, setup: SETUP, schema_ref: { schema_id: "esg__s", version: 1 }, source_schema_ref: null, review: { sample_pct: 0, always_review_fields: [] }, addons: [], rev: 1, ...over });
const run = (id: string, params: Record<string, unknown>) => ({ run_id: id, run_type: "extraction", status: "completed", created_at: "2026-12-21T10:00:00Z", updated_at: "2026-12-21T10:05:00Z", params,
  company_count: 2, completed_count: 2, failed_count: 0, review_count: 0, input_tokens: 0, output_tokens: 0, estimated_cost_usd: 0.5 });
const RUNS = [run("esg-run", { project_id: "esg" }), run("dry-run", { project_id: "esg", workbench_id: "w1" }), run("std-run", {}), run("themes-run", { project_id: "themes" })];
const item = (runId: string, key: string): ReviewItem => ({ run_id: runId, run_type: "extraction", kind: "value", item_key: key, state: "pending", escalated: false, high_risk: false, decision: null,
  payload: { name: `Co ${key}`, field_id: `f_${key}`, period_end: "2025-12-31", reason_codes: ["low_confidence"], field: { field_name: `Field ${key}`, value: 1, value_state: "found", unit: "t", confidence: 0.7, verifier_confidence: 0.8 } } }) as ReviewItem;

interface World { current: Project; results?: ProjectResults; me?: string; calls: { method: string; path: string; body?: unknown }[]; projects?: unknown[] }
function stub(w: World) {
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const req = input instanceof Request ? input : null;
    const url = new URL(req ? req.url : String(input), "http://x");
    const method = (req?.method ?? init?.method ?? "GET").toUpperCase();
    const raw = req && method !== "GET" ? await req.clone().text() : init?.body;
    const body = raw ? JSON.parse(String(raw)) : undefined;
    const path = url.pathname;
    w.calls.push({ method, path, body });
    if (path === "/api/me") return json({ user_id: "u1", role: w.me ?? "analyst", name: "Alice" });
    if (path === "/api/argus/projects" && method === "POST") return body.name === "ESG" ? json({ detail: "There is already a project named ESG." }, 409) : json(project({ project_id: "water-risk", name: body.name }), 201);
    if (path === "/api/argus/projects") return json({ projects: w.projects ?? SUMMARIES });
    if (path === "/api/argus/projects/esg" && method === "PATCH") { w.current = { ...w.current, ...body, rev: w.current.rev + 1 }; return json(w.current); }
    if (path === "/api/argus/projects/esg") return json(w.current);
    if (path === "/api/argus/projects/esg/results") return json(w.results);
    if (path === "/api/argus/profiles") return json({ profiles: [{ name: "Standard", default: true, settings: STANDARD }] });
    if (path === "/api/runs") return json({ runs: RUNS });
    if (path === "/api/review/items") return json({ items: [item("esg-run", "a"), item("std-run", "b"), item("dry-run", "c")] });
    if (path === "/api/extraction/schemas/esg__s") return json({ schema_id: "esg__s", name: "ESG", description: "", version: 1, release_flag: true, created_at: "", fields: [] });
    if (path === "/api/argus/flows") return json({ flows: [] });
    if (path === "/api/extraction/schemas") return json([]);
    return json({});
  }));
}
const world = (over: Partial<World> = {}): World => ({ current: project(), calls: [], ...over });
const mount = (w: World, tab = "", search = "") => {
  stub(w);
  return render(<QueryClientProvider client={createQueryClient()}><PanelHost><ArgusProject params={["esg", ...(tab ? [tab] : [])]} search={search} /></PanelHost></QueryClientProvider>);
};

afterEach(() => {
  setMe(null);
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

describe("the list pane", () => {
  it("AC-42/43: a Projects group with the four projects in order, the open count on ESG, the other links kept", async () => {
    stub(world());
    render(
      <QueryClientProvider client={createQueryClient()}>
        <WorkbenchShell leftPane="page" rightPane={null} onPick={() => {}}>
          <ArgusMeridianLeftPane hash="#/argus" flowId={null} inboxCount={0} extraction="" onPick={() => {}} />
        </WorkbenchShell>
      </QueryClientProvider>,
    );
    const group = screen.getByRole("group", { name: "Projects" });
    expect(within(group).getAllByRole("link").map((a) => a.textContent)).toEqual(["New", "Proxy USA", "ESG", "Green Bonds", "Themes"]);
    await waitFor(() => expect(within(group).getByRole("link", { name: "ESG 3" }).getAttribute("href")).toBe("#/argus/projects/esg"));
    expect(screen.getByRole("link", { name: "Overview" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Run history" })).toBeTruthy();
  });

  const more = (n: number) => [...SUMMARIES, ...Array.from({ length: n }, (_, i) => ({ ...SUMMARIES[0], project_id: `p${i}`, name: `Project ${i}`, open_review: 10 }))];
  const names = async (hash: string, projects: ProjectSummary[]) => {
    stub(world({ projects }));
    render(<QueryClientProvider client={createQueryClient()}><ArgusMeridianLeftPane hash={hash} flowId={null} inboxCount={0} extraction="" onPick={() => {}} /></QueryClientProvider>);
    await screen.findByRole("link", { name: "ESG 3" });
    return within(screen.getByRole("group", { name: "Projects" })).getAllByRole("listitem").map((li) => li.textContent);
  };
  it("five projects are all listed", async () => {
    expect(await names("#/argus", more(1))).toEqual(["Proxy USA", "ESG 3", "Green Bonds", "Themes", "Project 0 10"]);
  });
  it("of more, the first four, the open one, and a link to all that counts what waits in the others", async () => {
    expect(await names("#/argus/projects/p7/runs", more(23))).toEqual(["Proxy USA", "ESG 3", "Green Bonds", "Themes", "Project 7 10", "All 27 projects 220"]);
    expect(screen.getByRole("link", { current: "page" }).textContent).toBe("Project 7 10");
  });
  it("marks All projects on the page of all projects, and nothing else", async () => {
    await names("#/argus/projects", more(23));
    expect(screen.getByRole("link", { current: "page" }).getAttribute("href")).toBe("#/argus/projects");
  });
});

describe("the page of all projects", () => {
  const open = (w: World) => { stub(w); render(<QueryClientProvider client={createQueryClient()}><ArgusProject params={[]} search="" /></QueryClientProvider>); };
  it("lists every project and finds one by its name", async () => {
    open(world({ projects: [...SUMMARIES, ...Array.from({ length: 9 }, (_, i) => ({ ...SUMMARIES[0], project_id: `p${i}`, name: `Project ${i}` }))] }));
    expect((await screen.findByRole("link", { name: "ESG" })).closest("tr")!.textContent).toBe("ESG213");
    expect(screen.getAllByRole("row")).toHaveLength(14);
    fireEvent.change(screen.getByRole("searchbox", { name: "Search projects" }), { target: { value: "project 4" } });
    expect(screen.getAllByRole("row")).toHaveLength(2);
    expect(screen.getByRole("link", { name: "Project 4" }).getAttribute("href")).toBe("#/argus/projects/p4");
  });
  it("says so when the projects cannot be read", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json({ detail: "no" }, 404)));
    render(<QueryClientProvider client={createQueryClient()}><ArgusProject params={[]} search="" /></QueryClientProvider>);
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
  });
});

describe("the links between a project's pages", () => {
  const quiet = () => within(screen.getByRole("navigation", { name: "ESG pages" })).getAllByRole("link").filter((a) => a.dataset.later !== undefined).map((a) => a.textContent);
  it("stay quiet before the first run, except Overview and Setup", async () => {
    mount(world({ projects: [{ ...SUMMARIES[1], runs: 0, open_review: 0 }] }), "setup");
    await screen.findByRole("navigation", { name: "ESG pages" });
    await waitFor(() => expect(quiet()).toEqual(["Workbench", "Runs", "Review", "Calculations", "Results", "Calibration"]));
  });
  it("are all equal once a run exists", async () => {
    mount(world(), "setup");
    await waitFor(() => expect(screen.getByRole("navigation", { name: "ESG pages" }).textContent).toContain("Review 3"));
    expect(quiet()).toEqual([]);
  });
});

describe("a new project", () => {
  const open = (w: World) => {
    stub(w);
    render(<QueryClientProvider client={createQueryClient()}><PanelHost><ArgusProject params={["new"]} search="" /></PanelHost></QueryClientProvider>);
  };
  it("needs only a name, then opens the project's overview", async () => {
    const w = world();
    open(w);
    const create = screen.getByRole("button", { name: "Create project" }) as HTMLButtonElement;
    expect(create.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: " Water risk " } });
    fireEvent.click(create);
    await waitFor(() => expect(window.location.hash).toBe("#/argus/projects/water-risk"));
    expect(w.calls.filter((c) => c.method === "POST")).toEqual([{ method: "POST", path: "/api/argus/projects", body: { name: "Water risk" } }]);
  });
  it("asks before the typed name is lost, and not after Create project", async () => {
    open(world());
    expect(leave()).toBe(true);
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Water" } });
    expect(leave()).toBe(false);
    expect(screen.getByText("What you changed here is lost.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Keep editing" }));
    fireEvent.click(screen.getByRole("button", { name: "Create project" }));
    await waitFor(() => expect(window.location.hash).toBe("#/argus/projects/water-risk"));
    expect(leave()).toBe(true);
    setLeaveGuard(null);
  });
  it("says so when the save gets no answer for 30 seconds, and may be sent again (AC-68)", async () => {
    open(world());
    const answer = globalThis.fetch;
    vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => (new Request(input, init).method === "POST" ? new Promise<Response>(() => {}) : answer(input, init)));
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Water" } });
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    try {
      await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Create project" })); });
      await act(async () => { await vi.advanceTimersByTimeAsync(30_000); });
      expect(screen.getByRole("alert").textContent).toContain("No answer yet. It may have been saved.");
      expect(screen.getByRole("link", { name: "See the list" }).getAttribute("href")).toBe("#/argus/projects");
      expect((screen.getByRole("button", { name: "Create project" }) as HTMLButtonElement).disabled).toBe(false);
      expect((screen.getByLabelText("Name") as HTMLInputElement).value).toBe("Water");
    } finally {
      vi.useRealTimers();
      setLeaveGuard(null);
    }
  });
  it("says when the name is taken, and stays on the form", async () => {
    open(world());
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "ESG" } });
    fireEvent.click(screen.getByRole("button", { name: "Create project" }));
    expect((await screen.findByRole("alert")).textContent).toContain("There is already a project named ESG.");
    expect(window.location.hash).toBe("");
  });
  it("is listed in the pane after the first four, which has a New link", async () => {
    stub(world({ projects: [...SUMMARIES, { ...SUMMARIES[0], project_id: "water-risk", name: "Water risk", open_review: 0 }] }));
    render(
      <QueryClientProvider client={createQueryClient()}>
        <ArgusMeridianLeftPane hash="#/argus/projects/water-risk/runs" flowId={null} inboxCount={0} extraction="" onPick={() => {}} />
      </QueryClientProvider>,
    );
    expect((await screen.findByRole("link", { name: "Water risk" })).getAttribute("aria-current")).toBe("page");
    expect(screen.getByRole("link", { name: "New project" }).getAttribute("href")).toBe("#/argus/projects/new");
  });
});

describe("the overview", () => {
  it("AC-44/45: key figures, and only the project's own runs", async () => {
    stub(world()); // the shared overview, for a project without one of its own
    render(<QueryClientProvider client={createQueryClient()}><ProjectOverview project={project()} summary={SUMMARIES[1]} parts={{}} /></QueryClientProvider>);
    const figures = await screen.findByLabelText("Key figures");
    expect(figures.textContent).toBe("Needs you3Companies with values1 of 2Runs1");
    const rows = within(screen.getByRole("region", { name: "Newest runs" })).getAllByRole("row").slice(1);
    expect(rows).toHaveLength(1); // not the run without a project, nor the workbench's dry run, nor another project's
    expect(within(rows[0]).getByRole("link").getAttribute("href")).toBe("#/argus/projects/esg/runs?run=esg-run");
  });

  it("AC-46: without a schema Start a run is disabled and says why", async () => {
    mount(world({ current: project({ schema_ref: null }) }));
    await screen.findByText("Copy a schema first.");
    expect((screen.getByRole("button", { name: "Start a run" }) as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("the results", () => {
  const results: ProjectResults = {
    year: 2025,
    sectors: [],
    fields: [{ field_id: "esg__f1", name: "Scope 1", unit: "tCO2e" }, { field_id: "esg__f2", name: "Scope 2", unit: "tCO2e" }],
    rows: [
      { company_id: "c1", name: "Acme", values: { esg__f1: { value: 1200, unit: "tCO2e", status: "approved", needs_review: false, schema_version: 1 }, esg__f2: { value: 30, unit: "tCO2e", status: "needs_you", needs_review: true, schema_version: 2 } } },
      { company_id: "c2", name: "Beta", values: {} },
    ],
  };

  it("AC-50: a column per field, a row per company, a value that needs review in amber, the schema version as tooltip", async () => {
    mount(world({ results }), "results", "?view=all");
    expect(await screen.findByRole("heading", { level: 1, name: /ESG/ })).toBeTruthy();
    const table = await screen.findByRole("region", { name: "Results" });
    expect(within(table).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Company", "Scope 1 tCO2e", "Scope 2 tCO2e"]);
    expect(within(table).getAllByRole("rowheader").map((h) => h.textContent)).toEqual(["Acme", "Beta"]);
    const review = within(table).getByText("30").closest("td")!;
    expect(review.getAttribute("data-needs-review")).toBe("true");
    expect(review.getAttribute("title")).toBe("Schema version 2");
    expect(within(table).getByText("1,200").closest("td")!.getAttribute("data-needs-review")).toBeNull();
  });

  it("shows a value's own unit where it differs from the column's: 11,115 € million is not 11,115 EUR", async () => {
    const cell = { status: "approved", needs_review: false, schema_version: 1 };
    mount(world({ results: { ...results, fields: [{ field_id: "esg__f1", name: "CapEx", unit: "EUR" }], rows: [
      { company_id: "c1", name: "Acme", values: { esg__f1: { ...cell, value: 11115, unit: "€ million" } } },
      { company_id: "c2", name: "Beta", values: { esg__f1: { ...cell, value: 7, unit: "EUR" } } },
    ] } }), "results", "?view=all");
    const table = await screen.findByRole("region", { name: "Results" });
    expect(within(table).getByText("11,115").closest("td")!.textContent).toBe("11,115 € million");
    expect(within(table).getByText("7").closest("td")!.textContent).toBe("7");
  });

  it("calls a value a person confirmed as missing not disclosed", async () => {
    const [f] = results.fields;
    const cell = { value: null, unit: null, needs_review: false, schema_version: 1 };
    mount(world({ results: { ...results, rows: [{ company_id: "c1", name: "Acme", values: { [f.field_id]: { ...cell, status: "not_disclosed" } } }, { company_id: "c2", name: "Beta", values: { [f.field_id]: { ...cell, status: "unreviewed" } } }] } }), "results", "?view=all");
    const rows = within(await screen.findByRole("region", { name: "Results" })).getAllByRole("row");
    expect([rows[1].textContent, rows[2].textContent].map((t) => /not disclosed|open/.exec(t!)?.[0])).toEqual(["not disclosed", "open"]);
  });

  it("AC-51: no stored value shows the empty text", async () => {
    mount(world({ results: { ...results, rows: [{ company_id: "c1", name: "Acme", values: {} }] } }), "results", "?view=all");
    expect(await screen.findByText("No values yet. They appear once a run has read them and a person has decided the open ones.")).toBeTruthy();
  });
});

describe("the settings on Setup", () => {
  const costRow = () => screen.getByRole("row", { name: /Cost limit/ });

  it("AC-47/48: a changed cost limit deviates from the default profile, saves, and resets", async () => {
    const w = world();
    mount(w, "setup");
    await waitFor(() => expect(within(costRow()).getByText("25")).toBeTruthy()); // the column headed with the profile's name
    expect(screen.getByRole("columnheader", { name: "Standard" })).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Cost limit"), { target: { value: "10" } });
    expect(within(costRow()).getByText("Deviates")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(w.calls.find((c) => c.method === "PATCH")?.body).toMatchObject({ settings: { cost_limit_usd: 10 } }));
    await waitFor(() => expect(w.current.settings.cost_limit_usd).toBe(10));
    fireEvent.click(within(costRow()).getByRole("button", { name: "Reset to standard" }));
    expect(within(costRow()).queryByText("Deviates")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(w.current.settings.cost_limit_usd).toBeNull());
  });

  it("whole pages and the pages per field are chosen, saved and marked as deviating (page-reading-fact-vocabulary)", async () => {
    const w = world();
    mount(w, "setup");
    fireEvent.change(await screen.findByLabelText("What the model reads"), { target: { value: "pages" } });
    fireEvent.change(screen.getByLabelText("Pages per field"), { target: { value: "8" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(w.current.settings).toMatchObject({ reading: "pages", pages_per_field: 8 }));
    for (const name of [/What the model reads/, /Pages per field/])
      expect(within(screen.getByRole("row", { name })).getByText("Deviates")).toBeTruthy();
  });

  it("AC-49: a document kind is chosen and saved", async () => {
    const w = world();
    mount(w, "setup");
    fireEvent.change(await screen.findByLabelText("Add a document kind"), { target: { value: "10-K" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(w.current.document_kinds).toEqual(["10-K"]));
    expect(screen.getByRole("cell", { name: "Annual report (SEC 10-K)" })).toBeTruthy();
  });

  it("a viewer can read the settings but not change them", async () => {
    mount(world({ me: "viewer" }), "setup");
    await screen.findByText("You can view this project.");
    expect(((await screen.findByLabelText("Cost limit")) as HTMLInputElement).disabled).toBe(true);
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
  });

  it("a value equal to the default profile's is no deviation", () => {
    const next = withSetting(NONE, STANDARD, "cost_limit_usd", 25);
    expect(next.cost_limit_usd).toBeNull();
    expect(deviates({ ...NONE, cost_limit_usd: 10 }, STANDARD, "cost_limit_usd")).toBe(true);
    expect(deviates({ ...NONE, cost_limit_usd: 25 }, STANDARD, "cost_limit_usd")).toBe(false);
  });
});

describe("the project's Runs and Review", () => {
  it("AC-52: Runs lists only the project's runs, under the project's head", async () => {
    mount(world(), "runs");
    const table = await screen.findByRole("region", { name: "Runs" });
    expect(within(table).getAllByRole("row").slice(1)).toHaveLength(1);
    expect(screen.getByRole("heading", { level: 1 }).textContent).toContain("ESG");
  });

  it("AC-52: Review lists only the items of the project's runs", async () => {
    mount(world(), "review");
    await waitFor(() => expect(screen.getAllByRole("row").filter((r) => r.classList.contains("rv-row"))).toHaveLength(1));
    expect(screen.getByText("Co a")).toBeTruthy();
    expect(screen.queryByText("Co b")).toBeNull();
    expect(screen.getByRole("heading", { level: 1 }).textContent).toContain("ESG");
  });

  it("the other Argus Review keeps every Argus item", async () => {
    stub(world());
    render(<QueryClientProvider client={createQueryClient()}><PanelHost><ArgusReview runId={null} itemKey={null} /></PanelHost></QueryClientProvider>);
    await waitFor(() => expect(screen.getAllByRole("row").filter((r) => r.classList.contains("rv-row"))).toHaveLength(3));
  });

  it("isProjectRun leaves out dry runs", () => {
    expect(RUNS.map((r) => isProjectRun(r as never, "esg"))).toEqual([true, false, false, false]);
  });
});
