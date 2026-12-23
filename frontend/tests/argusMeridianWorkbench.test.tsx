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
  wrap(<ArgusMeridianLeftPane hash="#/argus" flowId={null} inboxCount={0} extraction="run:ext-run-1" onPick={() => {}} {...props} />);
const linksOf = (group: string) => within(screen.getByRole("group", { name: group })).getAllByRole("link").map((a) => [a.textContent?.trim(), a.getAttribute("href")]);
const current = () => screen.getByRole("complementary", { name: "Argus View" }).querySelector('[aria-current="page"]')?.textContent;

describe("ArgusMeridianLeftPane", () => {
  it("reads from the top down: Extraction with Overview and its pages, All extractions, Projects", async () => {
    vi.spyOn(api, "listReviewItems").mockResolvedValue({ items: [{}, {}] } as never);
    pane({ hash: "#/argus/desk", flowId: "F1", inboxCount: 3 });
    const aside = screen.getByRole("complementary", { name: "Argus View" });
    expect(aside.className).toContain("wb-list");
    expect(within(aside).getByRole("heading", { level: 2 }).textContent).toBe("Argus View");
    expect(within(aside).queryByRole("combobox")).toBeNull(); // no select, no "Active study" (Steffen 2026-12-22)
    expect(aside.textContent).not.toMatch(/stud(y|ies)/i);
    expect(within(aside).getAllByRole("group").map((g) => g.getAttribute("aria-label")).filter((n) => n)).toEqual(["Extraction", "All extractions", "Projects"]);
    await screen.findByRole("link", { name: "Review 2" }); // the extraction's own open values, beside the 3 of all extractions
    expect(linksOf("Extraction")).toEqual([
      ["New", "#/argus/new"],
      ["Overview", "#/argus"],
      ["Companies", "#/argus/F1/1"],
      ["Extraction Profile", "#/argus/F1/3"],
      ["Check", "#/argus/F1/check"],
      ["Progress", "#/argus/glasbox/ext-run-1"],
      ["Review 2", "#/argus/review/ext-run-1"],
      ["Results", "#/argus/run/ext-run-1"],
      ["Inspector", "#/argus/inspector/ext-run-1"],
    ]);
    expect(linksOf("All extractions")).toEqual([
      ["Open reviews 3", "#/argus/review"],
      ["Run history", "#/argus/runs"],
      ["Research Desk", "#/argus/desk"],
      ["Documents", "#/argus/docs"],
    ]);
    expect(current()).toBe("Research Desk");
    expect(aside.querySelector(".ag-done-when")).toBeNull(); // shown once, on the workspace overview (spec workbench-shell D2)
  });

  it("the count beside Review leaves out what waits for a second person, as the Review page does", async () => {
    const mine = { state: "first_done", decision: { mine: true } };
    vi.spyOn(api, "listReviewItems").mockResolvedValue({ items: [{ state: "pending" }, mine] } as never);
    pane({ hash: "#/argus/desk", flowId: "F1" });
    expect(await screen.findByRole("link", { name: "Review 1" })).toBeTruthy();
  });

  it("shows the pages a draft has not reached without a link", () => {
    pane({ hash: "#/argus/draft-1/1", flowId: "draft-1", extraction: "flow:draft-1" });
    expect(linksOf("Extraction").map(([name]) => name)).toEqual(["New", "Overview", "Companies", "Extraction Profile", "Check"]);
    for (const name of ["Progress", "Review", "Results", "Inspector"]) expect(screen.getByText(name).closest("a")).toBeNull();
    expect(current()).toBe("Companies");
  });

  it.each([
    ["#/argus/run/ext-run-1", "Results"], ["#/argus/run-review/ext-run-1", "Results"], ["#/argus/glasbox/ext-run-1", "Progress"], ["#/argus/glasbox", "Progress"],
    ["#/argus/review/ext-run-1", "Review"], ["#/argus/inspector/ext-run-1", "Inspector"], ["#/argus/F1/3", "Extraction Profile"], ["#/argus/F1/check", "Check"],
    ["#/argus/review", "Open reviews"], ["#/argus/inspector", "Run history"], ["#/argus", "Overview"], ["#/argus/projects/esg/results", "ESG"],
  ])("marks one entry: %s is %s", (hash, name) => {
    pane({ hash, flowId: "F1" });
    expect(screen.getByRole("complementary", { name: "Argus View" }).querySelectorAll('[aria-current="page"]')).toHaveLength(1);
    expect(current()).toBe(name);
  });

  it("shows no count where nothing is open", async () => {
    const list = vi.spyOn(api, "listReviewItems").mockResolvedValue({ items: [] } as never);
    pane();
    await waitFor(() => expect(list).toHaveBeenCalledWith("ext-run-1"));
    expect(document.querySelectorAll(".ag-nav-count")).toHaveLength(0);
  });

  it("a run that is not the extraction marks Run history, not Overview", () => {
    pane({ hash: "#/argus/run/theme-1" });
    expect(current()).toBe("Run history");
  });

  it("without any extraction only Overview has a link, beside New", () => {
    pane({ extraction: "" });
    expect(linksOf("Extraction").map(([name]) => name)).toEqual(["New", "Overview"]);
    for (const name of ["Companies", "Extraction Profile", "Check", "Progress", "Review", "Results", "Inspector"]) expect(screen.getByText(name).closest("a")).toBeNull();
  });

  it("tells the shell when a link is followed", () => {
    const onPick = vi.fn();
    pane({ onPick });
    fireEvent.click(screen.getByRole("link", { name: "Run history" }));
    expect(onPick).toHaveBeenCalledTimes(1);
  });
});

