// Review Queue (spec stewardiq-stewardos, slice 8) against a mocked API.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { createQueryClient } from "../src/lib/queryClient";
import * as reviewer from "../src/lib/reviewer";
import { typedApi } from "../src/api/typedClient";
import { votesApi } from "../src/features/stewardiq/proxybeacon/votes";
import { WithPanel } from "./panelHarness";
import { StewardReviewQueue } from "../src/features/stewardiq/review/StewardReviewQueue";
import { beaconWaiting, kindLine, mayPress, needsLine, stagedLine, type ReviewItem, type ReviewQueue } from "../src/features/stewardiq/review/review";
import { never, pressUnanswered } from "./noAnswer";

const item = (over: Partial<ReviewItem>): ReviewItem => ({
  kind: "outreach_draft", ref: "drf_1", engagement_id: "iss_1", title: "letter on climate", company: "Test Corp", staged_by: "analyst1", staged_at: "2026-12-12T09:00:00Z",
  authors: ["analyst1"], mandate_id: null, category_label: null, ...over,
});
const OVERRIDE = item({ kind: "vote_override", ref: "vrec_6", title: "Item 6 Approve Reverse Stock Split: refer → against", authors: ["analyst1", "analyst2"] });
const VERSION = item({ kind: "guideline_version", ref: "1", title: "Voting guidelines version 1", company: null, staged_by: "approver1", authors: ["approver1"] });
const EXCEPTION = item({ kind: "client_exception", ref: "cexc_1", title: "exclusion list · Nordic", company: "Alpha AG", mandate_id: "nordic" });
const TRIAGE = item({ kind: "triage_item", ref: "commitment:cm1", title: "Broken commitment: Publish a target", staged_at: null, category_label: "Broken commitment" });
const QUEUE: ReviewQueue = { items: [item({}), OVERRIDE, VERSION, EXCEPTION, TRIAGE], ballots: 4, to_decide: 1 };
const as = (user_id: string, role: "viewer" | "analyst" | "approver") => ({ user_id, name: user_id, role });

function mount(me: ReturnType<typeof as>, queue = QUEUE) {
  vi.spyOn(reviewer, "useMe").mockReturnValue(me);
  vi.spyOn(typedApi, "GET").mockResolvedValue({ data: queue, response: new Response() } as never);
  return render(<QueryClientProvider client={createQueryClient()}><WithPanel><StewardReviewQueue /></WithPanel></QueryClientProvider>);
}
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("review helpers", () => {
  it("words the rows", () => {
    expect(kindLine(item({}))).toBe("Outreach draft\u2003Test Corp");
    expect(kindLine(TRIAGE)).toBe("Broken commitment\u2003Test Corp");
    expect(kindLine(VERSION)).toBe("Guidelines version");
    expect(stagedLine(item({}))).toBe("Staged by analyst1\u200312 Dec");
    expect(stagedLine(TRIAGE)).toBe("Staged by analyst1");
    expect(beaconWaiting(QUEUE)).toBe(3);
  });

  it("lets an approver who is not an author decide, and anyone but the requester reject an override", () => {
    expect(mayPress(item({}), "Approve", as("approver1", "approver"))).toBe(true);
    expect(mayPress(item({}), "Approve", as("analyst1", "analyst"))).toBe(false);
    expect(mayPress(VERSION, "Activate", as("approver1", "approver"))).toBe(false);
    const evaluatedByApprover = item({ ...OVERRIDE, authors: ["analyst1", "approver1"] });
    expect(mayPress(evaluatedByApprover, "Approve", as("approver1", "approver"))).toBe(false);
    expect(mayPress(evaluatedByApprover, "Reject", as("approver1", "approver"))).toBe(true);
    expect(mayPress(OVERRIDE, "Reject", as("analyst1", "approver"))).toBe(false);
    expect(needsLine(VERSION, as("approver1", "approver"))).toBe("Needs an approver other than approver1");
    expect(needsLine(VERSION, as("analyst2", "analyst"))).toBe("Needs an approver");
    expect(needsLine(VERSION, null)).toBe("Needs an approver");
    expect(needsLine(item({}), as("approver2", "approver"))).toBeNull();
    const dev = { ...as("approver1", "approver"), approves_own: true }; // signed in without a token: works alone
    expect(mayPress(VERSION, "Activate", dev)).toBe(true);
    expect(needsLine(VERSION, dev)).toBeNull();
    expect(mayPress({ ...VERSION, kind: "triage_item" }, "Ratify", dev)).toBe(true);
  });
});

