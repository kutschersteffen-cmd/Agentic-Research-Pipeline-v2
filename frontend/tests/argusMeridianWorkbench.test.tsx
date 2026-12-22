// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../src/api/client";
import { ArgusMeridianLeftPane } from "../src/components/argus_workbench/ArgusMeridianLeftPane";
import { ArgusMeridianShell } from "../src/components/argus_workbench/ArgusMeridianShell";
import { OrbChat } from "../src/components/argus/OrbChat";
import { WorkbenchShell } from "../src/components/workbench/WorkbenchShell";
import { ArgusGlasbox } from "../src/pages/ArgusGlasbox";
import type { ArgusDraft, RunManifest } from "../src/types";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  window.location.hash = "";
});

function wrap(ui: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

/** The app's shell around Argus: the left pane goes into its left column. */
function inShell(ui: React.ReactNode) {
  return (
    <WorkbenchShell leftPane="page" listW={228} onListW={() => {}} rightPane={null} onPick={() => {}}>
      {ui}
    </WorkbenchShell>
  );
}

const sampleRuns: RunManifest[] = [
  {
    run_id: "ext-run-1",
    run_type: "extraction",
    status: "running",
    company_count: 10,
    completed_count: 6,
    failed_count: 1,
    created_at: "2026-12-20T08:00:00Z",
  } as RunManifest,
  {
    run_id: "ext-run-0",
    run_type: "extraction",
    status: "completed",
    company_count: 4,
    completed_count: 4,
    failed_count: 0,
    created_at: "2026-12-19T10:00:00Z",
  } as RunManifest,
];

const sampleDrafts: ArgusDraft[] = [
  {
    flow_id: "draft-1",
    step: 1,
    run_id: null,
    companies: [{ company_id: "c1", name: "Acme Corp" }],
  } as unknown as ArgusDraft,
];

const pane = (props: Partial<Parameters<typeof ArgusMeridianLeftPane>[0]> = {}) =>
  wrap(<ArgusMeridianLeftPane hash="#/argus" runs={sampleRuns} drafts={sampleDrafts} flowId={null} inboxCount={0} selectValue="run:ext-run-1" onSelectContext={() => {}} onPick={() => {}} {...props} />);
const linksOf = (group: string) => within(screen.getByRole("group", { name: group })).getAllByRole("link").map((a) => [a.textContent?.trim(), a.getAttribute("href")]);
const current = () => screen.getByRole("complementary", { name: "Argus View" }).querySelector('[aria-current="page"]')?.textContent;

describe("ArgusMeridianLeftPane", () => {
  it("reads from the top down: Overview, the active study with its pages, All studies, Projects", async () => {
    vi.spyOn(api, "listReviewItems").mockResolvedValue({ items: [{}, {}] } as never);
    pane({ hash: "#/argus/desk", flowId: "F1", inboxCount: 3 });
    const aside = screen.getByRole("complementary", { name: "Argus View" });
    expect(aside.className).toContain("wb-list");
    expect(within(aside).getByRole("heading", { level: 2 }).textContent).toBe("Argus View");
    expect(within(aside).getByLabelText("Switch active Argus study or run")).toBeTruthy();
    expect(within(aside).getAllByRole("link")[0].getAttribute("href")).toBe("#/argus");
    expect(within(aside).getAllByRole("group").map((g) => g.getAttribute("aria-label")).filter((n) => n)).toEqual(["Active study", "All studies", "Projects"]);
    await screen.findByRole("link", { name: "Review 2" }); // the study's own open values, beside the 3 of all studies
    expect(linksOf("Active study")).toEqual([
      ["New", "#/argus/new"],
      ["Companies", "#/argus/F1/1"],
      ["Extraction Profile", "#/argus/F1/3"],
      ["Check", "#/argus/F1/check"],
      ["Progress", "#/argus/glasbox/ext-run-1"],
      ["Review 2", "#/argus/review/ext-run-1"],
      ["Results", "#/argus/run/ext-run-1"],
      ["Inspector", "#/argus/inspector/ext-run-1"],
    ]);
    expect(linksOf("All studies")).toEqual([
      ["Open reviews 3", "#/argus/review"],
      ["Run history", "#/argus/runs"],
      ["Research Desk", "#/argus/desk"],
      ["Documents", "#/argus/docs"],
    ]);
    expect(current()).toBe("Research Desk");
    expect(aside.querySelector(".ag-done-when")).toBeNull(); // shown once, on the workspace overview (spec workbench-shell D2)
  });

  it("shows the pages a draft has not reached without a link", () => {
    pane({ hash: "#/argus/draft-1/1", flowId: "draft-1", selectValue: "flow:draft-1" });
    expect(linksOf("Active study").map(([name]) => name)).toEqual(["New", "Companies", "Extraction Profile", "Check"]);
    for (const name of ["Progress", "Review", "Results", "Inspector"]) expect(screen.getByText(name).closest("a")).toBeNull();
    expect(current()).toBe("Companies");
  });

  it.each([
    ["#/argus/run/ext-run-1", "Results"], ["#/argus/run-review/ext-run-1", "Results"], ["#/argus/glasbox/ext-run-1", "Progress"], ["#/argus/glasbox", "Progress"],
    ["#/argus/review/ext-run-1", "Review"], ["#/argus/inspector/ext-run-1", "Inspector"], ["#/argus/F1/3", "Extraction Profile"], ["#/argus/F1/check", "Check"],
    ["#/argus/settings", "Extraction Profile"], ["#/argus/review", "Open reviews"], ["#/argus/inspector", "Run history"], ["#/argus", "Overview"], ["#/argus/projects/esg/results", "ESG"],
  ])("marks one entry: %s is %s", (hash, name) => {
    pane({ hash, flowId: "F1" });
    expect(screen.getByRole("complementary", { name: "Argus View" }).querySelectorAll('[aria-current="page"]')).toHaveLength(1);
    expect(current()).toBe(name);
  });

  it("hands the chosen study to the shell, and shows no count where nothing is open", async () => {
    const list = vi.spyOn(api, "listReviewItems").mockResolvedValue({ items: [] } as never);
    const onSelectContext = vi.fn();
    pane({ onSelectContext });
    fireEvent.change(screen.getByLabelText("Switch active Argus study or run"), { target: { value: "flow:draft-1" } });
    expect(onSelectContext).toHaveBeenCalledWith("flow:draft-1");
    await waitFor(() => expect(list).toHaveBeenCalledWith("ext-run-1"));
    expect(document.querySelectorAll(".ag-nav-count")).toHaveLength(0);
  });

  it("a run that is not the active study marks Run history, not Overview", () => {
    pane({ hash: "#/argus/run/theme-1" });
    expect(current()).toBe("Run history");
  });

  it("names a draft that the list does not hold yet, and says so when there is no study", () => {
    pane({ hash: "#/argus/F9/1", flowId: "F9", selectValue: "flow:F9" });
    expect((screen.getByLabelText("Switch active Argus study or run") as HTMLSelectElement).selectedOptions[0].textContent).toBe("New draft");
    cleanup();
    pane({ runs: [], drafts: [], selectValue: "" });
    expect(screen.getByText("No active study")).toBeTruthy();
  });

  it("offers extraction runs and drafts as studies, never a theme run, and tells the shell when a link is followed", () => {
    const onPick = vi.fn();
    const theme = { ...sampleRuns[0], run_id: "theme-1", run_type: "theme" } as unknown as RunManifest;
    pane({ runs: [...sampleRuns, theme], onPick });
    const options = [...(screen.getByLabelText("Switch active Argus study or run") as HTMLSelectElement).options].map((o) => o.value);
    expect(options).toEqual(["run:ext-run-1", "run:ext-run-0", "flow:draft-1"]);
    fireEvent.click(screen.getByRole("link", { name: "Run history" }));
    expect(onPick).toHaveBeenCalledTimes(1);
  });
});

describe("ArgusMeridianShell", () => {
  it("a dry run of a project's workbench is never the active study", async () => {
    const dry = { ...sampleRuns[0], run_id: "dry-1", created_at: "2026-12-21T09:00:00Z", params: { workbench_id: "w1", project_id: "esg" } } as RunManifest;
    vi.spyOn(api, "listRuns").mockResolvedValue({ runs: [dry, ...sampleRuns] } as never);
    vi.spyOn(api, "listArgusFlows").mockResolvedValue({ flows: [] } as never);
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ role: "approver" }), { status: 200 }));
    wrap(inShell(<ArgusMeridianShell hash="#/argus" search="" inboxCount={0} onPick={() => {}}><div /></ArgusMeridianShell>));
    const select = (await screen.findByLabelText("Switch active Argus study or run")) as HTMLSelectElement;
    await waitFor(() => expect(select.value).toBe("run:ext-run-1"));
    expect([...select.options].map((o) => o.value)).not.toContain("run:dry-1");
  });

  it("puts the process pane in the shell's left column, switches the active run or draft, and has no right pane of its own", async () => {
    vi.spyOn(api, "listRuns").mockResolvedValue({ runs: sampleRuns } as never);
    vi.spyOn(api, "listArgusFlows").mockResolvedValue({ flows: sampleDrafts } as never);
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ role: "approver" }), { status: 200 }));

    wrap(
      inShell(
        <ArgusMeridianShell hash="#/argus/glasbox" search="" inboxCount={2} onPick={() => {}}>
          <div>Main child</div>
        </ArgusMeridianShell>,
      ),
    );

    expect(screen.getByTestId("argus-meridian-workbench")).toBeTruthy();
    const left = screen.getByRole("complementary", { name: "Argus View" });
    expect(left.closest("main")).toBeNull(); // the left column, beside main
    expect(screen.getByRole("main").textContent).toContain("Main child");
    expect(screen.queryByRole("complementary", { name: "Live context inspector" })).toBeNull();
    expect(screen.getAllByRole("separator").map((g) => g.getAttribute("aria-label"))).toEqual(["Resize workspace pane"]); // the right pane's grip is the app's context panel's

    const select = await screen.findByLabelText("Switch active Argus study or run");
    await waitFor(() => expect(select.textContent).toContain("ext-run-1"));
    fireEvent.change(select, { target: { value: "run:ext-run-0" } });
    expect(window.location.hash).toBe("#/argus/glasbox/ext-run-0");

    fireEvent.change(select, { target: { value: "flow:draft-1" } });
    expect(window.location.hash).toBe("#/argus/draft-1/1");
  });
});

