// The rules of one extraction project (spec schema-rules): what the list shows, and what its form lets a person save.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it } from "vitest";
import { RulesList } from "../src/components/RulesList";
import type { DataPointSchema, FieldDefinition, FieldRule } from "../src/types";

const field = (field_id: string, name: string, over: Partial<FieldDefinition> = {}) => ({ field_id, name, description: name, data_type: "number", unit: null, extraction_instructions: "Find it.", rules: [], ...over }) as unknown as FieldDefinition;
const EUR = { data_type: "currency_amount", unit: "EUR millions" } as const;
const R1: FieldRule = { rule_id: "R1", kind: "threshold", when: true, conditions: [{ field: "pct", op: ">=", value: 50 }, { field: "year", op: "<=", value: 2030 }] };
const RY: FieldRule = { rule_id: "RY", kind: "threshold", when: true, conditions: [{ field: "year", op: "<=", value: 2040 }] };
const FIELDS = [
  field("ambition", "Halving target", { data_type: "boolean" }), field("pct", "Target reduction", { data_type: "percentage" }), field("year", "Target year"),
  field("green", "Green capex", EUR), field("total", "Total capex", EUR), field("share", "Green capex share", { data_type: "percentage" }),
];

let stored: DataPointSchema;
function List({ first }: { first: DataPointSchema }) {
  const [schema, setSchema] = useState(first);
  stored = schema;
  return <RulesList schema={schema} onChange={setSchema} />;
}
const open = (rules: FieldRule[] = [], fields = FIELDS) => render(<List first={{ schema_id: "s", name: "F", version: 1, fields: fields.map((f) => (f.field_id === "ambition" ? { ...f, rules } : f)) } as DataPointSchema} />);
const rules = () => within(screen.getByRole("list", { name: "Rules" }));
const set = (label: string, value: string) => fireEvent.change(rules().getByLabelText(label), { target: { value } });
const press = (name: string) => fireEvent.click(rules().getByRole("button", { name }));
const canSave = () => !rules().getByRole<HTMLButtonElement>("button", { name: "Save" }).disabled;
function addRule(checked: string, kind: string) {
  fireEvent.click(screen.getByRole("button", { name: "+ Add a rule" }));
  set("Checked field", checked);
  set("Kind", kind);
}

afterEach(cleanup);

describe("the rules of a project", () => {
  it("shows an accepted rule in arrival order, and drops it without touching the fields", () => { // AC-44, AC-47
    open([R1, RY]);
    expect(rules().getAllByRole("listitem").map((li) => li.textContent)).toEqual([
      expect.stringContaining("needs Target reduction >= 50 and Target year <= 2030."), expect.stringContaining("needs Target year <= 2040."),
    ]);
    const first = within(rules().getAllByRole("listitem")[0]);
    expect(first.getByText("Accepted")).toBeTruthy();
    fireEvent.click(first.getByRole("button", { name: "Drop" }));
    expect(stored.fields.map((f) => f.field_id)).toEqual(FIELDS.map((f) => f.field_id));
    expect(stored.fields[0].rules).toEqual([RY]);
  });

  it("writes the sentence anew while a rule is edited", () => { // AC-48
    open([R1]);
    press("Edit");
    set("Condition 1 value", "40");
    expect(rules().getByText("When Halving target is YES: needs Target reduction >= 40 and Target year <= 2030.")).toBeTruthy();
    expect(stored.fields[0].rules).toEqual([R1]);
  });

  it("reads and drops a formula, but does not edit it", () => { // spec rule-formulas, AC-30d
    const formula: FieldRule = { rule_id: "F1", kind: "formula", test: { left: { field: "pct" }, op: "<=", right: { value: 100 } } };
    open([formula, RY]);
    const first = within(rules().getAllByRole("listitem")[0]);
    expect(first.getByText("Target reduction is not larger than 100")).toBeTruthy();
    expect(first.getByText("This rule can be read and dropped here, not changed.")).toBeTruthy();
    expect(first.queryByRole("button", { name: "Edit" })).toBeNull();
    fireEvent.click(first.getByRole("button", { name: "Drop" }));
    expect(stored.fields[0].rules).toEqual([RY]);
  });

  it("adds a rule", () => { // AC-54
    open();
    addRule("ambition", "threshold");
    fireEvent.change(rules().getByLabelText("When"), { target: { value: within(rules().getByLabelText("When")).getByRole<HTMLOptionElement>("option", { name: "YES" }).value } });
    set("Condition 1 field", "pct");
    set("Condition 1 operator", ">=");
    set("Condition 1 value", "50");
    press("Save");
    expect(rules().getByText("When Halving target is YES: needs Target reduction >= 50.")).toBeTruthy();
    expect(stored.fields[0].rules).toMatchObject([{ kind: "threshold", when: true, conditions: [{ field: "pct", op: ">=", value: 50 }] }]);
  });

  it("does not save a computed rule on a field without a number", () => {
    open();
    addRule("ambition", "computed");
    set("Input 1", "green");
    set("Input 2", "total");
    expect(canSave()).toBe(false);
    set("Checked field", "share");
    set("Input 1", "green");
    set("Input 2", "total");
    expect(canSave()).toBe(true);
  });

  it("leaves amounts without a unit out of a threshold", () => {
    open([], FIELDS.map((f) => (f.field_id === "green" ? { ...f, unit: null } : f)) as FieldDefinition[]);
    addRule("ambition", "threshold");
    const names = within(rules().getByLabelText("Condition 1 field")).getAllByRole("option").map((o) => o.textContent);
    expect(names).toContain("Total capex");
    expect(names).not.toContain("Green capex");
  });

  it("names the row each Remove button removes", () => {
    open();
    addRule("ambition", "threshold");
    press("Add a condition");
    for (const n of [1, 2]) expect(rules().getByRole("button", { name: `Remove condition ${n}` })).toBeTruthy();
    set("Checked field", "total");
    set("Kind", "computed");
    set("Formula", "sum");
    press("Add an input");
    expect(rules().getByRole("button", { name: "Remove input 3" })).toBeTruthy();
  });
});
