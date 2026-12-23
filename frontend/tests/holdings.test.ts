import test from "node:test";
import assert from "node:assert/strict";
import { parseIntakeError, previousMonth } from "../src/lib/holdings.ts";

test("parseIntakeError", () => {
  const e = parseIntakeError(new Error('422: {"message":"file rejected","errors":[{"row":3,"column":"lei","message":"x"}]}'));
  assert.equal(e.message, "file rejected");
  assert.deepEqual(e.errors, [{ row: 3, column: "lei", message: "x" }]);
  assert.deepEqual(parseIntakeError(new Error("413: File is larger")), { message: "413: File is larger", errors: [] });
});

test("previousMonth", () => {
  assert.equal(previousMonth(new Date(2026, 9, 5)), "2026-09");
  assert.equal(previousMonth(new Date(2026, 0, 31)), "2025-12");
});
