import test from "node:test";
import assert from "node:assert/strict";
import { fmt, isDemoIssue } from "../src/lib/engagement.ts";

// Stewardship screens polish (spec stewardship-screens-polish, PR B).

test("fmt turns codes into words (B9)", () => {
  assert.equal(fmt("not_achieved"), "not achieved");
  assert.equal(fmt("in_progress"), "in progress");
});

test("isDemoIssue looks at the issue and every objective (B10)", () => {
  assert.equal(isDemoIssue({ data_source: null, objectives: [{ source: null }, { source: "mock_voice_seed" }] as never }), true);
  assert.equal(isDemoIssue({ data_source: "npx_urth_demo", objectives: [] }), true);
  assert.equal(isDemoIssue({ data_source: null, objectives: [{ source: null }] as never }), false);
});

