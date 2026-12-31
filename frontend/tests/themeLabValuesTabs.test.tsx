// Theme Lab's tabs Values and Classification, against a stubbed server (spec theme-lab-values, slice 4).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { HashRouter } from "react-router-dom";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import type { ThemeState } from "../src/pages/theme-builder/themeApi";
import { ClassificationTab } from "../src/pages/theme-lab/values/ClassificationTab";
import { flowOf } from "../src/pages/theme-lab/values/KindFlow";
import { numberText, valueText } from "../src/pages/theme-lab/values/kinds";
import { ValuesTab } from "../src/pages/theme-lab/values/ValuesTab";
import type { Classification, ValueRow, ThemeValues } from "../src/pages/theme-lab/values/valuesApi";
import { PanelHost } from "./PanelHost";

const theme = (state = "draft"): ThemeState => ({
  taxonomy_id: "t1", version: 1, name: "Electrolyser makers", description: "", status: "approved", activities: [], not_in_theme: [], sources: [], signal_id: null, boxes: 3, boxes_open: 0,
  submitted_by: null, approved_by: "boss", reason: null, run_id: "r1", run_status: "completed", new_filings: 0, next_step: "review", next_text: "", reviews: "none", open_review: null, last_approved: null,
  build: { state: "idle", started_at: null, error: null, instruction: "" },
  ratings: { rated: 4, unclear: 0, unclear_levels: 0, points_open: 0, clear_open: 0, state, reason: null, sent_at: null, sent_count: 0, submitted_by: null },
}) as unknown as ThemeState;

const field = (field_id: string, name: string, activity_id: string, type: string, unit: string | null = null) => ({ field_id, key: field_id, name, activity_id, activity: activity_id === "M" ? "Makers" : "Parts", type, unit });
const row = (company_id: string, field_id: string, over: Partial<ValueRow> = {}): ValueRow => ({
  company_id, name: `Company ${company_id}`, field_id, status: "not_stated", value: null, text: null, unit: null, period: null, quote: null, title: null, page: null, url: null,
  confidence: null, reasons: [], decision: null, ...over,
});
const stated = (company_id: string, field_id: string, value: ValueRow["value"], over: Partial<ValueRow> = {}) =>
  row(company_id, field_id, { status: "clear", value, text: String(value), confidence: 0.95, period: "2025", quote: `It says ${value}.`, title: "Annual report 2025", page: 12, ...over });
const FIELDS = [field("f1", "Revenue share", "M", "percentage", "%"), field("f2", "Capacity", "M", "string"), field("f3", "Revenue change", "M", "percentage", "%"),
  field("f4", "CapEx share", "P", "percentage", "%"), field("f5", "Milestone", "P", "enum")];
const ROWS = (): ValueRow[] => [
  stated("A", "f1", 62, { unit: "%" }),
  stated("A", "f2", "500 MW planned", { status: "doubtful", reasons: ["The quote was not found in the report."], confidence: 0.4 }),
  row("A", "f3"),
  stated("B", "f1", 12, { unit: "%" }), stated("B", "f3", 25, { unit: "%" }), row("B", "f4"), row("B", "f5"),
  stated("C", "f4", 30, { unit: "%" }), stated("C", "f5", "pilot"),
];
const values = (over: Partial<ThemeValues> = {}): ThemeValues => ({ state: "finished", reason: null, done: 4, total: 4, cost_usd: 1.2, cost_limit_usd: null, missing: 0, schema_version: 1, fields: FIELDS, rows: ROWS(), ...over });
const company = (id: string, kind: Classification["companies"][number]["kind"], decided_by: Classification["companies"][number]["decided_by"], over: Partial<Classification["companies"][number]> = {}) => ({
  company_id: id, name: `Company ${id}`, kind, reason: `Reason of ${id}.`, decided_by, activity: "Makers", role: "Makes it", final: false,
  revenue_share: null, revenue_change: null, volume_change: null, capex_share: null, capacity_change: null, milestone: null, ...over,
});
const classification = (over: Partial<Classification> = {}): Classification => ({
  state: "finished", limits: { pure_play: 50, growing: 10 }, preliminary: 12,
  companies: [
    company("A", "pure_play", "revenue", { revenue_share: 62 }), company("B", "growing", "revenue", { revenue_share: 12, revenue_change: 25 }),
    company("C", "investing", "capex", { capex_share: 30, milestone: "pilot", role: "Develops it" }), company("D", "market", "stage", { role: "Runs it" }),
  ],
  stated: { revenue_share: 2, revenue_change: 1, volume_change: 0, capex_share: 1, capacity_change: 0, milestone: 1 }, ...over,
});

type Handler = unknown | ((body: never) => unknown);
let answers: Record<string, Handler>;
let calls: { what: string; body: unknown }[];
const T = "/api/theme-builder/themes/t1/1";

