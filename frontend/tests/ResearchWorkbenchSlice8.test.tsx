// Spec research-workbench, slice 8: Agent ARP (the Agent page) with its Presentation and RFP answers modes (AC-62, AC-64, AC-65).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { renderWithQuery as render } from "./withQuery";
import { api } from "../src/api/client";
import { setMe } from "../src/lib/auth";
import { AgentScreen as Screen } from "./AgentScreen";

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
  "GET /api/plans": () => [], "GET /api/agent/turn-threads": () => [], "GET /api/agent/ask-threads": () => [], "GET /api/agent/explorations": () => [], "GET /api/agent/inbox": () => [],
  "GET /api/waiting": () => ({ total: 0 }), "GET /api/refine/threads": () => [], "GET /api/agent/presentations": () => [],
  "GET /api/reports": () => ({ reports: [] }), "GET /api/reports/templates": () => ({ templates: [] }),
  "GET /api/rfp/library": () => [], "GET /api/rfp/documents": () => [],
};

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
  setMe(null); // the next test signs in with its own role
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const pressed = () => within(screen.getByRole("group", { name: "Result" })).getAllByRole("button", { pressed: true }).map((b) => b.textContent);

describe("Agent ARP (AC-62)", () => {
  it("has one chat box with three results, one textarea in main, and the Steps and Sources panes", async () => {
    routeFetch(base);
    render(<Screen />);
    const modes = await screen.findByRole("group", { name: "Result" });
    expect(within(modes).getAllByRole("button").map((b) => b.textContent)).toEqual(["Answer", "Research plan", "Presentation"]);
    expect(pressed()).toEqual(["Answer"]);
    expect(document.getElementById("main")!.querySelectorAll("textarea")).toHaveLength(1);
    expect(screen.getAllByRole("tabpanel").map((t) => t.getAttribute("aria-label"))).toEqual(["Steps", "Sources"]);
    const list = screen.getByRole("complementary", { name: "Agent ARP" });
    expect(within(list).getByRole("heading", { level: 2, name: "Agent ARP" })).toBeTruthy();
    expect(within(list).getByRole("link", { name: "Presentations" }).getAttribute("href")).toBe("#/agent?mode=presentation");
    expect(within(list).getByRole("link", { name: "RFP answers" }).getAttribute("href")).toBe("#/agent?mode=rfp");
    expect(within(list).getByRole("link", { name: "Standard reports" }).getAttribute("href")).toBe("#/reports"); // the way to the Standard reports page
  });

  it("selects the result named by ?mode=, and an old Explore link asks", async () => {
    routeFetch(base);
    const { unmount } = render(<Screen search="?mode=research" />);
    await screen.findByRole("group", { name: "Result" });
    expect(pressed()).toEqual(["Research plan"]);
    unmount();
    render(<Screen search="?mode=explore" />);
    await screen.findByRole("group", { name: "Result" });
    expect(pressed()).toEqual(["Answer"]);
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

  it("opens on the first answer to review, below the questions; a picked one replaces it", async () => {
    routeFetch({ ...base, "GET /api/rfp/projects/1": () => project, "GET /api/refine/rfp/1/turns": () => [], "GET /api/me": () => ({ user_id: "u1", role: "approver", display_name: "Ada" }) });
    render(<Screen search="?mode=rfp&project=1" />);
    const table = await screen.findByRole("table", { name: "Questions" });
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows).toHaveLength(2);
    expect(await screen.findByRole("heading", { level: 1, name: "Nordic Fund" })).toBeTruthy();
    expect(await screen.findByRole("heading", { name: "Q1: draft answer" })).toBeTruthy();
    fireEvent.click(within(table).getByRole("button", { name: "Question 2?" }));
    expect(rows[1].getAttribute("aria-current")).toBe("true");
    const answer = screen.getByRole("region", { name: "Question Q2" });
    expect((within(answer).getByRole("button", { name: "Approve" }) as HTMLButtonElement).disabled).toBe(true); // until the flag is ticked
    fireEvent.click(within(answer).getByLabelText("Figures checked"));
    expect((within(answer).getByRole("button", { name: "Approve" }) as HTMLButtonElement).disabled).toBe(false);
    // a changed text is saved first: approving would approve the old one
    fireEvent.change(within(answer).getByRole("textbox", { name: "Answer" }), { target: { value: "Changed" } });
    expect((within(answer).getByRole("button", { name: "Save answer" }) as HTMLButtonElement).disabled).toBe(false);
    expect(within(answer).queryByRole("button", { name: "Approve" })).toBeNull();
    // the text waits while another question is open
    fireEvent.click(within(table).getByRole("button", { name: "Question 1?" }));
    fireEvent.click(within(table).getByRole("button", { name: "Question 2?" }));
    expect(screen.getByDisplayValue("Changed")).toBeTruthy();
  });

  it("the chat box changes the answer on screen, by its id, and shows the numbers of the page", async () => {
    const q41 = { ...project, questions: [q(41, "drafted"), q(42, "drafted")] };
    const turn = { turn_id: 1, user_id: "u1", message: "Q42: make it shorter", reply: "I shortened Q42.", status: "done", done: 1, total: 1, changed: [42], not_changed: [], check_figures: [], error: null };
    const turns: unknown[] = [];
    const sent: unknown[] = [];
    routeFetch({ ...base, "GET /api/rfp/projects/1": () => q41, "GET /api/refine/rfp/1/turns": () => [...turns], "GET /api/me": () => ({ user_id: "u1", role: "approver", display_name: "Ada" }) });
    vi.spyOn(api, "refineWrite").mockImplementation(async (path, body) => { sent.push([path, (body as { message: string }).message]); turns.push(turn); return { status: 202, body: {} } as never; });
    render(<Screen search="?mode=rfp&project=1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Question 42?" }));
    fireEvent.change(await screen.findByLabelText("Instruction"), { target: { value: "make it shorter" } });
    await waitFor(() => expect((screen.getByRole("button", { name: "Change answer" }) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(screen.getByRole("button", { name: "Change answer" }));
    await waitFor(() => expect(sent).toEqual([["/api/refine/rfp/1/turns", "Q42: make it shorter"]]));
    expect(await screen.findByText("I shortened Q2.")).toBeTruthy();
    expect(screen.getByText("Changed: Q2")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Undo this change" })).toBeTruthy();
  });

  const me = (role: string) => ({ "GET /api/me": () => ({ user_id: "u1", role, display_name: "Ada" }) });
  const answerBox = () => screen.getByRole("textbox", { name: "Answer" }) as HTMLTextAreaElement;
  /** Reads the RFP again, as a change by somebody else would show: the stand-in's next answer. */
  const readAgain = async () => { fireEvent.click(within(await screen.findByRole("tabpanel", { name: "Steps" })).getByRole("button", { name: "Assign to me" })); };

  it("after Discard the page follows the stored answer; a text typed over an older one says so", async () => {
    let stored = "Answer 1";
    const now = () => ({ ...project, questions: [q(1, "drafted", { answer: stored })], question_count: 1 });
    routeFetch({ ...base, ...me("approver"), "GET /api/rfp/projects/1": now, "GET /api/refine/rfp/1/turns": () => [] });
    vi.spyOn(api, "assignRfp").mockImplementation(async () => now() as never);
    render(<Screen search="?mode=rfp&project=1" />);
    await screen.findByRole("heading", { name: "Q1: draft answer" });
    fireEvent.change(answerBox(), { target: { value: "Typed" } });
    fireEvent.click(screen.getByRole("button", { name: "Discard" }));
    stored = "New text of a colleague.";
    await readAgain();
    await waitFor(() => expect(answerBox().value).toBe("New text of a colleague."));
    expect(screen.getByRole("button", { name: "Approve" })).toBeTruthy();

    fireEvent.change(answerBox(), { target: { value: "Typed again" } });
    expect(screen.queryByText(/The answer changed while you typed/)).toBeNull();
    stored = "A third text.";
    await readAgain();
    expect(await screen.findByText(/The answer changed while you typed/)).toBeTruthy();
    expect(answerBox().value).toBe("Typed again");
    fireEvent.click(screen.getByRole("button", { name: "Discard" }));
    expect(answerBox().value).toBe("A third text.");
  });

  it("takes no typing while a save runs", async () => {
    routeFetch({ ...base, ...me("analyst"), "GET /api/rfp/projects/1": () => project, "GET /api/refine/rfp/1/turns": () => [] });
    let done = (_: unknown) => {};
    vi.spyOn(api, "editRfpAnswer").mockReturnValue(new Promise((r) => { done = r; }) as never);
    render(<Screen search="?mode=rfp&project=1" />);
    await screen.findByRole("heading", { name: "Q1: draft answer" });
    fireEvent.change(answerBox(), { target: { value: "First" } });
    fireEvent.click(screen.getByRole("button", { name: "Save answer" }));
    await waitFor(() => expect(answerBox().readOnly).toBe(true));
    done({ ...project, questions: [q(1, "edited", { answer: "First" }), project.questions[1]] });
    await waitFor(() => expect(answerBox().readOnly).toBe(false));
    expect(answerBox().value).toBe("First");
  });

  it("names the open flags to an analyst, and what happened to a question of a stopped run", async () => {
    routeFetch({ ...base, ...me("analyst"), "GET /api/refine/rfp/1/turns": () => [],
      "GET /api/rfp/projects/1": () => ({ ...project, run_status: "failed", questions: [q(1, "drafted", { flags: ["check figure", "stale source"] }), q(2, "no source", { answer: "" })] }) });
    render(<Screen search="?mode=rfp&project=1" />);
    expect(await screen.findByText(/To check first: the figures, the stale source\./)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Question 2?" }));
    expect(screen.getByText("ARP stopped before it had an answer to this question.")).toBeTruthy();
    expect(screen.queryByText("No source")).toBeNull();
  });

  it("the list calls an RFP with a blank question done, and its row under Chats opens the RFP page", async () => {
    const row = { id: 2, investor: "Fjordvik", due_date: null, filename: "a.xlsx", run_status: "done", not_located: 0, question_count: 2, approved_count: 1, decided_count: 2 };
    routeFetch({ ...base, "GET /api/rfp/projects": () => [row, { ...row, id: 1, investor: "Nordic", approved_count: 2 }],
      "GET /api/refine/threads": () => [{ kind: "rfp", doc_id: "2", title: "RFP: Fjordvik", status: "done", last_turn_at: "2026-12-20T10:00:00Z" }] });
    render(<Screen search="?mode=rfp" />);
    const table = await screen.findByRole("table", { name: "RFPs" });
    expect(within(table).getAllByRole("row").slice(1).map((r) => r.lastElementChild!.textContent)).toEqual(["Done", "Approved"]);
    expect((await screen.findByRole("link", { name: /RFP: Fjordvik/ })).getAttribute("href")).toBe("#/agent?mode=rfp&project=2");
  });

  it("brings the result of a change into view once, and leaves the page where the person scrolls it after that", async () => {
    const turn = (status: string) => ({ turn_id: 1, user_id: "u1", message: "Q1: make it shorter", reply: "Done.", status, done: 1, total: 1, changed: [1], not_changed: [], check_figures: [], error: null });
    const turns: unknown[] = [];
    let reads = 0;
    routeFetch({ ...base, ...me("approver"), "GET /api/rfp/projects/1": () => { reads += 1; return { ...project }; }, "GET /api/refine/rfp/1/turns": () => [...turns] });
    vi.spyOn(api, "assignRfp").mockImplementation(async () => ({ ...project }) as never);
    vi.spyOn(api, "refineWrite").mockImplementation(async () => { turns.push(turn("done")); return { status: 202, body: {} } as never; });
    vi.spyOn(window.HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) { // the result stands below the view
      return (this.className === "ag-change" ? { top: 900, height: 100 } : { top: 0, bottom: 700, height: 700 }) as DOMRect;
    });
    const into = vi.mocked(window.HTMLElement.prototype.scrollIntoView);
    render(<Screen search="?mode=rfp&project=1" />);
    fireEvent.change(await screen.findByLabelText("Instruction"), { target: { value: "make it shorter" } });
    await waitFor(() => expect((screen.getByRole("button", { name: "Change answer" }) as HTMLButtonElement).disabled).toBe(false));
    const before = reads;
    into.mockClear();
    fireEvent.click(screen.getByRole("button", { name: "Change answer" }));
    await screen.findByText("Done.");
    await waitFor(() => expect(reads).toBeGreaterThan(before));
    await waitFor(() => expect(into).toHaveBeenCalledTimes(2)); // for the result, and after the changed answer was read
    await readAgain();
    await readAgain();
    await waitFor(() => expect((screen.getByRole("button", { name: "Assign to me" }) as HTMLButtonElement).disabled).toBe(false));
    expect(into).toHaveBeenCalledTimes(2);
  });

  it("offers the filled file once every question is decided", async () => {
    routeFetch({ ...base, "GET /api/rfp/projects/1": () => ({ ...project, questions: [q(1, "approved"), q(2, "left blank", { answer: "" })] }), "GET /api/refine/rfp/1/turns": () => [] });
    render(<Screen search="?mode=rfp&project=1" />);
    expect(await screen.findByRole("heading", { name: "All 2 questions are done" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Download Excel" })).toBeTruthy();
  });
});

describe("the document pages", () => {
  it("shows the report builder and RFP answers above the one chat box, the by-hand steps and the slide options folded", async () => {
    routeFetch({ ...base, "GET /api/rfp/projects": () => [] });
    const { unmount } = render(<Screen search="?mode=presentation" />);
    const composer = await screen.findByRole("form", { name: "Chat box" });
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
    await screen.findByText("No RFPs yet.");
    expect(screen.getByRole("form", { name: "Chat box" })).toBeTruthy();
  });

  it("forgets the open report when the address has none", async () => {
    const sections = [{ heading: "Overview", layout_hint: "standard", appendix: false, narrative: [], chart: null, table: null, speaker_notes: "" }];
    routeFetch({ ...base, "GET /api/reports/p1/plan": () => ({ title: "Q3", subtitle: "", sections }) });
    render(<Screen search="?mode=presentation&id=p1" />);
    await screen.findByRole("list", { name: "Sections" });
    fireEvent.click(screen.getByRole("link", { name: "Presentations" })); // `?mode=presentation` again, no report
    await waitFor(() => expect(screen.queryByRole("list", { name: "Sections" })).toBeNull());
  });
});

describe("a question asked on a document page", () => {
  it("opens a new chat with the question in it and leaves the document", async () => {
    routeFetch({ ...base, "GET /api/rfp/projects": () => [] });
    render(<Screen search="?mode=rfp" />);
    await screen.findByText("No RFPs yet.");
    fireEvent.change(screen.getByLabelText("Question"), { target: { value: "Top holdings?" } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    const conversation = screen.getByRole("region", { name: "Conversation" });
    await waitFor(() => expect(within(conversation).getAllByText("Top holdings?").length).toBeGreaterThan(0));
    expect(screen.queryByText("No RFPs yet.")).toBeNull();
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Top holdings?");
  });
});

describe("a running plan", () => {
  it("shows its steps with their state in the conversation and in the Steps pane", async () => {
    const plan = {
      id: "p1", brief: "Compare A and B", script: "a = x()", status: "running", approved_by: "Ada", approved_at: "2026-12-13T10:00:00Z", error: null, version: 1,
      previous_scripts: [], created_at: "2026-12-13T10:00:00Z", source_ask_id: null, source_ask: null, source_exploration_id: null, source_exploration: null,
      dry_run: [{ seq: 1, kind: "extraction", params: {}, depends_on: null }, { seq: 2, kind: "report_render", params: {}, depends_on: 1 }],
      calls: [{ seq: 1, kind: "extraction", params: {}, status: "done", run_id: "r1", result_ref: null }],
    };
    routeFetch({ ...base, "GET /api/plans": () => [plan], "GET /api/plans/p1": () => plan });
    render(<Screen initial={{ kind: "plan", id: "p1" }} />);
    await screen.findByText(/Step 2 of 2 is running/);
    const pane = within(screen.getByRole("tabpanel", { name: "Steps" }));
    expect(pane.getAllByRole("listitem").map((li) => li.textContent)).toEqual(["Approved by Ada", "Extract the values", "Write the report"]);
    expect(pane.getAllByRole("img").map((m) => m.getAttribute("aria-label"))).toEqual(["Done", "Done", "Not started"]);
    expect(screen.getByRole("button", { name: "Stop the plan" })).toBeTruthy();
  });
});

describe("RFP answers mode (AC-64)", () => {
  const question = (id: number, over: Record<string, unknown> = {}) => ({
    id, location: `RFP!A${id}`, question: `Question ${id}?`, answer: `Answer ${id}`, answer_location: `RFP!B${id}`, status: "needs_review", assignee: null,
    base_entry_id: null, document_priority: null, flags: [], kept_share: null, last_editor: null, segments: [], sources: [], ...over,
  });
  const summary = (id: number) => ({ id, investor: `Investor ${id}`, due_date: null, filename: `rfp_${id}.xlsx`, run_status: "done", not_located: 0, question_count: 2, approved_count: 0 });
  const project = (id: number) => ({ ...summary(id), questions: [question(1), question(2)] });

  it("lists every RFP, newest first, with the library beside it", async () => {
    routeFetch({ ...base, "GET /api/rfp/projects": () => [summary(3), summary(7)] });
    render(<Screen search="?mode=rfp" />);
    const table = await screen.findByRole("table", { name: "RFPs" });
    expect(within(table).getAllByRole("link").map((a) => [a.textContent, a.getAttribute("href")])).toEqual([
      ["Investor 7", "#/agent?mode=rfp&project=7"], ["Investor 3", "#/agent?mode=rfp&project=3"]]);
    expect(screen.getByRole("tabpanel", { name: "library" })).toBeTruthy();
  });

  it("opens the RFP named by &project=", async () => {
    routeFetch({ ...base, "GET /api/rfp/projects": () => [summary(3), summary(7)], "GET /api/rfp/projects/3": () => project(3) });
    render(<Screen search="?mode=rfp&project=3" />);
    await waitFor(() => expect(within(document.getElementById("main")!).getByText(/rfp_3\.xlsx/)).toBeTruthy());
  });
});
