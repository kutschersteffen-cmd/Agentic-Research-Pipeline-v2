// The tab `Formula` of the rule editor (spec rule-formulas, slice 2): the form without React, then the screens. The server that reads the
// formula is a stand-in here; backend/tests/fixtures/rule_formulas.json holds what the real one answers.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import fixture from "../../backend/tests/fixtures/rule_formulas.json";
import { api } from "../src/api/client";
import { FieldDetail } from "../src/components/ExtractionResults";
import {
  holders, inFormula, listName, inputOfRule, inputProblem, matching, NEW_FORMULA, piecesOf, releaseProblem, ruleOf, valueOf, withField, withReady, type Checked, type Problem,
} from "../src/features/transition/workbench/formulaForm";
import { READY_RULES } from "../src/features/transition/workbench/readyRules";
import { WorkbenchScreen } from "../src/features/transition/workbench/WorkbenchScreen";
import type { DataPointSchema, ExtractedField, FieldDefinition, FormulaRule, FormulaTree } from "../src/types";

let role = "analyst";
vi.mock("../src/lib/reviewer", async (importOriginal) => ({
  ...await importOriginal<typeof import("../src/lib/reviewer")>(),
  useMe: () => ({ user_id: "u", name: "U", role }),
}));
HTMLDialogElement.prototype.showModal = function showModal() { this.setAttribute("open", ""); };

const FIELDS = fixture.fields as unknown as FieldDefinition[];
const id = (name: string) => FIELDS.find((f) => f.name === name)!.field_id;
const ready = (name: string) => READY_RULES.find((r) => r.name === name)!;
const field = (field_id: string, name: string, over: Partial<FieldDefinition> = {}) => ({ field_id, name, data_type: "currency_amount", unit: "EUR", ...over }) as FieldDefinition;

/** What the server answers for one of the fixture's formulas. */
function answerFor(formula: string, only_if: string | null, outcomes: string[]): Checked {
  const known = fixture.cases.find((c) => c.formula === formula && (c.only_if_text ?? "") === (only_if ?? ""))!;
  const keys = [...new Set(known.examples.flatMap((e) => Object.keys(e.values)))];
  return {
    test: known.rule.test, only_if: known.rule.only_if, formula, only_if_text: known.only_if_text, sentence: known.sentence, error: null,
    reads: keys.map((key) => (key.startsWith("?") ? { key, field_id: null, years_back: 0, list: false, question: key.slice(1) }
      : { key, field_id: key.split("@")[0], years_back: Number(key.split("@-")[1] ?? 0), list: key.endsWith("@all"), question: null })),
    results: outcomes.map((outcome) => ({ outcome, reason: null, detail: "" })),
  } as Checked;
}

