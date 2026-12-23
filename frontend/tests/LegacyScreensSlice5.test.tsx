// The side panel of Agent ARP: the Steps and Sources panes, a document's own pane, and a calculation's mini-app (approved layout of 2026-12-22;
// before that the Thread tab of spec legacy-screens-linear, slice 5).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { renderWithQuery as render } from "./withQuery";
import { AgentScreen as Screen } from "./AgentScreen";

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
  "/api/plans": [PLAN], "/api/plans/p1": PLAN, "/api/agent/turn-threads": [], "/api/agent/ask-threads": [], "/api/agent/explorations": [], "/api/agent/inbox": [],
  "/api/waiting": { total: 0 }, "/api/refine/threads": [], "/api/agent/presentations": [],
};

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

const pane = (name: string) => within(screen.getByRole("tabpanel", { name }));

describe("the side panel of Agent ARP", () => {
  it("shows a plan's steps, with its board, approval record and stored steps folded below them", async () => {
    routeFetch(base);
    const { container } = render(<Screen initial={{ kind: "plan", id: "p1" }} />);
    await screen.findByText("Run this plan?");
    expect(container.querySelector(".ctx-head h2")?.textContent).toBe("Steps and sources");
    expect(screen.getAllByRole("tabpanel").map((t) => t.getAttribute("aria-label"))).toEqual(["Steps", "Sources"]);
    expect(pane("Steps").getByText("Your approval")).toBeTruthy();
    expect([...container.querySelectorAll(".ag-fold > summary")].map((x) => x.textContent)).toEqual(["Board", "Approval, models and cost", "Steps as ARP stores them"]);
    fireEvent.click(pane("Steps").getByText("Steps as ARP stores them"));
    expect((await screen.findByLabelText("Plan steps, read-only")).textContent).toContain("b = y()");
    fireEvent.click(pane("Steps").getByText("Approval, models and cost"));
    expect(await pane("Steps").findByText("Not approved yet.")).toBeTruthy();
  });

  it("says what the panes will show before the first question", async () => {
    routeFetch({ ...base, "/api/plans": [] });
    render(<Screen />);
    expect(await pane("Steps").findByText(/The steps and sources of an answer show up here/)).toBeTruthy();
    expect(pane("Sources").getByText("No sources yet. They appear with the answer.")).toBeTruthy();
  });

  it("gives a refined document one pane of its own, and the page its title once it has loaded", async () => {
    routeFetch({
      ...base, "/api/refine/deck/rpt_1/turns": [], "/api/reports/rpt_1": { report_id: "rpt_1", title: "Climate review", status: "completed", output_files: [], has_deck: true, deck_edited_since_render: false },
      "/api/reports/rpt_1/deck/html": "<html></html>",
    });
    const { container } = render(<Screen initial={{ kind: "refine", id: "deck/rpt_1" }} />);
    expect((await screen.findByRole("heading", { level: 1, name: /Climate review/ }))).toBeTruthy();
    expect([...container.querySelectorAll(".ctx-body")].map((t) => t.getAttribute("aria-label"))).toEqual(["Document"]);
  });

  it("makes a calculation's mini-app in place, below its code", async () => {
    let html: string | null = null;
    const exploration = () => ({
      id: "e1", question: "Which holdings lack a plan?", status: "done", label: "exploratory", accepted_at: null, accepted_by: null, code: "x = 1", result: [],
      tool_calls: [], narrative: null, narrative_unverified: [], created_at: "2026-12-13T10:00:00Z", source_ask: null, miniapp_html: html, miniapp_asks: [],
    });
    routeFetch({
      ...base, "/api/agent/explorations": [exploration()], "/api/agent/explorations/e1": () => exploration(),
      "/api/agent/explorations/e1/miniapp": () => { html = "<p>hi</p>"; return exploration(); },
    });
    HTMLDialogElement.prototype.showModal ||= function () { this.setAttribute("open", ""); };
    render(<Screen initial={{ kind: "exploration", id: "e1" }} />);
    fireEvent.click(await screen.findByRole("button", { name: "Show as mini-app" }));
    await waitFor(() => expect(pane("Steps").getByTitle("Mini-app: Which holdings lack a plan?")).toBeTruthy());
    expect(within(screen.getByRole("complementary", { name: "Agent ARP" })).getByRole("link", { name: "New chat" })).toBeTruthy();
  });
});
