// Spec legacy-screens-linear, slice 3: the head of the Agent and of the authority run, and the elements that keep a frame.
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor } from "@testing-library/react";
import { renderWithQuery as render } from "./withQuery";
import { Agent } from "../src/pages/Agent";
import { AuthorityTaxonomyRun } from "../src/pages/AuthorityTaxonomyRun";
import type { Selection } from "../src/lib/agent";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

/** Routes fetch by path (a `*` suffix matches a prefix); an unrouted call answers 404. */
function routeFetch(routes: Record<string, unknown>) {
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const path = new URL(input instanceof Request ? input.url : String(input), "http://x").pathname;
    const hit = Object.entries(routes).find(([k]) => path === k || (k.endsWith("*") && path.startsWith(k.slice(0, -1))));
    return hit ? json(hit[1]) : json({ detail: "not found" }, 404);
  }));
}

const plan = (status: string, calls: unknown[]) => ({
  id: "p1", brief: "Compare A and B", script: "a = x()", dry_run: [], status, approved_by: null, approved_at: null, error: null, version: 1,
  previous_scripts: [], calls, created_at: "2026-12-13T10:00:00Z", source_ask_id: null, source_ask: null, source_exploration_id: null, source_exploration: null,
});

function Screen() {
  const [selected, setSelected] = useState<Selection>({ kind: "plan", id: "p1" });
  return <Agent selected={selected} onSelect={setSelected} canAsk focusToken={0} pendingAsk={null} onPendingAskTaken={() => {}} />;
}

beforeEach(() => {
  vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  vi.stubGlobal("IntersectionObserver", class { observe() {} unobserve() {} disconnect() {} });
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({ fillStyle: "", fillRect: () => {}, getImageData: () => ({ data: [0, 0, 0, 255] }) } as unknown as CanvasRenderingContext2D);
  window.HTMLElement.prototype.scrollIntoView = vi.fn();
  window.HTMLElement.prototype.scrollTo = vi.fn();
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const crumbs = () => [...screen.getByRole("navigation", { name: "Breadcrumb" }).querySelectorAll("li")].map((li) => li.textContent).join(" / ");
const base = { "/api/agent/ask-threads": [], "/api/agent/explorations": [], "/api/agent/inbox": [], "/api/waiting": { total: 0 }, "/api/refine/threads": [], "/api/agent/presentations": [] };

describe("Agent (AC-20b, AC-20c, AC-27, AC-28)", () => {
  it("has the shared head with the mark and the Stage button (the Threads drawer is the list pane), and frames the approval card and the composer only", async () => {
    routeFetch({ ...base, "/api/plans": [plan("draft", [])], "/api/plans/p1": plan("draft", []) });
    const { container } = render(<Screen />);
    await screen.findByRole("heading", { name: "Approve this plan?" });
    expect(crumbs()).toBe("Home / Agent ARP");
    const head = container.querySelector("header.scr-head.agent-head")!;
    expect(head.querySelector("svg.agent-mark")).toBeTruthy();
    expect(head.querySelectorAll(".scr-aside button")).toHaveLength(1);
    expect([...container.querySelectorAll("[data-box]")].map((e) => (e as HTMLElement).dataset.box)).toEqual(["decision", "chat"]);
  });

  it("frames a running call card as an agent's work and leaves a done one bare", async () => {
    const calls = [
      { seq: 1, kind: "extraction", params: {}, status: "running", run_id: null, result_ref: null },
      { seq: 2, kind: "report_render", params: {}, status: "done", run_id: "r2", result_ref: null },
    ];
    routeFetch({ ...base, "/api/plans": [plan("running", calls)], "/api/plans/p1": plan("running", calls) });
    const { container } = render(<Screen />);
    await waitFor(() => expect(container.querySelectorAll("li.agent-call")).toHaveLength(2));
    const [running, done] = [...container.querySelectorAll<HTMLElement>("li.agent-call")];
    expect(running.dataset.box).toBe("agent");
    expect(done.dataset.box).toBeUndefined();
  });
});

describe("Authority run head (AC-19, AC-29)", () => {
  it("names the start form, a loaded run by its theme, and a missing run", async () => {
    routeFetch({});
    const start = render(<AuthorityTaxonomyRun />);
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Build from authority sources");
    expect(crumbs()).toBe("Theme Lab / Define theme / Authority sources");
    start.unmount();

    routeFetch({}); // every route answers 404
    const missing = render(<AuthorityTaxonomyRun runId="gone" />);
    expect((await screen.findByRole("heading", { level: 1 })).textContent).toBe("Run not found");
    expect(crumbs()).toBe("Theme Lab / Define theme / Authority sources / Run not found");
    expect(screen.queryByText("Taxonomies")).toBeNull();
    missing.unmount();

    const run = { run_id: "hyd", theme_name: "Hydrogen", stage: "awaiting_sources", error: null, notes: [], candidates: [], selection: null, draft: null };
    routeFetch({ "/api/authority-taxonomy/runs/hyd": run });
    render(<AuthorityTaxonomyRun runId="hyd" />);
    expect((await screen.findByRole("heading", { level: 1 })).textContent).toBe("Hydrogen");
    expect(crumbs()).toBe("Theme Lab / Define theme / Authority sources / Hydrogen");
  });
});
