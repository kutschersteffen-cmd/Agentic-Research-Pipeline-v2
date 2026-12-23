import { test } from "node:test";
import assert from "node:assert/strict";
import { versioned } from "../src/lib/argusStart.ts";

test("names a schema's version once", () => {
  assert.equal(versioned("Capex", 2), "Capex v2");
  assert.equal(versioned("Electrification value chain v1", 1), "Electrification value chain v1");
  assert.equal(versioned("Electrification value chain v1", 2), "Electrification value chain v1 v2");
  assert.equal(versioned("Capex", undefined), "Capex");
});
