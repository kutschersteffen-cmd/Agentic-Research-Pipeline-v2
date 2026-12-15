// Spec research-workbench, slice 8: Notes & reports (the Agent page) with its Presentation and RFP answers modes (AC-62, AC-64, AC-65).
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { renderWithQuery as render } from "./withQuery";
import { PanelHost } from "./PanelHost";
import { Agent } from "../src/pages/Agent";
import { SlotListPane } from "../src/components/workbench/ListSlot";
import type { Selection } from "../src/lib/agent";

type Handler = (body: unknown) => unknown;
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

/** Routes fetch by `METHOD /path`; an unrouted call answers 404. */
function routeFetch(routes: Record<string, Handler>) {
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const req = input instanceof Request ? input : null;
    const u = new URL(req ? req.url : String(input), "http://x");
    const key = `${req?.method ?? init.method ?? "GET"} ${u.pathname}`;
    const hit = routes[key];
    return hit ? json(hit(null)) : json({ detail: `unrouted ${key}` }, 404);
  }));
}

const base: Record<string, Handler> = {
  "GET /api/plans": () => [], "GET /api/agent/ask-threads": () => [], "GET /api/agent/explorations": () => [], "GET /api/agent/inbox": () => [],
  "GET /api/waiting": () => ({ total: 0 }), "GET /api/refine/threads": () => [], "GET /api/agent/presentations": () => [],
  "GET /api/reports": () => ({ reports: [] }), "GET /api/reports/templates": () => ({ templates: [] }),
  "GET /api/rfp/library": () => [], "GET /api/rfp/documents": () => [],
};

function Screen({ search = "", initial = null }: { search?: string; initial?: Selection }) {
  const [query, setQuery] = useState(search);
  const [selected, setSelected] = useState<Selection>(initial);
  return (
    <PanelHost>
      <SlotListPane name="Notes & reports" onPick={() => undefined} />
      <main id="main">
        <Agent selected={selected} onSelect={setSelected} canAsk focusToken={0} pendingAsk={null} onPendingAskTaken={() => undefined} search={query} onSearch={setQuery} />
      </main>
    </PanelHost>
  );
}

beforeEach(() => {
  vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  vi.stubGlobal("IntersectionObserver", class { observe() {} unobserve() {} disconnect() {} });
  window.HTMLElement.prototype.scrollIntoView = vi.fn();
  window.HTMLElement.prototype.scrollTo = vi.fn();
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const pressed = () => screen.getAllByRole("button", { pressed: true }).map((b) => b.textContent);

describe("Notes & reports (AC-62)", () => {
  it("has the mode segment with Ask selected, one textarea and no h2 in main, and a Thread tab in the panel", async () => {
    routeFetch(base);
    render(<Screen />);
    const modes = await screen.findByRole("group", { name: "Mode" });
    expect(within(modes).getAllByRole("button").map((b) => b.textContent)).toEqual(["Ask", "Research", "Explore", "Presentation", "RFP answers"]);
    expect(pressed()).toEqual(["Ask"]);
    const main = document.getElementById("main")!;
    expect(main.querySelectorAll("textarea")).toHaveLength(1);
    expect(main.querySelectorAll("h2")).toHaveLength(0);
    expect(screen.getByRole("tabpanel", { name: "thread" })).toBeTruthy();
    const list = screen.getByRole("complementary", { name: "Notes & reports" });
    expect(within(list).getByRole("heading", { level: 2, name: "Notes & reports" })).toBeTruthy();
    expect(within(list).getByRole("link", { name: "Presentations" }).getAttribute("href")).toBe("#/agent?mode=presentation");
    expect(within(list).getByRole("link", { name: "RFP answers" }).getAttribute("href")).toBe("#/agent?mode=rfp");
  });

  it("selects the mode named by ?mode=", async () => {
    routeFetch(base);
    render(<Screen search="?mode=explore" />);
    await screen.findByRole("group", { name: "Mode" });
    expect(pressed()).toEqual(["Explore"]);
  });
});

describe("Presentation mode (AC-65)", () => {
  it("lists a report's sections in the page and opens the picked one in the panel's Slide tab", async () => {
    const sections = ["Overview", "Emissions", "Targets", "Outlook"].map((heading) => ({ heading, layout_hint: "standard", appendix: false, narrative: [], chart: null, table: null, speaker_notes: "" }));
    routeFetch({ ...base, "GET /api/reports/p1/plan": () => ({ title: "Q3", subtitle: "", sections }) });
    render(<Screen search="?mode=presentation&id=p1" />);
    const items = await screen.findByRole("list", { name: "Sections" });
    expect(within(items).getAllByRole("listitem")).toHaveLength(4);
    expect(document.getElementById("main")!.contains(items)).toBe(true);
    fireEvent.click(within(items).getAllByRole("button")[1]);
    const slide = await screen.findByRole("tabpanel", { name: "slide" });
    expect(within(slide).getByDisplayValue("Emissions")).toBeTruthy();
    expect(within(items).getAllByRole("button")[1].getAttribute("aria-pressed")).toBe("true");
  });
});

describe("RFP answers mode (AC-64)", () => {
  const question = (id: number, over: Record<string, unknown> = {}) => ({
    id, location: `RFP!A${id}`, question: `Question ${id}?`, answer: `Answer ${id}`, answer_location: `RFP!B${id}`, status: "needs_review", assignee: null,
    base_entry_id: null, document_priority: null, flags: [], kept_share: null, last_editor: null, segments: [], sources: [], ...over,
  });
  const summary = (id: number) => ({ id, investor: `Investor ${id}`, due_date: null, filename: `rfp_${id}.xlsx`, run_status: "done", not_located: 0, question_count: 2, approved_count: 0 });
  const project = (id: number) => ({ ...summary(id), questions: [question(1), question(2)] });

  it("opens the newest RFP as a question table; a question gives the panel an Answer tab with a decision box, and a Library tab", async () => {
    routeFetch({
      ...base, "GET /api/rfp/projects": () => [summary(3), summary(7)], "GET /api/rfp/projects/7": () => project(7),
    });
    render(<Screen search="?mode=rfp" />);
    const table = (await screen.findByRole("table", { name: "Questions" }));
    expect(within(table).getAllByRole("row")).toHaveLength(3); // the head and two questions
    expect(within(document.getElementById("main")!).getByText(/rfp_7\.xlsx/)).toBeTruthy();
    expect(screen.queryByRole("tabpanel", { name: "answer" })).toBeNull();
    expect(screen.getByRole("tabpanel", { name: "library" })).toBeTruthy();
    fireEvent.click(within(table).getByText("Question 2?"));
    const answer = await screen.findByRole("tabpanel", { name: "answer" });
    expect(answer.querySelector('[data-box="decision"]')).toBeTruthy();
    expect(within(answer).getByDisplayValue("Answer 2")).toBeTruthy();
  });

  it("opens the RFP named by &project=", async () => {
    routeFetch({ ...base, "GET /api/rfp/projects": () => [summary(3), summary(7)], "GET /api/rfp/projects/3": () => project(3) });
    render(<Screen search="?mode=rfp&project=3" />);
    await waitFor(() => expect(within(document.getElementById("main")!).getByText(/rfp_3\.xlsx/)).toBeTruthy());
  });
});
