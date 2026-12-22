import assert from "node:assert/strict";
import test from "node:test";
import { copySchema, fieldTags, newSchemaId, prepareSave, schemaChanges, taxonomyOfSchemaId, termKey } from "../src/features/data_hub/definitions/schemaEdit.ts";
import type { DataPointSchema, FieldDefinition } from "../src/types.ts";

const field = (id: string, over: Partial<FieldDefinition> = {}): FieldDefinition => ({
  field_id: id, name: id, description: "d", data_type: "string", extraction_instructions: "i", required: false,
  source_doc_types: [], seed_keywords: [], version: 1, status: "released", ...over,
});
const schema = (fields: FieldDefinition[], over: Partial<DataPointSchema> = {}): DataPointSchema =>
  ({ schema_id: "sch_a", name: "Alpha", description: "", created_at: "", version: 1, release_flag: true, fields, ...over });

test("changes name the added, removed and changed fields and the attributes that differ, never the lifecycle", () => {
  const before = schema([field("f1"), field("f2"), field("f3")]);
  const after = schema([field("f1", { version: 2, status: "draft", effective_from: "2026-12-01" }), field("f2", { extraction_instructions: "Use table 4.", unit: "%" }), field("f4")], { version: 2 });
  const changes = schemaChanges(before, after);
  assert.deepEqual(changes.added.map((f) => f.field_id), ["f4"]);
  assert.deepEqual(changes.removed.map((f) => f.field_id), ["f3"]);
  assert.deepEqual(changes.changed.map((c) => [c.field.field_id, c.attributes]), [["f2", ["extraction_instructions", "unit"]]]);
  assert.deepEqual([...fieldTags(changes)], [["f4", "new"], ["f2", "changed"]]);
});

test("a save sends the next version of a changed field, keeps an unchanged one and starts a new one at 1 (AC-107)", () => {
  const latest = schema([field("f1", { version: 2, name: "F1 new" }), field("f2", { version: 3 })], { version: 2 });
  const draft = schema([field("f1", { name: "F1" }), field("f2"), field("f3", { version: 7 })]);
  const sent = prepareSave(draft, latest, new Set());
  assert.deepEqual(sent.fields.map((f) => [f.field_id, f.version, f.status]), [["f1", 3, "draft"], ["f2", 3, "released"], ["f3", 1, "draft"]]);
  assert.deepEqual(prepareSave(draft, null, new Set()).fields.map((f) => f.version), [1, 1, 7]);
});

test("a save drops the graph terms the editor left out, and a graph term no longer in the seed keywords", () => {
  const f = field("f1", { seed_keywords: ["a", "PEM stack", "stack"], graph_keywords: ["PEM stack", "stack", "gone"] });
  const sent = prepareSave(schema([f]), schema([f]), new Set([termKey("f1", "PEM stack")]));
  assert.deepEqual(sent.fields[0].seed_keywords, ["a", "stack"]);
  assert.deepEqual(sent.fields[0].graph_keywords, ["stack"]);
  assert.equal(sent.fields[0].version, 2); // the left-out term is a change against the latest
  assert.equal(termKey("f1", "x"), "f1\u0000x");
});

test("a new schema's id is sch_ and the name with every run of other characters one underscore (AC-66)", () => {
  assert.equal(newSchemaId("Green  Copy!"), "sch_green_copy");
  assert.equal(newSchemaId("  Water use 2025 "), "sch_water_use_2025");
  assert.equal(newSchemaId("!!!"), "sch_");
});

test("a generated schema id names its taxonomy and version", () => {
  assert.deepEqual(taxonomyOfSchemaId("sch_tax_x_v12"), { taxonomy_id: "tax_x", version: 12 });
  assert.equal(taxonomyOfSchemaId("sch_green_lowcarbon"), null);
});

test("a copy renames every field id and every reference to one, and starts every field as a draft at version 1 (AC-65, AC-131)", () => {
  const source = schema([
    field("a", { data_type: "boolean" }),
    field("b", { data_type: "boolean", derived_rule: { all_of: ["a"], any_of: [] } }),
    field("c", { data_type: "number", planned_field_id: "d", check_config: { part_of: "d", sum_of: ["a"], le_of: ["d"], sum_target_field: "d", ratio_of: ["d", "d"] } as never }),
    field("d", { data_type: "number", rules: [
      { rule_id: "r1", kind: "threshold", conditions: [{ field: "c", op: ">=", value: 1 }] },
      { rule_id: "r2", kind: "computed", formula: "sum", inputs: ["c", "outside"] },
      { rule_id: "r3", kind: "requires", field: "a", equals: true },
    ] }),
  ], { version: 4 });
  const copy = copySchema(source, "sch_green_copy", "Green copy");
  assert.deepEqual([copy.schema_id, copy.name, copy.version, copy.release_flag], ["sch_green_copy", "Green copy", 1, false]);
  assert.deepEqual(copy.fields.map((f) => f.field_id), ["green_copy_a", "green_copy_b", "green_copy_c", "green_copy_d"]);
  assert.ok(copy.fields.every((f) => f.version === 1 && f.status === "draft" && f.effective_from === null));
  const [, b, c, d] = copy.fields;
  assert.deepEqual(b.derived_rule?.all_of, ["green_copy_a"]);
  assert.deepEqual([c.planned_field_id, c.check_config?.part_of, c.check_config?.sum_of, c.check_config?.le_of, c.check_config?.sum_target_field, c.check_config?.ratio_of],
    ["green_copy_d", "green_copy_d", ["green_copy_a"], ["green_copy_d"], "green_copy_d", ["green_copy_d", "green_copy_d"]]);
  assert.deepEqual(d.rules, [
    { rule_id: "r1", kind: "threshold", conditions: [{ field: "green_copy_c", op: ">=", value: 1 }] },
    { rule_id: "r2", kind: "computed", formula: "sum", inputs: ["green_copy_c", "outside"] },
    { rule_id: "r3", kind: "requires", field: "green_copy_a", equals: true },
  ]);
});

test("a copy renames the inputs of a computed field", () => {
  const source = schema([
    field("a", { data_type: "number" }),
    field("b", { data_type: "number", computed_from: { formula: "quotient", inputs: ["a", "outside"], factor: 2 } }),
  ]);
  const [, b] = copySchema(source, "sch_green_copy", "Green copy").fields;
  assert.deepEqual(b.computed_from, { formula: "quotient", inputs: ["green_copy_a", "outside"], factor: 2 });
});
