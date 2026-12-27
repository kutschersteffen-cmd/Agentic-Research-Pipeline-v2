// Date and briefing file name helpers of the company page.
import test from "node:test";
import assert from "node:assert/strict";
import { briefFileName, dayMonth } from "../src/lib/issuer360.ts";

test("dates read d Mon yyyy", () => {
  assert.equal(dayMonth("2025-05-14"), "14 May 2025");
  assert.equal(dayMonth("2026-03-01T00:00:00+00:00"), "1 Mar 2026");
  assert.equal(dayMonth(null), "—");
});

test("the briefing downloads as <issuer name> briefing.md", () => {
  assert.equal(briefFileName("Test Corp"), "Test Corp briefing.md");
});
