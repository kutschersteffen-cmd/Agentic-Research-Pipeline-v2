// @vitest-environment jsdom
// The Release pages of the Data Hub (spec data-hub, slice 6) on an API that keeps one state and moves it from step to step.
import { holdOn } from "./hold";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState, type ReactElement } from "react";

const typed = vi.hoisted(() => ({ GET: vi.fn(), POST: vi.fn(), PUT: vi.fn(), PATCH: vi.fn(), DELETE: vi.fn() }));
const signedIn = vi.hoisted(() => ({ me: { user_id: "u", name: "U", role: "approver", roles: ["holdings_reader"], approves_own: true } as Record<string, unknown> }));
const files = vi.hoisted(() => ({ downloadFile: vi.fn(async () => undefined) }));
vi.mock("../src/api/typedClient", () => ({
  typedApi: typed,
  unwrap: (r: { data?: unknown; error?: string }) => { if (r.error) throw new Error(r.error); return r.data; },
}));
vi.mock("../src/api/client", () => ({ api: {}, API_BASE: "", ...files }));
vi.mock("../src/lib/reviewer", () => ({ useMe: () => signedIn.me }));

import { ReleasedFromArgus } from "../src/features/data_hub/companies/ReleasedFromArgus";
import { HoldingsLine } from "../src/features/data_hub/companies/HoldingsLine";
import { ArgusDatasets, coverOf } from "../src/features/data_hub/portfolios/ArgusDatasets";
import { holdingsText } from "../src/features/data_hub/release/format";
import { ReleasePage } from "../src/features/data_hub/release/ReleasePage";
import { PanelSelectionContext, type PanelSelection } from "../src/lib/contextPanel";

type State = Record<string, unknown>;
const load = (change: object = {}) => ({ load_id: "l1", state_id: "s2", feed: "holdings", source_id: "P1", name: "Fund One", as_of: "2026-11-30", file_name: "nov.csv", rows: 3, status: "in_use", loaded_by: "S. Weber", loaded_at: "2026-12-21T09:00:00", detail: "", ...change });
const state = (change: State = {}): State => ({
  state_id: "s2", name: "State of 30 Nov 2026", as_of: "2026-11-30", status: "collecting", prepared_by: "S. Weber", sent_at: null, sent_note: null, effective_on: null,
  released_by: null, released_at: null, returned: null, going_back: null, error: null, counts: { portfolios: 2, positions: 5, companies: 4, esg_companies: 3, accepted: 1 }, loads: [load()], ...change,
});
const START = state({ state_id: "start", name: "Data loaded before the first release", as_of: "2026-10-31", status: "in_use", prepared_by: null, loads: [] });
const RELEASED = state({ status: "in_use", released_by: "A. Keller", released_at: "2026-12-22T15:05:00" });
const STOP = { point_id: "missing_holdings:P2", kind: "missing_holdings", title: "Fund Two has no holdings for 30 Nov 2026", detail: "", feed: "holdings", effect: "stops", weight_pct: null, facts: [] };
const UNMATCHED = { ...STOP, point_id: "unmatched:-", kind: "unmatched", title: "3 securities have no company" };
const DECIDE = { ...STOP, point_id: "sum_off:P1", kind: "sum_off", title: "Fund One adds up to 99.8 %", effect: "decide" };
const COMPARISON = {
  positions: { before: 6, now: 5 }, companies: { before: 4, now: 4 }, esg_companies: { before: 1, now: 3 },
  accepted: [{ ...DECIDE, title: "107 companies have no ESG data", reason: "Not covered yet", by: "S. Weber", at: "2026-12-21T09:00:00", valid: "state", limit_pct: null }], undecided: [DECIDE],
  portfolios: [
    { id: "P1", name: "Fund One", as_of_before: "2026-10-31", as_of: "2026-11-30", value_before: 100_000_000, value: 101_900_000, change_pct: 1.9 },
    { id: "P2", name: "Fund Two", as_of_before: null, as_of: "2026-11-30", value_before: null, value: 50_000_000, change_pct: null },
  ],
  position_counts: { new: 1, sold: 2, changed: 0 }, checks: [{ text: "Every security matched", ok: true, detail: "" }],
};
const VALUE = { project_id: "esg", project: "ESG", version: 2, company_id: "c1", company: "Alpha", field_id: "f1", field: "Scope 1", value: 18.2, unit: "t", year: 2025, status: "approved", page: 12, quote: "Scope 1 was 18.2 t.", run_id: "r1", item_key: "c1:f1" };

