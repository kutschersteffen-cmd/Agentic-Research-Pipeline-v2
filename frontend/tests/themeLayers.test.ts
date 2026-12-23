import test from "node:test";
import assert from "node:assert/strict";
import { errorDetail } from "../src/lib/themeLayers.ts";

test("errorDetail drops the status prefix", () => {
  assert.equal(errorDetail(new Error("503: company graph not configured: set ARP_NEO4J_URI")), "company graph not configured: set ARP_NEO4J_URI");
  assert.equal(errorDetail(new Error("Failed to fetch")), "Failed to fetch");
});