describe("the formula form", () => {
  it("has the ready-made rules of the spec, which become the rules the server reads", () => { // AC-53
    expect(READY_RULES).toHaveLength(15);
    for (const [i, r] of READY_RULES.entries()) {
      const wanted = fixture.cases[i];
      const input = withReady({ ...NEW_FORMULA, broken: "note" }, r, FIELDS);
      expect([r.name, input.formula, input.only_if || null, input.broken]).toEqual([wanted.name, wanted.formula, wanted.only_if_text, "note"]);
      const answer = answerFor(input.formula, input.only_if, []);
      const rule = ruleOf(input, answer, FIELDS, "r1");
      expect(rule.examples).toEqual(wanted.examples);
      expect([rule.test, rule.only_if ?? null, rule.sectors ?? []]).toEqual([wanted.rule.test, wanted.rule.only_if, wanted.rule.sectors]);
      expect(holders(answer, FIELDS).map((f) => f.field_id)).toContain(id(r.at));
    }
    expect(withReady(NEW_FORMULA, ready("Claimed progress is visible in the numbers"), FIELDS).missing).toBe("review");
    expect(withReady(NEW_FORMULA, ready("Segments add up to the group"), FIELDS).examples[0].values).toEqual({ // AC-53c
      [`${id("Segment revenue")}@all`]: "60000000000 + 40500000000", [id("Revenue")]: "100000000000",
    });
  });

  it("moves example values to the field that takes the place of an unknown name", () => { // AC-53b
    const fields = [...FIELDS.filter((f) => f.name !== "Scope 3"), field("vc", "Value chain")];
    const input = withReady(NEW_FORMULA, ready("Emissions add up"), fields);
    const problem: Problem = { part: "formula", message: "", start: 53, end: 62, unknown: "Scope 3" };
    const next = withField(input, problem, field("vc", "Value chain"), fields);
    expect(next.formula).toBe("about([Total emissions], [Scope 1] + [Scope 2] + [Value chain], 2 %)");
    expect(next.examples.map((e) => e.values.vc)).toEqual(["92900000", "92900000"]);
    const own = withField(input, problem, fields.find((f) => f.name === "Scope 1")!, fields); // it has values already: they stay
    expect(own.examples[0].values[id("Scope 1")]).toBe("16500000");
    const twice = { ...NEW_FORMULA, formula: "[Turnover] > 1 and [ turnover ] < 9", only_if: "found([Turnover])", holder: "Turnover" };
    expect(withField(twice, { ...problem, unknown: "Turnover" }, FIELDS[0], fields)).toMatchObject(
      { formula: "[Total emissions] > 1 and [Total emissions] < 9", only_if: "found([Total emissions])", holder: FIELDS[0].field_id });
  });

  it("offers no made field for a formula that only asks the report", () => { // the server refuses a rule on one
    const fields = [field("x1", "Capex"), field("x2", "Net debt", { computed_from: { op: "difference" } as never }), field("x3", "Is large", { derived_rule: {} as never })];
    expect(holders({ test: { call: "answer", question: "Is it firm?" }, only_if: null } as unknown as Checked, fields).map((f) => f.field_id)).toEqual(["x1"]);
  });

  it("names a field by its id when its name is not enough", () => {
    const fields = [field("x1", "Capex"), field("x2", "capex"), field("x3", "Capex [net]"), field("x4", "Debt")];
    expect(fields.map((f) => inFormula(f, fields))).toEqual(["[x1]", "[x2]", "[x3]", "[Debt]"]);
    expect(fields.map((f) => listName(f, fields))).toEqual(["Capex · x1", "capex · x2", "Capex [net] · x3", "Debt"]);
    // Only the place the message is about: the other one may mean the other field. The server counts 🌍 as one character.
    const input = { ...NEW_FORMULA, only_if: '"🌍" = "🌍" and [Capex] > [Capex]' };
    expect(withField(input, { part: "only_if", message: "", start: 14, end: 21, unknown: "Capex" }, fields[1], fields).only_if).toBe('"🌍" = "🌍" and [x2] > [Capex]');
  });

  it("offers fields that start with the typed text first, without those a formula cannot read", () => {
    const fields = [field("a", "Total tax"), field("b", "Taxonomy turnover"), field("c", "Tax date", { data_type: "date" }), field("d", "Taxes made", { computed_from: {} as never }), field("e", "Taxes")];
    expect(matching("tax", fields).map((f) => f.name)).toEqual(["Taxonomy turnover", "Taxes", "Total tax"]);
    expect(matching("", fields)).toHaveLength(3);
  });

  it("reads typed example values", () => {
    const fields = [field("n", "N"), field("y", "Y", { data_type: "boolean" }), field("t", "T", { data_type: "string" })];
    const read = (key: string, text: string) => valueOf(key, text, fields);
    expect([read("n", "1,200,000.5"), read("n@-1", "-3"), read("n", "1.9e9"), read("n", " ")]).toEqual([1200000.5, -3, 1.9e9, undefined]);
    expect(["1,5", "12 %", "x", "1 2"].map((v) => read("n", v))).toEqual([null, null, null, null]);
    expect([read("n@all", "10 + 1e+3"), read("n@all", "10 +"), read("n@all", "7")]).toEqual([[10, 1000], null, [7]]);
    expect([read("y", "yes"), read("y", "no"), read("t", "coal"), read("gone", "1")]).toEqual([true, false, "coal", undefined]);
    const input = { ...NEW_FORMULA, examples: [{ values: { n: "x" }, expect: "kept" as const }] };
    expect(inputProblem(input, ["n"], fields)).toBe("Example 1 has a value that is no number. Write it like 1200000 or 0.4.");
    expect(inputProblem(input, ["y"], fields)).toBeNull(); // the formula does not read it any more
    expect(inputProblem({ ...input, sectors: "35, power" }, ["y"], fields)).toBe("Write sectors as ISIC codes, for example 351, 352.");
  });

  it("takes a question to the report with an @ in it as one value, answered yes or no", () => {
    const key = "?Is it @firm?";
    const input = { ...NEW_FORMULA, formula: '[A] > 1 and answer("Is it @firm?")', holder: "A", examples: [{ values: { A: "2", [key]: "no" }, expect: "broken" as const }] };
    const next = withField(input, { part: "formula", message: "", start: 0, end: 3, unknown: "A" }, field("b", "B"), [field("b", "B")]);
    expect(next.examples[0].values).toEqual({ b: "2", [key]: "no" });
    expect([valueOf(key, "yes", []), valueOf(key, "no", []), valueOf(key, "", [])]).toEqual([true, false, undefined]);
  });

  it.each([["Claimed progress is visible in the numbers", "Emissions per MWh"], ["Coal exit is promised, not only an aim", "Coal exit year"]])("opens the stored rule “%s” and stores it back unchanged", (name, at) => {
    const wanted = fixture.cases.find((c) => c.name === name)!;
    const rule = { rule_id: "r9", kind: "formula", test: wanted.rule.test, only_if: wanted.rule.only_if, sectors: ["351", "352"], if_missing: "review", if_broken: "note", examples: wanted.examples } as unknown as FormulaRule;
    const answer = answerFor(wanted.formula, wanted.only_if_text, []);
    const input = inputOfRule(rule, id(at), answer);
    expect(input).toMatchObject({ sectors: "351, 352", missing: "review", broken: "note", holder: id(at) });
    expect(ruleOf(input, answer, FIELDS, "r9")).toEqual(rule);
  });

  it("cuts a formula into coloured pieces and marks the mistake", () => {
    const text = (formula: string, start: number, end: number) => piecesOf(formula, { start, end });
    expect(text('[A] > "x"', 0, 3)).toEqual([{ text: "[A]", kind: "field", wrong: true }, { text: " > ", kind: null, wrong: false }, { text: '"x"', kind: "text", wrong: false }]);
    expect(text("1 + foo(2)", 4, 7).filter((p) => p.wrong).map((p) => p.text)).toEqual(["foo"]);
    expect(text("[A] >", 5, 5).filter((p) => p.wrong).map((p) => p.text)).toEqual([">"]); // something is missing at the end
    expect(text("[A] > [B", 0, 8).filter((p) => p.wrong).map((p) => p.text).join("")).toBe("[A] > [B");
    expect(piecesOf("[A] > 1", null).some((p) => p.wrong)).toBe(false);
    expect(piecesOf("", { start: 0, end: 0 })).toEqual([]);
  });

  it("says why examples keep a version from being released", () => { // AC-58
    const results = (...outcomes: string[]) => outcomes.map((outcome) => ({ outcome, reason: null, detail: "" })) as Checked["results"];
    expect(releaseProblem([], [])).toBe(" needs one example that is kept and one that is broken.");
    expect(releaseProblem(["kept", "broken"], results("kept", "not_checked"))).toBe(": example 2 gives not checked, not broken.");
    expect(releaseProblem(["kept", "broken"], results("kept", "broken"))).toBeNull();
  });
});

