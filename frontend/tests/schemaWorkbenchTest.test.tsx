// The test and the release of a schema in the Schema Workbench (spec schema-workbench-a, slice 4).
import { FILLED } from "./filledField";
import { holdOn } from "./hold";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../src/api/client";
import { readingText, type Answers } from "../src/features/transition/workbench/testTexts";
import { WorkbenchScreen } from "../src/features/transition/workbench/WorkbenchScreen";
import type { DataPointSchema, FieldDefinition, SchemaRun, TrialCompany } from "../src/types";

let role = "analyst";
vi.mock("../src/lib/reviewer", async (importOriginal) => ({
  ...await importOriginal<typeof import("../src/lib/reviewer")>(),
  useMe: () => ({ user_id: "u", name: "U", role }),
}));
HTMLDialogElement.prototype.showModal = function showModal() { this.setAttribute("open", ""); };

const CHECK = { non_negative: false, sum_tolerance: 0.01, sum_partial: false, cross_source_tolerance: 0.01, prior_change_max: 0.5 };
const field = (id: string, name: string, over: Partial<FieldDefinition> = {}): FieldDefinition => ({
  field_id: id, name, description: name, data_type: "currency_amount", unit: "EUR", extraction_instructions: "Read", required: false,
  source_doc_types: ["annual_report"], seed_keywords: [], version: 1, status: "draft", check_config: CHECK, ...over,
});
const A = field("a", "Total capex");
const B = field("b", "Green capex", { check_config: { ...CHECK, le_of: ["a"] }, document_routing: { sections: ["Investments"] } as never });
const RULE = "Green capex is not larger than Total capex";
const NO_PASSAGE = "No passage in the reports matches this field.";

const nothing = { value: null, unit: null, period_end: null, page: null, document: null, reason: null };
const at = (company_id: string, value: number | null, page = 88, reason: string | null = NO_PASSAGE) =>
  value === null ? { ...nothing, company_id, state: "not_found" as const, reason }
    : { company_id, state: "found" as const, value, unit: "EUR", period_end: "2024-12-31", page, document: "Annual report 2024", reason: null };
const values = (b: number, a: number) => [{ field_id: "b", name: "Green capex", value: b, unit: "EUR", page: 88 }, { field_id: "a", name: "Total capex", value: a, unit: "EUR", page: 12 }];
const outcome = { values: [], answers: [], read_twice: false, first: null, second: null };
const reading = (value: number, page: number) => ({ value, unit: "EUR", page });
const done = (over: Partial<Answers> = {}): Answers => ({
  trial_id: "t1", run_id: "r1", state: "done", found: 5, total: 6,
  companies: ["Alpha", "Beta", "Gamma"].map((name, i) => ({ company_id: `c${i + 1}`, name, state: "done", fields_done: 2, fields_total: 2 })),
  fields: [
    { field_id: "a", name: "Total capex", answers: [at("c1", 10, 12), at("c2", 4, 12), at("c3", 7, 12)] },
    { field_id: "b", name: "Green capex", answers: [at("c1", 5), at("c2", 6), at("c3", null)] },
  ],
  rules: [{
    key: "le_of:a", field_id: "b", sentence: RULE, applies: "after", outcomes: [
      { ...outcome, company_id: "c1", outcome: "kept", values: values(5, 10) }, { ...outcome, company_id: "c2", outcome: "broken", values: values(6, 4) }, { ...outcome, company_id: "c3", outcome: "no_answer" }],
  }],
  ...over,
});
const running = () => done({
  state: "running", found: 1,
  companies: [
    { company_id: "c1", name: "Alpha", state: "done", fields_done: 2, fields_total: 2 }, { company_id: "c2", name: "Beta", state: "reading", fields_done: 1, fields_total: 2 },
    { company_id: "c3", name: "Gamma", state: "waiting", fields_done: 0, fields_total: 2 }, { company_id: "c4", name: "Delta", state: "failed", fields_done: 0, fields_total: 2 }],
  fields: [{ field_id: "a", name: "Total capex", answers: [at("c1", 10), ...["c2", "c3", "c4"].map((company_id) => ({ ...nothing, company_id, state: "pending" as const }))] }], rules: [],
});

const company = (i: number, name: string, ...doc_types: string[]): TrialCompany => ({ company_id: `c${i}`, name, sector: null, doc_types });
const SAMPLE = [company(1, "Alpha", "annual_report"), company(2, "Beta", "annual_report", "sustainability_report"), company(3, "Gamma", "annual_report"), company(4, "Delta", "annual_report")];

