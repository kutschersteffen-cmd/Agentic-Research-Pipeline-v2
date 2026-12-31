// Proxy Desk (spec proxy-desk-rules-builder, slice 4): Overview & Ingestion and Audit Trail & Export, against a mocked API.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import { createQueryClient } from "../src/lib/queryClient";
import * as reviewer from "../src/lib/reviewer";
import { ProxyBeacon } from "../src/features/stewardiq/proxybeacon/ProxyBeacon";
import { deskApi, type FilingsLog, type MeetingProfile, type VoteLogEntry } from "../src/features/stewardiq/proxybeacon/deskApi";
import { policiesApi, type VotingPolicy } from "../src/features/stewardiq/proxybeacon/policies";
import { setViewedPolicy } from "../src/features/stewardiq/proxybeacon/policyViewed";
import { reviewsApi } from "../src/features/stewardiq/proxybeacon/reviews";
import { votesApi } from "../src/features/stewardiq/proxybeacon/votes";
import { engineApi } from "../src/features/stewardiq/proxybeacon/engine/api";
import { readPasted } from "../src/features/stewardiq/proxybeacon/desk/pasteText";
import { FilingsList } from "../src/features/stewardiq/proxybeacon/desk/FilingsList";
import { writeBlind } from "../src/features/stewardiq/proxybeacon/reviews";
import { WithPanel } from "./panelHarness";

const ANALYST = { user_id: "analyst1", name: "analyst1", role: "analyst" as const };
const VIEWER = { user_id: "viewer1", name: "viewer1", role: "viewer" as const };
const M = { meeting_id: "M1", company_name: "Test Corp", meeting_date: "2025-05-14T00:00:00Z", held: false, items: 3, for_items: 1, against_items: 1, abstain_items: 0, refer_items: 1, rated: 1, to_confirm: 1 };
const M2 = { ...M, meeting_id: "M2", company_name: "Other Co", meeting_date: "2025-06-02T00:00:00Z", items: 2, for_items: 2, against_items: 0, refer_items: 0, rated: 0, to_confirm: 2 };
const PROFILE = {
  cik: "123", company: "Test Corp", ticker: "TC", sector: null, summary: null, meeting_date: M.meeting_date, record_date: null, filings: [], later_filings: [], kept: [], unplaced: [],
  figures: { fiscal_year: 2025, revenue: 12e9, revenue_change_pct: 4, operating_income: null, net_income: null, quarter: null, series: [], tsr_pct: 8, peer_tsr_pct: null },
  key_figures: { auditor: null, auditor_tenure_years: null, ceo_pay: 56e6, ceo_pay_argus: null, ceo_pay_change_pct: null, ceo_pay_ratio: 420, chair_ceo_combined: null, chair_ceo_fact_id: null, independence_pct: 75, non_audit_fee_pct: null, prior_say_on_pay_support_pct: null, women_pct: null },
} as MeetingProfile;
const HOUSE = { version: 1, name: "House policy", description: null, rules_on: 3, rules_total: 3, example: false, status: "active", author: "system", created_at: null, changed_limits: [], numbers: null } as VotingPolicy;
const load = (over: Partial<FilingsLog> = {}): FilingsLog => ({
  meeting_id: "M3", company: "Nvidia", status: "running", error: null, queued_at: null, started_by: "analyst1", finished_at: null, documents: [],
  steps: { documents: { status: "done", at: null, message: null }, figures: { status: "running", at: null, message: null }, facts: { status: "pending", at: null, message: null } }, ...over,
}) as FilingsLog;
const entry = (over: Partial<VoteLogEntry> = {}): VoteLogEntry => ({ action: "RATED", at: "2025-05-02T10:00:00Z", by: "analyst1", company: "Test Corp", detail: "Item 1.1: FOR", ...over });

function Where() { return <output aria-label="address">{useLocation().pathname + useLocation().search}</output>; }
function Desk() { const l = useLocation(); return <ProxyBeacon sub={l.pathname.split("/")[2]} search={l.search} />; }
function mount(address = "/proxybeacon", role: "analyst" | "viewer" = "analyst") {
  vi.spyOn(reviewer, "useMe").mockReturnValue(role === "viewer" ? VIEWER : ANALYST);
  render(<QueryClientProvider client={createQueryClient()}><MemoryRouter initialEntries={[address]}><WithPanel><Desk /></WithPanel><Where /></MemoryRouter></QueryClientProvider>);
}
const click = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const at = () => screen.getByLabelText("address").textContent;

