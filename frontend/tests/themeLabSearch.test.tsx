// The tab Search of Theme Lab: three searches, the settings of stages 3 and 4 in the chosen one, and the window "Start run" (spec theme-lab-three-pages, slice 3).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { HashRouter } from "react-router-dom";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { ThemeLab } from "../src/pages/theme-builder/ThemeLab";
import type { ThemeCompanies, ThemeState } from "../src/pages/theme-builder/themeApi";
import { FunnelStrip } from "../src/pages/theme-lab/funnel/FunnelStrip";
import { PanelHost } from "./PanelHost";

HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) { this.setAttribute("open", ""); }; // jsdom has none

const T = "/api/theme-builder/themes/t1/1";
type Scope = ThemeCompanies["scope"];
const SCOPE: Scope = {
  regions: [], sectors: [], industry_codes: [], without_code: true, search_words: true, passages: 12, reported_revenue: null, company_reading: true, link_types: true, links: null,
  can_find: [], must_match: [], meaning_top: 50, small_models: null, find_in: ["segments", "pages", "earlier"], near_words: true, models: "normal", whole_report: false, without_report: "keep",
  source_id: "p1", check_anyway: [], read_again: false, profile: null, study: null, search_chosen: false,
};
const NAMES = { cheap: { reads: "small-read", checks: "small-check" }, normal: { reads: "usual-read", checks: "usual-check" }, max: { reads: "top-read", checks: "top-check" } };
const CODES = [{ code: "27", count: 2, title: "Manufacture of electrical equipment" }, { code: "28", count: 2, title: "Manufacture of machinery and equipment n.e.c." }];

/** The server's answer to the scope: what it says about the search, as `search_of` does. */
const searchOf = (s: Scope): "every" | "narrow" | "wide" =>
  !(s.search_words || s.can_find.length || s.must_match.length || s.industry_codes.length) ? "every"
    : s.search_words || s.must_match.length || (s.industry_codes.length && !s.can_find.includes("code")) ? "narrow" : "wide";

const approved = (over: Partial<ThemeState> = {}): ThemeState => ({
  taxonomy_id: "t1", version: 1, name: "Electrolyser makers", description: "Machines that split water.", status: "approved", activities: ["Makes electrolysers"], not_in_theme: [],
  sources: [], signal_id: null, boxes: 3, boxes_open: 0, submitted_by: null, approved_by: "boss", reason: null, run_id: null, run_status: null, new_filings: 0, next_step: "search", next_text: "Search",
  build: { state: "idle", started_at: null, error: null, instruction: "" }, ratings: { rated: 0, unclear: 0, state: "draft", reason: null, sent_at: null, sent_count: 0, submitted_by: null },
  reviews: "none", last_approved: null, open_review: null, ...over,
}) as ThemeState;

const row = (id: string, action: "read" | "has_result" | "missing" = "read") => ({ company_id: id, name: `Company ${id}`, action, filing: `${id}.pdf`, new_filing: false, region: "Europe", sector: "Utilities" });
const IDS = ["A", "B", "C", "E", "F", "G"];
const listFor = (scope: Scope, over: Partial<ThemeCompanies> = {}): ThemeCompanies => ({
  scope, regions: ["Europe"], sectors: ["Utilities"], total: 6, rows: IDS.map((id) => row(id)), left_out: [], industry_codes: [], no_code: 0, activities: 1, filters_changed: false,
  reported_revenue_default: true, found: { code: 41, segments: 2, chain: null, pages: 1, earlier: 0 }, search: searchOf(scope), small_models_tuned: false, models: NAMES, ...over,
}) as ThemeCompanies;
const cover = (id: string, reports: number, over = {}) => ({ company_id: id, reports, newest_report: null, oldest_report: null, values: 0, newest_value: null, oldest_value: null, fetchable: false, ...over });
const planFor = (l: ThemeCompanies, over = {}) => ({
  scopes: { to_read: l.rows.filter((r) => r.action === "read").map((r) => r.company_id), all: l.rows.map((r) => r.company_id), failed: [] as string[] },
  calls_per_company: 3 * l.activities + 2 * Number(l.scope.company_reading) + Number(l.scope.link_types), cost_per_company_usd: null, cost_limit_usd: 25, schema_version: 1, ...over,
});

type Handler = unknown | ((body: never) => unknown);
let answers: Record<string, Handler>;
let calls: { what: string; body: unknown }[];
let reads: string[];
let current: Scope;
const serve = (scope: Scope) => { current = scope; answers[`GET ${T}/companies`] = () => listFor(current); answers[`GET ${T}/run-plan`] = () => planFor(listFor(current)); };

