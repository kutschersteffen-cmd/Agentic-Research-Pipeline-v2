import test from "node:test";
import assert from "node:assert/strict";
import { findingText } from "../src/lib/findings.ts";

test("12e: findingText", () => {  // AC-151, AC-152
  assert.equal(findingText({ stage: "qa", rule: "invalid_edit", message: "edit changes nothing" }), null);
  assert.equal(findingText({ stage: "qa", rule: "applied", message: "Shortened the headline" }), "Visual check: adjusted. Shortened the headline");
  assert.equal(
    findingText({ stage: "fit", rule: "slot_dropped", message: "Slot 'number_1' does not exist in a/b; its content was dropped." }),
    "Layout: some content did not fit this slide and was left out.",
  );
  assert.equal(findingText({ stage: "lint", rule: "exclamation", message: "Remove the exclamation mark." }), "Wording: Remove the exclamation mark.");
  assert.equal(findingText({ stage: "data", rule: "x", message: "m" }), "Data: m");
  assert.equal(findingText({ stage: "qa", rule: "x", message: "m" }), "Visual check: m");
  assert.equal(findingText({ stage: "new", rule: "x", message: "m" }), "Check: m");
});
