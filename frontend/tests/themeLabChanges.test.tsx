// Theme Lab's tabs Changes and Delivery, against a stubbed server: the quarterly review of a list and the delivery of it.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { HashRouter } from "react-router-dom";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import type { ThemeState } from "../src/pages/theme-builder/themeApi";
import { ChangesTab } from "../src/pages/theme-lab/ChangesTab";
import { DeliveryTab } from "../src/pages/theme-lab/DeliveryTab";
import type { ReviewChange, ReviewView } from "../src/pages/theme-lab/reviewApi";
import { joinText, leaveText, nextQuarter, suggestions, toReadText } from "../src/pages/theme-lab/reviewWords";
import { PanelHost } from "./PanelHost";

HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) { this.setAttribute("open", ""); }; // jsdom has none

const BASE = { version: 1, approved_at: "2026-10-12T09:00:00+00:00", count: 4 };
const theme = (over: Partial<ThemeState> = {}, ratings: Partial<ThemeState["ratings"]> = {}): ThemeState => ({
  taxonomy_id: "t1", version: 1, name: "Electrolyser makers", description: "", status: "approved", activities: [], not_in_theme: [], sources: [], signal_id: null, boxes: 3, boxes_open: 0,
  submitted_by: null, approved_by: "boss", reason: null, run_id: "r1", run_status: "completed", new_filings: 0, next_step: "changes", next_text: "", reviews: "none", open_review: null, last_approved: null,
  build: { state: "idle", started_at: null, error: null, instruction: "" },
  ratings: { rated: 4, unclear: 0, unclear_levels: 0, points_open: 0, clear_open: 0, state: "draft", reason: null, sent_at: null, sent_count: 0, submitted_by: null, ...ratings },
  ...over,
}) as unknown as ThemeState;
const open = (over: Partial<ThemeState> = {}, ratings: Partial<ThemeState["ratings"]> = {}) => theme({ reviews: "open", open_review: { review_id: "q1", name: "Q1 2027", version: 1 }, last_approved: BASE, ...over }, ratings);

const change = (company_id: string, over: Partial<ReviewChange>): ReviewChange => ({
  company_id, name: company_id, change: "level", before: "Low", after: "None", reason: `Why ${company_id}.`, source: null, causes: ["new_report"], suggestion: "keep", automatic: false, answer: null, ...over,
});
const CHANGES = [
  change("A", { change: "leaves", before: "Low", after: "None", suggestion: "keep" }), change("B", { change: "level", before: "Medium", after: "High", suggestion: "accept", causes: ["same_report"] }),
  change("D", { change: "joins", before: "None", after: "Medium", suggestion: "accept" }), change("E", { change: "joins", before: "None", after: "Low", suggestion: "accept" }),
  change("F", { change: "leaves", before: "Low", after: "not_in_index", suggestion: "accept", automatic: true, answer: "accept", causes: ["left_index"] }),
];
const review = (over: Partial<ReviewView> = {}): ReviewView => ({
  review_id: "q1", name: "Q1 2027", version: 1, state: "open", cut_off: null, due: null, started_at: "2026-12-30T10:00:00Z", approved_at: null, companies: null, leave_rule: "second", started_by: "ana",
  base: BASE, changes: CHANGES, members: [],
  summary: { before: 4, joins: { accepted: 0, open: 2 }, leaves: { accepted: 1, open: 1 }, levels: { accepted: 0, open: 1 }, after: 4, unchanged: 1, waiting: 0, to_read: null },
  ...over,
}) as unknown as ReviewView;

class Refused { constructor(readonly status: number, readonly detail: string) {} }
type Handler = unknown | ((body: never) => unknown);
let answers: Record<string, Handler>;
let calls: { what: string; body: unknown }[];
const T = "/api/theme-builder/themes/t1/1";

beforeEach(() => {
  calls = [];
  answers = {};
  setMe({ user_id: "ana", display_name: "Ana", role: "analyst" } as never);
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(new URL(String(input), "http://localhost:8000"), init);
    const what = `${request.method} ${new URL(request.url).pathname}`;
    const text = request.method === "GET" ? "" : await request.text();
    const body = text.startsWith("{") ? JSON.parse(text) : undefined;
    if (request.method !== "GET") calls.push({ what, body });
    const answer = answers[what];
    const value = await (typeof answer === "function" ? answer(body) : answer);
    if (value === undefined) return Response.json({ detail: `no answer for ${what}` }, { status: 404 });
    if (value instanceof Refused) return Response.json({ detail: value.detail }, { status: value.status });
    return Response.json(value);
  });
});
afterEach(() => { cleanup(); setMe(null); vi.unstubAllGlobals(); window.location.hash = ""; });