let stored: DataPointSchema;
let answers: Answers | null;
let released: { status: number; detail: string } | null; // what the release answers instead of the released schema
let sent: { url: string; body: unknown }[];
let client: QueryClient;
beforeEach(() => {
  role = "analyst";
  stored = { schema_id: "sch_s", name: "Capex plan", description: "Spending.", created_at: "2026-12-22", version: 1, release_flag: false, fields: [A, B] };
  answers = null;
  released = null;
  sent = [];
  vi.spyOn(api, "schemasOverview").mockResolvedValue([{
    schema_id: "sch_s", name: "Capex plan", workspace: "Argus", latest_version: 1, latest_released_version: null, state: "draft", field_count: 2, field_names: [], read_only: false,
  }]);
  vi.spyOn(api, "getSchema").mockImplementation(async () => stored);
  vi.spyOn(api, "trialSample").mockImplementation(async (_id, _v, search) => ({ total: 4, companies: SAMPLE.filter((c) => !search || c.name.toLowerCase().includes(search.toLowerCase())) }));
  vi.spyOn(api, "startTrial").mockImplementation(async () => { answers = running(); return {} as never; });
  vi.spyOn(api, "schemaRuns").mockResolvedValue([]);
  vi.spyOn(api, "checkReport").mockResolvedValue({ reference: null } as never);
  vi.stubGlobal("fetch", vi.fn(async (input: Request | string, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(new URL(input, "http://x"), init);
    const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
    if (request.method === "POST") sent.push({ url: new URL(request.url, "http://x").pathname, body: await request.json().catch(() => null) });
    if (request.url.endsWith("/trial-answers")) return answers ? json(answers) : json({ detail: "No trial run for this version yet." }, 404);
    if (request.url.endsWith("/trials/stop")) { answers = done({ state: "stopped" }); return json(answers); }
    if (request.url.endsWith("/release")) {
      if (released) return json({ detail: released.detail }, released.status);
      stored = { ...stored, release_flag: true };
      return json(stored);
    }
    return json({ drafts: [] });
  }));
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

function At() {
  const path = useLocation().pathname;
  return <><output data-testid="path">{path}</output><WorkbenchScreen params={path.split("/").slice(3).map(decodeURIComponent)} /></>;
}
const open = async (part: string, text: string | RegExp) => {
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[`/transition/workbench/sch_s${part}`]}><At /></MemoryRouter></QueryClientProvider>);
  await screen.findByText(text);
};
const button = (name: string | RegExp) => screen.queryByRole<HTMLButtonElement>("button", { name });
const click = (name: string | RegExp) => fireEvent.click(button(name)!);
const table = (name: string) => within(screen.getByRole("table", { name })).getAllByRole("row").slice(1).map((r) => [...r.children].map((c) => c.textContent));
const cell = (row: number, column: number) => fireEvent.click(within(within(screen.getByRole("table", { name: /Answers|Rules in this test/ })).getAllByRole("row")[row + 1]).getAllByRole("button")[column]);
const details = () => screen.getByRole("region", { name: "Result" }).textContent;
const path = () => screen.getByTestId("path").textContent;

