// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../src/api/client";
import { ArgusMeridianLeftPane } from "../src/components/argus_workbench/ArgusMeridianLeftPane";
import { ArgusMeridianRightPane } from "../src/components/argus_workbench/ArgusMeridianRightPane";
import { ArgusMeridianShell } from "../src/components/argus_workbench/ArgusMeridianShell";
import { OrbChat } from "../src/components/argus/OrbChat";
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
      "#/argus/glasbox",
      "#/argus/review",
      "#/argus/runs",
      "#/argus/inspector",
      "#/argus/desk",
      "#/argus/docs",
    ]);
    expect(within(pane).getByRole("link", { name: "Research Desk" }).getAttribute("aria-current")).toBe("page");
    expect(pane.querySelector(".ag-done-when")?.textContent).toContain("Done when");
    // the same six-step stepper as on a flow route, none of it current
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

describe("ArgusMeridianRightPane (Summary | Pipeline | Audit)", () => {
  it("switches cleanly between Summary, Pipeline, and Audit tabs", () => {
    wrap(
      <ArgusMeridianRightPane
        runs={sampleRuns}
        drafts={sampleDrafts}
        activeRun={sampleRuns[0]}
        inboxCount={4}
        role="analyst"
      />,
    );
    const panel = screen.getByRole("complementary", { name: "Live context inspector" });
    expect(panel.textContent).toContain("ext-run-1");
    expect(panel.textContent).toContain("Open Review");

    fireEvent.click(within(panel).getByRole("tab", { name: "Pipeline" }));
    expect(panel.textContent).toContain("5-stage extraction engine");
    expect(panel.textContent).toContain("Cross-Model Verify");

    fireEvent.click(within(panel).getByRole("tab", { name: "Audit" }));
    expect(panel.textContent).toContain("Recent audit log");
    expect(panel.textContent).toContain("ext-run-0");
  });
});

