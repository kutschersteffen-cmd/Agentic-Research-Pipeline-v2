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
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({ fillStyle: "", fillRect: () => {}, getImageData: () => ({ data: [0, 0, 0, 255] }) } as unknown as CanvasRenderingContext2D); // the Board reads theme colours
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
    expect(within(list).getByRole("link", { name: "Standard reports" }).getAttribute("href")).toBe("#/reports"); // the way to the Standard reports page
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

describe("editing a section from the panel's Slide tab", () => {
  const section = (heading: string, extra = {}) => ({ heading, layout_hint: "standard", appendix: false, narrative: ["a", "b"], chart: null, table: null, speaker_notes: "", ...extra });
  it("renames, re-lays out, moves and removes sections", async () => {
    const sections = [section("Overview"), section("Emissions", { chart: { dataset_id: "d1", chart_type: "bar" } }), section("Targets", { table: { dataset_id: "d2" } })];
    routeFetch({ ...base, "GET /api/reports/p1/plan": () => ({ title: "Q3", subtitle: "", sections }) });
    render(<Screen search="?mode=presentation&id=p1" />);
    const items = await screen.findByRole("list", { name: "Sections" });
    fireEvent.click(within(items).getAllByRole("button")[1]);
    const slide = await screen.findByRole("tabpanel", { name: "slide" });
    expect(within(slide).getByText("Chart on dataset d1")).toBeTruthy();
    fireEvent.change(within(slide).getByLabelText("Section 2 heading"), { target: { value: "Scope 1" } });
    fireEvent.change(within(slide).getByLabelText("Section 2 chart type"), { target: { value: "line" } });
    fireEvent.change(within(slide).getByLabelText("Section 2 layout"), { target: { value: "text_only" } });
    fireEvent.change(within(slide).getByRole("textbox", { name: /Narrative/ }), { target: { value: "one\ntwo\nthree" } });
    fireEvent.click(within(slide).getByRole("checkbox", { name: /Appendix/ }));
    await waitFor(() => expect(within(items).getAllByRole("button")[1].textContent).toContain("Scope 1"));
    fireEvent.click(within(slide).getByRole("button", { name: /down/ }));
    await waitFor(() => expect(within(items).getAllByRole("button")[2].textContent).toContain("Scope 1"));
    fireEvent.click(within(await screen.findByRole("tabpanel", { name: "slide" })).getByRole("button", { name: "Remove" }));
    await waitFor(() => expect(within(items).getAllByRole("listitem")).toHaveLength(2));
  });
});

describe("editing a house-deck slide from the panel's Slide tab", () => {
  it("edits the headline, moves and removes a slide", async () => {
    const slide = (n: number) => ({ headline: `Headline ${n}`, subheading: "", purpose: `Purpose ${n}`, layout: "standard" });
    routeFetch({
      ...base,
      "GET /api/reports/d1": () => ({ report_id: "d1", output_format: "house_deck", title: "Deck", status: "ready", created_at: "2026-12-15T00:00:00Z", template_id: null }),
      "GET /api/reports/d1/storyline": () => ({ slides: [slide(1), slide(2), slide(3)], approved: false }),
      "GET /api/reports/d1/findings": () => ({ findings: [] }),
    });
    render(<Screen search="?mode=presentation&id=d1" />);
    const items = await screen.findByRole("list", { name: "Slides" });
    fireEvent.click(within(items).getAllByRole("button")[1]);
    const panel = await screen.findByRole("tabpanel", { name: "slide" });
    fireEvent.change(within(panel).getByLabelText("Slide 2 headline"), { target: { value: "New headline" } });
    fireEvent.change(within(panel).getByLabelText("Slide 2 purpose"), { target: { value: "New purpose" } });
    await waitFor(() => expect(within(items).getAllByRole("button")[1].textContent).toContain("New headline"));
    fireEvent.click(within(panel).getByRole("button", { name: /up/ }));
    await waitFor(() => expect(within(items).getAllByRole("button")[0].textContent).toContain("New headline"));
    fireEvent.click(within(await screen.findByRole("tabpanel", { name: "slide" })).getByRole("button", { name: "Remove" }));
    await waitFor(() => expect(within(items).getAllByRole("listitem")).toHaveLength(2));
  });
});

