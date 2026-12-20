// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../src/api/client";
import { ArgusMeridianLeftPane } from "../src/components/argus_workbench/ArgusMeridianLeftPane";
import { ArgusMeridianRightPane } from "../src/components/argus_workbench/ArgusMeridianRightPane";
import { ArgusMeridianShell } from "../src/components/argus_workbench/ArgusMeridianShell";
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

describe("ArgusMeridianLeftPane (Prototype B 3-Panel Hairline Workbench)", () => {
  it("renders ACTIVE STUDY selector, all 8 Argus screen links with exact names, Extraction step tree, and DONE WHEN footer", () => {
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
    expect(pane.textContent).toContain("1. Universe & Identity");
    expect(pane.textContent).toContain("3. Profile");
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

  it("shows Recent runs and In setup drafts on #/argus", () => {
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
    const panel = screen.getByRole("complementary", { name: "Argus View context inspector" });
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

describe("ArgusMeridianShell (Prototype B 3-Pane Resizable Shell)", () => {
  it("renders 3 panes with draggable resizers, switches active study/run, hides context pane, and yields on ContextPanel or flow routes", async () => {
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
    expect(screen.getByRole("complementary", { name: "Argus View context inspector" })).toBeTruthy();
    expect(screen.getAllByRole("separator").length).toBe(2);

    const select = await screen.findByLabelText("Switch active Argus study or run");
    await waitFor(() => expect(select.textContent).toContain("ext-run-1"));
    fireEvent.change(select, { target: { value: "run:ext-run-0" } });
    expect(window.location.hash).toBe("#/argus/glasbox/ext-run-0");

    fireEvent.change(select, { target: { value: "flow:draft-1" } });
    expect(window.location.hash).toBe("#/argus/draft-1/1");

    // Hide context pane via close button
    fireEvent.click(screen.getByRole("button", { name: "Hide context pane" }));
    expect(screen.queryByRole("complementary", { name: "Argus View context inspector" })).toBeNull();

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
    expect(screen.queryByRole("complementary", { name: "Argus View context inspector" })).toBeNull();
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
    expect(screen.queryByRole("complementary", { name: "Argus View context inspector" })).toBeNull();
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
