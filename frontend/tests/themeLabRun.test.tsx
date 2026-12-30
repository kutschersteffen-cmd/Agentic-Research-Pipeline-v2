// The tab Run of Theme Lab (spec theme-lab-three-pages, slice 3): the growing funnel, the table, model calls, all runs, stop and continue.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { HashRouter } from "react-router-dom";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { ThemeLab } from "../src/pages/theme-builder/ThemeLab";
import type { RunView, ThemeState } from "../src/pages/theme-builder/themeApi";
import { funnelState, runBuckets, runNumbers } from "../src/pages/theme-lab/funnel/funnelState";
import { PanelHost } from "./PanelHost";

type Row = RunView["rows"][number];
const T = "/api/theme-builder/themes/t1/1";

const theme = (over: Partial<ThemeState> = {}): ThemeState => ({
  taxonomy_id: "t1", version: 1, name: "Electrolyser makers", description: "", status: "approved", activities: [], not_in_theme: [], sources: [], signal_id: null, boxes: 3, boxes_open: 0,
  submitted_by: null, approved_by: "boss", reason: null, run_id: "r1", run_status: "completed", new_filings: 0, next_step: "run", next_text: "", build: { state: "idle", started_at: null, error: null, instruction: "" },
  ratings: { rated: 0, unclear: 0, state: "draft", reason: null, sent_at: null, sent_count: 0, submitted_by: null }, ...over,
} as ThemeState);
const rows = (list: Partial<Row>[]): Row[] => list.map((r, i) => ({ company_id: `c${i}`, name: `Company ${i}`, status: "done", rating: "High", confidence: 0.9, error: null, ...r }) as Row);
const run = (state: RunView["state"], list: Partial<Row>[], over: Partial<RunView> = {}): RunView => ({
  run_id: "r1", state, error: null, earlier: [], has_results: true, rows: rows(list), company_reading: true, phase: null, small_models_failed: 0, cost_usd: 0.5, cost_limit_usd: null, stopped_for_cost: false,
  search: "narrow", schema_version: 1, started_at: "2026-12-30T10:00:00Z", started_by: "Ana", settings: {} as RunView["settings"], ...over,
});
/** 5 companies, all have a report, 3 go to the model and are read, one of them needs a person. */
const SIX = [{}, {}, { status: "unclear", rating: "Low", confidence: 0.5 }, { not_read: "no_matching_chunks", rating: null }, { not_read: "no_search_word", rating: null }] as Partial<Row>[];

let answers: Record<string, unknown>;
let calls: { what: string; body: unknown }[];
let reduced = false;

beforeEach(() => {
  calls = [];
  reduced = false;
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null); // jsdom draws nothing: the page then shows the numbers without the movement
  vi.stubGlobal("matchMedia", (query: string) => ({ matches: reduced && query.includes("reduce"), media: query, addEventListener: () => undefined, removeEventListener: () => undefined, addListener: () => undefined, removeListener: () => undefined }));
  answers = {
    "GET /api/theme-builder/themes": [], "GET /api/theme-builder/profiles": [], "GET /api/theme-builder/studies": [], [`GET ${T}/stages`]: null, [`GET ${T}`]: theme(), [`GET ${T}/ratings`]: [], [`GET ${T}/runs`]: [],
    [`GET ${T}/companies`]: { scope: {}, regions: [], sectors: [], total: 5, rows: [], left_out: [], industry_codes: [], no_code: 0, activities: 0, filters_changed: false, found: {}, search: "narrow", sectors_: [] },
  };
  setMe({ user_id: "ana", display_name: "Ana", role: "analyst" } as never);
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(new URL(String(input), "http://localhost:8000"), init);
    const what = `${request.method} ${new URL(request.url).pathname}`;
    const text = request.method === "GET" ? "" : await request.text();
    const body = text.startsWith("{") ? JSON.parse(text) : undefined;
    if (request.method !== "GET") calls.push({ what, body });
    const answer = answers[what];
    const value = typeof answer === "function" ? await answer(body) : answer;
    return value === undefined ? Response.json({ detail: `no answer for ${what}` }, { status: 404 }) : Response.json(value);
  });
});
afterEach(() => { cleanup(); setMe(null); vi.unstubAllGlobals(); window.location.hash = ""; sessionStorage.clear(); });