let hub: { in_use: State | null; new: State | null; waiting: State | null; points: object[] };
let states: State[];
let values: object[];
let refusals: Record<string, string>; // the end of an address -> its refusal, for GET and POST
const refusal = (path: string) => Object.entries(refusals).find(([end]) => path.endsWith(end))?.[1];
const step = { status: "later", text: "" };

beforeEach(() => {
  signedIn.me = { user_id: "u", name: "U", role: "approver", roles: ["holdings_reader"], approves_own: true };
  [hub, states, values, refusals] = [{ in_use: START, new: state(), waiting: null, points: [] }, [], [VALUE], {}];
  typed.GET.mockImplementation(async (path: string, options?: { params: { path?: Record<string, string>; query?: Record<string, unknown> } }) => {
    const error = refusal(path);
    if (error) return { error };
    if (path.endsWith("/compare")) return { data: COMPARISON };
    if (path.endsWith("/positions")) {
      const { offset } = options!.params.query as { offset: number };
      return { data: { total: 3, rows: offset === 0 ? [{ company: "Alpha", portfolio: "Fund One", before_pct: null, now_pct: 1.25, kind: "new" }, { company: "Beta", portfolio: "Fund One", before_pct: 0.8, now_pct: null, kind: "sold" }] : [{ company: "Gamma", portfolio: "Fund Two", before_pct: 1, now_pct: 2, kind: "changed" }] } };
    }
    if (path.endsWith("/preview/{portfolio}")) return { data: { portfolio_id: "P1", name: "Fund One", as_of: "2026-11-30", value_eur: 101_900_000, positions: 3, largest: [{ company: "Alpha", weight_pct: 11.9, value_eur: 12_126_100 }] } };
    if (path.endsWith("/values")) return { data: { values } };
    if (path.endsWith("/states")) return { data: { states } };
    if (path.endsWith("/{state_id}")) return { data: states.find((s) => s.state_id === options!.params.path!.state_id) };
    return { data: { ...hub, steps: { load: step, match: step, check: step, release: step }, feeds: [], accepted: [], coming_up: [] } };
  });
  typed.POST.mockImplementation(async (path: string, { body }: { body?: Record<string, string> } = {}) => {
    const error = refusal(path);
    if (error) return { error };
    if (path.endsWith("/send")) hub = { ...hub, new: null, waiting: state({ status: "waiting", sent_at: "2026-12-22T14:20:00", sent_note: body!.note, effective_on: body!.effective_on }) };
    if (path.endsWith("/take-back")) hub = { ...hub, new: state(), waiting: null };
    if (path.endsWith("/send-back")) hub = { ...hub, new: state({ returned: { by: "A. Keller", at: "2026-12-22T15:00:00", reason: body!.reason } }), waiting: null };
    if (path.endsWith("/release") || path.endsWith("/retry")) hub = { ...hub, in_use: RELEASED, waiting: null };
    if (path.endsWith("/go-back")) states = [{ ...RELEASED, going_back: { by: "U", at: "2026-12-23T10:00:00", reason: body!.reason } }];
    if (/\/(withdraw|refuse)$/.test(path)) states = [RELEASED];
    if (path.endsWith("/approve")) states = [{ ...RELEASED, status: "collecting", released_at: null, released_by: null }];
    return { data: {} };
  });
});
afterEach(() => { cleanup(); vi.clearAllMocks(); });