it("a broken rule that only leaves a note stands under the value, not among the failed checks", () => { // AC-59b, AC-59c
  const check = (severity: string, check_id = "rule.r1") => ({ check_id, outcome: "fail", severity, detail: "A is not larger than B. Failed. Found A = 6 EUR (p. 88), B = 1 EUR (p. 2)." });
  const value = { field_id: "a", field_name: "A", value: 6, value_state: "found", citations: [], confidence: 0.9, grounded: true, checks: [check("info"), check("info", "numeric.x"), { ...check("warn", "rule.r2"), detail: "Too high." }] } as unknown as ExtractedField;
  render(<MemoryRouter><FieldDetail field={value} onOpenSource={() => {}} /></MemoryRouter>);
  expect(screen.getAllByText(/^Note:/).map((e) => e.textContent)).toEqual(["Note: A is not larger than B."]);
  expect(screen.getByText("rule.r2: Too high.")).toBeTruthy();
  expect(screen.queryByText(/rule\.r1/)).toBeNull();
  cleanup();
});

// --- the screens ---------------------------------------------------------------------------------------------------

const GREEN = "[Green capex] <= 3 * [Taxonomy-aligned capex]";
const JUMP = ready("Jump against last year, unless explained").formula;
const ASKS = 'answer("Is it firm?")';
const SENTENCE = "Green capex is not larger than 3 × Taxonomy-aligned capex";
const TREE = fixture.cases.find((c) => c.formula === GREEN)!.rule.test as FormulaTree;
const [B, T] = [id("Green capex"), id("Taxonomy-aligned capex")];
let stored: DataPointSchema;
let drafted: Response | Promise<Response>;
let sent: { url: string; body: Record<string, unknown> }[];
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const withFormula = (rule: Partial<FormulaRule> = {}): DataPointSchema =>
  ({ ...stored, fields: stored.fields.map((f) => (f.field_id === B ? { ...f, rules: [{ rule_id: "r1", kind: "formula", test: TREE, ...rule }] } : f)) });