const show = (page: React.ReactNode) =>
  render(<HashRouter><QueryClientProvider client={createQueryClient()}><PanelHost>{page}</PanelHost></QueryClientProvider></HashRouter>);
const rowOf = (name: string) => screen.getByRole("button", { name }).closest("tr") as HTMLElement;

describe("the words of a review", () => {
  it("names the quarter after the last approval (AC-116)", () => {
    expect(nextQuarter("2026-10-12T09:00:00+00:00")).toBe("Q1 2027");
    expect(nextQuarter("2026-02-01T00:00:00Z")).toBe("Q2 2026");
  });
  it("lets the verb agree with the number", () => {
    expect([joinText(2), joinText(1), leaveText(2), leaveText(1)]).toEqual(["+2 join", "+1 joins", "−2 leave", "−1 leaves"]);
  });
  it("says what is read again, and with the same report only if there is one", () => {
    expect(toReadText({ new_filings: 512, new_companies: 8, again: 0, all: 1251 })).toBe("520 of 1,251 companies are read again: 512 with a new report, 8 without a result.");
    expect(toReadText({ new_filings: 1, new_companies: 1, again: 731, all: 1251 })).toBe("733 of 1,251 companies are read again: 1 with a new report, 1 without a result, 731 with the same report.");
    expect(toReadText({ new_filings: 0, new_companies: 0, again: 0, all: 5 })).toBe("Every company has a result for this review.");
  });
  it("suggests only what is undecided and has a suggestion", () => {
    expect(suggestions(CHANGES)).toEqual({ A: "keep", B: "accept", D: "accept", E: "accept" });
  });
});

