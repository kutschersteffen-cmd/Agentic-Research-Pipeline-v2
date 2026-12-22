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

describe("ArgusMeridianLeftPane (1:1 Meridian x Argus)", () => {
  it("renders WORKFLOW and OPERATIONS groups with all 8 Argus screen links and 4-dot status legend", () => {
    wrap(
      <ArgusMeridianLeftPane
        hash="#/argus/desk"
        search=""
        runs={sampleRuns}
        drafts={sampleDrafts}
        inboxCount={3}
        selectValue="run:ext-run-1"
        onSelectContext={() => {}}
        statusDots={{ "#/argus/glasbox": "run", "#/argus/review": "warn" }}
        onPick={() => {}}
      />,
    );
    const pane = screen.getByRole("complementary", { name: "Argus View" });
    expect(pane.className).toContain("wb-list");
    expect(within(pane).getByRole("heading", { level: 2 }).textContent).toBe("Argus View");
    expect(within(pane).getByLabelText("Switch active Argus study or run")).toBeTruthy();

    const links = within(pane).getAllByRole("link");
    const byName = Object.fromEntries(links.map((a) => [a.textContent?.trim() ?? "", a.getAttribute("href")]));
    expect([
      byName["Overview"],
      byName["Extraction"],
      byName["Glasbox"],
      byName["Review"],
      byName["Run history"],
      byName["Inspector"],
      byName["Research Desk"],
      byName["Docs page"],
    ]).toEqual([
      "#/argus",
      "#/argus/new",
      "#/argus/glasbox/ext-run-1", // the active study's run
      "#/argus/review",
      "#/argus/runs",
      "#/argus/inspector",
      "#/argus/desk",
      "#/argus/docs",
    ]);
    expect(within(pane).getByRole("link", { name: "Research Desk" }).getAttribute("aria-current")).toBe("page");
    expect(pane.querySelector(".ag-done-when")).toBeNull(); // shown once, on the workspace overview (spec workbench-shell D2)
    // the steps belong to an extraction: off one they are folded away, so every screen fits; opened, they are the flow's six steps, none current
    expect(pane.querySelector("ol.dot-stepper")).toBeNull();
    fireEvent.click(within(pane).getByRole("button", { name: "Expand Extraction" }));
    expect([...pane.querySelectorAll("ol.dot-stepper > li")].map((li) => li.textContent)).toEqual(["Companies and documents", "Profile", "Check", "Runs", "Review", "Results"]);
    expect(pane.querySelector('ol.dot-stepper [aria-current="step"]')).toBeNull();
  });

  it("nests 6-step DotStepper under Extraction on flow routes and supports collapsing", () => {
    vi.spyOn(api, "getArgusFlow").mockResolvedValue({ flow_id: "F1", run_id: null, step: 1 } as never);
    wrap(
      <ArgusMeridianLeftPane
        hash="#/argus/F1/1"
        search=""
        runs={sampleRuns}
        drafts={[]}
        inboxCount={0}
        selectValue=""
        onSelectContext={() => {}}
        statusDots={{}}
        onPick={() => {}}
      />,
    );
    const steps = [...document.querySelectorAll("aside.wb-list ol.dot-stepper > li")];
    expect(steps.map((li) => li.textContent)).toEqual([
      "Companies and documents",
      "Profile",
      "Check",
      "Runs",
      "Review",
      "Results",
    ]);
    fireEvent.click(screen.getByRole("button", { name: "Collapse Extraction" }));
    expect(document.querySelectorAll("aside.wb-list ol.dot-stepper > li")).toHaveLength(0);
  });

  it.each([["#/argus/run/ext-run-0", "Results"], ["#/argus/run-review/ext-run-0", "Results"], ["#/argus/glasbox/ext-run-0", "Runs"], ["#/argus/review/ext-run-0", "Review"]])("a page of an extraction's run keeps that extraction's steps: %s is %s", (hash, step) => {
    const runFlow = { flow_id: "F7", run_id: "ext-run-0", companies: [] } as unknown as ArgusDraft;
    wrap(<ArgusMeridianLeftPane hash={hash} search="" runs={sampleRuns} drafts={[]} runFlow={runFlow} inboxCount={0} selectValue="" onSelectContext={() => {}} statusDots={{}} onPick={() => {}} />);
    expect(document.querySelector('ol.dot-stepper [aria-current="step"]')?.textContent).toBe(step);
    expect(screen.getByRole("link", { name: "Profile" }).getAttribute("href")).toBe("#/argus/F7/3");
  });

  it("the settings opened from an extraction keep that extraction's steps, not the newest draft's", () => {
    vi.spyOn(api, "getArgusFlow").mockResolvedValue({ flow_id: "F1", run_id: null, step: 3 } as never);
    wrap(<ArgusMeridianLeftPane hash="#/argus/settings" search="?flow=F1" runs={[]} drafts={sampleDrafts} inboxCount={0} selectValue="" onSelectContext={() => {}} statusDots={{}} onPick={() => {}} />);
    expect(screen.getByRole("link", { name: "Profile" }).getAttribute("href")).toBe("#/argus/F1/3");
    expect(document.querySelector('ol.dot-stepper [aria-current="step"]')?.textContent).toBe("Profile");
  });

  it("a run page without an extraction marks Run history, not Overview", () => {
    wrap(<ArgusMeridianLeftPane hash="#/argus/run/ext-run-0" search="" runs={sampleRuns} drafts={[]} inboxCount={0} selectValue="" onSelectContext={() => {}} statusDots={{}} onPick={() => {}} />);
    expect(screen.getByRole("link", { name: "Run history" }).getAttribute("aria-current")).toBe("page");
    expect(screen.getByRole("link", { name: "Overview" }).getAttribute("aria-current")).toBeNull();
  });

  it("shows collapsible Recent runs and In setup drafts on #/argus", () => {
    wrap(
      <ArgusMeridianLeftPane
        hash="#/argus"
        search="?run=ext-run-1"
        runs={sampleRuns}
        drafts={sampleDrafts}
        inboxCount={0}
        selectValue="run:ext-run-1"
        onSelectContext={() => {}}
        statusDots={{}}
        onPick={() => {}}
      />,
    );
    expect(screen.getAllByText("ext-run-1").length).toBeGreaterThan(0);
    expect(screen.getByText("Acme Corp")).toBeTruthy();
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

describe("the Glasbox row counts studies and opens the active study", () => {
  it("counts extraction runs only, and links to the plain Glasbox when no study is chosen", () => {
    const theme = { ...sampleRuns[0], run_id: "theme-1", run_type: "theme", status: "failed" } as unknown as RunManifest;
    wrap(
      <ArgusMeridianLeftPane hash="#/argus" search="" runs={[...sampleRuns, theme, { ...theme, run_id: "theme-2" }]} drafts={[]} inboxCount={0} selectValue="" onSelectContext={() => {}} statusDots={{}} onPick={() => {}} />,
    );
    const pane = screen.getByRole("complementary", { name: "Argus View" });
    expect(within(pane).getByRole("link", { name: "Glasbox" }).getAttribute("href")).toBe("#/argus/glasbox");
    expect(pane.textContent).not.toContain("failed"); // the two failed theme runs are not studies
    expect(pane.textContent).toContain("1/2 done");
  });
});

describe("Prototype B interactive sub-trees, resizers, and MiniOrb", () => {
  it("navigates via the Extraction steps, has no second way to one page, and handles row clicks", () => {
    const onPick = vi.fn();
    wrap(
      <ArgusMeridianLeftPane
        hash="#/argus"
        search=""
        runs={sampleRuns}
        drafts={sampleDrafts}
        inboxCount={2}
        selectValue="run:ext-run-1"
        onSelectContext={() => {}}
        statusDots={{}}
        onPick={onPick}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Expand Extraction" }));
    // The extraction's stepper links to the latest draft's step 3
    const profile = screen.getByRole("link", { name: "Profile" });
    expect(profile.getAttribute("href")).toBe("#/argus/draft-1/3");
    fireEvent.click(profile);
    expect(onPick).toHaveBeenCalled();

    // Glasbox and Review are one page each: no sub-list whose entries all open the same page
    expect(screen.queryByRole("button", { name: /Glasbox|Review/ })).toBeNull();

    // Click row body outside anchor
    const inspectorRow = screen.getByText("Model calls & spans").closest(".ag-proc-step")!;
    fireEvent.click(inspectorRow);
    expect(window.location.hash).toBe("#/argus/inspector");
  });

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
    expect(drawer.textContent).toContain("ENGINE ROOM LOG");
    fireEvent.click(within(drawer).getByRole("button"));
    expect(drawer.textContent).not.toContain("launch an extraction");
    cleanup();
  });
});
