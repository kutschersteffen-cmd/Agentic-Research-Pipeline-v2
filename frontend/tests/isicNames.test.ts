import test from "node:test";
import assert from "node:assert/strict";
import { isicName } from "../src/lib/isicNames.ts";

test("a sector code reads as its name, an unknown one keeps its number", () => {
  assert.equal(isicName("061"), "Extraction of crude petroleum");
  assert.equal(isicName(" 062 "), "Extraction of natural gas");
  assert.equal(isicName("9999"), "ISIC 9999");
});