describe("the study selector", () => {
  it("keeps the study on a page that is about none, with its setup pages", async () => {
    vi.spyOn(api, "listRuns").mockResolvedValue({ runs: sampleRuns } as never);
    vi.spyOn(api, "listArgusFlows").mockResolvedValue({ flows: [{ flow_id: "F0", run_id: "ext-run-0", companies: [] }] } as never);
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ role: "approver" }), { status: 200 }));
    const shell = (hash: string) => inShell(<ArgusMeridianShell hash={hash} search="" inboxCount={0} onPick={() => {}}><div /></ArgusMeridianShell>);
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const view = render(<QueryClientProvider client={client}>{shell("#/argus/run/ext-run-0")}</QueryClientProvider>);
    const select = (await screen.findByLabelText("Switch active Argus study or run")) as HTMLSelectElement;
    await waitFor(() => expect(select.value).toBe("run:ext-run-0"));
    view.rerender(<QueryClientProvider client={client}>{shell("#/argus/runs")}</QueryClientProvider>);
    expect((screen.getByLabelText("Switch active Argus study or run") as HTMLSelectElement).value).toBe("run:ext-run-0"); // not the newest, ext-run-1
    await waitFor(() => expect(screen.getByRole("link", { name: "Extraction Profile" }).getAttribute("href")).toBe("#/argus/F0/3"));
  });

  it.each([
    ["#/argus/run/ext-run-1", "#/argus/run/ext-run-0"],
    ["#/argus/run-review/ext-run-1", "#/argus/run-review/ext-run-0"],
    ["#/argus/review/ext-run-1", "#/argus/review/ext-run-0"],
    ["#/argus/inspector/ext-run-1", "#/argus/inspector/ext-run-0"],
    ["#/argus", "#/argus?run=ext-run-0"],
    ["#/argus/docs", "#/argus/run/ext-run-0"],
    ["#/backgroundAgents", "#/argus/run/ext-run-0"],
  ])("choosing another study on %s opens %s", async (hash, to) => {
    vi.spyOn(api, "listRuns").mockResolvedValue({ runs: sampleRuns } as never);
    vi.spyOn(api, "listArgusFlows").mockResolvedValue({ flows: [] } as never);
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ role: "approver" }), { status: 200 }));
    wrap(inShell(<ArgusMeridianShell hash={hash} search="" inboxCount={0} onPick={() => {}}><div /></ArgusMeridianShell>));
    const select = (await screen.findByLabelText("Switch active Argus study or run")) as HTMLSelectElement;
    await waitFor(() => expect([...select.options].map((o) => o.value)).toContain("run:ext-run-0"));
    fireEvent.change(select, { target: { value: "run:ext-run-0" } });
    expect(window.location.hash).toBe(to);
  });
});

