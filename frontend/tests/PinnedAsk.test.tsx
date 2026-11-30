// Ask ARP pinned beside Argus Start (final layout U): the answer window is always there, answers carry on one thread.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { api } from "../src/api/client";
import { PinnedAsk } from "../src/components/PinnedAsk";
import type { AgentAsk } from "../src/types";

const answer = (id: string, question: string, text: string): AgentAsk =>
  ({
    id, thread_id: "t1", question, standalone_question: question, tool: null, error: null, asked_by: "me", created_at: "2026-11-30T10:00:00Z",
    plans: [], explorations: [],
    response: { answer_text: text, answered_at: "2026-11-30T10:00:00Z", portfolio: null, smart_search: null, transition_plan: null },
  }) as unknown as AgentAsk;

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("PinnedAsk", () => {
  it("shows the answer window before anything is asked", () => {
    render(<PinnedAsk about="Argus" canAsk suggestions={["Which companies are open?"]} />);
    expect(screen.getByRole("log", { name: "Answers" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Which companies are open?" })).toBeTruthy();
  });

  it("sends the first question as a new thread and the next one into the same thread", async () => {
    const post = vi.spyOn(api, "agentPost")
      .mockResolvedValueOnce(answer("a1", "First?", "Seven companies."))
      .mockResolvedValueOnce(answer("a2", "Second?", "Eight values."));
    render(<PinnedAsk about="Argus" canAsk suggestions={[]} />);
    const box = screen.getByLabelText("Ask about Argus");
    fireEvent.change(box, { target: { value: "First?" } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    expect(await screen.findByText("Seven companies.")).toBeTruthy();
    fireEvent.change(box, { target: { value: "Second?" } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    expect(await screen.findByText("Eight values.")).toBeTruthy();
    expect(post.mock.calls.map((c) => c[1])).toEqual([{ question: "First?" }, { question: "Second?", thread_id: "t1" }]);
    expect(screen.getByRole("link", { name: "Open thread" }).getAttribute("href")).toBe("#/agent/ask/t1");
  });

  it("says so when the request fails, shows the question, and keeps the question box usable", async () => {
    vi.spyOn(api, "agentPost").mockRejectedValue(new Error("500: boom"));
    render(<PinnedAsk about="Argus" canAsk suggestions={[]} />);
    fireEvent.change(screen.getByLabelText("Ask about Argus"), { target: { value: "Q?" } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    await waitFor(() => expect(screen.getByRole("alert")).toBeTruthy());
    expect(screen.getByText("Q?", { selector: "p.ask-question" })).toBeTruthy();
    expect((screen.getByLabelText("Ask about Argus") as HTMLInputElement).disabled).toBe(false);
  });

  it("is read-only for a role that cannot ask", () => {
    render(<PinnedAsk about="Argus" canAsk={false} suggestions={["x"]} />);
    expect((screen.getByLabelText("Ask about Argus") as HTMLInputElement).disabled).toBe(true);
    expect(screen.queryByRole("button", { name: "x" })).toBeNull();
  });
});
