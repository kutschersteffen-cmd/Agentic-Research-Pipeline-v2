// Spec uk-stewardship-report, slice 1: the report under the UK Stewardship Code on its page, against a stubbed API.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { ReportsPage } from "../src/features/stewardiq/desk/reports/ReportsPage";
import { kindOfFile, lastName, splitAtHits, partState, stateText, type CodePart, type Report } from "../src/features/stewardiq/desk/reports/reports";
import { alerts, answerWrites, never, seconds, stopClock } from "./noAnswer";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const LAST = { text: "Our approach.", source: "UK Stewardship Code 2025", page: null };
const part = (key: string, title: string, more: Partial<CodePart> = {}): CodePart => ({ key, title, question: `${title}?`, rhythm: "on_change", follows_record: false, kept: false, last: null, segments: [], same_pct: null, unchecked: false, sources: [], own_words_pct: null, ...more });
const REPORT = {
  id: "r1", version: 4, kind: "uk_code", year: 2026, title: "UK Stewardship Code 2026", audience: "Financial Reporting Council", due: "2027-04-30", state: "draft", authors: ["ana"], sent_back: null, approved_by: null, approved_at: null,
  open_points: [{ section: "clients", question: "Who are our clients?" }, { section: "eligible", question: "On how many items could we have voted in the year?" }], case_studies: [],
  figures: { entities: 0, engagements: 0, by_pillar: {}, with_goal_and_contacts: { n: 0, of: 0, pct: null }, steps: {}, escalated: 0, goals_reached: 0 },
  sections: [{ key: "approach", title: "Approach and beliefs", text: "Our new approach.", from_record: false }, { key: "clients", title: "Clients", text: "", from_record: false }, { key: "eligible", title: "Share of all possible votes", text: "", from_record: false }],
  code: {
    sections: [{ key: "a", title: "A: Organisation, beliefs and approach", short: "A Organisation", parts: ["approach", "clients"] }, { key: "p4", title: "Principle 4: Rights and responsibilities", short: "4 Voting rights", parts: ["eligible"] }],
    parts: [part("approach", "Approach and beliefs", { last: LAST, same_pct: 67, segments: [{ text: "Our", change: "kept" }, { text: "new", change: "added" }, { text: "approach.", change: "kept" }] }), part("clients", "Clients"), part("eligible", "Share of all possible votes", { rhythm: "yearly", follows_record: true })],
    eligible_items: null, signature: null, drafting: null, draft_failed: false, charts: [], key_votes: [], check_failed: false, notes: [], requirements: [],
  },
} as unknown as Report;

let report: Report;
let documents: object;
let words: string[] | null; // null: they cannot be loaded
let uploads: string[];
let sent: { path: string; body: Record<string, unknown> }[];
const signIn = (role: string) => setMe({ user_id: "ana", name: "ana", role, roles: [], entitled_sources: null, wall_id: null, approves_own: false } as Parameters<typeof setMe>[0]);