beforeEach(() => {
  calls = [];
  answers = { [`GET ${T}/values`]: values(), [`GET ${T}/classification`]: classification() };
  setMe({ user_id: "ana", display_name: "Ana", role: "analyst" } as never);
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(new URL(String(input), "http://localhost:8000"), init);
    const what = `${request.method} ${new URL(request.url).pathname}`;
    const text = request.method === "GET" ? "" : await request.text();
    const body = text.startsWith("{") ? JSON.parse(text) : undefined;
    if (request.method !== "GET") calls.push({ what, body });
    const answer = answers[what];
    const value = await (typeof answer === "function" ? answer(body as never) : answer);
    return value === undefined ? Response.json({ detail: `no answer for ${what}` }, { status: 404 }) : Response.json(value);
  });
});
afterEach(() => { cleanup(); setMe(null); vi.unstubAllGlobals(); window.location.hash = ""; });

const show = (page: React.ReactNode) =>
  render(<HashRouter><QueryClientProvider client={createQueryClient()}><PanelHost>{page}</PanelHost></QueryClientProvider></HashRouter>);
const props = (state = "draft") => ({ theme: theme(state), onSendUniverse: () => undefined });

describe("the words of a value", () => {
  it("writes numbers with their sign and unit, and a missing one as nothing", () => {
    expect([numberText(12.34), numberText(25, true), numberText(-3, true), numberText(1250)]).toEqual(["12.3", "+25", "−3", "1,250"]);
    expect([valueText({ value: 62, text: "62%", unit: "%" }), valueText({ value: true, text: null, unit: null }), valueText({ value: null, text: null, unit: null })]).toEqual(["62 %", "Yes", null]);
  });
});

describe("the tab Values", () => {
  it("says the values were not read when nothing was read (AC-70)", async () => {
    answers[`GET ${T}/values`] = values({ state: "off", rows: [], fields: [] });
    show(<ValuesTab {...props()} />);
    expect(await screen.findByText("The values of the schema were not read.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Read the values" })).toBeTruthy();
  });

  it("offers to open the schema when none is released (AC-70)", async () => {
    answers[`GET ${T}/values`] = values({ state: "off", rows: [], fields: [], schema_version: null });
    show(<ValuesTab {...props()} />);
    expect((await screen.findByRole("link", { name: "Open the schema" })).getAttribute("href")).toBe("#/rdLab/machine/t1/1");
  });

  it("shows the companies of the chosen activity with Not stated where nothing was found (AC-67)", async () => {
    show(<ValuesTab {...props()} />);
    expect(await screen.findByRole("columnheader", { name: /Revenue share/ })).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Activity"), { target: { value: "P" } });
    const table = screen.getByRole("table");
    expect(within(table).getAllByRole("rowheader").map((c) => c.textContent)).toEqual(["Company B", "Company C"]);
    expect(within(table).getByText("pilot")).toBeTruthy();
    expect(within(within(table).getByRole("rowheader", { name: "Company B" }).closest("tr")!).getAllByText("Not stated")).toHaveLength(2);
  });

  it("marks an open value and opens its quote, and a correction stands in the cell as Corrected (AC-68)", async () => {
    answers[`PUT ${T}/values/A/f2`] = (body: { value: string }) => {
      const original = ROWS().find((r) => r.company_id === "A" && r.field_id === "f2")!;
      const corrected = { ...original, status: "clear" as const, decision: { state: "corrected", value: body.value, by: "Ana", at: "2026-12-31T08:00:00Z", note: null } };
      answers[`GET ${T}/values`] = values({ rows: ROWS().map((r) => (r.company_id === "A" && r.field_id === "f2" ? corrected : r)) });
      return corrected;
    };
    show(<ValuesTab {...props()} />);
    const cell = await screen.findByRole("button", { name: /500 MW planned/ });
    expect(within(cell).getByRole("img", { name: "Waits for a decision" })).toBeTruthy();
    fireEvent.click(cell);
    expect(await screen.findByText("“It says 500 MW planned.”")).toBeTruthy();
    expect(screen.getByText("The quote was not found in the report.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Correct" }));
    fireEvent.change(screen.getByLabelText("Value"), { target: { value: "450 MW" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls).toEqual([{ what: `PUT ${T}/values/A/f2`, body: { decision: "correct", value: "450 MW", note: null } }]));
    expect(await screen.findByText("Corrected")).toBeTruthy();
    expect(screen.getByRole("button", { name: /450 MW/ })).toBeTruthy();
  });

  it("has no Correct and Reject when the list is submitted", async () => {
    show(<ValuesTab {...props("approved")} />);
    fireEvent.click(await screen.findByRole("button", { name: /500 MW planned/ }));
    await screen.findByText("“It says 500 MW planned.”");
    expect(screen.queryByRole("button", { name: "Correct" })).toBeNull();
  });
});