const open = () => {
  window.location.hash = "#/rdLab/search/t1/1/run";
  render(<HashRouter><QueryClientProvider client={createQueryClient()}><PanelHost><ThemeLab onSendUniverse={() => undefined} /></PanelHost></QueryClientProvider></HashRouter>);
};
const funnel = async () => within(await screen.findByRole("region", { name: "Funnel of this run" }));
const press = async (name: string | RegExp) => fireEvent.click(await screen.findByRole("button", { name }));

describe("the numbers of the funnel", () => {
  it("shows no name and no number for a stage without dots (AC-133)", () => {
    const n = { universe: 1249, companies: 1249, withReport: 751, toModel: 106, read: 14, fit: 9 };
    const going = funnelState({ ...n, searching: true });
    expect(going.map((s) => s.shown)).toEqual([true, true, true, false, false]);
    const after = funnelState({ ...n, searching: false });
    expect(after.map((s) => s.dots)).toEqual([1249, 1249, 751, 106, 14]);
    expect(after.map((s) => s.shown)).toEqual([true, true, true, true, true]);
  });
  it("puts every company in exactly one place, also after a failure or a stop (AC-82)", () => {
    const list = rows([{}, { status: "failed", rating: null }, { status: "stopped", rating: null }, { status: "waiting", rating: null }, { status: "no_report", rating: null }, { not_read: "known_only", status: "unclear" }, { not_read: "not_found", rating: null }]);
    const b = runBuckets(list);
    expect(b).toEqual({ read: 1, failed: 1, stopped: 1, waiting: 1, noReport: 2, notFound: 1 });
    expect(Object.values(b).reduce((a, c) => a + c, 0)).toBe(list.length);
  });
  it("counts a company that only has stored data as no report and as one that needs you", () => {
    const n = runNumbers({ rows: rows([{}, { not_read: "known_only", status: "unclear" }]), state: "finished", phase: null });
    expect([n.companies, n.withReport, n.needYou]).toEqual([2, 1, 1]);
  });
  it("waits in the search while no company is known, and goes on when one is", () => {
    expect(runNumbers({ rows: rows([{ status: "waiting" }, { status: "waiting" }]), state: "running", phase: null }).searching).toBe(true);
    expect(runNumbers({ rows: rows([{ status: "waiting" }, {}]), state: "running", phase: null }).searching).toBe(false);
    expect(runNumbers({ rows: rows([{ status: "waiting" }, {}]), state: "running", phase: "meaning" }).searching).toBe(true);
  });
});