function WithPanel({ page }: { page: ReactElement }) {
  const [panel, setPanel] = useState<PanelSelection | null>(null);
  return <PanelSelectionContext.Provider value={setPanel}>{page}<aside aria-label="Panel">{panel?.panes?.[0].content}</aside></PanelSelectionContext.Provider>;
}
const show = (page: ReactElement) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><WithPanel page={page} /></QueryClientProvider>);
const open = (path = "", search = "") => show(<ReleasePage params={path.split("/").filter(Boolean)} search={search} />);
const panel = () => within(screen.getByRole("complementary", { name: "Panel" }));
/** The links in the title bar to the pages above. */
const path = () => within(screen.getByRole("navigation", { name: "Breadcrumb" })).getAllByRole("link").map((a) => [a.textContent, a.getAttribute("href")]);
const press = async (name: string, where: Pick<typeof screen, "findByRole"> = screen) => fireEvent.click(await where.findByRole("button", { name }));
const type = async (label: RegExp, text: string) => fireEvent.change(await panel().findByLabelText(label), { target: { value: text } });
const heading = (name: string) => screen.findByRole("heading", { level: 2, name });
const sent = (end: string) => typed.POST.mock.calls.filter(([path]) => path.endsWith(end)).map(([, options]) => options?.body);
const href = (name: string) => screen.getByRole("link", { name }).getAttribute("href");