beforeEach(() => {
  [report, sent, uploads, documents] = [REPORT, [], [], { documents: [], approved_answers: 0 }];
  words = [];
  signIn("analyst");
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(input, init);
    const { pathname } = new URL(request.url);
    if (pathname.endsWith("/report-words") && request.method === "GET") return words ? json({ words }) : json({ detail: "No." }, 422);
    if (pathname.endsWith("/report-documents")) {
      if (init?.body instanceof FormData || request.method === "POST") { const form = await request.formData(); uploads.push(`${form.get("kind")} ${form.get("day")}`); return json({}, 201); }
      return json(documents);
    }
    if (request.method !== "GET") { sent.push({ path: pathname, body: JSON.parse((await request.text()) || "null") }); return json(report); }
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
    expect(screen.getAllByRole("textbox")).toEqual([screen.getByLabelText("Due")]);
    fireEvent.click(screen.getByRole("button", { name: "Save the number" }));
    await waitFor(() => expect(sent[0]?.body).toEqual({ version: 4, sections: [], eligible_items: 61000 }));
  });
  it("starts a draft and shows what ARP does until it is stopped", async () => {
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Draft the whole report" }));
    await waitFor(() => expect(sent[0]).toEqual({ path: "/api/engagement/desk/reports/r1/draft", body: { version: 4 } }));
    cleanup();
    report = { ...REPORT, code: { ...REPORT.code!, drafting: { steps: ["Read the last report", "Write"], at: 1 } } };
    open();
    expect((await screen.findByText("Write")).getAttribute("data-now")).toBe("true");
    expect(screen.queryByRole("button", { name: /^Edit/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Stop" }));
    await waitFor(() => expect(sent[1]?.path).toBe("/api/engagement/desk/reports/r1/draft/stop"));
  });
  it("shows a drafted text to read and takes it with one click", async () => {
    const [first, ...others] = REPORT.code!.parts;
    report = { ...REPORT, open_points: [{ section: "approach", question: "ARP wrote this text. Check it.", proposal: null }], code: { ...REPORT.code!, parts: [{ ...first, unchecked: true, sources: [{ kind: "document", title: "Notes.pdf", place: "page 2", quote: "Our approach.", value: null }], own_words_pct: 67 }, ...others] } };
    open();
    expect(await screen.findByText("New, please check")).toBeTruthy();
    expect(screen.getByText("Our new approach.")).toBeTruthy();
    expect(screen.getAllByRole("textbox")).toEqual([screen.getByLabelText("Due")]);
    fireEvent.click(screen.getByRole("button", { name: "Use this text: Approach and beliefs" }));
    await waitFor(() => expect(sent[0]?.body).toEqual({ version: 4, sections: [], checked: ["approach"] }));
  });
  it("underlines the words of a note and takes the decision of a person", async () => {
    const note = { id: "n1", part: "approach", kind: "style" as const, hit: "new", why: "Nobody says this.", fix: "fresh", says: null };
    report = { ...REPORT, open_points: [{ section: "approach", question: "“new”: Nobody says this.", proposal: "fresh", note: "n1" }], code: { ...REPORT.code!, notes: [note], requirements: [{ text: "Policies are described", parts: ["policies"], met: true }, { text: "Beliefs are described", parts: ["approach"], met: false }] } };
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Notes: Approach and beliefs" }));
    expect(document.querySelector(".uk-section mark")?.textContent).toBe("new");
    expect(screen.queryByRole("button", { name: "Use the record" })).toBeNull(); // a suggestion is no proposal of the record
    cleanup();
    open("?view=check");
    expect(await screen.findByText("1 note to look at")).toBeTruthy();
    expect(screen.getByText("Policies are described").closest("li")?.textContent).toContain("Met");
    expect(screen.getByText("Beliefs are described").closest("li")?.textContent).toContain("Points are open");
    fireEvent.click(screen.getByRole("button", { name: "Keep my wording" }));
    await waitFor(() => expect(sent[0]).toEqual({ path: "/api/engagement/desk/reports/r1/notes", body: { version: 4, use: [], keep: ["n1"] } }));
    fireEvent.click(screen.getByRole("button", { name: "Use all suggestions" }));
    await waitFor(() => expect(sent[1]?.body).toEqual({ version: 4, use: ["n1"], keep: [] }));
  });
  it("cuts a text at whole words, the longest first and over a line break", () => {
    expect(splitAtHits("Net zero by\n2030, not zeroes. Zero (a.b)", ["zero", "net zero by 2030", "(a.b)"])).toEqual(["", "Net zero by\n2030", ", not zeroes. ", "Zero", " ", "(a.b)", ""]);
  });
  it("lists the sources and adds a document with its kind and day", async () => {
    documents = { approved_answers: 25, documents: [{ id: "1", name: "Report 2025.pdf", kind: "last_report", day: "2026-04-01", pages: 40, uploaded_by: "ana", from: "report" }, { id: "2", name: "Statement", kind: null, day: "2026-01-01", pages: 3, uploaded_by: "ben", from: "rfp" }] };
    open("?view=sources");
    expect(await screen.findByText("Report 2025.pdf")).toBeTruthy();
    expect(screen.getByText("25 approved answers")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Remove Statement" })).toBeNull();
    fireEvent.change(screen.getByLabelText("Add documents"), { target: { files: [new File(["x"], "Voting policy.pdf")] } });
    expect((screen.getByLabelText<HTMLSelectElement>("What it is")).value).toBe("policy");
    fireEvent.change(screen.getByLabelText(/^Date of the document/), { target: { value: "2026-05-01" } });
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    await waitFor(() => expect(uploads).toEqual(["policy 2026-05-01"]));
  });
  it("adds no word to a list that could not be loaded", async () => {
    words = null;
    open("?view=sources");
    expect(await screen.findByText(/^The list could not be loaded/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Add the word" })).toBeNull();
    words = ["market-leading"];
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    fireEvent.change(await screen.findByLabelText("Word or phrase"), { target: { value: "unique" } });
    fireEvent.click(screen.getByRole("button", { name: "Add the word" }));
    await waitFor(() => expect(sent[0]?.body).toEqual({ words: ["market-leading", "unique"] }));
  });
  it("says when an earlier report is too new to be read for this one", async () => {
    const document = (id: string, day: string) => ({ id, name: `${id}.pdf`, kind: "last_report", day, pages: 1, uploaded_by: "ana", from: "report" });
    documents = { documents: [document("Old", "2026-12-30"), document("New", "2026-12-31")], approved_answers: 0 };
    open("?view=sources");
    expect((await screen.findByRole("cell", { name: /^New.pdf/ })).textContent).toContain("Not read for 2026");
    expect(screen.getByRole("cell", { name: /^Old.pdf/ }).textContent).not.toContain("Not read");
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
    expect(["Voting Policy.pdf", "Report 2025.pdf", "Stewardship statement.docx", "Notes of the round table.docx", "Scan.pdf"].map(kindOfFile)).toEqual(["policy", "last_report", "statement", "activity", "other"]);
    expect([lastName("UK Stewardship Code 2025"), lastName("Old report.pdf")]).toEqual(["2025 answer", "Last answer"]);
    expect([true, false, null].map((signed) => stateText({ state: "approved", open_points: 0, signed }))).toEqual(["Signed", "Approved, not signed", "Approved"]);
  });
});

it("the form of the signature keeps its own text without an answer, and no second line says it again (spec recheck-findings, AC-49)", async () => {
  report = { ...REPORT, state: "approved", open_points: [], approved_by: "ben", approved_at: "2027-03-01T10:00:00Z" };
  signIn("approver");
  open();
  fireEvent.click(await screen.findByRole("button", { name: "Record the signature" }));
  for (const [label, value] of [["Approved by", "The board"], ["On", "2027-03-02"], ["Signed by", "Kim Lee"], ["Role", "Chief Executive"]]) fireEvent.change(screen.getByLabelText(label), { target: { value } });
  answerWrites(/sign$/, never);
  stopClock();
  fireEvent.click(screen.getByRole("button", { name: "Save the signature" }));
  await seconds(30);
  vi.useRealTimers();
  expect(alerts()).toEqual(["No answer yet. It may have been saved. Your text is still here. See the list before you save again."]);
});
