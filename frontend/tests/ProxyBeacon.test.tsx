// ProxyBeacon (spec stewardiq-stewardos, slice 3): Ballots and grounding and the SEC lab, against a mocked API.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { createQueryClient } from "../src/lib/queryClient";
import * as reviewer from "../src/lib/reviewer";
import { ProxyBeacon } from "../src/features/stewardiq/proxybeacon/ProxyBeacon";
import {
  actionsFor, benchmarkText, datesLine, dateText, dateTimeText, directionWord, frozenLine, ordinal, around, votesApi,
  type MeetingDetail, type MeetingItem, type Recommendation,
} from "../src/features/stewardiq/proxybeacon/votes";
import { WithPanel } from "./panelHarness";

const rec = (over: Partial<Recommendation> = {}): Recommendation => ({
  rec_id: "R1", item_id: "M1-1", meeting_id: "M1", policy_version: 1, item_kind: "director_election", director_name: "Anna Berg",
  policy_direction: "against", final_direction: "against", status: "evaluated",
  trace: [{ issue_id: "board.independence", outcome: "fired", reason: "45 below 50", fact_ids: ["F1"] }, { issue_id: "board.attendance", outcome: "not_checked", reason: "", fact_ids: [] }],
  evaluated_by: "analyst1", override_by: null, override_reason: null, approved_by: null, approved_at: null,
  created_at: "2025-05-01T00:00:00Z", updated_at: "2025-05-01T00:00:00Z", ...over,
});
const item = (n: number, description: string, recommendation: Recommendation | null): MeetingItem => ({
  item_id: `M1-${n}`, item_number: String(n), description, kind: "director_election", director_name: null, management_recommendation: "for", recommendation, filed_votes: [],
});
const fact = (over = {}) => ({
  fact_id: "F1", meeting_id: "M1", director_name: null, fact_key: "board_independence_pct", value_num: 45, value_bool: null, value_text: null, fiscal_period: null,
  document_id: "D1", page: 12, quote: "Test Corp board_independence_pct: 45.", grounded: true, source: "manual", created_by: "analyst1", created_at: "2025-05-01T00:00:00Z",
  benchmark: { value: 45, median: 65, percentile: 17, peers: 6 }, ...over,
});
const meeting = (over: Partial<MeetingDetail> = {}): MeetingDetail => ({
  meeting_id: "M1", company_id: "TC1", company_uuid: null, company_name: "Test Corp", isin: null, meeting_date: "2025-05-14T00:00:00Z", meeting_type: "annual",
  frozen_at: null, record_date: null, cutoff_at: null, market_tz: null, ready_by: null,
  items: [item(1, "Elect Director Anna Berg", rec()), item(2, "Ratify KPMG LLP as Auditors", rec({ rec_id: "R2", item_id: "M1-2", policy_direction: "for", final_direction: "for", trace: [] })), item(3, "Report on Pay Gaps", null)],
  facts: [fact()], ...over,
});
const row = (open_items: number) => ({
  meeting_id: "M1", company_uuid: null, company_name: "Test Corp", meeting_date: "2025-05-14T00:00:00Z", frozen_at: null, record_date: null, cutoff_at: null, market_tz: null, ready_by: null,
  items: 3, open_items, open_recommendations: open_items, against_items: 1,
});
const ME = { user_id: "approver2", name: "approver2", role: "approver" as const };
const dossier = (over = {}) => ({
  item_id: "M1-1", meeting_id: "M1", question: { text: "Elect Director Anna Berg", kind: "director_election", company: "Test Corp", director_name: "Anna Berg", meeting_date: "2025-05-14T00:00:00Z" },
  decision: { direction: "against", final_direction: "against", status: "evaluated", reason: "board.independence fired" }, proposal: "for", confidence: "low" as const,
  against: [{ issue_id: "board.independence", rule_id: "board.independence.low", outcome: "fired" as const, reason: "45 below 50", fact_ids: ["F1"], value: "45", limit: "50" }], for: [],
  open: [{ issue_id: "pay.alignment", basis: "not disclosed", documents: ["Test Corp 2025 Proxy Statement"], fact_ids: [], year: 2025 }],
  facts: [{ fact_id: "F1", fact_key: "board_independence_pct", director_name: null, value: 45, document_id: "D1", document: "Test Corp 2025 Proxy Statement", page: 12, quote: "board_independence_pct: 45.", grounded: true }],
  prior_year: { item_id: "M0-1", meeting_id: "M0", description: "Elect Director Anna Berg", meeting_date: "2024-05-14T00:00:00Z", support_pct: 91.2, votes: [] },
  peers: [{ fact_key: "board_independence_pct", value: 45, median: 65, peers: 6, percentile: 17 }], engagement: { missed_commitments: 2, issues: [] }, deadline: "2025-05-08T16:00:00Z", ...over,
});
const analysis = (over = {}) => ({ item_id: "M1-1", status: null, queued_at: null, finished_at: null, started_by: null, model: null, error: null, answers: [], ...over });
const gaps = (over = {}) => ({ meeting_id: "M1", status: null, started_by: null, queued_at: null, finished_at: null, error: null, results: [], documents: [], ...over });