beforeEach(() => {
  calls = [];
  reads = [];
  answers = {
    "GET /api/theme-builder/profiles": [{ name: "Standard", built_in: true, saved_at: null, saved_by: null, settings: SCOPE }], "GET /api/theme-builder/studies": [],
    [`GET ${T}`]: approved(), [`GET ${T}/run`]: null, [`GET ${T}/runs`]: [], [`GET ${T}/ratings`]: [], [`GET ${T}/stages`]: null, "GET /api/theme-builder/themes": [],
    "GET /api/theme-graph/t1/1": { nodes: [{ node_id: "act", kind: "BusinessActivity", name: "Makes electrolysers", status: "approved", definition: "", sources: [], synonyms: ["electrolyser", "hydrogen generator"], abbreviations: [], translations: {}, industry_codes: [], proposed_at: "2026-12-01T00:00:00Z", proposer: { kind: "model", id: "m" } }], edges: [], entries: [] },
    "GET /api/rd-lab/universe-sources": { sources: [{ source_id: "p1", name: "World", kind: "portfolio", company_count: 6 }] },
    [`GET ${T}/companies/coverage`]: [cover("A", 2), cover("B", 1), cover("C", 1), cover("E", 0, { values: 3 }), cover("F", 0, { fetchable: true }), cover("G", 0)],
    [`PUT ${T}/companies`]: (body: Scope) => { serve(body); return listFor(body); },
  };
  serve(SCOPE);
  setMe({ user_id: "ana", display_name: "Ana", role: "analyst" } as never);
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(new URL(String(input), "http://localhost:8000"), init);
    const what = `${request.method} ${new URL(request.url).pathname}`;
    const text = request.method === "GET" ? "" : await request.text();
    const body = text.startsWith("{") ? JSON.parse(text) : undefined;
    if (request.method !== "GET") calls.push({ what, body }); else reads.push(what);
    const answer = answers[what];
    const value = await (typeof answer === "function" ? answer(body) : answer);
    if (value === undefined) return Response.json({ detail: `no answer for ${what}` }, { status: 404 });
    return Response.json(value);
  });
});
afterEach(() => { cleanup(); setMe(null); vi.unstubAllGlobals(); vi.restoreAllMocks(); window.location.hash = ""; sessionStorage.clear(); });

const open = () => {
  window.location.hash = "#/rdLab/search/t1/1/search";
  render(<HashRouter><QueryClientProvider client={createQueryClient()}><PanelHost><ThemeLab onSendUniverse={() => undefined} /></PanelHost></QueryClientProvider></HashRouter>);
};
const column = async (name: string) => within(await screen.findByRole("article", { name }));
const puts = () => calls.filter((c) => c.what === `PUT ${T}/companies`).map((c) => c.body as Scope);
const lastPut = async () => { await waitFor(() => expect(puts().length).toBeGreaterThan(0)); return puts().at(-1)!; };
const isOff = (el: HTMLElement) => (el as HTMLButtonElement).disabled;
const startButton = async () => { const b = await screen.findByRole("button", { name: "Start run" }); return b; };
const dialog = async () => within(await screen.findByRole("dialog", { name: "Start run" }));
const openDialog = async () => { const b = await startButton(); await waitFor(() => expect(isOff(b)).toBe(false)); fireEvent.click(b); return dialog(); };

