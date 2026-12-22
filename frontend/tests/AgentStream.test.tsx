// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../src/api/client";
import { AskTab } from "../src/components/AskTab";
import { askContext } from "../src/lib/askContext";
import { useAskChat, type AskChatState } from "../src/lib/useAskChat";
import type { AgentTurn } from "../src/types";

function makeChat(overrides: Partial<AskChatState> = {}): AskChatState {
  return {
    view: "chat",
    setView: vi.fn(),
    page: askContext("#/stewardiq", "StewardIQ"),
    turns: [],
    asking: null,
    streamStatus: null,
    streamReads: [],
    streamText: "",
    error: null,
    loadError: null,
    canAsk: true,
    draft: "",
    setDraft: vi.fn(),
    focusTick: 0,
    skillId: null,
    setSkillId: vi.fn(),
    maxTurns: 1,
    setMaxTurns: vi.fn(),
    thinkingLevel: null,
    setThinkingLevel: vi.fn(),
    outputFormat: "auto",
    setOutputFormat: vi.fn(),
    show: vi.fn(),
    newChat: vi.fn(),
    openThread: vi.fn(),
    about: vi.fn(),
    askNow: vi.fn(),
    adoptPage: vi.fn(),
    ask: vi.fn(async () => true),
    ...overrides,
  };
}

