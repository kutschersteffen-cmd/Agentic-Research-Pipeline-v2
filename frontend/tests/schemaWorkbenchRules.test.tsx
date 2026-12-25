// The rules of a schema in the Schema Workbench (spec schema-workbench-a, slice 3): the form without React, then the screen.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../src/api/client";
import { RulesList } from "../src/components/RulesList";
import { checkForm, choices, formOfRule, newRuleForm, onlyAfter, previewOf, withoutRule, withRule as putRule, type RuleForm } from "../src/features/transition/workbench/ruleForm";
import { WorkbenchScreen } from "../src/features/transition/workbench/WorkbenchScreen";
import { schemaRules } from "../src/lib/fieldRules";
import type { DataPointSchema, FieldDefinition } from "../src/types";

let role = "analyst";
vi.mock("../src/lib/reviewer", async (importOriginal) => ({
  ...await importOriginal<typeof import("../src/lib/reviewer")>(),
  useMe: () => ({ user_id: "u", name: "U", role }),
}));
HTMLDialogElement.prototype.showModal = function showModal() { this.setAttribute("open", ""); };

const CHECK = { non_negative: false, sum_tolerance: 0.01, sum_partial: false, cross_source_tolerance: 0.01, prior_change_max: 0.5 };
const field = (id: string, name: string, over: Partial<FieldDefinition> = {}): FieldDefinition => ({
  field_id: id, name, description: name, data_type: "currency_amount", unit: "EUR", extraction_instructions: "Read", required: false,
  source_doc_types: [], seed_keywords: [], version: 1, status: "draft", check_config: CHECK, ...over,
});
const A = field("a", "Total capex");
const B = field("b", "Green capex");
const C = field("c", "Growth capex");
const USD = field("u", "Capex in dollars", { unit: "USD" });
const SHARE = field("s", "Share", { data_type: "percentage", unit: null });
const K = field("k", "Capex sum", { computed_from: { formula: "sum", inputs: ["a", "b"] } as never });
const TEXT = field("t", "Plan text", { data_type: "string", unit: null });
const ALL = [A, B, C, USD, SHARE, K, TEXT];

const form = (over: Partial<RuleForm>): RuleForm => ({ ...newRuleForm(over.kind ?? "compare"), ...over });
const notes = (f: RuleForm, slot: "field" | "other" | "parts") => choices(f, slot, ALL).map((c) => `${c.name}: ${c.note}${c.disabled ? " (off)" : ""}`);
const problem = (f: RuleForm, fields = ALL) => checkForm(f, fields, null).problem;
const withRule = (...args: Parameters<typeof putRule>) => putRule(...args).fields;
const fieldOf = (fields: FieldDefinition[], id: string) => fields.find((f) => f.field_id === id)!;

