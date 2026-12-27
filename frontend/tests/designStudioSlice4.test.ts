// Spec design-studio-redesign slice 4 (AC-82): where the old Portfolio Monitor goes.
import test from "node:test";
import assert from "node:assert/strict";
import { redirectHash } from "../src/lib/nav.ts";

test("the old Portfolio Monitor addresses land on the StewardIQ companies (spec stewardiq-stewardos, slice 8; new-screens, slice 9)", () => {
  for (const from of ["#/portfolioMonitor", "#/stewardiq/monitor"]) assert.equal(redirectHash(from), "#/stewardiq/companies", from);
});