describe("saving while something else is saved", () => {
  const PUT = `PUT ${T}/companies`, USE = `POST ${T}/use-profile`, NAME = `POST ${T}/save-profile`;
  const WIDE: Scope = { ...SCOPE, passages: 24, profile: "Wide", search_chosen: true };
  let release: () => void;
  /** Every save of the settings waits for `release`, and answers with what the server stores then. */
  const slow = (store: (body: never) => Scope) => (body: never) => new Promise((done) => { release = () => { const next = store(body); serve(next); done(listFor(next)); }; });
  const writes = () => calls.map((c) => c.what);
  const until = (n: number) => waitFor(() => expect(writes()).toHaveLength(n));
  const profile = () => screen.getByLabelText<HTMLSelectElement>("Profile");
  const studySelect = async () => { await screen.findByRole("option", { name: "Autumn" }); return screen.getByLabelText("Study"); };
  const chooseWide = () => fireEvent.change(profile(), { target: { value: "Wide" } });
  const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
  const saveAs = (name: string) => {
    press("Save profile");
    fireEvent.change(screen.getByLabelText("Name of the profile"), { target: { value: name } });
    fireEvent.submit(screen.getByRole("form", { name: "Save profile" }));
  };
  beforeEach(async () => {
    const saved = [{ name: "Standard", built_in: true, saved_at: null, saved_by: null, settings: SCOPE }, { name: "Wide", built_in: false, saved_at: "2026-12-01T00:00:00Z", saved_by: "ana", settings: WIDE }];
    answers["GET /api/theme-builder/profiles"] = saved;
    answers["GET /api/theme-builder/studies"] = [{ name: "Autumn", taxonomy_id: "t1", version: 1, theme: "Electrolyser makers", source_id: "p1", check_anyway: [], profile: "Wide", settings: WIDE, saved_at: "2026-12-01T00:00:00Z", saved_by: "ana" }];
    serve({ ...SCOPE, search_chosen: true });
    answers[PUT] = slow((body) => body);
    answers[USE] = slow(() => WIDE);
    answers[NAME] = slow((body: { name: string }) => ({ ...current, profile: body.name }));
    open();
    await screen.findByRole("option", { name: "Wide" });
    await waitFor(async () => expect(isOff(await startButton())).toBe(false));
  });

  it("sends the name of a profile after the save of the settings, which would put the old name back", async () => {
    press("Low cost");
    await until(1);
    saveAs("Mine");
    expect(await screen.findByRole("form", { name: "Save profile" })).toBeTruthy(); // the name stays until it is stored
    expect(writes()).toEqual([PUT]);
    release();
    await until(2);
    expect(calls[1]).toEqual({ what: NAME, body: { name: "Mine", replace: false } });
    release();
    await waitFor(() => expect(screen.queryByRole("form", { name: "Save profile" })).toBeNull());
    expect([current.profile, current.models]).toEqual(["Mine", "cheap"]);
  });
  it("keeps a profile chosen meanwhile, shows it at once and loads it after the save, once", async () => {
    press("Low cost");
    await until(1);
    chooseWide();
    await waitFor(() => expect(profile().value).toBe("Wide"));
    expect(writes()).toEqual([PUT]);
    release();
    await until(2);
    expect(calls[1]).toEqual({ what: USE, body: { name: "Wide" } });
    release();
    await waitFor(async () => expect(isOff(await startButton())).toBe(false));
    expect([writes().length, profile().value]).toEqual([2, "Wide"]);
  });
  it("starts no run while a chosen profile is not stored, and changes a setting on top of that profile", async () => {
    chooseWide();
    await until(1);
    expect(profile().value).toBe("Wide");
    expect(isOff(await startButton())).toBe(true);
    press("Low cost");
    release();
    await until(2);
    expect(calls[1]).toMatchObject({ what: PUT, body: { profile: "Wide", passages: 24, models: "cheap" } });
    release();
    await waitFor(async () => expect(isOff(await startButton())).toBe(false));
  });
  it("changes a setting on top of a study that is still opening, and of changes that are being undone", async () => {
    answers["POST /api/theme-builder/use-study"] = () => new Promise((done) => { release = () => { serve({ ...WIDE, study: "Autumn" }); done({ taxonomy_id: "t1", version: 1 }); }; });
    fireEvent.change(await studySelect(), { target: { value: "Autumn" } });
    await until(1);
    press("6 passages");
    release();
    await until(2);
    expect(calls[1]).toMatchObject({ what: PUT, body: { study: "Autumn", passages: 6 } });
    release();
    await waitFor(() => expect(isOff(screen.getByRole("button", { name: "Undo changes" }))).toBe(false));
    press("Undo changes");
    await until(3);
    press("Low cost");
    release();
    await until(4);
    expect(calls[3]).toMatchObject({ what: PUT, body: { passages: 24, models: "cheap" } });
    release();
  });
  it("keeps the new name when a setting is changed right after it", async () => {
    saveAs("Mine");
    await until(1);
    press("Low cost");
    release();
    await until(2);
    expect(calls[1]).toMatchObject({ what: PUT, body: { profile: "Mine", models: "cheap" } });
    release();
  });
  it("sends everything in the order of the clicks: settings join the save before a profile, not one after it", async () => {
    press("Low cost");
    await until(1);
    press("6 passages");
    fireEvent.click(screen.getByRole("switch", { name: "Read revenue share, risks and opportunities" }));
    await waitFor(() => expect(["Low cost", "6 passages"].map((name) => screen.getByRole("button", { name }).getAttribute("aria-pressed"))).toEqual(["true", "true"]));
    chooseWide();
    press("Highest quality");
    release();
    await until(2);
    expect(calls[1]).toMatchObject({ what: PUT, body: { models: "cheap", passages: 6, company_reading: !SCOPE.company_reading } });
    release();
    await until(3);
    expect(calls[2].what).toBe(USE);
    release();
    await until(4);
    expect(calls[3]).toMatchObject({ what: PUT, body: { profile: "Wide", passages: 24, models: "max" } });
    release();
    await waitFor(async () => expect(isOff(await startButton())).toBe(false));
    expect(writes()).toHaveLength(4);
  });
});

describe("after a change", () => {
  it("reads the plan of the run again, and neither the list it just got nor what a setting cannot change", async () => {
    open();
    const narrow = await column("Narrow search");
    await waitFor(() => expect(isOff(narrow.getAllByRole("button", { name: "Choose this search" })[0])).toBe(false));
    reads = [];
    fireEvent.click(narrow.getByRole("button", { name: "Choose this search" }));
    await lastPut();
    await waitFor(() => expect(reads).toContain(`GET ${T}/run-plan`));
    await waitFor(() => expect(isOff(screen.getByRole("button", { name: "Start run" }))).toBe(false));
    for (const unchanged of [`GET ${T}/companies`, `GET ${T}/companies/coverage`, `GET ${T}/runs`, `GET ${T}/ratings`, "GET /api/theme-builder/profiles", "GET /api/theme-builder/studies"]) expect(reads).not.toContain(unchanged);
  });
  it("keeps the saved setting when an older read of the list comes back after the save", async () => {
    open();
    const narrow = await column("Narrow search");
    await waitFor(() => expect(isOff(narrow.getAllByRole("button", { name: "Choose this search" })[0])).toBe(false));
    const old = listFor(current);
    let late: () => void = () => undefined;
    answers[`GET ${T}/companies`] = () => new Promise((done) => { late = () => done(old); });
    reads = [];
    fireEvent.focus(window); // a click into the window reads the page again, and the same click chooses a search
    await waitFor(() => expect(reads).toContain(`GET ${T}/companies`));
    fireEvent.click(narrow.getByRole("button", { name: "Choose this search" }));
    await lastPut();
    await waitFor(() => expect(isOff(screen.getByRole("button", { name: "Start run" }))).toBe(false));
    late();
    await new Promise((done) => { setTimeout(done, 50); });
    expect(isOff(screen.getByRole("button", { name: "Start run" }))).toBe(false);
  });
});