type Sent = { formula?: string; only_if?: string | null; rule?: FormulaRule; examples?: { values: Record<string, number> }[] };
/** The server's side of `[Green capex] <= 3 * [Taxonomy-aligned capex]`; any other formula names a field that is not there. */
function check({ formula, rule, examples = rule?.examples as Sent["examples"] ?? [] }: Sent) {
  if (!rule && formula === JUMP) return { ...answerFor(JUMP, null, []), results: examples.map(() => ({ outcome: "kept", reason: null, detail: "" })) };
  if (!rule && formula === ASKS) return { ...answerFor(JUMP, null, []), test: { call: "answer", question: "Is it firm?" }, reads: [{ key: "?Is it firm?", field_id: null, years_back: 0, list: false, question: "Is it firm?" }] };
  if (!rule && formula !== GREEN)
    return { reads: [], results: [], error: { part: "formula", start: 0, end: formula ? 9 : 0, unknown: formula ? "Scope 9" : null, message: formula ? "No field “Scope 9” in this schema." : "Write a formula, or pick a ready-made rule." } };
  const outcomeOf = ({ values: v }: { values: Record<string, number> }) =>
    v[T] === undefined ? { outcome: "not_checked", reason: "missing", detail: "Not found: Taxonomy-aligned capex." } : { outcome: v[B] <= 3 * v[T] ? "kept" : "broken", reason: null, detail: "" };
  return { ...answerFor(GREEN, null, []), sentence: SENTENCE, results: examples.map(outcomeOf) };
}
beforeEach(() => {
  role = "analyst";
  sent = [];
  stored = { schema_id: "sch_s", name: "Capex plan", description: "Spending.", created_at: "2026-12-23", version: 1, release_flag: false, fields: FIELDS } as DataPointSchema;
  vi.spyOn(api, "schemasOverview").mockResolvedValue([]);
  vi.spyOn(api, "schemaRuns").mockResolvedValue([]);
  vi.spyOn(api, "getSchema").mockImplementation(async () => stored);
  vi.stubGlobal("fetch", vi.fn(async (request: Request) => {
    const { pathname } = new URL(request.url);
    if (request.method === "GET") return pathname.endsWith("/source") ? json(null) : pathname.endsWith("/trial-answers") ? json({ detail: "none" }, 404) : json({ drafts: [] });
    const body = await request.json();
    sent.push({ url: pathname, body });
    if (pathname.endsWith("/formula/check")) return json(check(body));
    if (pathname.endsWith("/formula/draft")) return drafted;
    stored = { ...body.schema, version: 1, release_flag: false };
    return json(stored);
  }));
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

function At() {
  const path = useLocation().pathname;
  return <WorkbenchScreen params={path.split("/").slice(3).map(decodeURIComponent)} />;
}
async function open(page: "rules" | "release", button: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[`/transition/workbench/sch_s/${page}`]}><At /></MemoryRouter></QueryClientProvider>);
  return screen.findByRole<HTMLButtonElement>("button", { name: button });
}
const click = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const label = (name: string | RegExp) => screen.getByLabelText<HTMLInputElement>(name);
const set = (name: string | RegExp, value: string) => fireEvent.change(label(name), { target: { value } });
const FORMULA = /^Formula\. Type/;
const says = () => within(screen.getByRole("row", { name: /^ARP says/ })).getAllByRole("cell").map((c) => c.textContent);
const newFormula = async () => { fireEvent.click(await open("rules", "New rule")); fireEvent.click(screen.getByRole("tab", { name: "Formula" })); await screen.findByText("Write a formula, or pick a ready-made rule."); };
const button = (name: string) => screen.getByRole<HTMLButtonElement>("button", { name });
const ruleAt = (fieldId: string) => stored.fields.find((f) => f.field_id === fieldId)!.rules;

