// Research Desk (spec 2026-12-22-research-desk-company-table, slice 2): ask, one row per company, source panel, report page.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { useState } from "react";
import { api } from "../src/api/client";
import { PanelSelectionContext, type PanelSelection } from "../src/lib/contextPanel";
import { flowScope } from "../src/lib/deskOrigin";
import { canLeave, setLeaveGuard } from "../src/lib/leaveGuard";
import { ResearchDesk } from "../src/pages/desk/ResearchDesk";
import type { DeskRow } from "../src/types";
import { renderWithQuery } from "./withQuery";

const leave = () => { let ok = true; act(() => { ok = canLeave(); }); return ok; };
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
type Call = { key: string; body: unknown };

/** Routes fetch by "METHOD path"; an unrouted call answers 500. */
function routes(map: Record<string, (body: unknown) => unknown>) {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const req = input instanceof Request ? input : null;
    const url = new URL(req?.url ?? String(input), "http://x");
    const key = `${req?.method ?? init.method ?? "GET"} ${url.pathname}`;
    const raw = req ? await req.clone().text() : typeof init.body === "string" ? init.body : "";
    const body = raw ? JSON.parse(raw) : undefined;
    calls.push({ key, body });
    const out = map[key]?.(body);
    return out === undefined ? json({ detail: `unrouted ${key}` }, 500) : out instanceof Response ? out : json(out);
  }));
  return calls;
}

const T0 = "2026-12-22T10:00:00Z";
const row = (id: string, name: string, over: Partial<DeskRow> = {}): DeskRow => ({
  company_id: id, company_name: name, upload_id: null, status: "answered", error: null, answer: `${name} stops in 2030.`, to_check: false, source: 1, page: 25, sentences: [1], ...over,
});
const scopeOf = (...names: string[]) => names.map((n) => ({ kind: "company", ref: n.toLowerCase(), label: n }));
const SOURCE = { n: 1, kind: "report", company_id: "rwe", company_name: "RWE", doc_type: "annual_report", filename: "rwe.pdf", text: "Before. We exit coal in 2030. After.", used: true };
const SENTENCE = { n: 1, text: "RWE stops in 2030, on all sites.", status: "found", calculation: null, citations: [{ source: 1, quote: "We exit coal in 2030.", grounded: true, page: 25 }] };
const turnOf = (companies: DeskRow[] | undefined, over: Record<string, unknown> = {}) => ({
  id: 5, chat_id: 7, question: "Coal exit?", mode: "quick", status: "done", error: null, created_at: T0, finished_at: T0, stages: [], sources: [SOURCE],
  answer: { sentences: [SENTENCE], calculations: [], check: { found: 1, calculated: 0, to_check: 0 }, companies }, ...over,
});
const chatRoutes = (turn: ReturnType<typeof turnOf>, scope = scopeOf("RWE", "BASF")) => ({
  "GET /api/desk/chats/7": () => ({ id: 7, title: "Coal exit?", created_at: T0, scope, turns: [{ id: turn.id, question: turn.question, mode: "quick", status: turn.status, created_at: T0 }] }),
  [`GET /api/desk/turns/${turn.id}`]: () => turn,
});
const askRoutes = (found: Record<string, unknown>) => ({
  "POST /api/desk/question-scope": () => ({ named: true, companies: [], ambiguous: [], total: 0, ...found }),
  "POST /api/desk/chats": () => json({ id: 7, title: "New chat", created_at: T0 }, 201),
  "PUT /api/desk/chats/7/scope": () => ({ scope: [] }),
  "POST /api/desk/chats/7/turns": () => json({ turn_id: 5 }, 202),
});
const RWE = { company_id: "rwe", name: "RWE" };
const BASF = { company_id: "basf", name: "BASF" };

