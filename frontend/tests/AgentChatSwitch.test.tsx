// Agent ARP: a question stays with the chat it was asked in while the person reads another one; nothing typed or asked gets lost on the way.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { renderWithQuery as render } from "./withQuery";
import { AgentScreen } from "./AgentScreen";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const sse = (event: string, data: unknown) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`;
const turn = (thread: string, id: string, question: string, over = {}) => ({
  turn_id: id, thread_id: thread, route: "read", status: "done", question, standalone_question: question, reason: "", capability: "query_votes", result: { answer_text: `Answer to ${question}` },
  narrative: null, narrative_unverified: [], error: null, exploration_id: null, plan_id: null, desk_chat_id: null, desk_turn_id: null, refine_turn_id: null, skill: null, steps: [], earlier_reads: [], ...over,
});
const row = (id: string, title: string) => ({ thread_id: id, title, workspace: "home", updated_at: "2026-12-22T10:00:00Z", turns: 1, status: "done", exploration_ids: [], plan_ids: [] });
const PLAN = { id: "p1", brief: "Scope 1 for RWE", script: "{}", dry_run: [{ seq: 1, kind: "extraction", params: {}, depends_on: null }], status: "running", approved_by: "ada", approved_at: null, error: null,
  version: 1, previous_scripts: [], calls: [], created_at: "2026-12-23T10:00:00Z", source_ask_id: null, source_ask: null, source_exploration_id: null, source_exploration: null };

type Stream = { body: { question: string; thread_id?: string }; aborted: boolean; push: (s: string) => void; end: () => void; fail: () => void };
let streams: Stream[];
let calls: string[];
let threads: Record<string, unknown[]>;
let slow: Record<string, () => void>; // a thread that loads slowly, by its id: call it to let it load
let planFails: boolean;
let refuse: ((r: Response) => void) | null; // answers the instruction to the document

beforeEach(() => {
  streams = [];
  calls = [];
  planFails = false;
  slow = {};
  refuse = null;
  threads = { a: [turn("a", "a1", "First in A")], b: [turn("b", "b1", "First in B")] };
  vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  window.HTMLElement.prototype.scrollTo = vi.fn();
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const req = input instanceof Request ? input : null;
    const path = new URL(req ? req.url : String(input), "http://x").pathname;
    const method = req?.method ?? init.method ?? "GET";
    calls.push(`${method} ${path}`);
    if (path === "/api/agent/turns/stream") {
      const body = new ReadableStream<Uint8Array>({
        start(c) {
          const text = new TextEncoder();
          const s: Stream = { body: JSON.parse(String(init.body)), aborted: false, push: (x) => c.enqueue(text.encode(x)), end: () => c.close(), fail: () => c.error(new Error("The connection broke")) };
          streams.push(s);
          init.signal?.addEventListener("abort", () => { s.aborted = true; c.error(new DOMException("stopped", "AbortError")); });
        },
      });
      return new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } });
    }
    if (path === "/api/agent/turn-threads") return json([row("a", "Chat A"), row("b", "Chat B")]);
    if (path.startsWith("/api/agent/turn-threads/")) {
      const id = path.split("/").at(-1)!;
      if (id in slow) await new Promise<void>((done) => { slow[id] = done; });
      return json(threads[id]);
    }
    if (path === "/api/agent/turns/bJob/stop") return json(turn("b", "bJob", "Long one in B", { route: "code", status: "failed", error: "stopped" }));
    if (path.startsWith("/api/agent/turns/")) return json(threads.b.at(-1));
    if (path === "/api/plans/p1") return planFails ? json({ detail: "The server is busy" }, 503) : json(PLAN);
    if (path === "/api/refine/rfp/7/turns" && method === "POST") return new Promise<Response>((done) => { refuse = done; });
    if (path === "/api/rfp/projects/7") return json({ id: 7, name: "RFP", questions: [] });
    return json([]);
  }));
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const box = () => within(screen.getByRole("form", { name: "Chat box" }));
const talk = () => within(screen.getByRole("region", { name: "Conversation" }));
const type = (text: string) => fireEvent.change(box().getByRole("textbox"), { target: { value: text } });
const go = async (name: string) => fireEvent.click(await screen.findByRole("link", { name: new RegExp(`${name}$`) }));
async function askIn(chat: "a" | "b", question: string) {
  await talk().findByText(`First in ${chat.toUpperCase()}`);
  const n = streams.length;
  type(question);
  fireEvent.click(box().getByRole("button", { name: "Ask" }));
  await waitFor(() => expect(streams).toHaveLength(n + 1));
}
async function toB() {
  await go("Chat B");
  await talk().findByText("First in B");
}

it("a follow-up is still there after a look at another chat, and its answer appears", async () => {
  render(<AgentScreen initial={{ kind: "chat", id: "a" }} />);
  await askIn("a", "More on A");
  await toB();
  expect(talk().queryByText("More on A")).toBeNull();
  await go("Chat A");
  await talk().findByText("First in A");
  expect(talk().getByText("More on A")).toBeTruthy();
  await act(async () => { streams[0].push(sse("done", turn("a", "a2", "More on A"))); streams[0].end(); });
  expect(await talk().findByText("Answer to More on A")).toBeTruthy();
  expect(talk().getAllByText("More on A")).toHaveLength(1);
});

it("an answer that arrives while another chat is open shows on the way back, also when the stored chat was read just before", async () => {
  render(<AgentScreen initial={{ kind: "chat", id: "a" }} />);
  await askIn("a", "More on A");
  await toB();
  await act(async () => { streams[0].push(sse("done", turn("a", "a2", "More on A"))); streams[0].end(); });
  expect(talk().queryByText("Answer to More on A")).toBeNull();
  await go("Chat A");
  expect(await talk().findByText("Answer to More on A")).toBeTruthy();
});

it("a question that fails while another chat is open says so there, and waits in its own chat", async () => {
  render(<AgentScreen initial={{ kind: "chat", id: "a" }} />);
  await askIn("a", "More on A");
  await toB();
  await act(async () => streams[0].fail());
  expect((await screen.findByRole("alert")).textContent).toContain("“More on A” was not answered:");
  await go("Chat A");
  await talk().findByText("First in A");
  expect(talk().getByText("More on A")).toBeTruthy();
  expect(talk().getByRole("button", { name: "Try again" })).toBeTruthy();
});

it("back to the first chat before the second one has loaded: the first stays open and takes the next question", async () => {
  slow = { b: () => undefined };
  render(<AgentScreen initial={{ kind: "chat", id: "a" }} />);
  await talk().findByText("First in A");
  await go("Chat B");
  await talk().findByText("Loading the chat…");
  await go("Chat A");
  await act(async () => slow.b());
  await askIn("a", "More on A");
  expect(streams[0].body.thread_id).toBe("a");
  expect(talk().queryByText("First in B")).toBeNull();
});

it("New chat before a chat has loaded stays a new chat", async () => {
  slow = { b: () => undefined };
  render(<AgentScreen />);
  await go("Chat B");
  await talk().findByText("Loading the chat…");
  await go("New chat");
  await act(async () => slow.b());
  expect(talk().getByText("What do you want to know?")).toBeTruthy();
  expect(screen.getByTestId("sel").textContent).toBe("none");
});

it("Stop ends only the question of the open chat", async () => {
  threads.b.push(turn("b", "bJob", "Long one in B", { route: "code", status: "running", result: null }));
  render(<AgentScreen initial={{ kind: "chat", id: "a" }} />);
  await askIn("a", "More on A");
  await act(async () => streams[0].push(sse("status", { stage: "executing", turn_id: "aJob", label: "Calculating…" })));
  await toB();
  fireEvent.click(box().getByRole("button", { name: "Stop" }));
  await waitFor(() => expect(calls).toContain("POST /api/agent/turns/bJob/stop"));
  expect(calls).not.toContain("POST /api/agent/turns/aJob/stop");
  expect(streams[0].aborted).toBe(false);
});

it("a first question stays in the list while the person asks in another new chat", async () => {
  render(<AgentScreen />);
  type("One");
  fireEvent.click(box().getByRole("button", { name: "Ask" }));
  await waitFor(() => expect(streams).toHaveLength(1));
  await go("New chat");
  type("Two");
  fireEvent.click(box().getByRole("button", { name: "Ask" }));
  await waitFor(() => expect(streams).toHaveLength(2));
  await act(async () => streams[0].fail());
  await go("One");
  expect(talk().getByRole("button", { name: "Try again" })).toBeTruthy();
  await go("Two");
  expect(talk().getByText("ARP is working.")).toBeTruthy();
});

it("an instruction the document refuses does not overwrite what is typed elsewhere", async () => {
  render(<AgentScreen initial={{ kind: "refine", id: "rfp/7" }} />);
  await waitFor(() => expect(box().getByRole("textbox")).toHaveProperty("disabled", false));
  type("Make it shorter");
  fireEvent.submit(screen.getByRole("form", { name: "Chat box" }));
  await waitFor(() => expect(refuse).not.toBeNull());
  await toB();
  type("My next question");
  await act(async () => refuse!(json({ detail: "The document is being edited by someone else." }, 409)));
  expect(await screen.findByText(/“Make it shorter” was not sent to the document: The document is being edited by someone else\./)).toBeTruthy();
  expect(box().getByRole("textbox")).toHaveProperty("value", "My next question");
});

it("one failed refresh of a running plan keeps the plan on the page", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  render(<AgentScreen initial={{ kind: "plan", id: "p1" }} />);
  await talk().findByText(/Step 1 of 1 is running/);
  planFails = true;
  const seen = calls.filter((c) => c === "GET /api/plans/p1").length;
  await act(() => vi.advanceTimersByTimeAsync(20_000));
  expect(calls.filter((c) => c === "GET /api/plans/p1").length).toBeGreaterThan(seen);
  expect(talk().getByText(/Step 1 of 1 is running/)).toBeTruthy();
  vi.useRealTimers();
});
