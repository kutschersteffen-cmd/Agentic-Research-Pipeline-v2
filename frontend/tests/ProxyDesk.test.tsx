// Proxy Desk (spec proxy-desk, slice 2): Verify research and Corrections, against a mocked API.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import { createQueryClient } from "../src/lib/queryClient";
import * as reviewer from "../src/lib/reviewer";
import { ProxyBeacon } from "../src/features/stewardiq/proxybeacon/ProxyBeacon";
import { checkReason, factName, factText, itemFacts, mainReason, reviewsApi, subjectName, type Correction, type RatingIn, type Reviews, type VoteRating } from "../src/features/stewardiq/proxybeacon/reviews";
import { policiesApi } from "../src/features/stewardiq/proxybeacon/policies";
import { votesApi, type MeetingDetail, type MeetingFact, type MeetingItem, type Recommendation, type TraceEntry } from "../src/features/stewardiq/proxybeacon/votes";
import { WithPanel } from "./panelHarness";

const trace = (over: Partial<TraceEntry>): TraceEntry => ({ issue_id: "board.attendance", outcome: "passed", reason: "", fact_ids: [], ...over }) as TraceEntry;
const rec = (n: number, over: Partial<Recommendation> = {}): Recommendation => ({
  rec_id: `R${n}`, item_id: `M1-${n}`, meeting_id: "M1", policy_version: 1, item_kind: "director_election", director_name: null, policy_direction: "for", final_direction: "for",
  status: "evaluated", trace: [], evaluated_by: "analyst1", override_by: null, override_reason: null, approved_by: null, approved_at: null,
  created_at: "2025-05-01T00:00:00Z", updated_at: "2025-05-01T00:00:00Z", ...over,
});
const item = (n: number, description: string, recommendation: Recommendation | null, over: Partial<MeetingItem> = {}): MeetingItem => ({
  item_id: `M1-${n}`, item_number: String(n), description, kind: "director_election", director_name: null, management_recommendation: "for", recommendation, filed_votes: [], ...over,
});
const fact = (over: Partial<MeetingFact> = {}): MeetingFact => ({
  fact_id: "F1", meeting_id: "M1", director_name: "Anna Berg", fact_key: "attendance_pct", value_num: 70, value_bool: null, value_text: null, fiscal_period: null, document_id: "D1",
  page: 2, quote: "attended 70% of meetings", grounded: true, source: "model", created_by: "arp", created_at: "2025-05-01T00:00:00Z", benchmark: null, ...over,
}) as MeetingFact;
const MISSING = trace({ issue_id: "pay.quantum", outcome: "missing", reason: "ceo_pay_peer_percentile, tsr_gap_pct, severance_multiple, single_trigger, targets_disclosed is missing" });
const MEETING = {
  meeting_id: "M1", company_id: "TC1", company_uuid: null, company_name: "Test Corp", isin: null, meeting_date: "2025-05-14T00:00:00Z", meeting_type: "annual", frozen_at: null,
  record_date: null, cutoff_at: null, market_tz: null, ready_by: null, facts: [fact()],
  items: [
    item(1, "Elect Anna Berg", rec(1, { policy_direction: "against", trace: [trace({ outcome: "fired", reason: "attendance_pct 70 is below 75", fact_ids: ["F1"] })] }), { director_name: "Anna Berg" }),
    item(2, "Advisory vote on pay", rec(2, { policy_direction: "refer", trace: [MISSING] })),
    item(3, "Report on pay gaps", null),
  ],
} as MeetingDetail;
const ANALYST = { user_id: "analyst1", name: "analyst1", role: "analyst" as const };
const VIEWER = { user_id: "viewer1", name: "viewer1", role: "viewer" as const };
const rating = (over: Partial<VoteRating> = {}): VoteRating => ({ direction: "against", confirmed: true, cause: null, reason: null, by: "analyst1", at: "2025-05-02T00:00:00Z", history: [], ...over }) as VoteRating;
const correction = (over: Partial<Correction> = {}): Correction => ({
  item_id: "M1-1", meeting_id: "M1", company_name: "Test Corp", meeting_date: "2025-05-14T00:00:00Z", description: "Elect Anna Berg", policy_direction: "against", now: "for", direction: "for",
  cause: "fact_wrong", reason: "The filing says 96 percent.", fact_key: "attendance_pct", fact_id: "F1", director_name: "Anna Berg", rule_id: null, by: "analyst1", at: "2025-05-02T00:00:00Z",
  status: "new", would_change: 2, changes: [{ item_id: "M2-1", description: "Elect Bo Lind", company_name: "Other Co", from: "against", to: "for" }], ...over,
}) as Correction;

