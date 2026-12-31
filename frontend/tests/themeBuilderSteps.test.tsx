// Theme Lab's pages (Overview, Theme Machine, Companies, Search & Results), against a stubbed server.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { HashRouter } from "react-router-dom";
import type { components } from "../src/api/schema.gen";
import { setMe } from "../src/lib/auth";
import { canLeave } from "../src/lib/leaveGuard";
import { createQueryClient } from "../src/lib/queryClient";
import { readThemeGraph } from "../src/lib/useThemeGraph";
import { WorkbenchShell } from "../src/components/workbench/WorkbenchShell";
import { ThemeLab } from "../src/pages/theme-builder/ThemeLab";
import { LastThemeNav } from "../src/pages/theme-builder/ThemeLabNav";
import { companiesHref, graphHref, machineHref, parseAddress, searchHref } from "../src/pages/theme-builder/address";
import type { GraphEdge, GraphNode } from "../src/lib/themeGraphView";
import { edgeWords, linksOf, wholeColumns } from "../src/pages/theme-builder/graphLayout";
import type { CompanyRating, RunView, ThemeCompanies, ThemeState } from "../src/pages/theme-builder/themeApi";
import { PanelHost } from "./PanelHost";

HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) { this.setAttribute("open", ""); }; // jsdom has none

type Overrides = Partial<Omit<ThemeState, "ratings" | "build">> & { ratings?: Partial<ThemeState["ratings"]>; build?: Partial<ThemeState["build"]> };
const theme = ({ ratings, build, ...over }: Overrides = {}): ThemeState => ({
  taxonomy_id: "t1", version: 1, name: "Electrolyser makers", description: "Machines that split water.", status: "draft", activities: ["Makes electrolysers"], not_in_theme: ["Buys electrolysers"],
  sources: [], signal_id: null, boxes: 0, boxes_open: 0, submitted_by: null, approved_by: null, reason: null, run_id: null, run_status: null, new_filings: 0, next_step: "machine", next_text: "Build the graph",
  build: { state: "idle", started_at: null, error: null, instruction: "", ...build } as ThemeState["build"],
  ratings: { rated: 0, unclear: 0, state: "draft", reason: null, sent_at: null, sent_count: 0, submitted_by: null, ...ratings } as ThemeState["ratings"],
  ...over,
});
const approved = (over: Overrides = {}) => theme({ status: "approved", boxes: 3, approved_by: "boss", next_step: "companies", ...over });
const finished = (over: Overrides = {}) => approved({ run_id: "r1", run_status: "completed", ...over });

const node = (node_id: string, kind: GraphNode["kind"], name: string, over: Partial<GraphNode> = {}) =>
  ({ node_id, kind, name, status: "proposed", definition: `${name} as used here.`, sources: [], synonyms: [], abbreviations: [], translations: {}, industry_codes: [], proposed_at: "2026-12-01T00:00:00Z", proposer: { kind: "model", id: "m" }, ...over }) as unknown as GraphNode;
const edge = (from_node_id: string, to_node_id: string, over: Partial<GraphEdge> = {}) => ({ edge_id: `${from_node_id}-${to_node_id}`, from_node_id, to_node_id, relation: "uses", sources: [], status: "proposed", ...over }) as unknown as GraphEdge;
const NODES = [
  node("act", "BusinessActivity", "Makes electrolysers", { status: "approved" }), node("pem", "ProductTechnology", "PEM electrolyser"),
  node("ir", "InputMaterial", "Iridium", { sources: [{ title: "Hydrogen Review", url: "https://example.org/a.pdf", page: 12, quote: "Iridium ".repeat(80).trim() }] as GraphNode["sources"] }),
  node("use", "Application", "Green hydrogen"),
];
const EDGES = [edge("ir", "pem"), edge("act", "pem"), edge("pem", "use")];

/** What a theme starts with: no filter, search words, 12 passages, the company reading. */
const SETTINGS = {
  regions: [], sectors: [], industry_codes: [], without_code: true, search_words: true, passages: 12, reported_revenue: null, company_reading: true, link_types: true, links: null,
  can_find: [], must_match: [], meaning_top: 50, small_models: null, find_in: ["segments", "pages", "earlier"], near_words: true, models: "normal", whole_report: false, without_report: "keep",
};
const SCOPE = { ...SETTINGS, source_id: "p1", check_anyway: [], read_again: false, profile: null, study: null, search_chosen: false };

type Handler = unknown | ((body: never) => unknown);
let answers: Record<string, Handler>;
let calls: { what: string; body: unknown }[];
const T = "/api/theme-builder/themes/t1/1";

/** A refusal of the server, as FastAPI words it. */
class Refused { constructor(readonly status: number, readonly detail: string) {} }

beforeEach(() => {
  calls = [];
  answers = {
    "GET /api/theme-builder/profiles": [{ name: "Standard", built_in: true, saved_at: null, saved_by: null, settings: SETTINGS }], "GET /api/theme-builder/studies": [],
    [`GET ${T}/stages`]: null, "GET /api/theme-builder/themes": [], "GET /api/emerging-themes/radar": { periods: [], companies: [], themes: [] },
    [`GET ${T}`]: theme(), "GET /api/theme-graph/t1/1": { nodes: NODES, edges: EDGES, entries: [] }, "GET /api/rd-lab/universe-sources": { sources: [{ source_id: "p1", name: "World", kind: "portfolio", company_count: 2 }] },
  };
  setMe({ user_id: "ana", display_name: "Ana", role: "analyst" } as never);
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(new URL(String(input), "http://localhost:8000"), init);
    const what = `${request.method} ${new URL(request.url).pathname}`;
    const text = request.method === "GET" ? "" : await request.text();
    const body = text.startsWith("{") ? JSON.parse(text) : undefined;
    if (request.method !== "GET") calls.push({ what, body });
    const answer = answers[what];
    const value = await (typeof answer === "function" ? answer(body) : answer);
    if (value === undefined || value instanceof Refused) return Response.json({ detail: value?.detail ?? `no answer for ${what}` }, { status: value?.status ?? 404 });
    return Response.json(value);
  });
});
afterEach(() => {
  cleanup();
  setMe(null);
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  window.location.hash = "";
  sessionStorage.clear();
});

const open = (hash: string) => {
  window.location.hash = hash;
  render(<HashRouter><QueryClientProvider client={createQueryClient()}><PanelHost><ThemeLab onSendUniverse={() => undefined} /></PanelHost></QueryClientProvider></HashRouter>);
};
const button = (name: string | RegExp) => screen.findByRole("button", { name });
const press = async (name: string | RegExp) => fireEvent.click(await button(name));
const isOff = (el: HTMLElement) => (el as HTMLButtonElement).disabled;
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const sent = (what: string) => waitFor(() => { const call = calls.find((c) => c.what === what); expect(call, `${what} in ${JSON.stringify(calls)}`).toBeTruthy(); return call!.body; });
const asApprover = () => setMe({ user_id: "bo", display_name: "Bo", role: "approver" } as never);
const hold = async (name: string) => { const b = await button(name); fireEvent.click(b); fireEvent.click(b); }; // a click that is no hand asks once more

describe("addresses", () => {
  it("reads every address it builds", () => {
    const at = { taxonomyId: "t 1", version: 2 };
    const read = (href: string) => { const [path, search] = href.slice(1).split("?"); return parseAddress(path, search ? `?${search}` : ""); };
    expect(read(companiesHref(at))).toEqual({ screen: "companies", theme: at });
    expect(read(machineHref(at))).toEqual({ screen: "machine", theme: at });
    expect(read(searchHref(null))).toEqual({ screen: "search", theme: null, tab: null });
    expect(read(searchHref(at, "run"))).toEqual({ screen: "search", theme: at, tab: "run" });
    expect(read(graphHref("choose", { signal: "r 1" }))).toEqual({ screen: "machine", theme: null, from: "choose", signal: "r 1" });
    expect(read(graphHref("new"))).toMatchObject({ from: "new", theme: null });
    expect(read(graphHref("extend", { theme: at }))).toMatchObject({ from: "extend", theme: at });
    expect(read(graphHref("version", { theme: at }))).toMatchObject({ from: "version", theme: at });
  });
  it("opens the Overview for an address from before the five steps", () => {
    expect(parseAddress("/rdLab", "?theme=t1")).toEqual({ screen: "start" });
    expect(parseAddress("/rdLab/thesis", "")).toEqual({ screen: "start" });
  });
});

describe("the drawing of a graph", () => {
  it("places the boxes in columns from materials to uses, and drops a column without boxes", () => {
    const columns = (nodes: GraphNode[]) => wholeColumns(nodes, EDGES).map((c) => [c.label, c.nodes.map((n) => n.node_id)]);
    expect(columns(NODES)).toEqual([["Materials", ["ir"]], ["Technologies", ["pem"]], ["Activities", ["act"]], ["Used for", ["use"]]]);
    expect(columns(NODES.slice(0, 2)).map(([label]) => label)).toEqual(["Technologies", "Activities"]);
  });
  it("puts a box next to the box it is linked to", () => {
    const alk = node("alk", "ProductTechnology", "Alkaline"), ni = node("ni", "InputMaterial", "Nickel");
    const [materials] = wholeColumns([ni, NODES[2], NODES[1], alk], [edge("ir", "pem"), edge("ni", "alk")]);
    expect(materials.nodes.map((n) => n.node_id)).toEqual(["ir", "ni"]);
  });
  it("says on which side of a box each link stands, in words, and leaves rejected links and the theme out", () => {
    const relation = (from: string, to: string, name: string, status = "approved") => edge(from, to, { relation: name, status } as Partial<GraphEdge>);
    const nodes = [...NODES, node("t", "Theme", "Hydrogen"), node("alk", "ProductTechnology", "Alkaline")];
    const links = linksOf(NODES[1], nodes, [relation("ir", "pem", "INPUT_TO"), relation("act", "pem", "PRODUCES"), relation("pem", "use", "USED_IN"), relation("pem", "alk", "SUBSTITUTES_FOR"), relation("use", "pem", "USES_TECHNOLOGY", "rejected"), relation("t", "pem", "INCLUDES_ACTIVITY")]);
    expect(links.map((l) => `${l.side}: ${l.words} ${l.other.name}`).sort()).toEqual(["Downstream: Used for Green hydrogen", "Other links: Can replace Alkaline", "Upstream: Made by Makes electrolysers", "Upstream: Needs Iridium"]);
    expect([edgeWords("PRODUCES", true), edgeWords("PRODUCES", false), edgeWords("NEW_ONE", true)]).toEqual(["Makes", "Made by", "Linked to"]);
  });
});

it("keeps the theme's pages in the left pane on the Overview", async () => {
  answers[`GET ${T}`] = approved();
  window.location.hash = "#/rdLab/machine/t1/1";
  render(<HashRouter><QueryClientProvider client={createQueryClient()}><WorkbenchShell leftPane="page" rightPane={null} onPick={() => undefined}><ThemeLab onSendUniverse={() => undefined} /></WorkbenchShell></QueryClientProvider></HashRouter>);
  const pane = () => within(screen.getByRole("navigation", { name: "Theme Lab" }));
  const steps = () => pane().queryByRole("link", { name: "2. Companies" })?.getAttribute("href");
  await waitFor(() => expect(steps()).toBe("#/rdLab/companies/t1/1"));
  fireEvent.click(pane().getByRole("link", { name: "Overview" }));
  await waitFor(() => expect(pane().getByRole("link", { name: "Overview" }).getAttribute("aria-current")).toBe("page"));
  expect(steps()).toBe("#/rdLab/companies/t1/1");
});

describe("the left pane of a theme that is not read yet", () => {
  const STEP_LINKS = ["machine", "companies", "search"].map((s) => `#/rdLab/${s}/t1/1`);
  const pane = () => within(screen.getByRole("group", { name: "Theme" }));
  const links = () => pane().getAllByRole("link").slice(1).map((a) => a.getAttribute("href"));
  const shell = (hash: string, page = <ThemeLab onSendUniverse={() => undefined} />) => {
    window.location.hash = hash;
    render(<HashRouter><QueryClientProvider client={createQueryClient()}><WorkbenchShell leftPane="page" rightPane={null} onPick={() => undefined}>{page}</WorkbenchShell></QueryClientProvider></HashRouter>);
  };

  it("links every step while it loads, then only the ones it has reached", async () => {
    let arrive = (_: ThemeState) => {};
    answers[`GET ${T}`] = () => new Promise<ThemeState>((done) => { arrive = done; });
    shell("#/rdLab/machine/t1/1");
    await waitFor(() => expect(links()).toEqual(STEP_LINKS));
    expect(pane().queryByTitle("Opens once the work gets here")).toBeNull();
    arrive(theme());
    await waitFor(() => expect(links()).toEqual(STEP_LINKS.slice(0, 1)));
  });
  it("links every step when the read fails, none when the theme does not exist", async () => {
    answers[`GET ${T}`] = new Refused("Not allowed.", 403);
    shell("#/rdLab/machine/t1/1");
    await screen.findByRole("alert");
    expect(links()).toEqual(STEP_LINKS);
    cleanup();
    answers[`GET ${T}`] = undefined;
    shell("#/rdLab/machine/t1/1");
    await screen.findByText(/This theme does not exist/);
    expect(links()).toEqual(["#/rdLab/machine"]);
  });
  it("keeps the theme that was open last on Theme Radar", async () => {
    answers[`GET ${T}`] = approved();
    shell("#/rdLab/machine/t1/1");
    await screen.findAllByRole("link", { name: "2. Companies" });
    await waitFor(() => expect(sessionStorage.getItem("arp.themeLab.lastTheme")).toContain("t1"));
    cleanup();
    render(<QueryClientProvider client={createQueryClient()}><HashRouter><LastThemeNav onRadar /></HashRouter></QueryClientProvider>);
    expect(links()).toEqual(STEP_LINKS);
    expect(screen.getByRole("link", { name: "Overview" }).getAttribute("aria-current")).toBe("true");
  });
});

it("reads an empty graph as no graph", async () => {
  await expect(readThemeGraph("t1", 1)).resolves.toMatchObject({ nodes: NODES });
  answers["GET /api/theme-graph/t1/1"] = { nodes: [], edges: [], entries: [] };
  await expect(readThemeGraph("t1", 1)).rejects.toThrow("no graph");
});

