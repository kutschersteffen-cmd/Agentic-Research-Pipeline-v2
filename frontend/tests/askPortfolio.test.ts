import test from "node:test";
import assert from "node:assert/strict";
import { snapshotLine } from "../src/lib/askPortfolio.ts";

test("snapshotLine", () => {
  assert.equal(snapshotLine(["2026-04-30"]), "Snapshot used: 2026-04-30");
  assert.equal(snapshotLine(["2026-04-30", "2026-07-31"]), "Snapshots used: 2026-04-30, 2026-07-31");
  assert.equal(snapshotLine([]), null);
});
