// @vitest-environment jsdom
// The Overview and the Feeds pages of the Data Hub (spec data-hub, slice 5) on an API that keeps one state.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Link, MemoryRouter } from "react-router-dom";
import { useState, type ReactElement } from "react";

const typed = vi.hoisted(() => ({ GET: vi.fn(), POST: vi.fn() }));
const signedIn = vi.hoisted(() => ({ me: {} as Record<string, unknown> }));
const client = vi.hoisted(() => ({
  listPortfolios: vi.fn(async () => [{ portfolio_id: "P1", name: "Fund One", tags: [] }]), listHolders: vi.fn(async () => ({ holders: [] })),
  monthlyRunStatus: vi.fn(async () => null), holdingsTemplateUrl: (kind: string) => `/template/${kind}`, esgTemplateUrl: () => "/template/esg", securityMasterTemplateUrl: () => "/template/master",
}));
vi.mock("../src/api/typedClient", () => ({
  typedApi: typed,
  unwrap: (r: { data?: unknown; error?: string }) => { if (r.error) throw new Error(r.error); return r.data; },
}));
vi.mock("../src/api/client", () => ({ api: client, API_BASE: "", downloadFile: vi.fn() }));
vi.mock("../src/lib/reviewer", () => ({ useMe: () => signedIn.me }));

import { DataHubOverview, DataHubPane, Feeds } from "../src/features/data_hub";
import { axisOf, nextOf } from "../src/features/data_hub/hub/hubText";
import type { Overview } from "../src/features/data_hub/hub/api";
import { PanelSelectionContext, type PanelSelection } from "../src/lib/contextPanel";
import { redirectHash } from "../src/lib/nav";
import { alerts, never, pressUnanswered, seconds, stopClock } from "./noAnswer";

HTMLDialogElement.prototype.showModal = function showModal() { this.setAttribute("open", ""); };

type Row = Record<string, unknown>;
const IN_USE = { state_id: "s1", name: "State of 31 Oct 2026", as_of: "2026-10-31", status: "in_use", released_by: "A. Keller", released_at: "2026-11-05T09:00:00" };
const NEW = { ...IN_USE, state_id: "s2", name: "State of 30 Nov 2026", as_of: "2026-11-30", status: "collecting", released_by: null, released_at: null };
const point = (kind: string, title: string, change: Row = {}) => ({ point_id: `${kind}:P1`, kind, title, detail: "", feed: "holdings", effect: "decide", weight_pct: null, facts: [], ...change });
const MISSING = point("missing_holdings", "Fund Two has no holdings for 30 Nov 2026", { point_id: "missing_holdings:P2", effect: "stops" });
const SUM = point("sum_off", "P1 adds up to 99.8 %", { facts: [{ label: "Difference", value: "-0.21 points" }] });
const feed = (name: string, change: Row = {}) => ({ feed: name, name: name === "esg" ? "ESG data" : name[0].toUpperCase() + name.slice(1), channel: "file", can_pull: false, detail: "", in_use_as_of: "2026-10-31", new_as_of: null, needed_as_of: null, status: "current", status_text: "Current", ...change });
const load = (id: string, change: Row = {}) => ({ load_id: id, state_id: "s2", feed: "holdings", source_id: "P1", name: "Fund One", as_of: "2026-11-30", file_name: "nov.csv", rows: 3, status: "new", loaded_by: "S. Weber", loaded_at: "2026-12-21T09:00:00", detail: "", ...change });
const part = (change: Row = {}) => ({ source_id: "P1", name: "Fund One", rows: 2, value_eur: 101e6, value_before: 100e6, sum_pct: 100, unmatched: 0, same_slot: null, changes: [], ...change });
const column = (header: string, field: string | null) => ({ header, example: "50", field, known: field !== null });
const checked = (change: Row = {}) => ({ columns: [], needs_columns: false, errors: [], jumps: [], left_out: 0, master: null, parts: [part()], ...change });
const step = (status: string, text: string) => ({ status, text });

let hub: Row;
let loads: Row[];
let check: (columns: string | null) => Row;
const sent = (end: string) => typed.POST.mock.calls.filter(([path]) => path.endsWith(end)).map(([, options]) => options?.body);