function Where() {
  const l = useLocation();
  return <output aria-label="address">{l.pathname + l.search}</output>;
}
function mount({ sub, search = "", as = ANALYST as typeof ANALYST | typeof VIEWER, reviews = {} as Partial<Reviews>, meeting = MEETING }: { sub?: string; search?: string; as?: typeof ANALYST | typeof VIEWER; reviews?: Partial<Reviews>; meeting?: MeetingDetail } = {}) {
  vi.spyOn(reviewer, "useMe").mockReturnValue(as);
  vi.spyOn(votesApi, "meeting").mockResolvedValue(meeting);
  vi.spyOn(votesApi, "gaps").mockResolvedValue({ meeting_id: "M1", status: null, started_by: null, queued_at: null, finished_at: null, error: null, results: [], documents: [] });
  if (!vi.isMockFunction(votesApi.analysis)) vi.spyOn(votesApi, "analysis").mockResolvedValue({ item_id: "M1-1", status: null, started_by: null, queued_at: null, finished_at: null, error: null, model: null, answers: [] });
  vi.spyOn(votesApi, "document").mockResolvedValue({ document_id: "D1", title: "Test Corp proxy statement", form: "DEF 14A", filed_at: null, source_url: "https://sec.test/d1", text: "" });
  const state = { ratings: {}, fact_checks: {}, others: {}, ...reviews } as Reviews;
  vi.spyOn(reviewsApi, "reviews").mockImplementation(() => Promise.resolve(structuredClone(state)));
  if (!vi.isMockFunction(reviewsApi.corrections)) vi.spyOn(reviewsApi, "corrections").mockResolvedValue([]);
  if (!vi.isMockFunction(reviewsApi.original)) vi.spyOn(reviewsApi, "original").mockResolvedValue("<html><body><a id='page-1'></a><mark id='quote'>70%</mark><a id='page-2'></a></body></html>");
  const Desk = () => { const l = useLocation(); return <ProxyBeacon sub={sub} search={l.search} />; };
  render(<QueryClientProvider client={createQueryClient()}><MemoryRouter initialEntries={[`/proxybeacon${sub ? `/${sub}` : ""}${search}`]}><WithPanel><Desk /></WithPanel><Where /></MemoryRouter></QueryClientProvider>);
  return state;
}
const OPEN = "?meeting=M1";
const middle = () => screen.findByRole("region", { name: "Item" });
const click = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
beforeEach(() => localStorage.clear());
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("Words", () => {
  it("shows facts, rules and reasons without their keys", () => {
    expect(factText(fact({ value_num: null, value_bool: true }))).toBe("Yes");
    expect(factText(fact({ fact_key: "audit_fees", value_num: 1250000 }))).toBe("USD 1,250,000");
    expect(factText(fact({ value_num: null, value_text: "audit_chair, nominating_member" }))).toBe("audit chair, nominating member");
    expect(factName("some_new_key")).toBe("Some new key");
    expect(checkReason(MISSING)).toContain("Missing: CEO pay compared with peers, ");
    expect(mainReason(rec(2, { policy_direction: "refer", trace: [MISSING] }))).toBe("Missing research: CEO pay compared with peers, Shareholder return compared with peers and 3 more");
    expect(checkReason(trace({ reason: "contested_election false differs from true" }))).toBe("Contested election: No");
    expect(mainReason(rec(2))).toBe("");
    expect(subjectName({ cause: "rule_misfit", rule_id: "board.attendance", fact_key: null })).toBe("Attendance");
  });
});

describe("Facts of an item", () => {
  it("shows a company fact no check read on the item it is about", () => {
    const [ratio, dissent, board] = ["non_audit_fees", "prior_say_on_pay_support_pct", "board_independence_pct"].map((fact_key) => fact({ fact_id: fact_key, fact_key, director_name: null }));
    const of = (kind: string) => itemFacts({ ...MEETING, facts: [ratio, dissent, board] }, item(9, "x", null, { kind })).map((f) => f.fact_id);
    expect([of("auditor_ratification"), of("say_on_pay"), of("director_election"), of("other")]).toEqual([["non_audit_fees"], ["prior_say_on_pay_support_pct"], ["board_independence_pct"], []]);
  });
});