describe("the tab Classification", () => {
  it("says the values were not read when nothing was read (AC-70)", async () => {
    answers[`GET ${T}/classification`] = classification({ state: "off", companies: [], preliminary: 0 });
    show(<ClassificationTab {...props()} />);
    expect(await screen.findByText("The values of the schema were not read.")).toBeTruthy();
  });

  it("counts the six kinds and says it is preliminary (AC-71)", async () => {
    show(<ClassificationTab {...props()} />);
    expect(await screen.findByText(/^Preliminary\. 12 of 4 companies still have something to review/)).toBeTruthy();
    const kinds = within(screen.getByRole("group", { name: "Kinds of company" }));
    expect(["Pure play", "Growing", "Investing now", "On the market", "Early stage", "Not enough values"].map((n) => kinds.getByRole("button", { name: new RegExp(`^${n}\\d+`) }).textContent?.match(/\d+/)![0]))
      .toEqual(["1", "1", "1", "1", "0", "0"]);
  });

  it("shows one kind on the whole page with a click and all again with a second (AC-72)", async () => {
    show(<ClassificationTab {...props()} />);
    await screen.findByText(/^Preliminary/);
    const table = () => screen.getAllByRole("table")[0];
    expect(within(table()).getAllByRole("rowheader")).toHaveLength(4);
    const growing = screen.getByRole("button", { name: /^Growing1/ });
    fireEvent.click(growing);
    expect(growing.getAttribute("aria-pressed")).toBe("true");
    expect(within(table()).getAllByRole("rowheader").map((c) => c.textContent)).toEqual(["Company B"]);
    fireEvent.click(growing);
    expect(within(table()).getAllByRole("rowheader")).toHaveLength(4);
  });

  it("moves a company at once when a limit is set (AC-73)", async () => {
    answers[`PUT ${T}/classification/limits`] = (body: { pure_play: number; growing: number }) => {
      answers[`GET ${T}/classification`] = classification({ limits: body, companies: classification().companies.map((c) => (c.company_id === "A" ? company("A", "investing", "capex", { revenue_share: 62 }) : c)) });
      return answers[`GET ${T}/classification`];
    };
    show(<ClassificationTab {...props()} />);
    fireEvent.change(await screen.findByLabelText("Limit for Pure play: share of revenue"), { target: { value: "70" } });
    await waitFor(() => expect(calls).toEqual([{ what: `PUT ${T}/classification/limits`, body: { pure_play: 70, growing: 10 } }]));
    await waitFor(() => expect(screen.getByRole("button", { name: /^Pure play0/ })).toBeTruthy());
    expect(screen.getByRole("button", { name: /^Investing now2/ })).toBeTruthy();
  });

  it("does not save a limit outside its range", async () => {
    show(<ClassificationTab {...props()} />);
    fireEvent.change(await screen.findByLabelText("Limit for Pure play: share of revenue"), { target: { value: "150" } });
    expect(calls).toEqual([]);
  });

  it("says Final when everything is reviewed (AC-74)", async () => {
    answers[`GET ${T}/classification`] = classification({ preliminary: 0 });
    show(<ClassificationTab {...props()} />);
    expect(await screen.findByText("Every value behind this page is reviewed.", { exact: false })).toBeTruthy();
    expect(screen.queryByText(/^Preliminary/)).toBeNull();
  });

  it("shows the limits as text for a submitted list (AC-75)", async () => {
    show(<ClassificationTab {...props("in_review")} />);
    await screen.findByText(/^Preliminary/);
    expect(screen.queryByLabelText("Limit for Pure play: share of revenue")).toBeNull();
    expect(screen.getByText("50 %")).toBeTruthy();
  });

  it("opens a company with its kind, reason and the values behind it", async () => {
    show(<ClassificationTab {...props()} />);
    fireEvent.click(await screen.findByRole("button", { name: "Company A" }));
    expect(await screen.findByText("Reason of A.")).toBeTruthy();
    expect(screen.getByText("“It says 62.”")).toBeTruthy();
    expect(screen.getByText(/1 value still waits for a decision/)).toBeTruthy();
  });

  it("gives every band a text for a screen reader (AC-77)", async () => {
    show(<ClassificationTab {...props()} />);
    await screen.findByText(/^Preliminary/);
    expect(screen.getByText("Makes it, Pure play: 1 company")).toBeTruthy();
    expect(screen.getByText("Growing, decided by revenue: 1 company")).toBeTruthy();
  });

  it("says when no company states a share of revenue or CapEx", async () => {
    answers[`GET ${T}/classification`] = classification({ companies: [company("D", "market", "stage")], stated: {} });
    show(<ClassificationTab {...props()} />);
    expect(await screen.findByText("No company of this list states a share of revenue or CapEx for this business.")).toBeTruthy();
  });
});

describe("the flow from role to stage", () => {
  it("counts companies for each role, kind and deciding value", () => {
    const { columns, bands } = flowOf(classification().companies);
    expect(columns.map((c) => c.map((n) => `${n.name} ${n.count}`))).toEqual([
      ["Makes it 2", "Runs it 1", "Develops it 1"], ["Pure play 1", "Growing 1", "Investing now 1", "On the market 1"], ["Revenue 2", "CapEx 1", "Stage 1"],
    ]);
    expect(bands.filter((b) => b.to.startsWith("kind:")).reduce((a, b) => a + b.count, 0)).toBe(4);
  });
});
