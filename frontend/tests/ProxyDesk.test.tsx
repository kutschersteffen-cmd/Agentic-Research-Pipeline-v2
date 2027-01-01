// Proxy Desk (specs proxy-desk and proxy-desk-rules-builder): Research & Ballot, the corrections and the analysis, against a mocked API.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import { createQueryClient } from "../src/lib/queryClient";
import * as companyLogos from "../src/lib/companyLogos";
import * as reviewer from "../src/lib/reviewer";
import { ProxyBeacon } from "../src/features/stewardiq/proxybeacon/ProxyBeacon";
import { checkReason, factName, factText, itemFacts, mainReason, reviewsApi, subjectName, type Correction, type RatingIn, type Reviews, type VoteRating } from "../src/features/stewardiq/proxybeacon/reviews";
import { deskApi, type LaterFiling, type MeetingProfile } from "../src/features/stewardiq/proxybeacon/deskApi";
import { engineApi } from "../src/features/stewardiq/proxybeacon/engine/api";
import { policiesApi, type VotingPolicy } from "../src/features/stewardiq/proxybeacon/policies";
import { setViewedPolicy } from "../src/features/stewardiq/proxybeacon/policyViewed";
import { votesApi, type MeetingDetail, type MeetingFact, type MeetingItem, type Recommendation, type TraceEntry } from "../src/features/stewardiq/proxybeacon/votes";
import { measured } from "../src/features/stewardiq/proxybeacon/desk/BallotTable";
import { WithPanel } from "./panelHarness";
import { typeAndPick } from "./pick";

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
  meeting_id: "M1", company_id: "TC1", company_uuid: null, company_name: "Test Corp", isin: null, meeting_date: "2025-05-14T00:00:00Z", held: false, meeting_type: "annual", frozen_at: null,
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

const HOUSE_POLICY = { version: 1, name: "House policy", description: null, rules_on: 3, rules_total: 3, example: false, status: "active", author: "system", created_at: null, changed_limits: [], numbers: null } as VotingPolicy;
const LATER: LaterFiling = { accession: "0001-26-000001", checked: false, checked_at: null, checked_by: null, filed_at: "2025-05-05T00:00:00Z", form: "8-K", items: "5.02", url: "https://sec.test/8k" };
const PROFILE: MeetingProfile = {
  cik: "123", company: "Test Corp", ticker: "TC", sector: "Industrials", summary: "A summary of the filings.", meeting_date: "2025-05-14T00:00:00Z", record_date: null,
  figures: { fiscal_year: 2025, revenue: 12e9, revenue_change_pct: 4, operating_income: 2e9, net_income: 1e9, quarter: null, series: [], tsr_pct: 8, peer_tsr_pct: 3 },
  filings: [{ document_id: "D1", filed_at: "2025-04-01T00:00:00Z", form: "DEF 14A", title: "Test Corp proxy statement" }],
  key_figures: { auditor: "KPMG", auditor_tenure_years: 12, ceo_pay: 56e6, ceo_pay_argus: null, ceo_pay_change_pct: 3, ceo_pay_ratio: 420, chair_ceo_combined: false, chair_ceo_fact_id: null, independence_pct: 75, non_audit_fee_pct: null, prior_say_on_pay_support_pct: 90, women_pct: 30 },
  later_filings: [LATER], kept: [], unplaced: [],
};
const YEARS: MeetingProfile = { ...PROFILE, figures: { ...PROFILE.figures!, series: [{ year: 2024, ceo_pay: null, tsr_pct: -12, peer_tsr_pct: 5 }, { year: 2025, ceo_pay: 56e6, ceo_pay_argus: null, tsr_pct: 8, peer_tsr_pct: 3 }] } };

