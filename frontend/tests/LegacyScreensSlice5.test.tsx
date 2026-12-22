// Spec legacy-screens-linear, slice 5: the Agent's stage is a tab of the context panel (AC-41, AC-42, AC-43, AC-44); research-workbench slice 8 names it Thread.
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { renderWithQuery as render } from "./withQuery";
import { PanelHost } from "./PanelHost";
import { Agent } from "../src/pages/Agent";
import { SlotListPane } from "../src/components/workbench/ListSlot";
import { PanelShowContext } from "../src/lib/contextPanel";
import type { Selection } from "../src/lib/agent";

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });

/** Routes fetch by path (a `*` suffix matches a prefix); a function value answers with the request's method. An unrouted call answers 404. */
function routeFetch(routes: Record<string, unknown>) {
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const req = input instanceof Request ? input : null;
    const path = new URL(req ? req.url : String(input), "http://x").pathname;
    const hit = Object.entries(routes).find(([k]) => path === k || (k.endsWith("*") && path.startsWith(k.slice(0, -1))));
    return hit ? json(typeof hit[1] === "function" ? hit[1](req?.method ?? init.method ?? "GET") : hit[1]) : new Response(JSON.stringify({ detail: "not found" }), { status: 404, headers: { "Content-Type": "application/json" } });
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
        <SlotListPane name="Agent ARP" onPick={() => undefined} />
        <button onClick={() => setSelected(null)}>Leave the thread</button>{/* the router's part of "New thread" */}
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
  it("publishes a plan's five views as the Thread tab, with the thread's title, and Stage opens the panel on it", async () => {
    routeFetch(base);
    const show = vi.fn();
    const { container } = render(<Screen initial={{ kind: "plan", id: "p1" }} show={show} />);
    const trace = await screen.findByRole("tabpanel", { name: "thread" });
    expect(within(trace).getAllByRole("tab").map((t) => t.textContent)).toEqual(["Board", "Steps", "Diff", "Audit", "Mini-app"]);
    expect(within(trace).getByRole("tab", { name: "Board" }).getAttribute("aria-selected")).toBe("true");
    expect(container.querySelector("aside.agent-stage")).toBeNull();
    expect(container.querySelector(".ctx-head h2")?.textContent).toBe("Compare A and B"); // the panel head
    fireEvent.click(within(trace).getByRole("tab", { name: "Steps" }));
    expect(within(trace).getByLabelText("Plan steps, read-only").textContent).toContain("b = y()");
    fireEvent.click(screen.getByRole("button", { name: "Stage" }));
    expect(show).toHaveBeenCalledWith("thread");
  });

  it("publishes only a note without a thread, and the Stage button is disabled", async () => {
    routeFetch({ ...base, "/api/plans": [] });
    render(<Screen initial={null} />);
    await screen.findByRole("button", { name: "Stage" });
    expect((screen.getByRole("button", { name: "Stage" }) as HTMLButtonElement).disabled).toBe(true);
    const thread = screen.getByRole("tabpanel", { name: "thread" });
    expect(thread.textContent).toBe("The selected thread’s plan, board and audit trail show here.");
  });

  it("titles a refine thread's panel with the document once it has loaded", async () => {
    routeFetch({
      ...base, "/api/refine/deck/rpt_1/turns": [], "/api/reports/rpt_1": { report_id: "rpt_1", title: "Climate review", status: "completed", output_files: [], has_deck: true, deck_edited_since_render: false },
      "/api/reports/rpt_1/deck/html": "<html></html>",
    });
    const { container } = render(<Screen initial={{ kind: "refine", id: "deck/rpt_1" }} />);
    await screen.findByRole("tabpanel", { name: "thread" });
    await waitFor(() => expect(container.querySelector(".ctx-head h2")?.textContent).toContain("Climate review"));
  });

  /** A done exploration without a mini-app; making one stores its page. */
  function routeExploration() {
    let html: string | null = null;
    const exploration = () => ({
      id: "e1", question: "Which holdings lack a plan?", status: "done", label: "exploratory", accepted_at: null, accepted_by: null, code: "", result: [],
      tool_calls: [], created_at: "2026-12-13T10:00:00Z", source_ask: null, miniapp_html: html, miniapp_asks: [],
    });
    routeFetch({
      ...base, "/api/agent/explorations": [exploration()],
      "/api/agent/explorations/e1": (method: string) => { if (method === "POST") html = "<p>hi</p>"; return exploration(); },
      "/api/agent/explorations/e1/miniapp": () => { html = "<p>hi</p>"; return exploration(); },
      "/api/agent/boards/exploration/e1": { thread_kind: "exploration", thread_id: "e1", blocks: [] },
    });
    HTMLDialogElement.prototype.showModal ||= function () { this.setAttribute("open", ""); };
  }

  it("Show as mini-app opens the panel on Thread with the Mini-app tab selected and focused, and the list pane has the threads", async () => {
    routeExploration();
    const show = vi.fn();
    render(<Screen initial={{ kind: "exploration", id: "e1" }} show={show} />);
    fireEvent.click(await screen.findByRole("button", { name: "Show as mini-app" }));
    await waitFor(() => expect(show).toHaveBeenCalledWith("thread"));
    const tab = await screen.findByRole("tab", { name: "Mini-app" });
    await waitFor(() => expect(document.activeElement).toBe(tab));
    expect(tab.getAttribute("aria-selected")).toBe("true");
    expect(within(screen.getByRole("complementary", { name: "Agent ARP" })).getByRole("link", { name: "New thread" })).toBeTruthy();
  });

  it("Show as mini-app opens the panel from its button, also when a frame passes before the button is enabled again", async () => {
    routeExploration();
    const focused: string[] = []; // what has focus when the panel opens: closing the panel returns there
    render(<Screen initial={{ kind: "exploration", id: "e1" }} show={() => focused.push(document.activeElement?.id ?? "")} />);
    const button = await screen.findByRole<HTMLButtonElement>("button", { name: "Show as mini-app" });
    const disabledAtFrame: boolean[] = [];
    vi.stubGlobal("requestAnimationFrame", (cb: FrameRequestCallback) => {
      const frame = () => { disabledAtFrame.push(button.disabled); cb(0); };
      if (disabledAtFrame.length === 0) queueMicrotask(frame); // before React draws
      else setTimeout(frame, 5);
      return 0;
    });
    fireEvent.click(button);
    await waitFor(() => expect(focused).toEqual(["agent-show-miniapp"]));
    expect(disabledAtFrame[0]).toBe(true);
  });

  it("a mini-app that is ready after the reader left its thread does not open the panel", async () => {
    routeExploration();
    const answer = globalThis.fetch;
    let ready = () => {};
    const made = new Promise<void>((resolve) => { ready = resolve; });
    let answered = false;
    vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
      const making = (input instanceof Request ? input.url : String(input)).endsWith("/miniapp");
      if (making) await made;
      const response = await answer(input, init);
      answered ||= making;
      return response;
    });
    vi.stubGlobal("requestAnimationFrame", (cb: FrameRequestCallback) => { setTimeout(() => cb(0), 1); return 0; });
    const show = vi.fn();
    render(<Screen initial={{ kind: "exploration", id: "e1" }} show={show} />);
    fireEvent.click(await screen.findByRole("button", { name: "Show as mini-app" }));
    fireEvent.click(screen.getByRole("button", { name: "Leave the thread" }));
    await waitFor(() => expect(document.getElementById("agent-show-miniapp")).toBeNull());
    ready();
    await waitFor(() => expect(answered).toBe(true));
    await new Promise((resolve) => setTimeout(resolve, 200)); // longer than all the frames the focus is tried in
    expect(show).not.toHaveBeenCalled();
  });
});