describe("Agent SSE Streaming (frontend)", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("parses status, delta, and done SSE frames in api.streamAgentTurn", async () => {
    const encoder = new TextEncoder();
    const doneTurn: AgentTurn = {
      turn_id: "t-stream-1",
      question: "Show voting summary",
      standalone_question: "Show voting summary",
      route: "read",
      capability: "query_votes",
      skill: "voice-portfolio-stewardship",
      reason: "Fast-path",
      status: "done",
      result: { answer_text: "42 votes recorded." },
      narrative: null,
      narrative_unverified: [],
      error: null,
      plan_id: null,
      desk_chat_id: null,
      exploration_id: null,
    };
    const sse = [
      `event: status\ndata: ${JSON.stringify({ stage: "routing", label: "Routing question…" })}\n\n`,
      `event: status\ndata: ${JSON.stringify({ stage: "executing", label: "Reading query votes…" })}\n\n`,
      `event: delta\ndata: ${JSON.stringify({ text: "42 votes " })}\n\n`,
      `event: delta\ndata: ${JSON.stringify({ text: "recorded." })}\n\n`,
      `event: done\ndata: ${JSON.stringify(doneTurn)}\n\n`,
    ];
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        for (const chunk of sse) controller.enqueue(encoder.encode(chunk));
        controller.close();
      },
    });
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(stream, { status: 200, headers: { "Content-Type": "text/event-stream" } }),
    );

    const statuses: string[] = [];
    let text = "";
    const result = await api.streamAgentTurn(
      { question: "Show voting summary", context: { workspace: "stewardiq" } },
      {
        onStatus: (ev) => statuses.push(ev.label),
        onDelta: (chunk) => { text += chunk; },
      },
    );
    expect(statuses).toEqual(["Routing question…", "Reading query votes…"]);
    expect(text).toBe("42 votes recorded.");
    expect(result.turn_id).toBe("t-stream-1");
  });

  it("parses a final done frame the server closed the stream on without a blank line", async () => {  // F1-19
    const turn = { turn_id: "t-last", question: "Q", route: "read", status: "done" };
    const body = `event: status\ndata: ${JSON.stringify({ stage: "routing", label: "Routing…" })}\n\nevent: done\ndata: ${JSON.stringify(turn)}`;
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } }));
    const result = await api.streamAgentTurn({ question: "Q", context: { workspace: "stewardiq" } });
    expect(result.turn_id).toBe("t-last");
  });

  it("renders live streamStatus and streamText preview in AskTab while working", () => {
    vi.spyOn(api, "listTurnThreads").mockResolvedValue([]);
    vi.spyOn(api, "listAgentSkills").mockResolvedValue([]);
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <AskTab
          chat={makeChat({
            asking: "What is our stance on Big Tech?",
            streamStatus: "Reading query stewardship brief…",
            streamText: "## Bottom Line\nAM cast 18 against votes.",
          })}
        />
      </QueryClientProvider>,
    );
    expect(screen.getByRole("status").textContent).toBe("Reading query stewardship brief…");
    expect(screen.getByText(/AM cast 18 against votes/)).toBeTruthy();
  });

  it("shows a read's data while the answer is still written", async () => {
    const read = { capability: "query_votes", result: { summary: { total_items: 94 }, rows: [{ meeting_date: "2025-05-28T00:00:00+00:00", vote: "against" }] } };
    const turn = { turn_id: "t-read", question: "Q", route: "read", status: "done" };
    const body = `event: read\ndata: ${JSON.stringify(read)}\n\nevent: done\ndata: ${JSON.stringify(turn)}\n\n`;
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } }));
    const onRead = vi.fn();
    await api.streamAgentTurn({ question: "Q", context: { workspace: "stewardiq" } }, { onRead });
    expect(onRead).toHaveBeenCalledWith(read);

    vi.spyOn(api, "listTurnThreads").mockResolvedValue([]);
    vi.spyOn(api, "listAgentSkills").mockResolvedValue([]);
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <AskTab chat={makeChat({ asking: "Q", streamStatus: "Writing the answer…", streamReads: [read] })} />
      </QueryClientProvider>,
    );
    expect(screen.getByRole("status").textContent).toBe("Writing the answer…");
    expect(screen.getByRole("region", { name: "query_votes" }).textContent).toContain("Total Items94");
    expect(screen.getByRole("cell", { name: "2025-05-28" })).toBeTruthy(); // a day, not midnight
  });

  it("lets the user pick Thinking: Minimal (fastest) or Auto in AskTab", () => {
    vi.spyOn(api, "listTurnThreads").mockResolvedValue([]);
    vi.spyOn(api, "listAgentSkills").mockResolvedValue([]);
    const setThinkingLevel = vi.fn();
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <AskTab chat={makeChat({ setThinkingLevel })} />
      </QueryClientProvider>,
    );
    const select = screen.getByLabelText("Thinking") as HTMLSelectElement;
    expect(select.value).toBe("");
    fireEvent.change(select, { target: { value: "minimal" } });
    expect(setThinkingLevel).toHaveBeenCalledWith("minimal");
    fireEvent.change(select, { target: { value: "" } });
    expect(setThinkingLevel).toHaveBeenCalledWith(null);
  });

  it("forwards thinking_level from useAskChat.about and send to the API", async () => {
    const postSpy = vi.spyOn(api, "postAgentTurn").mockResolvedValue({
      turn_id: "t-think-1",
      thread_id: "th-think-1",
      route: "read",
      capability: "query_stewardship_policy",
      question: "What is our stance?",
      standalone_question: "What is our stance?",
      reason: "fast",
      status: "done",
      result: { answer: "Done." },
      error: null,
      exploration_id: null,
      desk_chat_id: null,
      desk_turn_id: null,
      plan_id: null,
      refine_turn_id: null,
      skill: null,
      narrative: "Done.",
      narrative_unverified: [],
    });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    let captured: AskChatState | null = null;
    function Harness() {
      const chat = useAskChat(true, "#/stewardiq", "StewardIQ", vi.fn());
      captured = chat;
      return <button type="button" onClick={() => void chat.ask("What is our stance?")}>Send</button>;
    }
    render(
      <QueryClientProvider client={qc}>
        <Harness />
      </QueryClientProvider>,
    );
    await act(async () => {
      captured!.about({ workspace: "stewardiq" }, "What is our stance?", { thinkingLevel: "minimal" });
    });
    await act(async () => {
      await captured!.ask("What is our stance?");
    });
    expect(postSpy).toHaveBeenCalledWith(expect.objectContaining({ thinking_level: "minimal" }));
  });
  it("reads the stored turn when a code turn's stream ends after the job was queued but before its answer", async () => {  // AC-17b
    const queued = `event: status\ndata: ${JSON.stringify({ stage: "queued", label: "Running analysis…", turn_id: "t-job-1" })}\n\n`;
    const stored = { turn_id: "t-job-1", thread_id: "t-job-1", route: "code", status: "running", question: "Q", result: null };
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(new Response(queued, { status: 200, headers: { "Content-Type": "text/event-stream" } }))
      .mockResolvedValueOnce(new Response(JSON.stringify(stored), { status: 200, headers: { "Content-Type": "application/json" } }));
    const result = await api.streamAgentTurn({ question: "Q", context: { workspace: "home" } });
    expect(result).toMatchObject({ turn_id: "t-job-1", status: "running" });
  });

  it("polls a running code turn of an opened chat until its job has written the answer", async () => {  // AC-17
    const turn = { turn_id: "t-job-2", thread_id: "th-2", route: "code", status: "running", question: "Q", result: null } as unknown as AgentTurn;
    vi.spyOn(api, "getTurnThread").mockResolvedValue([turn]);
    const get = vi.spyOn(api, "getAgentTurn").mockResolvedValue({ ...turn, status: "done", result: { answer_text: "42" } } as AgentTurn);
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    let captured: AskChatState | null = null;
    function Harness() {
      captured = useAskChat(true, "#/home", "Home", vi.fn());
      return <p>{captured.turns.map((t) => t.status).join(",")}</p>;
    }
    render(<QueryClientProvider client={qc}><Harness /></QueryClientProvider>);
    await act(async () => {
      await captured!.openThread("th-2");
    });
    await waitFor(() => expect(captured!.turns[0].status).toBe("done"));
    expect(get).toHaveBeenCalledWith("t-job-2");
  });
});
