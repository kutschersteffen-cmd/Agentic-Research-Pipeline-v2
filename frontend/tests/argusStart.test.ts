import { test } from "node:test";
import assert from "node:assert/strict";
import { label } from "../src/lib/argusStart.ts";

test("a run is named by its schema, by Transition Plan, or by the start of its id", () => {
  const run = (run_type: string, params: Record<string, unknown> = {}) => ({ run_id: "abcdef123456", run_type, params }) as never;
  assert.equal(label(run("extraction", { schema_name: "Green capex", schema_version: "s:v2" })), "Green capex v2");
  assert.equal(label(run("extraction", { schema_name: "Green capex v2", schema_version: "s:v2" })), "Green capex v2");
  assert.equal(label(run("extraction")), "Extraction");
  assert.equal(label(run("transition_plan")), "Transition Plan");
  assert.equal(label(run("theme")), "abcdef12");
});
