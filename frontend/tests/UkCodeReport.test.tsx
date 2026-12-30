// Spec uk-stewardship-report, slice 1: the report under the UK Stewardship Code on its page, against a stubbed API.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { ReportsPage } from "../src/features/stewardiq/desk/reports/ReportsPage";
import { lastName, partState, stateText, type CodePart, type Report } from "../src/features/stewardiq/desk/reports/reports";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const LAST = { text: "Our approach.", source: "UK Stewardship Code 2025", page: null };
const part = (key: string, title: string, more: Partial<CodePart> = {}): CodePart => ({ key, title, question: `${title}?`, rhythm: "on_change", follows_record: false, kept: false, last: null, segments: [], same_pct: null, ...more });
const REPORT = {
  id: "r1", version: 4, kind: "uk_code", year: 2026, title: "UK Stewardship Code 2026", audience: "Financial Reporting Council", due: "2027-04-30", state: "draft", authors: ["ana"], sent_back: null, approved_by: null, approved_at: null,
  open_points: [{ section: "clients", question: "Who are our clients?" }, { section: "eligible", question: "On how many items could we have voted in the year?" }], case_studies: [],
  figures: { entities: 0, engagements: 0, by_pillar: {}, with_goal_and_contacts: { n: 0, of: 0, pct: null }, steps: {}, escalated: 0, goals_reached: 0 },
  sections: [{ key: "approach", title: "Approach and beliefs", text: "Our new approach.", from_record: false }, { key: "clients", title: "Clients", text: "", from_record: false }, { key: "eligible", title: "Share of all possible votes", text: "", from_record: false }],
  code: {
    sections: [{ key: "a", title: "A: Organisation, beliefs and approach", short: "A Organisation", parts: ["approach", "clients"] }, { key: "p4", title: "Principle 4: Rights and responsibilities", short: "4 Voting rights", parts: ["eligible"] }],
    parts: [part("approach", "Approach and beliefs", { last: LAST, same_pct: 67, segments: [{ text: "Our", change: "kept" }, { text: "new", change: "added" }, { text: "approach.", change: "kept" }] }), part("clients", "Clients"), part("eligible", "Share of all possible votes", { rhythm: "yearly", follows_record: true })],
    eligible_items: null, signature: null,
  },
} as unknown as Report;

let report: Report;
let sent: { path: string; body: Record<string, unknown> }[];
const signIn = (role: string) => setMe({ user_id: "ana", name: "ana", role, roles: [], entitled_sources: null, wall_id: null, approves_own: false } as Parameters<typeof setMe>[0]);

beforeEach(() => {
  [report, sent] = [REPORT, []];
  signIn("analyst");
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(input, init);
    const { pathname } = new URL(request.url);
    if (request.method !== "GET") { sent.push({ path: pathname, body: await request.json() }); return json(report); }
    return pathname.endsWith("/desk/reports/r1") ? json(report) : json({}, 404);
  });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); setMe(null); });

const open = (query = "") => render(
  <QueryClientProvider client={createQueryClient()}>
    <MemoryRouter initialEntries={[`/r1${query}`]}><Routes><Route path="/:id" element={<ReportsPage id="r1" />} /></Routes></MemoryRouter>
  </QueryClientProvider>,
);

describe("the report under the UK Stewardship Code", () => {
  it("shows one section at a time and marks the ones with open points", async () => {
    open();
    expect(await screen.findByRole("heading", { name: "A: Organisation, beliefs and approach" })).toBeTruthy();
    expect(screen.getByText("For the Financial Reporting Council, one document")).toBeTruthy();
    expect(screen.queryByText("Share of all possible votes")).toBeNull();
    expect(screen.getAllByText("open points")).toHaveLength(2);
    fireEvent.click(screen.getAllByRole("button", { name: /^4 Voting rights/ })[0]);
    expect(await screen.findByRole("heading", { name: "Share of all possible votes" })).toBeTruthy();
  });
  it("lets a person choose how often a part is written", async () => {
    open();
    fireEvent.change(await screen.findByLabelText("Approach and beliefs: how often it is written"), { target: { value: "yearly" } });
    await waitFor(() => expect(sent[0]?.body).toEqual({ version: 4, sections: [], rhythms: [{ key: "approach", rhythm: "yearly" }] }));
  });
  it("keeps what is typed while another section is read, until a last text is taken over", async () => {
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Edit Approach and beliefs" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Approach and beliefs" }), { target: { value: "Half a sentence" } });
    fireEvent.click(screen.getAllByRole("button", { name: /^4 Voting rights/ })[0]);
    await screen.findByRole("heading", { name: "Share of all possible votes" });
    expect(screen.queryByLabelText("Share of all possible votes: how often it is written")).toBeNull();
    fireEvent.click(screen.getAllByRole("button", { name: /^A Organisation/ })[0]);
    expect((await screen.findByRole<HTMLTextAreaElement>("textbox", { name: "Approach and beliefs" })).value).toBe("Half a sentence");
  });
  it("asks for the number of possible votes and for no sentence", async () => {
    open("?section=p4");
    fireEvent.change(await screen.findByLabelText("Items we could have voted on"), { target: { value: "61000" } });
    expect(screen.queryByRole("textbox")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Save the number" }));
    await waitFor(() => expect(sent[0]?.body).toEqual({ version: 4, sections: [], eligible_items: 61000 }));
  });
  it("records the signature of an approved report, for an approver only", async () => {
    report = { ...REPORT, state: "approved", open_points: [], approved_by: "ben", approved_at: "2027-03-01T10:00:00Z" };
    open();
    expect(await screen.findByText(/^Approved by ben on/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Record the signature" })).toBeNull();
    cleanup();
    signIn("approver");
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Record the signature" }));
    for (const [label, value] of [["Approved by", "The board"], ["On", "2027-03-02"], ["Signed by", "Kim Lee"], ["Role", "Chief Executive"]]) fireEvent.change(screen.getByLabelText(label), { target: { value } });
    fireEvent.click(screen.getByRole("button", { name: "Save the signature" }));
    await waitFor(() => expect(sent[0]).toEqual({ path: "/api/engagement/desk/reports/r1/sign", body: { version: 4, body: "The board", approved_on: "2027-03-02", name: "Kim Lee", role: "Chief Executive" } }));
  });
  it("changes nothing for a viewer", async () => {
    signIn("viewer");
    open();
    expect(await screen.findAllByText("Only on change")).toHaveLength(2);
    expect(screen.queryByRole("combobox")).toBeNull();
    expect(screen.queryByRole("button", { name: /^Edit/ })).toBeNull();
  });
  it("says where a text stands against the last report", () => {
    const [approach] = REPORT.code!.parts;
    expect([partState(approach, "x", false), partState({ ...approach, kept: true }, "x", false), partState({ ...approach, last: null }, "x", false), partState(approach, "x", true), partState(approach, "", false)])
      .toEqual(["Changed", "Kept from UK Stewardship Code 2025", null, null, null]);
    expect([lastName("UK Stewardship Code 2025"), lastName("Old report.pdf")]).toEqual(["2025 answer", "Last answer"]);
    expect([true, false, null].map((signed) => stateText({ state: "approved", open_points: 0, signed }))).toEqual(["Signed", "Approved, not signed", "Approved"]);
  });
});
