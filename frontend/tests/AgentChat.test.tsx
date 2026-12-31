// Agent ARP, the shared chat (approved layout of 2026-12-22): asking, the figure, steps and sources, stop, retry, and a stored chat.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { renderWithQuery as render } from "./withQuery";
import { AgentScreen } from "./AgentScreen";
import { pickIn } from "./pick";
import type { AgentTurn } from "../src/types";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const Q = "What are the ten largest holdings in our DAX portfolio?";
const turn = (over: Partial<AgentTurn> = {}) => ({
  turn_id: "u1", thread_id: "t1", route: "read", status: "done", question: Q, standalone_question: Q, reason: "A ranking of holdings.", capability: "aggregate_holdings",
  result: {
    metric_name: "Portfolio weight", unit: "%", portfolio_names: ["DAX (public ETF holdings, 2026-11-02)"], provenance: { as_of: "2026-11-02" },
    groups: [{ key: "a", label: "SAP", value: 11.765 }, { key: "b", label: "Siemens", value: 11.258 }],
  },
  narrative: "SAP leads with 11.77 %.", narrative_unverified: [], error: null, exploration_id: null, plan_id: null, desk_chat_id: null, desk_turn_id: null, refine_turn_id: null, skill: null,
  steps: [{ kind: "read", capability: "aggregate_holdings", seconds: 2.1 }], earlier_reads: [], ...over,
}) as unknown as AgentTurn;
const sse = (event: string, data: unknown) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`;

let stored: AgentTurn[];
let calls: string[];
let engagements: unknown[];
let handOver: () => Promise<Response>;
/** How the engagements are answered once set. */
let readAgain: (() => Promise<Response>) | null;
let sent: AgentTurn;
/** The stream of the next question: its events so far, closed by the test. */
let stream: { push: (chunk: string) => void; end: () => void };

beforeEach(() => {
  stored = [];
  calls = [];
  engagements = [];
  readAgain = null;
  handOver = async () => json({ detail: "Ben Cho cannot lead this." }, 409);
  vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  window.HTMLElement.prototype.scrollTo = vi.fn();
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const req = input instanceof Request ? input : null;
    const key = `${req?.method ?? init.method ?? "GET"} ${new URL(req ? req.url : String(input), "http://x").pathname}`;
    calls.push(key);
    if (key === "POST /api/agent/turns/stream") {
      const body = new ReadableStream<Uint8Array>({
        start(c) {
          const text = new TextEncoder();
          stream = { push: (s) => c.enqueue(text.encode(s)), end: () => c.close() };
          init.signal?.addEventListener("abort", () => c.error(new DOMException("stopped", "AbortError")));
        },
      });
      return new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } });
    }
    if (key === "POST /api/agent/turns/u1/propose") return json(sent);
    if (key === "GET /api/engagement/desk/engagements") return readAgain ? readAgain() : json({ engagements });
    if (key === "POST /api/engagement/desk/engagements/e1/hand-over") return handOver();
    if (key === "GET /api/companies") return json([{ id: "c1", name: "Allianz SE" }, { id: "c2", name: "Alstom SA" }]);
    if (key === "GET /api/agent/turn-threads/t1") return json(stored);
    if (key === "GET /api/agent/turn-threads") return json(stored.length ? [{ thread_id: "t1", title: Q, workspace: "home", updated_at: "2026-12-22T10:00:00Z", turns: stored.length, status: "done", exploration_ids: [], plan_ids: [] }] : []);
    return json([]);
  }));
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const box = () => screen.getByRole("form", { name: "Chat box" });
const pane = (name: string) => within(screen.getByRole("tabpanel", { name }));
async function ask() {
  fireEvent.click(await screen.findByRole("button", { name: /ten largest holdings/ }));
  fireEvent.click(within(box()).getByRole("button", { name: "Ask" }));
  await waitFor(() => expect(calls).toContain("POST /api/agent/turns/stream"));
}

describe("the audit trail of an answer", () => {
  it("opens in the place of the chat, and going back puts the focus where it was", async () => {
    stored = [turn()];
    render(<AgentScreen initial={{ kind: "chat", id: "t1" }} />);
    fireEvent.click(await screen.findByRole("button", { name: "Audit trail" }));
    fireEvent.click(await screen.findByRole("button", { name: "Back to the answer" }));
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Audit trail" }));
  });
});

describe("asking on Agent ARP", () => {
  it("shows the question at once, ARP's work while it reads, then the chart with its steps and sources, and gives the chat its address", async () => {
    render(<AgentScreen />);
    await ask();
    const talk = within(screen.getByRole("region", { name: "Conversation" }));
    expect(talk.getByText(Q)).toBeTruthy();
    await act(async () => stream.push(sse("status", { stage: "executing", route: "read", label: "Reading the holdings…" })));
    expect(await pane("Steps").findByText("Reading the holdings…")).toBeTruthy();
    stored = [turn()];
    await act(async () => { stream.push(sse("done", turn())); stream.end(); });

    expect(await talk.findByText("Portfolio weight, DAX, %")).toBeTruthy();
    expect(talk.getByText("11.77 %")).toBeTruthy(); // the bar's own value, two decimals
    expect(screen.getByTestId("sel").textContent).toBe("chat:t1");
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(Q);
    expect(pane("Steps").getAllByRole("listitem").map((li) => li.textContent)).toEqual(["Read the holdings2 sDAX, 2 November 2026", "Checked the figures against the data"]);
    expect(pane("Sources").getByRole("button", { name: /DAX.*Holdings of 2 November 2026/ })).toBeTruthy();
  });

  it("switches the chart to a table of the same rows", async () => {
    stored = [turn()];
    render(<AgentScreen initial={{ kind: "chat", id: "t1" }} />);
    fireEvent.click(await screen.findByRole("button", { name: "Table" }));
    expect(screen.getAllByRole("row").map((r) => r.textContent)).toEqual(["NamePortfolio weight", "SAP11.77 %", "Siemens11.26 %"]);
  });

  it("shows the formula of a key figure once, and leaves the reason for no value to the text", async () => {
    const formula = "Net margin = Net income / Revenue";
    const compared = (narrative: string | null, rows: object[], over = {}) => turn({
      capability: "query_companies", narrative, steps: [{ kind: "read", capability: "query_companies", seconds: 1 }] as AgentTurn["steps"],
      result: { columns: [{ key: "Net margin, %", unit: "%" }, { key: "Revenue, USD million", unit: "USD million" }], rows, formulas: [formula], companies_with_value: rows.length, companies_in_scope: 2, notes: [], ...over },
    });
    const row = (rank: number, company: string, margin: number) => ({ rank, company, company_id: company, "Net margin, %": margin, period_end: "2025-12-31" });
    const shown = async (t: AgentTurn) => {
      cleanup();
      stored = [t];
      render(<AgentScreen initial={{ kind: "chat", id: "t1" }} />);
      return within(await screen.findByRole("region", { name: "Conversation" }));
    };

    const two = await shown(compared("Alpha leads.", [{ ...row(1, "Alpha", 9), "Revenue, USD million": 1000 }, { ...row(2, "Beta", 7), "Revenue, USD million": 900 }]));
    expect(await two.findByText(`Formula: ${formula}.`)).toBeTruthy();
    expect(two.getByRole("table")).toBeTruthy();
    const one = await shown(compared(`Alpha: Net margin 9%. Formula: ${formula}.`, [row(1, "Alpha", 9)], { columns: [{ key: "Net margin, %", unit: "%" }] }));
    expect((await one.findAllByText(/Formula:/)).length).toBe(1); // the text's own
    expect(one.queryByRole("table")).toBeNull();
    const none = await shown(compared("No value for Alpha (Revenue is zero or less).", [], { why_no_value: { Alpha: { reason: "not_positive", figure: "Revenue" } } }));
    expect(await none.findByText(/No value for Alpha/)).toBeTruthy();
    expect(none.queryByText(/Formula:/)).toBeNull();
  });

  it("opens a source in the conversation's place, keeps the chat box, and goes back", async () => {
    stored = [turn()];
    render(<AgentScreen initial={{ kind: "chat", id: "t1" }} />);
    fireEvent.click(await screen.findByRole("button", { name: "Show source 1" }));
    const before = box();
    fireEvent.click(pane("Sources").getByRole("button", { name: "Open the source" }));
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("DAX");
    expect(screen.getByRole("table")).toBeTruthy();
    expect(box()).toBe(before); // the same element: it neither moves nor loses its text
    fireEvent.click(screen.getByRole("button", { name: "Back to the answer" }));
    expect(screen.getByText("Portfolio weight, DAX, %")).toBeTruthy();
  });

  it("Stop ends the answer, says so, and Try again asks the same question", async () => {
    render(<AgentScreen />);
    await ask();
    fireEvent.click(within(box()).getByRole("button", { name: "Stop" }));
    expect(await screen.findByText("You stopped this answer.")).toBeTruthy();
    expect(pane("Steps").getByText("Stopped by you")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(calls.filter((c) => c === "POST /api/agent/turns/stream")).toHaveLength(2));
  });

  // Spec nine-medium-ux-findings, slice 3 (AC-31, AC-32)
  it("names the model service when the model that reads the question failed, and keeps the error in a closed Technical detail", async () => {
    render(<AgentScreen />);
    await ask();
    await act(async () => { stream.push(sse("error", { detail: "The model service did not answer.", technical: "Cannot connect to host 127.0.0.1:443" })); stream.end(); });
    const chat = await screen.findByText("The model service did not answer. Nothing was saved. Try again to send your question once more.");
    expect(chat.closest("article")?.textContent).not.toContain("127.0.0.1");
    const detail = pane("Steps").getByText("Technical detail").closest("details") as HTMLDetailsElement;
    expect(detail.open).toBe(false);
    expect(detail.textContent).toContain("127.0.0.1");
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  });

  // Spec ten-small-ux-findings, slice 3 (AC-48)
  it("says Try again once when the model service has reached its limit", async () => {
    render(<AgentScreen />);
    await ask();
    await act(async () => { stream.push(sse("error", { detail: "The model service has reached its limit. Try again later." })); stream.end(); });
    const chat = await screen.findByText("The model service has reached its limit. Try again later. Nothing was saved.");
    expect(chat.closest("article")?.textContent).not.toContain("once more");
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  });

  it("has no Technical detail without a text of the error", async () => {
    render(<AgentScreen />);
    await ask();
    await act(async () => { stream.push(sse("error", { detail: "The model service did not answer." })); stream.end(); });
    await screen.findByText(/The model service did not answer\. Nothing was saved/);
    expect(pane("Steps").queryByText("Technical detail")).toBeNull();
  });

  it("a failed answer keeps the question and offers it again", async () => {
    stored = [turn({ status: "failed", result: null, narrative: null, error: "The model did not answer." } as Partial<AgentTurn>)];
    render(<AgentScreen initial={{ kind: "chat", id: "t1" }} />);
    expect((await screen.findByRole("alert")).textContent).toBe("The model did not answer. Your question is saved.");
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  });

  it("New chat leaves the open chat and shows the example questions", async () => {
    stored = [turn()];
    render(<AgentScreen initial={{ kind: "chat", id: "t1" }} />);
    await screen.findByText("Portfolio weight, DAX, %");
    fireEvent.click(screen.getByRole("link", { name: "New chat" }));
    expect(await screen.findByRole("list", { name: "Example questions" })).toBeTruthy();
    expect(screen.queryByText("Portfolio weight, DAX, %")).toBeNull();
  });

  it("a suggested text leaves the chat box with its chat, and New chat starts with an empty box", async () => {
    stored = [turn()];
    render(<AgentScreen initial={{ kind: "chat", id: "t1" }} />);
    const text = () => (within(box()).getByRole("textbox") as HTMLTextAreaElement).value;
    fireEvent.click(await screen.findByRole("button", { name: "Make a presentation" }));
    expect(text()).toMatch(/^Slides on: /);
    fireEvent.click(screen.getByRole("link", { name: "RFP answers" }));
    await waitFor(() => expect(text()).toBe(""));
    fireEvent.change(within(box()).getByRole("textbox"), { target: { value: "My own words" } });
    fireEvent.click(screen.getByRole("link", { name: "New chat" }));
    await waitFor(() => expect(text()).toBe(""));
  });

  it("sends a question from the command palette once, as a new chat", async () => {
    render(<AgentScreen pendingAsk={{ id: 1, question: "Which companies have no plan?" }} />);
    await waitFor(() => expect(calls.filter((c) => c === "POST /api/agent/turns/stream")).toHaveLength(1));
    expect(within(screen.getByRole("region", { name: "Conversation" })).getByText("Which companies have no plan?")).toBeTruthy();
  });

  it("a viewer reads a chat, and the box says why it takes nothing", async () => {
    stored = [turn()];
    render(<AgentScreen initial={{ kind: "chat", id: "t1" }} canAsk={false} />);
    await screen.findByText("Portfolio weight, DAX, %");
    expect((within(box()).getByRole("textbox") as HTMLTextAreaElement).disabled).toBe(true);
    expect(screen.queryByRole("button", { name: "Make a presentation" })).toBeNull();
  });

  it("asks again with the name the person picks when a name can mean several", async () => {
    stored = [turn({ status: "failed", question: "What is Siemens' revenue?", error: 'Which company do you mean by "Siemens"? SIEMENS N AG, SIEMENS ENERGY', result: null, narrative: null,
      choice: { typed: "Siemens", names: ["SIEMENS N AG", "SIEMENS ENERGY"] } })];
    render(<AgentScreen initial={{ kind: "chat", id: "t1" }} />);
    fireEvent.click(await screen.findByRole("button", { name: "SIEMENS ENERGY" }));
    expect(await screen.findByText("What is SIEMENS ENERGY's revenue?")).toBeTruthy();
    expect(calls).toContain("POST /api/agent/turns/stream");
  });

  it("shows a prepared change before and after, and sends it for approval only on a click", async () => {
    const proposal = { title: "Set the next step", subject: "RWE AG: Coal phase-out", changes: [{ label: "Next step", before: "Write a letter", after: "Call the chair" }], request: {}, action_id: null, state: null, decided_by: null, note: null };
    stored = [turn({ route: "act", capability: null, result: null, narrative: null, proposal } as unknown as Partial<AgentTurn>)];
    sent = turn({ route: "act", proposal: { ...proposal, action_id: "act_1", state: "PENDING_APPROVAL" } } as unknown as Partial<AgentTurn>);
    render(<AgentScreen initial={{ kind: "chat", id: "t1" }} />);
    expect((await screen.findByRole("cell", { name: "Write a letter" })).nextSibling!.textContent).toBe("Call the chair");
    expect(calls).not.toContain("POST /api/agent/turns/u1/propose");
    fireEvent.click(screen.getByRole("button", { name: "Send for approval" }));
    expect((await screen.findByRole("link", { name: "Open in the Inbox" })).getAttribute("href")).toBe("#/inbox?task=action%3Aact_1");
    expect(screen.queryByRole("button", { name: "Send for approval" })).toBeNull();
  });
});

describe("the ideas of December 2026", () => {
  it("says in one line what ARP did, and shows the steps on request", async () => {
    stored = [turn()];
    render(<AgentScreen initial={{ kind: "chat", id: "t1" }} />);
    const talk = within(await screen.findByRole("region", { name: "Conversation" }));
    const line = await talk.findByRole("button", { name: /^\d+ steps?, 2 s$/ });
    expect(talk.queryByText("Read the holdings")).toBeNull();
    fireEvent.click(line);
    expect(talk.getByText("Read the holdings")).toBeTruthy();
  });

  it("shows at a company's name how our engagement stands", async () => {
    engagements = [{ engagement_id: "e1", company: "SAP SE", goal: "Publish a target.", purpose: "change", step: "Contacted", next_step: null, no_reply_days: 61, lead: "Ana Ber", escalation: [] }];
    stored = [turn()];
    render(<AgentScreen initial={{ kind: "chat", id: "t1" }} />);
    fireEvent.click(await screen.findByRole("button", { name: "SAP, open engagement" }));
    expect(await screen.findByText("None for 61 days")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open the engagement" }).getAttribute("href")).toBe("#/engagements/e1");
  });

  it("changes who leads at the company's name, and says why when that was refused", async () => {
    const open = { goal: "Publish a target.", purpose: "change", step: "Contacted", next_step: null, no_reply_days: null, escalation: [] };
    engagements = [{ ...open, engagement_id: "e1", company: "SAP SE", lead: "Ana Ber" }, { ...open, engagement_id: "e2", company: "Alstom SA", lead: "Ben Cho" }];
    stored = [turn()];
    render(<AgentScreen initial={{ kind: "chat", id: "t1" }} />);
    fireEvent.click(await screen.findByRole("button", { name: "SAP, open engagement" }));
    const lead = await screen.findByRole("combobox", { name: "Lead of SAP SE" });
    await pickIn(lead, "Ben Cho");
    expect(await screen.findByText("Ben Cho cannot lead this.")).toBeTruthy();
    expect(calls).toContain("POST /api/engagement/desk/engagements/e1/hand-over");
    expect(lead.textContent).toBe("Ana Ber"); // as it is on the server
  });

  it("puts a figure in another order and leaves rows out, in the table too", async () => {
    stored = [turn({ result: { metric_name: "Portfolio weight", unit: "%", portfolio_names: ["DAX"], provenance: { as_of: "2026-11-02" }, groups: [["SAP", 11.765], ["RWE", 3.1], ["Siemens", 11.258]].map(([label, value]) => ({ key: label, label, value })) } as unknown as AgentTurn["result"] })];
    render(<AgentScreen initial={{ kind: "chat", id: "t1" }} />);
    fireEvent.click(await screen.findByRole("button", { name: "Smallest first" }));
    const bars = () => [...document.querySelectorAll(".ag-bars li")].map((li) => li.querySelector("span")!.textContent);
    expect(bars()).toEqual(["RWE", "Siemens", "SAP"]);
    fireEvent.click(screen.getByRole("button", { name: "Leave out SAP" }));
    expect(bars()).toEqual(["RWE", "Siemens"]);
    expect(screen.getByText("1 row left out here. The answer and the export keep it.")).toBeTruthy();
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Leave out Siemens" })); // the row that is last now
    fireEvent.click(screen.getByRole("button", { name: "Table" }));
    expect(screen.getAllByRole("row").slice(1).map((r) => r.textContent)).toEqual(["RWE3.10 %", "Siemens11.26 %"]);
    fireEvent.click(screen.getByRole("button", { name: "Take SAP back in" }));
    fireEvent.click(screen.getByRole("button", { name: "Smallest first" })); // pressed again: as ARP gave it, largest first
    fireEvent.click(screen.getByRole("button", { name: "Chart" }));
    expect(bars()).toEqual(["SAP", "Siemens", "RWE"]);
  });

  it("tells of a refused lead also when its box was closed meanwhile", async () => {
    let answer!: (r: Response) => void;
    handOver = () => new Promise<Response>((done) => { answer = done; });
    const open = { goal: "Publish a target.", purpose: "change", step: "Contacted", next_step: null, no_reply_days: null, escalation: [] };
    engagements = [{ ...open, engagement_id: "e1", company: "SAP SE", lead: "Ana Ber" }, { ...open, engagement_id: "e2", company: "Alstom SA", lead: "Ben Cho" }];
    stored = [turn()];
    render(<AgentScreen initial={{ kind: "chat", id: "t1" }} />);
    fireEvent.click(await screen.findByRole("button", { name: "SAP, open engagement" }));
    await pickIn(await screen.findByRole("combobox", { name: "Lead of SAP SE" }), "Ben Cho");
    await waitFor(() => expect(answer).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: "SAP, open engagement" }));
    await waitFor(() => expect(screen.queryByRole("combobox", { name: "Lead of SAP SE" })).toBeNull());
    await act(async () => answer(json({ detail: "Ben Cho cannot lead this." }, 409)));
    expect(await screen.findByText("The lead of SAP SE was not changed: Ben Cho cannot lead this.")).toBeTruthy();
  });

  it("keeps the new lead while the engagements are read again", async () => {
    handOver = async () => json({ engagement_id: "e1", company: "SAP SE", lead: "Ben Cho" });
    const open = { goal: "Publish a target.", purpose: "change", step: "Contacted", next_step: null, no_reply_days: null, escalation: [] };
    engagements = [{ ...open, engagement_id: "e1", company: "SAP SE", lead: "Ana Ber" }, { ...open, engagement_id: "e2", company: "Alstom SA", lead: "Ben Cho" }];
    stored = [turn()];
    render(<AgentScreen initial={{ kind: "chat", id: "t1" }} />);
    fireEvent.click(await screen.findByRole("button", { name: "SAP, open engagement" }));
    const lead = await screen.findByRole<HTMLButtonElement>("combobox", { name: "Lead of SAP SE" });
    readAgain = () => new Promise<Response>(() => {}); // the list never comes
    await pickIn(lead, "Ben Cho");
    await waitFor(() => expect(lead.disabled).toBe(false));
    expect(lead.textContent).toBe("Ben Cho");
  });

  it("never takes a name of an older search, and closes the list when the person goes elsewhere", async () => {
    render(<AgentScreen />);
    const field = within(await screen.findByRole("form", { name: "Chat box" })).getByRole<HTMLTextAreaElement>("textbox");
    const type = (value: string) => fireEvent.change(field, { target: { value, selectionStart: value.length } });
    type("What about @al");
    await screen.findByRole("listbox", { name: "Companies" });
    fireEvent.blur(field);
    expect(screen.queryByRole("listbox", { name: "Companies" })).toBeNull();
    fireEvent.focus(field);
    expect(screen.getByRole("listbox", { name: "Companies" })).toBeTruthy();
    fireEvent.keyDown(field, { key: "Enter", shiftKey: true }); // a new line, no name
    type("What about @alstom in the DAX");
    expect(screen.queryByRole("listbox", { name: "Companies" })).toBeNull();
    fireEvent.keyDown(field, { key: "Tab" });
    expect(field.value).toBe("What about @alstom in the DAX");
  });

  it("offers the companies ARP knows after an @, and puts the picked name into the question", async () => {
    render(<AgentScreen />);
    const field = within(await screen.findByRole("form", { name: "Chat box" })).getByRole<HTMLTextAreaElement>("textbox");
    fireEvent.change(field, { target: { value: "What is open at @al", selectionStart: 19 } });
    const list = await screen.findByRole("listbox", { name: "Companies" });
    expect(within(list).getAllByRole("option").map((o) => o.textContent)).toEqual(["Allianz SE", "Alstom SA"]);
    fireEvent.keyDown(field, { key: "ArrowDown" });
    fireEvent.keyDown(field, { key: "Enter" });
    expect(field.value).toBe("What is open at Alstom SA ");
    expect(calls).not.toContain("POST /api/agent/turns/stream"); // Enter took the name, it did not send
  });
});