describe("Meetings", () => {
  const M = { meeting_id: "M1", company_name: "Test Corp", meeting_date: "2025-05-14T00:00:00Z", items: 3, for_items: 0, against_items: 1, abstain_items: 0, refer_items: 1, rated: 1 };

  it("says what the house policy decides and opens a meeting", async () => {
    vi.spyOn(reviewsApi, "meetings").mockResolvedValue({ meetings: [M, { ...M, meeting_id: "M2", company_name: null, meeting_date: null, rated: 3 }], total_meetings: 9988 });
    mount();
    expect(await screen.findByText("Argus finished the research for 2 meetings with 6 items. The house policy decides 2, 2 need an analyst.")).toBeTruthy();
    expect(screen.getByText(/We voted at 9,988 meetings/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Open M2" })).toBeTruthy();
    click("Check Test Corp");
    expect(screen.getByLabelText("address").textContent).toBe("/proxybeacon?meeting=M1");
    expect(await middle()).toBeTruthy();
    click("All meetings");
    expect(screen.getByLabelText("address").textContent).toBe("/proxybeacon");
  });

  it("searches a long list of meetings", async () => {
    vi.spyOn(reviewsApi, "meetings").mockResolvedValue({ meetings: Array.from({ length: 11 }, (_, n) => ({ ...M, meeting_id: `M${n}`, company_name: `Company ${n}` })), total_meetings: 11 });
    mount();
    fireEvent.change(await screen.findByRole("searchbox", { name: "Search meetings" }), { target: { value: "company 10" } });
    expect(screen.getByText("1 of 11")).toBeTruthy();
    expect(screen.getAllByRole("button", { name: /^Check Company/ })).toHaveLength(1);
  });

  it("explains an empty desk and offers to load again after an error", async () => {
    const meetings = vi.spyOn(reviewsApi, "meetings").mockRejectedValue(new Error("down"));
    mount();
    expect(await screen.findByText("The meetings could not be loaded.", undefined, { timeout: 5000 })).toBeTruthy();
    meetings.mockResolvedValue({ meetings: [], total_meetings: 0 });
    click("Try again");
    expect(await screen.findByText("No finished research yet.")).toBeTruthy();
  });
});

describe("Load research", () => { // AC-73
  const FREE = [{ meeting_id: "M1", company_name: "Test Corp", meeting_date: "2025-05-14T00:00:00Z", items: 3 }];
  const RESULT = { document_id: "D1", title: "Test Corp DEF 14A", filed_at: "2025-03-01", facts_stored: 12, grounded: 11 };
  beforeEach(() => { vi.spyOn(reviewsApi, "meetings").mockResolvedValue({ meetings: [], total_meetings: 0 }); });

  it("loads the research of a meeting and opens it", async () => {
    const find = vi.spyOn(reviewsApi, "loadable").mockResolvedValue(FREE);
    const load = vi.spyOn(reviewsApi, "load").mockRejectedValueOnce(new Error("404: No DEF 14A on EDGAR for Test Corp before 2025-05-14")).mockResolvedValueOnce({ ...RESULT, facts_stored: 0 }).mockResolvedValue(RESULT);
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Load research for a meeting" }));
    fireEvent.change(await screen.findByLabelText("Company"), { target: { value: "test" } });
    await waitFor(() => expect(find).toHaveBeenLastCalledWith("test"));
    fireEvent.click(await screen.findByRole("button", { name: "Load Test Corp, 14 May 2025" }));
    expect(await screen.findByText("No DEF 14A on EDGAR for Test Corp before 2025-05-14")).toBeTruthy();
    click("Load Test Corp, 14 May 2025");
    expect(await screen.findByText("No facts were found in “Test Corp DEF 14A”.")).toBeTruthy();
    expect(screen.getByLabelText("address").textContent).toBe("/proxybeacon");
    click("Load Test Corp, 14 May 2025");
    expect(await middle()).toBeTruthy();
    expect(screen.getByLabelText("address").textContent).toBe("/proxybeacon?meeting=M1");
    expect(load.mock.calls[2][0]).toBe("M1");
  });

  it("says which meetings can be loaded, and a viewer has no button", async () => {
    vi.spyOn(reviewsApi, "loadable").mockResolvedValue([]);
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Load research for a meeting" }));
    expect(await screen.findByText(/^No meeting to load/)).toBeTruthy();
    cleanup();
    mount({ as: VIEWER });
    expect(await screen.findByText("No finished research yet.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Load research for a meeting" })).toBeNull();
  });
});

describe("Verify research", () => {
  it("has no way to cast or approve a vote", async () => { // AC-37
    mount({ search: OPEN });
    await middle();
    expect(screen.queryByRole("button", { name: /approve|cast|freeze|submit/i })).toBeNull();
  });

  it("shows the research, the sources of a recommendation and what the policy checked", async () => {
    mount({ search: OPEN, reviews: { others: { "M1-1": { own: "for", earlier: { "2023": "for", "2024": "against" }, providers: { "Provider A": "against" } } } } as never });
    const main = await middle();
    expect(within(main).getAllByRole("heading").map((h) => h.textContent)).toEqual(["Elect Anna Berg", "Research", "Recommendation", "What the house policy checked", "Analysis", "Your rating"]);
    expect(within(main).getByText("Provider A")).toBeTruthy();
    expect(within(main).getByText("Cast in the voting platform. 2024: Against, 2023: For")).toBeTruthy();
    expect(within(main).getByText("Meeting attendance 70 is below 75")).toBeTruthy();
    const frame = await screen.findByTitle("Original filing");
    expect(frame.getAttribute("sandbox")).toBe("allow-same-origin"); // nothing in the filing may run
    expect(screen.getByRole("link", { name: "Open the source on the internet" }).getAttribute("href")).toBe("https://sec.test/d1");
  });

  it("brings a chosen item into view when it stands below the agenda, and not on opening the meeting", async () => {
    const show = vi.fn();
    Element.prototype.scrollIntoView = show;
    mount({ search: OPEN });
    await middle();
    const shown = () => show.mock.contexts.filter((e) => (e as Element).className === "pd-main").length;
    expect(shown()).toBe(0);
    fireEvent.click(within(screen.getByRole("region", { name: "Agenda" })).getByRole("button", { name: /Advisory vote on pay/ }));
    await waitFor(() => expect(shown()).toBe(1));
  });

  it("searches a long agenda, and Next still goes to the next item of the whole agenda", async () => {
    const items = Array.from({ length: 11 }, (_, n) => item(n + 1, n === 10 ? "Report on lobbying" : `Elect person ${n + 1}`, rec(n + 1)));
    mount({ search: OPEN, meeting: { ...MEETING, items }, reviews: { ratings: { "M1-1": rating() } } });
    const agenda = within(await screen.findByRole("region", { name: "Agenda" }));
    fireEvent.change(agenda.getByRole("searchbox", { name: "Search agenda" }), { target: { value: "lobbying" } });
    expect(agenda.getAllByRole("listitem")).toHaveLength(1);
    expect(agenda.getByText("1 of 11")).toBeTruthy();
    click("Next item");
    await waitFor(() => expect(screen.getByLabelText("address").textContent).toBe("/proxybeacon?meeting=M1&item=M1-2"));
  });

  it("loads the voting provider's file and shows its recommendation", async () => { // AC-61b
    const load = vi.spyOn(policiesApi, "loadProvider").mockResolvedValue("provider Example: rows 1: accepted 1");
    const state = mount({ search: OPEN });
    await screen.findByText("No recommendation loaded");
    state.others = { "M1-1": { own: null, providers: { Example: "against" }, earlier: null } } as unknown as Reviews["others"];
    const file = new File(["x"], "recs.csv", { type: "text/csv" });
    fireEvent.change(screen.getByLabelText("Provider file"), { target: { files: [file] } });
    expect(await screen.findByText("Example")).toBeTruthy();
    expect(load.mock.calls[0][0]).toBe(file);
    expect(screen.queryByText("No recommendation loaded")).toBeNull();
  });

  it("confirms the recommendation and goes to the next item", async () => {
    const state = mount({ search: OPEN });
    const rate = vi.spyOn(reviewsApi, "rate").mockImplementation(() => { state.ratings["M1-1"] = rating(); return Promise.resolve(rating()); });
    await middle();
    click("Confirm “Against”");
    expect(await screen.findByText("Confirmed by analyst1")).toBeTruthy();
    expect(rate).toHaveBeenCalledWith("M1-1", { direction: "against" });
    expect(screen.getByText("1 of 3 checked")).toBeTruthy();
    click("Next item");
    expect(await screen.findByRole("heading", { name: "Advisory vote on pay" })).toBeTruthy();
  });

  it("marks a fact as wrong, asks for a reason and saves the correction, which can be changed", async () => {
    const state = mount({ search: OPEN });
    const check = vi.spyOn(reviewsApi, "checkFact").mockResolvedValue();
    const rate = vi.spyOn(reviewsApi, "rate").mockRejectedValueOnce(new Error("422: Write a reason of at least 10 characters"));
    await middle();
    click("Wrong");
    await waitFor(() => expect(check).toHaveBeenCalledWith("F1", "wrong"));
    fireEvent.change(await screen.findByLabelText("Correct recommendation"), { target: { value: "for" } });
    expect((screen.getByLabelText("Which fact") as HTMLSelectElement).value).toBe("F1");
    click("Save correction");
    expect((await screen.findByRole("alert")).textContent).toContain("Write a reason of at least 10 characters. It is what improves the approach.");
    rate.mockImplementation((_id, body: RatingIn) => { const r = rating({ ...body, confirmed: false } as Partial<VoteRating>); state.ratings["M1-1"] = r; return Promise.resolve(r); });
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "The filing says 96 percent." } });
    click("Save correction");
    expect(await screen.findByText("Corrected by analyst1, fact is wrong")).toBeTruthy();
    expect(rate).toHaveBeenLastCalledWith("M1-1", { direction: "for", cause: "fact_wrong", reason: "The filing says 96 percent.", fact_id: "F1", fact_key: "attendance_pct", director_name: "Anna Berg", rule_id: null });
    const withdraw = vi.spyOn(reviewsApi, "withdraw").mockImplementation(() => { delete state.ratings["M1-1"]; return Promise.resolve(); });
    click("Change");
    expect(await screen.findByRole("button", { name: "Correct" })).toBeTruthy();
    expect(withdraw).toHaveBeenCalledWith("M1-1");
  });

  it("names the rule of a rule that does not fit", async () => {
    mount({ search: OPEN });
    const rate = vi.spyOn(reviewsApi, "rate").mockResolvedValue(rating());
    await middle();
    click("Correct");
    fireEvent.change(screen.getByLabelText("What was wrong"), { target: { value: "rule_misfit" } });
    expect(within(screen.getByLabelText("Which rule")).getByText("Attendance")).toBeTruthy();
    click("Save correction");
    await waitFor(() => expect(rate).toHaveBeenCalledWith("M1-1", expect.objectContaining({ cause: "rule_misfit", rule_id: "board.attendance", fact_id: null, director_name: null })));
  });

  it("reports a missing fact", async () => {
    mount({ search: `${OPEN}&item=M1-2` });
    const main = await middle();
    expect(within(main).getAllByText("Missing")).toHaveLength(4);
    click("Show 1 more missing facts");
    expect(within(main).getAllByText("Missing")).toHaveLength(5);
    click("Report Severance without job loss");
    expect((screen.getByLabelText("What was wrong") as HTMLSelectElement).value).toBe("fact_missing");
    expect((screen.getByLabelText("Which fact") as HTMLSelectElement).value).toBe("single_trigger");
    click("Cancel");
    expect(screen.queryByLabelText("Reason")).toBeNull();
  });

  it("hides every recommendation until the item is rated, and asks for the cause only when the rating differs", async () => { // AC-31
    mount({ search: OPEN });
    await middle();
    fireEvent.click(screen.getByLabelText("Hide the recommendation until I have rated"));
    expect(localStorage.getItem("arp.proxydesk.blind")).toBe("1");
    expect(screen.getAllByText("Hidden")).toHaveLength(3);
    expect(screen.queryByText("Against")).toBeNull();
    const rate = vi.spyOn(reviewsApi, "rate").mockRejectedValue(new Error("422: Say what was wrong"));
    click("Rate this item");
    expect(screen.queryByLabelText("What was wrong")).toBeNull();
    click("Save rating");
    expect(await screen.findByLabelText("What was wrong")).toBeTruthy();
    expect(rate).toHaveBeenCalledWith("M1-1", { direction: "for" });
    expect(screen.getByRole("alert").textContent).toContain("The house policy recommends something else.");
  });

  it("offers to evaluate a meeting the policy has not looked at", async () => {
    mount({ search: `${OPEN}&item=M1-3` });
    const evaluate = vi.spyOn(votesApi, "evaluate").mockRejectedValue(new Error("409: The active guidelines have no rules"));
    await middle();
    expect(screen.queryByRole("button", { name: /Confirm/ })).toBeNull();
    click("Evaluate the meeting");
    expect(await screen.findByText(/The active guidelines have no rules/)).toBeTruthy();
    expect(evaluate).toHaveBeenCalledWith("M1");
  });

  it("says which facts of a finished search a person has to check", async () => {
    mount({ search: OPEN });
    cleanup();
    vi.spyOn(votesApi, "gaps").mockResolvedValue({ meeting_id: "M1", status: "done", started_by: "analyst1", queued_at: null, finished_at: null, error: null, documents: [], results: [{ fact_key: "attendance_pct", director: "Anna Berg", status: "error" }] } as never);
    render(<QueryClientProvider client={createQueryClient()}><MemoryRouter><WithPanel><ProxyBeacon sub={undefined} search={OPEN} /></WithPanel></MemoryRouter></QueryClientProvider>);
    expect(await screen.findByText("Search done · 1 check by hand")).toBeTruthy();
    expect(screen.getByText("Check by hand: Meeting attendance (Anna Berg)")).toBeTruthy();
  });

  it("lets a viewer read only", async () => { // AC-34
    mount({ search: OPEN, as: VIEWER });
    await middle();
    expect(screen.getByText(/Rating it needs the analyst role\./)).toBeTruthy();
    for (const name of ["Right", "Wrong", "Correct", /^Confirm/]) expect(screen.queryByRole("button", { name })).toBeNull();
  });

  it("shows the passage when the original is not stored, and says when it could not be loaded", async () => { // AC-33
    vi.spyOn(reviewsApi, "original").mockRejectedValue(new Error("404: The original document is not stored"));
    mount({ search: OPEN });
    expect(await screen.findByText("The original filing is not stored in ARP, so only the passage is shown.")).toBeTruthy();
    expect(screen.getByText(/attended 70% of meetings/)).toBeTruthy();
    cleanup();
    vi.spyOn(reviewsApi, "original").mockRejectedValue(new Error("500: broken"));
    mount({ search: OPEN });
    expect((await screen.findByText(/The filing could not be loaded/)).textContent).toContain("broken");
  });

  it("marks a picture the filing has no copy of with a small box", async () => {
    mount({ search: OPEN });
    const frame = (await screen.findByTitle("Original filing")) as HTMLIFrameElement;
    const doc = frame.contentDocument!;
    doc.body.innerHTML = "<img id='gone' alt='[MISSING IMAGE: ic_check.jpg]'><img id='kept' src='data:image/png;base64,AAAA'>";
    fireEvent.load(frame);
    const gone = doc.getElementById("gone")!;
    expect(doc.defaultView!.getComputedStyle(gone).display).toBe("inline-block");
    expect([gone.style.width, gone.style.height, gone.title]).toEqual(["0.8em", "0.8em", "[MISSING IMAGE: ic_check.jpg]"]);
    expect(doc.getElementById("kept")!.style.width).toBe("");
    expect(await screen.findByText(/Pictures are not stored/)).toBeTruthy();
  });

  it("opens the filing at the quote, turns its pages and enlarges it", async () => { // AC-32
    mount({ search: OPEN });
    const frame = (await screen.findByTitle("Original filing")) as HTMLIFrameElement;
    const doc = document.implementation.createHTMLDocument();
    doc.body.innerHTML = "<a id='page-1'></a><mark id='quote'>70%</mark><a id='page-2'></a>";
    const scrollTo = vi.fn();
    Object.defineProperty(doc, "defaultView", { value: { innerHeight: 900, scrollY: 0, scrollTo } });
    Object.defineProperty(frame, "contentDocument", { value: doc, configurable: true });
    fireEvent.load(frame);
    expect(scrollTo).toHaveBeenLastCalledWith(0, -270); // the quote stands 30 % down the frame
    expect(screen.getByText("Page 2 of 2")).toBeTruthy();
    click("Previous page");
    expect(scrollTo).toHaveBeenLastCalledWith(0, 0);
    click("To the passage");
    expect(scrollTo).toHaveBeenLastCalledWith(0, -270);
    HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) { this.open = true; };
    click("Enlarge");
    expect(await screen.findByRole("dialog", { name: "Test Corp proxy statement" })).toBeTruthy();
  });
});