/** The page with what it publishes to the right panel shown under it. */
function Shell({ view }: { view: string | null }) {
  const [selection, setSelection] = useState<PanelSelection | null>(null);
  return (
    <PanelSelectionContext.Provider value={setSelection}>
      <ResearchDesk view={view} />
      {selection && <aside aria-label="Panel"><h2>{selection.title}</h2>{selection.panes?.map((p) => <div key={p.id}>{p.content}</div>)}</aside>}
    </PanelSelectionContext.Provider>
  );
}
const show = (view: string | null, search = "") => renderWithQuery(<MemoryRouter initialEntries={[`/argus/desk${search}`]}><Shell view={view} /></MemoryRouter>);
const ask = (question: string) => {
  fireEvent.change(screen.getByLabelText("Question"), { target: { value: question } });
  fireEvent.click(screen.getByRole("button", { name: "Ask" }));
};
const sent = (calls: Call[], key: string) => calls.filter((c) => c.key === key).map((c) => c.body);

beforeEach(() => {
  window.location.hash = "";
  vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("asking", () => {
  it("fills the box from a suggestion, then asks the companies the question names (AC-12)", async () => {
    const calls = routes(askRoutes({ companies: [RWE, BASF], total: 2 }));
    show(null);
    expect(screen.getByRole("button", { name: "Ask" })).toHaveProperty("disabled", true);
    fireEvent.click(screen.getByRole("button", { name: /^What share of the 2025/ }));
    expect(calls).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    await waitFor(() => expect(window.location.hash).toBe("#/argus/desk/7"));
    expect(sent(calls, "PUT /api/desk/chats/7/scope")).toEqual([{ items: [{ kind: "company", ref: "rwe" }, { kind: "company", ref: "basf" }] }]);
    expect(sent(calls, "POST /api/desk/chats/7/turns")).toEqual([{ question: expect.stringContaining("taxonomy-aligned"), mode: "quick" }]);
  });

  it("asks which company is meant, once per unclear name, then asks for the ones chosen (AC-14)", async () => {
    const two = (term: string) => ({ term, companies: [{ company_id: `${term}1`, name: `${term} Ltd` }, { company_id: `${term}2`, name: `${term} AG` }] });
    const calls = routes(askRoutes({ companies: [RWE], ambiguous: [two("Siemens"), two("Linde")] }));
    show(null);
    ask("RWE, Siemens and Linde?");
    expect(await screen.findByText("“Siemens” can mean two companies. Which one?")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Siemens AG" }));
    expect(screen.getByText("“Linde” can mean two companies. Which one?")).toBeTruthy();
    expect(sent(calls, "POST /api/desk/chats")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Linde Ltd" }));
    await waitFor(() => expect(sent(calls, "PUT /api/desk/chats/7/scope")).toEqual([{ items: ["rwe", "Siemens2", "Linde1"].map((ref) => ({ kind: "company", ref })) }]));
  });

  it("an example fills the field and sends nothing; the panel lists what the desk reads (AC-24)", async () => {
    const calls = routes({});
    show(null);
    expect(screen.getByRole("heading", { name: "What do you want to know from the reports?" })).toBeTruthy();
    expect(screen.getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Example", "Answer"]);
    fireEvent.click(screen.getByRole("button", { name: /By which year do RWE/ }));
    expect((screen.getByLabelText("Question") as HTMLTextAreaElement).value).toMatch(/^By which year do RWE, E\.ON/);
    expect(document.activeElement).toBe(screen.getByLabelText("Question"));
    fireEvent.click(screen.getByText("Figure per company")); // the whole row works, not only its text
    expect((screen.getByLabelText("Question") as HTMLTextAreaElement).value).toMatch(/^What share of the 2025 capital expenditure/);
    expect(calls.filter((c) => c.key.startsWith("POST"))).toEqual([]);
    const panel = within(screen.getByRole("complementary", { name: "Panel" }));
    expect(panel.getByRole("heading", { name: "Steps and sources" })).toBeTruthy();
    expect(["Reports", "Extracted values", "Attached reports"].map((n) => panel.getByText(n))).toHaveLength(3);
  });

  it("asks before a typed question is lost, not for an example, and not once it is asked", async () => {
    routes(askRoutes({ companies: [RWE] }));
    show(null);
    fireEvent.click(screen.getByRole("button", { name: /By which year do RWE/ }));
    expect(leave()).toBe(true); // the example is the app's text
    fireEvent.change(screen.getByLabelText("Question"), { target: { value: "RWE coal?" } });
    expect(leave()).toBe(false);
    expect(screen.getByText("What you changed here is lost.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Keep editing" }));
    expect((screen.getByLabelText("Question") as HTMLTextAreaElement).value).toBe("RWE coal?");
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    await waitFor(() => expect(window.location.hash).toBe("#/argus/desk/7"));
    expect(leave()).toBe(true);
    setLeaveGuard(null);
  });

  it("Enter asks, Shift+Enter adds a line", async () => {
    routes(askRoutes({ companies: [RWE] }));
    show(null);
    const box = screen.getByLabelText("Question");
    fireEvent.change(box, { target: { value: "RWE coal?" } });
    fireEvent.keyDown(box, { key: "Enter", shiftKey: true });
    expect(window.location.hash).toBe("");
    fireEvent.keyDown(box, { key: "Enter" });
    await waitFor(() => expect(window.location.hash).toBe("#/argus/desk/7"));
  });

  it("New question clears an open choice and the box", async () => {
    routes(askRoutes({ ambiguous: [{ term: "Siemens", companies: [RWE, BASF] }] }));
    show(null);
    ask("Siemens?");
    await screen.findByText(/Which one/);
    fireEvent.click(screen.getByRole("link", { name: "New question" }));
    expect(screen.queryByText(/Which one/)).toBeNull();
    expect(screen.getByLabelText("Question")).toHaveProperty("value", "");
  });

  it("says why a question cannot run and keeps it in the box (AC-15)", async () => {
    routes({ ...askRoutes({ companies: [RWE] }), "POST /api/desk/chats/7/turns": () => json({ detail: "You already have 3 questions running. Wait for one to finish." }, 429) });
    show(null);
    ask("RWE coal?");
    expect(await screen.findByText("Three of your questions are still running. Ask again when one is done.")).toBeTruthy();
    expect(screen.getByLabelText("Question")).toHaveProperty("value", "RWE coal?");
  });

  it("asks an attached report alone when the question names no company", async () => {
    const upload = { id: 3, filename: "note.pdf", status: "ready", error: null, detected_company_name: "BASF" };
    const calls = routes({
      ...askRoutes({ named: false, companies: [RWE], total: 33 }),
      "POST /api/desk/chats/7/uploads": () => json(upload, 201), "GET /api/desk/chats/7/uploads": () => [upload],
    });
    show(null);
    fireEvent.change(document.querySelector("input[type=file]")!, { target: { files: [new File(["x"], "note.pdf")] } });
    expect(await screen.findByText("BASF, note.pdf attached")).toBeTruthy();
    ask("Coal exit?");
    await waitFor(() => expect(sent(calls, "PUT /api/desk/chats/7/scope")).toEqual([{ items: [{ kind: "upload", ref: "3" }] }]));
    expect(sent(calls, "POST /api/desk/chats")).toHaveLength(1);
  });

  it("drops the attached report when another view is opened", async () => {
    const upload = { id: 3, filename: "note.pdf", status: "ready", error: null, detected_company_name: "BASF" };
    routes({ ...askRoutes({}), "POST /api/desk/chats/7/uploads": () => json(upload, 201), "GET /api/desk/chats/7/uploads": () => [upload], "GET /api/desk/chats": () => [] });
    const { rerender } = show(null);
    fireEvent.change(document.querySelector("input[type=file]")!, { target: { files: [new File(["x"], "note.pdf")] } });
    expect(await screen.findByText("BASF, note.pdf attached")).toBeTruthy();
    rerender(<MemoryRouter><Shell view="recent" /></MemoryRouter>);
    await waitFor(() => expect(screen.queryByText("BASF, note.pdf attached")).toBeNull());
  });

  it("does not ask while an attached report cannot be read, until it is removed", async () => {
    const upload = { id: 3, filename: "scan.pdf", status: "failed", error: "no text in the file", detected_company_name: null };
    routes({ ...askRoutes({}), "POST /api/desk/chats/7/uploads": () => json(upload, 201), "GET /api/desk/chats/7/uploads": () => [upload] });
    show(null);
    fireEvent.change(document.querySelector("input[type=file]")!, { target: { files: [new File(["x"], "scan.pdf")] } });
    expect(await screen.findByText("scan.pdf could not be used: no text in the file. Attach another file.")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Question"), { target: { value: "Coal?" } });
    expect(screen.getByRole("button", { name: "Ask" })).toHaveProperty("disabled", true);
    fireEvent.click(screen.getByRole("button", { name: "Remove" }));
    expect(screen.getByRole("button", { name: "Ask" })).toHaveProperty("disabled", false);
  });
});

describe("the answer table", () => {
  it("has a row per company with its page, or says what is missing (AC-12)", async () => {
    routes(chatRoutes(turnOf([
      row("rwe", "RWE"), row("basf", "BASF", { status: "not_found", answer: null, page: null, sentences: [] }),
      row("sie", "Siemens", { status: "no_report", answer: null }), row("eng", "ENGIE", { to_check: true }),
      row("eon", "E.ON", { page: null, source: 2 }), row("eni", "Eni", { page: null }),
    ], { sources: [SOURCE, { ...SOURCE, n: 2, kind: "review_value" }] })));
    show("7");
    const cells = async (name: string) => within((await screen.findByText(name)).closest("tr")!).getAllByRole("cell").map((c) => c.textContent);
    expect(await cells("RWE")).toEqual(["RWE", "RWE stops in 2030.", "p. 25"]);
    expect((await cells("BASF")).slice(1)).toEqual(["Not found in its reports", ""]);
    expect((await cells("Siemens"))[1]).toContain("No report in ARP");
    expect((await cells("ENGIE"))[2]).toBe("Check");
    expect((await cells("E.ON"))[2]).toBe("Saved data");
    expect((await cells("Eni"))[2]).toBe("Report"); // a Word file has no pages
    expect(screen.getByRole("status").textContent).toContain("4 of 6 with an answer");
    expect(screen.getByLabelText("Question")).toHaveProperty("value", "Coal exit?");
  });

  it("shows every company from the start and fills its row from the event stream", async () => {
    const running = turnOf(undefined, { status: "running", answer: null });
    let turn: unknown = running;
    routes({ ...chatRoutes(running), "GET /api/desk/turns/5": () => turn });
    let end = (_: string) => {};
    vi.spyOn(api, "deskTurnEvents").mockImplementation(async (_id, onStage) => {
      await new Promise((r) => setTimeout(r, 20));
      onStage({ name: "write", status: "running", ms: null, detail: { companies: [row("rwe", "RWE", { sentences: undefined }), row("basf", "BASF", { status: "reading", answer: null })] } } as never);
      return new Promise((r) => { end = r; });
    });
    show("7");
    expect(await screen.findAllByText("Reading its reports")).toHaveLength(2);
    expect(await screen.findByText("RWE stops in 2030.")).toBeTruthy();
    expect(screen.getByRole("status").textContent).toContain("1 of 2 answered");
    expect(screen.getByRole("button", { name: "Export" })).toHaveProperty("disabled", true);
    turn = turnOf([row("rwe", "RWE"), row("basf", "BASF", { answer: "BASF has no date." })]);
    end("done");
    expect(await screen.findByText("BASF has no date.")).toBeTruthy();
    expect(screen.getByRole("status").textContent).toContain("2 of 2 with an answer");
  });

  it("follows the stream again when it closed while the question still runs", async () => {
    const running = turnOf(undefined, { status: "running", answer: null });
    routes(chatRoutes(running));
    const events = vi.spyOn(api, "deskTurnEvents").mockResolvedValue(null);
    show("7");
    await waitFor(() => expect(events.mock.calls.length).toBeGreaterThan(1), { timeout: 4000 });
  });

  it("opens the full answer and its passage in the panel, then the report, and comes back (AC-13)", async () => {
    routes({ ...chatRoutes(turnOf([row("rwe", "RWE")])) });
    show("7");
    fireEvent.click(await screen.findByRole("button", { name: "RWE" }));
    const panel = within(screen.getByLabelText("Panel"));
    expect(panel.getByText("RWE stops in 2030, on all sites.")).toBeTruthy();
    expect(panel.getByText("rwe.pdf, page 25")).toBeTruthy();
    expect(panel.getByText("We exit coal in 2030.").tagName).toBe("MARK");
    fireEvent.click(panel.getByRole("button", { name: "Open the report" }));
    expect(screen.getByRole("status").textContent).toContain("RWE, rwe.pdf");
    expect(screen.getByLabelText("Page viewer").textContent).toContain("p. 25");
    fireEvent.click(screen.getByRole("button", { name: "Back to the answer" }));
    expect(screen.getByRole("table", { name: "Answers" })).toBeTruthy();
  });

  it("offers page 1 of a searched report where nothing was found", async () => {
    routes(chatRoutes(turnOf([row("rwe", "RWE", { status: "not_found", answer: null, source: null, page: null, sentences: [] })])));
    show("7");
    fireEvent.click(await screen.findByRole("button", { name: "RWE" }));
    fireEvent.click(screen.getByRole("button", { name: "Open the report" }));
    expect(screen.getByLabelText("Page viewer").textContent).toContain("p. 1");
  });

  it("asks the same companies again from a failed row", async () => {
    const calls = routes({ ...chatRoutes(turnOf([row("rwe", "RWE", { status: "failed", answer: null, error: "boom" })])), "POST /api/desk/chats/7/turns": () => json({ turn_id: 5 }, 202) });
    show("7");
    fireEvent.click(await screen.findByRole("button", { name: "Try again" }));
    await waitFor(() => expect(sent(calls, "GET /api/desk/chats/7")).toHaveLength(2));
    expect(sent(calls, "POST /api/desk/chats/7/turns")).toEqual([{ question: "Coal exit?", mode: "quick" }]);
  });

  it("names the spending limit of the language model and keeps the question (AC-15)", async () => {
    routes(chatRoutes(turnOf(undefined, { status: "failed", answer: null, error: "429 RESOURCE_EXHAUSTED: monthly spending cap" })));
    show("7");
    expect(await screen.findByText("The language model has reached its spending limit. Your question is kept, ask again later.")).toBeTruthy();
    expect(screen.getByLabelText("Question")).toHaveProperty("value", "Coal exit?");
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  });

  it("offers only another try when the spending limit left no answer at all", async () => {
    routes(chatRoutes(turnOf([row("rwe", "RWE", { status: "failed", answer: null, error: "429 RESOURCE_EXHAUSTED" })])));
    show("7");
    expect(await screen.findByText(/reached its spending limit/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Export" })).toBeNull();
  });

  it("offers another try when the question broke off after the first answers", async () => {
    const stages = [{ name: "write", status: "failed", ms: 1, detail: { companies: [row("rwe", "RWE")] } }];
    routes(chatRoutes(turnOf(undefined, { status: "failed", answer: null, error: "interrupted", stages })));
    show("7");
    expect(await screen.findByRole("button", { name: "Try again" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Export" })).toBeNull();
  });

  it.each([
    ["The model call failed: Cannot connect to host 127.0.0.1:8799 ssl:<ssl.SSLContext object at 0x7f5e>", "The language model could not be reached."],
    ["The model call failed: 1 validation error for DeskAnswer", "The language model gave no usable answer."],
  ])("says in plain words that the language model failed", async (error, text) => {
    routes(chatRoutes(turnOf(undefined, { status: "failed", answer: null, error })));
    show("7");
    expect(await screen.findByText(text)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  });

  it("shows an answer from before there was one per company as one row", async () => {
    routes(chatRoutes(turnOf(undefined)));
    show("7");
    expect(await screen.findByRole("button", { name: "2 companies" })).toBeTruthy();
    expect(screen.getByText("RWE stops in 2030, on all sites.")).toBeTruthy();
  });

  it("says when the question does not exist", async () => {
    routes({ "GET /api/desk/chats/9": () => json({ detail: "Chat not found" }, 404) });
    show("9");
    expect(await screen.findByText("This question was not found.")).toBeTruthy();
  });
});

describe("what can be done with an answer", () => {
  it("copies the table as cells and exports it", async () => {
    const calls = routes({ ...chatRoutes(turnOf([row("rwe", "RWE"), row("eng", "ENGIE", { to_check: true })])), "POST /api/agent/turns/export/xlsx": () => new Response("x") });
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => undefined }));
    show("7");
    fireEvent.click(await screen.findByRole("button", { name: "Export" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Copy table" }));
    expect(await screen.findByText("Table copied")).toBeTruthy();
    expect(writeText).toHaveBeenCalledWith("Company\tAnswer\tSource\tPage\tCheck\nRWE\tRWE stops in 2030.\trwe.pdf\t25\t\nENGIE\tENGIE stops in 2030.\trwe.pdf\t25\tCheck against the report");
    fireEvent.click(screen.getByRole("button", { name: "Export" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Excel" }));
    expect(await screen.findByText("Excel file saved")).toBeTruthy();
    expect(sent(calls, "POST /api/agent/turns/export/xlsx")).toEqual([{ question: "Coal exit?", route: "read", result: [{ company: "RWE", answer: "RWE stops in 2030.", source: "rwe.pdf", page: 25, check: "" }, { company: "ENGIE", answer: "ENGIE stops in 2030.", source: "rwe.pdf", page: 25, check: "Check against the report" }] }]);
  });

  it("closes a menu on Escape and on a click elsewhere", async () => {
    routes(chatRoutes(turnOf([row("rwe", "RWE")])));
    show("7");
    const button = await screen.findByRole("button", { name: "Export" });
    fireEvent.click(button);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("menuitem", { name: "Excel" })).toBeNull();
    fireEvent.click(button);
    fireEvent.mouseDown(document.body);
    expect(screen.queryByRole("menuitem", { name: "Excel" })).toBeNull();
  });

  it("drafts a field from the question and opens the study, or says why not", async () => {
    let fields: unknown[] = [];
    vi.spyOn(api, "draftSchema").mockImplementation(async () => ({ fields }) as never);
    const handOver = vi.spyOn(api, "flowFromDesk").mockResolvedValue({ flow_id: "F1" } as never);
    routes(chatRoutes(turnOf([row("rwe", "RWE")])));
    show("7");
    const create = async () => {
      fireEvent.click(await screen.findByRole("button", { name: "Turn into an extraction" }));
      fireEvent.click(screen.getByRole("button", { name: "Create the study" }));
    };
    await create();
    expect(await screen.findByText("The study could not be created: no field could be drafted from this question.")).toBeTruthy();
    expect(handOver).not.toHaveBeenCalled();
    fields = [{ field_id: "coal", name: "Coal exit", description: "Year", data_type: "number" }];
    await create();
    await waitFor(() => expect(window.location.hash).toBe("#/argus/F1/3"));
    expect(handOver).toHaveBeenCalledWith(7, [{ field_id: "coal", name: "Coal exit", description: "Year", type: "number", unit: null }]);
  });
});

describe("recent questions", () => {
  const chat = (id: number, question: string | null, companies: string[]) => ({ id, title: "t", updated_at: T0, turns: 1, question, companies });

  it("lists the questions with their companies and leaves out a chat without one", async () => {
    routes({ "GET /api/desk/chats": () => [chat(1, "Coal exit?", ["RWE", "BASF"]), chat(2, "Capex?", ["A", "B", "C", "D"]), chat(3, null, [])] });
    show("recent");
    expect((await screen.findByRole("link", { name: "Coal exit?" })).getAttribute("href")).toBe("#/argus/desk/1");
    expect(screen.getByText("RWE, BASF")).toBeTruthy();
    expect(screen.getByText("4 companies")).toBeTruthy();
    expect(screen.getAllByRole("row")).toHaveLength(3);
  });

  it("says so when there is none", async () => {
    routes({ "GET /api/desk/chats": () => [] });
    show("recent");
    expect(await screen.findByText("No questions yet. Your answers are kept here once you have asked something.")).toBeTruthy();
  });
});

describe("the scope an extraction or a run hands over", () => {
  const company = (id: string, name: string) => ({ company_id: id, name });
  const file = (id: string, over: Record<string, unknown> = {}) => ({ company_id: id, state: "kept", duplicate_of: null, ...over });
  const flowOf = (companies: unknown[], files: unknown[]) => ({ flow_id: "F", companies, files }) as never;

  it("keeps the companies with a kept file and counts their documents (AC-31)", () => {
    const { scope, banner } = flowScope(flowOf([company("ACME", "Acme"), company("BETA", "Beta")], [file("ACME"), file("ACME", { duplicate_of: "x" }), file("BETA", { state: "dropped" })]));
    expect(scope.map((s) => s.label)).toEqual(["Acme"]);
    expect(banner).toBe("From an extraction: 1 company with 1 document.");
  });

  it("falls back to every company when none has a kept file (AC-31b)", () => {
    const { scope, banner } = flowScope(flowOf([company("ACME", "Acme"), company("BETA", "Beta")], []));
    expect(scope.map((s) => s.ref)).toEqual(["ACME", "BETA"]);
    expect(banner).toBe("From an extraction: 2 companies with 0 documents.");
  });

  it("stops at the desk's 50 companies", () => {
    const many = Array.from({ length: 60 }, (_, i) => company(`C${i}`, `Company ${i}`));
    expect(flowScope(flowOf(many, [])).scope).toHaveLength(50);
  });

  it("reads the extraction's companies when the question names none, and says so before (AC-31, AC-32)", async () => {
    const calls = routes({ ...askRoutes({ named: false, companies: [RWE], total: 33 }), "GET /api/argus/flows/F": () => flowOf([company("ACME", "Acme")], []) });
    show(null, "?flow=F");
    expect(await screen.findByText("From an extraction: 1 company with 0 documents.")).toBeTruthy();
    ask("Coal exit?");
    await waitFor(() => expect(sent(calls, "PUT /api/desk/chats/7/scope")).toEqual([{ items: [{ kind: "company", ref: "ACME" }] }]));
  });

  it("waits with a question until the extraction is there", async () => {
    let answer!: (flow: never) => void;
    vi.spyOn(api, "getArgusFlow").mockReturnValue(new Promise((done) => { answer = done; }));
    show(null, "?flow=F");
    fireEvent.change(screen.getByLabelText("Question"), { target: { value: "Coal exit?" } });
    expect(screen.getByRole("button", { name: "Ask" })).toHaveProperty("disabled", true);
    answer(flowOf([company("ACME", "Acme")], []) as never);
    await waitFor(() => expect(screen.getByRole("button", { name: "Ask" })).toHaveProperty("disabled", false));
  });

  it("says so when the extraction does not exist (AC-33)", async () => {
    routes({ "GET /api/argus/flows/NO": () => json({ detail: "Flow not found" }, 404) });
    show(null, "?flow=NO");
    expect(await screen.findByText("That extraction was not found.")).toBeTruthy();
  });

  it("takes a run as the scope (AC-34)", async () => {
    const calls = routes(askRoutes({ named: false }));
    show(null, "?run=0123456789");
    expect(screen.getByText("From run 01234567: its companies.")).toBeTruthy();
    ask("Coal exit?");
    await waitFor(() => expect(sent(calls, "PUT /api/desk/chats/7/scope")).toEqual([{ items: [{ kind: "run", ref: "0123456789" }] }]));
  });
});
