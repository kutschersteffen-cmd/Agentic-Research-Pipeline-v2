// Agent ARP: the review of a calculation, what it returned, drafting a plan, and one chat at a time.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { renderWithQuery as render } from "./withQuery";
import { AgentScreen } from "./AgentScreen";
import type { Exploration } from "../src/types";

const calculation = (over: Partial<Exploration> = {}) => ({
  id: "e1", question: "Which holdings lack a plan?", status: "done", label: "exploratory", accepted_at: null, accepted_by: null, code: "x = 1", result: [{ company: "RWE", plan: false }],
  error: null, tool_calls: [], narrative: null, narrative_unverified: [], created_at: "2026-12-22T10:00:00Z", source_ask: null, ...over,
}) as unknown as Exploration;
const turn = (thread: string, question: string) => ({
  turn_id: `${thread}-1`, thread_id: thread, route: "read", status: "done", question, standalone_question: question, reason: "", capability: "query_votes", result: {}, narrative: `Answer to ${question}`,
  narrative_unverified: [], error: null, exploration_id: null, plan_id: null, desk_chat_id: null, desk_turn_id: null, refine_turn_id: null, skill: null, steps: [], earlier_reads: [],
});
const row = (id: string, title: string) => ({ thread_id: id, title, workspace: "home", updated_at: "2026-12-22T10:00:00Z", turns: 1, status: "done", exploration_ids: [], plan_ids: [] });

let stored: Exploration;
let calls: string[];
/** Answers by `METHOD path`; a function may wait. */
let replies: Record<string, () => unknown>;

beforeEach(() => {
  stored = calculation();
  calls = [];
  replies = {
    "GET /api/agent/explorations/e1": () => stored,
    "POST /api/agent/explorations/e1/accept": () => (stored = calculation({ accepted_at: "2026-12-22T11:00:00Z", accepted_by: "ada", label: "accepted" } as Partial<Exploration>)),
    "POST /api/agent/explorations/e1/discard": () => (stored = calculation({ status: "stopped", error: "Discarded by ada" } as Partial<Exploration>)),
    "GET /api/agent/turn-threads": () => [row("a", "Question A"), row("b", "Question B")],
    "GET /api/agent/turn-threads/a": () => [turn("a", "Question A")],
    "GET /api/agent/turn-threads/b": () => [turn("b", "Question B")],
  };
  vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  window.HTMLElement.prototype.scrollTo = vi.fn();
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const req = input instanceof Request ? input : null;
    const key = `${req?.method ?? init.method ?? "GET"} ${new URL(req ? req.url : String(input), "http://x").pathname}`;
    calls.push(key);
    const body = await (replies[key]?.() ?? []);
    return body instanceof Response ? body : new Response(JSON.stringify(body), { headers: { "Content-Type": "application/json" } });
  }));
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const open = (over: Partial<Parameters<typeof AgentScreen>[0]> = {}) => render(<AgentScreen initial={{ kind: "exploration", id: "e1" }} {...over} />);
const talk = () => within(screen.getByRole("region", { name: "Conversation" }));
/** An answer the test gives when it wants to. */
function later() {
  let give!: (v: unknown) => void;
  const answer = new Promise((r) => { give = r; });
  return { answer: () => answer, give };
}