describe("Schema Workbench: a formula rule", () => {
  it("is written with the field list, tried and added", async () => { // AC-48, AC-51, AC-52
    await newFormula();
    const area = label(FORMULA);
    const type = (text: string) => { area.setSelectionRange(area.value.length, area.value.length); set(FORMULA, area.value + text); };
    type("[gre");
    expect(within(screen.getByRole("listbox", { name: "Fields" })).getAllByRole("option")[0].textContent).toBe("Green capexEUR");
    fireEvent.keyDown(area, { key: "Enter" });
    type(" <= 3 * [tax");
    fireEvent.keyDown(area, { key: "ArrowDown" });
    fireEvent.keyDown(area, { key: "ArrowUp" });
    fireEvent.keyDown(area, { key: "Tab" });
    expect(area.value).toBe(GREEN);
    expect(screen.queryByRole("listbox", { name: "Fields" })).toBeNull();
    await screen.findByText(`${SENTENCE}.`);
    click("Add example");
    set("Green capex, example 1", "2.4e9");
    await waitFor(() => expect(says()).toEqual(["Not checkedNot found: Taxonomy-aligned capex."]));
    set("Taxonomy-aligned capex, example 1", "1,900,000,000");
    await waitFor(() => expect(says()).toEqual(["Kept"]));
    set("Green capex, example 1", "6000000000");
    await waitFor(() => expect(says()).toEqual(["Broken"]));
    expect(screen.getByText("Example 1 gives broken, not kept.")).toBeTruthy();
    expect(screen.getByText(/^You can save now\. The release waits/)).toBeTruthy();
    set("Green capex, example 1", "about 6");
    await screen.findByText("Example 1 has a value that is no number. Write it like 1200000 or 0.4.");
    expect(button("Add rule").disabled).toBe(true);
    set("Green capex, example 1", "1");
    await waitFor(() => expect(button("Add rule").disabled).toBe(false));
    click("Add rule");
    await screen.findByText("Saved. The rule applies from the next test.");
    expect(ruleAt(B)).toMatchObject([{ kind: "formula", test: TREE, examples: [{ values: { [B]: 1, [T]: 1.9e9 }, expect: "kept" }] }]);
    expect(Object.keys(ruleAt(B)![0]).sort()).toEqual(["examples", "kind", "rule_id", "test"]); // no defaults
  });

  it("keeps its other settings and can be held by another field", async () => { // AC-48b
    await newFormula();
    set(FORMULA, GREEN);
    await screen.findByText(`${SENTENCE}.`);
    expect([...label("Checked at field").querySelectorAll("option:not([disabled])")].map((o) => o.textContent)).toEqual(["Green capex", "Taxonomy-aligned capex"]);
    set("Checked at field", T);
    set("Only for sectors", "351, 352");
    set("If a value is missing", "review");
    set("If the rule is broken", "note");
    screen.getByText("ARP reads without the rule. A broken value is kept with a note. It does not go to Review.");
    await waitFor(() => expect(button("Add rule").disabled).toBe(false));
    click("Add rule");
    await screen.findByText("Saved. The rule applies from the next test.");
    expect(ruleAt(T)).toMatchObject([{ sectors: ["351", "352"], if_missing: "review", if_broken: "note" }]);
    click("Edit rule");
    await waitFor(() => expect(label(FORMULA).value).toBe(GREEN));
    expect([screen.queryAllByRole("tab").length, label("Checked at field").value, label("Only for sectors").value]).toEqual([0, T, "351, 352"]);
    click("Cancel"); // nothing was changed, so nothing is asked
    expect(screen.queryByText("Discard your changes?")).toBeNull();
  });

  it("offers a field for an unknown name, and asks before it replaces a typed formula", async () => { // AC-49, AC-50, AC-54
    await newFormula();
    set(FORMULA, "[Scope 9] > 1");
    await screen.findByText("No field “Scope 9” in this schema.");
    expect(button("Add rule").disabled).toBe(true);
    await waitFor(() => expect(label("Replace with a field").disabled).toBe(false));
    set("Replace with a field", id("Scope 1"));
    expect(label(FORMULA).value).toBe("[Scope 1] > 1");
    const choose = () => set("Or start from a ready-made rule", String(READY_RULES.indexOf(ready("Green capex at most three times the taxonomy figure"))));
    choose();
    expect(screen.getByText("Replace your formula?")).toBeTruthy();
    click("Keep it");
    expect(label(FORMULA).value).toBe("[Scope 1] > 1");
    choose();
    click("Replace");
    expect(label(FORMULA).value).toBe(GREEN);
    await waitFor(() => expect(says()).toEqual(["Kept", "Broken"]));
    set("Or start from a ready-made rule", "0"); // ARP wrote the formula, so nothing is lost
    expect(screen.queryByText("Replace your formula?")).toBeNull();
  });

  it("with a question to the report applies after extraction, and its examples answer the question", async () => { // AC-66
    await newFormula();
    set("Or start from a ready-made rule", "0");
    fireEvent.click(screen.getByRole("radio", { name: "During extraction" }));
    set("Or start from a ready-made rule", String(READY_RULES.indexOf(ready("Jump against last year, unless explained"))));
    const question = "“Does the report explain the change by a restatement or an acquisition?”";
    await waitFor(() => expect(label(`${question}, example 1`).value).toBe("no"));
    set(`${question}, example 3`, "yes");
    const during = screen.getByRole<HTMLInputElement>("radio", { name: "During extraction" });
    expect([during.disabled, during.checked, screen.getByRole<HTMLInputElement>("radio", { name: "After extraction" }).checked]).toEqual([true, false, true]);
    expect(screen.getByText("Not possible here: a rule with a question to the report applies after extraction.")).toBeTruthy();
    await waitFor(() => expect(button("Add rule").disabled).toBe(false));
    click("Add rule");
    await screen.findByText("Saved. The rule applies from the next test.");
    const holder = stored.fields.find((f) => f.name === "Scope 1")!;
    expect(holder.during_extraction ?? []).toEqual([]);
    expect((holder.rules![0] as FormulaRule).examples![2].values).toMatchObject({ [`?${question.slice(1, -1)}`]: true });
  });

  it("that only asks a question waits for a field to be checked at", async () => {
    await newFormula();
    set(FORMULA, ASKS);
    await screen.findByRole("button", { name: "Add example" });
    await waitFor(() => expect(label("Checked at field").querySelectorAll("option:not([disabled])")).toHaveLength(FIELDS.length));
    expect([label("Checked at field").value, button("Add rule").disabled]).toEqual(["", true]);
    set("Checked at field", B);
    await waitFor(() => expect(button("Add rule").disabled).toBe(false));
  });

  it("is written by a model from a sentence", async () => { // AC-55, AC-57
    await newFormula();
    drafted = json({ formula: GREEN, only_if: null, sectors: ["351"] });
    set("Say it in your own words", "Green at most three times");
    click("Write the formula");
    await screen.findByText(`${SENTENCE}.`);
    expect([label(FORMULA).value, label("Only for sectors").value]).toEqual([GREEN, "351"]);
    expect(sent.find((s) => s.url.endsWith("/draft"))!.body.text).toBe("Green at most three times");
    drafted = json({ detail: "ARP could not write a formula for this. Write it yourself or describe it differently." }, 422);
    click("Write the formula");
    await screen.findByText("ARP could not write a formula for this. Write it yourself or describe it differently.");
    expect(label(FORMULA).value).toBe(GREEN);
  });

  it("does nothing with a model's answer that comes after the form was left", async () => {
    stored = withFormula();
    await newFormula();
    let answer = () => {};
    const ask = () => { drafted = new Promise((resolve) => { answer = () => resolve(json({ formula: "[Late] > 1", only_if: null, sectors: [] })); }); click("Write the formula"); };
    const settled = () => act(async () => { await Promise.resolve(); answer(); await new Promise((r) => setTimeout(r, 20)); });
    ask();
    fireEvent.click(screen.getByRole("tab", { name: "Value in a range" }));
    await settled();
    expect(screen.getByRole("tab", { name: "Value in a range" }).getAttribute("aria-selected")).toBe("true");
    fireEvent.click(screen.getByRole("tab", { name: "Formula" }));
    ask();
    click("Cancel");
    click("Edit rule");
    await waitFor(() => expect(label(FORMULA).value).toBe(GREEN));
    await settled();
    expect(label(FORMULA).value).toBe(GREEN);
  });

  it("does not say that a formula with a mistake can be saved", async () => {
    await newFormula();
    set(FORMULA, GREEN);
    await screen.findByText(/^You can save now\./);
    set(FORMULA, "[Scope 9] > 1");
    await screen.findByText("No field “Scope 9” in this schema.");
    expect(screen.queryByText(/^You can save now\./)).toBeNull();
    screen.getByRole("group", { name: "Try it" }); // the values of the last complete formula stay
  });

  it("keeps a version from being released until its examples fit", async () => { // AC-58, AC-59
    role = "approver";
    stored = withFormula();
    const release = await open("release", "Release");
    await screen.findByText(`Rule “${SENTENCE}” needs one example that is kept and one that is broken.`);
    expect(release.disabled).toBe(true);
    click("Add examples");
    await waitFor(() => expect(label(FORMULA).value).toBe(GREEN));
    await screen.findByText(`${SENTENCE}.`);
    for (const [n, green] of [[1, "1"], [2, "4"]]) {
      click("Add example");
      set(`Green capex, example ${n}`, String(green));
      set(`Taxonomy-aligned capex, example ${n}`, "1");
    }
    await waitFor(() => expect(says()).toEqual(["Kept", "Broken"]));
    await waitFor(() => expect(button("Save").disabled).toBe(false));
    click("Save");
    await waitFor(() => expect(button("Release").disabled).toBe(false));
    expect(ruleAt(B)).toMatchObject([{ rule_id: "r1", examples: [{ expect: "kept" }, { expect: "broken" }] }]);
  });
});