function setup(m: MeetingDetail, as: { user_id: string; name: string; role: "viewer" | "analyst" | "approver" } = ME, route = "/proxybeacon", sub?: string, byId?: Record<string, MeetingDetail>) {
  vi.spyOn(reviewer, "useMe").mockReturnValue(as);
  vi.spyOn(votesApi, "meetings").mockResolvedValue([row(m.items.filter((i) => !i.recommendation || i.recommendation.status !== "approved").length)]);
  vi.spyOn(votesApi, "meeting").mockImplementation((id) => Promise.resolve(byId?.[id] ?? m));
  vi.spyOn(votesApi, "guidelinesVersion").mockResolvedValue(1);
  vi.spyOn(votesApi, "gaps").mockResolvedValue(gaps());
  vi.spyOn(votesApi, "dossier").mockResolvedValue(dossier() as never);
  vi.spyOn(votesApi, "analysis").mockResolvedValue(analysis() as never);
  vi.spyOn(votesApi, "document").mockResolvedValue({ document_id: "D1", title: "Test Corp 2025 Proxy Statement", form: "DEF 14A", filed_at: null, source_url: null, text: "Intro. Test Corp board_independence_pct: 45. Outro." });
  const utils = render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter initialEntries={[route]}><WithPanel><ProxyBeacon sub={sub} search={route.includes("?") ? route.slice(route.indexOf("?")) : ""} /></WithPanel></MemoryRouter>
    </QueryClientProvider>,
  );
  return utils;
}
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("votes helpers", () => {
  it("writes ordinals, dates and the dates line the way the spec words them", () => {
    expect([1, 2, 3, 4, 11, 12, 13, 17, 21, 22].map(ordinal)).toEqual(["1st", "2nd", "3rd", "4th", "11th", "12th", "13th", "17th", "21st", "22nd"]);
    expect(dateText("2025-05-14T00:00:00Z")).toBe("14 May 2025");
    expect(dateText("2025-03-17")).toBe("17 Mar 2025");
    expect(dateTimeText("2025-05-12T16:00:00Z")).toBe("12 May 2025, 16:00");
    expect(datesLine({ record_date: null, cutoff_at: null, ready_by: null })).toBe("Record date not set · cutoff not set");
    expect(datesLine({ record_date: "2025-03-17", cutoff_at: "2025-05-12T16:00:00Z", ready_by: "2025-05-08T16:00:00Z" })).toBe(
      "Record date 17 Mar 2025 · cutoff 12 May 2025, 16:00 UTC · ready by 8 May 2025, 16:00 UTC",
    );
    expect(frozenLine({ frozen_at: "2025-05-01T09:30:00Z", frozen_by: "analyst1", sha256: "abcd1234ef90" })).toBe("Frozen 1 May 2025, 09:30 UTC by analyst1 · SHA-256 abcd…ef90");
  });

  it("words a benchmark with the unit of the key, or says there are too few peers", () => {
    expect(benchmarkText(fact() as never)).toBe("45 % · sector median 65 % · 17th percentile");
    expect(benchmarkText(fact({ fact_key: "auditor_tenure_years", benchmark: { value: 12, median: 9, percentile: 80, peers: 5 } }) as never)).toBe("12 years · sector median 9 years · 80th percentile");
    expect(benchmarkText(fact({ fact_key: "ceo_pay_peer_percentile", benchmark: { value: 95, median: 50.5, percentile: 90, peers: 5 } }) as never)).toBe("95 · sector median 50.5 · 90th percentile");
    expect(benchmarkText(fact({ benchmark: null }) as never)).toBe("Too few peers");
  });

  it("decides who may approve, reject or override, and says why not", () => {
    const a = (r: Recommendation, user_id: string, role: "viewer" | "analyst" | "approver") => actionsFor(r, { user_id, name: user_id, role });
    expect(a(rec(), "approver2", "approver")).toEqual({ approve: true, reject: false, override: true, note: null });
    expect(a(rec(), "analyst1", "approver").note).toBe("Approve needs an approver other than analyst1.");
    expect(a(rec(), "x", "analyst").note).toBe("Approve needs an approver.");
    expect(a(rec({ status: "refer" }), "approver2", "approver")).toEqual({ approve: false, reject: false, override: true, note: "Refer needs an override first" });
    expect(a(rec({ status: "override_requested", override_by: "analyst2" }), "approver2", "approver")).toMatchObject({ approve: true, reject: true });
    expect(a(rec({ status: "override_requested", override_by: "approver2" }), "approver2", "approver")).toMatchObject({ approve: false, reject: false });
    expect(a(rec(), "v", "viewer")).toEqual({ approve: false, reject: false, override: false, note: null });
    expect(a(rec({ status: "approved" }), "approver2", "approver").override).toBe(false);
    expect(actionsFor(rec(), null).override).toBe(false);
  });

  it("names the direction of a recommendation and finds a quote in its page", () => {
    expect(directionWord(null).word).toBe("Not evaluated");
    expect(directionWord(rec({ status: "approved" })).word).toBe("Approved · against");
    expect(directionWord(rec({ status: "override_requested" }))).toMatchObject({ word: "Override requested", amber: true });
    expect(directionWord(rec({ status: "refer", final_direction: "refer" }))).toMatchObject({ word: "refer", amber: true });
    expect(directionWord(rec({ final_direction: "for" }))).toMatchObject({ word: "for", ring: true });
    expect(around("abc QUOTE def", "QUOTE", 2)).toEqual({ before: "c ", hit: "QUOTE", after: " d" });
    expect(around("abc", "missing")).toBeNull();
  });
});

