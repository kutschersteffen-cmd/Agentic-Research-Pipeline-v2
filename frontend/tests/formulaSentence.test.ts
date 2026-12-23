import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { copySchema } from "../src/features/data_hub/definitions/schemaEdit.ts";
import { isNoteOnly, schemaRules } from "../src/lib/fieldRules.ts";
import { formulaInputs, formulaSentence } from "../src/lib/formulaSentence.ts";
import type { DataPointSchema, FieldDefinition, FormulaRule } from "../src/types.ts";
import { fixture } from "./fixture.ts";

// Spec rule-formulas, slice 1. The backend writes the same sentences: backend/tests/test_rule_formulas.py.

const shared: { fields: FieldDefinition[]; cases: { name: string; rule: FormulaRule; sentence: string }[] } =
  JSON.parse(readFileSync(fixture("backend/tests/fixtures/rule_formulas.json"), "utf8"));

test("every formula reads as the backend writes it", () => { // AC-46
  assert.ok(shared.cases.length >= 30);
  for (const c of shared.cases) assert.equal(formulaSentence(c.rule, shared.fields), c.sentence, c.name);
});

const beforeYears: FormulaRule = {
  rule_id: "r1", kind: "formula", only_if: { left: { field: "c" }, op: "=", right: { value: "field" } },
  test: { left: { field: "b" }, op: ">", right: { calc: "+", args: [{ call: "year_before", field: "b" }, { field: "t" }] } },
  examples: [{ values: { b: 3, "b@-1": 1, "t@all": [1, 2], c: true }, expect: "kept" }],
};
const field = (field_id: string, name: string, rules: FormulaRule[] = []) => ({ field_id, name, rules }) as unknown as FieldDefinition;
const schema = { schema_id: "sch_f", name: "F", version: 1, fields: [field("b", "Green capex", [beforeYears]), field("t", "Tax capex"), field("c", "Claim")] } as DataPointSchema;

test("a formula names its fields once, the condition first", () => {
  assert.deepEqual(formulaInputs(beforeYears), ["c", "b", "t"]);
  assert.deepEqual(schemaRules(schema.fields)[0].reads, ["c", "t"]); // not the field that holds it
});

test("a copy's trees and example keys name the copy's fields", () => { // AC-44
  const [rule] = copySchema(schema, "sch_new", "New").fields[0].rules as FormulaRule[];
  assert.deepEqual(formulaInputs(rule), ["new_c", "new_b", "new_t"]);
  assert.deepEqual(rule.only_if?.right, { value: "field" });
  assert.deepEqual(rule.examples?.[0].values, { new_b: 3, "new_b@-1": 1, "new_t@all": [1, 2], new_c: true });
  assert.equal(beforeYears.examples?.[0].values.b, 3);
});

test("only a formula can leave just a note", () => {
  const noted = [field("b", "Green capex", [{ ...beforeYears, if_broken: "note" }])];
  assert.equal(isNoteOnly({ field_id: "b", key: "rule:r1" }, noted), true);
  assert.equal(isNoteOnly({ field_id: "b", key: "rule:r1" }, schema.fields), false);
  assert.equal(isNoteOnly({ field_id: "b", key: "range" }, noted), false);
});
