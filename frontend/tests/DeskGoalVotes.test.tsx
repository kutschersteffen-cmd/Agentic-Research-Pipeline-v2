// Spec engagement-votes-targets, slice 1: votes on the goal of an engagement, and the filters of the list, against a stubbed API.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { createQueryClient } from "../src/lib/queryClient";
import { EngagementList } from "../src/features/stewardiq/desk/EngagementList";
import { GoalVotes } from "../src/features/stewardiq/desk/GoalVotes";
import { VoteForm } from "../src/features/stewardiq/desk/VoteForm";
import type { OnePage, Row } from "../src/features/stewardiq/desk/engagements";
import { voteText, type Line } from "../src/features/stewardiq/desk/voteWords";

const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { "Content-Type": "application/json" } });
const item = (n: number, more: object = {}) => ({ item_id: `i${n}`, number: `${n}`, text: `Item ${n}`, board: "for", vote: "for", status: "evaluated", against_board: false, ...more });
const line = (more: object = {}) => ({ meeting_id: "m1", day: "2027-03-04", ahead: true, items: [item(1)], state: "to_check", note: null, ...more }) as Line;
const PAGE = { engagement_id: "e1", goal: "Link pay to targets", result: null } as OnePage;
let votes: { topics: string[]; lines: Line[] };
let sent: [string, string, unknown][];

beforeEach(() => {
  [votes, sent] = [{ topics: ["pay"], lines: [line()] }, []];
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(input, init);
    const { pathname } = new URL(request.url);
    if (request.method !== "GET") sent.push([request.method, pathname.replace(/.*\/votes/, ""), request.body ? await request.json() : null]);
    return json(pathname.endsWith("/votes-to-check") ? { engagement_ids: ["e2"] } : votes);
  });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const show = (part: React.ReactElement) => render(<QueryClientProvider client={createQueryClient()}><MemoryRouter>{part}</MemoryRouter></QueryClientProvider>);
const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));

describe("votes on a goal", () => {
  it("asks for a decision only where a person may decide", async () => {
    const onDecide = vi.fn();
    show(<GoalVotes engagementId="e1" onDecide={onDecide} />);
    expect((await screen.findByText("Vote to check")).className).toBe("dk-amber");
    expect(screen.getByText("For, recommended")).toBeTruthy();
    press("Decide");
    expect(onDecide).toHaveBeenCalledWith(votes.lines[0]);
    cleanup();
    show(<GoalVotes engagementId="e1" />);
    await screen.findByText("Vote to check");
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("shows a reason with who gave it, and takes it back", async () => {
    votes.lines = [line({ ahead: false, state: "explained", note: { answer: "reason", text: "They promised it.", by: "Ana", at: "2026-12-24T08:00:00Z" } })];
    show(<GoalVotes engagementId="e1" onDecide={vi.fn()} />);
    expect(await screen.findByText("They promised it.")).toBeTruthy();
    expect(screen.getByText("Ana, 24 Dec 2026")).toBeTruthy();
    press("Take back");
    await vi.waitFor(() => expect(sent).toEqual([["DELETE", "/m1/note", null]]));
  });

  it("says when no item belongs to the goal, and nothing for a goal without a topic", async () => { // AC-26
    votes.lines = [];
    show(<GoalVotes engagementId="e1" />);
    expect(await screen.findByText("No item of a shareholder meeting belongs to this goal yet.")).toBeTruthy();
    cleanup();
    votes = { topics: [], lines: [] };
    const { container } = show(<GoalVotes engagementId="e1" />);
    await vi.waitFor(() => expect(container.textContent).toBe(""));
  });

  it("counts several votes and says where a request stands", () => {
    expect(voteText(line({ items: [item(1), item(2), item(3, { vote: "against" })], ahead: false }))).toBe("2 For, 1 Against");
    expect(voteText(line({ items: [item(1, { vote: "against", status: "override_requested" })] }))).toBe("Against, waits for approval in the Proxy Desk");
    expect(voteText(line({ items: [item(1, { status: "approved" })] }))).toBe("For, approved");
    expect(voteText(line({ items: [item(1, { vote: null })] }))).toBe("—");
  });
});

describe("deciding", () => {
  it("asks to turn the chosen items against the board", async () => {
    show(<VoteForm page={PAGE} line={line({ items: [item(1), item(2), item(3, { status: "approved" })] })} onDone={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Save" })).toHaveProperty("disabled", true);
    expect(screen.queryByLabelText("Item 3")).toBeNull();
    fireEvent.click(screen.getByLabelText("Item 2"));
    press("Save");
    await vi.waitFor(() => expect(sent).toEqual([["POST", "/m1/against-board", { item_ids: ["i2"], reason: "The goal is still open: Link pay to targets" }]]));
  });

  it("keeps a reason for a vote with the board", async () => {
    show(<VoteForm page={PAGE} line={line()} onDone={vi.fn()} />);
    fireEvent.click(screen.getByLabelText("With the board all the same"));
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "They promised it." } });
    press("Save");
    await vi.waitFor(() => expect(sent).toEqual([["PUT", "/m1/note", { answer: "reason", text: "They promised it." }]]));
  });

  it("lets a past vote be about something else", async () => {
    show(<VoteForm page={PAGE} line={line({ ahead: false })} onDone={vi.fn()} />);
    fireEvent.click(screen.getByLabelText("Not about this goal"));
    expect(screen.queryByLabelText("Reason")).toBeNull();
    press("Save");
    await vi.waitFor(() => expect(sent).toEqual([["PUT", "/m1/note", { answer: "other_topic", text: null }]]));
  });
});

describe("the list", () => {
  const row = (id: string, company: string, escalation: object[] = []) =>
    ({ engagement_id: id, company, goal: "G", purpose: "change", theme: "AI", step: null, next_step: null, no_reply_days: null, lead: "Ana", escalation }) as unknown as Row;

  it("filters the escalated ones and those with a vote to check", async () => { // AC-22, AC-23
    show(<EngagementList state="open" rows={[row("e1", "Alpha", [{ step: "escalation_to_chair" }]), row("e2", "Beta")]} />);
    press("Escalated, 1");
    expect(screen.getAllByRole("link", { name: /Alpha|Beta/ }).map((a) => a.textContent)).toEqual(["Alpha"]);
    fireEvent.click(await screen.findByRole("button", { name: "Vote to check, 1" }));
    const beta = screen.getByRole("link", { name: "Beta" }).closest("tr")!;
    expect(within(beta).getByText("Vote to check").className).toBe("dk-amber");
    expect(screen.queryByText("Alpha")).toBeNull();
    fireEvent.click(within(screen.getByRole("group", { name: "Show" })).getByRole("button", { name: "All" }));
    expect(screen.getByText("Alpha")).toBeTruthy();
  });
});
