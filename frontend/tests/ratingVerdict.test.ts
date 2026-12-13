import { test } from "node:test";
import assert from "node:assert/strict";
import { comparedWith, ruleText } from "../src/lib/ratingVerdict.ts";
import type { RuleBlock } from "../src/lib/ratingBoard.ts";

// Rating builder 2, slice 4 (docs/superpowers/specs/2026-12-06-rating-builder-2.md): the verdict screen's wording.

const rule = (over: Partial<RuleBlock>): RuleBlock => ({ type: "cap", field_id: "f", op: "=", value: false, at_most: "BB", bands: 1, ...over });

test("ruleText reads a cap on a yes/no field and a notch on a number or a list", () => {
  assert.equal(ruleText(rule({}), "Net-zero target"), "cap: Net-zero target is no, at most BB");
  assert.equal(ruleText(rule({ type: "notch", op: "<", value: 15, bands: 2 }), "Intensity"), "notch: Intensity < 15, down 2 bands");
  assert.equal(ruleText(rule({ type: "notch", op: "=", value: "validated", bands: 1 }), "SBTi"), "notch: SBTi is validated, down 1 band");
});

test("comparedWith is the latest ratified version other than this one", () => {
  const v = [{ version: 1, status: "ratified" }, { version: 2, status: "ratified" }, { version: 3, status: "draft" }];
  assert.equal(comparedWith(v, 3), 2);
  assert.equal(comparedWith(v, 2), 1);
  assert.equal(comparedWith([{ version: 1, status: "draft" }], 1), null);
});