describe("Ballots and grounding", () => {
  it("lists the meeting, counts the tabs and opens an item with its trace and the quote of a fact", async () => {
    setup(meeting());
    expect(await screen.findByRole("heading", { name: /ProxyDesk/ })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Ballots and grounding" }).getAttribute("aria-current")).toBe("page");
    expect(await screen.findByText("14 May 2025 · 3 items")).toBeTruthy();
    expect(screen.getByText(/Needs you/).textContent).toContain("3");
    expect(await screen.findByText("Guidelines version 1")).toBeTruthy();
    fireEvent.click(screen.getByText("14 May 2025 · 3 items"));
    expect(await screen.findByText("Pick a fact in an item's trace to see the page it comes from.")).toBeTruthy();
    const peers = (await screen.findByText("Test Corp against sector peers")).parentElement!;
    expect(within(peers).getByText("17th")).toBeTruthy();
    expect(screen.getByText(/Record date not set · cutoff not set/)).toBeTruthy();
    fireEvent.click(await screen.findByText("Elect Director Anna Berg"));
    expect(screen.getByText("Evaluated by analyst1")).toBeTruthy();
    expect(screen.getByText("45 % · sector median 65 % · 17th percentile")).toBeTruthy();
    expect(screen.queryByText("board.attendance")).toBeNull(); // not_checked is listed in a line, not as a row
    fireEvent.click(screen.getByRole("button", { name: "board_independence_pct" }));
    expect(await screen.findByText("Test Corp 2025 Proxy Statement")).toBeTruthy();
    expect(screen.getByText("Page 12")).toBeTruthy();
    expect(document.querySelector("mark")?.textContent).toBe("Test Corp board_independence_pct: 45.");
  });

  it("approves an item and refetches the meeting", async () => {
    const approve = vi.spyOn(votesApi, "approve");
    setup(meeting());
    approve.mockResolvedValue(rec({ status: "approved" }));
    fireEvent.click(await screen.findByText("14 May 2025 · 3 items"));
    fireEvent.click(await screen.findByText("Ratify KPMG LLP as Auditors"));
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(approve).toHaveBeenCalledWith("R2"));
  });

  it("asks for a reason of 20 characters before an override and sends it", async () => {
    setup(meeting());
    const override = vi.spyOn(votesApi, "override").mockResolvedValue(rec({ status: "override_requested" }));
    fireEvent.click(await screen.findByText("14 May 2025 · 3 items"));
    fireEvent.click(await screen.findByText("Ratify KPMG LLP as Auditors"));
    fireEvent.click(screen.getByRole("button", { name: "Override" }));
    const send = screen.getByRole("button", { name: "Request override" }) as HTMLButtonElement;
    expect(send.disabled).toBe(true);
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "against" } });
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "Reverse split dilutes holders" } });
    fireEvent.click(send);
    await waitFor(() => expect(override).toHaveBeenCalledWith("R2", "against", "Reverse split dilutes holders"));
  });

  it("rejects an override, and shows a refused action's message", async () => {
    const m = meeting();
    m.items[1] = item(2, "Ratify KPMG LLP as Auditors", rec({ rec_id: "R2", status: "override_requested", override_by: "analyst1", override_reason: "x".repeat(25) }));
    setup(m);
    const reject = vi.spyOn(votesApi, "rejectOverride").mockRejectedValue(new Error("403: Four-eyes rule"));
    fireEvent.click(await screen.findByText("14 May 2025 · 3 items"));
    fireEvent.click(await screen.findByText("Ratify KPMG LLP as Auditors"));
    expect(screen.getByRole("button", { name: "Approve" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Reject override" }));
    await waitFor(() => expect(reject).toHaveBeenCalledWith("R2"));
    expect((await screen.findByRole("alert")).textContent).toBe("Four-eyes rule");
  });

  it("gives viewers no actions, and says why an analyst cannot approve", async () => {
    setup(meeting(), { user_id: "viewer1", name: "viewer1", role: "viewer" });
    fireEvent.click(await screen.findByText("14 May 2025 · 3 items"));
    fireEvent.click(await screen.findByText("Elect Director Anna Berg"));
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Override" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Evaluate meeting" })).toBeNull();
    expect(screen.queryByText("Set dates")).toBeNull();
    cleanup();
    vi.restoreAllMocks();
    setup(meeting(), { user_id: "analyst1", name: "analyst1", role: "analyst" });
    fireEvent.click(await screen.findByText("14 May 2025 · 3 items"));
    fireEvent.click(await screen.findByText("Elect Director Anna Berg"));
    expect(screen.getByText("Approve needs an approver.")).toBeTruthy();
  });

  it("evaluates, disables freezing until every item is evaluated and freezes after a question", async () => {
    setup(meeting());
    const evaluate = vi.spyOn(votesApi, "evaluate").mockResolvedValue({ evaluated: 3, unchanged: 0, skipped_approved: 0, skipped_override: 0, policy_version: 1 });
    fireEvent.click(await screen.findByText("14 May 2025 · 3 items"));
    const freeze = (await screen.findByRole("button", { name: "Freeze recommendations" })) as HTMLButtonElement;
    expect(freeze.disabled).toBe(true);
    expect(screen.getByText("Evaluate every item first")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Evaluate meeting" }));
    await waitFor(() => expect(evaluate).toHaveBeenCalledWith("M1"));
    cleanup();
    vi.restoreAllMocks();
    const full = meeting();
    full.items[2] = item(3, "Report on Pay Gaps", rec({ rec_id: "R3", item_id: "M1-3" }));
    setup(full);
    const doFreeze = vi.spyOn(votesApi, "freezeMeeting").mockResolvedValue({ meeting_id: "M1", frozen_at: "2025-05-01T09:30:00Z", frozen_by: "approver2", policy_version: 1, sha256: "a".repeat(64), items: 3, version: 1 });
    fireEvent.click(await screen.findByText("14 May 2025 · 3 items"));
    fireEvent.click(await screen.findByRole("button", { name: "Freeze recommendations" }));
    expect(screen.getByText(/Its policy results can no longer change\./)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    fireEvent.click(screen.getByRole("button", { name: "Freeze recommendations" }));
    fireEvent.click(screen.getByRole("button", { name: "Freeze" }));
    await waitFor(() => expect(doFreeze).toHaveBeenCalledWith("M1"));
  });

  it("starts a search for missing facts, shows it running and what it gave, and reloads the meeting when it ends", async () => {
    setup(meeting());
    const log = vi.spyOn(votesApi, "gaps").mockResolvedValue(gaps());
    const find = vi.spyOn(votesApi, "findGaps").mockResolvedValue({ meeting_id: "M1", status: "queued" } as never);
    fireEvent.click(await screen.findByText("14 May 2025 · 3 items"));
    log.mockResolvedValue(gaps({ status: "running" }));
    fireEvent.click(await screen.findByRole("button", { name: "Find missing facts" }));
    await waitFor(() => expect(find).toHaveBeenCalledWith("M1"));
    expect((await screen.findByText("Searching the other filings …")).getAttribute("role")).toBe("status");
    expect((screen.getByRole("button", { name: "Find missing facts" }) as HTMLButtonElement).disabled).toBe(true);
    const reload = vi.spyOn(votesApi, "meeting");
    const calls = reload.mock.calls.length;
    log.mockResolvedValue(gaps({ status: "done", results: [
      { fact_key: "qualified_opinion", director: null, status: "found", documents: ["Test Corp 10-K"] },
      { fact_key: "targets_disclosed", director: null, status: "not_found", documents: [] },
      { fact_key: "attendance_pct", director: "Anna Berg", status: "error", documents: [] },
    ] }));
    const done = await screen.findByText("Search done · 1 found · 1 not disclosed · 1 not read", {}, { timeout: 5000 });
    expect(done.getAttribute("role")).toBe("status");  // the counts come first, the keys behind them
    expect(screen.getByText("Not read: attendance_pct (Anna Berg)")).toBeTruthy();
    expect(screen.getByText("Found: qualified_opinion")).toBeTruthy();
    await waitFor(() => expect(reload.mock.calls.length).toBeGreaterThan(calls));
  });

  it("says a search failed and why, also for a viewer, who has no button", async () => {
    setup(meeting(), { user_id: "viewer1", name: "viewer1", role: "viewer" });
    vi.spyOn(votesApi, "gaps").mockResolvedValue(gaps({ status: "failed", error: "EDGAR could not be reached" }));
    fireEvent.click(await screen.findByText("14 May 2025 · 3 items"));
    expect((await screen.findByRole("alert")).textContent).toBe("Search failed: EDGAR could not be reached");
    expect(screen.queryByRole("button", { name: "Find missing facts" })).toBeNull();
  });

  it("shows a refused search's message", async () => {
    setup(meeting());
    vi.spyOn(votesApi, "findGaps").mockRejectedValue(new Error("409: The active guidelines have no rules"));
    fireEvent.click(await screen.findByText("14 May 2025 · 3 items"));
    fireEvent.click(await screen.findByRole("button", { name: "Find missing facts" }));
    expect((await screen.findByRole("alert")).textContent).toBe("The active guidelines have no rules");
  });

  it("shows the frozen line and no evaluate or freeze buttons on a frozen meeting", async () => {
    setup(meeting({ frozen_at: "2025-05-01T09:30:00Z" }), ME, "/proxybeacon?meeting=M1");
    vi.spyOn(votesApi, "freeze").mockResolvedValue({ meeting_id: "M1", frozen_at: "2025-05-01T09:30:00Z", frozen_by: "analyst1", policy_version: 1, sha256: "abcd".padEnd(64, "0") + "", snapshot: [], valid: true, version: 1, change_reason: null, reopened_at: null, reopened_by: null, versions: [] });
    expect(await screen.findByText(/Frozen 1 May 2025, 09:30 UTC by analyst1 · SHA-256 abcd…0000/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Evaluate meeting" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Freeze recommendations" })).toBeNull();
    fireEvent.click(await screen.findByText("Elect Director Anna Berg"));
    expect(screen.getByText("Frozen: policy result fixed")).toBeTruthy();
  });

  it("sets the dates", async () => {
    setup(meeting({ market_tz: "America/New_York" }), ME, "/proxybeacon?meeting=M1");
    const put = vi.spyOn(votesApi, "setDates").mockResolvedValue(meeting({ record_date: "2025-03-17", cutoff_at: "2025-05-12T16:00:00Z", ready_by: "2025-05-08T16:00:00Z", market_tz: "America/New_York" }));
    fireEvent.click(await screen.findByRole("button", { name: "Set dates" }));
    const tz = screen.getByPlaceholderText("e.g. America/New_York") as HTMLInputElement;
    expect(tz.value).toBe("America/New_York");
    fireEvent.change(document.querySelector("input[type='date']")!, { target: { value: "2025-03-17" } });
    fireEvent.change(document.querySelector("input[type='datetime-local']")!, { target: { value: "2025-05-12T16:00" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(put).toHaveBeenCalledWith("M1", { record_date: "2025-03-17", cutoff_at: "2025-05-12T16:00:00Z", market_tz: "America/New_York" }));
    expect(await screen.findByText(/Record date 17 Mar 2025 · cutoff 12 May 2025, 16:00 UTC · ready by 8 May 2025, 16:00 UTC/)).toBeTruthy();
  });

  it("marks an ungrounded fact and an item outside the pilot on an illustrative draft", async () => {
    const m = meeting({ facts: [fact({ grounded: false, benchmark: null })] });
    m.items[0] = item(1, "Advisory Vote to Ratify", rec({ policy_version: 0, status: "refer", final_direction: "refer", trace: [{ issue_id: "pilot.scope", outcome: "out_of_scope", reason: "", fact_ids: [] }, { issue_id: "board.independence", outcome: "missing", reason: "no fact", fact_ids: ["F1"] }] }));
    setup(m);
    fireEvent.click(await screen.findByText("14 May 2025 · 3 items"));
    fireEvent.click(await screen.findByText("Advisory Vote to Ratify"));
    expect(screen.getByText("Outside the pilot: a specialist decides (override, then approve).")).toBeTruthy();
    expect(screen.getByText("Guidelines version 0 is an illustrative draft, not an approved house policy.")).toBeTruthy();
    expect(screen.getByText("Refer needs an override first")).toBeTruthy();
    expect(screen.queryByText("pilot.scope")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "board_independence_pct" }));
    expect(await screen.findByText("Not grounded, not used")).toBeTruthy();
    expect(document.querySelector("mark")).toBeNull();
  });

  it("shows each rule of a version with rules on its own row and the decision under the trace", async () => {
    const entry = { rule_id: null, level: null, result: null, value: null, limit: null, basis: null, rationale: null };
    const m = meeting();
    m.items[0] = item(1, "Elect Director Anna Berg", rec({ trace: [
      { issue_id: "board.overboarding", outcome: "fired", reason: "mandates 6 is above the limit 5", fact_ids: [], ...entry, rule_id: "board.overboarding.non_executive", level: "house", result: "against" },
      { issue_id: "board.overboarding", outcome: "not_applicable", reason: "is_executive is false", fact_ids: [], ...entry, rule_id: "board.overboarding.executive", level: "house" },
      { issue_id: "general.default_management", outcome: "fired", reason: "default", fact_ids: [], ...entry, rule_id: "default.director_election", level: "default", result: "for" },
      { issue_id: "engine.decision", outcome: "decided", reason: "house rule: board.overboarding.non_executive", fact_ids: [], ...entry },
    ] }));
    setup(m);
    fireEvent.click(await screen.findByText("14 May 2025 · 3 items"));
    expect(await screen.findByText("board.overboarding")).toBeTruthy(); // the item list names the deciding position only, not the default
    expect(screen.queryByText("general.default_management")).toBeNull();
    fireEvent.click(await screen.findByText("Elect Director Anna Berg"));
    expect(screen.getByText("board.overboarding.non_executive")).toBeTruthy();
    expect(screen.getByText("Not applicable")).toBeTruthy();
    expect(screen.getByText("Decision: house rule: board.overboarding.non_executive")).toBeTruthy();
    expect(screen.queryByText("engine.decision")).toBeNull();
  });

  it("filters by tab and keeps a meeting named in the address that is not open", async () => {
    setup(meeting(), ME, "/proxybeacon?meeting=M9", undefined, { M9: meeting({ meeting_id: "M9", company_name: "Other Co" }) });
    expect((await screen.findAllByText("Other Co")).length).toBeGreaterThan(0);
    fireEvent.click(await screen.findByText("Elect Director Anna Berg"));
    fireEvent.click(screen.getByRole("button", { name: /^Against/ }));
    expect(screen.queryByText("Ratify KPMG LLP as Auditors")).toBeNull();
    expect(screen.getAllByText("Elect Director Anna Berg").length).toBeGreaterThan(0); // the selected item stays (its row, and the panel's head)
  });
});

