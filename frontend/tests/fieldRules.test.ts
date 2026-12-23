import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { copySchema } from "../src/features/data_hub/definitions/schemaEdit.ts";
import { schemaRules } from "../src/lib/fieldRules.ts";
import type { DataPointSchema, FieldDefinition } from "../src/types.ts";
import { fixture } from "./fixture.ts";

const shared: { schema: DataPointSchema; rules: unknown[] } = JSON.parse(readFileSync(fixture("backend/tests/fixtures/field_rules.json"), "utf8"));

test("the list is the one the backend asks and tests with", () => { // AC-56
  assert.deepEqual(schemaRules(shared.schema.fields), shared.rules);
});

test("a rule names a field that is gone by its id", () => {
  const field = { ...shared.schema.fields[0], check_config: { le_of: ["gone"] } } as FieldDefinition;
  assert.equal(schemaRules([field])[0].sentence, "Total capex is not larger than gone");
});

test("a copy's marks name the copy's fields", () => { // AC-33
  const green = copySchema(shared.schema, "sch_new", "New").fields[1];
  assert.deepEqual(green.check_config?.le_of, ["new_total", "new_budget"]);
  assert.deepEqual(green.during_extraction, ["le_of:new_total", "rule:r1"]);
});