describe("the rule form", () => {
  it("offers only the fields a rule can use, and says why not", () => { // AC-52, AC-57b
    expect(notes(form({ field: "b" }), "other")).toEqual([
      "Total capex: EUR", "Green capex: chosen above (off)", "Growth capex: EUR", "Capex in dollars: other unit (off)", "Share: other unit (off)", "Capex sum: made from other fields (off)",
    ]);
    expect(notes(form({ field: "b" }), "field").at(-1)).toBe("Capex sum: EUR");
    expect(notes(form({ field: "b", notSmaller: true }), "field").at(-1)).toBe("Capex sum: made from other fields (off)");
    expect(notes(form({ kind: "needs", field: "b" }), "field").slice(-2)).toEqual(["Capex sum: made from other fields (off)", "Plan text: "]);
    expect(notes(form({ kind: "needs", field: "b" }), "other").slice(0, 2)).toEqual(["Total capex: EUR", "Green capex: chosen above (off)"]);
    expect(notes(form({ kind: "sum", parts: ["b"] }), "field")).toContain("Green capex: chosen above (off)");
    expect(notes(form({ kind: "sum", parts: ["b"] }), "parts")).toContain("Share: other unit (off)");
  });

  it("says what is wrong", () => {
    expect(problem(form({ field: "s", other: "a" }))).toBe("Share is a percentage, Total capex is an amount. Choose two fields with the same unit."); // AC-53
    expect(problem(form({ field: "u", other: "a" }))).toBe("Capex in dollars is in USD, Total capex is in EUR. Choose two fields with the same unit.");
    expect(problem(form({ field: "a", other: "a" }))).toBe("Choose two different fields.");
    expect(problem(form({ field: "k", other: "a", notSmaller: true }))).toBe("Capex sum is made from other fields. Choose another field.");
    expect(problem(form({ kind: "range", field: "s", min: "5", max: "1" }))).toBe("The lowest value is larger than the highest value.");
    expect(checkForm(form({ kind: "range", field: "s" }), ALL, null)).toEqual({ ok: false, problem: null });
    for (const tolerance of ["101", "-1", ""])
      expect(problem(form({ kind: "sum", field: "a", parts: ["b", "c"], tolerance }))).toBe("The allowed difference is a number from 0 to 100.");
    expect(problem(form({ kind: "sum", field: "a", parts: ["b"] }))).toBe("Choose at least two parts.");
  });

  it("stores each kind and reads it back into the same form", () => {
    for (const f of [
      form({ field: "b", other: "a", during: true }),
      form({ kind: "sum", field: "a", parts: ["b", "c"], tolerance: "7" }),
      form({ kind: "range", field: "s", min: "0", max: "100", during: true }),
      form({ kind: "needs", field: "b", other: "t" }),
    ]) {
      const fields = withRule(ALL, f, null, "r1");
      const [rule, ...more] = schemaRules(fields);
      expect(more).toEqual([]);
      expect(formOfRule(rule, fields)).toEqual(f);
      expect(rule.sentence).toBe(previewOf(f, ALL, null)?.sentence);
      expect(problem({ ...f }, fields)).toMatch(/already has such a rule\. Change that one\.$/);
      expect(checkForm(f, fields, rule).ok).toBe(true); // the rule being changed is no double of itself
      expect(schemaRules(withoutRule(fields, rule))).toEqual([]);
      expect(fieldOf(withoutRule(fields, rule), rule.field_id).during_extraction).toEqual([]);
    }
  });

  it("stores `not smaller than` as the other field's rule", () => {
    const fields = withRule(ALL, form({ field: "a", other: "b", notSmaller: true, during: true }), null, "r");
    expect(fieldOf(fields, "b")).toMatchObject({ check_config: { le_of: ["a"] }, during_extraction: ["le_of:a"] });
  });

  it("changes a rule in its place, also when another field holds it then", () => {
    const two = [form({ field: "b", other: "a", during: true }), form({ field: "b", other: "c" })].reduce((all, f) => withRule(all, f, null, "r"), ALL);
    const [first] = schemaRules(two);
    const wider = [...two, field("d", "Budget")];
    expect(fieldOf(withRule(wider, form({ field: "b", other: "d", during: true }), first, "x"), "b")).toMatchObject({ check_config: { le_of: ["d", "c"] }, during_extraction: ["le_of:d"] });
    const moved = withRule(two, form({ field: "c", other: "a" }), first, "x");
    expect(schemaRules(moved).map((r) => r.sentence)).toEqual(["Green capex is not larger than Growth capex", "Growth capex is not larger than Total capex"]);
    const needs = withRule(ALL, form({ kind: "needs", field: "b", other: "t" }), null, "r1");
    expect(fieldOf(withRule(needs, form({ kind: "needs", field: "b", other: "a" }), schemaRules(needs)[0], "x"), "b").rules).toEqual([{ rule_id: "r1", kind: "requires", field: "a" }]);
  });

  it("lets a field made from others only have rules after extraction", () => {
    const f = form({ field: "k", other: "a", during: true });
    expect(onlyAfter(f, ALL)).toBe(true);
    const own = [{ ...K, check_config: { ...CHECK, non_negative: true } }];
    expect(onlyAfter(newRuleForm("compare"), own, schemaRules(own)[0])).toBe(true); // also a rule without a form
    expect(schemaRules(withRule(ALL, f, null, "r"))[0]).toMatchObject({ field_id: "k", during: false });
  });
});

it("the older rules list takes a deleted rule's mark along", () => {
  const change = vi.fn();
  const rule = { rule_id: "r1", kind: "requires" as const, field: "a" };
  const held = { ...B, rules: [rule], during_extraction: ["rule:r1", "le_of:a"], check_config: { ...CHECK, le_of: ["a"] } };
  render(<RulesList schema={schema({ fields: [A, held] })} onChange={change} disabled={false} />);
  fireEvent.click(screen.getByRole("button", { name: /^Drop/ }));
  expect(change.mock.calls[0][0].fields[1]).toMatchObject({ rules: [], during_extraction: ["le_of:a"] });
});

// --- the screen ----------------------------------------------------------------------------------------------------