describe("the three searches", () => {
  it("shows three columns, none of them chosen, and no run can start (AC-53)", async () => {
    open();
    for (const name of ["Narrow search", "Wide search", "Search every company"]) expect(await screen.findByRole("article", { name })).toBeTruthy();
    expect((await column("Wide search")).getByText("Recommended")).toBeTruthy();
    expect(screen.queryByText("Chosen")).toBeNull();
    expect(screen.getAllByRole("button", { name: "Choose this search" })).toHaveLength(3);
    expect(isOff(await startButton())).toBe(true);
    expect(screen.getByText("Choose one of the three searches first.")).toBeTruthy();
    expect((await column("Wide search")).getByText("Use it when")).toBeTruthy();
    expect((await column("Wide search")).getByText("The catch")).toBeTruthy();
  });

  it("saves the settings of stage 3 when a search is chosen, and marks it after a reload (AC-54)", async () => {
    open();
    fireEvent.click((await column("Wide search")).getByRole("button", { name: "Choose this search" }));
    const saved = await lastPut();
    expect([saved.can_find, saved.search_words, saved.must_match, saved.search_chosen, saved.near_words]).toEqual([["words", "meaning", "segments", "chain"], false, [], true, true]);
    cleanup();
    open();
    expect((await column("Wide search")).getByText("Chosen")).toBeTruthy();
    expect(screen.getAllByText("Chosen")).toHaveLength(1);
  });

  it("changes nothing but stage 3 when another search is chosen (AC-55)", async () => {
    serve({ ...SCOPE, search_chosen: true, search_words: false, can_find: ["words", "meaning", "segments", "chain"], passages: 24, models: "cheap" });
    open();
    fireEvent.click((await column("Narrow search")).getByRole("button", { name: "Choose this search" }));
    await waitFor(() => expect(puts()).toHaveLength(1));
    const saved = puts()[0];
    expect([saved.search_words, saved.can_find, saved.must_match, saved.passages, saved.models]).toEqual([true, [], [], 24, "cheap"]);
  });

  it("moves the mark by a single setting and says so (AC-56)", async () => {
    serve({ ...SCOPE, search_chosen: true, search_words: false, can_find: ["words", "meaning", "segments", "chain"] });
    open();
    fireEvent.click(within(await screen.findByRole("group", { name: "Search words" })).getByRole("button", { name: "Require" }));
    expect((await column("Narrow search")).getByText("Chosen")).toBeTruthy();
    expect(await screen.findByText("These settings are now a narrow search.")).toBeTruthy();
  });

  it("gives the two other columns no control but Choose this search (AC-57)", async () => {
    serve({ ...SCOPE, search_chosen: true, search_words: false, can_find: ["words", "meaning", "segments", "chain"] });
    open();
    await screen.findByRole("group", { name: "Search words" });
    for (const name of ["Narrow search", "Search every company"]) expect((await column(name)).getAllByRole("button").map((b) => b.textContent)).toEqual(["Choose this search"]);
  });

  it("tells what the choices mean together (AC-58, AC-59)", async () => {
    serve({ ...SCOPE, search_chosen: true });
    open();
    expect(await screen.findByText("A company needs: search words.")).toBeTruthy();
    fireEvent.click(within(screen.getByRole("group", { name: "Reported segments" })).getByRole("button", { name: "Include" }));
    expect(await screen.findByText("A company needs: search words. “Include” has no effect beside “Require”.")).toBeTruthy();
  });
});