beforeEach(() => {
  signedIn.me = { user_id: "u", name: "U", role: "analyst", roles: ["holdings_reader"] };
  hub = {
    in_use: IN_USE, new: NEW, waiting: null, accepted: [], coming_up: [], points: [MISSING, SUM], feeds: [feed("holdings", { new_as_of: "2026-11-30" }), feed("esg", { can_pull: true, channel: "api" }), feed("dataset", { channel: "argus" })],
    steps: { load: step("now", "1 of 2 portfolios"), match: step("done", "All matched"), check: step("later", "1 to decide"), release: step("later", "After that") },
  };
  loads = [load("l1"), load("l0", { state_id: null, name: "Fund Old", status: "earlier" })];
  check = () => checked();
  typed.GET.mockImplementation(async (path: string) => {
    if (path.endsWith("/state")) return { data: hub };
    if (path.endsWith("/loads")) return { data: { loads } };
    if (path.endsWith("/loads/{load_id}")) return { data: { ...load("l1"), parts: [part()], jumps: [] } };
    if (path.endsWith("/no_esg/companies")) return { data: { companies: [{ company_id: "c1", name: "Alpha", weight_pct: 2.5, portfolios: ["Fund One"], simulated: true }] } };
    throw new Error(`unexpected ${path}`);
  });
  typed.POST.mockImplementation(async (path: string, { body }: { body?: Row & FormData } = {}) => {
    if (path.endsWith("/loads/check")) return { data: check(body!.get("columns") as string | null) };
    if (path.endsWith("/points/accept")) hub = { ...hub, points: [MISSING], accepted: [{ ...SUM, ...body, by: "U", at: "2026-12-22T10:00:00" }] };
    if (path.endsWith("/points/reopen")) hub = { ...hub, points: [MISSING, SUM], accepted: [] };
    return { data: path.endsWith("/loads") ? { loads: [load("l2")] } : {} };
  });
});
afterEach(() => { cleanup(); vi.clearAllMocks(); });

function WithPanel({ page }: { page: ReactElement }) {
  const [panel, setPanel] = useState<PanelSelection | null>(null);
  return <PanelSelectionContext.Provider value={setPanel}>{page}<aside aria-label="Panel">{panel?.panes?.[0].content}</aside></PanelSelectionContext.Provider>;
}
const show = (page: ReactElement, at = "/") => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={[at]}><WithPanel page={page} /></MemoryRouter></QueryClientProvider>);
const feeds = (path = "", query = "") => show(<Feeds params={path.split("/").filter(Boolean)} />, `/feeds/${path}${query}`);
const wizard = async (columns?: (said: string | null) => Row) => {
  if (columns) check = columns;
  feeds("load/holdings", "?source=P1&date=2026-11-30");
  fireEvent.change(await screen.findByLabelText("File"), { target: { files: [new File(["x"], "nov.csv")] } });
};
const panel = () => within(screen.getByRole("complementary", { name: "Panel" }));
const region = async (name: string) => within(await screen.findByRole("region", { name }));
/** The links in the title bar to the pages above. */
const path = () => within(screen.getByRole("navigation", { name: "Breadcrumb" })).getAllByRole("link").map((a) => [a.textContent, a.getAttribute("href")]);
const press = async (name: string | RegExp) => fireEvent.click(await screen.findByRole("button", { name }));
const heading = (name: string | RegExp) => screen.findByRole("heading", { level: 2, name });