let stored: DataPointSchema;
let refuse: string | null;
const schema = (over: Partial<DataPointSchema> = {}): DataPointSchema => ({
  schema_id: "sch_s", name: "Capex plan", description: "Spending.", created_at: "2026-12-22", version: 1, release_flag: false, fields: [A, B], ...over,
});
beforeEach(() => {
  role = "analyst";
  refuse = null;
  stored = schema();
  vi.spyOn(api, "schemasOverview").mockResolvedValue([{
    schema_id: "sch_s", name: "Capex plan", workspace: "Argus", latest_version: 1, latest_released_version: null, state: "draft", field_count: 2, field_names: [], read_only: false,
  }]);
  vi.spyOn(api, "getSchema").mockImplementation(async () => stored);
  vi.stubGlobal("fetch", vi.fn(async (request: Request) => {
    const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
    if (request.url.endsWith("/source")) return json(null);
    if (!request.url.endsWith("/draft")) return json({ drafts: [] });
    if (refuse) return json({ detail: refuse }, 409);
    const { schema: next } = await request.json();
    stored = { ...next, version: (stored.version ?? 1) + (stored.release_flag ? 1 : 0), release_flag: false };
    return json(stored);
  }));
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

function At() {
  const path = useLocation().pathname;
  return <><output data-testid="path">{path}</output><WorkbenchScreen params={path.split("/").slice(3).map(decodeURIComponent)} /></>;
}
const open = async (text: string) => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/transition/workbench/sch_s/rules"]}><At /></MemoryRouter></QueryClientProvider>);
  await screen.findByText(text);
};
const click = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const set = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const rows = () => within(screen.getByRole("table", { name: "Rules" })).getAllByRole("row").slice(1).map((r) => r.textContent);
const saved = () => screen.findByText("Saved. The rule applies from the next test.");
const withRules = (...forms: RuleForm[]) => schema({ fields: forms.reduce((all, f, i) => withRule(all, f, null, `r${i}`), [A, B]) });
const COMPARE = form({ field: "b", other: "a" });

describe("Schema Workbench: rules", () => {
  it("adds a rule that applies during extraction", async () => { // AC-48
    await open("v1 · draft · no rules yet");
    click("New rule");
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Add rule" }).disabled).toBe(true);
    set("Field", "b");
    set("Other field", "a");
    fireEvent.click(screen.getByRole("radio", { name: "During extraction" }));
    click("Add rule");
    await saved();
    expect(rows()).toEqual(["Green capex is not larger than Total capexDuring extraction"]);
    expect(screen.getByText("v1 · draft · 1 rule on 2 fields")).toBeTruthy();
    expect(stored.fields[1]).toMatchObject({ check_config: { le_of: ["a"] }, during_extraction: ["le_of:a"] });
  });

  it("asks for parts, a range and a needed field", async () => { // AC-49 to AC-51
    stored = schema({ fields: [A, B, C] });
    await open("v1 · draft · no rules yet");
    click("New rule");
    fireEvent.click(screen.getByRole("tab", { name: "Parts add up" }));
    set("Add a part", "b");
    set("Add a part", "c");
    screen.getByRole("button", { name: "Remove Green capex" }).focus();
    click("Remove Green capex");
    expect(document.activeElement).toBe(screen.getByRole("group", { name: "Parts" })); // not the top of the page
    set("Add a part", "b");
    set("Add up to", "a");
    set("Allowed difference", "2");
    click("Add rule");
    await saved();
    expect(stored.fields[0].check_config).toMatchObject({ sum_of: ["c", "b"], sum_tolerance: 0.02 });
    click("New rule");
    fireEvent.click(screen.getByRole("tab", { name: "Value in a range" }));
    set("Field", "b");
    set("Lowest value", "0");
    click("Add rule");
    await saved();
    click("New rule");
    fireEvent.click(screen.getByRole("tab", { name: "Needs another field" }));
    set("If this field has an answer", "b");
    set("this field needs one too", "a");
    click("Add rule");
    await saved();
    expect(screen.getByRole("region", { name: "Rule" }).textContent).toContain("Green capex needs Total capex"); // the new rule is the chosen one
    expect(rows()).toEqual(["Growth capex + Green capex add up to Total capexAfter extraction", "Green capex is at least 0 EURAfter extraction", "Green capex needs Total capexAfter extraction"]);
  });

  it("deletes a rule after a question, and brings it back", async () => { // AC-54
    stored = withRules(COMPARE);
    await open("v1 · draft · 1 rule on 2 fields");
    click("Edit rule");
    click("Delete rule");
    expect(screen.getByText("The draft then has no rules. Released versions keep their rules.")).toBeTruthy();
    click("Keep it");
    click("Edit rule");
    click("Delete rule");
    click("Delete rule");
    expect(await screen.findByRole("heading", { name: "No rules yet" })).toBeTruthy();
    expect(screen.getByText(/^Rule deleted\./)).toBeTruthy();
    click("Undo");
    await screen.findByText("The rule is back.");
    expect(rows()).toHaveLength(1);
    expect(screen.queryByRole("button", { name: "Undo" })).toBeNull();
  });

  it("adds a suggested rule with its helper field, and does not suggest a dropped one again", async () => { // AC-54b
    const suggestion = { field_id: "b", rule: { rule_id: "x", kind: "threshold" as const, conditions: [{ field: "h", op: "<=" as const, value: 5 }] } };
    const other = { field_id: "a", rule: { rule_id: "y", kind: "requires" as const, field: "b" } };
    vi.spyOn(api, "suggestRules").mockResolvedValue({ rules: [suggestion, other], helper_fields: [field("h", "Limit")] } as never);
    await open("v1 · draft · no rules yet");
    click("Suggest rules");
    fireEvent.click((await screen.findAllByRole("button", { name: "Drop" }))[1]);
    click("Add");
    await saved();
    expect(rows()).toEqual(["Needs Limit <= 5.After extraction"]);
    expect(stored.fields.at(-1)?.field_id).toBe("h");
    click("Suggest rules");
    expect(await screen.findByText("No more rules to suggest.")).toBeTruthy();
  });

  it("says when no rules could be suggested", async () => {
    vi.spyOn(api, "suggestRules").mockRejectedValue(new Error("500: down"));
    await open("v1 · draft · no rules yet");
    click("Suggest rules");
    expect((await screen.findByRole("alert")).textContent).toContain("Rule suggestions failed");
  });

  it("shows a check without a form, whose moment can still be changed", async () => { // AC-55
    stored = schema({ fields: [A, { ...B, check_config: { ...CHECK, non_negative: true } }] });
    await open("v1 · draft · 1 rule on 2 fields");
    expect(screen.getByText("This rule can be read and deleted here, not changed.")).toBeTruthy();
    click("Edit rule");
    expect(screen.queryByLabelText("Field")).toBeNull();
    fireEvent.click(screen.getByRole("radio", { name: "During extraction" }));
    click("Save");
    await saved();
    expect(stored.fields[1].during_extraction).toEqual(["non_negative"]);
  });

  it("shows a formula and deletes it", async () => { // spec rule-formulas, slice 1
    const formula = { rule_id: "r1", kind: "formula" as const, test: { left: { field: "b" }, op: "<=", right: { field: "a" } }, if_broken: "note" as const };
    stored = schema({ fields: [A, { ...B, rules: [formula] }] });
    await open("v1 · draft · 1 rule on 2 fields");
    expect(rows()).toEqual(["Green capex is not larger than Total capexAfter extraction"]);
    expect(screen.getByText("The value is kept with a note. It does not go to Review.")).toBeTruthy();
    expect(screen.queryByText("This rule can be read and deleted here, not changed.")).toBeNull(); // schemaWorkbenchFormula.test.tsx changes one
    click("Edit rule");
    expect(screen.queryByLabelText("Field")).toBeNull();
    click("Delete rule");
    click("Delete rule");
    await screen.findByText(/Rule deleted\./);
    expect(fieldOf(stored.fields, "b").rules).toEqual([]);
  });

  it("makes the next version with the first change of a released schema", async () => { // AC-54c
    stored = { ...withRules(COMPARE), release_flag: true };
    await open("v1 · released · 1 rule on 2 fields · used in Argus View");
    expect(screen.queryByRole("button", { name: "Edit rule" })).toBeNull();
    click("Edit");
    click("Edit rule");
    fireEvent.click(screen.getByRole("radio", { name: "During extraction" }));
    click("Save");
    expect(await screen.findByText("v2 · draft · 1 rule on 2 fields")).toBeTruthy();
    expect(rows()).toEqual(["Green capex is not larger than Total capexDuring extraction"]);
  });

  it("keeps the form when the save is refused, and asks before it is dropped", async () => {
    stored = withRules(COMPARE, form({ kind: "range", field: "a", min: "0" }));
    await open("v1 · draft · 2 rules on 2 fields");
    refuse = "Changed meanwhile.";
    fireEvent.click(screen.getByText("Green capex is not larger than Total capex", { selector: "td" }));
    click("Edit rule");
    fireEvent.click(screen.getByRole("radio", { name: "During extraction" }));
    click("Save");
    expect((await screen.findByRole("alert")).textContent).toBe("Changed meanwhile.");
    fireEvent.click(screen.getByText("Total capex is at least 0 EUR", { selector: "td" }));
    expect(screen.getByRole("alertdialog", { name: "Discard your changes?" })).toBeTruthy();
    click("Discard");
    expect(screen.getByRole("heading", { name: "Rule" })).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("only shows the rules to a viewer, and leads back to the fields", async () => { // AC-87b
    role = "viewer";
    stored = withRules(COMPARE);
    await open("v1 · draft · 1 rule on 2 fields");
    expect(screen.getAllByRole("button").map((b) => b.textContent)).toEqual(["Fields"]);
    click("Fields");
    expect(await screen.findByRole("table", { name: "Fields" })).toBeTruthy();
    click("Rules");
    await waitFor(() => expect(screen.getByTestId("path").textContent).toBe("/transition/workbench/sch_s/rules"));
  });
});
