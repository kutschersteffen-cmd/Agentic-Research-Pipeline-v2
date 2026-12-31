// Theme Lab, Search & Results (spec theme-lab-values, slice 3): the switch on Search, the values line on Run, the values in Review.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { HashRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { ReviewTab } from "../src/pages/theme-lab/ReviewTab";
import { Reading } from "../src/pages/theme-lab/search/Reading";
import { valueCallsText, valuesPerActivity } from "../src/pages/theme-lab/search/stages";
import { ValuesRun } from "../src/pages/theme-lab/run/ValuesRun";
import type { ThemeValues, ValueRow } from "../src/pages/theme-lab/values/valuesApi";
import { missingText, needsValue, nextValue, touchedValue, valueDecisionWord, valueKey, valueProposal } from "../src/pages/theme-lab/values/valuesLogic";
import type { ThemeCompanies, ThemeState } from "../src/pages/theme-builder/themeApi";
import { PanelHost } from "./PanelHost";

const T = "/api/theme-builder/themes/t1/1";
const row = (company_id: string, name: string, field_id: string, over: Partial<ValueRow> = {}): ValueRow => ({
  company_id, name, field_id, status: "clear", value: 62, text: "62", unit: "%", period: "2025", quote: "62 % of our revenue.", title: "Annual report", page: 7, url: null, confidence: 0.9,
  reasons: [], decision: null, approved_by: null, approved_at: null, ...over,
}) as ValueRow;
const FIELDS = [
  { field_id: "f_cap", key: "capacity", name: "Capacity", activity_id: "a1", activity: "Makers", type: "number", unit: "MW" },
  { field_id: "f_rev", key: "revenue_pct", name: "Revenue share", activity_id: "a1", activity: "Makers", type: "percentage", unit: "%" },
  { field_id: "f_ok", key: "stage_commercial", name: "On the market", activity_id: null, activity: null, type: "boolean", unit: null },
];
const CAP = row("NEL", "Nel ASA", "f_cap", { status: "doubtful", value: 500, text: "500 MW planned", unit: "MW", period: null, reasons: ["The quote was not found in the report."], confidence: 0.4 });
const REV = row("NEL", "Nel ASA", "f_rev");
const view = (rows: ValueRow[], over: Partial<ThemeValues> = {}): ThemeValues => ({
  state: "finished", reason: null, done: 4, total: 4, cost_usd: 1.2, cost_limit_usd: null, missing: 0, schema_version: 1, fields: FIELDS, rows, ...over,
}) as ThemeValues;
const theme = (over: Record<string, unknown> = {}, state = "draft"): ThemeState => ({
  taxonomy_id: "t1", version: 1, name: "Electrolyser makers", status: "approved", run_status: "completed", run_id: "r1",
  ratings: { state, submission: null, rated: 4, unclear: 0, unclear_levels: 0, clear_open: 0, points_open: 0, values_open: 0, submitted_by: null, reason: null, sent_at: null, sent_count: 0, ...over },
}) as unknown as ThemeState;