describe("the Overview", () => {
  it("names the next step, the four steps, how current the data is and the open points", async () => {
    show(<DataHubOverview />);
    await heading("1 point stops the state of 30 Nov 2026");
    expect(screen.getAllByRole("link", { name: "Load file" })[0].getAttribute("href")).toBe("#/feeds/load/holdings?source=P2&date=2026-11-30");
    expect(within(screen.getByRole("list", { name: "Steps to the release" })).getAllByRole("listitem").map((li) => li.getAttribute("data-status"))).toEqual(["now", "done", "later", "later"]);
    const points = await region("Open points");
    expect(points.getAllByRole("row")).toHaveLength(3);
    for (const area of document.querySelectorAll(".dh-points-box")) { // ten-small-ux-findings AC-60: a scroll area takes the focus and has a name
      expect([area.getAttribute("tabindex"), area.getAttribute("role"), area.getAttribute("aria-label")?.startsWith(area.querySelector("caption")!.textContent!)]).toEqual(["0", "region", true]);
    }
    fireEvent.click(points.getByRole("radio", { name: /To decide/ }));
    expect(points.getAllByRole("row")).toHaveLength(2);
    expect(points.getByText("P1 adds up to 99.8 %")).toBeTruthy();
  });

  it("starts with three files when nothing is there (AC-71)", async () => {
    hub = { ...hub, in_use: null, new: null, points: [], feeds: [feed("holdings", { status: "empty", in_use_as_of: null })] };
    show(<DataHubOverview />);
    await heading("Start with three files");
    expect(screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent)).toEqual(["Security Master", "Holdings", "ESG data"]);
    expect(screen.getAllByRole("link", { name: /^Load file/ }).map((a) => a.getAttribute("href"))).toEqual(["#/feeds/load/security_master", "#/feeds/load/holdings", "#/feeds/load/esg"]);
    expect(screen.queryByRole("table")).toBeNull();
    expect(screen.queryByRole("list", { name: "Steps to the release" })).toBeNull();
  });

  it("shows a viewer everything and no button that changes data (AC-72)", async () => {
    signedIn.me = { ...signedIn.me, role: "viewer" };
    show(<DataHubOverview />);
    expect(await screen.findByText(/^You can read the Data Hub\./)).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Load file" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Look: P1 adds up to 99.8 %" }));
    expect(panel().getByText("What it means")).toBeTruthy();
    expect(panel().queryByRole("button", { name: "Accept with a reason" })).toBeNull();
  });

  it("asks nothing of the server for a person without holdings access (AC-72)", async () => {
    signedIn.me = { ...signedIn.me, role: "viewer", roles: [] };
    show(<DataHubOverview />);
    expect(await screen.findByText("Needs holdings access.")).toBeTruthy();
    expect(typed.GET).not.toHaveBeenCalled();
  });

  it("opens the point its address names, as the Release page links it", async () => {
    show(<DataHubOverview />, "/dataHub?point=sum_off%3AP1");
    await screen.findByRole("heading", { level: 3, name: "What it means" });
    expect(panel().getByRole("button", { name: "Accept with a reason" })).toBeTruthy();
  });

  it("accepts a point with a reason and opens it again (AC-106)", async () => {
    show(<DataHubOverview />);
    await press("P1 adds up to 99.8 %");
    fireEvent.click(panel().getByRole("button", { name: "Accept with a reason" }));
    fireEvent.change(panel().getByLabelText("Reason"), { target: { value: " Rounded by the provider " } });
    fireEvent.click(panel().getByRole("radio", { name: "Every state, up to a difference" }));
    expect((panel().getByLabelText("Largest difference in points") as HTMLInputElement).value).toBe("0.3");
    fireEvent.click(panel().getByRole("button", { name: "Accept" }));
    expect((await region("Accepted for this state")).getByText("Rounded by the provider")).toBeTruthy();
    expect(sent("/points/accept")).toEqual([{ point_ids: ["sum_off:P1"], reason: "Rounded by the provider", valid: "standing", limit_pct: 0.3 }]);
    await press("Reopen: P1 adds up to 99.8 %");
    await waitFor(() => expect(screen.queryByRole("region", { name: "Accepted for this state" })).toBeNull());
    expect(sent("/points/reopen")).toEqual([{ point_id: "sum_off:P1" }]);
  });

  it("lists the companies without ESG data in the panel", async () => {
    hub = { ...hub, points: [point("no_esg", "1 company has no ESG data", { feed: "esg" })] };
    show(<DataHubOverview />);
    await press("1 company has no ESG data");
    expect((await panel().findByRole("link", { name: "Alpha" })).getAttribute("href")).toBe("#/companies/c1");
    expect(panel().getByText("Fund One. Simulated values only")).toBeTruthy();
  });
});

