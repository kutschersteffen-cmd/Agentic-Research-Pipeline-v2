// Spec legacy-screens-linear, slice 5: the Agent's stage is the Trace tab of the context panel (AC-41, AC-42, AC-43, AC-44).
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { renderWithQuery as render } from "./withQuery";
import { PanelHost } from "./PanelHost";
import { Agent } from "../src/pages/Agent";
import { PanelShowContext } from "../src/lib/contextPanel";
import type { Selection } from "../src/lib/agent";

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });

/** Routes fetch by path (a `*` suffix matches a prefix); an unrouted call answers 404. */
function routeFetch(routes: Record<string, unknown>) {
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const path = new URL(input instanceof Request ? input.url : String(input), "http://x").pathname;
    const hit = Object.entries(routes).find(([k]) => path === k || (k.endsWith("*") && path.startsWith(k.slice(0, -1))));
    return hit ? json(hit[1]) : new Response(JSON.stringify({ detail: "not found" }), { status: 404, headers: { "Content-Type": "application/json" } });
  }));
}

const PLAN = {
  id: "p1", brief: "Compare A and B", script: "a = x()\nb = y()\nc = z()", dry_run: [], status: "draft", approved_by: null, approved_at: null, error: null,
  version: 1, previous_scripts: [], calls: [], created_at: "2026-12-13T10:00:00Z", source_ask_id: null, source_ask: null, source_exploration_id: null, source_exploration: null,
};
const base = {
  "/api/plans": [PLAN], "/api/plans/p1": PLAN, "/api/agent/ask-threads": [], "/api/agent/explorations": [], "/api/agent/inbox": [],
  "/api/waiting": { total: 0 }, "/api/refine/threads": [], "/api/agent/presentations": [],
};

function Screen({ initial, show = () => undefined }: { initial: Selection; show?: (tab?: string) => void }) {
  const [selected, setSelected] = useState<Selection>(initial);
  return (
    <PanelShowContext.Provider value={show}>
      <PanelHost>
        <Agent selected={selected} onSelect={setSelected} canAsk focusToken={0} pendingAsk={null} onPendingAskTaken={() => {}} />
      </PanelHost>
    </PanelShowContext.Provider>
  );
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

describe("Agent stage in the panel", () => {
  it("publishes a plan's five views as the Trace tab, with the thread's title, and Stage opens the panel on it", async () => {
    routeFetch(base);
    const show = vi.fn();
    const { container } = render(<Screen initial={{ kind: "plan", id: "p1" }} show={show} />);
    const trace = await screen.findByRole("tabpanel", { name: "trace" });
    expect(within(trace).getAllByRole("tab").map((t) => t.textContent)).toEqual(["Board", "Steps", "Diff", "Audit", "Mini-app"]);
    expect(within(trace).getByRole("tab", { name: "Board" }).getAttribute("aria-selected")).toBe("true");
    expect(container.querySelector("aside.agent-stage")).toBeNull();
    expect(container.querySelector(".ctx-head h2")?.textContent).toBe("Compare A and B"); // the panel head
    fireEvent.click(within(trace).getByRole("tab", { name: "Steps" }));
    expect(within(trace).getByLabelText("Plan steps, read-only").textContent).toContain("b = y()");
    fireEvent.click(screen.getByRole("button", { name: "Stage" }));
    expect(show).toHaveBeenCalledWith("trace");
  });

  it("publishes nothing without a thread, and the Stage button is disabled", async () => {
    routeFetch({ ...base, "/api/plans": [] });
    render(<Screen initial={null} />);
    await screen.findByRole("button", { name: "Stage" });
    expect((screen.getByRole("button", { name: "Stage" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.queryByRole("tabpanel", { name: "trace" })).toBeNull();
  });
});