/** A click on a row's title opens the item in the panel (the harness's `aside`). */
const open = (title: string) => {
  fireEvent.click(screen.getByText(title));
  return within(screen.getByRole("complementary", { name: "Panel" }));
};

describe("Review Queue page", () => {
  it("does not speak of a second person to the dev sign-in", async () => {
    mount({ ...as("dev", "approver"), approves_own: true }, { items: [], ballots: 0, to_decide: 0 });
    expect(await screen.findByText("Nothing waits for approval.")).toBeTruthy();
  });

  it("lists the rows with the head, the count and the ProxyBeacon line, and opens one in the panel", async () => {
    mount(as("approver2", "approver"));
    expect(await screen.findByRole("heading", { name: "Review Queue", level: 1 })).toBeTruthy();
    expect(await screen.findByText("5 need your decision")).toBeTruthy();
    expect(screen.getAllByText("Vote override").length).toBe(2); // the chip and the row
    expect(screen.getByText("Item 6 Approve Reverse Stock Split: refer → against")).toBeTruthy();
    expect(screen.getByText("Alpha AG")).toBeTruthy();
    expect(screen.getAllByText("Broken commitment").length).toBe(2);
    expect(screen.getByRole("link", { name: "3 recommendations wait in Proxy Desk" }).getAttribute("href")).toBe("#/proxybeacon");
    expect(document.querySelector(".rq-beacon")!.textContent).toContain("1 to decide\u20032 to confirm");
    expect(screen.queryByRole("link", { name: "Read the letter" })).toBeNull();
    const panel = open("letter on climate");
    expect(panel.getByRole("link", { name: "Read the letter" }).getAttribute("href")).toBe("#/engagements/iss_1/letter");
    expect(panel.getByText("Outreach draft Test Corp")).toBeTruthy();
    expect(screen.getAllByText("letter on climate").length).toBe(2); // the row and the panel's head
  });

  it("shows Approve and Reject on an override and none of the four-eyes notes to a second approver", async () => {
    mount(as("approver2", "approver"));
    await screen.findByText("5 need your decision");
    const verbs = (title: string) => open(title).queryAllByRole("button").map((b) => b.textContent);
    expect(verbs("letter on climate")).toEqual(["Approve"]);
    expect(verbs(OVERRIDE.title)).toEqual(["Approve", "Reject"]);
    expect(verbs(VERSION.title)).toEqual(["Activate"]);
    expect(verbs("exclusion list Nordic")).toEqual(["Adopt", "Decline"]);
    expect(verbs("Publish a target")).toEqual(["Ratify"]);
    expect(screen.queryByText(/Needs an approver other/)).toBeNull();
  });

  it("links a guidelines version to its rules and its backtest", async () => {
    mount(as("approver2", "approver"));
    await screen.findByText("5 need your decision");
    const panel = open("Voting guidelines version 1");
    expect(panel.getByRole("link", { name: "Read its rules" }).getAttribute("href")).toBe("#/proxybeacon/policy?tab=tests&version=1");
    expect(panel.getByRole("link", { name: "See the backtest" }).getAttribute("href")).toBe("#/proxybeacon/policy?tab=seasons");
  });

  it("says who is needed instead of a button", async () => {
    mount(as("approver1", "approver"));
    await screen.findByText("Voting guidelines version 1");
    const panel = open("Voting guidelines version 1");
    expect(panel.queryByRole("button", { name: "Activate" })).toBeNull();
    expect(panel.getByText("Needs an approver other than approver1")).toBeTruthy();
    cleanup();
    mount(as("analyst1", "analyst"));
    await screen.findByText("Voting guidelines version 1");
    expect(open("letter on climate").queryAllByRole("button")).toHaveLength(0);
    expect(screen.getAllByText("Needs an approver other than analyst1").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Needs an approver").length).toBeGreaterThan(0);
  });

  it("keeps Reject for an approver who did not request the override", async () => {
    const evaluated = item({ ...OVERRIDE, authors: ["analyst1", "approver1"] });
    mount(as("approver1", "approver"), { items: [evaluated], ballots: 1, to_decide: 0 });
    await screen.findByText(evaluated.title);
    const panel = open(evaluated.title);
    expect(panel.queryByRole("button", { name: "Approve" })).toBeNull();
    expect(panel.getByText("Needs an approver other than approver1")).toBeTruthy();
    expect(panel.getByRole("button", { name: "Reject" })).toBeTruthy();
  });

  it("removes a decided row, and shows the route's message on a refused one", async () => {
    const queue = { ...QUEUE, items: [...QUEUE.items] };
    mount(as("approver2", "approver"), queue);
    const approve = vi.spyOn(votesApi, "approve").mockImplementation(async () => void queue.items.splice(1, 1) as never); // the server's list loses the override
    vi.spyOn(votesApi, "activate").mockRejectedValue(new Error("403: Requires role 'approver' for activate voting guidelines"));
    await screen.findByText("5 need your decision");
    fireEvent.click(open(OVERRIDE.title).getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(screen.getByText("4 need your decision")).toBeTruthy());
    expect(approve).toHaveBeenCalledWith("vrec_6");
    expect(screen.queryByText(OVERRIDE.title)).toBeNull();
    fireEvent.click(open("Voting guidelines version 1").getByRole("button", { name: "Activate" }));
    expect(await screen.findByText("Requires role 'approver' for activate voting guidelines")).toBeTruthy();
    expect(screen.getAllByText("Voting guidelines version 1").length).toBeGreaterThan(0);
  });

  it("says when nothing waits", async () => {
    mount(as("approver2", "approver"), { items: [], ballots: 1, to_decide: 0 });
    expect(await screen.findByText("Nothing waits for a second person.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "1 recommendation waits in Proxy Desk" })).toBeTruthy();
  });

  it("filters by kind with a chip, and opens the next entry after a decision", async () => {
    const second = item({ ref: "drf_2", title: "second letter" });
    const queue = { items: [item({}), second, OVERRIDE], ballots: 0, to_decide: 0 };
    mount(as("approver2", "approver"), queue);
    await screen.findByText("3 need your decision");
    fireEvent.click(within(screen.getByRole("group", { name: "Kind" })).getByRole("button", { name: "Outreach draft" }));
    expect(screen.queryByText(OVERRIDE.title)).toBeNull();
    vi.spyOn(typedApi, "POST").mockImplementation(async () => { queue.items.shift(); return { data: {}, response: new Response() } as never; });
    fireEvent.click(open("letter on climate").getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(screen.queryByText("2 need your decision")).toBeTruthy());
    expect(within(screen.getByRole("complementary", { name: "Panel" })).getByText("second letter")).toBeTruthy(); // the next entry is open
  });

  it("falls back to all kinds when the last entry of the chosen kind is decided", async () => {
    const queue = { items: [item({}), OVERRIDE], ballots: 0, to_decide: 0 };
    mount(as("approver2", "approver"), queue);
    await screen.findByText("2 need your decision");
    fireEvent.click(within(screen.getByRole("group", { name: "Kind" })).getByRole("button", { name: "Outreach draft" }));
    vi.spyOn(typedApi, "POST").mockImplementation(async () => { queue.items.shift(); return { data: {}, response: new Response() } as never; });
    fireEvent.click(open("letter on climate").getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(screen.queryByText("1 needs your decision")).toBeTruthy());
    expect(within(screen.getByRole("table")).getByText(OVERRIDE.title)).toBeTruthy(); // the table shows what is left, not an empty list
  });
});

describe("a decision without an answer (spec recheck-findings, AC-13)", () => {
  it.each([["Voting guidelines version 1", "Activate"], ["exclusion list Nordic", "Decline"]])("%s: %s says so after 30 s", async (title, verb) => {
    vi.spyOn(typedApi, "POST").mockImplementation(never);
    mount(as("approver2", "approver"));
    await screen.findByText("5 need your decision");
    const panel = open(title);
    await pressUnanswered(() => panel.getByRole("button", { name: verb }));
  });
});