describe("Feeds", () => {
  it("lists every feed with its way in, and the last loads", async () => {
    feeds();
    expect((await screen.findByRole("link", { name: "Load file: Holdings" })).getAttribute("href")).toBe("#/feeds/load/holdings");
    expect(screen.getByRole("button", { name: "Pull now: ESG data" })).toBeTruthy();
    expect(screen.getByText("Argus View")).toBeTruthy();
    const last = await region("Last loads");
    expect((await last.findByRole("link", { name: "Fund One" })).getAttribute("href")).toBe("#/feeds/loads/l1");
    expect(last.queryByRole("link", { name: "Fund Old" })).toBeNull(); // recorded before the Data Hub kept states
  });

  it("shows the monthly run only once the last loads are there, so they cannot push it down", async () => {
    const answer = typed.GET.getMockImplementation()!;
    let arrive = () => {};
    const wait = new Promise<void>((done) => { arrive = done; });
    typed.GET.mockImplementation(async (path: string, ...rest: unknown[]) => { if (path.endsWith("/loads")) await wait; return answer(path, ...rest); });
    feeds();
    await region("Last loads");
    expect(screen.queryByRole("heading", { name: "Monthly run" })).toBeNull();
    arrive();
    expect(await screen.findByRole("heading", { name: "Monthly run" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Fund One" })).toBeTruthy();
  });

  it("offers to replace a month that was pulled before", async () => {
    typed.POST.mockResolvedValueOnce({ error: "409: ESG data already has ESG values for 30 Nov 2026." }).mockResolvedValueOnce({ data: { loads: [load("l3", { rows: 1200 })] } });
    feeds();
    await press("Pull now: ESG data");
    expect((await screen.findByRole("alert")).textContent).toBe("ESG data already has ESG values for 30 Nov 2026.");
    await press("Replace");
    expect(await screen.findByText("1,200 rows loaded")).toBeTruthy();
    expect(typed.POST.mock.calls.map(([, o]) => o.params.query.replace)).toEqual([false, true]);
  });

  it("asks before a load is undone", async () => {
    feeds("loads/l1");
    await waitFor(() => expect(path()).toEqual([["Feeds", "#/feeds"], ["Holdings", "#/feeds/holdings"]]));
    await press("Undo this load");
    expect(sent("/undo")).toEqual([]);
    await press("Undo load");
    await waitFor(() => expect(sent("/undo")).toHaveLength(1));
  });
});

describe("loading a file", () => {
  it("checks the chosen file, shows what it brings and loads it", async () => {
    await wizard();
    await press("Load");
    await heading("Fund One is loaded");
    const form = sent("/loads")[0] as FormData;
    expect(["feed", "source_id", "as_of", "replace", "remember"].map((k) => form.get(k))).toEqual(["holdings", "P1", "2026-11-30", "false", "false"]);
  });

  it.each([["", "2026-12-31", "30 Nov 2026"], ["&date=2027-01-31", "2026-11-30", "30 Nov 2026"], ["", "2026-10-31", "31 Oct 2026"]])("suggests no day to come (%s, %s)", async (asked, state, date) => {
    vi.useFakeTimers({ now: new Date("2026-12-23T12:00:00Z"), toFake: ["Date"] });
    hub = { ...hub, new: { ...NEW, as_of: state }, feeds: [feed("holdings", { needed_as_of: "2026-11-30" })] };
    feeds("load/holdings", `?source=P1${asked}`);
    expect((await screen.findByLabelText("Date") as HTMLInputElement).value).toBe(date);
    vi.useRealTimers();
  });

  it("starts again when the next step leads to another portfolio", async () => {
    show(<><Link to="?source=P2">next</Link><Feeds params={["load", "holdings"]} /></>, "/feeds/load/holdings?source=P1&date=2026-11-30");
    fireEvent.change(await screen.findByLabelText("File"), { target: { files: [new File(["x"], "nov.csv")] } });
    await press("Load");
    await heading("Fund One is loaded");
    fireEvent.click(screen.getByRole("link", { name: "next" }));
    expect((await screen.findByLabelText("Portfolio") as HTMLSelectElement).value).toBe("P2");
  });

  it("lists the wrong rows and offers no button to load (AC-70)", async () => {
    await wizard(() => checked({ parts: [], errors: [{ row: 3, column: "isin", value: "DE1", message: "ISIN check digit fails", fix: "Probably DE2, SAP" }, { row: 4, column: "weight", value: null, message: "required", fix: null }] }));
    await heading("2 rows have errors");
    expect(screen.getByText("Nothing was changed.")).toBeTruthy();
    expect(screen.getAllByRole("row").slice(1).map((r) => within(r).getAllByRole("cell").map((c) => c.textContent))).toEqual(
      [["3", "ISIN", "DE1", "ISIN check digit fails", "Probably DE2, SAP"], ["4", "Weight", "–", "required", "–"]]);
    expect(screen.queryByRole("button", { name: "Load" })).toBeNull();
  });

  it("asks for unknown columns, checks again and remembers the answer (AC-105)", async () => {
    const headers = [column("ISIN", "isin"), column("Anteil", null), column("MV", "market_value"), column("Ccy", "currency")];
    await wizard((said) => (said ? checked() : checked({ needs_columns: true, parts: [], columns: headers })));
    await heading("Columns");
    const again = screen.getByRole("button", { name: "Check file" }) as HTMLButtonElement; // one button, below the question
    expect([again.disabled, screen.getByText("Still needed: Weight") !== null]).toEqual([true, true]);
    fireEvent.change(screen.getByLabelText("Anteil means"), { target: { value: "weight" } });
    fireEvent.click(screen.getByRole("checkbox", { name: /^Remember/ }));
    fireEvent.submit((screen.getByRole("button", { name: "Check file" }) as HTMLButtonElement).form!);
    await press("Load");
    await heading("Fund One is loaded");
    const form = sent("/loads")[0] as FormData;
    expect(JSON.parse(form.get("columns") as string)).toEqual({ ISIN: "isin", Anteil: "weight", MV: "market_value", Ccy: "currency" });
    expect(form.get("remember")).toBe("true");
  });

  it("says what the file replaces", async () => {
    await wizard(() => checked({ parts: [part({ same_slot: { by: "Ann", at: "2026-12-20T09:00:00", rows: 40 } })] }));
    await press("Replace");
    await heading("Fund One is loaded");
    expect((sent("/loads")[0] as FormData).get("replace")).toBe("true");
  });

  it("leaves the Security Master file to an approver", async () => {
    check = () => checked({ parts: [], master: { companies: 2, new: 1, changed: 0, gone: 1, gone_held: 1, conflicts: [], rows: [] } });
    feeds("load/security_master");
    fireEvent.change(await screen.findByLabelText("File"), { target: { files: [new File(["x"], "m.csv")] } });
    expect(await screen.findByText("Only an approver can load the Security Master file.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Load" })).toBeNull();
  });
});

describe("the words of the next step", () => {
  const next = (change: Row) => nextOf({ ...hub, ...change } as unknown as Overview);
  it.each([
    [{ points: [] }, "The state of 30 Nov 2026 is ready", ["Compare and send for release"]],
    [{ points: [SUM] }, "1 point to decide", ["Compare and send for release"]],
    [{ points: [MISSING, { ...MISSING, point_id: "missing_holdings:P3" }] }, "2 points stop the state of 30 Nov 2026", ["Load file"]],
    [{ new: null, waiting: { ...NEW, status: "waiting", prepared_by: "Ann" } }, "State of 30 Nov 2026 waits for release", ["Open release"]],
    [{ new: null, waiting: { ...NEW, status: "failed", error: "Broken." } }, "State of 30 Nov 2026 could not be released", ["Open release"]],
    [{ new: null, feeds: [feed("holdings", { status: "behind", needed_as_of: "2026-11-30" })] }, "Holdings of 30 Nov 2026 are missing", ["Load file"]],
    [{ new: null, points: [] }, "All data is current", ["What changed"]],
  ])("%#: %s", (change, title, ways) => {
    const said = next(change);
    expect([said.title, said.ways.map((w) => w.label)]).toEqual([title, ways]);
  });

  it("puts the dates on an axis from the oldest month to today", () => {
    const axis = axisOf([feed("holdings", { needed_as_of: "2026-11-30" })] as never, "2026-12-23");
    expect(axis.months.map((m) => m.label)).toEqual(["Oct", "Nov", "Dec"]);
    expect(axis.at("2026-10-31")).toBeLessThan(axis.needed!.at);
    expect(axis.at("2020-01-01")).toBe(1);
  });
});

it("the left pane has six pages, what waits on them, and the state in use", async () => {
  hub = { ...hub, waiting: { ...NEW, status: "waiting" }, steps: { ...(hub.steps as Row), match: step("now", "3 to match") } };
  show(<DataHubPane hash="#/feeds/holdings" onPick={() => undefined} />);
  await screen.findByText("State of 31 Oct 2026");
  expect(screen.getAllByRole("link").map((a) => [a.textContent, a.getAttribute("aria-current")])).toEqual(
    [["Overview 2", null], ["Feeds", "true"], ["Security Master 3", null], ["Data Checks", null], ["Release 1", null], ["Data Library", null]]);
});

it.each([
  ["#/issues", "#/dataHub"], ["#/outputs", "#/library?kind=results"], ["#/smartSearch?q=RWE", "#/library?q=RWE"], ["#/search?q=RWE%20AG", "#/library?q=RWE+AG"], ["#/portfolios/load", "#/feeds/load/holdings"],
])("%s goes to %s (AC-68)", (from, to) => expect(redirectHash(from)).toBe(to));

describe("Load holdings: the steps and the drop area (new-screens slice 8)", () => {
  it("shows File, Check and Release with a drop area and the template; a dropped file is checked, and Check is the step then", async () => {
    feeds("load/holdings", "?source=P1&date=2026-11-30");
    expect(await screen.findByText("Drop the file here")).toBeTruthy();
    const steps = () => within(screen.getByRole("list", { name: "Steps" })).getAllByRole("listitem");
    expect(steps().map((s) => [s.textContent, s.getAttribute("aria-current")])).toEqual([["File", "step"], ["Check", null], ["Release", null]]);
    expect(screen.queryByRole("button", { name: "Use example file" })).toBeNull(); // the template holds only its headers, so an example made from it would be empty
    expect(screen.getByRole("link", { name: "Download template" })).toBeTruthy();
    fireEvent.drop(screen.getByText("Drop the file here").closest(".dh-drop")!, { dataTransfer: { files: [new File(["x"], "dropped.csv")] } });
    await waitFor(() => expect(typed.POST).toHaveBeenCalledWith(expect.stringContaining("/loads/check"), expect.anything()));
    expect(screen.getByText("dropped.csv")).toBeTruthy();
    await waitFor(() => expect(steps()[1].getAttribute("aria-current")).toBe("step"));
  });
});

it("says after 30 s that accepting a point got no answer, and keeps the reason (spec recheck-findings, AC-13)", async () => {
  show(<DataHubOverview />);
  await press("P1 adds up to 99.8 %");
  fireEvent.click(panel().getByRole("button", { name: "Accept with a reason" }));
  fireEvent.change(panel().getByLabelText("Reason"), { target: { value: "Rounded" } });
  typed.POST.mockImplementation(never);
  await pressUnanswered(() => panel().getByRole("button", { name: "Accept" }));
  expect((panel().getByLabelText("Reason") as HTMLInputElement).value).toBe("Rounded");
});

it("lets the check of a file take a minute, as before (spec recheck-findings, AC-16)", async () => {
  let answer: (checked: unknown) => void = () => undefined;
  typed.POST.mockImplementation(() => new Promise((done) => { answer = done; }));
  feeds("load/holdings", "?source=P1&date=2026-11-30");
  const field = await screen.findByLabelText("File");
  stopClock();
  fireEvent.change(field, { target: { files: [new File(["x"], "nov.csv")] } });
  await seconds(59);
  expect(screen.getByRole("button", { name: "Check file" }).getAttribute("aria-busy")).toBe("true");
  expect(alerts()).toEqual([]);
  answer({ data: checked() });
  await seconds(1);
  vi.useRealTimers();
  expect(screen.getByRole("button", { name: "Load" })).toBeTruthy();
});