describe("Changes", () => {
  it("says there is nothing to compare with before the second delivery (AC-114)", () => {
    show(<ChangesTab theme={theme()} />);
    expect(screen.getByText("There is no approved list to compare with yet. It starts with the second delivery.")).toBeTruthy();
  });

  it("starts a review with the name of the next quarter (AC-115, AC-116)", async () => {
    answers[`GET ${T}/reviews`] = [];
    answers[`POST ${T}/reviews`] = review();
    show(<ChangesTab theme={theme({ reviews: "can_start", last_approved: BASE })} />);
    expect(await screen.findByText("It compares with the list approved on 12 Oct 2026 (4 companies).")).toBeTruthy();
    expect((screen.getByLabelText("Name") as HTMLInputElement).value).toBe("Q1 2027");
    fireEvent.click(screen.getByRole("button", { name: "Start review" }));
    await waitFor(() => expect(calls).toEqual([{ what: `POST ${T}/reviews`, body: { name: "Q1 2027", cut_off: null, due: null, leave_rule: "second" } }]));
  });

  it("shows what needs a decision, with the numbers of the list (AC-117)", async () => {
    answers[`GET ${T}/reviews/q1`] = review();
    show(<ChangesTab theme={open()} />);
    expect(await screen.findByText("4 changes need your decision before you can submit the list.")).toBeTruthy();
    const a = within(rowOf("A"));
    for (const text of ["Leaves", "Minor", "None", "New report", "Keep for now"]) expect(a.getByText(text)).toBeTruthy();
    const numbers = within(screen.getByRole("group", { name: "What changes in the list" }));
    expect(numbers.getAllByText("4")).toHaveLength(2);
    expect(numbers.getByText("+2 join")).toBeTruthy();
    expect(numbers.getByText("−2 leave")).toBeTruthy();
    expect(within(rowOf("F")).getByText("Leaves by itself")).toBeTruthy();
    expect(within(rowOf("F")).queryByRole("button", { name: /Accept/ })).toBeNull();
  });

  it("accepts the suggestions and takes a decision back (AC-118)", async () => {
    answers[`GET ${T}/reviews/q1`] = review();
    answers[`POST ${T}/reviews/q1/decide`] = review();
    show(<ChangesTab theme={open()} />);
    fireEvent.click(await screen.findByRole("button", { name: "Accept suggestions" }));
    await waitFor(() => expect(calls[0]).toEqual({ what: `POST ${T}/reviews/q1/decide`, body: { answers: { A: "keep", B: "accept", D: "accept", E: "accept" } } }));
  });

  it("shows a decided change with its word and an Undo (AC-118)", async () => {
    const decided = CHANGES.map((c) => (c.company_id === "A" ? { ...c, answer: "keep" as const } : c.company_id === "B" ? { ...c, answer: "accept" as const } : c));
    answers[`GET ${T}/reviews/q1`] = review({ changes: decided, summary: { ...review().summary, leaves: { accepted: 1, open: 1 }, levels: { accepted: 1, open: 0 } } });
    answers[`POST ${T}/reviews/q1/decide`] = review();
    show(<ChangesTab theme={open()} />);
    expect(await screen.findByText("Kept as before")).toBeTruthy();
    expect(within(rowOf("B")).getByText("Accepted")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Undo for A" }));
    await waitFor(() => expect(calls[0].body).toEqual({ answers: { A: null } }));
  });

  it("calls the other way of a join Leave out (AC-121)", async () => {
    answers[`GET ${T}/reviews/q1`] = review();
    answers[`POST ${T}/reviews/q1/decide`] = review();
    show(<ChangesTab theme={open()} />);
    await screen.findByText("4 changes need your decision before you can submit the list.");
    fireEvent.click(within(rowOf("D")).getByRole("button", { name: "Leave out: D" }));
    await waitFor(() => expect(calls[0].body).toEqual({ answers: { D: "keep" } }));
    expect(within(rowOf("A")).getByRole("button", { name: "Keep as before: A" })).toBeTruthy();
  });

  it("says how many companies are read again, and where to start it (AC-122)", async () => {
    answers[`GET ${T}/reviews/q1`] = review({ summary: { ...review().summary, to_read: { new_filings: 1, new_companies: 1, again: 0, all: 5 } } });
    show(<ChangesTab theme={open()} />);
    expect(await screen.findByText(/2 of 5 companies are read again: 1 with a new report, 1 without a result\./)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Go to Search" }).getAttribute("href")).toBe("#/rdLab/search/t1/1/search");
  });

  it("cancels a review only after a question (AC-123)", async () => {
    answers[`GET ${T}/reviews/q1`] = review();
    answers[`POST ${T}/reviews/q1/cancel`] = review({ state: "cancelled" });
    show(<ChangesTab theme={open()} />);
    fireEvent.click(await screen.findByRole("button", { name: "Cancel review" }));
    expect(calls).toEqual([]);
    expect(screen.getByText("The approved list counts again, and your decisions here are lost.")).toBeTruthy();
    fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Cancel review" }));
    await waitFor(() => expect(calls[0].what).toBe(`POST ${T}/reviews/q1/cancel`));
  });

  it("shows an approved review without a button to decide (AC-124)", async () => {
    const done = CHANGES.map((c) => ({ ...c, answer: "accept" as const }));
    answers[`GET ${T}/reviews`] = [{ review_id: "q1", name: "Q1 2027", version: 1, state: "approved", cut_off: null, due: null, started_at: "2026-12-30T10:00:00Z", approved_at: "2027-01-05T10:00:00Z", companies: 4 }];
    answers[`GET ${T}/reviews/q1`] = review({ state: "approved", changes: done });
    show(<ChangesTab theme={theme({ reviews: "can_start", last_approved: BASE })} />);
    expect(await screen.findByRole("heading", { name: "Q1 2027" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Accept/ })).toBeNull();
    expect(screen.getByRole("button", { name: "Start next review" })).toBeTruthy();
  });

  it("saves the delivery date once, when the field is left (recheck-findings AC-37)", async () => {
    answers[`GET ${T}/reviews/q1`] = review({ due: "2027-02-01" });
    answers[`PUT ${T}/reviews/q1`] = review({ due: "2027-03-01" });
    show(<ChangesTab theme={open()} />);
    const field = await screen.findByLabelText<HTMLInputElement>("Delivery");
    expect(field.value).toBe("1 Feb 2027");
    for (let n = 1; n <= "1 Mar 2027".length; n++) fireEvent.change(field, { target: { value: "1 Mar 2027".slice(0, n) } });
    expect(calls).toEqual([]);
    fireEvent.keyDown(field, { key: "Enter" });
    fireEvent.blur(field);
    await waitFor(() => expect(calls).toEqual([{ what: `PUT ${T}/reviews/q1`, body: { due: "2027-03-01" } }]));
  });

  it("saves an emptied date as none, and no text that is no day (recheck-findings AC-38)", async () => {
    answers[`GET ${T}/reviews/q1`] = review({ due: "2027-02-01" });
    answers[`PUT ${T}/reviews/q1`] = () => { answers[`GET ${T}/reviews/q1`] = review(); return review(); };
    show(<ChangesTab theme={open()} />);
    const field = await screen.findByLabelText<HTMLInputElement>("Delivery");
    fireEvent.change(field, { target: { value: "" } });
    fireEvent.blur(field);
    await waitFor(() => expect(calls).toEqual([{ what: `PUT ${T}/reviews/q1`, body: { due: null } }]));
    fireEvent.focus(field);
    fireEvent.change(field, { target: { value: "soon" } });
    fireEvent.blur(field);
    expect(await screen.findByText("Write the date as 31 Dec 2026.")).toBeTruthy();
    expect(field.value).toBe("soon");
    expect(calls).toHaveLength(1);
  });

  it("sends a review of another version to its own page", () => {
    show(<ChangesTab theme={theme({ version: 1, reviews: "open", open_review: { review_id: "q1", name: "Q1 2027", version: 2 } })} />);
    expect(screen.getByText(/works on version 2/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open it" }).getAttribute("href")).toBe("#/rdLab/search/t1/2/changes");
  });
});

describe("Delivery", () => {
  const rating = (company_id: string, over = {}) => ({ company_id, name: company_id, rating: "Medium", decision: "belongs", rationale: "", links: null, activity: "", activity_id: "", confidence: 1, rated_at: "", run_id: "r1", kept: false, left_out_by_link: false, ...over });
  const quarter = { review_id: "q1", name: "Q1 2027", version: 1, state: "approved", cut_off: null, due: "2027-01-15", started_at: "2026-12-30T10:00:00Z", approved_at: "2027-01-05T10:00:00Z", companies: 4 };

  beforeEach(() => {
    answers[`GET ${T}/ratings`] = [rating("A"), rating("B")];
    answers[`GET ${T}/reviews`] = [];
  });

  it("cannot submit while something is open, and says what, with a way to it (AC-126)", async () => {
    const draft = open({}, { unclear: 1, unclear_levels: 0, clear_open: 4, points_open: 1 } as never);
    answers[`GET ${T}/reviews/q1`] = review();
    show(<DeliveryTab theme={draft} onSendUniverse={() => undefined} />);
    expect(await screen.findByText("1 point to review")).toBeTruthy();
    expect(screen.getByText("4 clear results to approve")).toBeTruthy();
    expect(screen.getByText("4 changes to decide")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Submit list" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getAllByRole("link", { name: "Go to Review" })[0].getAttribute("href")).toBe("#/rdLab/search/t1/1/review");
    expect(screen.getByText("Preview. You can export it after the list is approved.")).toBeTruthy();
  });

  it("submits a list with nothing open", async () => {
    answers[`POST ${T}/ratings-submit`] = {};
    show(<DeliveryTab theme={theme()} onSendUniverse={() => undefined} />);
    fireEvent.click(await screen.findByRole("button", { name: "Submit list" }));
    await waitFor(() => expect(calls[0].what).toBe(`POST ${T}/ratings-submit`));
  });

  it("does not let the person who submitted approve their own list (AC-131)", async () => {
    show(<DeliveryTab theme={theme({}, { state: "in_review", submitted_by: "ana", submission: "s1" })} onSendUniverse={() => undefined} />);
    expect(await screen.findByRole("button", { name: "Take back" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Hold to approve list" })).toBeNull();
    expect(screen.getByText(/You cannot approve your own ratings/)).toBeTruthy();
  });

  it("lists the quarters, newest first, and the list of one (AC-128, AC-129)", async () => {
    answers[`GET ${T}/reviews`] = [quarter];
    answers[`GET ${T}/reviews/q1`] = review({ state: "approved", members: [
      { company_id: "A", name: "A", status: "kept", rating: "Low", reason: "" }, { company_id: "B", name: "B", status: "level", rating: "High", reason: "" }, { company_id: "C", name: "C", status: "stays", rating: "Medium", reason: "" },
      { company_id: "D", name: "D", status: "joins", rating: "Medium", reason: "" }, { company_id: "F", name: "F", status: "leaves", rating: "not_in_index", reason: "" },
    ] });
    show(<DeliveryTab theme={theme({ ratings: { state: "approved" } as never, reviews: "can_start", last_approved: BASE })} onSendUniverse={() => undefined} />);
    const row = (await screen.findByText("Q1 2027")).closest("tr") as HTMLElement;
    for (const text of ["Approved", "4", "15 Jan 2027"]) expect(within(row).getByText(text)).toBeTruthy();
    fireEvent.click(within(row).getByRole("button", { name: "See list of Q1 2027" }));
    const list = await screen.findByRole("table", { name: "List of Q1 2027" });
    expect(within(list).getAllByRole("row").slice(1).map((r) => r.children[1].textContent)).toEqual(["Stays, kept", "Stays, new level", "Stays", "Joins", "Leaves"]);
  });

  // The delivery tests that stood on the old page of the ratings (Submit ratings, Approve ratings, Export CSV): the same flows, in the tab Delivery.
  const hold = async (name: string) => { const b = await screen.findByRole("button", { name }); fireEvent.click(b); fireEvent.click(b); }; // a click that is no hand asks once more
  const sentTo = (what: string) => waitFor(() => { const call = calls.find((c) => c.what === what); expect(call, `${what} in ${JSON.stringify(calls)}`).toBeTruthy(); return call!.body; });
  const inReview = (over = {}) => theme({}, { state: "in_review", submitted_by: "ana", submission: "s1", ...over });

  it("lets a second person approve with a hold, and send the list back with a reason (AC-131)", async () => {
    setMe({ user_id: "bo", display_name: "Bo", role: "approver" } as never);
    answers[`POST ${T}/ratings-approve`] = {};
    answers[`POST ${T}/ratings-send-back`] = {};
    show(<DeliveryTab theme={inReview()} onSendUniverse={() => undefined} />);
    expect(screen.queryByRole("button", { name: "Take back" })).toBeNull();
    await hold("Hold to approve list");
    expect(await sentTo(`POST ${T}/ratings-approve`)).toEqual({ submission: "s1" });
    fireEvent.click(await screen.findByRole("button", { name: "Send back" }));
    fireEvent.change(screen.getByLabelText("What has to change?"), { target: { value: "Check Beta" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Send back" }).at(-1)!);
    expect(await sentTo(`POST ${T}/ratings-send-back`)).toMatchObject({ reason: "Check Beta" });
  });

  it("lets the dev sign-in approve its own list: no second person is asked for", async () => {
    setMe({ user_id: "dev", display_name: "dev", role: "approver", approves_own: true } as never);
    answers[`POST ${T}/ratings-approve`] = {};
    show(<DeliveryTab theme={inReview({ submitted_by: "dev" })} onSendUniverse={() => undefined} />);
    expect(await screen.findByRole("button", { name: "Take back" })).toBeTruthy();
    expect(screen.queryByText(/another approver|A second person has to approve/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Send back" })).toBeNull();
    await hold("Hold to approve list");
    expect(await sentTo(`POST ${T}/ratings-approve`)).toEqual({ submission: "s1" });
  });

  it("says why an approval was refused because the list was submitted again", async () => {
    setMe({ user_id: "bo", display_name: "Bo", role: "approver" } as never);
    answers[`POST ${T}/ratings-approve`] = new Refused(409, "It was changed and submitted again since you opened it. Check what is new, then decide.");
    show(<DeliveryTab theme={inReview()} onSendUniverse={() => undefined} />);
    await hold("Hold to approve list");
    expect(await screen.findByText(/submitted again since you opened it/)).toBeTruthy();
  });

  it("exports an approved list for the audience chosen, and sends it to the project Themes", async () => {
    answers[`POST ${T}/export`] = { csv: "name\nBeta", rows: [{}, {}], redacted_count: 1 };
    answers[`POST ${T}/send`] = {};
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => undefined }));
    show(<DeliveryTab theme={theme({}, { state: "approved" })} onSendUniverse={() => undefined} />);
    fireEvent.change(await screen.findByLabelText("Export for"), { target: { value: "internal" } });
    fireEvent.click(screen.getByRole("button", { name: "Export CSV" }));
    expect(await screen.findByText(/Exported: 2 companies, 1 rating left out/)).toBeTruthy();
    expect(await sentTo(`POST ${T}/export`)).toEqual({ audience: "internal" });
    fireEvent.click(screen.getByRole("button", { name: "Send to project Themes" }));
    fireEvent.click(await screen.findByRole("button", { name: "Send" }));
    await sentTo(`POST ${T}/send`);
  });

  it("offers the exposed companies as a universe: None, undecided and unclear left out, and says so (AC-76, AC-77, AC-80)", async () => {
    answers[`GET ${T}/ratings`] = [rating("a", { name: "Alpha", rating: "High" }), rating("m", { name: "Mu" }), rating("n", { name: "Nu", rating: "None" }), rating("o", { name: "Omicron", decision: "open" })];
    show(<DeliveryTab theme={theme()} onSendUniverse={() => undefined} />);
    fireEvent.click(await screen.findByRole("button", { name: "Save or send" }));
    expect(screen.getByText("1 company still waits for a decision and is left out.")).toBeTruthy();
    expect(await screen.findByText("These ratings are not approved yet.")).toBeTruthy();
    expect(["High exposure", "Medium exposure", "Low exposure"].map((l) => (screen.getByLabelText(new RegExp(l)) as HTMLInputElement).checked)).toEqual([true, true, true]);
    expect((screen.getByLabelText("Name of the universe") as HTMLInputElement).value).toBe("Electrolyser makers, version 1");
  });

  it.each([
    ["points to review", { unclear: 1, points_open: 1 }, {}],
    ["clear results to approve", { clear_open: 3 }, {}],
    ["changes to decide", {}, { review: true }],
  ])("keeps Submit list off for %s alone (AC-126)", async (_, ratings, extra) => {
    answers[`GET ${T}/reviews/q1`] = review();
    const t = extra.review ? open({}, ratings as never) : theme({}, ratings as never);
    show(<DeliveryTab theme={t} onSendUniverse={() => undefined} />);
    expect((await screen.findByRole("button", { name: "Submit list" }) as HTMLButtonElement).disabled).toBe(true);
    cleanup();
    answers[`GET ${T}/reviews/q1`] = review({ changes: [] });
    show(<DeliveryTab theme={theme()} onSendUniverse={() => undefined} />);
    expect((await screen.findByRole("button", { name: "Submit list" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("offers Take back only to the person who submitted the list", async () => {
    setMe({ user_id: "cy", display_name: "Cy", role: "analyst" } as never);
    show(<DeliveryTab theme={inReview()} onSendUniverse={() => undefined} />);
    await screen.findByText(/Another person submitted/);
    expect(screen.queryByRole("button", { name: "Take back" })).toBeNull();
  });

  it("stands on the page of Search & Results, with its head, like the other tabs", async () => {
    answers[`GET ${T}/ratings`] = [];
    show(<DeliveryTab theme={theme()} onSendUniverse={() => undefined} />);
    expect(await screen.findByRole("heading", { level: 1, name: "Search & Results" })).toBeTruthy();
    expect(screen.getByText("Electrolyser makers")).toBeTruthy();
    cleanup();
    show(<ChangesTab theme={open()} />);
    expect(await screen.findByRole("heading", { level: 1, name: "Search & Results" })).toBeTruthy();
  });

  it("says the run is not finished only while a run is open", async () => {
    show(<DeliveryTab theme={theme({}, { unclear: 2, points_open: 2 } as never)} onSendUniverse={() => undefined} />);
    await screen.findByText("2 points to review");
    expect(screen.queryByText(/The run is not finished/)).toBeNull();
    cleanup();
    show(<DeliveryTab theme={theme({ run_status: "running" })} onSendUniverse={() => undefined} />);
    expect(await screen.findByText(/The run is not finished/)).toBeTruthy();
  });

  it("keeps the first list in the table of quarters, with its members (clarification of AC-129)", async () => {
    answers[`GET ${T}/reviews`] = [quarter];
    answers[`GET ${T}/first-lists`] = [{ version: 1, approved_at: "2026-10-12T09:00:00+00:00", count: 4, members: [{ company_id: "A", name: "Alpha", status: "stays", rating: "Low", reason: "Small stacks." }] }];
    show(<DeliveryTab theme={theme({ reviews: "can_start", last_approved: BASE }, { state: "approved" })} onSendUniverse={() => undefined} />);
    const row = (await screen.findByText("First list")).closest("tr") as HTMLElement;
    for (const text of ["–", "Approved 12 Oct 2026", "4"]) expect(within(row).getByText(text)).toBeTruthy();
    expect(within(row.parentElement as HTMLElement).getAllByRole("row").map((r) => r.querySelector("td")!.textContent)).toEqual(["Q1 2027", "First list"]);
    fireEvent.click(within(row).getByRole("button", { name: "See the first list" }));
    const list = await screen.findByRole("table", { name: "List of First list" });
    expect(within(list).getByText("Alpha")).toBeTruthy();
  });

  it("is one row, This list, for a theme without a review", async () => {
    show(<DeliveryTab theme={theme()} onSendUniverse={() => undefined} />);
    const row = (await screen.findByText("This list")).closest("tr") as HTMLElement;
    expect(within(row).getByText("Not submitted yet")).toBeTruthy();
  });
});
