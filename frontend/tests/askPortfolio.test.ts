import test from "node:test";
import assert from "node:assert/strict";
import { formatEur, snapshotLine } from "../src/lib/askPortfolio.ts";

test("snapshotLine", () => {
  assert.equal(snapshotLine(["2026-04-30"]), "Snapshot used: 2026-04-30");
  assert.equal(snapshotLine(["2026-04-30", "2026-07-31"]), "Snapshots used: 2026-04-30, 2026-07-31");
  assert.equal(snapshotLine([]), null);
});

test("formatEur writes figures the same way whatever the browser's language", () => {
  assert.equal(formatEur(1234567.8), "1,234,568");
  assert.equal(formatEur(1234567890, "millions"), "1,234.57");
});