describe("SEC lab", () => {
  it("lists the facts of a meeting, the documents they come from and the verdicts on them", async () => {
    const m = meeting({ facts: [fact(), fact({ fact_id: "F2", fact_key: "attendance_pct", director_name: "Carl Dahl", value_num: 70, grounded: false, benchmark: null, quote: "attended every meeting" })] });
    m.items[0] = item(1, "Elect Director Carl Dahl", rec({ trace: [{ issue_id: "board.attendance", outcome: "missing", reason: "Not grounded", fact_ids: ["F2"] }] }));
    m.items[0].director_name = "Carl Dahl";
    setup(m, ME, "/proxybeacon/lab?meeting=M1", "lab");
    expect(await screen.findByText("Test Corp 2025 Proxy Statement · 2 facts · 1 grounded")).toBeTruthy();
    const facts = (await screen.findByText("Extracted facts with verbatim quotes")).parentElement!;
    expect(within(facts).getAllByRole("row")).toHaveLength(3);
    expect(within(facts).getByText("Verified")).toBeTruthy();
    expect(within(facts).getByText("Not grounded").className).toContain("pb-amber");
    const verdicts = screen.getByText("Guideline verdicts on these facts").parentElement!;
    expect(within(verdicts).getByText("1 · Carl Dahl")).toBeTruthy();
    expect(within(verdicts).getByText("Missing fact")).toBeTruthy();
    expect(screen.getByText("Ungrounded facts are stored but never used by the guidelines.")).toBeTruthy();
  });

  it("offers the open meetings, fetches facts and shows a refusal", async () => {
    setup(meeting({ items: [item(1, "Elect Director Anna Berg", null)], facts: [] }), ME, "/proxybeacon/lab?meeting=M1", "lab");
    const lab = vi.spyOn(votesApi, "lab").mockRejectedValue(new Error("502: The model refused"));
    expect(await screen.findByRole("option", { name: "Test Corp · 14 May 2025" })).toBeTruthy();
    expect(screen.getByText("Evaluate the meeting to see verdicts.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Fetch and extract" }));
    await waitFor(() => expect(lab).toHaveBeenCalledWith("M1"));
    expect((await screen.findByRole("alert")).textContent).toBe("The model refused");
  });

  it("opens no facts without a meeting, and hides the buttons from viewers", async () => {
    setup(meeting(), { user_id: "viewer1", name: "viewer1", role: "viewer" }, "/proxybeacon/lab", "lab");
    expect(await screen.findByRole("option", { name: "Test Corp · 14 May 2025" })).toBeTruthy();
    expect(screen.queryByText("Extracted facts with verbatim quotes")).toBeNull();
    expect(screen.queryByRole("button", { name: "Fetch and extract" })).toBeNull();
  });
});