function Where() {
  const l = useLocation();
  return <output aria-label="address">{l.pathname + l.search}</output>;
}
function mount({ sub, search = "", as = ANALYST as typeof ANALYST | typeof VIEWER, reviews = {} as Partial<Reviews>, meeting = MEETING as MeetingDetail | null, profile = PROFILE }: { sub?: string; search?: string; as?: typeof ANALYST | typeof VIEWER; reviews?: Partial<Reviews>; meeting?: MeetingDetail | null; profile?: MeetingProfile } = {}) {
  vi.spyOn(reviewer, "useMe").mockReturnValue(as);
  if (!vi.isMockFunction(policiesApi.list)) vi.spyOn(policiesApi, "list").mockResolvedValue([HOUSE_POLICY]);
  vi.spyOn(votesApi, "version").mockResolvedValue({ positions: [], rules: [] } as never);
  vi.spyOn(deskApi, "profile").mockImplementation(() => Promise.resolve(structuredClone(profile)));
  vi.spyOn(deskApi, "committees").mockResolvedValue([]);
  vi.spyOn(deskApi, "activeFilings").mockResolvedValue([]);
  vi.spyOn(votesApi, "meeting").mockImplementation(() => (meeting ? Promise.resolve(meeting) : Promise.reject(new Error("500: down"))));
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
const click = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const itemRow = (n: number) => within(document.querySelector(`[data-item="M1-${n}"]`) as HTMLElement);
const research = async () => { await screen.findByRole("region", { name: "Ballot" }); };
/** Opens the line of an item: its checks, `Override` and `Facts and sources` stand below it. */
const line = (n: number) => document.querySelector(`[data-item="M1-${n}"]`) as HTMLElement;
const more = (n = 1) => { const name = line(n).querySelector(".pd-pick") as HTMLElement; if (name.getAttribute("aria-expanded") !== "true") fireEvent.click(name); return within(line(n).nextElementSibling as HTMLElement); };
/** What the table says in the column `Engine` or `Your rating`. */
const said = (n: number, column: string) => line(n).querySelector(`[data-l="${column}"]`)?.textContent;
/** Opens `Facts and sources` of an item: its facts, sources, analysis and document go to the panel. */
const details = async (n = 1) => { await research(); fireEvent.click(more(n).getByRole("button", { name: "Facts and sources" })); await screen.findByRole("heading", { name: `Item ${n}` }); };
const savedDialog = () => { HTMLDialogElement.prototype.showModal = function () { this.open = true; }; };
beforeEach(() => { localStorage.clear(); setViewedPolicy("House policy"); savedDialog(); });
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

describe("What the policy asks", () => {
  const asks = (outcome: TraceEntry["outcome"], words: string, over: Partial<TraceEntry> = {}) => measured(trace({ outcome, reason: `mandates 5 is ${words}`, ...over })).asked;
  it.each([ // the words of the engine for `<`, `<=`, `>` and `>=`: when the check fires, and when it passes
    ["below the limit 7", "at or above the limit 4", "at least"],
    ["at or below the limit 5", "above the limit 4", "more than"],
    ["above the limit 4", "within the limit 7", "at most"],
    ["at or above the limit 5", "below the limit 7", "less than"],
  ])("reads the direction from the words and the outcome: %s", (fired, passed, words) => {
    expect(asks("fired", fired)).toBe(`${words} ${fired.slice(-1)}`);
    expect(asks("excepted", fired)).toBe(`${words} ${fired.slice(-1)}`);
    expect(asks("passed", passed)).toBe(`${words} ${passed.slice(-1)}`);
  });

  it("keeps the sum behind a computed value, and names a limit that is another fact", () => {
    expect(measured(trace({ reason: "board_independence_pct 87.5 is at or above the limit 50 (7 of 8 nominees independent × 100 = 87.5; 1 without a usable start year)" })))
      .toEqual({ found: "87.5%", asked: "at least 50%", sum: "7 of 8 nominees independent; 1 without a usable start year" });
    expect(measured(trace({ outcome: "fired", reason: "tsr_gap_pct -31 is below the limit -20 ((69 - 100) / 100 × 100 = -31)" }))).toMatchObject({ found: "-31%", asked: "at least -20%", sum: "(69 - 100) / 100" });
    expect(asks("passed", "within the limit 7 (attendance_pct)")).toMatch(/^at most 7 \(Meeting attendance/);
  });

  it("asks for nothing where a rule speaks for the item or hands it to a person", () => {
    expect(asks("fired", "above the limit 4", { result: "for" })).toBe("");
    expect(asks("fired", "above the limit 4", { result: "refer" })).toBe("");
  });
});

describe("Facts of an item", () => {
  it("shows a company fact no check read on the item it is about", () => {
    const [ratio, dissent, board] = ["non_audit_fees", "prior_say_on_pay_support_pct", "board_independence_pct"].map((fact_key) => fact({ fact_id: fact_key, fact_key, director_name: null }));
    const of = (kind: string) => itemFacts({ ...MEETING, facts: [ratio, dissent, board] }, item(9, "x", null, { kind })).map((f) => f.fact_id);
    expect([of("auditor_ratification"), of("say_on_pay"), of("director_election"), of("other")]).toEqual([["non_audit_fees"], ["prior_say_on_pay_support_pct"], ["board_independence_pct"], []]);
  });
});


describe("Research & Ballot", () => {
  it("puts the company, the figures as charts, the filings and the ballot in this order", async () => { // AC-83
    mount({ sub: "research", search: OPEN, profile: YEARS });
    await research();
    const ballot = screen.getByRole("region", { name: "Ballot" });
    const parts = [screen.getByRole("heading", { name: "Test Corp" }), screen.getByRole("region", { name: "Governance" }), screen.getByRole("region", { name: "Filings" }), ballot];
    expect(parts.slice(1).every((part, i) => parts[i].compareDocumentPosition(part) & Node.DOCUMENT_POSITION_FOLLOWING)).toBe(true);
    expect(within(parts[1]).getByText("75%")).toBeTruthy();
    expect(screen.getByText("2025: $56m, +3%")).toBeTruthy();
    expect(within(ballot).getAllByRole("button", { expanded: false }).map((b) => b.textContent)).toEqual(["Elect Anna Berg", "Advisory vote on pay", "Report on pay gaps"]);
  });

  it("puts the company's logo in front of its name, found by registry id or else by ISIN", async () => { // spec company-logos
    const logo = vi.spyOn(companyLogos, "useCompanyLogo").mockReturnValue({ tile: { current: null }, logo: { image: "data:image/webp;base64,AAAA", wide: true } });
    mount({ sub: "research", search: OPEN, meeting: { ...MEETING, company_uuid: "c1", isin: "US0000000001" } });
    const name = await screen.findByRole("heading", { name: "Test Corp" }); // the logo adds nothing to the name that is read out
    expect(name.firstElementChild!.querySelector("img")).toBeTruthy();
    expect(logo).toHaveBeenLastCalledWith("c1");
    cleanup();
    mount({ sub: "research", search: OPEN, meeting: { ...MEETING, isin: "US0000000001" } });
    await screen.findByRole("heading", { name: "Test Corp" });
    expect(logo).toHaveBeenLastCalledWith("US0000000001");
  });

  it("draws the policy's limit on a bar, and keeps it back while the recommendation is hidden", async () => {
    const checked = trace({ issue_id: "audit.auditor_tenure", outcome: "fired", reason: "auditor_tenure_years 12 is above the limit 10" });
    mount({ sub: "research", search: OPEN, meeting: { ...MEETING, items: [item(1, "Ratify KPMG", rec(1, { policy_direction: "against", trace: [checked] }))] } as MeetingDetail });
    await research();
    const governance = within(screen.getByRole("region", { name: "Governance" }));
    expect(governance.getByText("at most 10 years")).toBeTruthy();
    expect(document.querySelector('[data-tip^="Auditor in office"][fill="var(--arp-red)"]')).toBeTruthy();
    fireEvent.click(screen.getByLabelText("Hide the recommendation until I have rated"));
    expect(governance.queryByText("at most 10 years")).toBeNull();
    expect(document.querySelector('[fill="var(--arp-red)"]')).toBeNull();
  });

  it("reads the limit of a computed fact, and turns the limit on the votes against into one on the votes for", async () => {
    const checked = [
      trace({ issue_id: "board.independence", reason: "board_independence_pct 87.5 is at or above the limit 50 (7 of 8 nominees independent × 100 = 87.5)" }),
      trace({ issue_id: "board.responsiveness", outcome: "fired", reason: "prior_say_on_pay_dissent_pct 10 is at or above the limit 10" }),
    ];
    mount({ sub: "research", search: OPEN, meeting: { ...MEETING, items: [item(1, "Elect Anna Berg", rec(1, { trace: checked }))] } as MeetingDetail });
    await research();
    expect(screen.getByText("at least 50%")).toBeTruthy();
    expect(screen.getByText("more than 90%")).toBeTruthy();
    expect(document.querySelector('[data-tip^="Say-on-pay last year"][fill="var(--arp-red)"]')).toBeTruthy(); // 90 is not more than 90
  });

  it("does not call a rule that speaks for an item against policy, and names management's recommendation in the line", async () => {
    mount({ sub: "research", search: OPEN, meeting: { ...MEETING, items: [item(1, "Lobbying report", rec(1, { trace: [trace({ issue_id: "gov.lobbying_political", outcome: "fired", result: "for", reason: "item_text contains lobbying" })] }), { management_recommendation: "against" })] } as MeetingDetail });
    await research();
    expect(more(1).getByText("Speaks for it")).toBeTruthy();
    expect(screen.queryByText("Against policy")).toBeNull();
    expect(itemRow(1).getByText("Management: Against")).toBeTruthy();
  });

  it("moves the focus to the next item when a rating takes the item out of the filter", async () => {
    const state = mount({ sub: "research", search: OPEN, meeting: { ...MEETING, items: [1, 2].map((n) => item(n, `Elect ${n}`, rec(n, { policy_direction: "refer" }))) } as MeetingDetail });
    vi.spyOn(reviewsApi, "rate").mockImplementation(async (id, body) => { state.ratings[id] = rating({ direction: body.direction }); return {} as never; });
    await research();
    click("Open 2");
    for (const n of [1, 2]) {
      itemRow(n).getByRole("button", { name: "Decide" }).focus();
      fireEvent.click(itemRow(n).getByRole("button", { name: "Decide" }));
      fireEvent.change(screen.getByLabelText("Correct recommendation"), { target: { value: "for" } });
      fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "Fine." } });
      fireEvent.click(screen.getByRole("button", { name: "Save correction" }));
      await waitFor(() => expect(line(n)).toBeNull());
      await waitFor(() => expect(document.activeElement).toBe(n === 1 ? itemRow(2).getByRole("button", { name: "Decide" }) : screen.getByRole("button", { name: "Open 0" })));
    }
  });

  it("shows every chart as a table with the same figures, and names the years without a value", async () => {
    mount({ sub: "research", search: OPEN, profile: YEARS });
    await research();
    const rows = (name: string) => {
      const chart = within(screen.getByRole("region", { name }));
      fireEvent.click(chart.getByRole("button", { name: "Table" }));
      return chart.getAllByRole("row").slice(1).map((row) => [...row.children].map((c) => c.textContent));
    };
    expect(screen.getByText("Not found for 2024.")).toBeTruthy();
    expect(rows("CEO pay")).toEqual([["2024", "Not found"], ["2025", "$56m"]]);
    expect(rows("Shareholder return per year")).toEqual([["2024", "-12%", "5%"], ["2025", "8%", "3%"]]);
    expect(rows("Governance")).toContainEqual(["Women on the board", "30%", "–"]);
  });

  it("gives the pay and the return as figures when the filing has no table of years", async () => {
    mount({ sub: "research", search: OPEN });
    await research();
    expect(screen.queryByRole("region", { name: "CEO pay" })).toBeNull();
    expect(screen.getByText("$56m").previousElementSibling?.textContent).toBe("CEO pay");
    expect(screen.getByText("peer group 3%")).toBeTruthy();
  });

  it("says what ARP has already read: Combined with its page, and the CEO pay in review as a link into Argus", async () => {  // six-severe-ux-findings AC-59
    const key = { ...PROFILE.key_figures, ceo_pay: null, ceo_pay_ratio: null, chair_ceo_combined: true, chair_ceo_fact_id: "F7", ceo_pay_argus: { run_id: "run_1", item_key: "TC1:fp_exec_total_pay:2025-12-31", value: null } };
    const roles = fact({ fact_id: "F7", fact_key: "roles", director_name: "Carl Dahl", value_num: null, value_text: "board_chair", page: 17, quote: "combined positions of Chair of the Board and CEO" });
    mount({ sub: "research", search: OPEN, profile: { ...PROFILE, key_figures: key }, meeting: { ...MEETING, facts: [fact(), roles] } as MeetingDetail });
    await research();
    expect(screen.getByText("Combined")).toBeTruthy();
    expect(screen.getByRole("link", { name: "In review" }).getAttribute("href")).toBe("#/argus/review/run_1/TC1%3Afp_exec_total_pay%3A2025-12-31");
    expect(screen.getByText("Read, not checked yet")).toBeTruthy();
    expect(screen.getByText("CEO pay to median employee").nextElementSibling?.textContent).toBe("Not found");
    fireEvent.click(screen.getByRole("button", { name: "Proxy statement, p. 17" }));
    await screen.findByRole("heading", { name: "Chair and CEO" });
    expect(screen.getByText(/Page 17, /)).toBeTruthy();
  });

  it("shows the amount of a CEO pay that was checked in Argus, and no amount before", async () => {  // AC-72
    const key = { ...PROFILE.key_figures, ceo_pay: null, ceo_pay_argus: { run_id: "run_1", item_key: "k1", value: 14_945_471 } };
    mount({ sub: "research", search: OPEN, profile: { ...PROFILE, key_figures: key } });
    await research();
    expect(screen.getByText("$14.9m")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Checked in Argus" }).getAttribute("href")).toBe("#/argus/review/run_1/k1");
    expect(screen.queryByText("In review")).toBeNull();
  });

  it("puts the Argus pay in place of 'Not found for <year>' when the filing has a table of years", async () => {
    const key = { ...YEARS.key_figures, ceo_pay_argus: { run_id: "run_1", item_key: "k1", value: null }, ceo_pay: null };
    mount({ sub: "research", search: OPEN, profile: { ...YEARS, key_figures: key } });
    await research();
    expect(screen.queryByText("Not found for 2024.")).toBeNull();
    expect(screen.getByRole("link", { name: "In review" })).toBeTruthy();
  });

  it("filters the ballot by what the answer is", async () => {
    mount({ sub: "research", search: OPEN });
    await research();
    click("Against 1");
    expect([line(1), line(2)].map(Boolean)).toEqual([true, false]);
    click("Open 2");
    expect([line(1), line(2), line(3)].map(Boolean)).toEqual([false, true, true]);
  });

  it("says at a meeting that is over that nothing waits, and calls an open item not decided", async () => { // AC-23, AC-24, AC-25, AC-72
    const over = { ...MEETING, held: true } as MeetingDetail;
    mount({ sub: "research", search: OPEN, meeting: over });
    await research();
    expect(screen.getByText("The meeting was on 14 May 2025. Nothing waits for you. You can still record a rating.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Open \d/ })).toBeNull();
    expect(said(2, "Engine")).toBe("Not decided");
    expect(line(2).querySelector('[data-l="Engine"] .pd-vote')?.getAttribute("data-vote")).toBe("undecided");
    expect(said(3, "Engine")).toBe("–");
    click("Not decided 2");
    expect([line(1), line(2), line(3)].map(Boolean)).toEqual([false, true, true]);
    cleanup();
    mount({ sub: "research", search: OPEN, meeting: over, as: VIEWER });
    await research();
    expect(screen.getByText("The meeting was on 14 May 2025. Nothing waits for you.")).toBeTruthy();
    cleanup();
    const asked = { ...over, items: [over.items[0], { ...over.items[1], recommendation: { ...over.items[1].recommendation!, status: "override_requested" } }, over.items[2]] } as MeetingDetail;
    mount({ sub: "research", search: OPEN, meeting: asked });
    await research();
    expect(screen.getByText("The meeting was on 14 May 2025. 1 override waits for a second person. You can still record a rating.")).toBeTruthy();
  });

  it("keeps the filter Open and no line about the day at a meeting that is not over", async () => { // AC-27
    mount({ sub: "research", search: OPEN });
    await research();
    expect(screen.getByRole("button", { name: "Open 2" })).toBeTruthy();
    expect(screen.queryByText(/The meeting was on/)).toBeNull();
  });

  it("opens the newest meeting when none is named, and says when there is none", async () => {
    vi.spyOn(reviewsApi, "meetings").mockResolvedValue({ meetings: [{ meeting_id: "M0", company_name: "Old", meeting_date: "2024-05-14T00:00:00Z" }, { meeting_id: "M1", company_name: "Test Corp", meeting_date: "2025-05-14T00:00:00Z" }] as never, total_meetings: 2 });
    mount({ sub: "research" });
    await research();
    expect(screen.getByLabelText("address").textContent).toBe("/proxybeacon/research?meeting=M1");
    cleanup();
    vi.spyOn(reviewsApi, "meetings").mockResolvedValue({ meetings: [], total_meetings: 0 });
    mount({ sub: "research" });
    expect(await screen.findByText("No finished research yet.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open the Overview" })).toBeTruthy();
  });

  it("says when a meeting could not be loaded", async () => {
    mount({ sub: "research", search: OPEN, meeting: null });
    expect(await screen.findByText(/The meeting could not be loaded/, undefined, { timeout: 5000 })).toBeTruthy();
  });

  it("shows the engine and the final answer, the rule that decided and its quote", async () => {
    mount({ sub: "research", search: OPEN });
    await research();
    expect(said(1, "Engine")).toBe("Against");
    expect(said(1, "Your rating")).toBe("–");
    expect(itemRow(1).getByText(/^Attendance/)).toBeTruthy();
    const one = more(1);
    expect(one.getByText("Against policy")).toBeTruthy();
    expect(one.queryByRole("button", { name: "Original" })).toBeNull();
    fireEvent.click(one.getByRole("button", { name: "Page 2" }));
    expect(one.getByRole("button", { name: "Original" }).getAttribute("aria-pressed")).toBe("true"); // the page first, the text on a press
    fireEvent.click(one.getByRole("button", { name: "Passage" }));
    expect(one.getByText("“attended 70% of meetings”")).toBeTruthy();
    fireEvent.click(one.getByRole("button", { name: "Open in the filing" }));
    expect(await screen.findByRole("heading", { name: "Item 1" })).toBeTruthy();
    expect(said(2, "Engine")).toBe("Open");
    expect(more(2).getByText("Not checked")).toBeTruthy();
  });

  it("overrides an item, keeps the engine's answer, and takes the rating back", async () => { // AC-80, AC-81
    const state = mount({ sub: "research", search: OPEN });
    const rate = vi.spyOn(reviewsApi, "rate").mockImplementation(async (id, body) => { state.ratings[id] = rating({ direction: body.direction, confirmed: !body.cause, cause: body.cause ?? null, reason: body.reason ?? null }); return {} as never; });
    const withdraw = vi.spyOn(reviewsApi, "withdraw").mockImplementation(async (id) => { delete state.ratings[id]; return {} as never; });
    await research();
    fireEvent.click(more(1).getByRole("button", { name: "Override" }));
    expect((screen.getByLabelText("Correct recommendation") as HTMLSelectElement).value).toBe("for");
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "The filing says 96 percent." } });
    fireEvent.click(screen.getByRole("button", { name: "Save correction" }));
    await waitFor(() => expect(said(1, "Your rating")).toBe("For"));
    expect(more(1).getByText(/^Corrected to/).textContent).toBe("Corrected to For by analyst1: The filing says 96 percent.");
    expect(rate).toHaveBeenCalledWith("M1-1", expect.objectContaining({ direction: "for", cause: "judgement", reason: "The filing says 96 percent." }));
    expect(said(1, "Engine")).toBe("Against");
    fireEvent.click(itemRow(1).getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(said(1, "Your rating")).toBe("–"));
    expect(withdraw).toHaveBeenCalledWith("M1-1");
  });

  it("decides an open item and confirms an item the engine decided", async () => { // AC-94, AC-95
    const state = mount({ sub: "research", search: OPEN });
    const rate = vi.spyOn(reviewsApi, "rate").mockImplementation(async (id, body) => { state.ratings[id] = rating({ direction: body.direction, confirmed: !body.cause, cause: body.cause ?? null, reason: body.reason ?? null }); return {} as never; });
    await research();
    fireEvent.click(itemRow(2).getByRole("button", { name: "Decide" }));
    expect((screen.getByLabelText("Correct recommendation") as HTMLSelectElement).value).toBe(""); // the engine left it open, so nothing is proposed
    fireEvent.click(screen.getByRole("button", { name: "Save correction" }));
    expect(rate).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText("Correct recommendation"), { target: { value: "against" } });
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "Pay is far above peers." } });
    fireEvent.click(screen.getByRole("button", { name: "Save correction" }));
    await waitFor(() => expect(said(2, "Your rating")).toBe("Against"));
    expect(more(2).getByText(/^Corrected to/)).toBeTruthy();
    expect(rate).toHaveBeenCalledWith("M1-2", expect.objectContaining({ direction: "against", cause: "judgement" }));
    itemRow(1).getByRole("button", { name: "Confirm" }).focus();
    fireEvent.click(itemRow(1).getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(said(1, "Your rating")).toBe("Against"));
    await waitFor(() => expect(document.activeElement?.closest("[data-item]")?.getAttribute("data-item")).toBe("M1-1")); // the pressed button went away
    expect(more(1).getByText("Confirmed by analyst1.")).toBeTruthy();
    expect(rate).toHaveBeenCalledWith("M1-1", { direction: "against" });
  });

  it("says what a refused rating needs, and keeps the form open", async () => {
    mount({ sub: "research", search: OPEN });
    vi.spyOn(reviewsApi, "rate").mockRejectedValue(new Error("422: Write a reason"));
    await research();
    fireEvent.click(itemRow(2).getByRole("button", { name: "Decide" }));
    fireEvent.change(screen.getByLabelText("Correct recommendation"), { target: { value: "against" } });
    fireEvent.click(screen.getByRole("button", { name: "Save correction" }));
    expect(await screen.findByText(/Write a reason. It is what improves the approach./)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Save correction" })).toBeTruthy();
  });

  it("offers once to evaluate the meeting when an item has no recommendation", async () => {
    mount({ sub: "research", search: OPEN });
    const evaluate = vi.spyOn(votesApi, "evaluate").mockResolvedValue({} as never);
    await research();
    expect(itemRow(3).getByText("Not evaluated")).toBeTruthy();
    expect(screen.getByText(/^The house policy has not looked at \d+ of \d+ items? yet\.$/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Evaluate the meeting" })); // one for the meeting: a second would make this fail
    await waitFor(() => expect(evaluate).toHaveBeenCalledWith("M1"));
  });

  it("says when open recommendations come from an earlier house policy, and evaluates them again", async () => {
    vi.spyOn(policiesApi, "list").mockResolvedValue([{ ...HOUSE_POLICY, version: 7 }]);
    mount({ sub: "research", search: OPEN });
    const evaluate = vi.spyOn(votesApi, "evaluate").mockResolvedValue({} as never);
    expect(await screen.findByText("2 recommendations come from an earlier version of the house policy.")).toBeTruthy();
    click("Evaluate again");
    await waitFor(() => expect(evaluate).toHaveBeenCalledWith("M1"));
  });

  it("does not ask for a new evaluation when the versions match, the person signed or the meeting is frozen", async () => {
    const at = (policy_version: number, status: Recommendation["status"]) => ({ ...MEETING, items: [item(1, "Elect Anna Berg", rec(1, { policy_version, status }))] }) as MeetingDetail;
    for (const meeting of [at(1, "evaluated"), at(0, "approved"), { ...at(0, "evaluated"), frozen_at: "2025-05-01T00:00:00Z" } as MeetingDetail]) {
      mount({ sub: "research", search: OPEN, meeting });
      await research();
      expect(screen.queryByText(/earlier version of the house policy/)).toBeNull();
      cleanup();
    }
  });

  it("marks a fact as wrong from Details, asks for the reason and saves the correction", async () => { // AC-86
    const state = mount({ sub: "research", search: OPEN });
    vi.spyOn(reviewsApi, "checkFact").mockResolvedValue({} as never);
    const rate = vi.spyOn(reviewsApi, "rate").mockImplementation(async (id, body) => { state.ratings[id] = rating({ direction: body.direction, confirmed: false, cause: body.cause ?? null, reason: body.reason ?? null }); return {} as never; });
    await details(1);
    fireEvent.click(within(screen.getByRole("region", { name: "Facts" })).getByRole("button", { name: "Wrong" }));
    fireEvent.change(await screen.findByLabelText("Reason"), { target: { value: "The filing says 96 percent." } });
    fireEvent.click(screen.getByRole("button", { name: "Save correction" }));
    await waitFor(() => expect(rate).toHaveBeenCalledWith("M1-1", expect.objectContaining({ cause: "fact_wrong", fact_id: "F1", reason: "The filing says 96 percent." })));
  });

  it("reports a missing fact from Details", async () => {
    mount({ sub: "research", search: OPEN });
    await details(2);
    fireEvent.click(within(screen.getByRole("region", { name: "Facts" })).getByRole("button", { name: "Report CEO pay compared with peers" }));
    expect((await screen.findByLabelText("What was wrong") as HTMLSelectElement).value).toBe("fact_missing");
  });

  it("gives a viewer nothing to press but Facts and sources", async () => { // AC-87
    mount({ sub: "research", search: OPEN, as: VIEWER });
    await details(1);
    for (const name of [/^Decide$/, /^Override$/, /^Confirm$/, /^Right$/, /^Wrong$/, /^Mark as checked$/]) expect(screen.queryByRole("button", { name })).toBeNull();
    expect(screen.getByText(/Rating it needs the analyst role/)).toBeTruthy();
  });

  it("hides the recommendation until the item is rated", async () => { // AC-85
    const state = mount({ sub: "research", search: OPEN });
    await research();
    fireEvent.click(screen.getByLabelText("Hide the recommendation until I have rated"));
    expect([1, 2, 3].map((n) => said(n, "Engine"))).toEqual(["–", "–", "–"]);
    expect(screen.queryByText(/^Attendance/)).toBeNull();
    expect(more(1).queryByText("Against policy")).toBeNull();
    expect(screen.queryByRole("button", { name: /^(Against|Open) \d/ })).toBeNull(); // the counts would give it away
    expect(screen.getByText(/^0 of 3 rated/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Generate research memo" })).toBeNull();
    expect([1, 2, 3].map((n) => said(n, "Management"))).toEqual(["For", "For", "For"]);
    cleanup();
    state.ratings["M1-1"] = rating();
    mount({ sub: "research", search: OPEN, reviews: { ratings: { "M1-1": rating() } } });
    await research();
    expect(said(1, "Engine")).toBe("Against");
    expect(said(2, "Engine")).toBe("–");
  });

  it("asks for the rating before it shows the recommendation, then for the cause when they differ", async () => {
    mount({ sub: "research", search: OPEN });
    const rate = vi.spyOn(reviewsApi, "rate").mockRejectedValueOnce(new Error("422: Say what was wrong")).mockResolvedValue({} as never);
    await research();
    fireEvent.click(screen.getByLabelText("Hide the recommendation until I have rated"));
    fireEvent.click(itemRow(1).getByRole("button", { name: "Decide" }));
    fireEvent.change(screen.getByLabelText("Your recommendation"), { target: { value: "for" } });
    fireEvent.click(screen.getByRole("button", { name: "Save rating" }));
    expect(await screen.findByText(/The house policy recommends something else/)).toBeTruthy();
    expect(await screen.findByLabelText("What was wrong")).toBeTruthy();
    expect(rate).toHaveBeenCalledWith("M1-1", { direction: "for" });
  });

  it("starts the form without a direction while the recommendation is hidden", async () => {
    mount({ sub: "research", search: OPEN });
    await research();
    fireEvent.click(screen.getByLabelText("Hide the recommendation until I have rated"));
    fireEvent.click(itemRow(2).getByRole("button", { name: "Decide" }));
    expect((screen.getByLabelText("Your recommendation") as HTMLSelectElement).value).toBe(""); // the engine has no answer on item 2: a start on its opposite would give it away
  });

  it("marks a later filing as checked, and shows who checked it", async () => { // AC-97
    mount({ sub: "research", search: OPEN });
    const check = vi.spyOn(deskApi, "checkLater").mockResolvedValue({} as never);
    await research();
    expect(screen.getByRole("link", { name: /Change of directors or officers \(8-K\)/ })).toBeTruthy();
    expect(screen.getByText(/Read it before you recommend/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Mark as checked" }));
    await waitFor(() => expect(check).toHaveBeenCalledWith("M1", "0001-26-000001", true));
    cleanup();
    mount({ sub: "research", search: OPEN, profile: { ...PROFILE, later_filings: [{ ...LATER, checked: true, checked_by: "analyst1", checked_at: "2025-05-06T00:00:00Z" }] } });
    expect(await screen.findByText(/Checked by analyst1, /)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Mark as checked" })).toBeNull();
  });

  it("looks for later filings and shows the findings no item carries", async () => {
    mount({ sub: "research", search: OPEN, profile: { ...PROFILE, unplaced: [{ kind: "next_election", rule_id: "board.attendance", reason: "Not up for election.", persons: ["Bo Lind"] }] as never, kept: [{ kind: "no_item", rule_id: "pay.quantum", reason: "No pay vote." }] as never } });
    const look = vi.spyOn(deskApi, "laterFilings").mockResolvedValue([]);
    await research();
    expect(screen.getByRole("region", { name: "Findings without a ballot item" })).toBeTruthy();
    expect(screen.getByText(/Bo Lind/)).toBeTruthy();
    expect(screen.getByText(/from an earlier meeting/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Look for later filings" }));
    await waitFor(() => expect(look).toHaveBeenCalledWith("M1"));
  });

  it("enters a committee with its chair and quote, and lists it", async () => { // AC-82
    mount({ sub: "research", search: OPEN });
    const put = vi.spyOn(deskApi, "putCommittees").mockResolvedValue([]);
    await research();
    click("Committees");
    expect(await screen.findByText("No committee entered yet.")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "EHS Committee" } });
    fireEvent.click(screen.getByLabelText("Environment"));
    await typeAndPick(screen.getByLabelText("Chair"), "ann", "Anna Berg"); // the chair is typed or picked from the ballot's names
    expect((screen.getByLabelText("Chair") as HTMLInputElement).value).toBe("Anna Berg");
    fireEvent.click(screen.getByLabelText("Anna Berg"));
    fireEvent.change(screen.getByLabelText("Other members"), { target: { value: "Bo Lind, Cy Moe" } });
    fireEvent.change(screen.getByLabelText("Quote from the proxy statement"), { target: { value: "The EHS Committee is chaired by Anna Berg." } });
    fireEvent.click(screen.getByRole("button", { name: "Save committee" }));
    await waitFor(() => expect(put).toHaveBeenCalledWith("M1", [expect.objectContaining({ name: "EHS Committee", topics: ["environment"], chair: "Anna Berg", members: ["Anna Berg", "Bo Lind", "Cy Moe"], document_id: "D1" })]));
    cleanup();
    vi.spyOn(deskApi, "committees").mockResolvedValue([{ name: "EHS Committee", topics: ["environment"], chair: "Anna Berg", members: [], document_id: "D1", page: 19, quote: "The EHS Committee is chaired by Anna Berg.", by: "analyst1", at: "2025-05-02T00:00:00Z" }]);
    mount({ sub: "research", search: OPEN });
    vi.spyOn(deskApi, "committees").mockResolvedValue([{ name: "EHS Committee", topics: ["environment"], chair: "Anna Berg", members: [], document_id: "D1", page: 19, quote: "The EHS Committee is chaired by Anna Berg.", by: "analyst1", at: "2025-05-02T00:00:00Z" }]);
    await research();
    click("Committees");
    expect(await screen.findByText("Chair: Anna Berg")).toBeTruthy();
    expect(screen.getByText("Entered by analyst1")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Proxy statement, page 19", expanded: true })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Passage" }));
    expect(screen.getByText("“The EHS Committee is chaired by Anna Berg.”")).toBeTruthy();
  });

  it("offers the ballot\u2019s names for the chair, says when a typed name is not on it, and edits a committee", async () => {
    mount({ sub: "research", search: OPEN });
    const put = vi.spyOn(deskApi, "putCommittees").mockResolvedValue([]);
    const existing = { name: "Audit Committee", topics: ["audit"], chair: "Dee Fox", members: ["Anna Berg", "Eli Roe"], document_id: "D1", page: null, quote: "Dee Fox chairs it.", by: "analyst1", at: "2025-05-02T00:00:00Z" };
    vi.spyOn(deskApi, "committees").mockResolvedValue([existing] as never);
    await research();
    click("Committees");
    fireEvent.click(within((await screen.findByText("Audit Committee")).closest("li") as HTMLElement).getByRole("button", { name: "Edit" }));
    expect((screen.getByLabelText("Chair") as HTMLInputElement).value).toBe("Dee Fox");
    expect(screen.getByText(/not a nominee on the ballot/)).toBeTruthy();
    expect((screen.getByLabelText("Anna Berg") as HTMLInputElement).checked).toBe(true);
    expect((screen.getByLabelText("Other members") as HTMLInputElement).value).toBe("Eli Roe");
    fireEvent.click(screen.getByRole("button", { name: "Save committee" }));
    await waitFor(() => expect(put).toHaveBeenCalledWith("M1", [expect.objectContaining({ chair: "Dee Fox", members: ["Anna Berg", "Eli Roe"] })]));
    await waitFor(() => expect((screen.getByRole("button", { name: "Remove" }) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(screen.getByRole("button", { name: "Remove" }));
    await waitFor(() => expect(put).toHaveBeenLastCalledWith("M1", []));
  });

  it("writes the research memo for the policy being viewed in a window with an export", async () => {
    mount({ sub: "research", search: OPEN });
    const memo = vi.spyOn(deskApi, "memo").mockResolvedValue("PROXY RESEARCH MEMO: TEST CORP\nPolicy: House policy, version 1\n\n1. FINANCIALS AND BOARD\n• Revenue: $12bn in 2025");
    const file = vi.spyOn(deskApi, "memoFile").mockResolvedValue();
    await research();
    screen.getByRole("button", { name: "Generate research memo" }).focus();
    click("Generate research memo");
    expect(screen.queryByRole("dialog")).toBeNull(); // written first, then shown in its full size
    const dialog = within(await screen.findByRole("dialog", { name: "Research memo: Test Corp" }));
    expect(await dialog.findByText("Revenue: $12bn in 2025")).toBeTruthy();
    expect(dialog.getByRole("heading", { name: "Financials and board" })).toBeTruthy();
    expect(memo).toHaveBeenCalledWith("M1", null);
    fireEvent.click(dialog.getByRole("button", { name: "Export" }));
    fireEvent.click(await screen.findByRole("menuitem", { name: "Word" }));
    await waitFor(() => expect(file).toHaveBeenCalledWith("M1", null, "docx"));
    fireEvent.click(dialog.getByRole("button", { name: "Close" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Generate research memo" })); // back where it was opened
  });

  it("says when the memo cannot be copied, and gives the focus back after an export", async () => {
    mount({ sub: "research", search: OPEN });
    vi.spyOn(deskApi, "memo").mockResolvedValue("PROXY RESEARCH MEMO: TEST CORP\nPolicy: House policy, version 1\n\n1. BOARD\n• Women: 30%");
    vi.spyOn(deskApi, "memoFile").mockImplementation(() => new Promise((done) => setTimeout(done, 20)));
    await research();
    click("Generate research memo");
    const dialog = within(await screen.findByRole("dialog"));
    fireEvent.click(await dialog.findByRole("button", { name: "Export" }));
    fireEvent.click(await screen.findByRole("menuitem", { name: "Copy the text" })); // jsdom has no clipboard, like a page without https
    expect(await dialog.findByText(/The browser did not allow the copy/)).toBeTruthy();
    fireEvent.click(dialog.getByRole("button", { name: "Export" }));
    fireEvent.click(await screen.findByRole("menuitem", { name: "PDF" }));
    const button = dialog.getByRole("button", { name: "Export" }) as HTMLButtonElement;
    await waitFor(() => expect(button.disabled).toBe(true));
    button.blur(); // a browser takes the focus from a locked button, jsdom does not
    await waitFor(() => expect(document.activeElement).toBe(button));
  });

  it("says that another policy is still being worked out, and when it could not be", async () => {
    vi.spyOn(policiesApi, "list").mockResolvedValue([HOUSE_POLICY, { ...HOUSE_POLICY, version: 2, name: "Strict board", status: "own" } as VotingPolicy]);
    let fail = (_: Error) => {};
    vi.spyOn(engineApi, "evaluationsOn").mockReturnValue(new Promise((_, no) => { fail = no; }));
    setViewedPolicy("Strict board");
    mount({ sub: "research", search: OPEN });
    await research();
    await waitFor(() => expect(itemRow(1).getByText("Checking…")).toBeTruthy());
    expect(more(1).queryByText("No rule of the policy checks this item.")).toBeNull();
    await waitFor(() => expect(engineApi.evaluationsOn).toHaveBeenCalled());
    fail(new Error("422: a rule is wrong"));
    expect(await screen.findByText(/Strict board could not be worked out/)).toBeTruthy();
    expect(itemRow(1).getByText("Not evaluated")).toBeTruthy();
  });

  it("shows another policy's answer, and decides only for the house policy", async () => {
    const STRICT = { ...HOUSE_POLICY, version: 2, name: "Strict board", status: "own" } as VotingPolicy;
    vi.spyOn(policiesApi, "list").mockResolvedValue([HOUSE_POLICY, STRICT]);
    vi.spyOn(engineApi, "evaluationsOn").mockResolvedValue({ meetings: [{ meeting_id: "M1", items: [{ item_id: "M1-1", direction: "for", trace: [] }, { item_id: "M1-2", direction: "against", trace: [] }, { item_id: "M1-3", direction: "refer", trace: [] }], unplaced: [] }] } as never);
    setViewedPolicy("Strict board");
    mount({ sub: "research", search: OPEN });
    await research();
    await waitFor(() => expect(said(1, "Engine")).toBe("For"));
    expect(screen.getByText("Strict board")).toBeTruthy();
    expect(screen.getByText(/Switch to the house policy to decide/)).toBeTruthy();
    expect((itemRow(3).getByRole("button", { name: "Decide" }) as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("Corrections", () => {
  it("lists them, filters by what was wrong and sends a wrong fact back", async () => { // AC-30
    const rule = correction({ item_id: "M1-2", description: "Advisory vote on pay", cause: "rule_misfit", fact_key: null, rule_id: "pay.quantum", would_change: 0, changes: [], now: null });
    vi.spyOn(reviewsApi, "corrections").mockResolvedValue([correction(), rule, correction({ item_id: "M1-3", description: "Report on pay gaps", cause: "judgement", fact_key: null, would_change: null, changes: [], status: "sent_to_argus" })]);
    mount({ sub: "corrections" });
    expect(await screen.findByText("3 corrections, 2 not used yet.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Corrections (3)" }).getAttribute("aria-pressed")).toBe("true");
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
    expect(document.querySelector(".empty-card a")?.getAttribute("href")).toBe("#/proxybeacon/research");
    cleanup();
    vi.spyOn(reviewsApi, "corrections").mockRejectedValue(new Error("500: down"));
    mount({ sub: "corrections" });
    expect(await screen.findByText(/The corrections could not be loaded/, undefined, { timeout: 5000 })).toBeTruthy();
  });

  it("has five tabs, and the older addresses open the new screens", async () => { // AC-84
    vi.spyOn(reviewsApi, "meetings").mockResolvedValue({ meetings: [], total_meetings: 0 });
    mount({ sub: "ballots" });
    expect(within(screen.getByRole("navigation", { name: "Proxy Desk" })).getAllByRole("link").map((l) => l.textContent)).toEqual(["Overview & Ingestion", "Research & Ballot", "Voting Policy Engine", "Audit Trail & Export", "Voting Analytics", "What-If Simulator"]);
    expect(screen.getByRole("link", { name: "Overview & Ingestion" }).getAttribute("aria-current")).toBe("page");
    cleanup();
    mount({ sub: "ballots", search: OPEN }); // an old address with a meeting opens its Research & Ballot
    expect(await screen.findByRole("button", { name: "Elect Anna Berg" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Research & Ballot" }).getAttribute("aria-current")).toBe("page");
    cleanup();
    mount({ sub: "corrections" });
    expect(await screen.findByRole("button", { name: /^Corrections/ })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Audit Trail & Export" }).getAttribute("aria-current")).toBe("page");
  });
});

describe("Analysis", () => {
  const analysis = (over = {}) => ({ item_id: "M1-1", status: null, started_by: null, queued_at: null, finished_at: null, error: null, model: null, answers: [], questions: 5, ...over }) as Awaited<ReturnType<typeof votesApi.analysis>>;
  const answer = (over = {}) => ({ question_id: "q1", question: "Is the pay linked to targets?", status: "answered", value: "yes", text: "Yes, to two targets.", document_id: "D1", document: "Test Corp proxy statement", quote: "two performance targets", ...over });

  it("writes the analysis and shows each answer with its quote", async () => {
    const read = vi.spyOn(votesApi, "analysis").mockResolvedValue(analysis());
    const write = vi.spyOn(votesApi, "writeAnalysis").mockResolvedValue({ item_id: "M1-1", status: "queued" });
    mount({ sub: "research", search: OPEN });
    await details();
    const button = await screen.findByRole("button", { name: "Write the analysis" });
    read.mockResolvedValue(analysis({ status: "running" }));
    fireEvent.click(button);
    expect((await screen.findByRole("button", { name: "Write the analysis", busy: true }) as HTMLButtonElement).disabled).toBe(true);
    expect(write).toHaveBeenCalledWith("M1-1");
    read.mockResolvedValue(analysis({ status: "done", finished_at: "2025-05-02T00:00:00Z", model: "a-model", answers: [answer(), answer({ question_id: "q2", question: "Were there one-off awards?", status: "not_found", text: "", quote: null, document: null })] }));
    expect(await screen.findByText("Yes, to two targets.", undefined, { timeout: 5000 })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Test Corp proxy statement", expanded: true })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Passage" }));
    expect(screen.getByText("“two performance targets”")).toBeTruthy();
    expect(screen.getByText("Not found in the documents.")).toBeTruthy();
    expect(screen.getByText(/^Written by a-model on 2 May 2025/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Write the analysis again" })).toBeTruthy();
  });

  it("keeps the earlier answers when a new analysis fails, and has no button where there are no questions", async () => { // AC-70d
    vi.spyOn(votesApi, "analysis").mockResolvedValue(analysis({ status: "failed", error: "No model", finished_at: "2025-05-02T00:00:00Z", model: "a-model", answers: [answer()] }));
    mount({ sub: "research", search: OPEN });
    await details();
    expect(await screen.findByText("The new analysis failed: No model")).toBeTruthy();
    expect(screen.getByText("Yes, to two targets.")).toBeTruthy();
    cleanup();
    vi.spyOn(votesApi, "analysis").mockResolvedValue(analysis({ questions: 0 }));
    mount({ sub: "research", search: OPEN });
    await details();
    expect(await screen.findByText("There are no questions for this kind of item.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Write the analysis/ })).toBeNull();
  });

  it("stands behind the hidden recommendation until the item is rated", async () => { // AC-70c
    vi.spyOn(votesApi, "analysis").mockResolvedValue(analysis({ status: "done", answers: [answer()] }));
    mount({ sub: "research", search: OPEN });
    await details();
    expect(await screen.findByText("Yes, to two targets.")).toBeTruthy();
    fireEvent.click(screen.getByLabelText("Hide the recommendation until I have rated"));
    expect(screen.queryByRole("region", { name: "Analysis" })).toBeNull();
    cleanup();
    mount({ sub: "research", search: OPEN, reviews: { ratings: { "M1-1": rating() } } }); // the browser remembers the tick
    await details();
    expect(await screen.findByText("Yes, to two targets.")).toBeTruthy();
  });

  it("says why it failed or was refused, and lets a viewer only read", async () => {
    vi.spyOn(votesApi, "analysis").mockResolvedValue(analysis({ status: "failed", error: "The model could not be reached" }));
    vi.spyOn(votesApi, "writeAnalysis").mockRejectedValue(new Error("422: No analysis questions for other"));
    mount({ sub: "research", search: OPEN });
    await details();
    expect(await screen.findByText("The analysis failed: The model could not be reached")).toBeTruthy();
    click("Write the analysis");
    expect(await screen.findByText("No analysis questions for other")).toBeTruthy();
    cleanup();
    vi.spyOn(votesApi, "analysis").mockResolvedValue(analysis());
    mount({ sub: "research", search: OPEN, as: VIEWER });
    await details();
    expect(await screen.findByText("No analysis yet.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Write the analysis" })).toBeNull();
    cleanup();
    vi.spyOn(votesApi, "analysis").mockResolvedValue(analysis({ status: "done", answers: [answer()] })); // AC-70b
    mount({ sub: "research", search: OPEN, as: VIEWER });
    await details();
    expect(await screen.findByText("Yes, to two targets.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Write the analysis/ })).toBeNull();
  });
});
