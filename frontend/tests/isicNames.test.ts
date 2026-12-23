import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { isicName, SECTORS } from "../src/lib/isicNames.ts";

test("a sector code reads as its name, an unknown one keeps its number", () => {
  assert.equal(isicName("061"), "Oil extraction");
  assert.equal(isicName(" 062 "), "Gas extraction");
  assert.equal(isicName("9999"), "ISIC 9999");
});

test("the sectors to choose from hold every ISIC division once", () => { // schema-workbench-more-settings AC-36
  const csv = readFileSync(new URL("../../backend/arp/emerging_themes/reference/isic4_divisions.csv", import.meta.url), "utf8");
  const divisions = csv.trim().split(/\r?\n/).slice(1).map((line) => line.split(",")[0]);
  assert.equal(divisions.length, 88);
  assert.deepEqual(SECTORS.map(([code]) => code).filter((code) => code.length === 2), divisions.sort());
});