describe("the review of a calculation", () => {
  it("says nobody reviewed it, and Accept ends that, keeps the focus, and only then offers a research plan", async () => {
    open();
    expect(await screen.findByText(/Nobody has reviewed the result/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Turn into a research plan" })).toBeNull();
    const accept = screen.getByRole("button", { name: "Accept" });
    accept.focus();
    fireEvent.click(accept);
    expect(await talk().findByText("Accepted by ada.")).toBeTruthy();
    expect(calls).toContain("POST /api/agent/explorations/e1/accept");
    await waitFor(() => expect(document.activeElement?.textContent).toBe("Accepted by ada."));
    expect(screen.queryByText(/Nobody has reviewed the result/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Accept" })).toBeNull();
    expect(screen.getByRole("button", { name: "Turn into a research plan" })).toBeTruthy();
  });

  it("Discard throws the result away and says so", async () => {
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Discard" }));
    expect(await screen.findByText(/You discarded this result/)).toBeTruthy();
    expect(calls).toContain("POST /api/agent/explorations/e1/discard");
    expect(screen.queryByRole("button", { name: "Accept" })).toBeNull();
  });

  it("a viewer sees that nobody reviewed it, without Accept, Discard or a next step", async () => {
    open({ canAsk: false });
    expect(await screen.findByText(/Nobody has reviewed the result/)).toBeTruthy();
    for (const name of ["Accept", "Discard", "Turn into a research plan"]) expect(screen.queryByRole("button", { name })).toBeNull();
  });

  it("a calculation that hit a limit gives the limit, not a discard, and nothing to accept", async () => {
    stored = calculation({ status: "stopped", error: "turn limit reached (3)", result: null } as Partial<Exploration>);
    open();
    expect((await screen.findByRole("alert")).textContent).toBe("turn limit reached (3). Your question is saved.");
    expect(screen.queryByText(/discarded/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Accept" })).toBeNull();
  });
});

describe("what a calculation returned stands above its review", () => {
  it.each([
    ["a number", 1234.5, "1,235"], ["a text", "RWE leads", "RWE leads"], ["no value", null, "The calculation returned no value."],
    ["a plain list", ["RWE", "BASF"], '"BASF"'], ["a nested object", { by_year: { 2025: { rwe: 7 } } }, '"rwe": 7'], ["facts", { companies: 12 }, "companies12"],
  ])("%s", async (_, result, shown) => {
    stored = calculation({ result } as Partial<Exploration>);
    open();
    await screen.findByText(/Nobody has reviewed the result/);
    expect(screen.getByRole("region", { name: "Conversation" }).textContent).toContain(shown);
  });
});

describe("a plan being drafted", () => {
  const draft = async () => {
    fireEvent.click(await screen.findByRole("button", { name: "Research plan" }));
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "Compare RWE and BASF" } });
    fireEvent.click(screen.getByRole("button", { name: "Draft plan" }));
    await talk().findByText("ARP is drafting the plan.");
  };

  it("shows only where it was started, and its failure leaves the text of another chat alone", async () => {
    const plan = later();
    replies["POST /api/plans"] = plan.answer;
    render(<AgentScreen />);
    await draft();
    fireEvent.click(screen.getByRole("link", { name: /Question A/ }));
    await talk().findByText("Answer to Question A");
    expect(screen.queryByText(/ARP is drafting/)).toBeNull();
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "And BASF?" } });
    expect((screen.getByRole("button", { name: "Ask" }) as HTMLButtonElement).disabled).toBe(false);
    await act(async () => plan.give(new Response(JSON.stringify({ detail: "No model" }), { status: 502, headers: { "Content-Type": "application/json" } })));
    expect((await screen.findByRole("alert")).textContent).toMatch(/^The plan “Compare RWE and BASF” was not drafted: .*No model/);
    expect((screen.getByRole("textbox") as HTMLTextAreaElement).value).toBe("And BASF?");
  });
});

describe("one chat at a time", () => {
  it("a question in flight shows only in its own chat, and its late answer does not land in another", async () => {
    const answer = later();
    replies["POST /api/agent/turns/stream"] = answer.answer;
    render(<AgentScreen initial={{ kind: "chat", id: "a" }} />);
    await talk().findByText("Answer to Question A");
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "and the top 3?" } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    await talk().findByText("and the top 3?");
    fireEvent.click(screen.getByRole("link", { name: /Question B/ }));
    await talk().findByText("Answer to Question B");
    expect(talk().queryByText("and the top 3?")).toBeNull();
    await act(async () => answer.give(new Response(`event: done\ndata: ${JSON.stringify(turn("a", "and the top 3?"))}\n\n`, { headers: { "Content-Type": "text/event-stream" } })));
    expect(talk().queryByText("Answer to and the top 3?")).toBeNull();
    expect(talk().getByText("Answer to Question B")).toBeTruthy();
    expect(screen.getByTestId("sel").textContent).toBe("chat:b");
  });

  it("a chat that loads late does not replace the one opened after it", async () => {
    const slow = later();
    replies["GET /api/agent/turn-threads/a"] = slow.answer;
    render(<AgentScreen />);
    fireEvent.click(await screen.findByRole("link", { name: /Question A/ }));
    fireEvent.click(screen.getByRole("link", { name: /Question B/ }));
    await talk().findByText("Answer to Question B");
    await act(async () => slow.give([turn("a", "Question A")]));
    expect(talk().queryByText("Answer to Question A")).toBeNull();
    expect(talk().getByText("Answer to Question B")).toBeTruthy();
  });
});