let answers: Record<string, unknown>;
let calls: { what: string; body: unknown }[];
beforeEach(() => {
  calls = [];
  answers = { [`GET ${T}/ratings`]: [], [`GET ${T}/clear`]: [], [`GET ${T}/run`]: { rows: [], earlier: [] }, [`GET ${T}/stages`]: null, [`GET ${T}/values`]: view([CAP, REV]) };
  setMe({ user_id: "ana", display_name: "Ana", role: "analyst" } as never);
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(new URL(String(input), "http://localhost:8000"), init);
    const what = `${request.method} ${new URL(request.url).pathname}`;
    const text = request.method === "GET" ? "" : await request.text();
    if (request.method !== "GET") calls.push({ what, body: text.startsWith("{") || text.startsWith("[") ? JSON.parse(text) : undefined });
    const value = what in answers ? answers[what] : request.method === "GET" ? undefined : {};
    return value === undefined ? Response.json({ detail: `no answer for ${what}` }, { status: 404 }) : Response.json(value);
  });
});
afterEach(() => { cleanup(); setMe(null); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

const shell = (node: React.ReactNode) => render(<HashRouter><QueryClientProvider client={createQueryClient()}><PanelHost>{node}</PanelHost></QueryClientProvider></HashRouter>);
const sent = (what: string) => waitFor(() => { const call = calls.find((c) => c.what === what); expect(call, `${what} in ${JSON.stringify(calls)}`).toBeTruthy(); return call!.body; });

describe("the words about values", () => {
  it("says what ARP proposes with the text of the report, the unit and the period", () => {
    expect(valueProposal(CAP)).toBe("500 MW planned");
    expect(valueProposal(REV)).toBe("62 % (2025)");
    expect(valueProposal(row("A", "A", "f", { text: null, value: 3, unit: "MW", period: null }))).toBe("3 MW");
  });
  it("knows which values need a person and which were touched", () => {
    const decided = row("B", "B", "f_cap", { status: "doubtful", decision: { state: "approved", by: "ana", at: "t", note: null, value: 1 } });
    const corrected = row("C", "C", "f_cap", { decision: { state: "corrected", by: "ana", at: "t", note: null, value: 1 } });
    expect([CAP, decided, REV, corrected].map(needsValue)).toEqual([true, false, false, false]);
    expect([CAP, decided, REV, corrected].map(touchedValue)).toEqual([true, true, false, true]);
    expect([valueDecisionWord(CAP), valueDecisionWord(decided), valueDecisionWord(corrected), valueDecisionWord(REV)]).toEqual(["Awaiting review", "Approved", "Overridden", null]);
  });
  it("goes to the next value that needs a person, not to the one just decided", () => {
    const other = row("B", "B", "f_cap", { status: "doubtful" });
    expect(nextValue([CAP, REV, other], valueKey(CAP))).toBe(valueKey(other));
    expect(nextValue([CAP, REV], valueKey(CAP))).toBeUndefined();
  });
  it("counts the values of an activity with the ones that belong to every activity", () => {
    expect(valuesPerActivity(FIELDS)).toBe(3);
    expect(valuesPerActivity([])).toBe(0);
    expect(valueCallsText(26)).toBe(", and about 26 more for each activity a company is in");
    expect(valueCallsText(0)).toBe("");
    expect(missingText(1)).toBe("The values of 1 company are not read yet.");
    expect(missingText(3)).toBe("The values of 3 companies are not read yet.");
  });
});

describe("Search, stage 4", () => {
  const list = { value_calls_per_activity: 26, reported_revenue_default: false, models: undefined } as unknown as ThemeCompanies;
  const scope = (on: boolean) => ({ passages: 12, whole_report: false, models: "normal", small_models: false, company_reading: true, schema_values: on }) as never;
  const reading = (on: boolean, values: ThemeValues | undefined, change = vi.fn()) => shell(<Reading list={list} scope={scope(on)} disabled={false} calls={2253} lastRun={undefined} values={values} onChange={change} onSchema={vi.fn()} />);

  it("offers the switch with the schema version, and ends the stage with the extra calls when it is on", () => {
    reading(true, view([]));
    expect(screen.getByText("3 values for each activity a company is in. Schema version 1.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Change" })).toBeTruthy();
    expect(screen.getByText("Up to 2,253 model calls, and about 26 more for each activity a company is in.")).toBeTruthy();
  });
  it("turns the switch on by a click", () => {
    const change = vi.fn();
    reading(false, view([]), change);
    fireEvent.click(screen.getByRole("switch", { name: "Read the values of the schema" }));
    expect(change).toHaveBeenCalledWith({ schema_values: true });
    expect(screen.getByText("Up to 2,253 model calls.")).toBeTruthy();
  });
  it("keeps the switch off, and says why, without a released schema", () => {
    reading(true, view([], { schema_version: null, fields: [] }));
    expect(screen.getByText("The schema is not approved yet.")).toBeTruthy();
    const toggle = screen.getByRole("switch", { name: "Read the values of the schema" });
    expect((toggle as HTMLButtonElement).disabled || toggle.getAttribute("aria-disabled") === "true").toBe(true);
    expect(screen.getByText("Up to 2,253 model calls.")).toBeTruthy();
  });
});

describe("Run, the values line", () => {
  const ref = { taxonomyId: "t1", version: 1 };
  const line = (state: string, over = {}) => ({ state, done: 1, total: 4, cost_usd: 0.3, ...over }) as never;

  it("says how far the values are read and stops them", async () => {
    answers[`GET ${T}/values`] = view([], { state: "running", done: 1, total: 4 });
    shell(<ValuesRun theme={ref} line={line("running")} editable />);
    expect(await screen.findByText("1 of 4 companies read")).toBeTruthy();
    expect(screen.getByText("0.30 USD")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Stop" }));
    await sent(`POST ${T}/values/stop`);
  });
  it("says what is left after the limit and asks for a limit before it reads", async () => {
    answers[`GET ${T}/values`] = view([], { state: "not_started", reason: "limit", missing: 55, done: null, total: null });
    shell(<ValuesRun theme={ref} line={line("not_started", { done: null, total: null, cost_usd: null })} editable />);
    expect(await screen.findByText("The run reached its limit. The values of 55 companies are not read yet.")).toBeTruthy();
    fireEvent.click(await screen.findByRole("button", { name: "Read the values" }));
    fireEvent.change(await screen.findByLabelText("Cost limit in USD"), { target: { value: "5" } });
    fireEvent.click(screen.getByRole("button", { name: "Read the values" }));
    expect(await sent(`POST ${T}/values/run`)).toEqual({ cost_limit_usd: 5 });
  });
  it("continues a stopped reading", async () => {
    answers[`GET ${T}/values`] = view([], { state: "stopped" });
    shell(<ValuesRun theme={ref} line={line("stopped")} editable />);
    fireEvent.click(await screen.findByRole("button", { name: "Continue" }));
    await sent(`POST ${T}/values/continue`);
  });
});

describe("Review, the values", () => {
  const group = (items: object[]) => ({ group: "values", items });
  const item = (over = {}) => ({ company_id: "NEL", name: "Nel ASA", field_id: "f_rev", field: "Revenue share", value: 62, unit: "%", approved_by: null, approved_at: null, ...over });

  it("counts a value that needs you, and lists it under Is the value right?", async () => {
    shell(<ReviewTab theme={theme({ values_open: 1 })} />);
    expect(await screen.findByRole("heading", { name: "1 needs your decision" })).toBeTruthy();
    expect(await screen.findByRole("heading", { name: "Is the value right?" })).toBeTruthy();
    const line = screen.getByRole("row", { name: /Nel ASA/ });
    expect(within(line).getByText("Capacity")).toBeTruthy();
    expect(within(line).getByText("500 MW planned")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Needs you 1" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Values 1" })).toBeTruthy();
    expect((screen.getByRole("button", { name: "Next: Result" }) as HTMLButtonElement).disabled).toBe(true);
  });
  it("overrides a value with the key E, and a toast takes it back", async () => {
    shell(<ReviewTab theme={theme({ values_open: 1 })} />);
    fireEvent.click(await screen.findByRole("button", { name: /Nel ASA/ }));
    expect(await screen.findByText("The quote was not found in the report.")).toBeTruthy();
    fireEvent.keyDown(document, { key: "e" });
    fireEvent.change(await screen.findByLabelText("Value"), { target: { value: "450" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await sent(`PUT ${T}/values/NEL/f_cap`)).toEqual({ decision: "correct", value: 450, note: null });
    const toast = (await screen.findByText("Overridden Nel ASA: Capacity.")).closest(".toast") as HTMLElement;
    fireEvent.click(within(toast).getByRole("button", { name: /Undo/ }));
    await waitFor(() => expect(calls.filter((c) => c.what === `PUT ${T}/values/NEL/f_cap`).map((c) => (c.body as { decision: unknown }).decision)).toEqual(["correct", null]));
  });
  it("rejects a value, and shows the decision under All", async () => {
    shell(<ReviewTab theme={theme({ values_open: 1 })} />);
    fireEvent.click(await screen.findByRole("button", { name: /Nel ASA/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Reject R" }));
    expect(await sent(`PUT ${T}/values/NEL/f_cap`)).toEqual({ decision: "reject", note: null });
    answers[`GET ${T}/values`] = view([row("NEL", "Nel ASA", "f_cap", { status: "not_stated", value: null, text: null, decision: { state: "rejected", by: "Ana", at: "t", note: null, value: null } }), REV]);
    fireEvent.click(await screen.findByRole("button", { name: /^All/ }));
    expect(await screen.findByText("Rejected")).toBeTruthy();
  });
  it("approves all clear values, says who approved, and takes it back", async () => {
    answers[`GET ${T}/clear`] = [group([item(), item({ field_id: "f_ok", field: "On the market", value: true, unit: null })])];
    shell(<ReviewTab theme={theme({ clear_open: 2 })} />);
    expect(await screen.findByText("Values with a proven quote: 2")).toBeTruthy();
    expect(screen.getByText("ARP found the sentence in the report and no rule is broken.")).toBeTruthy();
    answers[`GET ${T}/clear`] = [group([item({ approved_by: "Ana", approved_at: "2026-12-31T09:10:00Z" }), item({ field_id: "f_ok", approved_by: "Ana", approved_at: "2026-12-31T09:10:00Z" })])]; // what the page reads again after the click
    fireEvent.click(screen.getByRole("button", { name: "Approve all 2" }));
    expect(await sent(`PUT ${T}/clear`)).toEqual({ values: [["NEL", "f_rev"], ["NEL", "f_ok"]], approved: true });
    expect(await screen.findByText(/Approved by Ana at/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Undo/ }));
    await waitFor(() => expect(calls.filter((c) => c.what === `PUT ${T}/clear`).map((c) => (c.body as { approved: boolean }).approved)).toEqual([true, false]));
  });
  it("says that values are not read yet and reads them", async () => {
    answers[`GET ${T}/values`] = view([REV], { missing: 1 });
    shell(<ReviewTab theme={theme()} />);
    expect(await screen.findByText("The values of 1 company are not read yet.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Read the values" }));
    expect(await sent(`POST ${T}/values/run`)).toEqual({ cost_limit_usd: null });
  });
  it("leaves the page as it was when no value was read", async () => {
    answers[`GET ${T}/values`] = view([], { state: "off", schema_version: null, fields: [] });
    shell(<ReviewTab theme={theme()} />);
    expect(await screen.findByRole("heading", { name: "Nothing left to review" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Values/ })).toBeNull();
    expect(screen.queryByText("Is the value right?")).toBeNull();
  });
  it("lets nobody decide while the list waits for approval", async () => {
    shell(<ReviewTab theme={theme({ values_open: 0 }, "in_review")} />);
    fireEvent.click(await screen.findByRole("button", { name: /^Values/ }));
    fireEvent.click(await screen.findByRole("button", { name: /Nel ASA/ }));
    expect(screen.queryByRole("button", { name: "Approve A" })).toBeNull();
  });
});
