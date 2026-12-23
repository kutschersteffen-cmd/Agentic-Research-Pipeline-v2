import test from "node:test";
import assert from "node:assert/strict";
import { editedText, matchesTile, valueOrigin } from "../src/lib/stagedFlow.ts";
import type { ReviewDecision } from "../src/types.ts";

const dec = (decision: ReviewDecision["decision"]): ReviewDecision => ({ item_key: "k", decision, decided_at: "" });

test("valueOrigin", () => {
  assert.equal(valueOrigin(undefined), "system");
  assert.equal(valueOrigin(dec("approve")), "system");
  assert.equal(valueOrigin(dec("edit")), "edited");
});

test("matchesTile follows the tile semantics", () => {
  const d = (decision: ReviewDecision["decision"], value?: unknown) =>
    ({ item_key: "k", decision, decided_at: "t", edited_value: value === undefined ? null : { value } }) as ReviewDecision;
  assert.equal(matchesTile(null, false), true);
  assert.equal(matchesTile("flagged", true, d("approve")), true);
  assert.equal(matchesTile("flagged", false), false);
  assert.equal(matchesTile("pending", true), true);
  assert.equal(matchesTile("pending", true, d("reject")), false);
  assert.equal(matchesTile("pending", false), false);
  assert.equal(matchesTile("edited", true, d("edit")), true);
  assert.equal(matchesTile("approved", true, d("edit")), false);
  assert.equal(matchesTile("rejected", true), false);
  assert.equal(editedText(d("edit", 5)), "5");
  assert.equal(editedText(d("approve")), undefined);
});

test("correct reads like edit", () => {
  const d = { item_key: "k", decision: "correct", corrected_value: { value: 5 }, decided_at: "" } as ReviewDecision;
  assert.equal(editedText(d), "5");
});
