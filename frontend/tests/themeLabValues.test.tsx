// Theme Lab, Search & Results (spec theme-lab-values, slice 3): the switch on Search, the values line on Run, the values in Review.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { HashRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { ReviewTab } from "../src/pages/theme-lab/ReviewTab";
import { Reading } from "../src/pages/theme-lab/search/Reading";
import { StartRunDialog } from "../src/pages/theme-lab/search/StartRunDialog";
import { valueCallsText, valuesPerActivity } from "../src/pages/theme-lab/search/stages";
import { ValuesRun } from "../src/pages/theme-lab/run/ValuesRun";
import { ValuesTab } from "../src/pages/theme-lab/values/ValuesTab";
import type { ThemeValues, ValueRow } from "../src/pages/theme-lab/values/valuesApi";
import { againText, canDecideValue, missingText, needsValue, nextValue, touchedValue, valueDecisionWord, valueKey, valueProposal, valueWord, readWith } from "../src/pages/theme-lab/values/valuesLogic";
import { Preliminary } from "../src/pages/theme-lab/FoundBy";
import { TABS } from "../src/pages/theme-lab/tabs";
import { openLines } from "../src/pages/theme-lab/reviewWords";
import { useClear } from "../src/pages/theme-lab/reviewApi";
import { useRunView, type ThemeCompanies, type ThemeState } from "../src/pages/theme-builder/themeApi";
import { PanelHost } from "./PanelHost";