describe("ArgusMeridianShell", () => {
  const theme = { ...sampleRuns[0], run_id: "theme-1", run_type: "theme", created_at: "2026-12-21T09:00:00Z" } as unknown as RunManifest;
  const setUp = (runs: RunManifest[], flows: unknown[]) => {
    vi.spyOn(api, "listRuns").mockResolvedValue({ runs } as never);
    vi.spyOn(api, "listArgusFlows").mockResolvedValue({ flows } as never);
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ role: "approver" }), { status: 200 }));
  };
  const shell = (hash: string) => inShell(<ArgusMeridianShell hash={hash} search="" inboxCount={2} onPick={() => {}}><div>Main child</div></ArgusMeridianShell>);
  /** Where the pane's link to that page leads, null while the page is out of reach. */
  const to = (name: string) => screen.queryByRole("link", { name })?.getAttribute("href") ?? null;

  it("a dry run of a project's workbench is never the extraction the pane shows, nor is a theme run", async () => {
    const dry = { ...sampleRuns[0], run_id: "dry-1", created_at: "2026-12-21T09:00:00Z", params: { workbench_id: "w1", project_id: "esg" } } as RunManifest;
    setUp([dry, theme, ...sampleRuns], []);
    wrap(shell("#/argus"));
    await waitFor(() => expect(to("Results")).toBe("#/argus/run/ext-run-1"));
  });

  it("puts the process pane in the shell's left column and has no right pane of its own", async () => {
    setUp(sampleRuns, sampleDrafts);
    wrap(shell("#/argus/glasbox"));
    expect(screen.getByTestId("argus-meridian-workbench")).toBeTruthy();
    const left = screen.getByRole("complementary", { name: "Argus View" });
    expect(left.closest("main")).toBeNull(); // the left column, beside main
    expect(screen.getByRole("main").textContent).toContain("Main child");
    expect(screen.queryByRole("complementary", { name: "Live context inspector" })).toBeNull();
    expect(screen.getAllByRole("separator").map((g) => g.getAttribute("aria-label"))).toEqual(["Resize workspace pane"]); // the right pane's grip is the app's context panel's
    await waitFor(() => expect(to("Results")).toBe("#/argus/run/ext-run-1")); // the active run comes before the finished one
  });

  it("keeps the extraction on a page that is about none, with its setup pages", async () => {
    setUp(sampleRuns, [{ flow_id: "F0", run_id: "ext-run-0", companies: [] }]);
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const view = render(<QueryClientProvider client={client}>{shell("#/argus/run/ext-run-0")}</QueryClientProvider>);
    await waitFor(() => expect(to("Progress")).toBe("#/argus/glasbox/ext-run-0"));
    view.rerender(<QueryClientProvider client={client}>{shell("#/argus/runs")}</QueryClientProvider>);
    expect(to("Progress")).toBe("#/argus/glasbox/ext-run-0"); // not the newest, ext-run-1
    await waitFor(() => expect(to("Extraction Profile")).toBe("#/argus/F0/3"));
  });

  it.each([
    ["#/argus/run/ext-run-0", "Results", "#/argus/run/ext-run-0"],
    ["#/argus/run-review/ext-run-0", "Results", "#/argus/run/ext-run-0"],
    ["#/argus/review/ext-run-0", "Results", "#/argus/run/ext-run-0"],
    ["#/argus/inspector/ext-run-0", "Results", "#/argus/run/ext-run-0"],
    ["#/argus/glasbox/ext-run-0", "Results", "#/argus/run/ext-run-0"],
    ["#/argus/draft-1/1", "Companies", "#/argus/draft-1/1"],
    ["#/argus/F9/1", "Companies", "#/argus/F9/1"], // a draft the list does not hold yet
    ["#/argus/F0/1", "Results", "#/argus/run/ext-run-0"], // a started extraction is known by its run
    ["#/argus/docs", "Results", "#/argus/run/ext-run-1"],
  ])("on %s the pane's %s leads to %s", async (hash, name, href) => {
    setUp(sampleRuns, [...sampleDrafts, { flow_id: "F0", run_id: "ext-run-0", companies: [] }]);
    wrap(shell(hash));
    await waitFor(() => expect(to(name)).toBe(href));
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