beforeEach(() => {
  localStorage.clear();
  setViewedPolicy("House policy");
  vi.spyOn(policiesApi, "list").mockResolvedValue([HOUSE]);
  vi.spyOn(reviewsApi, "meetings").mockResolvedValue({ meetings: [M, M2], total_meetings: 2 });
  vi.spyOn(reviewsApi, "corrections").mockResolvedValue([]);
  vi.spyOn(reviewsApi, "loadable").mockResolvedValue([{ meeting_id: "L1", company_name: "Nucor", meeting_date: "2025-05-14T00:00:00Z", items: 7 }] as never);
  vi.spyOn(deskApi, "profile").mockImplementation((id) => Promise.resolve(id === "M1" ? PROFILE : ({ ...PROFILE, company: "Other Co", ticker: "OC", figures: null } as MeetingProfile)));
  vi.spyOn(deskApi, "activeFilings").mockResolvedValue([]);
  vi.spyOn(deskApi, "log").mockResolvedValue({ entries: [entry()], next: null } as never);
  vi.spyOn(deskApi, "csv").mockResolvedValue("\uFEFFitem,direction\n1.1,FOR\n");
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe("the filings in the left pane", () => {
  it("leaves out the against count of a meeting with unrated items while the recommendation is hidden", async () => { // AC-85
    render(<QueryClientProvider client={createQueryClient()}><FilingsList open={null} /></QueryClientProvider>);
    expect((await screen.findAllByLabelText(/against$/)).map((e) => e.textContent)).toEqual(["1", "0"]);
    act(() => writeBlind(true));
    expect(screen.queryAllByLabelText(/against$/)).toHaveLength(0); // M1 has 1 of 3 rated, M2 none of 2
    act(() => writeBlind(false));
    expect(screen.getAllByLabelText(/against$/)).toHaveLength(2);
  });
});

describe("Overview & Ingestion", () => {
  it("shows four figures and the meetings with what the filings say", async () => {
    mount();
    const row = (await screen.findByText("Test Corp")).closest("tr") as HTMLElement;
    expect(await within(row).findByText("$12bn")).toBeTruthy();
    expect(within(row).getByText("75%")).toBeTruthy();
    expect(within(row).getByText("$56m")).toBeTruthy();
    expect(within(row).getByText("1 / 3 against")).toBeTruthy();
    expect(within(row).getByText("1 open")).toBeTruthy();
    expect(screen.getByText("SEC filing sets").nextElementSibling?.textContent).toBe("2");
    expect(screen.getByText("Ballot items evaluated").nextElementSibling?.textContent).toBe("5");
    expect(screen.getByText("Open for analysts").nextElementSibling?.textContent).toBe("1");
    expect(screen.getByText("3 more to confirm")).toBeTruthy();
  });

  it("counts no meeting that is over as open, and says so", async () => { // AC-20, AC-21, AC-22
    vi.spyOn(reviewsApi, "meetings").mockResolvedValue({ meetings: [{ ...M, held: true }], total_meetings: 1 });
    mount();
    const row = (await screen.findByText("Test Corp")).closest("tr") as HTMLElement;
    expect(within(row).getByText("1 / 3 against")).toBeTruthy();
    expect(within(row).getByText("Meeting held")).toBeTruthy();
    expect(within(row).queryByText(/open$/)).toBeNull();
    const figure = screen.getByText("Open for analysts").nextElementSibling as HTMLElement;
    expect(figure.textContent).toBe("0");
    expect(screen.getByText("No meeting ahead")).toBeTruthy();
    cleanup();
    vi.spyOn(reviewsApi, "meetings").mockResolvedValue({ meetings: [{ ...M, held: true }, { ...M2, meeting_date: "2099-05-14T00:00:00Z", refer_items: 1, to_confirm: 3 }], total_meetings: 2 });
    mount();
    await screen.findByText("Other Co");
    expect(screen.getByText("Open for analysts").nextElementSibling?.textContent).toBe("1");
    expect(screen.getByText("3 more to confirm")).toBeTruthy();
  });

  it("opens the research of a row, and searches the list", async () => {
    mount();
    fireEvent.click((await screen.findByText("Other Co")).closest("tr") as HTMLElement);
    expect(at()).toBe("/proxybeacon/research?meeting=M2");
    cleanup();
    vi.spyOn(reviewsApi, "meetings").mockResolvedValue({ meetings: Array.from({ length: 11 }, (_, n) => ({ ...M, meeting_id: `M${n}`, company_name: `Company ${n}` })), total_meetings: 11 });
    mount();
    fireEvent.change(await screen.findByRole("searchbox", { name: "Search meetings" }), { target: { value: "company 10" } });
    expect(screen.getByText("1 of 11")).toBeTruthy();
  });

  it("explains an empty list, and offers to load it again after an error", async () => {
    const meetings = vi.spyOn(reviewsApi, "meetings").mockRejectedValue(new Error("down"));
    mount();
    expect(await screen.findByText("The meetings could not be loaded.", undefined, { timeout: 5000 })).toBeTruthy();
    meetings.mockResolvedValue({ meetings: [], total_meetings: 0 });
    click("Try again");
    expect(await screen.findByText(/^No finished research yet\./)).toBeTruthy();
  });

  it("counts by the policy being viewed", async () => {
    const STRICT = { ...HOUSE, version: 2, name: "Strict board", status: "own" } as VotingPolicy;
    vi.spyOn(policiesApi, "list").mockResolvedValue([HOUSE, STRICT]);
    vi.spyOn(votesApi, "version").mockResolvedValue({ positions: [], rules: [] } as never);
    vi.spyOn(engineApi, "evaluationsOn").mockResolvedValue({ meetings: [{ meeting_id: "M1", items: [{ item_id: "a", direction: "against", trace: [] }, { item_id: "b", direction: "against", trace: [] }, { item_id: "c", direction: "for", trace: [] }], unplaced: [] }, { meeting_id: "M2", items: [{ item_id: "d", direction: "for", trace: [] }, { item_id: "e", direction: "refer", trace: [] }], unplaced: [] }] } as never);
    setViewedPolicy("Strict board");
    mount();
    expect(await screen.findByText("Policy: Strict board")).toBeTruthy();
    expect(await screen.findByText("2 / 3 against")).toBeTruthy();
    expect(screen.getByText("Against management").nextElementSibling?.textContent).toBe("2");
  });

  it("copies the recommendations as CSV from the page head", async () => {
    const write = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText: write }, configurable: true });
    mount();
    await screen.findByText("Test Corp");
    click("Copy CSV");
    await waitFor(() => expect(write).toHaveBeenCalledWith("item,direction\n1.1,FOR\n"));
    expect(await screen.findByRole("button", { name: "Copied" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Download CSV" })).toBeNull();
  });
});

describe("Loading filings", () => {
  it("loads by ticker, and a finished meeting opens at once", async () => { // AC-96
    const start = vi.spyOn(deskApi, "loadFilings").mockResolvedValue({ meeting_id: "M9", status: "done" } as never);
    mount();
    fireEvent.change(await screen.findByLabelText("US ticker"), { target: { value: "nvda" } });
    click("Load filings");
    await waitFor(() => expect(start).toHaveBeenCalled());
    expect(start.mock.calls[0][0]).toEqual({ ticker: "NVDA" });
    await waitFor(() => expect(at()).toBe("/proxybeacon/research?meeting=M9"));
  });

  it("shows the step of a load that runs, and the meeting when it is done", async () => { // AC-96
    vi.spyOn(deskApi, "loadFilings").mockResolvedValue({ meeting_id: "M3", status: "running" } as never);
    const active = vi.spyOn(deskApi, "activeFilings").mockResolvedValue([]);
    mount();
    fireEvent.change(await screen.findByLabelText("US ticker"), { target: { value: "NVDA" } });
    active.mockResolvedValue([load()]);
    click("Load filings");
    expect(await screen.findByText("The load runs. Its steps show in the table below.")).toBeTruthy();
    expect(await screen.findByText("Reading the figures…")).toBeTruthy();
    expect(screen.getByText("Reading")).toBeTruthy();
    active.mockResolvedValue([]);
    vi.spyOn(reviewsApi, "meetings").mockResolvedValue({ meetings: [M, M2, { ...M, meeting_id: "M3", company_name: "Nvidia" }], total_meetings: 3 });
    await waitFor(() => expect(screen.queryByText("Reading the figures…")).toBeNull(), { timeout: 9000 });
    expect(await screen.findByRole("link", { name: "Nvidia" })).toBeTruthy();
  }, 15000);

  it("shows why a load failed and tries it again", async () => { // AC-89
    vi.spyOn(deskApi, "activeFilings").mockResolvedValue([load({ status: "failed", error: "EDGAR did not answer." })]);
    const again = vi.spyOn(deskApi, "loadFilings").mockResolvedValue({ meeting_id: "M3", status: "running" } as never);
    mount();
    expect(await screen.findByText("EDGAR did not answer.")).toBeTruthy();
    click("Try again");
    await waitFor(() => expect(again).toHaveBeenCalledWith({ meeting_id: "M3" }));
  });

  it("says which step failed when the load has no message of its own", async () => {
    vi.spyOn(deskApi, "activeFilings").mockResolvedValue([load({ status: "failed", error: null, steps: { facts: { status: "failed", at: null, message: "The model did not answer." } } as never })]);
    mount();
    expect(await screen.findByText("The model did not answer.")).toBeTruthy();
  });

  it("starts a load for a meeting ARP knows, and says when a start is refused", async () => {
    const start = vi.spyOn(deskApi, "loadFilings").mockRejectedValue(new Error("409: A load of this meeting is running"));
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Choose a meeting" }));
    fireEvent.click(await screen.findByRole("button", { name: /^Load Nucor/ }));
    expect(await screen.findByText("A load of this meeting is running")).toBeTruthy();
    expect(start.mock.calls[0][0]).toEqual({ meeting_id: "L1" });
    fireEvent.change(screen.getByLabelText("Company"), { target: { value: "zzz" } });
    vi.spyOn(reviewsApi, "loadable").mockResolvedValue([]);
    fireEvent.change(screen.getByLabelText("Company"), { target: { value: "zzzz" } });
    expect(await screen.findByText(/^No meeting to load\./)).toBeTruthy();
  });

  it("reads a pasted text in the browser and stores nothing", async () => { // AC-88
    const start = vi.spyOn(deskApi, "loadFilings");
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Paste text" }));
    expect((screen.getByRole("button", { name: "Read the text" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Text of the filing"), { target: { value: "75% independent, CEO pay $56.0 million, pay ratio 420:1" } });
    click("Read the text");
    const found = within(screen.getByLabelText("What was found"));
    expect(found.getByText("75%")).toBeTruthy();
    expect(found.getByText("$56.0m")).toBeTruthy();
    expect(found.getByText("420:1")).toBeTruthy();
    expect(found.getByText("Not found")).toBeTruthy();
    expect(start).not.toHaveBeenCalled();
    expect(readPasted("non-audit fees 18%").find(([k]) => k === "Non-audit fees")?.[1]).toBe("18%");
  });

  it("lets a viewer read, but not load", async () => {
    mount("/proxybeacon", "viewer");
    expect(await screen.findByText("Loading filings needs the analyst role.")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Load filings" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Choose a meeting" }));
    expect((await screen.findByRole("button", { name: /^Load Nucor/ }) as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("Audit Trail & Export", () => {
  it("lists what was done, and searches by company", async () => {
    mount("/proxybeacon/audit");
    expect(await screen.findByText("Rated")).toBeTruthy();
    expect(screen.getByText("Test Corp:")).toBeTruthy();
    expect(screen.getByText("Item 1.1: FOR")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Company"), { target: { value: "nucor" } });
    await waitFor(() => expect(deskApi.log).toHaveBeenLastCalledWith("nucor", null));
  });

  it("takes the company search from the address (nine-medium-ux-findings AC-16)", async () => {
    mount("/proxybeacon/audit?q=nucor");
    expect((await screen.findByLabelText("Company") as HTMLInputElement).value).toBe("nucor");
    await waitFor(() => expect(deskApi.log).toHaveBeenLastCalledWith("nucor", null));
  });

  it("shows more entries, and says when there are none", async () => {
    const log = vi.spyOn(deskApi, "log").mockResolvedValueOnce({ entries: [entry()], next: "2025-05-02T10:00:00Z" } as never).mockResolvedValue({ entries: [entry({ action: "FILINGS_LOADED", detail: "3 filings" })], next: null } as never);
    mount("/proxybeacon/audit");
    fireEvent.click(await screen.findByRole("button", { name: "Show more" }));
    expect(await screen.findByText("Filings loaded")).toBeTruthy();
    expect(log).toHaveBeenLastCalledWith("", "2025-05-02T10:00:00Z");
    expect(screen.queryByRole("button", { name: "Show more" })).toBeNull();
    cleanup();
    log.mockResolvedValue({ entries: [], next: null } as never);
    mount("/proxybeacon/audit");
    expect(await screen.findByText("Nothing has been done yet.")).toBeTruthy();
    cleanup();
    log.mockRejectedValue(new Error("500: down"));
    mount("/proxybeacon/audit");
    expect(await screen.findByText(/The log could not be loaded/, undefined, { timeout: 5000 })).toBeTruthy();
  });

  it("downloads the recommendations as CSV", async () => { // AC-93
    const create = vi.fn(() => "blob:csv");
    Object.assign(URL, { createObjectURL: create, revokeObjectURL: vi.fn() });
    const click_ = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    mount("/proxybeacon/audit");
    await screen.findByText("Rated");
    click("Download CSV");
    await waitFor(() => expect(click_).toHaveBeenCalled());
    expect(deskApi.csv).toHaveBeenCalled();
    expect(create).toHaveBeenCalled();
  });

  it("says when the CSV could not be made", async () => {
    vi.spyOn(deskApi, "csv").mockRejectedValue(new Error("500: no recommendations"));
    mount("/proxybeacon/audit");
    await screen.findByText("Rated");
    click("Copy CSV");
    expect(await screen.findByText(/no recommendations/)).toBeTruthy();
  });

  it("moves between the log and the corrections, with the count on the tab", async () => { // AC-84
    vi.spyOn(reviewsApi, "corrections").mockResolvedValue([{ item_id: "M1-1", meeting_id: "M1", company_name: "Test Corp", meeting_date: M.meeting_date, description: "Elect Anna Berg", policy_direction: "against", now: "for", direction: "for", cause: "judgement", reason: "Because.", fact_key: null, fact_id: null, director_name: null, rule_id: null, by: "analyst1", at: "2025-05-02T00:00:00Z", status: "new", would_change: 0, changes: [] }] as never);
    mount("/proxybeacon/audit");
    fireEvent.click(await screen.findByRole("button", { name: /^Corrections \(1\)/ }));
    expect(at()).toBe("/proxybeacon/audit?view=corrections");
    expect(await screen.findByText("1 correction, 1 not used yet.")).toBeTruthy();
    click("Log");
    expect(at()).toBe("/proxybeacon/audit");
  });
});

describe("The calls of the desk", () => {
  it("calls the routes of slice 3 with what the screen sends", async () => {
    vi.restoreAllMocks();
    const { typedApi } = await import("../src/api/typedClient");
    const ok = { data: { committees: [], text: "memo", filings: [], entries: [], next: null, status: "done", meeting_id: "M1" }, response: new Response() } as never;
    const get = vi.spyOn(typedApi, "GET").mockResolvedValue(ok);
    const post = vi.spyOn(typedApi, "POST").mockResolvedValue(ok);
    const put = vi.spyOn(typedApi, "PUT").mockResolvedValue(ok);
    await Promise.all([
      deskApi.committees("M1"), deskApi.profile("M1"), deskApi.memo("M1", null), deskApi.memo("M1", 2), deskApi.activeFilings(), deskApi.log("", null), deskApi.log("Nucor", "2025-05-02T10:00:00Z"), deskApi.csv(),
      deskApi.putCommittees("M1", []), deskApi.checkLater("M1", "0001", true), deskApi.loadFilings({ ticker: "NVDA" }), deskApi.laterFilings("M1"),
    ]);
    expect(get.mock.calls.map((c) => c[0])).toEqual([
      "/api/stewardship/voting/meetings/{meeting_id}/committees", "/api/stewardship/voting/meetings/{meeting_id}/profile", "/api/stewardship/voting/meetings/{meeting_id}/memo", "/api/stewardship/voting/meetings/{meeting_id}/memo",
      "/api/stewardship/voting/filings", "/api/stewardship/voting/log", "/api/stewardship/voting/log", "/api/stewardship/voting/recommendations.csv",
    ]);
    expect((get.mock.calls[3][1] as { params: { query: unknown } }).params.query).toEqual({ version: 2 });
    expect((get.mock.calls[6][1] as { params: { query: unknown } }).params.query).toEqual({ company: "Nucor", limit: 100, before: "2025-05-02T10:00:00Z" });
    expect(post.mock.calls.map((c) => c[0])).toEqual(["/api/stewardship/voting/filings/load", "/api/stewardship/voting/meetings/{meeting_id}/later-filings"]);
    expect(put.mock.calls.map((c) => (c[1] as { body: unknown }).body)).toEqual([{ committees: [] }, { checked: true }]);
  });
});