describe("RFP answers: the open project", () => {
  const q = (id: number, status: string, extra = {}) => ({ id, location: `Q${id}`, question: `Question ${id}?`, answer: `Answer ${id}`, answer_location: `B${id}`, status, flags: [], sources: [], segments: [], assignee: null, last_editor: null, base_entry_id: null, document_priority: null, kept_share: null, ...extra });
  const project = { id: 1, investor: "Nordic Fund", due_date: "2027-01-31", filename: "rfp.xlsx", run_status: "done", not_located: 0, question_count: 2, approved_count: 0, questions: [q(1, "drafted"), q(2, "edited", { flags: ["check figure"] })] };

  it("opens a question in the Answer tab, marks the row open, and sends the Library button to the Library tab", async () => {
    routeFetch({ ...base, "GET /api/rfp/projects/1": () => project, "GET /api/me": () => ({ user_id: "u1", role: "approver", display_name: "Ada" }) });
    render(<Screen search="?mode=rfp&project=1" />);
    const table = await screen.findByRole("table", { name: "Questions" });
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows).toHaveLength(2);
    fireEvent.click(rows[1]);
    const answer = await screen.findByRole("tabpanel", { name: "answer" });
    expect(within(answer).getByText("Question 2?")).toBeTruthy();
    expect(within(answer).getByText("Figures checked")).toBeTruthy();
    expect(rows[1].getAttribute("aria-current")).toBe("true");
    fireEvent.change(within(answer).getByRole("textbox", { name: "Answer" }), { target: { value: "Changed" } });
    expect((within(answer).getByRole("button", { name: "Save answer" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("with no RFP open, the Library button shows the Library tab", async () => {
    routeFetch({ ...base, "GET /api/rfp/projects": () => [] });
    render(<Screen search="?mode=rfp" />);
    fireEvent.click(await screen.findByRole("button", { name: "Library" }));
    expect(await screen.findByRole("tabpanel", { name: "library" })).toBeTruthy();
  });
});

describe("the builder pages sit outside the conversation", () => {
  it("renders the report builder and RFP answers as pages, the deck brief below them, the by-hand steps folded", async () => {
    routeFetch({ ...base, "GET /api/rfp/projects": () => [] });
    const { unmount } = render(<Screen search="?mode=presentation" />);
    const composer = await screen.findByRole("form", { name: "Composer" });
    expect(screen.queryByRole("region", { name: "Conversation" })).toBeNull();
    const hand = document.querySelector("details.plan-by-hand") as HTMLDetailsElement;
    expect(hand.open).toBe(false);
    expect(hand.querySelector("summary")?.textContent).toBe("Build the plan by hand");
    expect(composer.compareDocumentPosition(hand) & Node.DOCUMENT_POSITION_PRECEDING).toBeTruthy(); // the composer is last, where every mode has it
    const options = composer.querySelector("details.present-options") as HTMLDetailsElement;
    expect(options.open).toBe(false); // the options are folded: the box keeps its height
    options.open = true;
    options.querySelector("select")!.focus();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(options.open).toBe(false);
    expect(document.activeElement).toBe(options.querySelector("summary"));
    options.open = true;
    fireEvent.pointerDown(options);
    expect(options.open).toBe(true); // a press inside keeps it open
    fireEvent.pointerDown(document.body);
    expect(options.open).toBe(false);
    unmount();
    render(<Screen search="?mode=rfp" />);
    await screen.findByText("No RFPs yet. Upload one in the Library.");
    expect(screen.queryByRole("region", { name: "Conversation" })).toBeNull();
  });

  it("forgets the open report when the address has none", async () => {
    const sections = [{ heading: "Overview", layout_hint: "standard", appendix: false, narrative: [], chart: null, table: null, speaker_notes: "" }];
    routeFetch({ ...base, "GET /api/reports/p1/plan": () => ({ title: "Q3", subtitle: "", sections }) });
    render(<Screen search="?mode=presentation&id=p1" />);
    await screen.findByRole("list", { name: "Sections" });
    fireEvent.click(screen.getByRole("button", { name: "Presentation" })); // `?mode=presentation` again, no report
    await waitFor(() => expect(screen.queryByRole("list", { name: "Sections" })).toBeNull());
  });
});

describe("the conversation after a builder page", () => {
  it("observes the new scroller when the mode goes from RFP answers back to Ask", async () => {
    const seen: Element[] = [];
    vi.stubGlobal("ResizeObserver", class { observe(el: Element) { seen.push(el); } unobserve() {} disconnect() {} });
    routeFetch({ ...base, "GET /api/rfp/projects": () => [] });
    render(<Screen search="?mode=rfp" />);
    await screen.findByText("No RFPs yet. Upload one in the Library.");
    expect(seen.some((el) => el.matches(".agent-scroll"))).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    const scroller = await screen.findByRole("region", { name: "Conversation" });
    expect(seen).toContain(scroller);
  });
});

describe("the Thread tab of a running plan", () => {
  it("shows the plan's steps as a vertical dot stepper in an agent box", async () => {
    const plan = {
      id: "p1", brief: "Compare A and B", script: "a = x()", status: "running", approved_by: "a", approved_at: "2026-12-13T10:00:00Z", error: null, version: 1,
      previous_scripts: [], created_at: "2026-12-13T10:00:00Z", source_ask_id: null, source_ask: null, source_exploration_id: null, source_exploration: null,
      dry_run: [{ seq: 1, kind: "extraction", params: {}, depends_on: null }, { seq: 2, kind: "report_render", params: {}, depends_on: 1 }],
      calls: [{ seq: 1, kind: "extraction", params: {}, status: "done", run_id: "r1", result_ref: null }],
    };
    routeFetch({ ...base, "GET /api/plans": () => [plan], "GET /api/plans/p1": () => plan, "GET /api/agent/boards/plan/p1": () => ({ thread_kind: "plan", thread_id: "p1", blocks: [] }) });
    render(<Screen initial={{ kind: "plan", id: "p1" }} />);
    const thread = await screen.findByRole("tabpanel", { name: "thread" });
    const dots = await waitFor(() => {
      const el = thread.querySelector('.agent-plan-dots[data-box="agent"]');
      if (!el) throw new Error("no dots yet");
      return el;
    });
    expect(dots.textContent).toContain("Step 1 · extraction");
    expect(dots.textContent).toContain("Step 2 · report_render");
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