describe("stage 3, the ways", () => {
  it("includes the industries with their names and the number they find (AC-60)", async () => {
    serve({ ...SCOPE, search_chosen: true, search_words: false, can_find: ["words", "meaning", "segments", "chain"] });
    const withCodes = () => listFor(current, { industry_codes: CODES, no_code: 1 });
    answers[`GET ${T}/companies`] = withCodes;
    answers[`PUT ${T}/companies`] = (body: Scope) => { current = body; answers[`GET ${T}/companies`] = withCodes; return withCodes(); };
    open();
    fireEvent.click(within(await screen.findByRole("group", { name: "Industry" })).getByRole("button", { name: "Include" }));
    const saved = await lastPut();
    expect([saved.industry_codes, saved.can_find]).toEqual([["27", "28"], ["words", "code", "meaning", "segments", "chain"]]);
    expect(await screen.findByRole("button", { name: "27 Electrical equipment 2" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "28 Machinery and equipment n.e.c. 2" }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByText("Finds 41")).toBeTruthy();
    expect(screen.getByText("From the company's official industry number (NACE).")).toBeTruthy();
  });

  it("finds a number of companies for each activity with similar meaning (AC-61)", async () => {
    serve({ ...SCOPE, search_chosen: true, search_words: false, can_find: ["words", "meaning", "segments", "chain"] });
    open();
    expect(await screen.findByText("Finds 50 per activity")).toBeTruthy();
    fireEvent.click(within(screen.getByRole("group", { name: "Closest companies per activity" })).getByRole("button", { name: "100" }));
    expect((await lastPut()).meaning_top).toBe(100);
    expect(await screen.findByText("Finds 100 per activity")).toBeTruthy();
  });

  it("looks in the places ARP stores and shows what each finds (AC-63)", async () => {
    serve({ ...SCOPE, search_chosen: true });
    open();
    const segments = await screen.findByRole("switch", { name: "Reported segments" });
    expect(segments.getAttribute("aria-checked")).toBe("true");
    expect(segments.closest("label")!.textContent).toContain("2");
    fireEvent.click(segments);
    expect((await lastPut()).find_in).toEqual(["pages", "earlier"]);
    fireEvent.click(screen.getByRole("switch", { name: "Words may stand a little apart" }));
    await waitFor(() => expect(puts().at(-1)!.near_words).toBe(false));
  });

  it("shows the search words of each activity, and says they cannot change on an approved theme", async () => {
    serve({ ...SCOPE, search_chosen: true });
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Search words by activity" }));
    const window = within(await screen.findByRole("dialog", { name: "Search words by activity" }));
    expect(await window.findByText("electrolyser, hydrogen generator")).toBeTruthy();
    expect(window.getByText("The words belong to the approved theme. Start a new version to change them.")).toBeTruthy();
  });
});

describe("stage 4, the reading", () => {
  it("warns of the small models until they are tested, and saves false when they are off again (AC-62)", async () => {
    serve({ ...SCOPE, search_chosen: true });
    open();
    const sw = await screen.findByRole("switch", { name: "Small models sort out first" });
    expect(screen.queryByText("Not tested for this theme yet. It can leave out companies that fit.")).toBeNull();
    fireEvent.click(sw);
    expect(await screen.findByText("Not tested for this theme yet. It can leave out companies that fit.")).toBeTruthy();
    expect((await lastPut()).small_models).toBe(true);
    fireEvent.click(sw);
    await waitFor(() => expect(puts().at(-1)!.small_models).toBe(false));
    await waitFor(() => expect(screen.queryByText("Not tested for this theme yet. It can leave out companies that fit.")).toBeNull());
  });

  it("says how many model calls a run takes, and the cost of a whole report (AC-64, AC-65, AC-66, AC-73)", async () => {
    serve({ ...SCOPE, search_chosen: true });
    open();
    expect(await screen.findAllByText("6 companies")).toHaveLength(3);
    expect(await screen.findByText("Up to 24 model calls.")).toBeTruthy();
    expect(screen.getByText(/usual-read reads/)).toBeTruthy();
    expect(screen.getByText(/usual-check checks revenue share, risks and opportunities/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Highest quality" }));
    expect((await lastPut()).models).toBe("max");
    expect(await screen.findByText(/top-read reads/)).toBeTruthy();
    fireEvent.click(screen.getByRole("switch", { name: "Read revenue share, risks and opportunities" }));
    await waitFor(() => expect(puts().at(-1)!.company_reading).toBe(false));
    await waitFor(() => expect(screen.queryByText(/top-check checks/)).toBeNull());
    expect(screen.queryByText("A whole report can cost many times more than 12 passages.")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "The whole report" }));
    expect(await screen.findByText("A whole report can cost many times more than 12 passages.")).toBeTruthy();
    expect(puts().at(-1)!.whole_report).toBe(true);
  });

  it("names the stages with the companies of stage 1 and the reports of stage 2 (AC-69)", async () => {
    serve({ ...SCOPE, search_chosen: true });
    answers[`GET ${T}/companies`] = () => listFor(current, { rows: IDS.slice(0, 5).map((id) => row(id)) }); // F is left out by a filter
    open();
    expect(await screen.findAllByText("5 companies")).toHaveLength(3);
    expect(await screen.findAllByText("3 have a report")).toHaveLength(3);
    expect(screen.getAllByText("1 only in the Company Ledger")).toHaveLength(3);
    expect(screen.getAllByText("1 has neither")).toHaveLength(3);
    expect(screen.getAllByText("Doubtful companies come to you, under Review.")).toHaveLength(3);
  });

  it("keeps the settings of the study and the profile above the columns and nothing below them (AC-72)", async () => {
    serve({ ...SCOPE, search_chosen: true });
    open();
    const searches = await screen.findByRole("region", { name: "Choose one of three searches" });
    expect(screen.getByRole("combobox", { name: "Study" })).toBeTruthy();
    expect(screen.getByRole("combobox", { name: "Profile" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Save study" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Save profile" })).toBeTruthy();
    expect(searches.nextElementSibling).toBeNull();
  });
});

describe("the window Start run", () => {
  beforeEach(() => serve({ ...SCOPE, search_chosen: true }));

  it("shows what a run reads and costs, and sends nothing before Start (AC-67)", async () => {
    open();
    const start = await openDialog();
    expect(await start.findByRole("radio", { name: "New and changed 6" })).toBeTruthy();
    expect(start.getByRole("radio", { name: "All companies 6" })).toBeTruthy();
    expect(start.getByRole("radio", { name: "Failed last time 0" })).toBeTruthy();
    expect(start.getByText("6 companies, 4 with a report to read")).toBeTruthy(); // E is only in the Company Ledger and G has no report anywhere
    expect(start.getByText("Up to 24 model calls")).toBeTruthy();
    expect(start.getByText("Expected cost: Not known yet. No run like this one has finished.")).toBeTruthy();
    expect((start.getByLabelText("Cost limit in USD") as HTMLInputElement).value).toBe("25");
    expect(start.getByText("Narrow search, 12 passages, Standard models, schema version 1")).toBeTruthy();
    expect(calls.filter((c) => c.what === `POST ${T}/run`)).toEqual([]);
  });

  it("expects the cost from the finished runs that read alike", async () => {
    answers[`GET ${T}/run-plan`] = () => planFor(listFor(current), { cost_per_company_usd: 0.7 });
    open();
    expect(await (await openDialog()).findByText("Expected cost: about 2.80 USD")).toBeTruthy();
  });

  it("starts the run of the chosen set with the limit (AC-70, AC-71)", async () => {
    answers[`GET ${T}/run-plan`] = () => planFor(listFor(current), { scopes: { to_read: ["A"], all: IDS, failed: ["E"] } });
    answers[`POST ${T}/run`] = { run_id: "r1" };
    open();
    const start = await openDialog();
    fireEvent.click(await start.findByRole("radio", { name: "All companies 6" }));
    fireEvent.click(start.getByRole("button", { name: "Start" }));
    await waitFor(() => expect(calls.find((c) => c.what === `POST ${T}/run`)?.body).toEqual({ company_ids: IDS, cost_limit_usd: 25 }));
    cleanup();
    calls = [];
    open();
    const again = await openDialog();
    fireEvent.click(await again.findByRole("radio", { name: "Failed last time 1" }));
    fireEvent.click(again.getByRole("button", { name: "Start" }));
    await waitFor(() => expect(calls.find((c) => c.what === `POST ${T}/run`)?.body).toEqual({ company_ids: ["E"], cost_limit_usd: 25 }));
  });

  it("keeps a type of link that was chosen in the window when it is closed (AC-74)", async () => {
    open();
    let start = await openDialog();
    fireEvent.click(await start.findByRole("button", { name: "Supplies parts" }));
    expect((await lastPut()).links).toEqual(["supplies"]);
    fireEvent.click(start.getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Start run" })).toBeNull());
    cleanup();
    serve({ ...SCOPE, search_chosen: true, links: ["supplies"] });
    open();
    start = await openDialog();
    expect((await start.findByRole("button", { name: "Supplies parts" })).getAttribute("aria-pressed")).toBe("true");
    expect(calls.filter((c) => c.what === `POST ${T}/run`)).toEqual([]);
  });

  it("starts with all companies when the saved setting reads them again (AC-75)", async () => {
    serve({ ...SCOPE, search_chosen: true, read_again: true });
    answers[`GET ${T}/run-plan`] = () => planFor(listFor(current), { scopes: { to_read: [], all: IDS, failed: [] } });
    open();
    const start = await openDialog();
    expect((await start.findByRole("radio", { name: "All companies 6" }) as HTMLInputElement).checked).toBe(true);
    expect(start.getByRole("radio", { name: "New and changed 0" })).toBeTruthy();
  });

  it("does not start with a limit of 0, and starts without a limit when the field is empty (AC-76)", async () => {
    open();
    const start = await openDialog();
    const limit = await start.findByLabelText("Cost limit in USD");
    fireEvent.change(limit, { target: { value: "0" } });
    expect(isOff(start.getByRole("button", { name: "Start" }))).toBe(true);
    fireEvent.change(limit, { target: { value: "" } });
    expect(isOff(start.getByRole("button", { name: "Start" }))).toBe(false);
    expect(start.getByText("No limit")).toBeTruthy();
  });
});

describe("a list that is kept in reviews", () => {
  it("cannot start a run, says why and leads to Changes (AC-125)", async () => {
    answers[`GET ${T}`] = approved({ reviews: "can_start", last_approved: { version: 1, approved_at: "2026-12-01T00:00:00Z", count: 4 } as ThemeState["last_approved"] });
    serve({ ...SCOPE, search_chosen: true });
    open();
    expect(isOff(await startButton())).toBe(true);
    expect(await screen.findByText("This list is kept in reviews. Start the next review first.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Go to Changes" }).getAttribute("href")).toBe("#/rdLab/search/t1/1/changes");
  });
});

describe("the dots of a search", () => {
  it("draws no more than 2,000 dots and says how many companies one dot is (AC-68)", () => {
    const { container, rerender } = render(<FunnelStrip companies={751} goOn={106} width={280} />);
    expect(container.querySelectorAll("circle")).toHaveLength(751);
    expect(container.querySelectorAll("circle.on")).toHaveLength(106);
    expect(screen.getByText("One dot is one company.")).toBeTruthy();
    rerender(<FunnelStrip companies={5000} goOn={2500} width={280} />);
    expect(container.querySelectorAll("circle").length).toBeLessThanOrEqual(2000);
    expect(screen.getByText("One dot is 3 companies.")).toBeTruthy();
  });
});

describe("what is not known yet", () => {
  /** an answer that comes when the test lets it */
  const held = (answer: (body: never) => unknown) => { let go = () => undefined as void; const gate = new Promise<void>((done) => { go = done; }); return { answer: async (body: never) => { await gate; return answer(body); }, go: () => go() }; };

  it("marks the search just chosen while it is being saved, not the one before", async () => {
    const put = held((body) => { serve(body); return listFor(body); });
    answers[`PUT ${T}/companies`] = put.answer;
    open();
    fireEvent.click((await column("Wide search")).getByRole("button", { name: "Choose this search" }));
    expect((await column("Wide search")).getByText("Chosen")).toBeTruthy();
    expect((await column("Narrow search")).queryByText("Chosen")).toBeNull();
    put.go();
    await waitFor(() => expect(current.search_words).toBe(false));
    expect((await column("Wide search")).getByText("Chosen")).toBeTruthy();
  });
  it("says that it counts, not 0, until the numbers are there", async () => {
    serve({ ...SCOPE, search_chosen: true });
    const [cov, plan] = [held(() => [cover("A", 2)]), held(() => planFor(listFor(current)))];
    answers[`GET ${T}/companies/coverage`] = cov.answer; answers[`GET ${T}/run-plan`] = plan.answer;
    open();
    const narrow = (await column("Narrow search"));
    expect(narrow.getByText("Counting the reports …")).toBeTruthy(); expect(narrow.getByText("Counting the model calls …")).toBeTruthy();
    expect(narrow.queryByText("0 have a report")).toBeNull();
    cov.go(); plan.go();
    expect(await narrow.findByText("1 has a report")).toBeTruthy(); expect(await narrow.findByText("Up to 36 model calls.")).toBeTruthy();
  });
  it("starts no run while a change made in the window is being saved", async () => {
    serve({ ...SCOPE, search_chosen: true });
    const put = held((body) => { serve(body); return listFor(body); });
    answers[`PUT ${T}/companies`] = put.answer;
    open();
    const box = await openDialog();
    fireEvent.click(await box.findByRole("switch", { name: "Read the type of link" }));
    const start = () => screen.getByRole("button", { name: "Start" }) as HTMLButtonElement;
    await waitFor(() => expect(start().disabled).toBe(true));
    put.go();
    await waitFor(() => expect(start().disabled).toBe(false));
  });
  it("does not take a limit it cannot read for no limit", async () => {
    serve({ ...SCOPE, search_chosen: true });
    open();
    const start = await openDialog();
    const field = await start.findByLabelText("Cost limit in USD") as HTMLInputElement;
    Object.defineProperty(field, "validity", { value: { badInput: true }, configurable: true });
    fireEvent.input(field, { target: { value: "" } }); // what a browser gives for "1e"
    expect(screen.getByText("The limit must be above 0.")).toBeTruthy();
    expect(isOff(start.getByRole("button", { name: "Start" }))).toBe(true);
  });
  it("draws the reports of stage 3 as wide as their share, and colours the ones the last run read", async () => {
    serve({ ...SCOPE, search_chosen: true });
    open();
    const narrow = await screen.findByRole("article", { name: "Narrow search" });
    await waitFor(() => expect(narrow.querySelectorAll(".tl-strip")).toHaveLength(2));
    const stage3 = () => narrow.querySelectorAll(".tl-strip")[1];
    expect([stage3().querySelectorAll("circle").length, stage3().querySelectorAll(".on").length]).toEqual([3, 3]);
    expect(within(narrow).getByText("How many of them go on is known after a run.")).toBeTruthy();
    cleanup();
    answers[`GET ${T}/runs`] = [{ run_id: "r1", companies: 6, cost_limit_usd: null, cost_usd: 1, models: "normal", read: 1, schema_version: 1, search: "narrow", started_at: "2026-12-30T10:00:00Z", started_by: "Ana", state: "finished" }];
    open();
    const again = await screen.findByRole("article", { name: "Narrow search" });
    await waitFor(() => expect(again.querySelectorAll(".tl-strip")[1]?.querySelectorAll(".on")).toHaveLength(1));
  });
});

describe("what a click saves", () => {
  const chosen = (over: Partial<Scope> = {}) => serve({ ...SCOPE, search_chosen: true, ...over });
  const withCodes = () => { const list = () => listFor(current, { industry_codes: CODES, no_code: 1 }); answers[`GET ${T}/companies`] = list; answers[`PUT ${T}/companies`] = (body: Scope) => { current = body; return list(); }; };

  it("takes every requirement back when a wide search is chosen", async () => {
    chosen({ must_match: ["segments"], industry_codes: ["27"], without_code: false });
    open();
    fireEvent.click((await column("Wide search")).getByRole("button", { name: "Choose this search" }));
    expect(await lastPut()).toMatchObject({ must_match: [], industry_codes: [], without_code: true, can_find: ["words", "meaning", "segments", "chain"] });
  });
  it("keeps the chosen industries when Include becomes Require, never saves none, and turns No code off", async () => {
    chosen({ search_words: false, can_find: ["words", "code"], industry_codes: ["27"] }); withCodes();
    open();
    const industry = within(await screen.findByRole("group", { name: "Industries" }));
    fireEvent.click(industry.getByRole("button", { name: /^27/ }));
    expect(puts()).toEqual([]);
    fireEvent.click(within(screen.getByRole("group", { name: "Industry" })).getByRole("button", { name: "Require" }));
    expect(await lastPut()).toMatchObject({ industry_codes: ["27"], can_find: ["words"] });
    fireEvent.click(await screen.findByRole("button", { name: "No code 1" }));
    await waitFor(() => expect(puts().at(-1)!.without_code).toBe(false));
  });
  it("goes from the whole report back to passages, and saves nothing for the default of the reported revenue", async () => {
    chosen({ whole_report: true, reported_revenue: false });
    open();
    fireEvent.click(await screen.findByRole("button", { name: "12 passages" }));
    expect(await lastPut()).toMatchObject({ passages: 12, whole_report: false });
    fireEvent.click(await screen.findByRole("switch", { name: "Reported revenue decides" }));
    await waitFor(() => expect(puts().at(-1)!.reported_revenue).toBeNull());
  });
  it("counts the calls of the chosen reports, names the whole report, and cannot start with none", async () => {
    chosen({ whole_report: true });
    answers[`GET ${T}/run-plan`] = () => planFor(listFor(current), { scopes: { to_read: IDS, all: IDS, failed: ["A"] } });
    open();
    let start = await openDialog();
    expect(start.getByText("Narrow search, the whole report, Standard models, schema version 1")).toBeTruthy();
    fireEvent.click(start.getByRole("radio", { name: "Failed last time 1" }));
    expect(start.getByText("Up to 6 model calls")).toBeTruthy();
    cleanup();
    chosen();
    open();
    start = await openDialog();
    fireEvent.click(start.getByRole("radio", { name: "Failed last time 0" }));
    expect(isOff(start.getByRole("button", { name: "Start" }))).toBe(true);
  });
  it("locks the search while the ratings wait for approval", async () => {
    chosen();
    answers[`GET ${T}`] = approved({ ratings: { ...approved().ratings, state: "in_review" } });
    open();
    expect(await screen.findByText("The ratings wait for approval. A new run can start after that.")).toBeTruthy();
    expect(isOff(await startButton())).toBe(true);
  });
  it("names the last run only under the search it was made with, and a company with values and a report only once", async () => {
    chosen();
    const last = { run_id: "r1", companies: 6, cost_limit_usd: null, cost_usd: 1, models: "normal", read: 2, schema_version: 1, search: "wide", started_at: "2026-12-30T10:00:00Z", started_by: "Ana", state: "finished" };
    answers[`GET ${T}/runs`] = [last];
    answers[`GET ${T}/companies/coverage`] = [cover("A", 2, { values: 3 }), cover("E", 0, { values: 3 })];
    open();
    expect(await (await column("Narrow search")).findByText("1 only in the Company Ledger")).toBeTruthy();
    expect(screen.queryByText(/Last run: the model read/)).toBeNull();
    cleanup();
    answers[`GET ${T}/runs`] = [{ ...last, search: "narrow" }];
    open();
    expect(await screen.findByText(/Last run: the model read 2 reports\./)).toBeTruthy();
  });
  it("shows the Extraction Profile under the values of the schema and changes it in the window over the page (AC-21)", async () => {
    chosen();
    const view = (profile: string) => ({
      profile, overrides: {}, label: profile, last_run: null, missing_profile: null, problem: null, app: {},
      settings: { mode: profile === "Quick" ? "cheap" : "normal", batch_size: 8, send_below_score: 0.6, passages_per_field: 12, cost_limit_usd: 25, ocr: "auto" },
    });
    let now = view("Standard");
    answers[`GET ${T}/values`] = { state: "not_started", schema_version: 1, fields: [], rows: [], missing: 0, reason: null, done: null, total: null, cost_usd: null, cost_limit_usd: null, profiles: [], profile_changed: false, old_rows: 0 };
    answers[`GET ${T}/extraction-profile`] = () => ({ ...now, base: now.settings });
    answers[`PUT ${T}/extraction-profile`] = (body: { profile: string }) => { now = view(body.profile); return { ...now, base: now.settings }; };
    answers["GET /api/argus/profiles"] = { profiles: [{ name: "Standard", default: true, settings: now.settings }, { name: "Quick", default: false, settings: view("Quick").settings }] };
    answers["GET /api/argus/profiles/app-settings"] = { normal: {}, cheap: {}, max: {} };
    answers["GET /api/extraction/pipeline"] = { modes: {} };
    answers["GET /api/me"] = { user_id: "ana", display_name: "Ana", role: "analyst" };
    open();
    expect(await screen.findByText("Extraction Profile: Standard")).toBeTruthy();
    expect(screen.getByText("For finding companies.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Change the Extraction Profile" }));
    const win = within(await screen.findByRole("dialog", { name: "Extraction Profile" }));
    fireEvent.change(await win.findByRole("combobox", { name: "Profile" }), { target: { value: "Quick" } });
    await win.findByText("Saved.");
    fireEvent.click(win.getAllByRole("button", { name: "Close" }).at(-1)!);
    expect(await screen.findByText("Extraction Profile: Quick")).toBeTruthy();
    expect(window.location.hash).toBe("#/rdLab/search/t1/1/search");
    answers[`GET ${T}/schema-draft`] = { schema: { schema_id: "s", version: 1, name: "S", description: "", release_flag: true, fields: [] }, choice_version: 1, approved: { version: 1, released_by: "bo", released_at: "2026-12-30T10:00:00Z" }, source: "graph", copied_from: null, preset: "recommended", groups: [], own: {}, other: [] };
    fireEvent.click(screen.getByRole("button", { name: "Change the Extraction Profile" }));
    fireEvent.click(await screen.findByRole("button", { name: "Back to schema" }));
    fireEvent.click(await screen.findByRole("button", { name: "Next: Extraction Profile" })); // the way forward is there on Search too
    expect(await screen.findByRole("dialog", { name: "Extraction Profile" })).toBeTruthy();
  });
});