describe("ArgusMeridianShell", () => {
  it("renders 52px topbar, switches active run/draft, toggles Summary pane, and yields right pane when ContextPanel is open", async () => {
    vi.spyOn(api, "listRuns").mockResolvedValue({ runs: sampleRuns } as never);
    vi.spyOn(api, "listArgusFlows").mockResolvedValue({ flows: sampleDrafts } as never);
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ role: "approver" }), { status: 200 }));

    const { rerender } = wrap(
      <ArgusMeridianShell
        hash="#/argus/glasbox"
        search=""
        inboxCount={2}
        leftHidden={false}
        contextPanelShown={false}
        onSearch={() => {}}
        onPick={() => {}}
      >
        <div>Main child</div>
      </ArgusMeridianShell>,
    );

    expect(screen.getByTestId("argus-meridian-workbench")).toBeTruthy();
    expect(screen.getByRole("complementary", { name: "Live context inspector" })).toBeTruthy();
    expect(screen.getAllByRole("separator").length).toBe(2);

    const select = await screen.findByLabelText("Switch active Argus study or run");
    await waitFor(() => expect(select.textContent).toContain("ext-run-1"));
    fireEvent.change(select, { target: { value: "run:ext-run-0" } });
    expect(window.location.hash).toBe("#/argus/glasbox/ext-run-0");

    fireEvent.change(select, { target: { value: "flow:draft-1" } });
    expect(window.location.hash).toBe("#/argus/draft-1/1");

    // Hide context pane via close button
    fireEvent.click(screen.getByRole("button", { name: "Hide context pane" }));
    expect(screen.queryByRole("complementary", { name: "Live context inspector" })).toBeNull();

    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    rerender(
      <QueryClientProvider client={client}>
        <ArgusMeridianShell
          hash="#/argus/glasbox"
          search=""
          inboxCount={2}
          leftHidden={true}
          contextPanelShown={true}
          onSearch={() => {}}
          onPick={() => {}}
        >
          <div>Main child</div>
        </ArgusMeridianShell>
      </QueryClientProvider>,
    );
    expect(screen.queryByRole("complementary", { name: "Live context inspector" })).toBeNull();
    expect(screen.queryByRole("complementary", { name: "Argus View" })).toBeNull();

    rerender(
      <QueryClientProvider client={client}>
        <ArgusMeridianShell
          hash="#/argus/flow-123/1"
          search=""
          inboxCount={2}
          leftHidden={false}
          contextPanelShown={false}
          onSearch={() => {}}
          onPick={() => {}}
        >
          <div>Flow step 1</div>
        </ArgusMeridianShell>
      </QueryClientProvider>,
    );
    expect(screen.queryByRole("complementary", { name: "Live context inspector" })).toBeNull();
    expect(screen.getByRole("complementary", { name: "Argus View" })).toBeTruthy();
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
  it("expands Glasbox & Review sub-trees, navigates via Extraction preview steps, and handles row clicks", () => {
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

    // The extraction's stepper links to the latest draft's step 3
    const profile = screen.getByRole("link", { name: "Profile" });
    expect(profile.getAttribute("href")).toBe("#/argus/draft-1/3");
    fireEvent.click(profile);
    expect(onPick).toHaveBeenCalled();

    // Expand Glasbox sub-tree and click Running filter
    fireEvent.click(screen.getByRole("button", { name: "Expand Glasbox" }));
    fireEvent.click(screen.getByRole("button", { name: /Running \(1\)/i }));
    expect(window.location.hash).toBe("#/argus/glasbox");

    // Expand Review sub-tree and click Open filter
    fireEvent.click(screen.getByRole("button", { name: "Expand Review" }));
    fireEvent.click(screen.getByRole("button", { name: /Open \(2\)/i }));
    expect(window.location.hash).toBe("#/argus/review");

    // Click row body outside anchor
    const inspectorRow = screen.getByText("Model calls & spans").closest(".ag-proc-step")!;
    fireEvent.click(inspectorRow);
    expect(window.location.hash).toBe("#/argus/inspector");
  });

  it("supports dragging left and right vertical hairline resizers in ArgusMeridianShell", () => {
    vi.spyOn(api, "listRuns").mockResolvedValue({ runs: sampleRuns } as never);
    vi.spyOn(api, "listArgusFlows").mockResolvedValue({ flows: sampleDrafts } as never);
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ role: "analyst" }), { status: 200 }));

    wrap(
      <ArgusMeridianShell
        hash="#/argus/glasbox"
        search=""
        inboxCount={1}
        leftHidden={false}
        contextPanelShown={false}
        onSearch={() => {}}
        onPick={() => {}}
      >
        <div>Body</div>
      </ArgusMeridianShell>,
    );

    const shell = screen.getByTestId("argus-meridian-workbench");
    vi.spyOn(shell, "getBoundingClientRect").mockReturnValue({
      left: 0,
      right: 1200,
      top: 0,
      bottom: 800,
      width: 1200,
      height: 800,
      x: 0,
      y: 0,
      toJSON: () => ({}),
    });

    const leftResizer = screen.getByRole("separator", { name: "Resize process pane" });
    fireEvent.mouseDown(leftResizer, { clientX: 228 });
    fireEvent.mouseMove(window, { clientX: 280 });
    fireEvent.mouseUp(window);
    expect(shell.style.getPropertyValue("--ag-left-w")).toBe("280px");

    const rightResizer = screen.getByRole("separator", { name: "Resize evidence pane" });
    fireEvent.mouseDown(rightResizer, { clientX: 860 });
    fireEvent.mouseMove(window, { clientX: 800 });
    fireEvent.mouseUp(window);
    expect(shell.style.getPropertyValue("--ag-right-w")).toBe("400px");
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

  it("renders Glasbox Engine Room drawer, live Stage Timing Waterfall, and Review docked Evidence & Decision box", async () => {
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

    // 1. Glasbox Engine Room drawer renders & collapses cleanly
    wrap(<ArgusGlasbox runId={null} />);
    const drawer = await screen.findByTestId("glasbox-engine-drawer");
    expect(drawer.textContent).toContain("ENGINE ROOM LOG");
    fireEvent.click(within(drawer).getByRole("button"));
    expect(drawer.textContent).not.toContain("launch an extraction");
    cleanup();

    // 2. Right Pane on #/argus/glasbox shows Stage Timing Waterfall + Completed company
    wrap(
      <ArgusMeridianRightPane
        hash="#/argus/glasbox"
        runs={sampleRuns}
        drafts={sampleDrafts}
        activeRun={sampleRuns[0]}
        inboxCount={3}
        role="analyst"
      />,
    );
    const wf = await screen.findByTestId("glasbox-waterfall");
    expect(wf.textContent).toContain("Read");
    await waitFor(() => expect(screen.getByText("Enel SpA")).toBeTruthy());
    expect(screen.getByText("Open completed in Review →")).toBeTruthy();
    cleanup();

    // 3. Right Pane on #/argus/review shows docked Evidence & Decision box
    wrap(
      <ArgusMeridianRightPane
        hash="#/argus/review"
        runs={sampleRuns}
        drafts={sampleDrafts}
        activeRun={sampleRuns[0]}
        inboxCount={3}
        role="analyst"
      />,
    );
    const box = screen.getByTestId("review-decision-box");
    expect(box.textContent).toContain("3 items awaiting decision");
    expect(box.textContent).toContain("Approve");
  });
});