describe("ArgusGlasbox empty-state pipeline", () => {
  it("renders the 5-stage Flow DAG and Matrix table cleanly even when no extraction runs exist yet", async () => {
    vi.spyOn(api, "listRuns").mockResolvedValue({ runs: [] } as never);
    wrap(<ArgusGlasbox runId={null} />);

    expect(await screen.findByTestId("glasbox-flow")).toBeTruthy();
    expect(document.querySelectorAll(".gb-node")).toHaveLength(5);

    fireEvent.click(screen.getByRole("button", { name: "Matrix" }));
    expect(screen.getByTestId("glasbox-matrix")).toBeTruthy();
  });
});

describe("Prototype B interactive sub-trees, resizers, and MiniOrb", () => {
  it("keeps MiniOrb still when idle and starts moving the moment a question is sent", async () => {
    let resolveAsk!: (ok: boolean) => void;
    const onAction = vi.fn(
      () => new Promise<boolean>((resolve) => { resolveAsk = resolve; }),
    );
    wrap(
      <OrbChat
        context="Research Desk"
        phase="READY"
        placeholder="Ask anything"
        ready={true}
        onAction={onAction}
      />,
    );

    const orb = document.querySelector(".orb-mini")!;
    expect(orb.getAttribute("data-moving")).toBe("false");
    expect(orb.className).not.toContain("moving");

    fireEvent.change(screen.getByLabelText("Ask anything"), { target: { value: "Coal exit year?" } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));

    await waitFor(() => expect(orb.getAttribute("data-moving")).toBe("true"));
    expect(orb.className).toContain("moving");
    expect(onAction).toHaveBeenCalledWith("Coal exit year?");

    resolveAsk(true);
    await waitFor(() => expect(orb.getAttribute("data-moving")).toBe("false"));
  });

  it("renders the Glasbox Engine Room drawer and collapses it", async () => {
    vi.spyOn(api, "listRuns").mockResolvedValue({ runs: [] } as never);
    vi.spyOn(api, "getRunProgress").mockResolvedValue({
      companies: [
        {
          company_id: "c1",
          name: "Enel SpA",
          percent: 100,
          stages: {
            read: { status: "done", started_at: "2026-12-20T08:00:00Z", ended_at: "2026-12-20T08:00:02Z" },
            find: { status: "done", started_at: "2026-12-20T08:00:02Z", ended_at: "2026-12-20T08:00:03Z" },
            extract: { status: "done", started_at: "2026-12-20T08:00:03Z", ended_at: "2026-12-20T08:00:06Z" },
            check: { status: "done", started_at: "2026-12-20T08:00:06Z", ended_at: "2026-12-20T08:00:08Z" },
            combine: { status: "done", started_at: "2026-12-20T08:00:08Z", ended_at: "2026-12-20T08:00:09Z" },
          },
        },
      ],
    } as never);

    wrap(<ArgusGlasbox runId={null} />);
    const drawer = await screen.findByTestId("glasbox-engine-drawer");
    expect(drawer.textContent).toContain("Engine room log");
    expect(within(drawer).getByRole("list")).toBeTruthy();
    fireEvent.click(within(drawer).getByRole("button"));
    expect(drawer.textContent).not.toContain("launch an extraction");
    expect(within(drawer).queryByRole("list")).toBeNull();
    expect(screen.queryByRole("link", { name: "Run results" })).toBeNull(); // Results and New are entries of the left pane
    cleanup();
  });
});