describe("Schema Workbench: test", () => {
  it("proposes three companies, adds and removes one, and starts the test", async () => { // AC-70
    await open("", /^v1 draft/);
    click("Test");
    await screen.findByRole("button", { name: "Remove Alpha" });
    expect(table("Chosen companies")).toEqual([["Alpha", "Annual report"], ["Beta", "Annual report, Sustainability report"], ["Gamma", "Annual report"]]);
    fireEvent.change(screen.getByLabelText("Add a company"), { target: { value: "alp" } });
    await screen.findByText("No other company with reports has this name."); // already chosen
    fireEvent.change(screen.getByLabelText("Add a company"), { target: { value: "delt" } });
    fireEvent.click(await screen.findByRole("button", { name: "Delta" }));
    click("Remove Beta");
    expect(document.activeElement).toBe(screen.getByRole("group", { name: "Companies" })); // the keyboard goes on from there
    click("Run test");
    await screen.findByText("Test is running");
    expect(api.startTrial).toHaveBeenCalledWith("sch_s", 1, ["c1", "c3", "c4"]);
    expect(screen.getByText("Capex plan, 4 companies, 2 fields each")).toBeTruthy();
    expect(table("Progress")).toEqual([["Alpha", "Done, 2 of 2"], ["Beta", "Reading, 1 of 2"], ["Gamma", "Waiting"], ["Delta", "Failed"]]);
  });

  it("shows the answers of the company that was being read when the test was stopped", async () => {
    const stopped = { ...running(), state: "stopped" as const };
    answers = stopped;
    await open("/test", "Capex plan, draft v1. The test was stopped. 1 of 6 found.");
    answers = done({ state: "stopped", found: 3 });
    await screen.findByText("Capex plan, draft v1. The test was stopped. 3 of 6 found.", {}, { timeout: 4000 });
  });

  it("cannot test without a company that has reports", async () => {
    vi.mocked(api.trialSample).mockResolvedValue({ total: 0, companies: [] });
    await open("/test", "No company has reports yet.");
    expect(button("Run test")!.disabled).toBe(true);
    click("Cancel");
    expect(path()).toBe("/transition/workbench/sch_s");
  });

  it("shows the first answers of a running test, and stops it", async () => { // AC-75
    answers = running();
    await open("/test", "Test is running");
    click("Show results");
    expect(table("Answers")).toEqual([["Total capex", "Found", "Pending", "Pending", "Pending"]]);
    expect(screen.getByText("Capex plan, draft v1. The test is still running. 1 of 6 found.")).toBeTruthy();
    expect(button("Run again")).toBeNull();
    click("Progress");
    click("Stop");
    await screen.findByText("Capex plan, draft v1. The test was stopped. 5 of 6 found.");
    expect(sent.map((s) => s.url)).toEqual(["/api/extraction/schemas/sch_s/versions/1/trials/stop"]);
    click("Run again");
    await screen.findByText("Test is running");
    expect(api.startTrial).toHaveBeenCalledWith("sch_s", 1, ["c1", "c2", "c3"]);
  });

  it("opens the answers of a finished test, first the one that is missing", async () => { // AC-69
    answers = done();
    await open("/test", "Capex plan, draft v1. 5 of 6 found.");
    expect(table("Answers")).toEqual([["Total capex", "Found", "Found", "Found"], ["Green capex", "Found", "Found", "Not found"]]);
    expect(details()).toBe(`Green capexGammaAnswerNot foundSearchedAnnual report, sections with “Investments”Why${NO_PASSAGE}What you can doAdd a keyword or a section heading, then run the test again.`);
    cell(0, 0);
    expect(details()).toBe("Total capexAlphaAnswer10 EURPageAnnual report 2024, page 12Period ends2024-12-31");
    cell(1, 1);
    click("Change the field");
    expect(path()).toBe("/transition/workbench/sch_s");
    expect((await screen.findByLabelText<HTMLInputElement>("Field name")).value).toBe("Green capex");
    click("Cancel");
    click("Rules"); // the hand-over counts once
    await screen.findByRole("button", { name: "New rule" });
    expect(button("Save")).toBeNull();
  });

  it("shows which rule was broken, with both values, and opens it", async () => { // AC-73
    answers = done();
    await open("/test", /5 of 6 found/);
    click("Rules in this test");
    expect(screen.getByText("Capex plan, draft v1. 1 rule broken.")).toBeTruthy();
    expect(table("Rules in this test")).toEqual([[RULE, "Kept", "Broken", "No answer"]]);
    expect(details()).toContain(`${RULE}BetaResultBrokenGreen capex6 EUR, page 88Total capex4 EUR, page 12`);
    expect(details()).not.toContain("during extraction"); // schema-template AC-18
    cell(0, 2);
    expect(details()).toContain("there was nothing to check");
    click("Change the rule");
    expect(path()).toBe("/transition/workbench/sch_s/rules");
    await screen.findByRole("button", { name: "Delete rule" });
    expect(screen.getByLabelText<HTMLSelectElement>("Field").value).toBe("b");
  });

  it("says why a formula was not checked", async () => { // spec rule-formulas, AC-43, AC-43c
    const [rule] = done().rules;
    const unchecked = { ...outcome, outcome: "no_answer" as const };
    answers = done({ rules: [{ ...rule, outcomes: [
      { ...unchecked, company_id: "c1", reason: "missing", detail: "Not found: Total capex.", values: values(6, 4).slice(0, 1) },
      { ...unchecked, company_id: "c2", reason: "does_not_apply", detail: "Other sector." }, rule.outcomes[0]] }] });
    await open("/test", /5 of 6 found/);
    click("Rules in this test");
    expect(table("Rules in this test")).toEqual([[RULE, "Not checked", "Does not apply", "Kept"]]);
    cell(0, 0);
    expect(details()).toContain("ResultNot checkedGreen capex6 EUR, page 88WhyNot found: Total capex.");
    cell(0, 1);
    expect(details()).toContain("ResultDoes not applyWhyOther sector.");
  });

  it("shows the original an answer was read from", async () => {
    const [first, ...rest] = done().fields;
    const cited = { ...first.answers[0], quote: "Total capex was EUR 10.", src: "/api/documents/c1/annual_report/r.pdf/raw" };
    answers = done({ fields: [{ ...first, answers: [cited, ...first.answers.slice(1)] }, ...rest] });
    await open("/test", /5 of 6 found/);
    fireEvent.click(within(screen.getByRole("table", { name: "Answers" })).getAllByRole("button")[0]);
    expect(button("Original")!.getAttribute("aria-pressed")).toBe("true");
    click("Passage");
    expect(details()).toContain("Total capex was EUR 10.");
  });

  it("says when ARP has no original of an answer's source", async () => {
    const [first, ...rest] = done().fields;
    const unnamed = { ...first.answers[0], document: null, quote: "Total capex was EUR 10.", src: null };
    answers = done({ fields: [{ ...first, answers: [unnamed, ...first.answers.slice(1)] }, ...rest] });
    await open("/test", /5 of 6 found/);
    fireEvent.click(within(screen.getByRole("table", { name: "Answers" })).getAllByRole("button")[0]);
    expect(details()).toContain("ARP has no original of this source. This is the text it read.“Total capex was EUR 10.”");
  });

  it("shows what the report said to a rule's question", async () => { // spec rule-formulas, AC-67b
    const [rule] = done().rules;
    const said = { question: "Is it firm?", answer: "no" as const, quote: "We aim to exit coal.", page: 12, document: "Annual report 2024" };
    stored = { ...stored, fields: stored.fields.map((f) => (f.field_id === "b" ? { ...f, rules: [{ rule_id: "r1", kind: "formula", test: { call: "answer", question: said.question } }] } : f)) } as DataPointSchema;
    answers = done({ rules: [{ ...rule, key: "rule:r1", outcomes: [{ ...rule.outcomes[1], answers: [said] }, ...rule.outcomes.slice(1)] }] });
    await open("/test", /5 of 6 found/);
    click("Rules in this test");
    expect(details()).toContain("Questions to the reportIs it firm? NoWe aim to exit coal.Annual report 2024, page 12");
    expect(details()).toContain("What you can doRead the quote. If the answer is wrong, word the question more exactly."); // "during extraction" it cannot apply
  });

  it("shows both readings of a field that was read twice", async () => {
    const rule = { ...done().rules[0], applies: "during" as const };
    answers = done({ rules: [{ ...rule, outcomes: [{ ...rule.outcomes[0], read_twice: true, first: reading(12, 9), second: reading(5, 88) }, ...rule.outcomes.slice(2)] }] });
    await open("/test", /5 of 6 found/);
    click("Rules in this test");
    expect(screen.getByText("Capex plan, draft v1. No rule broken.")).toBeTruthy();
    expect(table("Rules in this test")[0].slice(1, 2)).toEqual(["Kept, read twice"]);
    expect(details()).toContain("First reading12 EUR, page 9Second reading5 EUR, page 88If the second reading breaks it too");
  });

  it("lets a viewer read a test, not run one", async () => {
    role = "viewer";
    await open("/test", "There is no test of v1 yet.");
    cleanup();
    answers = done();
    await open("/test", /5 of 6 found/);
    for (const name of ["Run again", "Test other companies", "Change the field", /release$/i]) expect(button(name)).toBeNull();
    expect(button("Rules in this test")).toBeTruthy();
  });

  it("shortens a large amount only when that hides nothing", () => {
    const text = (value: number, unit: string | null = "EUR") => readingText({ value, unit, page: null });
    expect([text(4_200_000_000), text(4_200_000_001), text(12_500_000), text(-1500), text(0), text(2030, null)]).toEqual(["4.2 bn EUR", "4,200,000,001 EUR", "12.5 m EUR", "-1,500 EUR", "0 EUR", "2030"]);
  });

  it("says that a test failed and why a new one did not start", async () => {
    answers = done({ state: "failed" });
    await open("/test", "The test failed. Run it again.");
    vi.mocked(api.startTrial).mockRejectedValue(new Error("Capex plan was changed while the run was starting. Start it again."));
    click("Run again");
    await screen.findByText(/was changed while the run was starting/);
  });
});