describe("Corrections", () => {
  it("lists them, filters by what was wrong and sends a wrong fact back", async () => { // AC-30
    const rule = correction({ item_id: "M1-2", description: "Advisory vote on pay", cause: "rule_misfit", fact_key: null, rule_id: "pay.quantum", would_change: 0, changes: [], now: null });
    vi.spyOn(reviewsApi, "corrections").mockResolvedValue([correction(), rule, correction({ item_id: "M1-3", description: "Report on pay gaps", cause: "judgement", fact_key: null, would_change: null, changes: [], status: "sent_to_argus" })]);
    mount({ sub: "corrections" });
    expect(await screen.findByText("3 corrections, 2 not used yet.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Corrections (3)" }).getAttribute("aria-current")).toBe("page");
    click("Rule does not fit");
    expect(screen.queryByText("Elect Anna Berg")).toBeNull();
    click("Advisory vote on pay");
    expect(await screen.findByText("No other item changes.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Send to Argus" })).toBeNull();
    click("All");
    click("Report on pay gaps");
    expect(await screen.findByText(/The effect is not known/)).toBeTruthy();
    click("Elect Anna Berg");
    expect(await screen.findByText("The first 1 of 2 items.")).toBeTruthy();
    expect(screen.getByText("Policy says now")).toBeTruthy();
    const send = vi.spyOn(reviewsApi, "send").mockRejectedValue(new Error("409: The active guidelines have no rules"));
    click("Send to Argus");
    expect(await screen.findByText(/The active guidelines have no rules/)).toBeTruthy();
    expect(send).toHaveBeenCalledWith("M1-1");
  });

  it("searches a long list by item, company and cause", async () => {
    vi.spyOn(reviewsApi, "corrections").mockResolvedValue(Array.from({ length: 11 }, (_, n) => correction({ item_id: `M1-${n}`, description: `Elect person ${n}` })));
    mount({ sub: "corrections" });
    fireEvent.change(await screen.findByRole("searchbox", { name: "Search corrections" }), { target: { value: "test corp person 10 wrong" } });
    expect(screen.getByText("1 of 11")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Elect person 10" })).toBeTruthy();
  });

  it("says what appears here when there are none, and when they could not be loaded", async () => {
    mount({ sub: "corrections" });
    expect(await screen.findByText("No corrections yet.")).toBeTruthy();
    cleanup();
    vi.spyOn(reviewsApi, "corrections").mockRejectedValue(new Error("500: down"));
    mount({ sub: "corrections" });
    expect(await screen.findByText(/The corrections could not be loaded/, undefined, { timeout: 5000 })).toBeTruthy();
  });

  it("has only the four tabs, and an old address opens Verify research", async () => {
    vi.spyOn(reviewsApi, "meetings").mockResolvedValue({ meetings: [], total_meetings: 0 });
    mount({ sub: "ballots" });
    expect(within(screen.getByRole("navigation", { name: "Proxy Desk" })).getAllByRole("link").map((l) => l.textContent)).toEqual(["Verify research", "Corrections", "Voting Policy Engine", "Voting Analytics", "What-If Simulator"]);
    expect(screen.queryByText("More")).toBeNull();
    expect(await screen.findByText(/^No finished research yet/)).toBeTruthy();
    cleanup();
    mount({ sub: "ballots", search: OPEN }); // AC-71a
    expect(within(await middle()).getByRole("heading", { name: "Elect Anna Berg" })).toBeTruthy();
  });
});