describe("Dossier of an item", () => {
  const open = async () => {
    fireEvent.click(await screen.findByText("14 May 2025 · 3 items"));
    fireEvent.click(await screen.findByRole("button", { name: "Elect Director Anna Berg" }));
    return within(await screen.findByRole("region", { name: "Dossier" }));
  };

  it("shows the sections in the order of the spec, and the sign-off buttons stay in the panel", async () => {
    setup(meeting());
    const d = await open();
    const titles = (await d.findAllByRole("heading", { level: 3 })).map((h) => h.textContent);
    expect(titles).toEqual(["Question", "Decision", "Proposal", "Confidence", "Against", "For", "Open", "Facts", "Prior year", "Peers", "Engagement", "Deadline", "Analysis"]);
    expect(d.getByText("board.independence.low: 45 below 50 (value 45, limit 50)")).toBeTruthy();
    expect(d.getByText(/Documents searched: Test Corp 2025 Proxy Statement/)).toBeTruthy();
    expect(d.getByText(/support 91.2 %/)).toBeTruthy();
    expect(d.getByText("2 missed commitments")).toBeTruthy();
    expect(d.getByText("8 May 2025, 16:00 UTC")).toBeTruthy();
    expect(within(screen.getByRole("region", { name: "Item" })).getAllByRole("button", { name: /Override|Approve/ }).length).toBeGreaterThan(0);
  });

  it("writes an analysis, follows it and shows the answers with their quotes", async () => {
    setup(meeting(), { user_id: "analyst1", name: "analyst1", role: "analyst" });
    const log = vi.spyOn(votesApi, "analysis").mockResolvedValue(analysis() as never);
    const write = vi.spyOn(votesApi, "writeAnalysis").mockResolvedValue({ item_id: "M1-1", status: "queued" } as never);
    const d = await open();
    log.mockResolvedValue(analysis({ status: "running" }) as never);
    fireEvent.click(await d.findByRole("button", { name: "Write the analysis" }));
    await waitFor(() => expect(write).toHaveBeenCalledWith("M1-1"));
    expect((await d.findByText("Reading the documents …")).getAttribute("role")).toBe("status");
    expect((d.getByRole("button", { name: "Write the analysis" }) as HTMLButtonElement).disabled).toBe(true);
    log.mockResolvedValue(analysis({ status: "done", model: "model-x", finished_at: "2025-05-02T10:00:00Z", answers: [
      { question_id: "q1", question: "Is the peer group named?", status: "answered", value: "yes", text: "Sixteen peers.", quote: "peer group of 16", document: "Proxy", document_id: "D1" },
      { question_id: "q2", question: "Was discretion used?", status: "not_found", value: "not_found", text: "", quote: null, document: null, document_id: null },
    ] }) as never);
    await waitFor(() => expect(d.getByText("Is the peer group named?")).toBeTruthy(), { timeout: 4000 });
    expect(d.getByText(/"peer group of 16"/)).toBeTruthy();
    expect(d.getByText("Not found in the documents.")).toBeTruthy();
    expect(d.getByText(/It does not change the recommendation/)).toBeTruthy();
  });

  it("keeps saying the model could not be reached, and gives a viewer no button", async () => {
    setup(meeting(), { user_id: "viewer1", name: "viewer1", role: "viewer" });
    vi.spyOn(votesApi, "analysis").mockResolvedValue(analysis({ status: "failed", error: "The model could not be reached" }) as never);
    const d = await open();
    expect((await d.findByRole("alert")).textContent).toBe("The model could not be reached");
    expect(d.queryByRole("button", { name: "Write the analysis" })).toBeNull();
  });

  it("opens the item named in the address, prints, and says when the dossier cannot be read", async () => {
    const print = vi.spyOn(window, "print").mockImplementation(() => undefined);
    setup(meeting(), ME, "/proxybeacon?meeting=M1&item=M1-1");
    const d = within(await screen.findByRole("region", { name: "Dossier" }));
    fireEvent.click(await d.findByRole("button", { name: "Print" }));
    expect(print).toHaveBeenCalled();
    cleanup();
    vi.restoreAllMocks();
    setup(meeting(), ME, "/proxybeacon?meeting=M1&item=M1-1");
    vi.spyOn(votesApi, "dossier").mockRejectedValue(new Error("404: Unknown item"));
    expect((await screen.findAllByRole("alert")).some((a) => a.textContent?.includes("Unknown item"))).toBe(true);
  });
});