describe("New state", () => {
  it("compares the state with the one in use", async () => {
    open();
    await screen.findByText("Everyone else keeps seeing 31 Oct 2026 until it is released.");
    await heading("Value per portfolio");
    expect([...document.querySelectorAll(".key-figures > div")].map((d) => d.textContent)).toEqual(
      ["Data as of30 Nov 2026was 31 Oct 2026", "Positions5−1", "Companies held4no change", "With ESG data3+2", "Accepted points1"]);
    const rows = within(screen.getByRole("region", { name: "Value per portfolio" })).getAllByRole("row").slice(1).map((r) => within(r).getAllByRole("cell").slice(0, 5).map((c) => c.textContent));
    expect(rows).toEqual([["Fund One", "30 Nov 2026", "EUR 100.0m", "EUR 101.9m", "+1.9%"], ["Fund Two", "30 Nov 2026", "–", "EUR 50.0m", "–"]]);
    expect(screen.getByText("Not covered yet")).toBeTruthy();
    expect(within(screen.getByRole("region", { name: "Still undecided" })).getByText("Fund One adds up to 99.8 %")).toBeTruthy();
    expect(href("Positions: 1 new, 2 sold, 0 changed")).toBe("#/release/positions?state=s2");
  });

  it("names the points that stop the release, each with its button (AC-77)", async () => {
    hub.points = [STOP, UNMATCHED, DECIDE];
    open();
    await heading("2 points stop the release");
    expect((screen.getByRole("button", { name: "Send for release" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText("Fund Two has no holdings for 30 Nov 2026")).toBeTruthy();
    expect(href("Load file")).toBe("#/feeds/load/holdings?source=P2&date=2026-11-30");
    expect(href("Accept with a reason")).toBe("#/dataHub?point=missing_holdings%3AP2");
    expect(href("Match")).toBe("#/securityMaster");
  });

  it("is sent, released, and then there is no new state (AC-74)", async () => {
    open();
    await press("Send for release");
    await type(/^Note/, " All in ");
    await press("Send", panel());
    await heading("Waits for release");
    expect(sent("/send")).toEqual([{ note: "All in", effective_on: null }]);
    expect(screen.getByText("“All in”")).toBeTruthy();
    await holdOn("Release");
    await heading("There is no new state");
    expect(href("State of 30 Nov 2026")).toBe("#/release/states/s2");
  });

  it("can take effect on a date", async () => {
    open();
    await press("Send for release");
    await type(/^Takes effect/, "date");
    await type(/^Date/, "2027-01-04");
    await press("Send", panel());
    await waitFor(() => expect(sent("/send")).toEqual([{ note: null, effective_on: "2027-01-04" }]));
    expect(await screen.findByText("It is to take effect on 4 Jan 2027.")).toBeTruthy();
  });

  it("takes effect on a day after today only (recheck-findings AC-36)", async () => {
    open();
    await press("Send for release");
    await type(/^Takes effect/, "date");
    const field = await screen.findByLabelText<HTMLInputElement>(/^Date/);
    fireEvent.change(field, { target: { value: new Date().toISOString().slice(0, 10) } });
    fireEvent.blur(field);
    expect(await screen.findByText("The date must be after today.")).toBeTruthy();
    await press("Send", panel());
    expect(sent("/send")).toEqual([]);
  });

  it("shows why it was sent back on top, and is sent again (AC-107)", async () => {
    hub = { ...hub, new: null, waiting: state({ status: "waiting" }) };
    open();
    await press("Send back");
    expect((panel().getByRole("button", { name: "Send back" }) as HTMLButtonElement).disabled).toBe(true);
    await type(/^Reason/, "Ask the provider");
    await press("Send back", panel());
    expect(await screen.findByText("“Ask the provider”")).toBeTruthy();
    await heading("A. Keller sent the state back");
    await press("Send again");
    await press("Send", panel());
    await heading("Waits for release");
  });

  it("is taken back by whoever prepares states; only someone else releases it", async () => {
    signedIn.me = { ...signedIn.me, name: "S. Weber", approves_own: false };
    hub = { ...hub, new: state({ state_id: "s3", name: "New state" }), waiting: state({ status: "waiting" }) };
    open();
    await heading("Waits for release");
    expect(screen.queryByRole("button", { name: /^(Hold to r|R)elease$/ })).toBeNull();
    expect(screen.getByText(/^New state already collects the next files/)).toBeTruthy();
    await press("Take it back");
    expect(await screen.findByRole("button", { name: "Send for release" })).toBeTruthy();
  });

  it("says what a scheduled, a running and a failed release mean", async () => {
    const page = async (change: State, title: string) => { hub = { ...hub, new: null, waiting: state(change) }; open(); await heading(title); };
    await page({ status: "scheduled", effective_on: "2027-01-04" }, "Takes effect on 4 Jan 2027");
    expect(screen.queryByRole("button", { name: /^(Hold to r|R)elease$/ })).toBeNull();
    cleanup();
    await page({ status: "applying" }, "The release is running");
    expect(screen.queryByRole("button", { name: "Take it back" })).toBeNull();
    cleanup();
    await page({ status: "failed", error: "1 points stop the release." }, "The release failed");
    expect(screen.getByText("1 points stop the release. The state in use has not changed.")).toBeTruthy();
    await press("Try again");
    await heading("There is no new state");
  });

  it("shows a refusal in its own words, and reads the state again", async () => {
    refusals["/release"] = "409: The state has changed. Load the page again.";
    hub = { ...hub, new: null, waiting: state({ status: "waiting" }) };
    open();
    await heading("Waits for release");
    const before = typed.GET.mock.calls.length;
    await holdOn("Release");
    expect((await screen.findByRole("alert")).textContent).toBe("The state has changed. Load the page again.");
    await waitFor(() => expect(typed.GET.mock.calls.length).toBeGreaterThan(before));
  });

  it("gives a viewer no buttons, and nothing without holdings access", async () => {
    signedIn.me = { ...signedIn.me, role: "viewer", approves_own: false };
    hub.points = [STOP];
    open();
    await heading("1 point stops the release");
    expect(screen.queryAllByRole("button")).toEqual([]);
    expect(screen.queryByRole("link", { name: "Load file" })).toBeNull();
    cleanup();
    refusals["/state"] = "403: no";
    open();
    expect((await screen.findByRole("alert")).textContent).toMatch(/^Needs holdings access\./);
  });

  it("puts a search over a long list of points", async () => {
    hub.points = Array.from({ length: 12 }, (_, i) => ({ ...UNMATCHED, point_id: `unmatched:${i}`, title: `Security ${i + 1} has no company` }));
    open();
    await heading("12 points stop the release");
    fireEvent.change(screen.getByLabelText("Search points"), { target: { value: "security 12" } });
    expect(screen.getAllByText(/^Security/).map((e) => e.textContent)).toEqual(["Security 12 has no company"]);
  });

  it("shows what a state brings, also when it is only a dataset from Argus", async () => {
    hub.in_use = { ...START, as_of: null };
    hub.new = state({ name: "New state", as_of: null, loads: [load({ feed: "dataset", name: "ESG", as_of: "2025-12-31", file_name: null, detail: "Version 1" })] });
    open();
    const row = (await screen.findByRole("link", { name: "ESG" })).closest("tr")!;
    expect(row.textContent).toContain("Argus, version 1");
    expect(screen.getByText("Everyone else keeps seeing the data in use until it is released.")).toBeTruthy();
    const [figure] = await screen.findAllByText("Data as of");
    expect(figure.parentElement!.textContent).toMatch(/31 Oct 2026.*no change/);
  });

  it("names no single date before when the portfolios had several", async () => {
    const [one, two] = COMPARISON.portfolios;
    COMPARISON.portfolios = [one, { ...two, as_of_before: "2026-11-12" }];
    open();
    expect(await screen.findByText("was on several dates")).toBeTruthy();
    cleanup();
    open("positions");
    expect(await screen.findByRole("columnheader", { name: "Before" })).toBeTruthy();
    COMPARISON.portfolios = [one, two];
  });

  it("offers to read a failed page again", async () => {
    refusals["/state"] = "500: down";
    open();
    expect((await screen.findByRole("alert")).textContent).toBe("The new state could not be loaded. The data in use has not changed.");
    refusals = {};
    await press("Try again");
    await heading("State of 30 Nov 2026");
  });

  it("says that nothing is loaded", async () => {
    hub = { in_use: null, new: null, waiting: null, points: [] };
    open();
    expect(await screen.findByText("No new data to release")).toBeTruthy();
    expect(screen.getByText("Load a file first. ARP then shows what changes before anyone uses it.")).toBeTruthy();
    cleanup();
    hub.in_use = START;
    open();
    expect(await screen.findByText(/Data loaded before the first release, holdings of 31 Oct 2026/)).toBeTruthy();
  });
});

describe("Earlier states and going back (AC-75)", () => {
  it("lists the released states", async () => {
    open("states");
    expect(await screen.findByText("No earlier state")).toBeTruthy();
    expect(screen.getByText("The first release creates it.")).toBeTruthy();
    cleanup();
    states = [RELEASED, state({ state_id: "s1", name: "State of 2 Nov 2026", as_of: "2026-11-02", status: "earlier", released_at: "2026-11-05T10:00:00" })];
    open("states");
    const rows = (await screen.findAllByRole("row")).slice(1).map((r) => within(r).getAllByRole("cell").map((c) => c.textContent));
    expect(rows).toEqual([["State of 30 Nov 2026", "22 Dec 2026", "A. Keller", "2 portfolios, 5 positions", "In use"], ["State of 2 Nov 2026", "5 Nov 2026", "–", "2 portfolios, 5 positions", "Earlier"]]);
  });

  it("asks with a reason, and an approver decides", async () => {
    states = [RELEASED];
    open("states/s2");
    expect(path()).toEqual([["Release", "#/release"], ["Earlier states", "#/release/states"]]);
    await press("Go back to 31 Oct 2026");
    await type(/^Reason/, "Wrong file");
    await press("Ask to go back", panel());
    await heading("Going back to 31 Oct 2026 waits for a decision");
    expect(sent("/go-back")).toEqual([{ reason: "Wrong file" }]);
    await press("Go back");
    await heading("Not in use");
  });

  it("can be withdrawn or refused", async () => {
    const asked = { ...RELEASED, going_back: { by: "S. Weber", at: "2026-12-23T10:00:00", reason: "Wrong file" } };
    states = [asked];
    open("states/s2");
    await press("Withdraw");
    await screen.findByRole("button", { name: /^Go back to/ });
    cleanup();
    states = [asked];
    open("states/s2");
    await press("Refuse");
    await type(/^Reason/, "It is right");
    await press("Refuse", panel());
    await waitFor(() => expect(sent("/refuse")).toEqual([{ reason: "It is right" }]));
  });

  it("names later changes that are in the way", async () => {
    states = [{ ...RELEASED, going_back: { by: "S. Weber", at: "2026-12-23T10:00:00", reason: "Wrong file" } }];
    refusals["/approve"] = '409: {"message":"1 later changes are in the way.","blocked_by":[{"change_id":"c1","kind":"merge","title":"Merged Alpha into Beta"}]}';
    open("states/s2");
    await press("Go back");
    expect((await screen.findByRole("alert")).textContent?.trim()).toBe("1 later changes are in the way. Merged Alpha into Beta");
    expect(screen.getByRole("button", { name: "Go back" })).toBeTruthy();
  });

  it("still names them after a reload, with the way to undo them", async () => {
    states = [{ ...RELEASED, error: "Merged Alpha into Beta", going_back: { by: "S. Weber", at: "2026-12-23T10:00:00", reason: "Wrong file" } }];
    open("states/s2");
    expect((await screen.findByRole("alert")).textContent).toBe("Later changes are in the way: Merged Alpha into Beta. Open the changes");
    expect(href("Open the changes")).toBe("#/securityMaster?tab=changes");
  });

  it("says when going back is not possible any more", async () => {
    states = [{ ...RELEASED, going_back: { by: "S. Weber", at: "2026-12-23T10:00:00", reason: "Wrong file" } }];
    refusals["/approve"] = '409: {"message":"1 later changes are in the way.","blocked_by":[{"change_id":null,"kind":null,"title":"Edited in portfolio_positions"}]}';
    open("states/s2");
    await press("Go back");
    expect((await screen.findByRole("alert")).textContent).toBe("Going back is not possible any more. Load the right files and release them as a new state.");
    expect(screen.queryByRole("button", { name: "Go back" })).toBeNull();
    expect(screen.getByRole("button", { name: "Withdraw" })).toBeTruthy();
  });

  it("blocks sending while going back is open", async () => {
    hub.in_use = { ...RELEASED, going_back: { by: "S. Weber", at: "2026-12-23T10:00:00", reason: "Wrong file" } };
    open();
    expect((await screen.findByRole("button", { name: "Send for release" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText("Until that is decided, no state can be sent.")).toBeTruthy();
  });
});

describe("the pages below", () => {
  it("lists changed positions, filters and exports them", async () => {
    open("positions");
    expect(await screen.findByText("2 of 3 positions")).toBeTruthy();
    expect(path()).toEqual([["Release", "#/release"]]);
    expect(within(screen.getAllByRole("row")[1]).getAllByRole("cell").map((c) => c.textContent)).toEqual(["Alpha", "Fund One", "–", "1.25%", "New"]);
    await press("Show more");
    expect(await screen.findByText("3 of 3 positions")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Change"), { target: { value: "sold" } });
    fireEvent.change(screen.getByLabelText("Portfolio"), { target: { value: "P1" } });
    await waitFor(() => expect(typed.GET.mock.calls.at(-1)![1].params.query).toEqual({ portfolio: "P1", kind: "sold", q: undefined, offset: 0 }));
    await press("Export");
    expect(files.downloadFile).toHaveBeenCalledWith("/api/data-hub/states/s2/positions.csv?portfolio=P1&kind=sold", "positions.csv");
  });

  it("shows what is in use while the button is held, also a large holding that is sold", async () => {
    const answer = typed.GET.getMockImplementation()!;
    const before = { as_of: "2026-10-31", value_eur: 100_000_000, positions: 4, largest: [{ company: "Sold Co", weight_pct: 12.5, value_eur: 12_500_000 }, { company: "Alpha", weight_pct: 10, value_eur: 10_000_000 }, { company: "Cash", weight_pct: 5, value_eur: 5_000_000 }] };
    typed.GET.mockImplementation(async (path: string, options?: object) => {
      const { data } = await answer(path, options);
      return { data: path.endsWith("/preview/{portfolio}") ? { ...data, before, largest: [...data.largest, { company: "Cash", weight_pct: 5, value_eur: 5_000_000 }, { company: "New Co", weight_pct: 1, value_eur: 1_000_000 }] } : data };
    });
    open("preview/P1");
    const button = await screen.findByRole("button", { name: "Hold for 31 Oct 2026" });
    const rows = () => screen.getAllByRole("row").slice(1).map((r) => within(r).getAllByRole("cell").slice(0, 2).map((c) => c.textContent + (c.hasAttribute("data-changed") ? "*" : "")));
    const now = [["Alpha", "11.90%*"], ["Cash", "5.00%"], ["New Co", "1.00%*"]];
    expect(rows()).toEqual(now);
    fireEvent.pointerDown(button);
    expect(rows()).toEqual([["Alpha", "10.00%*"], ["Cash", "5.00%"], ["New Co", "–*"], ["Sold Co", "12.50%*"]]);
    expect(screen.getByText("In use now, 31 Oct 2026")).toBeTruthy();
    expect(screen.getByText("4")).toBeTruthy(); // the positions in use
    fireEvent.pointerUp(button);
    expect(rows()).toEqual(now);
  });
  it("previews a portfolio and says what everyone else sees (AC-76)", async () => {
    open("preview/P1");
    expect(await screen.findByText("Preview. Everyone else sees 31 Oct 2026.")).toBeTruthy();
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Fund One");
    expect(within(screen.getAllByRole("row")[1]).getAllByRole("cell").map((c) => c.textContent)).toEqual(["Alpha", "11.90%", "EUR 12.1m"]);
  });

  it("says that there is no new state", async () => {
    hub.new = null;
    for (const page of ["preview/P1", "positions"]) {
      open(page);
      expect(await screen.findByText("There is no new state.")).toBeTruthy();
      cleanup();
    }
  });
});

describe("data as of", () => {
  const released = RELEASED as unknown as Parameters<typeof holdingsText>[0][number];
  it("names the release that brought the holdings (AC-78)", () => {
    expect(holdingsText([released], "2026-11-30", ["P1"])).toBe("Holdings of 30 Nov 2026, released 22 Dec 2026 by A. Keller");
    expect(holdingsText([released], "2026-11-30", ["P1", "P2"])).toBe("Holdings of 30 Nov 2026");
    expect(holdingsText([released], "2026-11-30", ["P2"])).toBe("Holdings of 30 Nov 2026");
    expect(holdingsText([], "2026-10-31", ["P1"])).toBe("Holdings of 31 Oct 2026");
    expect(holdingsText([{ ...released, released_by: null }], "2026-11-30", ["P1"])).toBe("Holdings of 30 Nov 2026, released 22 Dec 2026");
  });

  it("stands above the portfolios that hold a company when they share one date", async () => {
    states = [RELEASED];
    const line = (...holders: [string, string][]) => show(<HoldingsLine holders={holders.map(([holder_id, as_of_date]) => ({ holder_id, as_of_date, kind: "portfolio", name: holder_id, weight_pct: 1 })) as Parameters<typeof HoldingsLine>[0]["holders"]} />);
    line(["P1", "2026-11-30"]);
    expect(await screen.findByText("Holdings of 30 Nov 2026, released 22 Dec 2026 by A. Keller")).toBeTruthy();
    cleanup();
    line(["P1", "2026-11-30"], ["P2", "2026-11-30"]); // the release did not bring P2
    expect(await screen.findByText("Holdings of 30 Nov 2026")).toBeTruthy();
    cleanup();
    line(["P2", "2026-10-31"], ["P1", "2026-11-30"]);
    expect(screen.queryByText(/^Holdings of/)).toBeNull();
  });
});

describe("released Argus values", () => {
  it("stand on the company page with their source (AC-79); without any the part is absent", async () => {
    const openSource = vi.fn();
    values = [VALUE, { ...VALUE, field_id: "f2", field: "Net zero year", value: 2045, unit: null }, { ...VALUE, field_id: "f3", value: null }];
    show(<ReleasedFromArgus company="c1" name="Alpha" openSource={openSource} />);
    await screen.findByRole("region", { name: "Released from Argus" });
    expect(within(screen.getAllByRole("row")[1]).getAllByRole("cell").map((c) => c.textContent)).toEqual(["Scope 1", "ESG", "2025", "18.2 t", "12"]);
    expect(within(screen.getByRole("table")).getAllByRole("row").slice(2).map((r) => within(r).getAllByRole("cell")[3].textContent)).toEqual(["2045", "Not disclosed"]);
    fireEvent.click(screen.getAllByRole("button", { name: "12" })[0]);
    render(openSource.mock.calls[0][0].node(() => {}));
    expect(screen.getByText("Scope 1 was 18.2 t.")).toBeTruthy();
    expect(href("Open in Argus View")).toBe("#/argus/review/r1/c1%3Af1");
    cleanup();
    values = [];
    show(<ReleasedFromArgus company="c1" name="Alpha" openSource={openSource} />);
    await waitFor(() => expect(typed.GET).toHaveBeenCalledTimes(2));
    expect(screen.queryByRole("region")).toBeNull();
  });

  it("name the object of a row below its field (gaps-and-handover-of-rows, AC-26)", async () => {
    values = [{ ...VALUE, field: "Risk", item: "Bias" }, { ...VALUE, field: "Risk", item: "Outage", item_key: "other" }];
    const openSource = vi.fn();
    show(<ReleasedFromArgus company="c1" name="Alpha" openSource={openSource} />);
    expect((await screen.findByText("Bias")).closest("td")!.textContent).toBe("RiskBias");
    fireEvent.click(screen.getByTitle("Source of Risk: Outage"));
    expect(openSource.mock.calls[0][0].title).toBe("Risk: Outage");
  });

  it("count the companies held with a value, and their share of the weight", async () => {
    const held = (company_id: string, market_value_eur: number) => ({ company_id, market_value_eur });
    const positions = [held("c1", 60), held("c2", 30), held("c3", 10)] as unknown as Parameters<typeof coverOf>[1];
    const all = [VALUE, { ...VALUE, field_id: "f2" }, { ...VALUE, company_id: "c2", value: null }, { ...VALUE, company_id: "c9" }];
    expect(coverOf(all as Parameters<typeof coverOf>[0], positions)).toEqual([{ key: "esg/2025", project: "ESG", year: 2025, companies: 1, share: 0.6 }]);
    show(<ArgusDatasets portfolio={{ portfolio_id: "P1", positions } as unknown as Parameters<typeof ArgusDatasets>[0]["portfolio"]} />);
    await screen.findByRole("region", { name: "Argus datasets" });
    expect(within(screen.getAllByRole("row")[1]).getAllByRole("cell").map((c) => c.textContent)).toEqual(["ESG", "2025", "1", "60.0%"]);
  });
});