describe("the tab Run", () => {
  it("shows the five stages of a finished run (AC-77)", async () => {
    answers[`GET ${T}`] = theme({ ratings: { rated: 3, unclear: 1 } as ThemeState["ratings"] });
    answers[`GET ${T}/run`] = run("finished", SIX);
    open();
    const f = await funnel();
    expect(f.getByText("5 companies in this run")).toBeTruthy();
    expect(f.getByText("5 have a report")).toBeTruthy();
    expect(f.getByText("3 go to the model")).toBeTruthy();
    expect(f.getByText("3 read")).toBeTruthy();
    expect(f.getByText("1 needs you")).toBeTruthy();
    expect(f.getByRole("heading", { name: "5. You decide" })).toBeTruthy();
  });
  it("says how far a run that goes has come, and stops it (AC-78)", async () => {
    answers[`GET ${T}`] = theme({ run_status: "running" });
    answers[`GET ${T}/run`] = run("running", [{}, { status: "waiting" }, { status: "waiting" }, { status: "waiting" }, { status: "waiting" }], { cost_usd: 2.1, cost_limit_usd: 25 });
    answers["POST /api/runs/r1/cancel"] = {};
    open();
    expect(await screen.findByText("1 of 5 done")).toBeTruthy();
    expect(screen.getByText("2.10 of 25 USD")).toBeTruthy();
    expect((await funnel()).getByRole("heading", { name: "4. The model is reading" }).closest("li")).toBeTruthy();
    await press("Stop run");
    await waitFor(() => expect(calls.map((c) => c.what)).toContain("POST /api/runs/r1/cancel"));
  });
  it("asks for a higher limit after a stop for cost, and starts only above what the run cost (AC-79)", async () => {
    answers[`GET ${T}/run`] = run("stopped", [{}, { status: "stopped" }, { status: "stopped" }, { status: "stopped" }, { status: "stopped" }], { cost_usd: 1, cost_limit_usd: 1, stopped_for_cost: true });
    answers[`POST ${T}/run/continue`] = run("running", [{}, { status: "waiting" }]);
    open();
    expect(await screen.findByText("The run reached its limit of 1 USD. 1 of 5 companies is done.")).toBeTruthy();
    await press("Continue run");
    const limit = await screen.findByLabelText("New cost limit in USD");
    fireEvent.change(limit, { target: { value: "1" } });
    expect((screen.getByRole("button", { name: "Continue run" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(limit, { target: { value: "3" } });
    await press("Continue run");
    await waitFor(() => expect(calls.find((c) => c.what === `POST ${T}/run/continue`)?.body).toEqual({ cost_limit_usd: 3 }));
  });
  it("lists the model calls of the run and opens one (AC-80)", async () => {
    answers[`GET ${T}/run`] = run("finished", SIX);
    const call = { call_id: 7, company_id: "c0", stage: "check", model: "gemini-3.8-flash", input_tokens: 1200, output_tokens: 80, seconds: 2.4, created_at: "2026-12-30T10:01:00Z", error: null, chunks: [] };
    answers["GET /api/runs/r1/calls"] = [call, { ...call, call_id: 8, company_id: "c1", stage: "read" }];
    answers["GET /api/model-calls/7"] = { ...call, prompt: "Is it electrolysers?", answer: { fits: true }, redacted: false, chunks: [] };
    open();
    await press("Model calls");
    const table = within(await screen.findByRole("table", { name: "Model calls" }));
    expect(table.getAllByRole("row")).toHaveLength(3);
    expect(table.getAllByText("1200 in · 80 out")).toHaveLength(2);
    expect(table.getAllByText("gemini-3.8-flash")).toHaveLength(2);
    fireEvent.click(table.getAllByText("gemini-3.8-flash")[0]); // a click anywhere in the row opens the call
    expect(await screen.findByText(/Is it electrolysers\?/)).toBeTruthy();
  });
  it("lists all runs of the list, the newer first (AC-81)", async () => {
    answers[`GET ${T}/run`] = run("finished", SIX);
    const summary = (run_id: string, over = {}) => ({ run_id, companies: 5, cost_limit_usd: null, cost_usd: 1.5, models: "normal", read: 3, schema_version: 1, search: "narrow", started_at: "2026-12-30T10:00:00Z", started_by: "Ana", state: "finished", ...over });
    answers[`GET ${T}/runs`] = [summary("r2", { search: "wide", started_at: "2026-12-30T12:00:00Z" }), summary("r1")];
    open();
    const table = within(await screen.findByRole("table", { name: "All runs of this list" }));
    await waitFor(() => expect(table.getAllByRole("row")).toHaveLength(3));
    const names = table.getAllByRole("row").slice(1).map((r) => r.querySelector("td")!.textContent);
    expect(names).toEqual(["Wide search, 5 companies", "Narrow search, 5 companies"]);
  });
  it("names the small models that did not run and the search by meaning (AC-83)", async () => {
    answers[`GET ${T}/run`] = run("running", [{ status: "waiting" }], { small_models_failed: 3, phase: "meaning" });
    open();
    expect(await screen.findByText("Reranker and NLI did not run for 3 companies. The large model read them.")).toBeTruthy();
    expect(screen.getByText("Comparing the reports with the theme by meaning.")).toBeTruthy();
  });
  it("shows no way to play the movement again when the system asks for reduced motion (AC-134)", async () => {
    reduced = true;
    answers[`GET ${T}/run`] = run("finished", SIX);
    open();
    const f = await funnel();
    expect(f.getByText("3 go to the model")).toBeTruthy();
    expect(f.getByText("1 needs you")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Show it again" })).toBeNull();
  });
  it("plays the movement again with the same numbers (AC-135)", async () => {
    answers[`GET ${T}/run`] = run("finished", SIX);
    open();
    const f = await funnel();
    const before = f.getAllByRole("listitem").map((li) => li.textContent);
    await press("Show it again");
    expect(f.getAllByRole("listitem").map((li) => li.textContent)).toEqual(before);
  });
});