describe("the Overview", () => {
  it("opens a theme at its next step and starts a new theme from a signal", async () => {
    answers["GET /api/theme-builder/themes"] = [approved({ next_step: "companies", next_text: "Choose companies" }), theme({ version: 2, next_step: "machine", next_text: "Check 2 boxes" })];
    answers["GET /api/emerging-themes/radar"] = { periods: [], companies: [], themes: [{ radar_id: "r1", label: "Steady one", flag: "steady", burst: 1 }, { radar_id: "r2", label: "Fast one", flag: "accelerating", burst: 9 }] };
    open("#/rdLab");
    expect((await screen.findByRole("link", { name: "Electrolyser makers, version 1" })).getAttribute("href")).toBe("#/rdLab/companies/t1/1");
    expect(screen.getByRole("link", { name: "Electrolyser makers, version 2" }).getAttribute("href")).toBe("#/rdLab/machine/t1/2");
    expect(screen.getByRole("link", { name: "Approved, version 1" }).getAttribute("href")).toBe("#/rdLab/machine/t1/1");
    expect(screen.getAllByRole("link", { name: "Not chosen yet" }).map((a) => a.getAttribute("class"))).toEqual(["tb-warn", null]); // only an approved theme waits for the choice
    expect(screen.getByRole("link", { name: "Not started" }).getAttribute("href")).toBe("#/rdLab/machine/t1/2");
    const signals = await screen.findByRole("table", { name: "Emerging radar signals" });
    expect(within(signals).getAllByRole("row").slice(1).map((r) => r.firstChild?.textContent)).toEqual(["Fast one", "Steady one"]);
    expect(within(signals).getByRole("link", { name: "Start, new theme from Fast one" }).getAttribute("href")).toBe("#/rdLab/machine?signal=r2");
    expect(screen.getByRole("link", { name: "New theme" }).getAttribute("href")).toBe("#/rdLab/machine");
    expect(within(signals).getByRole("columnheader", { name: "Jump" })).toBeTruthy(); // spec nine-medium-ux-findings AC-62, AC-95: not "Burst", no σ
    expect(within(signals).getAllByRole("row")[1].textContent).not.toContain("σ");
    expect(within(signals).getAllByRole("row")[1].textContent).toContain("9.0");
    expect(screen.getByRole("columnheader", { name: "Theme" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Your themes" })).toBeTruthy();
  });
  it("opens the newest version from a link without one, also when the list was read before that version", async () => {
    answers["GET /api/theme-builder/themes"] = [approved({ next_step: "companies" })];
    open("#/rdLab");
    await screen.findByRole("link", { name: "Electrolyser makers" });
    answers["GET /api/theme-builder/themes"] = [approved({ next_step: "companies" }), theme({ version: 2, next_step: "machine" })];
    window.location.hash = "#/rdLab/theme/t1";
    await waitFor(() => expect(window.location.hash).toBe("#/rdLab/machine/t1/2"));
  });
  it("opens the run of the version it belongs to, and says when a link leads nowhere", async () => {
    answers["GET /api/theme-builder/themes"] = [approved({ next_step: "search" }), theme({ version: 2, next_step: "machine" })];
    answers["GET /api/runs/r1"] = { run_id: "r1", params: { taxonomy_id: "t1", taxonomy_version: 1 } };
    open("#/rdLab/run/r1");
    await waitFor(() => expect(window.location.hash).toBe("#/rdLab/search/t1/1/run"));
    window.location.hash = "#/rdLab/theme/gone";
    expect(await screen.findByText(/a theme or a run that Theme Lab does not have/)).toBeTruthy();
  });
  it("says what the server refused", async () => {
    answers["GET /api/theme-builder/themes"] = new Refused(500, "The store is down.");
    open("#/rdLab");
    expect((await screen.findByRole("alert")).textContent).toContain("The store is down.");
  });
});

const TRACE = "GET /api/theme-graph/t1/1/trace";
const traceOf = (steps: Record<string, number>) => ({ nodes: NODES.filter((n) => n.node_id in steps).map((n) => ({ ...n, step: steps[n.node_id], distance: 1, path_to_theme: [] })), edges: EDGES, more: {} });

describe("the graph in Theme Lab", () => {
  it("shows the whole graph, then what is before and after the chosen box, and only what is approved", async () => {
    answers[`GET ${T}`] = theme({ boxes: 4, boxes_open: 3 });
    answers[TRACE] = traceOf({ act: -1, pem: 0, ir: -1, use: 1 });
    open("#/rdLab/machine/t1/1");
    await press(/PEM electrolyser/);
    expect(screen.getByText("Used for", { selector: ".tg-col-head" })).toBeTruthy();
    expect(screen.queryByText("Downstream 1")).toBeNull();
    await press("Both");
    expect(await screen.findByText("Downstream 1")).toBeTruthy();
    expect(screen.getByText("Upstream 1")).toBeTruthy();
    expect((await button(/PEM electrolyser/)).getAttribute("aria-current")).toBe("true");
    await press("Whole graph"); await press("Approved only");
    const cards = () => [...document.querySelectorAll(".tg-card")].map((c) => c.textContent);
    expect(cards()).toHaveLength(1);
    expect(cards()[0]).toContain("Makes electrolysers");
  });
  it("counts the boxes it can draw, without the theme itself and its links", async () => {
    answers["GET /api/theme-graph/t1/1"] = { nodes: [...NODES, node("t", "Theme", "Hydrogen")], edges: [...EDGES, edge("use", "t")], entries: [] };
    answers[`GET ${T}`] = theme({ boxes: 4 });
    open("#/rdLab/machine/t1/1");
    expect(await screen.findByText(new RegExp(`^4 nodes · ${EDGES.length} edges`))).toBeTruthy();
  });
  it.each([["ana", "Proposed by ana on"], ["strata-pilot", "Proposed by ARP on"], ["system", "Proposed on"]])("says who proposed a box: for %s it reads %s", async (id, shown) => {
    answers["GET /api/theme-graph/t1/1"] = { nodes: NODES.map((n) => ({ ...n, proposer: { kind: "user", id } })), edges: EDGES, entries: [] };
    answers[`GET ${T}`] = theme({ boxes: 4 });
    open("#/rdLab/machine/t1/1");
    await press(/PEM electrolyser/);
    expect(await screen.findByText(new RegExp(shown))).toBeTruthy();
  });
  it("says when nothing comes before the chosen box", async () => {
    answers[`GET ${T}`] = theme({ boxes: 4 });
    answers[TRACE] = traceOf({ act: 0 });
    open("#/rdLab/machine/t1/1");
    await press("Upstream");
    expect(await screen.findByText("The graph has nothing upstream of Makes electrolysers.")).toBeTruthy();
  });
});

describe("the pages of a theme", () => {
  it("shows what another person did meanwhile, on the next page and when the window is in front again", async () => {
    const at = (state: "draft" | "in_review" | "approved") => finished({ next_step: "result", ratings: { rated: 1, state } });
    answers[`GET ${T}`] = at("draft");
    answers[`GET ${T}/ratings`] = [RATING];
    open("#/rdLab/search/t1/1/result");
    expect(await screen.findByText(/You submit the list in Delivery/)).toBeTruthy();
    answers[`GET ${T}`] = at("approved");
    window.location.hash = "#/rdLab/search/t1/1/run";
    await waitFor(() => expect(screen.getByRole("tab", { selected: true }).textContent).toBe("Run"));
    window.location.hash = "#/rdLab/search/t1/1/result";
    expect(await screen.findByText(/The list is submitted or approved/)).toBeTruthy();
    answers[`GET ${T}`] = at("draft");
    answers[`GET ${T}/ratings`] = [{ ...RATING, name: "Alpha Hydrogen" }]; // the list changed together with the state
    window.dispatchEvent(new Event("focus"));
    expect(await screen.findByText(/You submit the list in Delivery/)).toBeTruthy();
    expect(await screen.findByText("Alpha Hydrogen")).toBeTruthy();
  });
  it("leaves out a description that only names an internal file", async () => {
    answers[`GET ${T}`] = theme({ description: "Golden-set taxonomy for tests/golden/exposure/makers." });
    open("#/rdLab/machine/t1/1");
    await screen.findByRole("heading", { level: 1, name: "Theme Machine" });
    expect(document.body.textContent).not.toContain("tests/golden");
  });
  it("keeps a description that speaks of tests", async () => {
    answers[`GET ${T}`] = theme({ boxes: 3, description: "Laboratory tests/inspections of cables." });
    open("#/rdLab/machine/t1/1");
    expect(await screen.findByText("Laboratory tests/inspections of cables.")).toBeTruthy();
  });
  it("draws the graph of a theme that has boxes, between where it stands and what belongs to it", async () => {
    answers[`GET ${T}`] = theme({ boxes: 4, boxes_open: 2 });
    open("#/rdLab/machine/t1/1");
    expect(await screen.findByRole("group", { name: "Theme graph" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Theme Graph" })).toBeTruthy();
    cleanup();
    answers[`GET ${T}`] = theme({ boxes: 0 });
    open("#/rdLab/machine/t1/1");
    await screen.findByRole("heading", { level: 1, name: "Theme Machine" });
    expect(screen.queryByRole("heading", { name: "Theme Graph" })).toBeNull(); // a theme without boxes has nothing to draw
  });
  it("has the headings of Theme Machine in order, also for a draft that has no other version (AC-43)", async () => {
    answers[`GET ${T}`] = theme({ boxes: 4, boxes_open: 2 });
    open("#/rdLab/machine/t1/1");
    await screen.findByRole("group", { name: "Theme graph" });
    expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual(["About this theme", "Sources", "Theme Graph", "Versions"]);
    expect(screen.queryByRole("table", { name: /schema/i })).toBeNull();
  });
  it("asks for a theme when none is open", async () => {
    open("#/rdLab/search");
    expect((await screen.findByRole("link", { name: "Go to Theme Machine" })).getAttribute("href")).toBe("#/rdLab/machine");
  });
  it("says of a draft what has not started, in the row of the Overview", async () => {
    answers["GET /api/theme-builder/themes"] = [theme({ boxes: 4, boxes_open: 2 })];
    open("#/rdLab");
    const row = within(await screen.findByRole("table", { name: "Your themes" })).getAllByRole("row")[1];
    expect([...row.children].map((c) => c.textContent)).toEqual(["Electrolyser makers", "2 of 4 boxes to check", "Not chosen yet", "No run yet", "Not submitted yet", "–"]);
    answers[`GET ${T}`] = theme({ boxes: 4, boxes_open: 2 });
    open("#/rdLab/machine/t1/1");
    expect(await screen.findByRole("link", { name: "Hydrogen Review" })).toBeTruthy(); // a source of the graph
  });
  it("shows what a finished theme has sent, in the row of the Overview", async () => {
    answers["GET /api/theme-builder/themes"] = [finished({ next_step: "delivery", ratings: { rated: 2, state: "approved", sent_at: "2026-12-02T00:00:00Z", sent_count: 2 } })];
    open("#/rdLab");
    const row = within(await screen.findByRole("table", { name: "Your themes" })).getAllByRole("row")[1];
    expect([...row.children].map((c) => c.textContent).slice(3, 5)).toEqual(["Reviewed", "Sent 2 Dec 2026"]);
  });
  it.each<[string, ThemeState, string[]]>([
    ["a draft", theme({ boxes: 4, boxes_open: 2 }), ["2 of 4 boxes to check *", "Not chosen yet", "No run yet", "Not submitted yet", "–"]],
    ["a theme that waits for approval", theme({ boxes: 4, status: "in_review" }), ["In review *", "Not chosen yet", "No run yet", "Not submitted yet", "–"]],
    ["a schema that waits", approved({ next_step: "machine" }), ["Approved, version 1 *", "Not chosen yet", "No run yet", "Not submitted yet", "–"]],
    ["no index", approved({ next_step: "companies" }), ["Approved, version 1", "Not chosen yet *", "No run yet", "Not submitted yet", "–"]],
    ["no run", approved({ next_step: "search", source_name: "World", source_count: 1249 }), ["Approved, version 1", "1,249, World", "No run yet *", "Not submitted yet", "–"]],
    ["a stopped run", finished({ next_step: "run", run_status: "cancelled" }), ["Approved, version 1", "Not chosen yet", "Stopped *", "Not submitted yet", "–"]],
    ["a failed run", finished({ next_step: "run", run_status: "failed" }), ["Approved, version 1", "Not chosen yet", "Failed *", "Not submitted yet", "–"]],
    ["an unclear level (AC-52)", finished({ next_step: "review", source_name: "World", source_count: 2, ratings: { unclear: 0, unclear_levels: 1 } }), ["Approved, version 1", "2, World", "1 point to review *", "Not submitted yet", "–"]],
    ["ratings to submit", finished({ next_step: "delivery", source_name: "World", source_count: 2, ratings: { unclear_levels: 0 } }), ["Approved, version 1", "2, World", "Reviewed", "Not submitted yet *", "–"]],
    ["ratings that wait for approval", finished({ next_step: "delivery", source_name: "World", source_count: 2, ratings: { state: "in_review", unclear: 1, unclear_levels: 0 } }), ["Approved, version 1", "2, World", "Reviewed", "Waits for approval *", "–"]],
    ["a run, no index (AC-33)", finished({ next_step: "companies", run_companies: 29 }), ["Approved, version 1", "29 companies, from an earlier run *", "Reviewed", "Not submitted yet", "–"]],
    ["a run of one company (AC-34)", finished({ next_step: "search", run_companies: 1 }), ["Approved, version 1", "1 company, from an earlier run", "Reviewed", "Not submitted yet", "–"]],
    ["a run that is running (AC-85)", finished({ next_step: "run", run_status: "running", run_companies: 29 }), ["Approved, version 1", "29 companies, in this run", "Running", "Not submitted yet", "–"]],
    ["a failed run (AC-86)", finished({ next_step: "run", run_status: "failed", run_companies: 29 }), ["Approved, version 1", "29 companies, from an earlier run", "Failed *", "Not submitted yet", "–"]],
    ["an index and a run (AC-36)", finished({ next_step: "search", source_name: "MSCI World", source_count: 1249, run_companies: 29 }), ["Approved, version 1", "1,249, MSCI World", "Reviewed", "Not submitted yet", "–"]],
    ["an open review", finished({ next_step: "changes", source_name: "World", source_count: 2, ratings: { unclear_levels: 0 }, open_review: { review_id: "r", name: "Q1 2027", version: 1 } as never }), ["Approved, version 1", "2, World", "Reviewed", "Not submitted yet", "Q1 2027"]],
  ])("the row of the Overview, * for a cell that waits for a person: %s", async (_, t, expected) => {
    answers["GET /api/theme-builder/themes"] = [t];
    open("#/rdLab");
    const row = within(await screen.findByRole("table", { name: "Your themes" })).getAllByRole("row")[1];
    expect([...row.children].slice(1).map((c) => c.textContent + (c.querySelector(".tb-warn") ? " *" : ""))).toEqual(expected);
    expect([...row.children].slice(1).map((c) => c.getAttribute("data-label"))).toEqual(["1. Theme Machine", "2. Companies", "3. Search & Results", "Delivery", "Next review"]); // the phone shows them
  });
});

it("the Theme Machine says what could not be loaded, not that it is missing", async () => {
  answers[`GET ${T}`] = approved();
  answers["GET /api/theme-graph/t1/1"] = new Refused(500, "The graph store is down.");
  answers[`GET ${T}/schema`] = new Refused(500, "The schema store is down.");
  open("#/rdLab/machine/t1/1");
  expect((await screen.findAllByText(/The graph store is down/, {}, { timeout: 8000 })).length).toBeGreaterThan(0);
  expect(screen.queryByText("No sources yet.")).toBeNull();
  expect(screen.queryByText(/has no graph|no schema yet/)).toBeNull();
}, 10_000);
it("the page with the graph says that it could not be loaded", async () => {
  answers[`GET ${T}`] = theme({ boxes: 4, boxes_open: 3 });
  answers["GET /api/theme-graph/t1/1"] = new Refused(500, "The graph store is down.");
  open("#/rdLab/machine/t1/1");
  expect((await screen.findAllByText(/The graph store is down/, {}, { timeout: 8000 })).length).toBeGreaterThan(0);
}, 10_000);

describe("Theme Machine, the ways into a graph", () => {
  it("lists only approved graphs, finds one by a box, and goes straight to its Theme Machine", async () => {
    answers["GET /api/theme-builder/themes"] = [approved(), theme({ taxonomy_id: "t2", name: "Half done", boxes: 4 })];
    open("#/rdLab/machine");
    await screen.findByText("Electrolyser makers");
    expect(screen.queryByText("Half done")).toBeNull();
    type("Find a graph", "iridium");
    expect(await screen.findByText("Electrolyser makers")).toBeTruthy();
    type("Find a graph", "copper");
    await screen.findByText(/No graph has/);
    type("Find a graph", "");
    await press("Use Electrolyser makers");
    expect((await screen.findByRole("link", { name: "Use this graph" })).getAttribute("href")).toBe("#/rdLab/machine/t1/1");
    expect(screen.getByRole("link", { name: "Extend Electrolyser makers" }).getAttribute("href")).toBe("#/rdLab/machine/extend/t1/1");
  });
  it("builds a graph from the form, with a found source and what does not belong", async () => {
    answers["POST /api/rd-lab/authority-sources/discover"] = { candidates: [{ name: "Hydrogen Review", url: "https://www.iea.org/h.pdf" }] };
    answers["POST /api/theme-builder/themes"] = theme({ build: { state: "running" } });
    open("#/rdLab/machine/new");
    expect(isOff(await button("Build the graph"))).toBe(true);
    type("Name", "Electrolysers"); type("What is this theme about?", "Machines that split water.");
    await press("Find sources"); await press("Add Hydrogen Review");
    type("Activity", "Makes electrolysers"); await press("Add activity");
    type("Activity", "Buys electrolysers"); fireEvent.change(screen.getByRole("combobox", { name: "Belongs to the theme" }), { target: { value: "no" } });
    await press("Build the graph"); // the typed activity counts without "Add activity"
    expect(await sent("POST /api/theme-builder/themes")).toEqual({
      name: "Electrolysers", description: "Machines that split water.", signal_id: null, sources: [{ title: "Hydrogen Review", publisher: "iea.org", url: "https://www.iea.org/h.pdf" }],
      activities: [{ name: "Makes electrolysers", belongs: true }, { name: "Buys electrolysers", belongs: false }],
    });
    await waitFor(() => expect(window.location.hash).toBe("#/rdLab/machine/t1/1"));
  });
  it("asks before unsaved changes are lost, and not after they are saved", async () => {
    answers[`GET ${T}`] = theme({ boxes: 3 });
    answers[`PUT ${T}`] = theme({ boxes: 3 });
    open("#/rdLab/machine/t1/1");
    await press("Edit");
    await button("Build the graph again");
    expect(canLeave()).toBe(true);
    type("What is this theme about?", "Something else.");
    expect(canLeave()).toBe(false);
    expect(await screen.findByRole("alertdialog", { name: "Discard your changes?" })).toBeTruthy();
    await press("Keep editing");
    await press("Build the graph again");
    await sent(`PUT ${T}`);
    await waitFor(() => expect(canLeave()).toBe(true));
  });
  it("keeps an uploaded PDF as a source", async () => {
    let uploaded = () => undefined as void;
    answers["POST /api/authority-taxonomy/uploads"] = () => new Promise((done) => { uploaded = () => done({ path: "sources/x.pdf" }); });
    open("#/rdLab/machine/new");
    await press("Upload PDF");
    fireEvent.change(await screen.findByLabelText("Choose a PDF or drop it here"), { target: { files: [new File(["%PDF"], "Outlook.pdf", { type: "application/pdf" })] } });
    type("Publisher", "IEA"); type("Name", "N"); type("What is this theme about?", "D"); type("Activity", "A"); await press("Add activity");
    expect(isOff(await button("Build the graph"))).toBe(false);
    await press("Add source");
    await waitFor(async () => expect(isOff(await button("Build the graph"))).toBe(true)); // the graph would miss a source that is still being uploaded
    uploaded();
    expect(await button("Remove Outlook")).toBeTruthy();
    await press("Remove Outlook");
    expect(screen.getByText(/No sources yet/)).toBeTruthy();
  });
  it("shows the server's work, and why it failed", async () => {
    answers[`GET ${T}`] = theme({ build: { state: "running" } });
    open("#/rdLab/machine/t1/1");
    expect(await screen.findByRole("progressbar", { name: "Building the graph" })).toBeTruthy();
    cleanup();
    answers[`GET ${T}`] = theme({ build: { state: "failed", error: "The model gave no boxes." } });
    open("#/rdLab/machine/t1/1");
    expect(await screen.findByText(/The model gave no boxes\./)).toBeTruthy();
  });
  it("extends an approved graph into a new theme and starts a second version", async () => {
    answers[`GET ${T}`] = approved();
    answers["POST /api/theme-builder/themes/extend"] = theme({ taxonomy_id: "t9" });
    answers[`POST ${T}/versions`] = theme({ version: 2 });
    open("#/rdLab/machine/extend/t1/1");
    await button("Propose new boxes");
    type("Name of the new theme", "Catalysts"); type("What should be added?", "Catalyst materials"); await press("Propose new boxes");
    expect(await sent("POST /api/theme-builder/themes/extend")).toEqual({ name: "Catalysts", instruction: "Catalyst materials", taxonomy_id: "t1", version: 1 });
    cleanup();
    open("#/rdLab/machine/version/t1/1");
    await button("Propose new boxes");
    type("What should be added or changed?", "Membranes"); await press("Propose new boxes");
    expect(await sent(`POST ${T}/versions`)).toEqual({ instruction: "Membranes" });
  });
  it("fixes the graph of an approved theme", async () => {
    answers[`GET ${T}`] = approved();
    open("#/rdLab/machine/t1/1");
    expect((await screen.findByRole("link", { name: "Start version 2" })).getAttribute("href")).toBe("#/rdLab/machine/version/t1/1");
    expect(screen.queryByLabelText("Name")).toBeNull();
    cleanup();
    answers["GET /api/theme-builder/themes"] = [approved(), theme({ version: 2, next_step: "machine" })];
    open("#/rdLab/machine/t1/1");
    expect((await screen.findByRole("link", { name: "Version 2" })).getAttribute("href")).toBe("#/rdLab/machine/t1/2");
    expect(screen.queryByRole("link", { name: "Start version 2" })).toBeNull();
  });
  // Spec ten-small-ux-findings, slice 3 (AC-42, AC-43)
  it("says a graph is fixed only for an approved theme that has one", async () => {
    answers[`GET ${T}`] = approved();
    open("#/rdLab/machine/t1/1");
    expect(await screen.findByText("This theme is approved, so its graph is fixed. To change it, start version 2. Version 1 and its results stay as they are.")).toBeTruthy();
    cleanup();
    answers["GET /api/theme-graph/t1/1"] = { nodes: [], edges: [], entries: [] };
    open("#/rdLab/machine/t1/1");
    expect(await screen.findByText("This theme is approved. To change it, start version 2. Version 1 and its results stay as they are.")).toBeTruthy();
    expect(screen.queryByText(/graph is fixed/)).toBeNull();
  });
  it("says that the graph is ready", async () => {
    answers[`GET ${T}`] = theme({ boxes: 11, boxes_open: 10 });
    open("#/rdLab/machine/t1/1");
    await press("Edit");
    expect(await screen.findByText("The graph is ready: 11 boxes, 10 to check. You check them on this page.")).toBeTruthy();
  });
});

describe("Theme Machine, the check of the boxes", () => {
  const checking = (over: Overrides = {}) => theme({ boxes: 4, boxes_open: 3, ...over });
  it("approves and rejects a box, with the source it comes from", async () => {
    answers[`GET ${T}`] = checking();
    for (const id of ["ir", "pem"]) answers[`POST ${T}/boxes/${id}`] = checking();
    open("#/rdLab/machine/t1/1");
    expect(isOff(await button("Submit theme"))).toBe(true);
    await press(/Iridium/);
    await waitFor(() => expect(screen.getAllByRole("link", { name: "Hydrogen Review" }).map((l) => l.parentElement?.textContent)).toContain("Hydrogen Review, page 12")); // also a source of the theme

    await press("Show all");
    expect(screen.getByRole("button", { name: "Show less" })).toBeTruthy();
    await press("Reject");
    expect(isOff(await button("Reject box"))).toBe(true);
    type("Why does it not fit?", "Too far away"); await press("Reject box");
    expect(await sent(`POST ${T}/boxes/ir`)).toEqual({ decision: "reject", reason: "Too far away" });
    await press(/PEM electrolyser/); await press("Approve");
    expect(await sent(`POST ${T}/boxes/pem`)).toEqual({ decision: "approve", reason: "" });
  });
  it("closes the panel of the box that was decided, and not the one opened meanwhile", async () => {
    answers[`GET ${T}`] = checking();
    let release = () => undefined as void;
    answers[`POST ${T}/boxes/ir`] = () => new Promise((done) => { release = () => done(checking()); });
    answers[`POST ${T}/boxes/pem`] = checking();
    open("#/rdLab/machine/t1/1");
    await press(/Iridium/);
    await press("Approve");
    await sent(`POST ${T}/boxes/ir`);
    fireEvent.click(screen.getAllByRole("button", { name: /PEM electrolyser/ }).at(-1)!); // the analyst goes on to the next box while the decision is saved
    await screen.findByRole("heading", { name: "PEM electrolyser" });
    release();
    await new Promise((done) => setTimeout(done, 50));
    expect(screen.getByRole("heading", { name: "PEM electrolyser" })).toBeTruthy();
    await press("Approve");
    await sent(`POST ${T}/boxes/pem`);
    await waitFor(() => expect(screen.queryByRole("heading", { name: "PEM electrolyser" })).toBeNull()); // its own decision closes its own panel
  });
  it("brings a rejected box back", async () => {
    answers[`GET ${T}`] = checking();
    answers["GET /api/theme-graph/t1/1"] = { nodes: [...NODES, node("au", "InputMaterial", "Gold", { status: "rejected" })], edges: EDGES, entries: [] };
    answers[`POST ${T}/boxes/au`] = checking();
    open("#/rdLab/machine/t1/1");
    await press(/^Undo/);
    expect(await sent(`POST ${T}/boxes/au`)).toMatchObject({ decision: "reopen" });
  });
  it("shows a box as approved in Both, also while its neighbour is still to check", async () => {
    const walk = (status: string) => ({ ...traceOf({ pem: 0, ir: -1 }), nodes: traceOf({ pem: 0, ir: -1 }).nodes.map((n) => (n.node_id === "ir" ? { ...n, status } : n)) });
    answers[`GET ${T}`] = checking();
    answers[TRACE] = walk("proposed");
    answers[`POST ${T}/boxes/ir`] = () => { answers[TRACE] = walk("approved"); return checking({ boxes_open: 2 }); };
    open("#/rdLab/machine/t1/1");
    const card = () => [...document.querySelectorAll(".tg-card")].find((c) => c.textContent?.includes("Iridium"))!;
    await press(/PEM electrolyser/); await press("Both");
    await screen.findByText("Upstream 1");
    expect(card().hasAttribute("data-proposed")).toBe(true);
    fireEvent.click(card());
    await press("Approve");
    await waitFor(() => expect(card().hasAttribute("data-proposed")).toBe(false));
  });
  it("the dev sign-in approves its own theme", async () => {
    setMe({ user_id: "dev", display_name: "dev", role: "approver", approves_own: true } as never);
    answers[`GET ${T}`] = checking({ boxes_open: 0 });
    open("#/rdLab/machine/t1/1");
    expect(await screen.findByText(/Submit the theme and approve it/)).toBeTruthy();
    cleanup();
    answers[`GET ${T}`] = checking({ boxes_open: 0, status: "in_review", submitted_by: "dev", submission: "s1" });
    open("#/rdLab/machine/t1/1");
    expect(await screen.findByRole("button", { name: "Hold to approve theme" })).toBeTruthy();
    expect(screen.queryByText(/another approver|A second person has to approve/)).toBeNull();
  });
  it("submits; the submitter can only take it back, another approver approves or sends back", async () => {
    answers[`GET ${T}`] = checking({ boxes_open: 0 });
    answers[`POST ${T}/submit`] = () => (answers[`GET ${T}`] = checking({ boxes_open: 0, status: "in_review", submitted_by: "ana", submission: "s1" }));
    open("#/rdLab/machine/t1/1");
    await press("Submit theme");
    expect(await button("Take back")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Hold to approve theme" })).toBeNull();
    cleanup(); asApprover();
    answers[`POST ${T}/send-back`] = checking();
    answers[`POST ${T}/approve`] = () => (answers[`GET ${T}`] = approved());
    answers[`GET ${T}/schema`] = null;
    open("#/rdLab/machine/t1/1");
    await press("Send back");
    type("What has to change?", "Add nickel"); fireEvent.click(screen.getAllByRole("button", { name: "Send back" }).at(-1)!);
    expect(await sent(`POST ${T}/send-back`)).toEqual({ submission: "s1", reason: "Add nickel" });
    await press("Hold to approve theme"); await press("Press again to confirm"); // a press without a hand asks once more
    expect(await sent(`POST ${T}/approve`)).toEqual({ submission: "s1" });
    expect((await screen.findByRole("link", { name: "Next: Companies" })).getAttribute("href")).toBe("#/rdLab/companies/t1/1");
  });
  it("shows the reason of a theme that came back, and opens the form for a theme without a graph", async () => {
    answers[`GET ${T}`] = checking({ boxes_open: 0, status: "sent_back", reason: "Add nickel" });
    open("#/rdLab/machine/t1/1");
    expect(await screen.findByText(/Add nickel/)).toBeTruthy();
    cleanup();
    answers[`GET ${T}`] = theme();
    open("#/rdLab/machine/t1/1");
    expect(await button("Build the graph")).toBeTruthy();
    cleanup();
    answers[`GET ${T}`] = theme({ build: { state: "running" } });
    open("#/rdLab/machine/t1/1");
    expect(await screen.findByRole("progressbar", { name: "Building the graph" })).toBeTruthy();
  });
});

describe("Theme Machine, the Schema window", () => {  // the window of an approved theme: tests/themeSchemaWindow.test.tsx
  it("previews what the schema gets for each activity while the theme is not approved", async () => {
    answers[`GET ${T}`] = theme({ boxes: 3 });
    open("#/rdLab/machine/t1/1");
    await press("Schema");
    expect(await screen.findByText("What the schema gets for each activity", { selector: "th" })).toBeTruthy();
  });
});

const MODEL_NAMES = { cheap: { reads: "small-read", checks: "small-check" }, normal: { reads: "usual-read", checks: "usual-check" }, max: { reads: "top-read", checks: "top-check" } };

describe("Theme Machine, a schema draft that waits for the approval", () => {
  const waiting = () => approved({ schema: { approved_version: null, approved_by: null, approved_at: null, draft_version: 1 }, next_step: "machine", next_text: "The schema is not approved yet." });
  const draftView = (over = {}) => ({
    schema: { schema_id: "sch_t1_v1", version: 1, name: "Draft", description: "D.", release_flag: false, fields: [{ field_id: "t1_a1_rev", name: "Revenue share", data_type: "percentage", description: "D.", extraction_instructions: "Find it.", seed_keywords: [] }] },
    choice_version: 1, approved: null, source: "graph", copied_from: null, preset: "recommended", own: {}, other: [],
    groups: [{ id: "business", name: "Business activity", question: "How big?", for_all: [{ key: "rev", name: "Revenue share", on: true, differs: 0 }], activities: [{ activity_id: "a1", name: "Makes electrolysers", values: [{ field_id: "t1_a1_rev", key: "rev", name: "Revenue share", type: "percentage", meaning: "Stated share.", on: true, changed_here: false, only_here: false, rules: 0 }] }] }],
    ...over,
  });
  it("keeps Next: Companies off while only a draft waits, and says why (replaces AC-42)", async () => {
    answers[`GET ${T}`] = waiting(); answers[`GET ${T}/schema`] = null;
    open("#/rdLab/machine/t1/1");
    expect(isOff(await button("Next: Companies"))).toBe(true);
    expect(screen.getByText("Approve the schema first.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Approve schema" })).toBeNull();
    expect(screen.getByRole("button", { name: "Draft Schema" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Edit Schema" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Next: Companies" })).toBeNull();
  });
  it("lets an approver approve the draft in the window Draft Schema, with the Workbench beside it", async () => {
    asApprover();
    answers[`GET ${T}`] = waiting(); answers[`GET ${T}/schema`] = null;
    answers[`GET ${T}/schema-draft`] = draftView();
    answers["POST /api/extraction/schemas/sch_t1_v1/versions/1/release"] = draftView().schema;
    open("#/rdLab/machine/t1/1");
    await press("Draft Schema");
    const win = within(await screen.findByRole("dialog"));
    expect((await win.findByRole("link", { name: "Open in Schema Workbench" })).getAttribute("href")).toBe("#/transition/workbench/sch_t1_v1");
    fireEvent.click(await win.findByRole("button", { name: "Hold to approve schema" }));
    fireEvent.click(await win.findByRole("button", { name: "Press again to confirm" }));
    expect(await sent("POST /api/extraction/schemas/sch_t1_v1/versions/1/release")).toEqual({ expected: draftView().schema });
  });
  it("tells an analyst in the window that an approver has to approve it", async () => {
    answers[`GET ${T}`] = waiting(); answers[`GET ${T}/schema`] = null;
    answers[`GET ${T}/schema-draft`] = draftView();
    open("#/rdLab/machine/t1/1");
    await press("Draft Schema");
    const win = within(await screen.findByRole("dialog"));
    expect(await win.findByText("An approver has to approve this schema.")).toBeTruthy();
    expect(win.queryByRole("button", { name: /approve schema/i })).toBeNull();
    expect(win.getByText("1 activity, 1 value", { exact: false })).toBeTruthy();
  });
  it("reads the generated values of an approved theme in the window", async () => {
    answers[`GET ${T}`] = approved({ schema: { approved_version: 1, approved_by: "boss", approved_at: "2026-12-30T10:00:00Z", draft_version: null } });
    answers[`GET ${T}/schema-draft`] = draftView({ schema: { ...draftView().schema, release_flag: true }, approved: { version: 1, released_by: "boss", released_at: "2026-12-30T10:00:00Z" } });
    open("#/rdLab/machine/t1/1");
    expect(await screen.findByRole("link", { name: "Next: Companies" })).toBeTruthy();
    await press("Edit Schema");
    const win = within(await screen.findByRole("dialog"));
    expect(await win.findByText("Schema, version 1", { selector: "h3" })).toBeTruthy();
    expect(win.getByText("Revenue share")).toBeTruthy();
    expect(win.getByRole("link", { name: "Open in Schema Workbench" })).toBeTruthy();
  });
  it("opens the Theme Machine from the Overview and from the old address while the schema waits", async () => {
    answers["GET /api/theme-builder/themes"] = [waiting()];
    open("#/rdLab");
    expect((await screen.findByRole("link", { name: "Electrolyser makers" })).getAttribute("href")).toBe("#/rdLab/machine/t1/1");
    cleanup();
    answers[`GET ${T}`] = waiting(); answers[`GET ${T}/schema`] = null;
    open("#/rdLab/overview/t1/1");
    await waitFor(() => expect(window.location.hash).toBe("#/rdLab/machine/t1/1"));
  });
});

describe("Companies and Search & Results", () => {
  const row = (company_id: string, action: "read" | "has_result" | "missing", over = {}) => ({ company_id, name: `Company ${company_id}`, action, filing: action === "missing" ? null : `${company_id}.pdf`, new_filing: false, region: "Europe", sector: "Utilities", ...over });
  const list = (over: Partial<ThemeCompanies> = {}) => ({ scope: SCOPE, regions: ["Europe"], sectors: ["Utilities", "Industrials"], total: 3, rows: [row("a", "read"), row("b", "has_result"), row("c", "missing")],
    left_out: [], industry_codes: [], no_code: 0, activities: 1, filters_changed: false, reported_revenue_default: true,
    found: { code: null, segments: 0, chain: null, pages: 0, earlier: 0 }, search: "narrow", small_models_tuned: false, models: MODEL_NAMES, ...over });
  /** What the dialog "Start run" and the line of stage 4 read from the plan: the rows to read, and the calls of one company. */
  const planOf = (l: ThemeCompanies) => ({
    scopes: { to_read: l.rows.filter((r) => r.action === "read").map((r) => r.company_id), all: l.rows.filter((r) => r.action !== "missing").map((r) => r.company_id), failed: [] as string[] },
    calls_per_company: 3 * l.activities + 2 * Number(l.scope.company_reading) + Number(l.scope.link_types), cost_per_company_usd: null, cost_limit_usd: 25, schema_version: 1,
  });
  const run = (state: RunView["state"], rows: Partial<RunView["rows"][number]>[], over = {}) => ({ run_id: "r1", state, error: null, earlier: [], cost_usd: 0, cost_limit_usd: null, stopped_for_cost: false, phase: null, small_models_failed: 0, search: "narrow", schema_version: null, started_at: "2026-12-30T10:00:00Z", started_by: null, has_results: rows.some((r) => !["no_report", "failed", "waiting"].includes(r.status ?? "done")), rows: rows.map((r, i) => ({ company_id: `c${i}`, name: `Company ${i}`, status: "done", rating: "High", confidence: 0.9, error: null, ...r })), ...over });

  const CHOSEN = { ...SCOPE, search_chosen: true };
  const dialog = async () => within(await screen.findByRole("dialog", { name: "Start run" }));
  const cover = (company_id: string, over = {}) => ({ company_id, reports: 1, newest_report: { day: "2026-03-01", kind: "10-K" }, oldest_report: null, values: 0, newest_value: null, oldest_value: null, fetchable: false, ...over });
  beforeEach(() => {
    answers[`GET ${T}/run-plan`] = planOf(list());
    answers[`GET ${T}/runs`] = [];
    answers[`GET ${T}/companies/coverage`] = [cover("a", { reports: 2, oldest_report: { day: "2025-03-01", kind: "10-K" }, values: 12, newest_value: "2026-03-01", oldest_value: "2025-03-01" }), cover("b"), cover("c", { reports: 0, newest_report: null, fetchable: true })];
  });

  it("shows the fiscal year of a report that has no day, and 'No date' only when the title says nothing", async () => {
    answers[`GET ${T}`] = approved(); answers[`GET ${T}/run`] = null;
    answers[`GET ${T}/companies`] = list();
    answers[`GET ${T}/companies/coverage`] = [
      cover("a", { reports: 2, newest_report: { day: null, year: 2025, kind: "10-K" }, oldest_report: { day: "2023-12-31", kind: "10-K" } }),
      cover("b", { newest_report: { day: null, kind: "10-K" } })];
    open("#/rdLab/companies/t1/1");
    const rows = within(await screen.findByRole("table", { name: "Companies" })).getAllByRole("row").slice(1);
    expect([rows[0].children[1].textContent, rows[0].children[2].textContent, rows[1].children[1].textContent]).toEqual(["FY 2025 10-K", "31 Dec 2023 10-K", "No date 10-K"]);
  });
  it("chooses a portfolio and narrows it down on the page Companies", async () => {
    answers[`GET ${T}`] = approved(); answers[`GET ${T}/run`] = null;
    answers[`GET ${T}/companies`] = list({ scope: { ...SCOPE, source_id: null }, rows: [], total: 0 });
    answers[`PUT ${T}/companies`] = () => (answers[`GET ${T}/companies`] = list());
    open("#/rdLab/companies/t1/1");
    await screen.findByRole("option", { name: "World (2 companies)" });
    expect(screen.queryByRole("table", { name: "Companies" })).toBeNull();
    expect(screen.getByRole("button", { name: "Next: Search" }).hasAttribute("disabled")).toBe(true);
    fireEvent.change(await screen.findByLabelText("Index or portfolio"), { target: { value: "p1" } });
    expect(await sent(`PUT ${T}/companies`)).toEqual(SCOPE);
    expect(await screen.findByRole("table", { name: "Companies" })).toBeTruthy();
    expect((await screen.findByRole("link", { name: "Next: Search" })).getAttribute("href")).toBe("#/rdLab/search/t1/1/search");
    fireEvent.click(screen.getByRole("button", { name: "Industrials" })); // turns the sector off
    await waitFor(() => expect(calls.filter((c) => c.what === `PUT ${T}/companies`).at(-1)?.body).toEqual({ ...SCOPE, sectors: ["Utilities"] }));
  });
  it("keeps or leaves out the companies without a report, and says how many it leaves out", async () => {
    answers[`GET ${T}`] = approved(); answers[`GET ${T}/run`] = null; answers[`GET ${T}/companies`] = list({ left_out: [{ company_id: "c", name: "Company c", by: "no_report" }] as never });
    answers[`PUT ${T}/companies`] = list();
    open("#/rdLab/companies/t1/1");
    const row = within(await screen.findByRole("table", { name: "Settings" })).getByRole("button", { name: "Leave them out" });
    fireEvent.click(row);
    expect(await sent(`PUT ${T}/companies`)).toEqual({ ...SCOPE, without_report: "leave_out" });
  });
  it("shows for every company what ARP already has, and filters that list", async () => {
    answers[`GET ${T}`] = approved(); answers[`GET ${T}/run`] = null; answers[`GET ${T}/companies`] = list();
    open("#/rdLab/companies/t1/1");
    const table = await screen.findByRole("table", { name: "Companies" });
    const rows = () => within(screen.getByRole("table", { name: "Companies" })).getAllByRole("row").slice(1).map((r) => r.querySelector("td")!.textContent);
    expect(rows()).toEqual(["Company a", "Company b", "Company c"]);
    expect(within(table).getByText("12 values")).toBeTruthy();
    const filter = within(screen.getByRole("group", { name: "What ARP already has" }));
    expect(filter.getAllByRole("button").map((b) => b.textContent)).toEqual(["All 3", "Report and ledger 1", "Report only 1", "Ledger only 0", "Neither 1"]);
    fireEvent.click(filter.getByRole("button", { name: "Neither 1" }));
    expect(rows()).toEqual(["Company c"]);
    fireEvent.click(filter.getByRole("button", { name: "Ledger only 0" }));
    expect(within(screen.getByRole("table", { name: "Companies" })).queryAllByRole("row")).toHaveLength(1);
  });
  it("says what a run will do, and starts it for the companies to read", async () => {
    answers[`GET ${T}`] = approved(); answers[`GET ${T}/run`] = null;
    answers[`GET ${T}/companies`] = list({ scope: { ...CHOSEN, source_id: null }, rows: [], total: 0 });
    open("#/rdLab/search/t1/1/search");
    expect(isOff(await button("Start run"))).toBe(true);
    const toCompanies = await screen.findByRole("link", { name: "Go to Companies" });
    expect(toCompanies.getAttribute("href")).toBe("#/rdLab/companies/t1/1");
    expect(toCompanies.classList.contains("secondary")).toBe(true); // ten-small-ux-findings AC-32: only Start run is blue
    cleanup();
    answers[`GET ${T}/companies`] = list({ scope: CHOSEN });
    answers[`POST ${T}/run`] = () => (answers[`GET ${T}/run`] = run("running", [{ status: "waiting" }]));
    open("#/rdLab/search/t1/1/search");
    expect(await screen.findAllByText("3 companies")).toHaveLength(3);
    expect(await screen.findAllByText("2 have a report")).toHaveLength(3);
    await press("Start run");
    const start = await dialog();
    expect(await start.findByRole("radio", { name: "New and changed 1" })).toBeTruthy();
    expect(start.getByRole("radio", { name: "All companies 2" })).toBeTruthy();
    await waitFor(() => expect(calls.filter((c) => c.what === `POST ${T}/run`)).toHaveLength(0)); // nothing is sent before Start
    fireEvent.click(start.getByRole("button", { name: "Start" }));
    expect(await sent(`POST ${T}/run`)).toEqual({ company_ids: ["a"], cost_limit_usd: 25 }); // the settings are on the server
    await waitFor(() => expect(window.location.hash).toBe("#/rdLab/search/t1/1/run"));
    expect(await button("Stop run")).toBeTruthy();
  });
  it("saves the company reading as a setting of the table, and a run no longer sends it", async () => {  // replaces AC-40 and AC-41 of theme-company-reading
    answers[`GET ${T}`] = approved(); answers[`GET ${T}/run`] = null; answers[`GET ${T}/companies`] = list({ scope: CHOSEN });
    answers[`PUT ${T}/companies`] = () => (answers[`GET ${T}/companies`] = list({ scope: { ...CHOSEN, company_reading: false } }));
    answers[`POST ${T}/run`] = () => (answers[`GET ${T}/run`] = run("running", [{ status: "waiting" }]));
    open("#/rdLab/search/t1/1/search");
    const row = await screen.findByRole("switch", { name: "Read revenue share, risks and opportunities" });
    expect(row.getAttribute("aria-checked")).toBe("true");
    fireEvent.click(row);
    expect(await sent(`PUT ${T}/companies`)).toEqual({ ...CHOSEN, company_reading: false });
    await press("Start run");
    fireEvent.click((await dialog()).getByRole("button", { name: "Start" }));
    expect(await sent(`POST ${T}/run`)).toEqual({ company_ids: ["a"], cost_limit_usd: 25 });
  });
  it("shows the filters as buttons, all on, and keeps the last one that is on", async () => {  // AC-35
    answers[`GET ${T}`] = approved(); answers[`GET ${T}/run`] = null;
    answers[`GET ${T}/companies`] = list({ scope: { ...SCOPE, regions: ["Europe"], sectors: ["Utilities"] } });
    open("#/rdLab/companies/t1/1");
    const europe = await screen.findByRole("button", { name: "Europe" });
    expect(europe.getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(europe);
    expect(calls.some((c) => c.what === `PUT ${T}/companies`)).toBe(false);
    expect(screen.getByRole("button", { name: "Industrials" }).getAttribute("aria-pressed")).toBe("false");
  });
  it("tells that the buttons wait for an index", async () => {
    answers[`GET ${T}`] = approved(); answers[`GET ${T}/run`] = null;
    answers[`GET ${T}/companies`] = list({ scope: { ...SCOPE, source_id: null }, regions: [], sectors: [], rows: [], total: 0 });
    open("#/rdLab/companies/t1/1");
    expect(await screen.findByText("Choose an index or portfolio to see its companies.")).toBeTruthy();
    expect(screen.queryByRole("table", { name: "Companies" })).toBeNull();
    cleanup();
    open("#/rdLab/search/t1/1/search");
    expect(isOff(await button("Start run"))).toBe(true);
  });
  it("uploads the report of a company that has none", async () => {
    answers[`GET ${T}`] = approved(); answers[`GET ${T}/run`] = null; answers[`GET ${T}/companies`] = list();
    open("#/rdLab/companies/t1/1");
    await press("Upload report for Company c");
    fireEvent.change(await screen.findByLabelText("Choose a PDF or drop it here"), { target: { files: [new File(["%PDF"], "r.pdf", { type: "application/pdf" })] } });
    await waitFor(() => expect(calls.some((c) => c.what.startsWith("POST /api/") && c.what.includes("upload"))).toBe(true));
  });
  it("takes a report that is dropped on the upload card", async () => {
    answers[`GET ${T}`] = approved(); answers[`GET ${T}/run`] = null; answers[`GET ${T}/companies`] = list();
    open("#/rdLab/companies/t1/1");
    await press("Upload report for Company c");
    const card = (await screen.findByLabelText("Choose a PDF or drop it here")).closest<HTMLElement>(".tb-drop")!;
    expect(card.dataset.box).toBe("card");
    expect(fireEvent.dragOver(card)).toBe(false); // else the browser would open the file
    fireEvent.drop(card, { dataTransfer: { files: [new File(["%PDF"], "r.pdf", { type: "application/pdf" })] } });
    await waitFor(() => expect(calls.some((c) => c.what.startsWith("POST /api/") && c.what.includes("upload"))).toBe(true));
  });
  it("takes a newer report for a company whose filing is too old, and names the filing that is there", async () => {
    answers[`GET ${T}`] = approved(); answers[`GET ${T}/run`] = null; answers[`GET ${T}/companies`] = list();
    open("#/rdLab/companies/t1/1");
    await press("Upload report for Company a");
    expect(await screen.findByText(/^There is already: .+\. If it is too old/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Upload report for Company b" })).toBeNull();
  });
  it("says what the run does with a company that has no stored report, and offers the way that helps", async () => {
    const none = { reports: 0, newest_report: null };
    answers[`GET ${T}`] = approved(); answers[`GET ${T}/run`] = null;
    answers[`GET ${T}/companies`] = list({ rows: [row("a", "read", { filing: "Annual report from the SEC" }), row("b", "read", { filing: null })], left_out: [{ company_id: "c", name: "Company c", by: "no_report" }, { company_id: "d", name: "Company d", by: "sector" }] });
    answers[`GET ${T}/companies/coverage`] = [cover("a", { ...none, fetchable: true }), cover("b", none), cover("c", none), cover("d")];
    open("#/rdLab/companies/t1/1");
    const rows = within(await screen.findByRole("table", { name: "Companies" })).getAllByRole("row").slice(1);
    expect(rows.map((r) => [r.children[6].textContent, r.children[7].textContent])).toEqual([
      ["ARP looks for its report", "Upload report"], ["ARP knows something", "Upload report"], ["Left out: no report", "Upload report"], ["Left out: sector", "Check anyway"]]);
  });
  it("tells a viewer what a run will do with each company, without an upload", async () => {
    setMe({ user_id: "vi", display_name: "Vi", role: "viewer" } as never);
    answers[`GET ${T}`] = approved(); answers[`GET ${T}/run`] = null;
    answers[`GET ${T}/companies`] = list({ rows: [row("a", "read", { new_filing: true }), row("c", "missing")] });
    open("#/rdLab/companies/t1/1");
    expect(await screen.findByText("New report, will be read")).toBeTruthy();
    expect(screen.getByText("ARP looks for its report")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Upload report/ })).toBeNull();
  });
  it("lets a person decide the unclear companies before the results", async () => {
    answers[`GET ${T}`] = finished({ ratings: { unclear: 1 } });
    answers[`GET ${T}/run`] = run("finished", [{}, { status: "unclear", rating: "Low", confidence: 0.5 }, { status: "no_report", rating: null }, { status: "left_out" }]);
    answers[`GET ${T}/ratings`] = [{ ...RATING, company_id: "c1" }];
    answers[`POST ${T}/companies/c1/assignment`] = finished(); answers[`POST ${T}/companies/c3/assignment`] = finished();
    open("#/rdLab/search/t1/1/run");
    expect(isOff(await button("Next: Result"))).toBe(true);
    expect(screen.getByRole("button", { name: "Decide" }).classList.contains("secondary")).toBe(true); // ten-small-ux-findings AC-32: Next: Result is the blue one
    expect(screen.getByText(/3 of 4 companies are done\..*1 company was not read because no report was found/)).toBeTruthy();
    await press("Decide Company 1");
    expect(await screen.findByText(/We make stacks/)).toBeTruthy();
    await press("It belongs");
    expect(await sent(`POST ${T}/companies/c1/assignment`)).toEqual({ decision: "belongs" });
    await waitFor(() => expect(screen.queryByRole("button", { name: "It belongs" })).toBeNull()); // no other company is open
    await press("Undo the decision on Company 3");
    expect(await sent(`POST ${T}/companies/c3/assignment`)).toEqual({ decision: "open" });
  });
  it("goes on to the next unclear company, and lists what needs a person first", async () => {
    answers[`GET ${T}`] = finished({ ratings: { unclear: 2 } });
    answers[`GET ${T}/run`] = run("finished", [{}, { status: "no_report", rating: null }, { status: "unclear" }, { status: "unclear" }]);
    answers[`GET ${T}/ratings`] = [];
    answers[`POST ${T}/companies/c2/assignment`] = () => { answers[`GET ${T}/run`] = run("finished", [{}, { status: "no_report", rating: null }, { status: "left_out" }, { status: "unclear" }]); return finished(); };
    open("#/rdLab/search/t1/1/run");
    const names = async () => within(await screen.findByRole("table", { name: "Result by company" })).getAllByRole("row").slice(1).map((r) => r.querySelector("td")!.textContent);
    expect(await names()).toEqual(["Company 2", "Company 3", "Company 1", "Company 0"]);
    await press("Decide Company 2"); await press("Leave out");
    expect(await screen.findByRole("heading", { name: "Company 3" })).toBeTruthy();
    expect(await names()).toEqual(["Company 2", "Company 3", "Company 1", "Company 0"]);
  });
  it("shows the companies of earlier runs that are still to decide", async () => {
    answers[`GET ${T}`] = finished({ ratings: { unclear: 1 } });
    answers[`GET ${T}/run`] = run("finished", [{}], { earlier: [{ company_id: "e", name: "Earlier SA", status: "unclear", rating: "Low", confidence: 0.4, error: null }] });
    answers[`GET ${T}/ratings`] = [];
    answers[`POST ${T}/companies/e/assignment`] = finished();
    open("#/rdLab/search/t1/1/run");
    expect(within(await screen.findByRole("table", { name: "Result by company" })).queryByText("Earlier SA")).toBeNull();
    expect(isOff(await button("Next: Result"))).toBe(true);
    await press("Decide Earlier SA"); await press("It belongs");
    expect(await sent(`POST ${T}/companies/e/assignment`)).toEqual({ decision: "belongs" });
  });
  it("knows on Result that the run ended while the page was open", async () => {
    answers[`GET ${T}`] = finished({ run_status: "running" });
    answers[`GET ${T}/run`] = run("running", [{ status: "waiting" }]);
    open("#/rdLab/search/t1/1/run");
    await button("Stop run");
    answers[`GET ${T}`] = finished({ ratings: { rated: 1 } });
    answers[`GET ${T}/run`] = run("finished", [{}]);
    answers[`GET ${T}/ratings`] = [RATING];
    fireEvent.click(await screen.findByRole("link", { name: "Next: Result" }, { timeout: 5000 }));
    expect(await screen.findByText("Alpha")).toBeTruthy();
    expect(screen.queryByText(/The run is not finished/)).toBeNull();
  }, 10_000);
  it("leads back to the search when a run read none of them", async () => {
    answers[`GET ${T}`] = finished({ ratings: { rated: 0 } });
    answers[`GET ${T}/run`] = run("finished", [{ status: "no_report", rating: null }]);
    answers[`GET ${T}/companies`] = list();
    open("#/rdLab/search/t1/1/run");
    expect(await screen.findByText("The run ended, but no company was read. There are no results yet.")).toBeTruthy();
    expect(isOff(await button("Next: Result"))).toBe(true);
    expect((await screen.findByRole("link", { name: "Change the search" })).getAttribute("href")).toBe("#/rdLab/search/t1/1/search");
  });
  it("stops, continues and repeats a run", async () => {
    answers[`GET ${T}`] = finished({ run_status: "running" });
    answers[`GET ${T}/run`] = run("running", [{}, { status: "waiting" }]);
    answers["POST /api/runs/r1/cancel"] = () => { answers[`GET ${T}/run`] = run("stopped", [{}, { status: "stopped" }]); return {}; };
    answers["POST /api/runs/r1/resume"] = () => { answers[`GET ${T}/run`] = run("finished", [{}, { status: "failed", error: "The PDF is damaged" }], { company_reading: false }); return {}; };
    answers[`POST ${T}/run`] = run("running", []);
    open("#/rdLab/search/t1/1/run");
    await press("Stop run");
    expect(await screen.findByRole("link", { name: "See results so far" })).toBeTruthy();
    await press("Continue run");
    expect(await screen.findByText("The PDF is damaged")).toBeTruthy();
    await press("Read failed companies again");
    expect(await sent(`POST ${T}/run`)).toEqual({ company_ids: ["c1"], retry: true, company_reading: false }); // AC-54: the run's own setting
  });

  describe("the settings table", () => {
    const CODES = [{ code: "27", count: 2, title: "Manufacture of electrical equipment" }, { code: "28", count: 2, title: "Manufacture of machinery and equipment n.e.c." }, { code: "35", count: 1, title: "Electricity supply" }];
    const six = (over: Partial<ThemeCompanies> = {}) => list({ scope: CHOSEN, industry_codes: CODES, no_code: 1, activities: 1, total: 6, rows: "abcdef".split("").map((id) => row(id, "read")), ...over });
    const plan = () => { answers[`GET ${T}/run-plan`] = () => planOf(answers[`GET ${T}/companies`] as ThemeCompanies); };
    const chosen = (name: string) => (screen.getByRole("combobox", { name }) as HTMLSelectElement).selectedOptions[0].textContent;

    it("turns a code off, counts what it leaves out and offers Check anyway for each of them (AC-27, AC-28, AC-29)", async () => {
      answers[`GET ${T}`] = approved(); answers[`GET ${T}/run`] = null; answers[`GET ${T}/companies`] = six({ scope: { ...CHOSEN, search_words: false } });
      answers[`GET ${T}/companies/coverage`] = "abcdef".split("").map((id) => cover(id));
      const left = [{ company_id: "e", name: "Epsilon", by: "industry_code" }, { company_id: "f", name: "Zeta", by: "industry_code" }];
      answers[`PUT ${T}/companies`] = (body: ThemeCompanies["scope"]) => (answers[`GET ${T}/companies`] = six({
        scope: { ...CHOSEN, ...body, industry_codes: body.industry_codes.length === 3 ? ["27", "28", "35"] : ["27", "35"] }, left_out: body.industry_codes.length === 3 ? [] : body.check_anyway.length ? left.slice(1) : left,
        rows: "abcdef".split("").slice(0, body.industry_codes.length === 3 ? 6 : 4 + body.check_anyway.length).map((id) => row(id, "read")),
      }));
      open("#/rdLab/search/t1/1/search");
      fireEvent.click(within(await screen.findByRole("group", { name: "Industry" })).getByRole("button", { name: "Require" }));
      expect(await sent(`PUT ${T}/companies`)).toEqual({ ...CHOSEN, search_words: false, industry_codes: ["27", "28", "35"] }); // all codes on, saved in full
      expect((await button("27 Electrical equipment 2")).getAttribute("aria-pressed")).toBe("true");
      fireEvent.click(await button("28 Machinery and equipment n.e.c. 2"));
      await waitFor(() => expect(calls.filter((c) => c.what === `PUT ${T}/companies`).at(-1)?.body).toEqual({ ...CHOSEN, search_words: false, industry_codes: ["27", "35"] }));
      expect(await screen.findByText("2 left out")).toBeTruthy();
      cleanup();
      open("#/rdLab/companies/t1/1"); // the companies it left out are checked on the page Companies
      fireEvent.click(await button("Check Epsilon anyway"));
      await waitFor(() => expect(within(screen.getByRole("table", { name: "Companies" })).getAllByText("Left out: industry code").length).toBe(1));
      expect(await button("Undo checking Company e anyway")).toBeTruthy();
    });
    it("names the ratings that no search word led to, and says nothing before a run (AC-30)", async () => {
      answers[`GET ${T}`] = approved(); answers[`GET ${T}/run`] = null; answers[`GET ${T}/companies`] = six();
      answers[`GET ${T}/ratings`] = [];
      open("#/rdLab/search/t1/1/search");
      expect(await screen.findByText("Known after a run")).toBeTruthy();
      cleanup();
      answers[`GET ${T}/ratings`] = [{ ...RATING, not_read: "no_search_word" }, { ...RATING, company_id: "b", not_read: "no_search_word" }, { ...RATING, company_id: "c" }];
      open("#/rdLab/search/t1/1/search");
      expect(await screen.findByText("2 in the last run")).toBeTruthy();
    });
    it("counts the model calls of the companies to read (AC-31, AC-32)", async () => {
      answers[`GET ${T}`] = approved(); answers[`GET ${T}/run`] = null; answers[`GET ${T}/companies`] = six(); plan();
      answers[`PUT ${T}/companies`] = () => (answers[`GET ${T}/companies`] = six({ scope: { ...CHOSEN, company_reading: false } }));
      open("#/rdLab/search/t1/1/search");
      expect(await screen.findByText("Up to 36 model calls.")).toBeTruthy();
      fireEvent.click(screen.getByRole("switch", { name: "Read revenue share, risks and opportunities" }));
      expect(await screen.findByText("Up to 24 model calls.")).toBeTruthy();
    });
    describe("the type of link (AC-37 to AC-43, AC-52), now in the window Start run", () => {
      const group = () => within(screen.getByRole("group", { name: "Type of link" }));
      const on = (name: string) => group().getByRole("button", { name }).getAttribute("aria-pressed");
      const puts = () => calls.filter((c) => c.what === `PUT ${T}/companies`).map((c) => (c.body as { links: unknown }).links);
      const opened = async () => {
        open("#/rdLab/search/t1/1/search");
        const start = await button("Start run");
        await waitFor(() => expect(isOff(start)).toBe(false)); // the plan is read
        fireEvent.click(start);
        await screen.findByRole("group", { name: "Type of link" });
      };
      beforeEach(() => {
        answers[`GET ${T}`] = approved(); answers[`GET ${T}/run`] = null; answers[`GET ${T}/companies`] = six(); plan();
        answers[`GET ${T}/ratings`] = FOUR;
        answers[`PUT ${T}/companies`] = (body: ThemeCompanies["scope"]) => (answers[`GET ${T}/companies`] = six({ scope: body }));
      });
      it("starts on \"As the theme says\" and switches to one type by a click", async () => {
        await opened();
        expect(["As the theme says", "Makes it", "Supplies parts", "Runs it", "Holds a stake or is a partner", "Develops it"].map(on)).toEqual(["true", "false", "false", "false", "false", "false"]);
        expect(screen.getByText("Who counts as part of the theme?")).toBeTruthy();
        expect(screen.queryByText(/^Leaves out:/)).toBeNull();
        fireEvent.click(group().getByRole("button", { name: "Makes it" }));
        expect(await sent(`PUT ${T}/companies`)).toEqual({ ...CHOSEN, links: ["makes"] });
        await waitFor(() => expect([on("As the theme says"), on("Makes it")]).toEqual(["false", "true"]));
        expect(await screen.findByText("Leaves out: 2 in the last run")).toBeTruthy();
      });
      it("counts a corrected company no more, keeps the last type on, and goes back to the theme", async () => {
        answers[`GET ${T}/ratings`] = [FOUR[0], FOUR[1], { ...FOUR[2], correction: { before: "Medium", by: "ana", reason: "Pilot", non_public: false } }, FOUR[3]];
        await opened();
        fireEvent.click(group().getByRole("button", { name: "Makes it" }));
        expect(await screen.findByText("Leaves out: 1 in the last run")).toBeTruthy();
        fireEvent.click(group().getByRole("button", { name: "Makes it" }));
        fireEvent.click(group().getByRole("button", { name: "Runs it" }));
        await waitFor(() => expect(puts()).toEqual([["makes"], ["makes", "uses"]]));
        fireEvent.click(group().getByRole("button", { name: "Makes it" }));
        await waitFor(() => expect(puts()).toEqual([["makes"], ["makes", "uses"], ["uses"]]));
        fireEvent.click(group().getByRole("button", { name: "Runs it" }));
        fireEvent.click(group().getByRole("button", { name: "As the theme says" }));
        await waitFor(() => expect(puts()).toEqual([["makes"], ["makes", "uses"], ["uses"], null]));
        await waitFor(() => expect([on("As the theme says"), on("Runs it"), screen.queryByText(/^Leaves out:/)]).toEqual(["true", "false", null]));
        fireEvent.click(group().getByRole("button", { name: "As the theme says" }));
        expect(puts().length).toBe(4);
      });
      it("says \"Known after a run\" while no rating has links", async () => {
        answers[`GET ${T}/ratings`] = [];
        answers[`GET ${T}/companies`] = six({ scope: { ...CHOSEN, links: ["makes"] } });
        await opened();
        expect(await screen.findByText("Leaves out: Known after a run")).toBeTruthy();
      });
      it("warns that a new run does not read the type of link when the switch is off and types are chosen", async () => {
        answers[`GET ${T}/companies`] = six({ scope: { ...CHOSEN, links: ["makes"] } });
        await opened();
        const note = "The next run does not read the type of link, so new companies count as the theme says.";
        expect(screen.queryByText(note)).toBeNull();
        fireEvent.click(screen.getByRole("switch", { name: "Read the type of link" }));
        expect(await sent(`PUT ${T}/companies`)).toEqual({ ...CHOSEN, links: ["makes"], link_types: false });
        expect(await screen.findByText(note)).toBeTruthy();
        expect(screen.queryByRole("group", { name: "Type of link" })).toBeNull(); // the types are hidden while the switch is off
      });
    });
    it("says when the settings differ from the profile or the study (AC-33, AC-55)", async () => {
      answers[`GET ${T}`] = approved(); answers[`GET ${T}/run`] = null; answers[`GET ${T}/companies`] = six({ scope: { ...CHOSEN, study: "Q1" } });
      answers["GET /api/theme-builder/studies"] = [{ name: "Q1", taxonomy_id: "t1", theme_name: "T", version: 1, source_id: "p1", settings: SETTINGS, check_anyway: [], profile: null, saved_at: "", saved_by: "ana" }];
      answers[`PUT ${T}/companies`] = () => (answers[`GET ${T}/companies`] = six({ scope: { ...CHOSEN, study: "Q1", passages: 24 } }));
      open("#/rdLab/search/t1/1/search");
      await waitFor(() => expect(chosen("Study")).toBe("Q1"));
      expect(chosen("Profile")).toBe("Standard");
      expect(await screen.findByText('Uses the profile "Standard" as saved.')).toBeTruthy();
      fireEvent.click(within(screen.getByRole("group", { name: "Read per report" })).getByRole("button", { name: "24 passages" }));
      await waitFor(() => expect(chosen("Profile")).toBe("Standard (changed)"));
      expect(chosen("Study")).toBe("Q1 (changed)");
      expect(screen.getByText('Changed since the profile "Standard".')).toBeTruthy();
    });
    it("applies the filters when nobody is left to read, and says so (AC-34)", async () => {
      answers[`GET ${T}`] = approved(); answers[`GET ${T}/run`] = null;
      answers[`GET ${T}/companies`] = six({ rows: [row("a", "has_result"), row("b", "has_result")], filters_changed: true }); plan();
      answers[`POST ${T}/companies/apply`] = () => (answers[`GET ${T}/companies`] = six({ rows: [row("a", "has_result"), row("b", "has_result")] }));
      open("#/rdLab/search/t1/1/search");
      await waitFor(() => expect(isOff(screen.getByRole("button", { name: "Apply filters" }))).toBe(false)); // the plan is read
      await press("Apply filters");
      expect(await screen.findByText("Filters applied. Result now shows the companies that pass.")).toBeTruthy();
      // the choice "All companies" of the window Start run reads them again, so the button stays on
      const start = await button("Start run");
      await waitFor(() => expect(isOff(start)).toBe(false));
      fireEvent.click(start);
      expect(await (await dialog()).findByRole("radio", { name: "New and changed 0" })).toBeTruthy();
    });
    it("takes the note back when a profile is loaded, and keeps a chip in its place when it is off", async () => {
      answers[`GET ${T}`] = approved(); answers[`GET ${T}/run`] = null;
      answers[`GET ${T}/companies`] = six({ rows: [row("a", "has_result"), row("b", "has_result")], filters_changed: true }); plan();
      answers[`POST ${T}/companies/apply`] = () => (answers[`GET ${T}/companies`] = six({ rows: [row("a", "has_result"), row("b", "has_result")] }));
      answers["GET /api/theme-builder/profiles"] = [{ name: "Standard", built_in: true, saved_at: null, saved_by: null, settings: SETTINGS }, { name: "Wide", built_in: false, saved_at: "", saved_by: "ana", settings: SETTINGS }];
      answers[`POST ${T}/use-profile`] = () => (answers[`GET ${T}/companies`] = six({ scope: { ...CHOSEN, profile: "Wide" } }));
      open("#/rdLab/search/t1/1/search");
      await waitFor(() => expect(isOff(screen.getByRole("button", { name: "Apply filters" }))).toBe(false));
      await press("Apply filters");
      expect(await screen.findByText("Filters applied. Result now shows the companies that pass.")).toBeTruthy();
      fireEvent.change(screen.getByRole("combobox", { name: "Profile" }), { target: { value: "Wide" } });
      await waitFor(() => expect(screen.queryByText("Filters applied. Result now shows the companies that pass.")).toBeNull());
    });
    it("keeps the controls enabled while a change is saved, so the keyboard focus stays (AC-39)", async () => {
      answers[`GET ${T}`] = approved(); answers[`GET ${T}/run`] = null; answers[`GET ${T}/companies`] = six();
      answers[`PUT ${T}/companies`] = () => new Promise(() => {});
      open("#/rdLab/companies/t1/1");
      const europe = await within(await screen.findByRole("group", { name: "Sector" })).findByRole("button", { name: /Utilities/ });
      europe.focus();
      fireEvent.click(europe);
      await sent(`PUT ${T}/companies`);
      expect(europe.hasAttribute("disabled")).toBe(false);
      expect(document.activeElement).toBe(europe);
    });
    it("keeps a choice made while another is saved, and sends it after it", async () => {
      answers[`GET ${T}`] = approved(); answers[`GET ${T}/run`] = null; answers[`GET ${T}/companies`] = six();
      let release: () => void = () => undefined;
      answers[`PUT ${T}/companies`] = (body: { passages: number }) => body.passages === 6 ? new Promise((done) => { release = () => done(answers[`GET ${T}/companies`] = six({ scope: { ...CHOSEN, ...body } })); }) : (answers[`GET ${T}/companies`] = six({ scope: { ...CHOSEN, ...body } }));
      open("#/rdLab/search/t1/1/search");
      const passages = await screen.findByRole("group", { name: "Read per report" });
      fireEvent.click(within(passages).getByRole("button", { name: "6 passages" }));
      await sent(`PUT ${T}/companies`);
      fireEvent.click(within(screen.getByRole("group", { name: "Search words" })).getByRole("button", { name: "Off" }));
      release();
      await waitFor(() => expect(calls.filter((c) => c.what === `PUT ${T}/companies`).map((c) => c.body)).toEqual([{ ...CHOSEN, passages: 6 }, { ...CHOSEN, passages: 6, search_words: false, can_find: [] }]));
    });
    it("keeps a choice made after the save was answered and before the page read again", async () => {
      answers[`GET ${T}/run`] = null; answers[`GET ${T}/companies`] = six();
      let hold = false;
      let reread: (() => void) | null = null;
      answers[`PUT ${T}/companies`] = (body: { passages: number }) => { hold = true; return six({ scope: { ...CHOSEN, ...body } }); };
      answers[`GET ${T}`] = () => hold ? new Promise((done) => { reread = () => done(approved()); }) : approved(); // a save reads the theme again, not the list it was answered with
      open("#/rdLab/search/t1/1/search");
      fireEvent.click(within(await screen.findByRole("group", { name: "Read per report" })).getByRole("button", { name: "6 passages" }));
      await sent(`PUT ${T}/companies`);
      await waitFor(() => expect(reread).not.toBeNull()); // the page reads again: the save is answered
      fireEvent.click(within(screen.getByRole("group", { name: "Search words" })).getByRole("button", { name: "Off" }));
      hold = false; reread!();
      await waitFor(() => expect(calls.filter((c) => c.what === `PUT ${T}/companies`).map((c) => c.body)).toEqual([{ ...CHOSEN, passages: 6 }, { ...CHOSEN, passages: 6, search_words: false, can_find: [] }]));
    });
    it("asks for the name beside the buttons, which stay, and saves with Save", async () => {
      answers[`GET ${T}`] = approved(); answers[`GET ${T}/run`] = null; answers[`GET ${T}/companies`] = six();
      answers[`POST ${T}/save-profile`] = {};
      open("#/rdLab/search/t1/1/search");
      await press("Save profile");
      fireEvent.change(screen.getByLabelText("Name of the profile"), { target: { value: "Narrow" } });
      expect(await button("Save study")).toBeTruthy();
      await press("Save");
      expect(await sent(`POST ${T}/save-profile`)).toEqual({ name: "Narrow", replace: false });
    });
    it("saves a study under a name and asks before it replaces one", async () => {
      answers[`GET ${T}`] = approved(); answers[`GET ${T}/run`] = null; answers[`GET ${T}/companies`] = six();
      answers["GET /api/theme-builder/studies"] = [{ name: "Q1", taxonomy_id: "t1", theme_name: "T", version: 1, source_id: "p1", settings: SETTINGS, check_anyway: [], profile: null, saved_at: "", saved_by: "ana" }];
      answers[`POST ${T}/save-study`] = {};
      open("#/rdLab/search/t1/1/search");
      await press("Save study");
      fireEvent.change(screen.getByLabelText("Name of the study"), { target: { value: "Q1" } });
      await press("Replace");
      expect(await sent(`POST ${T}/save-study`)).toEqual({ name: "Q1", replace: true });
    });
  });
});

const RATING: CompanyRating = {
  company_id: "a", name: "Alpha", activity: "Makes electrolysers", activity_id: "x", rating: "High", confidence: 0.91, rationale: "Its main business.", rated_at: "2026-12-01T00:00:00Z", run_id: "r1", decision: null, correction: null,
  source: { title: "Alpha report", page: 7, quote: "We make stacks", url: null },
};

type Entry = components["schemas"]["StageCompany"];
const stopped = (company_id: string, stopped_at: NonNullable<Entry["stopped_at"]>, reason: NonNullable<Entry["reason"]>, detail: string | null = null): Entry => ({ company_id, name: company_id, stopped_at, reason, outcome: null, detail });
const goes = (company_id: string, outcome: NonNullable<Entry["outcome"]>): Entry => ({ company_id, name: company_id, stopped_at: null, reason: null, outcome, detail: null });

/** The four of the link types spec: A makes it, B supplies parts, C runs it, D was read without a proven link. */
const proven = (type: "makes" | "supplies" | "uses" | "holds" | "develops") => ({ type, activity: "Makes electrolysers", source: { title: `Report of ${type}`, page: 3, quote: `We ${type} it.`, url: null } });
const FOUR: CompanyRating[] = [
  { ...RATING, company_id: "a", name: "Alpha", links: [proven("makes")] },
  { ...RATING, company_id: "b", name: "Beta", rating: "None", verdict: "exclude", links: [proven("supplies")] },
  { ...RATING, company_id: "c", name: "Gamma", rating: "Low", links: [proven("uses")] },
  { ...RATING, company_id: "d", name: "Delta", rating: "None", verdict: "exclude", links: [] },
];

describe("step 5, Results", () => {
  const rows = [RATING, { ...RATING, company_id: "b", name: "Beta", rating: "Low" as const, source: null }, { ...RATING, company_id: "c", name: "Gamma", decision: "left_out" as const }];
  beforeEach(() => { answers[`GET ${T}`] = finished({ ratings: { rated: 2 } }); answers[`GET ${T}/ratings`] = rows;
    answers[`GET ${T}/run`] = { run_id: "r1", state: "finished", error: null, earlier: [], has_results: true, rows: [{ company_id: "d", name: "Delta", status: "no_report" }] };
    answers[`GET ${T}/stages`] = { list_stored: true, scope: null, companies: [{ ...goes("a", "High"), name: "Alpha" }, { ...stopped("d", "report", "no_report", "ARP has no report of this company."), name: "Delta" }] };
  });

  describe("the type of link (AC-44, AC-46 to AC-48)", () => {
    beforeEach(() => { answers[`GET ${T}/ratings`] = FOUR; });
    const column = (name: string) => {
      const heads = screen.getAllByRole("columnheader").map((h) => h.textContent);
      const at = heads.indexOf("Link");
      return at < 0 ? null : screen.getByText(name).closest("tr")!.querySelectorAll("td")[at]?.textContent ?? null;
    };
    it("adds the column Link after Verdict, with the names or a dash", async () => {
      open("#/rdLab/results/t1/1");
      await screen.findByRole("columnheader", { name: "Link" });
      expect(screen.getAllByRole("columnheader").slice(0, 3).map((h) => h.textContent)).toEqual(["Company", "Verdict", "Link"]);
      expect(["Alpha", "Beta", "Gamma", "Delta"].map(column)).toEqual(["Makes it", "Supplies parts", "Runs it", "–"]);
    });
    it("names each type once, in the order of the run", async () => {
      answers[`GET ${T}/ratings`] = [{ ...FOUR[0], links: [proven("develops"), proven("makes"), proven("develops")] }];
      open("#/rdLab/results/t1/1");
      await screen.findByRole("columnheader", { name: "Link" });
      expect(column("Alpha")).toBe("Develops it, Makes it");
    });
    it("has no column for a run that did not read the type of link", async () => {
      answers[`GET ${T}/ratings`] = rows;
      open("#/rdLab/results/t1/1");
      await screen.findByRole("table", { name: "Ratings" });
      expect(screen.queryByRole("columnheader", { name: "Link" })).toBeNull();
      await press("Source for Alpha");
      await screen.findByText("Alpha report, page 7");
      expect(screen.queryByText("How it is linked")).toBeNull();
    });
    it("shows how a company is linked in its panel, and says so when no link was proven", async () => {
      open("#/rdLab/results/t1/1");
      await press("Source for Beta");
      expect(await screen.findByText("How it is linked")).toBeTruthy();
      expect(screen.getByRole("heading", { name: "Supplies parts" })).toBeTruthy();
      expect(screen.getByText(/We supplies it\./)).toBeTruthy();
      expect(screen.getByText(/Report of supplies, page 3/)).toBeTruthy();
      await press("Source for Delta");
      expect(await screen.findByText("Read, but no link to the theme was proven.")).toBeTruthy();
      expect(screen.queryByRole("heading", { name: "Supplies parts" })).toBeNull();
    });
    it("keeps Source and Correct reachable by name, with a tooltip, for the narrow window", async () => {
      open("#/rdLab/results/t1/1");
      const source = await button("Source for Alpha");
      expect(source.getAttribute("title")).toBe("Source");
      expect(screen.getByRole("button", { name: "Correct Alpha" }).getAttribute("title")).toBe("Correct");
    });
    it("does not say that each company has a rating while there are no ratings", async () => {
      answers[`GET ${T}/ratings`] = [];
      answers[`GET ${T}/stages`] = new Refused(500, "The stages are not available.");
      open("#/rdLab/results/t1/1");
      expect(await screen.findByText("Nobody has a rating yet.")).toBeTruthy();
      expect(screen.queryByText(/Each company has a rating/)).toBeNull();
    });
  });
  it("shows the source, saves a correction with its reason, and undoes it", async () => {
    answers[`POST ${T}/ratings/a/correction`] = ({ rating, reason }: components["schemas"]["CorrectionIn"]) => {
      answers[`GET ${T}/ratings`] = [{ ...RATING, rating, correction: { before: "High", by: "ana", reason, non_public: true } }, ...rows.slice(1)];
      return finished();
    };
    open("#/rdLab/results/t1/1");
    expect(await screen.findByText("2 companies: 1 Pure play, 1 Minor. Left out: Gamma.")).toBeTruthy();
    expect(await screen.findByText("1 not checked")).toBeTruthy();
    await press("Source for Alpha");
    expect(await screen.findByText("Alpha report, page 7")).toBeTruthy();
    await press("Correct rating");
    fireEvent.change(await screen.findByLabelText("New exposure"), { target: { value: "Medium" } });
    expect(isOff(await button("Save correction"))).toBe(true);
    type("Why?", "Only a pilot"); fireEvent.click(screen.getByRole("checkbox")); await press("Save correction");
    expect(await sent(`POST ${T}/ratings/a/correction`)).toEqual({ rating: "Medium", reason: "Only a pilot", non_public: true });
    await screen.findByText(/Alpha is now Significant, before it was Pure play/);
    await press("Undo");
    await waitFor(() => expect(calls.at(-1)?.body).toMatchObject({ rating: "High" }));
  });
  it("offers an Unclear company no preselected level and never \"Unclear\", and saves a level with a reason", async () => {
    answers[`GET ${T}/ratings`] = [{ ...RATING, rating: "Unclear" as const }];
    answers[`POST ${T}/ratings/a/correction`] = finished();
    open("#/rdLab/results/t1/1");
    await press("Source for Alpha");
    await press("Correct rating");
    const box = (await screen.findByLabelText("New exposure")) as HTMLSelectElement;
    expect([box.value, [...box.options].map((o) => o.text)]).toEqual(["", ["Choose a level", "Pure play", "Significant", "Minor", "None"]]);
    type("Why?", "Report states 60 percent");
    expect(isOff(await button("Save correction"))).toBe(true);
    fireEvent.change(box, { target: { value: "High" } });
    await press("Save correction");
    expect(await sent(`POST ${T}/ratings/a/correction`)).toEqual({ rating: "High", reason: "Report states 60 percent", non_public: false });
  });
  it("tells why a company with no company reading needs a level: the reason of the run, not a missing share (AC-49)", async () => {
    answers[`GET ${T}/ratings`] = [{ ...FOUR[1], rating: "Unclear" as const, verdict: "uncertain" as const, decision: "open" as const, rationale: "It counts because of its type of link: Supplies parts." }];
    open("#/rdLab/results/t1/1");
    await press("Source for Beta");
    await press("Correct rating");
    expect(await screen.findByText("It counts because of its type of link: Supplies parts.")).toBeTruthy();
    expect(screen.queryByText("The report states no share for this theme.")).toBeNull();
  });
  it("saves the exposed companies as a universe: three boxes with counts, None and undecided left out, locked with nothing ticked (AC-76, AC-77, AC-80)", async () => {
    answers[`GET ${T}/ratings`] = [...rows.slice(0, 2), { ...RATING, company_id: "m", name: "Mu", rating: "Medium" as const }, { ...RATING, company_id: "n", name: "Nu", rating: "None" as const }, { ...RATING, company_id: "o", name: "Omicron", decision: "open" as const }];
    answers["POST /api/design-studio/universe"] = { path: "runs/_universes/x.json", company_count: 2, skipped: [] };
    open("#/rdLab/search/t1/1/delivery");
    await press("Save or send");
    const to = (await screen.findByLabelText("To")) as HTMLSelectElement;
    expect([to.value, to.options[0].text]).toEqual(["universe", "A saved universe"]);
    expect(screen.getByText("1 company still waits for a decision and is left out.")).toBeTruthy();
    expect(await screen.findByText("These ratings are not approved yet.")).toBeTruthy();
    expect(["High exposure", "Medium exposure", "Low exposure"].map((l) => (screen.getByLabelText(new RegExp(l)) as HTMLInputElement).checked)).toEqual([true, true, true]);
    expect(["High exposure (Pure play)", "Medium exposure (Significant)", "Low exposure (Minor)"].every((l) => screen.getByLabelText(l, { exact: false }))).toBe(true); // the panel names the word the table uses
    expect(screen.getByLabelText(/High exposure/).closest("label")!.textContent).toContain("1"); // Omicron waits for a decision, Nu is rated None
    expect((screen.getByLabelText("Name of the universe") as HTMLInputElement).value).toBe("Electrolyser makers, version 1");
    fireEvent.click(screen.getByLabelText(/Low exposure/));
    type("Name of the universe", "Exposed");
    await press("Save 2 companies");
    expect(await sent("POST /api/design-studio/universe")).toMatchObject({ company_ids: ["a", "m"], name: "Exposed", names: { a: "Alpha", m: "Mu" } }); // the names travel, so a company that no portfolio holds is kept
    expect((await screen.findByRole("link", { name: "Open in Data Library" })).getAttribute("href")).toBe("#/library?kind=lists");
    cleanup();
    answers["POST /api/design-studio/universe"] = new Refused(422, "None of these companies has a universe id.");
    open("#/rdLab/search/t1/1/delivery");
    await press("Save or send");
    await press(/Save 3 companies/);
    expect(await screen.findByText(/The companies were not saved\./)).toBeTruthy();
    expect(await button("Save or send")).toHaveProperty("className", "secondary"); // Save or send is always the quiet button
    for (const l of ["High exposure", "Medium exposure", "Low exposure"]) fireEvent.click(await screen.findByLabelText(new RegExp(l)));
    expect(isOff(await button(/Save 0 companies/))).toBe(true);
  });
  it("shows verdict, exposure and confidence in words, and filters by them", async () => {
    answers[`GET ${T}/ratings`] = [RATING, { ...RATING, company_id: "b", name: "Beta", rating: "Low", confidence: 0.6, decision: "open" }, { ...RATING, company_id: "c", name: "Gamma", rating: "None", verdict: "uncertain", confidence: 0, decision: "open" }, { ...RATING, company_id: "d", name: "Delta", rating: "None", confidence: 0.8 }];
    open("#/rdLab/results/t1/1");
    await button("All 4");
    const table = () => screen.getAllByRole("row").slice(1).map((r) => [...r.querySelectorAll("td")].map((c) => c.textContent).filter((_, i) => i !== 3 && i !== 4)); // without the two columns of the reading
    expect(table().map((cells) => cells.slice(0, 5))).toEqual([["Alpha", "include", "Pure play", "91%", ""], ["Beta", "include", "Minor", "60%", "Awaiting review"], ["Gamma", "uncertain", "None", "0%", "Awaiting review"], ["Delta", "exclude", "None", "80%", ""]]);
    const names = () => table().map(([name]) => name);
    await press("Needs me 2"); expect(names()).toEqual(["Beta", "Gamma"]);
    await press("Exposed 2"); expect(names()).toEqual(["Alpha", "Beta"]);
    await press("Excluded 2"); expect(names()).toEqual(["Gamma", "Delta"]);
  });
  it("offers no correction for a company that was left out, and asks for one where a decided company has no rating", async () => {
    answers[`GET ${T}/ratings`] = [RATING, { ...RATING, company_id: "c", name: "Gamma", rating: "None", verdict: "exclude", decision: "left_out" }, { ...RATING, company_id: "d", name: "Delta", rating: "None", verdict: "include", decision: "belongs" }];
    open("#/rdLab/results/t1/1");
    await press("Excluded 1");
    expect(screen.queryByRole("button", { name: "Correct Gamma" })).toBeNull();
    await press("Source for Gamma");
    expect(await screen.findByText("Alpha report, page 7")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Correct rating" })).toBeNull();
    await press("Needs me 1");
    expect(await button("Correct Delta")).toBeTruthy();
  });
  it("keeps a long list in a window with a search, and a short one without", async () => {
    answers[`GET ${T}/ratings`] = Array.from({ length: 11 }, (_, i) => ({ ...RATING, company_id: `c${i}`, name: `Company ${i}`, rating: i ? "High" : "None" }));
    open("#/rdLab/results/t1/1");
    const find = await screen.findByRole("searchbox", { name: "Find a company" });
    const names = () => screen.getAllByRole("row").slice(1).map((r) => r.querySelector("td")!.textContent);
    const fixed = () => screen.getByRole("table", { name: "Ratings" }).parentElement!.dataset.long;
    expect([names().length, fixed()]).toEqual([11, "true"]);
    fireEvent.change(find, { target: { value: " company 1" } });
    expect(names()).toEqual(["Company 1", "Company 10"]);
    await press("Excluded 1"); // the window stays, also when nothing is left
    expect(screen.getByText("Nothing found for “company 1”.")).toBeTruthy();
    expect(fixed()).toBe("true");
    cleanup();
    answers[`GET ${T}/ratings`] = [RATING];
    open("#/rdLab/results/t1/1");
    await screen.findByRole("table", { name: "Ratings" });
    expect([screen.queryByRole("searchbox"), fixed()]).toEqual([null, "false"]);
  });
  it("does not show a company that no model read as a model's rating", async () => {
    answers[`GET ${T}/ratings`] = [RATING, { ...RATING, company_id: "d", name: "Delta", rating: "None", confidence: 0, source: null, not_read: "no_search_word", rationale: "Searched for: electrolyser, 水電解." }];
    open("#/rdLab/results/t1/1");
    await screen.findByText(/2 companies: 1 Pure play, 1 without a search word or a matching passage, not read by the model/);
    expect(screen.getByText("No search word in the report")).toBeTruthy();
    await press("Source for Delta");
    expect(await screen.findByText("Searched for: electrolyser, 水電解.")).toBeTruthy();
    expect(screen.queryByText(/Confidence 0/)).toBeNull();
  });
  it("the dev sign-in approves its own ratings: no second person, nothing says to wait for one", async () => {
    setMe({ user_id: "dev", display_name: "dev", role: "approver", approves_own: true } as never);
    answers[`GET ${T}`] = finished({ ratings: { rated: 2, state: "in_review", submitted_by: "dev", submission: "s1" } });
    answers[`POST ${T}/ratings-approve`] = () => (answers[`GET ${T}`] = finished({ ratings: { rated: 2, state: "approved" } }));
    open("#/rdLab/search/t1/1/delivery");
    expect(await button("Take back")).toBeTruthy();
    expect(screen.queryByText(/another approver|A second person has to approve/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Send back" })).toBeNull();
    await hold("Hold to approve list");
    expect(await sent(`POST ${T}/ratings-approve`)).toEqual({ submission: "s1" });
  });
  it("needs a second person, then exports and sends to the project Themes", async () => {
    answers[`POST ${T}/ratings-submit`] = () => (answers[`GET ${T}`] = finished({ ratings: { rated: 2, state: "in_review", submitted_by: "ana" } }));
    answers[`POST ${T}/ratings-approve`] = () => (answers[`GET ${T}`] = finished({ ratings: { rated: 2, state: "approved" } }));
    answers[`POST ${T}/export`] = { csv: "name\nBeta", rows: [{}, {}], redacted_count: 1 };
    answers[`POST ${T}/send`] = () => (answers[`GET ${T}`] = finished({ ratings: { rated: 2, state: "approved", sent_at: "2026-12-02T00:00:00Z", sent_count: 2 } }));
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => undefined }));
    open("#/rdLab/search/t1/1/delivery");
    await press("Submit list");
    expect(await button("Take back")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Hold to approve list" })).toBeNull();
    cleanup(); asApprover();
    open("#/rdLab/search/t1/1/delivery");
    await hold("Hold to approve list");
    fireEvent.change(await screen.findByLabelText("Export for"), { target: { value: "internal" } });
    await press("Export CSV");
    expect(await screen.findByText(/Exported: 2 companies, 1 rating left out/)).toBeTruthy();
    expect(await sent(`POST ${T}/export`)).toEqual({ audience: "internal" });
    await press("Send to project Themes"); await press("Send");
    expect(await screen.findByText("Sent: 2 companies are now in the project Themes in Argus.")).toBeTruthy();
  });
  it("shows the new list when the ratings were submitted again since the approver opened them", async () => {
    const waiting = (submission: string) => finished({ ratings: { rated: 1, state: "in_review", submitted_by: "ana", submission } });
    answers[`GET ${T}`] = waiting("3");
    answers[`POST ${T}/ratings-approve`] = () => {
      answers[`GET ${T}`] = waiting("5");
      answers[`GET ${T}/ratings`] = [{ ...RATING, company_id: "z", name: "Zeta" }];
      return new Refused(409, "It was changed and submitted again since you opened it. Check what is new, then decide.");
    };
    asApprover();
    open("#/rdLab/search/t1/1/delivery");
    await hold("Hold to approve list");
    expect(await sent(`POST ${T}/ratings-approve`)).toEqual({ submission: "3" });
    expect(screen.getByText(/submitted again since you opened it/)).toBeTruthy();
  });
  describe("with the reading of the companies", () => {
    const source = (quote: string, page: number | null = 12) => ({ quote, title: "Alpha report", page, url: null });
    const item = (title: string, over = {}) => ({ title, text: `${title} matters.`, source: source(`${title} quote`), management_state: "stated", management: "Hedges it.", management_source: source("We hedge"), ...over });
    const reading = (over = {}) => ({
      businesses: [{ name: "Stacks", revenue: "$71 million", matches: "fully", source: source("Stacks 71") }, { name: "Gas", revenue: "$9 million", matches: "no", source: null }, { name: "Service", revenue: "$4 million", matches: "partly", source: null }],
      share_low: 38.1, share_high: 61.3, calculation: "71 / 100 = 71 %", share_note: "Own sum from the income statement.", fossil_power_pct: null, fossil_power_source: null,
      risks: [item("Copper prices"), item("Delays", { management_state: "not_mentioned", management: null, management_source: null }), item("Tariffs", { management_state: "not_proven", management: null, management_source: null })],
      opportunities: [], risks_left_out: 1, opportunities_left_out: 0, document: { title: "Alpha report", url: null }, ...over,
    });
    const read = (over: Partial<CompanyRating>) => ({ ...RATING, share_low: 71, share_high: 78, risks: 3, opportunities: 1, ...over });
    const alpha = read({});
    const beta = read({ company_id: "b", name: "Beta", rating: "Unclear", share_low: 38.1, share_high: 61.3, decision: null, source: null });
    const stub = () => {
      answers[`GET ${T}`] = finished({ ratings: { rated: 2, unclear_levels: 1 } as never });
      answers[`GET ${T}/ratings`] = [beta, alpha];
      answers[`GET ${T}/ratings/a/reading`] = reading({ share_low: 71, share_high: 78 });
      answers[`GET ${T}/ratings/b/reading`] = reading();
    };

    it("shows the share and the counts, rounded to one decimal place, and a dash without a reading (AC-35, AC-36)", async () => {
      stub();
      answers[`GET ${T}/ratings`] = [
        read({ company_id: "a", name: "Alpha", share_low: 52.7, share_high: 79.3, risks: 3, opportunities: 1 }),
        read({ company_id: "b", name: "Beta", share_low: 90.68, share_high: 90.72 }), read({ company_id: "c", name: "Gamma", share_low: null, share_high: null }),
        { ...RATING, company_id: "d", name: "Delta" },
      ];
      open("#/rdLab/results/t1/1");
      await button("All 4");
      const cells = () => screen.getAllByRole("row").slice(1).map((r) => [...r.querySelectorAll("td")].map((c) => c.textContent).slice(3, 5));
      expect(screen.getAllByRole("columnheader").map((h) => h.textContent).slice(2, 6)).toEqual(["Exposure", "Share of revenue", "Risks / Opp.", "Confidence"]);
      expect(cells()).toEqual([["52.7 to 79.3 %", "3 / 1"], ["90.7 %", "3 / 1"], ["Not stated", "3 / 1"], ["–", "–"]]);
    });
    it("asks for a choice before the submit, lists an unclear company first and counts it under Needs me (AC-33, AC-34, AC-61, AC-63)", async () => {
      stub();
      open("#/rdLab/results/t1/1");
      expect(await screen.findByText("1 company has an unclear exposure. Choose it before you submit the ratings.")).toBeTruthy();
      expect(screen.queryByRole("button", { name: "Submit ratings" })).toBeNull(); // the submit is in Delivery
      expect(screen.getByText("2 companies: 1 Unclear, 1 Pure play.")).toBeTruthy();
      expect(screen.getAllByRole("row").slice(1).map((r) => r.querySelector("td")!.textContent)).toEqual(["Beta", "Alpha"]);
      expect(screen.getByRole("button", { name: "Correct Alpha" })).toBeTruthy(); // only an unclear company reads Choose
      await press("Needs me 1");
      expect(screen.getAllByRole("row").slice(1).map((r) => r.querySelector("td")!.textContent)).toEqual(["Beta"]);
      expect(screen.getByRole("button", { name: "Choose the exposure of Beta" }).textContent).toBe("Choose");
      fireEvent.click(screen.getByRole("button", { name: "Choose the exposure of Beta" })); // AC-58
      expect(await screen.findByText("Choose the exposure of Beta")).toBeTruthy();
      expect(isOff(screen.getByRole("button", { name: "Save correction" }))).toBe(true);
    });
    it("chooses the exposure of an unclear company with the reason and the sum at hand, and never offers Unclear (AC-32, AC-58)", async () => {
      stub();
      answers[`POST ${T}/ratings/b/correction`] = ({ rating, reason }: components["schemas"]["CorrectionIn"]) => {
        answers[`GET ${T}/ratings`] = [alpha, { ...beta, rating, correction: { before: "Unclear", by: "ana", reason, non_public: false } }];
        return finished({ ratings: { rated: 2, unclear_levels: 0 } as never });
      };
      open("#/rdLab/results/t1/1");
      await press("Choose");
      expect(await screen.findByText("Choose the exposure of Beta")).toBeTruthy();
      expect(await screen.findByText("The readings of the share run from 38.1 to 61.3 %, across two levels.")).toBeTruthy();
      expect(screen.getByText("71 / 100 = 71 %")).toBeTruthy();
      expect(screen.getByText("Own sum from the income statement.")).toBeTruthy();
      const select = screen.getByLabelText("New exposure") as HTMLSelectElement;
      expect([select.value, [...select.options].map((o) => o.value)]).toEqual(["", ["", "High", "Medium", "Low", "None"]]);
      expect(isOff(screen.getByRole("button", { name: "Save correction" }))).toBe(true);
      fireEvent.change(select, { target: { value: "Medium" } });
      expect(isOff(screen.getByRole("button", { name: "Save correction" }))).toBe(true); // a reason is still missing
      type("Why?", "The second reading is right");
      await press("Save correction");
      expect(await sent(`POST ${T}/ratings/b/correction`)).toEqual({ rating: "Medium", reason: "The second reading is right", non_public: false });
      await screen.findByText(/Beta is now Significant, before it was Unclear/);
      expect(screen.queryByText(/has an unclear exposure/)).toBeNull();
    });
    it("tells why an exposure is unclear when no share or no revenue was found (AC-57)", async () => {
      stub();
      answers[`GET ${T}/ratings`] = [{ ...beta, share_low: null, share_high: null }, alpha];
      open("#/rdLab/results/t1/1");
      await press("Choose");
      expect(await screen.findByText("The report states no share for this theme.")).toBeTruthy();
      cleanup();
      answers[`GET ${T}/ratings`] = [{ ...beta, share_low: 0, share_high: 0 }, alpha];
      open("#/rdLab/results/t1/1");
      await press("Choose");
      expect(await screen.findByText("The readings found no revenue for this theme.")).toBeTruthy();
    });
    it("shows the exposure, the risks and the opportunities of a company with the proof of each (AC-38, AC-39, AC-59)", async () => {
      stub();
      answers[`GET ${T}/ratings/a/reading`] = reading({ share_low: 71, share_high: 78, fossil_power_pct: 48, fossil_power_source: source("Coal and gas 48.0%") });
      open("#/rdLab/results/t1/1");
      await press("Source for Alpha");
      expect(await screen.findByText("Pure play, 71 to 78 % of revenue")).toBeTruthy();
      expect(screen.getByText("71 / 100 = 71 %")).toBeTruthy();
      expect(["Counts", "Does not count", "Counts partly"].every((t) => screen.getByText(t))).toBe(true);
      expect(screen.getByText("Power from coal and gas:").parentElement!.textContent).toBe("Power from coal and gas: 48 % of generation");
      expect(screen.getByText("“Coal and gas 48.0%”")).toBeTruthy();
      await press("Risks 3");
      expect(await screen.findByText("Hedges it.")).toBeTruthy();
      expect(screen.getByText("“We hedge”")).toBeTruthy();
      expect(screen.getAllByText("Alpha report, page 12").length).toBeGreaterThan(1);
      expect(screen.getByText("Not mentioned in the report")).toBeTruthy();
      expect(screen.getByText("Not proven: the two readings disagree or the quote was not found")).toBeTruthy();
      expect(screen.getByText("1 item left out: no proof in the report.")).toBeTruthy();
      await press("Opportunities 1");
      expect(screen.getByText("The report names none for this theme.")).toBeTruthy();
    });
    it("shows a document without pages without a page number, and a company without a reading as before (AC-37)", async () => {
      stub();
      answers[`GET ${T}/ratings/a/reading`] = reading({ share_low: 71, share_high: 78, risks: [item("Copper prices", { source: source("Copper quote", null) })] });
      answers[`GET ${T}/ratings`] = [alpha, { ...RATING, company_id: "d", name: "Delta" }];
      answers[`GET ${T}`] = finished({ ratings: { rated: 2, unclear_levels: 0 } as never });
      open("#/rdLab/results/t1/1");
      await press("Source for Alpha");
      await press("Risks 3");
      expect((await screen.findAllByText("Alpha report")).length).toBeGreaterThan(0); // the quote of the risk, without "page"
      expect(screen.queryByText(/Alpha report, page/)).toBeTruthy(); // the management quote still has its page
      cleanup();
      open("#/rdLab/results/t1/1");
      await press("Source for Delta");
      expect(await screen.findByText("Exposure: Pure play")).toBeTruthy();
      expect(screen.queryByRole("button", { name: /^Risks/ })).toBeNull();
    });
    it("leaves a company with an unclear exposure out of Save or send and says so (AC-56)", async () => {
      stub();
      open("#/rdLab/search/t1/1/delivery");
      await press("Save or send");
      expect(await screen.findByText("1 company has an unclear exposure and is left out.")).toBeTruthy();
      expect(screen.getByLabelText(/High exposure/).closest("label")!.textContent).toContain("1");
      expect(screen.getByLabelText(/Medium exposure/).closest("label")!.textContent).toContain("0");
    });
  });
  it("cannot be submitted while an assignment is open, and says so without a run", async () => {
    answers[`GET ${T}`] = finished({ ratings: { unclear: 1 } });
    open("#/rdLab/search/t1/1/delivery");
    expect(isOff(await button("Submit list"))).toBe(true); // the submit moved from Result to Delivery
    cleanup();
    open("#/rdLab/results/t1/1");
    await screen.findByText("Alpha");
    expect(screen.queryByText("1 assignment is still to decide.")).toBeNull(); // the preliminary line says it; the run is done
    cleanup();
    answers[`GET ${T}/ratings`] = []; answers[`GET ${T}/stages`] = null; // no run: there are no stages either
    open("#/rdLab/results/t1/1");
    expect(await screen.findByText("There is no finished run yet.")).toBeTruthy();
  });
  it("keeps the tab bar on Delivery", async () => {
    answers[`GET ${T}`] = finished({ ratings: { rated: 2 } });
    open("#/rdLab/search/t1/1/delivery");
    await button("Submit list");
    expect(screen.getByRole("tab", { selected: true }).textContent).toBe("Delivery");
  });
  it("returns ratings with a reason", async () => {
    answers[`GET ${T}`] = finished({ ratings: { rated: 2, state: "in_review", submitted_by: "ana" } });
    answers[`POST ${T}/ratings-send-back`] = () => (answers[`GET ${T}`] = finished({ ratings: { state: "sent_back", reason: "Check Beta" } }));
    asApprover();
    open("#/rdLab/search/t1/1/delivery");
    await press("Send back");
    type("What has to change?", "Check Beta"); fireEvent.click(screen.getAllByRole("button", { name: "Send back" }).at(-1)!);
    expect(await screen.findByText(/Reason: “Check Beta”/)).toBeTruthy();
  });
});

it("gives a viewer nothing to change", async () => {
  setMe({ user_id: "vi", display_name: "Vi", role: "viewer" } as never);
  answers[`GET ${T}`] = theme({ boxes: 4, boxes_open: 3 });
  open("#/rdLab/machine/t1/1");
  await press(/Iridium/);
  await screen.findByText("Why ARP proposes it");
  for (const name of ["Approve", "Reject", "Submit theme"]) expect(screen.queryByRole("button", { name })).toBeNull();
});

describe("step 5, Results, how the list came about", () => {
  /** The mixed run of the spec: 20 companies, 9 stop at the report, 5 at the search words, 2 at the theme check, 4 go on. */
  const MIXED: Entry[] = [
    ...[0, 1, 2, 3, 4, 5].map((i) => stopped(`nofile${i}`, "report", "no_report", "ARP has no report of this company.")),
    stopped("nodoc1", "report", "no_usable_report", "The newest report is too old: Old Corp 10-K (2015-12-31)."), stopped("nodoc2", "report", "no_usable_report", "The run found no report it could use."),
    stopped("boom", "report", "failed", "The PDF is damaged"),
    ...[0, 1, 2, 3, 4].map((i) => stopped(`words${i}`, "words", "no_search_word", "No search word.")),
    stopped("excl0", "theme", "not_in_theme", "Reads, but not the theme."), stopped("excl1", "theme", "not_in_theme", "Reads, but not the theme."),
    goes("flag", "needs_person"), goes("pure", "High"), goes("minor0", "Low"), goes("minor1", "Low"),
  ].sort((a, b) => a.company_id.localeCompare(b.company_id));
  const rated = (id: string, over: Partial<CompanyRating>): CompanyRating => ({ ...RATING, company_id: id, name: id, ...over });
  const RATED: CompanyRating[] = [
    rated("pure", {}), rated("minor0", { rating: "Low" }), rated("minor1", { rating: "Low" }), rated("flag", { rating: "Low", decision: "open" }),
    ...[0, 1, 2, 3, 4].map((i) => rated(`words${i}`, { rating: "None", not_read: "no_search_word", source: null })),
    rated("excl0", { rating: "None", source: null }), rated("excl1", { rating: "None", source: null }),
  ];
  const RUN = { run_id: "r1", state: "finished", error: null, earlier: [], has_results: true, rows: [], company_reading: true, settings: { search_words: true, passages: 12, reported_revenue: true, company_reading: true } };
  const stages = (companies: Entry[], over: object = {}) => ({ list_stored: true, scope: null, companies, ...over });
  const section = async () => (await screen.findByRole("heading", { name: "How the list came about" })).closest("section")!;
  const numbers = async () => [...(await section()).querySelectorAll(".tb-num")].map((e) => e.textContent);
  const click = async (name: string | RegExp) => fireEvent.click(await screen.findByRole("button", { name }));
  beforeEach(() => {
    answers[`GET ${T}`] = finished({ ratings: { rated: 11 } }); answers[`GET ${T}/ratings`] = RATED; answers[`GET ${T}/run`] = RUN; answers[`GET ${T}/stages`] = stages(MIXED);
  });

  it("says how many companies went into each stage and why the others stopped (AC-23, AC-24, AC-25, AC-26, AC-49)", async () => {
    open("#/rdLab/results/t1/1");
    expect(await numbers()).toEqual(["20 companies in the list", "11 have a usable report", "6 checked against the theme", "4 fit or may fit the theme"]);
    const report = await screen.findByRole("button", { name: /9 not checked/ });
    expect(report.textContent).toBe("9 not checkedNo report found: 6No usable current report: 2Reading failed: 1");
    expect(screen.queryAllByRole("button", { name: /None dropped out/ }).length).toBe(0);
    expect(screen.getByRole("button", { name: /Pure play/ }).textContent).toBe("1 Pure play");
    expect(screen.getByRole("button", { name: /Minor/ }).textContent).toBe("2 Minor");
    expect(screen.getByRole("button", { name: /Needs you/ }).textContent).toBe("1 Needs you");
    expect(screen.queryByRole("button", { name: /Significant/ })).toBeNull();
    expect(screen.queryByText(/pass your filters/)).toBeNull();
  });
  it("disables the button of a stage nobody stopped at (AC-26)", async () => {
    answers[`GET ${T}/stages`] = stages(MIXED.filter((c) => c.stopped_at !== "words"));
    open("#/rdLab/results/t1/1");
    expect(isOff(await button("None dropped out"))).toBe(true);
  });
  it("lists the companies of a stage, and brings the ratings back (AC-27, AC-28, AC-29)", async () => {
    open("#/rdLab/results/t1/1");
    await click(/5 dropped out/);
    expect(await screen.findByRole("heading", { name: "Search words: 5 dropped out" })).toBeTruthy();
    const table = within(screen.getByRole("table", { name: "Companies" }));
    expect(table.getAllByText("No search word in the report").length).toBe(5);
    await click("Show all ratings");
    expect(await screen.findByRole("group", { name: "Which companies" })).toBeTruthy();
    await click(/9 not checked/);
    expect(await screen.findByText("Nobody judged these companies. Upload a report under Companies, then run them again.")).toBeTruthy();
    expect(within(screen.getByRole("table", { name: "Companies" })).getAllByRole("row").length).toBe(10);
  });
  it("shows the ratings of one outcome (AC-30)", async () => {
    open("#/rdLab/results/t1/1");
    await click(/Minor/);
    expect(await screen.findByRole("heading", { name: "Minor: 2" })).toBeTruthy();
    expect(within(screen.getByRole("table", { name: "Ratings" })).getAllByRole("row").length).toBe(3);
  });
  it("finds any company of the run and says where it stands (AC-31, AC-56)", async () => {
    open("#/rdLab/results/t1/1");
    fireEvent.change(await screen.findByLabelText("Find any company of the run"), { target: { value: "nofile3" } });
    const row = within(await screen.findByRole("table", { name: "Companies of the run" })).getAllByRole("row")[1];
    expect(row.textContent).toContain("Report");
    expect(row.textContent).toContain("No report found");
    fireEvent.change(screen.getByLabelText("Find any company of the run"), { target: { value: "pure" } });
    await waitFor(() => expect(within(screen.getByRole("table", { name: "Companies of the run" })).getAllByRole("row")[1].textContent).toContain("In the themePure play"));
  });
  it("has the same numbers in a table (AC-32)", async () => {
    open("#/rdLab/results/t1/1");
    await click("Table");
    const row = (await screen.findByRole("row", { name: /Search words/ })).querySelectorAll("td");
    expect([...row].map((c) => c.textContent)).toEqual(["11", "5", "No search word in the report", "6"]);
  });
  it("shows the way of a company through the stages, with and without a rating (AC-33, AC-34)", async () => {
    open("#/rdLab/results/t1/1");
    await click(/9 not checked/);
    await click("Details for nofile0");
    expect(await screen.findByText("No report found", { selector: "h3" })).toBeTruthy();
    expect(screen.getAllByText("ARP has no report of this company.").length).toBeGreaterThan(0);
    await click("Show all ratings");
    await click("Source for pure");
    const way = await screen.findByText("Fits the theme: Pure play");
    expect([...way.closest("ul")!.querySelectorAll("li")].map((li) => li.textContent)).toEqual(["Has a usable report", "Checked against the theme", "Fits the theme: Pure play"]);
  });
  it("shows the section instead of 'no finished run' when nobody has a rating (AC-35, AC-54)", async () => {
    answers[`GET ${T}/ratings`] = []; answers[`GET ${T}/stages`] = stages(MIXED.filter((c) => c.stopped_at));
    open("#/rdLab/results/t1/1");
    expect((await numbers())[0]).toBe("16 companies in the list");
    expect(screen.queryByText("There is no finished run yet.")).toBeNull();
    expect(screen.queryByRole("button", { name: "Submit ratings" })).toBeNull();
  });
  it("shows no section while the run is under way, and names the missing reports of an old run (AC-36, AC-37)", async () => {
    answers[`GET ${T}`] = finished({ run_status: "running" });
    open("#/rdLab/results/t1/1");
    await screen.findByText("Pure play", { selector: "strong" });
    expect(screen.queryByRole("heading", { name: "How the list came about" })).toBeNull();
    cleanup();
    answers[`GET ${T}`] = finished({ ratings: { rated: 11 } }); answers[`GET ${T}/stages`] = stages(MIXED, { list_stored: false });
    open("#/rdLab/results/t1/1");
    expect(await screen.findByText("Companies without a report were not stored with this run, so they are missing here.")).toBeTruthy();
  });
  it("draws one dot per company, and one per several above 1,500 (AC-38, AC-39)", async () => {
    const many = (n: number) => Array.from({ length: n }, (_, i) => (i % 2 ? goes(`c${i}`, "Low") : stopped(`c${i}`, "report", "no_report")));
    answers[`GET ${T}/stages`] = stages(many(1249));
    open("#/rdLab/results/t1/1");
    const first = (await section()).querySelector("svg.tb-dots")!;
    expect(first.querySelectorAll("circle").length).toBe(1249);
    expect(screen.getByText("One dot is one company.")).toBeTruthy();
    cleanup();
    answers[`GET ${T}/stages`] = stages(many(5000));
    open("#/rdLab/results/t1/1");
    expect(await screen.findByText("One dot is 4 companies.")).toBeTruthy();
  });
  it("keeps the stage chosen when a second grey dot of it is clicked; only the button takes it back (AC-40)", async () => {
    open("#/rdLab/results/t1/1");
    const dots = (await section()).querySelectorAll("svg.tb-dots")[1].querySelectorAll("circle.tb-stop");
    expect(dots.length).toBe(5);
    fireEvent.click(dots[0]);
    fireEvent.click(dots[1]);
    expect((await screen.findByRole("button", { name: /5 dropped out/ })).getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByRole("heading", { name: /Search words: 5 dropped out/ })).toBeTruthy();
    await click(/5 dropped out/);
    expect(screen.getByRole("button", { name: /5 dropped out/ }).getAttribute("aria-pressed")).toBe("false");
  });
  it("shows the error, not 'no finished run', when nobody has a rating and the stages cannot be read (AC-44)", async () => {
    answers[`GET ${T}/ratings`] = []; answers[`GET ${T}/stages`] = new Refused(500, "The stages are not available.");
    open("#/rdLab/results/t1/1");
    expect(await screen.findByText("The stages are not available.")).toBeTruthy();
    expect(screen.queryByText("There is no finished run yet.")).toBeNull();
  });
  it("draws at most 200 rows of a search over the whole run and says how many fit (AC-27)", async () => {
    answers[`GET ${T}/stages`] = stages(Array.from({ length: 250 }, (_, i) => stopped(`c${i}`, "report", "no_report")));
    open("#/rdLab/results/t1/1");
    fireEvent.change(await screen.findByRole("searchbox", { name: "Find any company of the run" }), { target: { value: "c" } });
    const table = await screen.findByRole("table", { name: "Companies of the run" });
    expect(within(table).getAllByRole("row").length).toBe(201);
    expect(screen.getByText("The first 200 of 250 companies. Type more of the name to narrow the list.")).toBeTruthy();
  });
  it("offers no way back to the ratings when there are none (AC-35)", async () => {
    answers[`GET ${T}/ratings`] = []; answers[`GET ${T}/stages`] = stages(MIXED.filter((c) => c.stopped_at));
    open("#/rdLab/results/t1/1");
    await click(/9 not checked/);
    expect(await screen.findByRole("heading", { name: /Report: 9 not checked/ })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Show all ratings" })).toBeNull();
  });
  it("says so when the stages cannot be read, and keeps the ratings (AC-44)", async () => {
    answers[`GET ${T}/stages`] = new Refused(500, "The stages are not available.");
    open("#/rdLab/results/t1/1");
    expect(await screen.findByText("The stages are not available.")).toBeTruthy();
    expect(screen.getByRole("table", { name: "Ratings" })).toBeTruthy();
  });
  it("counts the companies the filters left out, and names the settings (AC-48, AC-50, AC-53)", async () => {
    const out = [0, 1, 2, 3, 4].map((i) => stopped(`cut${i}`, "filters", "sector", "You did not choose its sector."));
    const scope = { ...SETTINGS, sectors: ["Industrials"], search_words: false, source_id: "p1", check_anyway: [], read_again: false, profile: "Narrow", study: null };
    answers[`GET ${T}/stages`] = stages([...out, ...MIXED], { scope });
    answers["GET /api/theme-builder/profiles"] = [{ name: "Standard", built_in: true, saved_at: null, saved_by: null, settings: SETTINGS }, { name: "Narrow", built_in: false, saved_at: "", saved_by: "ana", settings: { ...SETTINGS, sectors: ["Industrials"], search_words: false } }];
    open("#/rdLab/results/t1/1");
    expect((await numbers()).slice(0, 3)).toEqual(["25 companies in the list", "20 pass your filters", "11 have a usable report"]);
    expect((await screen.findByRole("button", { name: /5 left out/ })).textContent).toBe("5 left outSector not chosen");
    expect(await screen.findByText("Profile “Narrow”: all regions, sectors: Industrials, all industry codes, search words must match, links: as the theme says.", { exact: false })).toBeTruthy();
  });
});