const T = "/api/theme-builder/themes/t1/1";
const row = (company_id: string, name: string, field_id: string, over: Partial<ValueRow> = {}): ValueRow => ({
  company_id, name, field_id, status: "clear", value: 62, text: "62", unit: "%", period: "2025", quote: "62 % of our revenue.", title: "Annual report", page: 7, url: null, confidence: 0.9,
  reasons: [], decision: null, approved_by: null, approved_at: null, ...over,
}) as ValueRow;
const FIELDS = [
  { field_id: "f_cap", key: "capacity", name: "Capacity", activity_id: "a1", activity: "Makers", type: "number", unit: "MW" },
  { field_id: "f_rev", key: "revenue_pct", name: "Revenue share", activity_id: "a1", activity: "Makers", type: "percentage", unit: "%" },
  { field_id: "f_step", key: "milestone", name: "Milestone", activity_id: "a1", activity: "Makers", type: "enum", unit: null, allowed_values: ["pilot", "series production"] },
  { field_id: "f_ok", key: "stage_commercial", name: "On the market", activity_id: null, activity: null, type: "boolean", unit: null },
];
const CAP = row("NEL", "Nel ASA", "f_cap", { status: "doubtful", value: 500, text: "500 MW planned", unit: "MW", period: null, reasons: ["The quote was not found in the report."], confidence: 0.4 });
const REJECTED = row("NEL", "Nel ASA", "f_cap", { status: "not_stated", value: null, text: null, unit: "MW", period: null, reasons: [], decision: { state: "rejected", by: "Ana", at: "t", note: null, value: 500 } });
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
let refuse: string | null; // what the server says to every change
beforeEach(() => {
  refuse = null;
  calls = [];
  answers = { [`GET ${T}/ratings`]: [], [`GET ${T}/clear`]: [], [`GET ${T}/run`]: { rows: [], earlier: [] }, [`GET ${T}/stages`]: null, [`GET ${T}/values`]: view([CAP, REV]) };
  setMe({ user_id: "ana", display_name: "Ana", role: "analyst" } as never);
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(new URL(String(input), "http://localhost:8000"), init);
    const what = `${request.method} ${new URL(request.url).pathname}`;
    const text = request.method === "GET" ? "" : await request.text();
    if (request.method !== "GET") calls.push({ what, body: text.startsWith("{") || text.startsWith("[") ? JSON.parse(text) : undefined });
    if (refuse && request.method !== "GET") return Response.json({ detail: refuse }, { status: 422 });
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
  it("says yes or no, groups long numbers, and keeps what ARP proposed for a rejected value", () => {
    expect(valueProposal(row("A", "A", "f_ok", { value: true, text: "True", unit: null, period: null }))).toBe("Yes");
    expect([valueWord(1234567.5, "EUR"), valueWord(2027, null), valueWord(0, "%"), valueWord(null, "MW")]).toEqual(["1,234,567.5 EUR", "2027", "0 %", ""]);
    expect(valueProposal(REJECTED)).toBe("500 MW");
    expect(valueProposal({ ...REJECTED, period: "2025", decision: null })).toBe(""); // nothing stated: no lone unit or period
    expect([canDecideValue(REJECTED), canDecideValue({ ...REJECTED, decision: null })]).toEqual([true, false]);
  });
  it("knows which values need a person and which were touched", () => {
    const decided = row("B", "B", "f_cap", { status: "doubtful", decision: { state: "approved", by: "ana", at: "t", note: null, value: 1 } });
    const corrected = row("C", "C", "f_cap", { decision: { state: "corrected", by: "ana", at: "t", note: null, value: 1 } });
    expect([CAP, decided, REV, corrected].map(needsValue)).toEqual([true, false, false, false]);
    expect([CAP, decided, REV, corrected].map(touchedValue)).toEqual([true, true, false, true]);
    expect([valueDecisionWord(CAP), valueDecisionWord(decided), valueDecisionWord(corrected), valueDecisionWord(REV)]).toEqual(["Awaiting review", "Approved", "Changed", null]);
  });
  it("goes to the next value that needs a person, not to the one just decided", () => {
    const other = row("B", "B", "f_cap", { status: "doubtful" });
    expect(nextValue([CAP, REV, other], valueKey(CAP))).toBe(valueKey(other));
    expect(nextValue([CAP, REV], valueKey(CAP))).toBeUndefined();
    const before = row("Z", "Z", "f_cap", { status: "doubtful" });
    expect(nextValue([before, CAP, other], valueKey(CAP))).toBe(valueKey(other)); // the one below first, not the first of the list
    expect(nextValue([before, CAP], valueKey(CAP))).toBe(valueKey(before));
  });
  it("counts the values of an activity with the ones that belong to every activity", () => {
    expect(valuesPerActivity(FIELDS)).toBe(4);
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
    expect(screen.getByText("4 values for each activity a company is in. Schema version 1.")).toBeTruthy();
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
  it("does not say that the schema is not approved while the values are loading", () => {
    reading(true, undefined);
    expect(screen.queryByText("The schema is not approved yet.")).toBeNull();
    expect(screen.getByRole("switch", { name: "Read the values of the schema" }).getAttribute("aria-checked")).toBe("true");
    expect(screen.getByText("Up to 2,253 model calls, and about 26 more for each activity a company is in.")).toBeTruthy();
  });
  it("adds what the values cost in Start run, for the companies in the theme only", () => {
    const ids = [...Array(100)].map((_, i) => `C${i}`);
    const plan = { scopes: { to_read: ids, all: ids, failed: [] }, calls_per_company: 6, cost_per_company_usd: 0.05, cost_limit_usd: null, schema_version: 1 } as never;
    const dialog = (values: ThemeValues) => shell(<StartRunDialog list={{ ...list, search: "wide", rows: [], left_out: [] } as unknown as ThemeCompanies} scope={{ ...(scope(true) as object), links: null, link_types: true } as never} plan={plan} coverage={undefined} ratings={[]} disabled={false} pending={false} error={null}
      values={values} onChange={vi.fn()} onStart={vi.fn()} onApply={vi.fn()} onClose={vi.fn()} />);
    dialog(view([], { state: "running" }));
    expect(screen.getByText(/^Expected cost:/).textContent).toBe("Expected cost: about 5.00 USD without the values");
    expect(screen.getByText("Up to 600 model calls, and about 26 more for each activity a company is in")).toBeTruthy();
    cleanup();
    dialog(view([CAP, REV, row("B", "B", "f_rev")])); // 0.30 USD for each company, and 2 of them are in the theme
    expect(screen.getByText(/^Expected cost:/).textContent).toBe("Expected cost: about 5.60 USD");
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

describe("Run, the ends of a reading", () => {
  const ref = { taxonomyId: "t1", version: 1 };
  const line = (state: string) => ({ state, done: 4, total: 4, cost_usd: 1.2 }) as never;
  it("asks for a new limit before it continues a reading that reached its limit", async () => {
    answers[`GET ${T}/values`] = view([], { state: "stopped", reason: "cost", cost_limit_usd: 1 });
    shell(<ValuesRun theme={ref} line={line("stopped")} editable />);
    await waitFor(() => { fireEvent.click(screen.getByRole("button", { name: "Continue" })); expect(screen.getByLabelText("Cost limit in USD")).toBeTruthy(); });
    calls = [];
    fireEvent.change(screen.getByLabelText("Cost limit in USD"), { target: { value: "9" } });
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(await sent(`POST ${T}/values/continue`)).toEqual({ cost_limit_usd: 9 });
  });
  it("says why it offers to read values after a finished reading", async () => {
    answers[`GET ${T}/values`] = view([], { missing: 2 });
    shell(<ValuesRun theme={ref} line={line("finished")} editable />);
    expect(await screen.findByText("The values of 2 companies are not read yet.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Read the values" })).toBeTruthy();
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
  it("shows the original of a value next to its decision, not the read text", async () => {
    answers[`GET ${T}/values`] = view([{ ...CAP, quote: "500 MW planned", title: "Annual report", page: 4, url: "/api/documents/NEL/annual_report/r.pdf/raw" }]);
    shell(<ReviewTab theme={theme({ values_open: 1 })} />);
    fireEvent.click(await screen.findByRole("button", { name: /Nel ASA/ }));
    expect((await screen.findByRole("button", { name: "Original" })).getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByText("Annual report, page 4")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Passage" }));
    expect(screen.getByText("“500 MW planned”")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Approve A" })).toBeTruthy();
  });
  it("overrides a value with the key E, and a toast takes it back", async () => {
    shell(<ReviewTab theme={theme({ values_open: 1 })} />);
    fireEvent.click(await screen.findByRole("button", { name: /Nel ASA/ }));
    expect(await screen.findByText("The quote was not found in the report.")).toBeTruthy();
    fireEvent.keyDown(document, { key: "e" });
    fireEvent.change(await screen.findByLabelText("Value"), { target: { value: "450" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await sent(`PUT ${T}/values/NEL/f_cap`)).toEqual({ decision: "correct", value: 450, note: null });
    const toast = (await screen.findByText("Changed Nel ASA: Capacity.")).closest(".toast") as HTMLElement;
    fireEvent.click(within(toast).getByRole("button", { name: /Undo/ }));
    await waitFor(() => expect(calls.filter((c) => c.what === `PUT ${T}/values/NEL/f_cap`).map((c) => (c.body as { decision: unknown }).decision)).toEqual(["correct", null]));
  });
  it("rejects a value, and shows the decision under All", async () => {
    shell(<ReviewTab theme={theme({ values_open: 1 })} />);
    fireEvent.click(await screen.findByRole("button", { name: /Nel ASA/ }));
    answers[`GET ${T}/values`] = view([REJECTED, REV]); // what the page reads again after the click
    fireEvent.click(await screen.findByRole("button", { name: "Reject R" }));
    expect(await sent(`PUT ${T}/values/NEL/f_cap`)).toEqual({ decision: "reject", note: null });
    fireEvent.click(await screen.findByRole("button", { name: /^All/ }));
    const line = await screen.findByRole("row", { name: /Nel ASA/ });
    expect(await within(line).findByText("Rejected")).toBeTruthy();
    expect(within(line).getByText("500 MW")).toBeTruthy(); // what ARP proposed stays readable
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
    fireEvent.click((await screen.findAllByRole("button", { name: "Read the values" })).at(-1)!);
    expect(await sent(`POST ${T}/values/run`)).toEqual({ cost_limit_usd: null });
  });
  it("asks for the cost limit before it reads, starting with the limit of the profile (the same as on the tab Run)", async () => {
    answers[`GET ${T}/extraction-profile`] = { label: "Quick", settings: { cost_limit_usd: 25 } };
    answers[`GET ${T}/values`] = view([REV], { missing: 1 });
    shell(<ReviewTab theme={theme()} />);
    fireEvent.click(await screen.findByRole("button", { name: "Read the values" }));
    await waitFor(() => expect((screen.getByLabelText("Cost limit in USD") as HTMLInputElement).value).toBe("25"));
    expect(calls.some((c) => c.what === `POST ${T}/values/run`)).toBe(false);
    fireEvent.click(screen.getAllByRole("button", { name: "Read the values" }).at(-1)!);
    expect(await sent(`POST ${T}/values/run`)).toEqual({ cost_limit_usd: 25 });
  });
  it("offers no second reading while one goes, and says when the values cannot be shown", async () => {
    answers[`GET ${T}/values`] = view([REV], { state: "running", missing: 1 });
    shell(<ReviewTab theme={theme()} />);
    await screen.findByRole("button", { name: "Values 0" });
    expect(screen.queryByRole("button", { name: "Read the values" })).toBeNull();
    cleanup();
    delete answers[`GET ${T}/values`];
    shell(<ReviewTab theme={theme({ values_open: 1 })} />);
    expect(await screen.findByText(/no answer for GET .*values/, undefined, { timeout: 8000 })).toBeTruthy();
  }, 15_000);
  it("approves only the clear values that nobody has approved yet", async () => {
    answers[`GET ${T}/clear`] = [group([item({ approved_by: "Ben", approved_at: "2026-12-31T08:00:00Z" }), item({ field_id: "f_ok" })])];
    shell(<ReviewTab theme={theme({ clear_open: 1 })} />);
    fireEvent.click(await screen.findByRole("button", { name: "Approve all 1" }));
    expect(await sent(`PUT ${T}/clear`)).toEqual({ values: [["NEL", "f_ok"]], approved: true });
  });
  it("leaves the page as it was when no value was read", async () => {
    answers[`GET ${T}/values`] = view([], { state: "off", schema_version: null, fields: [] });
    shell(<ReviewTab theme={theme()} />);
    expect(await screen.findByRole("heading", { name: "Nothing left to review" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Values/ })).toBeNull();
    expect(screen.queryByText("Is the value right?")).toBeNull();
  });
  const A = row("A", "Alfa", "f_cap", { ...CAP, company_id: "A", name: "Alfa" });
  const B = row("B", "Bravo", "f_cap", { ...CAP, company_id: "B", name: "Bravo" });
  const company = (over: object = {}) => ({ company_id: "C", name: "Charlie", rating: "Low", confidence: 0.5, decision: "open", correction: null, kept: null, proposed: "Low", evidence: [], report: null, not_read: null, decided_by: null, note: null, reason: "", ...over });
  const panel = () => screen.queryByRole("complementary", { name: "Context" })?.querySelector("h2")?.textContent;

  it("goes with the arrows through companies and values, and from the last company to the first open value and back", async () => {
    answers[`GET ${T}/ratings`] = [company()];
    answers[`GET ${T}/values`] = view([A, B]);
    shell(<ReviewTab theme={theme({ points_open: 1, values_open: 2 })} />);
    fireEvent.click(await screen.findByRole("button", { name: "Charlie" }));
    fireEvent.keyDown(document, { key: "ArrowDown" });
    expect(panel()).toBe("Alfa: Capacity");
    fireEvent.keyDown(document, { key: "ArrowDown" });
    expect(panel()).toBe("Bravo: Capacity");
    fireEvent.keyDown(document, { key: "ArrowUp" });
    fireEvent.keyDown(document, { key: "ArrowUp" });
    expect(panel()).toBe("Charlie");
    fireEvent.keyDown(document, { key: "a" });
    await waitFor(() => expect(panel()).toBe("Alfa: Capacity"));
    cleanup();
    answers[`GET ${T}/values`] = view([A]);
    shell(<ReviewTab theme={theme({ points_open: 1, values_open: 1 })} />);
    fireEvent.click(await screen.findByRole("button", { name: /Alfa/ }));
    fireEvent.keyDown(document, { key: "r" });
    await waitFor(() => expect(panel()).toBe("Charlie"));
  });
  it("decides the selected companies and values together, and leaves an overridden value as it is", async () => {
    const corrected = { ...B, status: "clear", value: 450, decision: { state: "corrected", by: "Ana", at: "t", note: null, value: 450 } } as ValueRow;
    answers[`GET ${T}/ratings`] = [company()];
    answers[`GET ${T}/values`] = view([A, corrected]);
    shell(<ReviewTab theme={theme({ points_open: 1, values_open: 1 })} />);
    fireEvent.click(await screen.findByRole("button", { name: /^All/ }));
    for (const name of ["Select Charlie", "Select Alfa: Capacity", "Select Bravo: Capacity"]) fireEvent.click(await screen.findByRole("checkbox", { name }));
    fireEvent.click(screen.getByRole("button", { name: "Approve 3" }));
    expect(await screen.findByText("1 value was changed and stays so.")).toBeTruthy();
    expect(calls.map((c) => c.what)).toEqual([`POST ${T}/companies/C/assignment`, `PUT ${T}/values/A/f_cap`]);
  });
  it("shows the number a person put in, in the list and in the panel", async () => {
    answers[`GET ${T}/values`] = view([{ ...A, status: "clear", value: 450, decision: { state: "corrected", by: "Ana", at: "t", note: null, value: 450 } }]);
    shell(<ReviewTab theme={theme()} />);
    fireEvent.click(await screen.findByRole("button", { name: /^All/ }));
    expect(within(await screen.findByRole("row", { name: /Alfa/ })).getByText("450 MW")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Alfa/ }));
    expect(screen.getByText("Changed by Ana, to 450 MW.")).toBeTruthy();
  });
  it("offers the answers of a value that is a choice", async () => {
    answers[`GET ${T}/values`] = view([row("A", "Alfa", "f_step", { status: "doubtful", value: "pilot", text: "a first pilot", unit: null })]);
    shell(<ReviewTab theme={theme({ values_open: 1 })} />);
    fireEvent.click(await screen.findByRole("button", { name: /Alfa/ }));
    fireEvent.keyDown(document, { key: "e" });
    const field = await screen.findByLabelText("Value") as HTMLSelectElement;
    expect([field.tagName, field.value, ...[...field.options].map((o) => o.text)]).toEqual(["SELECT", "pilot", "Choose", "pilot", "series production"]);
    fireEvent.change(field, { target: { value: "series production" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await sent(`PUT ${T}/values/A/f_step`)).toEqual({ decision: "correct", value: "series production", note: null });
  });
  it("does not say that nothing is left while a value waits, however long the list of companies is", async () => {
    answers[`GET ${T}/ratings`] = [...Array(12)].map((_, i) => company({ company_id: `C${i}`, name: `Company ${i}`, decision: null, rating: "High" }));
    answers[`GET ${T}/values`] = view([A]);
    shell(<ReviewTab theme={theme()} />); // the theme was read before the value came in
    expect(await screen.findByRole("heading", { name: "1 needs your decision" })).toBeTruthy();
    expect((screen.getByRole("button", { name: "Next: Result" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.queryByText("Nothing needs a decision.")).toBeNull();
    expect(screen.queryByRole("table", { name: "What you decided" })).toBeNull();
    expect(screen.getByRole("button", { name: "All 13" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Values 1" }));
    expect(screen.queryByText("Nothing here.")).toBeNull();
  });
  it("takes the refusal of one value away when another one is picked", async () => {
    answers[`GET ${T}/values`] = view([A, B]);
    shell(<ReviewTab theme={theme({ values_open: 2 })} />);
    fireEvent.click(await screen.findByRole("button", { name: /Alfa/ }));
    refuse = "This value has to be at most 100.";
    fireEvent.keyDown(document, { key: "a" });
    expect((await screen.findAllByText(/at most 100/)).length).toBe(1); // in the panel only
    fireEvent.click(screen.getByRole("button", { name: /Bravo/ }));
    expect(screen.queryByText(/at most 100/)).toBeNull();
  });
  it("lets nobody decide while the list waits for approval", async () => {
    shell(<ReviewTab theme={theme({ values_open: 0 }, "in_review")} />);
    fireEvent.click(await screen.findByRole("button", { name: /^Values/ }));
    fireEvent.click(await screen.findByRole("button", { name: /Nel ASA/ }));
    expect(screen.queryByRole("button", { name: "Approve A" })).toBeNull();
    expect(screen.queryByRole("checkbox")).toBeNull();
  });
});

describe("the other tabs", () => {
  it("say that a value is open: the number on Review, Delivery and Result", () => {
    const now = theme({ points_open: 1, values_open: 2, clear_open: 3 });
    expect(TABS.find((t) => t.id === "review")!.useBadge!(now)).toBe(3);
    expect(openLines(theme({ values_open: 2 }), 0)).toEqual([{ text: "2 values to decide", tab: "review" }]);
    shell(<Preliminary theme={now} />);
    expect(screen.getByRole("status").textContent).toBe("Preliminary. 1 point, 2 values and 3 clear results are open. Go to Review");
    cleanup();
    shell(<Preliminary theme={theme({ values_open: 1 })} />);
    expect(screen.getByRole("status").textContent).toBe("Preliminary. 1 value is open. Go to Review");
  });
});

describe("the page follows the reading of the values", () => {
  const ref = { taxonomyId: "t1", version: 1 };
  const run = (state: string, values: string) => ({ run_id: "r1", state, rows: [], earlier: [], values: { state: values, done: 1, total: 4, cost_usd: 0.1 } });
  function Page() {
    const now = useRunView(ref).data;
    const clear = useClear(ref).data;
    return <p>{`${now?.values?.state}, ${clear?.length ?? 0} groups`}</p>;
  }
  beforeEach(() => { vi.useFakeTimers({ shouldAdvanceTime: true }); });
  afterEach(() => vi.useRealTimers());

  it("sees that the reading has started after the run, and reads the rest again when it ends", async () => {
    answers[`GET ${T}/run`] = run("finished", "not_started");
    shell(<Page />);
    await screen.findByText("not_started, 0 groups");
    answers[`GET ${T}/run`] = run("finished", "running"); // the job starts it a moment after the run
    await vi.advanceTimersByTimeAsync(15_000);
    await screen.findByText("running, 0 groups");
    answers[`GET ${T}/run`] = run("finished", "finished");
    answers[`GET ${T}/clear`] = [group];
    await vi.advanceTimersByTimeAsync(3_000);
    await screen.findByText("finished, 1 groups");
  });
});
const group = { group: "values", items: [] };


describe("the Extraction Profile on Search and Run (spec theme-lab-extraction-profile, slice 2)", () => {
  const ref = { taxonomyId: "t1", version: 1 };
  const profile = { label: "Quick", settings: { mode: "cheap", batch_size: 8, send_below_score: 0.5 } } as never;
  const list = { value_calls_per_activity: 26, reported_revenue_default: false, models: undefined } as unknown as ThemeCompanies;
  const scope = { passages: 12, whole_report: false, models: "normal", small_models: false, company_reading: true, schema_values: true } as never;

  it("names the profile under the values of the schema, opens its window by Change, and says the models are for finding companies (AC-21)", () => {
    const open = vi.fn();
    shell(<Reading list={list} scope={scope} disabled={false} calls={10} lastRun={undefined} values={view([])} profile={profile} onChange={vi.fn()} onSchema={vi.fn()} onProfile={open} />);
    expect(screen.getByText("For finding companies.")).toBeTruthy();
    expect(screen.getByText(/^Extraction Profile: Quick/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Change the Extraction Profile" }));
    expect(open).toHaveBeenCalled();
  });
  it("names it in the dialog Start run, only while the values are read", () => {
    const plan = { scopes: { to_read: ["A"], all: ["A"], failed: [] }, calls_per_company: 6, cost_per_company_usd: 0.05, cost_limit_usd: null, schema_version: 1 } as never;
    const dialog = (on: boolean) => shell(<StartRunDialog list={{ ...list, search: "wide", rows: [], left_out: [] } as unknown as ThemeCompanies} scope={{ ...(scope as object), schema_values: on, links: null, link_types: true } as never} plan={plan} coverage={undefined} ratings={[]}
      disabled={false} pending={false} error={null} values={view([])} profile={profile} onChange={vi.fn()} onStart={vi.fn()} onApply={vi.fn()} onClose={vi.fn()} />);
    dialog(true);
    expect(screen.getByText(/Extraction Profile Quick/)).toBeTruthy();
    cleanup();
    dialog(false);
    expect(screen.queryByText(/Extraction Profile Quick/)).toBeNull();
  });
  it("says what the values were read with, in the words of the page", () => {
    expect(readWith({ profiles: ["Standard"], read_at: "2026-12-31T08:00:00Z" })).toBe("Read with Standard on 31 Dec 2026");
    expect(readWith({ profiles: ["Standard", "Quick"], read_at: "2026-12-31T08:00:00Z" })).toBe("Read with 2 profiles");
    expect(readWith({ profiles: [], read_at: null })).toBe("");
    expect(readWith({ profiles: ["Quick"], read_at: null })).toBe("Read with Quick");
    const decided = { state: "approved", by: "a", at: "t", note: null, value: 1 };
    expect(againText(view([row("A", "A", "f_cap", { decision: decided }), row("B", "B", "f_cap"), row("B", "B", "f_rev")]))).toBe(
      "The values of 2 companies are read again. That costs about as much as the last reading: 1.20 USD. 1 decision on values is lost and has to be made again.");
    expect(againText(view([row("A", "A", "f_cap")], { cost_usd: null }))).toBe("The values of 1 company is read again.");
  });
  it("reads everything again after a question that says what it costs and loses, when the profile has changed (AC-22)", async () => {
    const decided = { state: "approved", by: "a", at: "t", note: null, value: 1 };
    answers[`GET ${T}/values`] = view([row("A", "A", "f_cap", { decision: decided }), row("B", "B", "f_cap")], { profiles: ["Standard"], profile_changed: true, read_at: "2026-12-31T08:00:00Z" } as never);
    shell(<ValuesRun theme={ref} line={{ state: "finished", done: 2, total: 2, cost_usd: 1.2 } as never} editable />);
    expect(await screen.findByText("Read with Standard on 31 Dec 2026")).toBeTruthy();
    expect(screen.getByText(/The profile has changed since\./)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Read all again" }));
    const question = within(await screen.findByRole("alertdialog", { name: "Read all again?" }));
    expect(question.getByText("The values of 2 companies are read again. That costs about as much as the last reading: 1.20 USD. 1 decision on values is lost and has to be made again.")).toBeTruthy();
    fireEvent.click(question.getByRole("button", { name: "Read all again" }));
    expect(await sent(`POST ${T}/values/run`)).toEqual({ cost_limit_usd: null, again: true });
  });
  it("shows the same line and the same question on the tab Values (AC-22)", async () => {
    answers[`GET ${T}/values`] = view([row("A", "A", "f_cap"), row("B", "B", "f_cap")], { profiles: ["Standard"], profile_changed: true, read_at: "2026-12-31T08:00:00Z" } as never);
    shell(<ValuesTab theme={theme()} onSendUniverse={vi.fn()} />);
    expect(await screen.findByText("Read with Standard on 31 Dec 2026")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Read all again" }));
    const question = within(await screen.findByRole("alertdialog", { name: "Read all again?" }));
    expect(question.getByText(/The values of 2 companies are read again\./)).toBeTruthy();
    fireEvent.click(question.getByRole("button", { name: "Read all again" }));
    expect(await sent(`POST ${T}/values/run`)).toEqual({ cost_limit_usd: null, again: true });
  });
  const changed = (over: object = {}) => view([row("A", "A", "f_cap"), row("B", "B", "f_cap")], { profiles: ["Standard"], profile_changed: true, read_at: "2026-12-31T08:00:00Z", ...over } as never);
  const finished = { state: "finished", done: 2, total: 2, cost_usd: 1.2 } as never;
  it("names the limit of the profile in the question, and says why the server does not read again", async () => {
    answers[`GET ${T}/extraction-profile`] = { ...(profile as object), settings: { cost_limit_usd: 25 } };
    answers[`GET ${T}/values`] = changed();
    answers[`POST ${T}/values/run`] = undefined;
    shell(<ValuesRun theme={ref} line={finished} editable />);
    fireEvent.click(await screen.findByRole("button", { name: "Read all again" }));
    const question = within(await screen.findByRole("alertdialog", { name: "Read all again?" }));
    expect(await question.findByText("It stops at 25 USD, the limit of the profile.")).toBeTruthy();
    fireEvent.click(question.getByRole("button", { name: "Read all again" }));
    expect(await screen.findByText(/^no answer for POST/)).toBeTruthy();
  });
  it("works the cost out per company when the last reading read only some of them", () => {
    expect(againText(changed({ done: 1, cost_usd: 1.2 }))).toBe("The values of 2 companies are read again. That costs about 2.40 USD, going by the last reading: 1 company for 1.20 USD.");
  });
  it("starts the cost limit of a reading by hand with the one of the profile, and an emptied field means none", async () => {
    answers[`GET ${T}/extraction-profile`] = { ...(profile as object), settings: { cost_limit_usd: 25 } };
    answers[`GET ${T}/values`] = view([], { state: "not_started", missing: 2, done: null, total: null });
    shell(<ValuesRun theme={ref} line={{ state: "not_started", done: null, total: null, cost_usd: null } as never} editable />);
    fireEvent.click(await screen.findByRole("button", { name: "Read the values" }));
    await waitFor(() => expect((screen.getByLabelText("Cost limit in USD") as HTMLInputElement).value).toBe("25"));
    fireEvent.change(screen.getByLabelText("Cost limit in USD"), { target: { value: "" } });
    expect(screen.getByText("No limit.")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Cost limit in USD"), { target: { value: "7" } });
    fireEvent.click(screen.getByRole("button", { name: "Read the values" }));
    expect(await sent(`POST ${T}/values/run`)).toEqual({ cost_limit_usd: 7 });
  });
  it("says how many companies still have the values from before after a stop, and offers nothing while it is read", async () => {
    answers[`GET ${T}/values`] = view([row("A", "A", "f_cap"), row("B", "B", "f_cap")], { state: "stopped", old_rows: 1, profile_changed: true } as never);
    shell(<ValuesRun theme={ref} line={{ state: "stopped", done: 1, total: 2, cost_usd: 0.3 } as never} editable />);
    expect(await screen.findByText("1 of 2 companies still have the values from before.")).toBeTruthy();
    cleanup();
    answers[`GET ${T}/values`] = view([row("A", "A", "f_cap")], { state: "running", profile_changed: true } as never);
    shell(<ValuesRun theme={ref} line={{ state: "running", done: 0, total: 1, cost_usd: 0 } as never} editable />);
    await screen.findByText("0 of 1 companies read");
    expect(screen.queryByRole("button", { name: "Read all again" })).toBeNull();
  });
});

describe("warnings on values (spec theme-lab-schema-rules, slice 3)", () => {
  const WORD = "70 % more than the year before (100 to 170).";
  it("puts a warning in grey under a value that needs a person, and says how many clear values have one (AC-39)", async () => {
    answers[`GET ${T}/values`] = view([{ ...CAP, warnings: [WORD] } as ValueRow, REV]);
    answers[`GET ${T}/clear`] = [{ group: "values", items: [
      { company_id: "NEL", name: "Nel ASA", field_id: "f_rev", field: "Revenue share", value: 62, unit: "%", warnings: [WORD], approved_by: null, approved_at: null },
      { company_id: "ITM", name: "ITM Power", field_id: "f_rev", field: "Revenue share", value: 40, unit: "%", warnings: [], approved_by: null, approved_at: null }] }];
    shell(<ReviewTab theme={theme({ values_open: 1, clear_open: 2 })} />);
    const line = await screen.findByRole("row", { name: /Nel ASA/ });
    expect(within(line).getByText(WORD).className).toContain("muted");
    expect(await screen.findByText("2 values, 1 with a warning")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "See them" }));
    expect(screen.getAllByText(WORD)).toHaveLength(2);
    fireEvent.click(within(line).getByRole("button", { name: /Nel ASA/ }));
    expect((await screen.findAllByText(WORD)).length).toBeGreaterThan(2);
  });
  it("puts it in grey under the value in the tab Values and beside its quote, without the dot of a value that waits (AC-39)", async () => {
    answers[`GET ${T}/values`] = view([{ ...REV, warnings: [WORD] } as ValueRow]);
    shell(<ValuesTab theme={theme()} onSendUniverse={vi.fn()} />);
    const cell = (await screen.findByText(WORD)).closest("button")!;
    expect(screen.getByText(WORD).className).toContain("muted");
    expect(screen.queryByRole("img", { name: "Waits for a decision" })).toBeNull();
    fireEvent.click(cell);
    await waitFor(() => expect(screen.getAllByText(WORD)).toHaveLength(2));
  });
  it("says nothing about warnings when no value has one", async () => {
    answers[`GET ${T}/clear`] = [{ group: "values", items: [{ company_id: "NEL", name: "Nel ASA", field_id: "f_rev", field: "Revenue share", value: 62, unit: "%", approved_by: null, approved_at: null }] }];
    shell(<ReviewTab theme={theme({ clear_open: 1 })} />);
    await screen.findByText("Values with a proven quote: 1");
    expect(screen.queryByText(/with a warning/)).toBeNull();
  });
});