describe("Analysis", () => {
  const analysis = (over = {}) => ({ item_id: "M1-1", status: null, started_by: null, queued_at: null, finished_at: null, error: null, model: null, answers: [], questions: 5, ...over }) as Awaited<ReturnType<typeof votesApi.analysis>>;
  const answer = (over = {}) => ({ question_id: "q1", question: "Is the pay linked to targets?", status: "answered", value: "yes", text: "Yes, to two targets.", document_id: "D1", document: "Test Corp proxy statement", quote: "two performance targets", ...over });

  it("writes the analysis and shows each answer with its quote", async () => {
    const read = vi.spyOn(votesApi, "analysis").mockResolvedValue(analysis());
    const write = vi.spyOn(votesApi, "writeAnalysis").mockResolvedValue({ item_id: "M1-1", status: "queued" });
    mount({ search: OPEN });
    const button = await screen.findByRole("button", { name: "Write the analysis" });
    read.mockResolvedValue(analysis({ status: "running" }));
    fireEvent.click(button);
    expect((await screen.findByRole("button", { name: "Write the analysis", busy: true }) as HTMLButtonElement).disabled).toBe(true);
    expect(write).toHaveBeenCalledWith("M1-1");
    read.mockResolvedValue(analysis({ status: "done", finished_at: "2025-05-02T00:00:00Z", model: "a-model", answers: [answer(), answer({ question_id: "q2", question: "Were there one-off awards?", status: "not_found", text: "", quote: null, document: null })] }));
    expect(await screen.findByText("Yes, to two targets.", undefined, { timeout: 5000 })).toBeTruthy();
    expect(screen.getByText("two performance targets").tagName).toBe("Q");
    expect(screen.getByText("Not found in the documents.")).toBeTruthy();
    expect(screen.getByText(/^Written by a-model on 2 May 2025/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Write the analysis again" })).toBeTruthy();
  });

  it("keeps the earlier answers when a new analysis fails, and has no button where there are no questions", async () => { // AC-70d
    vi.spyOn(votesApi, "analysis").mockResolvedValue(analysis({ status: "failed", error: "No model", finished_at: "2025-05-02T00:00:00Z", model: "a-model", answers: [answer()] }));
    mount({ search: OPEN });
    expect(await screen.findByText("The new analysis failed: No model")).toBeTruthy();
    expect(screen.getByText("Yes, to two targets.")).toBeTruthy();
    cleanup();
    vi.spyOn(votesApi, "analysis").mockResolvedValue(analysis({ questions: 0 }));
    mount({ search: OPEN });
    expect(await screen.findByText("There are no questions for this kind of item.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Write the analysis/ })).toBeNull();
  });

  it("stands behind the hidden recommendation until the item is rated", async () => { // AC-70c
    vi.spyOn(votesApi, "analysis").mockResolvedValue(analysis({ status: "done", answers: [answer()] }));
    mount({ search: OPEN });
    expect(await screen.findByText("Yes, to two targets.")).toBeTruthy();
    fireEvent.click(screen.getByLabelText("Hide the recommendation until I have rated"));
    expect(screen.queryByRole("heading", { name: "Analysis" })).toBeNull();
    cleanup();
    mount({ search: OPEN, reviews: { ratings: { "M1-1": rating() } } }); // the browser remembers the tick
    expect(await screen.findByText("Yes, to two targets.")).toBeTruthy();
  });

  it("says why it failed or was refused, and lets a viewer only read", async () => {
    vi.spyOn(votesApi, "analysis").mockResolvedValue(analysis({ status: "failed", error: "The model could not be reached" }));
    vi.spyOn(votesApi, "writeAnalysis").mockRejectedValue(new Error("422: No analysis questions for other"));
    mount({ search: OPEN });
    expect(await screen.findByText("The analysis failed: The model could not be reached")).toBeTruthy();
    click("Write the analysis");
    expect(await screen.findByText("No analysis questions for other")).toBeTruthy();
    cleanup();
    vi.spyOn(votesApi, "analysis").mockResolvedValue(analysis());
    mount({ search: OPEN, as: VIEWER });
    expect(await screen.findByText("No analysis yet.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Write the analysis" })).toBeNull();
    cleanup();
    vi.spyOn(votesApi, "analysis").mockResolvedValue(analysis({ status: "done", answers: [answer()] })); // AC-70b
    mount({ search: OPEN, as: VIEWER });
    expect(await screen.findByText("Yes, to two targets.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Write the analysis/ })).toBeNull();
  });
});
