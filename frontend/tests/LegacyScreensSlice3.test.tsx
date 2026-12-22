// Spec legacy-screens-linear, slice 3: the head of the Agent and of the authority run, and the elements that keep a frame.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor } from "@testing-library/react";
import { renderWithQuery as render } from "./withQuery";
import { AgentScreen } from "./AgentScreen";
import { AuthorityTaxonomyRun } from "../src/pages/AuthorityTaxonomyRun";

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

const Screen = () => <AgentScreen initial={{ kind: "plan", id: "p1" }} />;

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

/** The title in the page bar: nothing else names the page there. */
const barTitle = () => [...document.querySelector(".page-bar")!.childNodes].filter((n) => (n as HTMLElement).className !== "scr-aside").map((n) => n.textContent).join("|");
const base = { "/api/agent/turn-threads": [], "/api/agent/ask-threads": [], "/api/agent/explorations": [], "/api/agent/inbox": [], "/api/waiting": { total: 0 }, "/api/refine/threads": [], "/api/agent/presentations": [] };

describe("Agent (AC-20b, AC-20c, AC-27, AC-28)", () => {
  it("has the shared head with the plan's title alone, and frames the open decision only", async () => {
    routeFetch({ ...base, "/api/plans": [plan("draft", [])], "/api/plans/p1": plan("draft", []) });
    const { container } = render(<Screen />);
    await screen.findByText("Run this plan?");
    expect(barTitle()).toBe("Compare A and B");
    expect(container.querySelectorAll(".page-bar button, .page-sub")).toHaveLength(0); // the panel is open, so the head is the title alone
    expect([...container.querySelectorAll("[data-box]")].map((e) => (e as HTMLElement).dataset.box)).toEqual(["decision"]);
  });

  it("names a running step as ARP's work and a done one as done, without a frame", async () => {
    const calls = [
      { seq: 1, kind: "extraction", params: {}, status: "running", run_id: null, result_ref: null },
      { seq: 2, kind: "report_render", params: {}, status: "done", run_id: "r2", result_ref: null },
    ];
    const running = { ...plan("running", calls), dry_run: calls.map(({ seq, kind }) => ({ seq, kind, params: {}, depends_on: null })) };
    routeFetch({ ...base, "/api/plans": [running], "/api/plans/p1": running });
    const { container } = render(<Screen />);
    await waitFor(() => expect(container.querySelectorAll(".ag-plan li")).toHaveLength(2));
    expect([...container.querySelectorAll(".ag-plan-state")].map((e) => e.textContent)).toEqual(["Running", "Done"]);
    expect(container.querySelectorAll("[data-box]")).toHaveLength(0);
  });
});

describe("Authority run head (AC-19, AC-29)", () => {
  it("names the start form, a loaded run by its theme, and a missing run", async () => {
    routeFetch({});
    const start = render(<AuthorityTaxonomyRun />);
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Build from authority sources");
    expect(barTitle()).toBe("Build from authority sources");
    start.unmount();

    routeFetch({}); // every route answers 404
    const missing = render(<AuthorityTaxonomyRun runId="gone" />);
    expect((await screen.findByRole("heading", { level: 1 })).textContent).toBe("Run not found");
    expect(barTitle()).toBe("Run not found");
    expect(screen.queryByText("Taxonomies")).toBeNull();
    missing.unmount();

    const run = { run_id: "hyd", theme_name: "Hydrogen", stage: "awaiting_sources", error: null, notes: [], candidates: [], selection: null, draft: null };
    routeFetch({ "/api/authority-taxonomy/runs/hyd": run });
    render(<AuthorityTaxonomyRun runId="hyd" />);
    expect((await screen.findByRole("heading", { level: 1 })).textContent).toBe("Hydrogen");
    expect(barTitle()).toBe("Hydrogen");
  });
});