describe("Schema Workbench: release", () => {
  beforeEach(() => { stored = { ...stored, fields: stored.fields.map((f) => ({ ...f, ...FILLED, check_config: { ...f.check_config!, max_value: 1e12 } })) }; });

  it("cannot release while an entry of the template is missing", async () => { // spec schema-template AC-39
    role = "approver";
    stored = { ...stored, fields: stored.fields.map((f) => (f.field_id === "b" ? { ...f, whose: null } : f)) };
    await open("/release", "1 field misses something the template asks for. Fill it in before the release.");
    expect(table("What is missing").map((r) => r.slice(0, 2))).toEqual([["Green capex", "Whose value"]]);
    expect(button(/^Hold to release$/)!.disabled).toBe(true);
    expect(screen.queryByText(/You can still release/)).toBeNull();
  });

  it("releases what the page shows", async () => { // AC-77
    role = "approver";
    answers = done();
    vi.mocked(api.schemaRuns).mockResolvedValue([{ trial: true }, { trial: false }] as SchemaRun[]);
    vi.mocked(api.checkReport).mockResolvedValue({ reference: { cases: 1, matched_version: 1 } } as never);
    const shown = stored;
    await open("/release", "1 of 1 match");
    expect(table("Before the release")).toEqual([
      ["Fields", "2"], ["Filled as the template asks", "All 2"], ["Rules", "3, 1 broken in the last test"], ["Last test", "5 of 6 answers found"], ["Not found in any report", "None"], ["Reference cases", "1 of 1 match"], ["Used by", "1 run"],
    ]);
    expect(screen.getByText("1 answer was not found in the test. You can still release.")).toBeTruthy();
    await holdOn("Release");
    await screen.findByText("Released. You can now choose it in Argus View.");
    expect(sent).toEqual([{ url: "/api/extraction/schemas/sch_s/versions/1/release", body: { expected: shown } }]);
    expect(path()).toBe("/transition/workbench/sch_s");
    expect(screen.getByText(/^v1 released/)).toBeTruthy();
  });

  it("says when nothing was tested, and shows why a release was refused", async () => { // AC-79, AC-79b
    role = "approver";
    released = { status: 409, detail: "Capex plan was changed since you opened it. Reload before releasing." };
    await open("/release", "No test for this version. You can still release.");
    expect(table("Before the release").slice(2)).toEqual([["Rules", "3"], ["Last test", "No test yet"], ["Not found in any report", "—"], ["Used by", "No run yet"]]);
    await holdOn("Release");
    await screen.findByText(released.detail);
    expect(button(/^Hold to release$/)!.disabled).toBe(false);
  });

  it("says that the last test failed", async () => {
    answers = done({ state: "failed" });
    await open("/release", "The last test failed. You can still release.");
  });

  it("names the released version when the next one was started meanwhile", async () => {
    role = "approver";
    await open("/release", "No test for this version. You can still release.");
    vi.mocked(api.getSchema).mockImplementation(async () => ({ ...stored, version: 2, release_flag: false }));
    await holdOn("Release");
    await screen.findByText("v1 is released. You can now choose it in Argus View.");
    expect(screen.getByText(/^v2 draft/)).toBeTruthy();
  });

  it("has no button for an analyst", async () => { // AC-78
    await open("/release", "An approver releases schemas.");
    expect(button(/release$/i)).toBeNull();
    click("Back to the draft");
    expect(path()).toBe("/transition/workbench/sch_s");
  });

  it.each([
    [Array(50).fill({ trial: true }), "No run among the last 50"], [[{ trial: false }, ...Array(49).fill({ trial: true })], "1 or more runs"], [[{ trial: true }], "No run yet"],
  ])("counts the runs that used the schema (%#)", async (runs, text) => {
    vi.mocked(api.schemaRuns).mockResolvedValue(runs as SchemaRun[]);
    await open("/release", text);
    await waitFor(() => expect(table("Before the release").at(-1)).toEqual(["Used by", text]));
  });
});
