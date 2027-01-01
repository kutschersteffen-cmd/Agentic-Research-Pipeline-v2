import test from "node:test";
import assert from "node:assert/strict";
import { codesShown, shortTitle, sameSettings, toggledCode, toggledValues } from "../src/pages/theme-builder/settingsLogic.ts";
import type { FullScope } from "../src/pages/theme-builder/themeApi.ts";

const SCOPE: FullScope = { source_id: "p1", regions: [], sectors: [], industry_codes: [], without_code: true, search_words: true, passages: 12, reported_revenue: null, company_reading: true, link_types: true, links: null, can_find: [], must_match: [], meaning_top: 50, small_models: null, find_in: ["segments", "pages", "earlier"], near_words: true, models: "normal", schema_values: false, whole_report: false, without_report: "keep", check_anyway: [], read_again: false, profile: null, study: null };
const CODES = codesShown([{ code: "27", count: 2, title: "x" }, { code: "28", count: 2, title: "y" }, { code: "35", count: 1, title: "z" }], []);

test("saves nothing when every value is on, and keeps the last one on (AC-35)", () => {
  assert.deepEqual(toggledValues(["Europe", "Asia"], [], "Asia"), ["Europe"]);
  assert.deepEqual(toggledValues(["Europe", "Asia"], ["Europe"], "Asia"), []);
  assert.equal(toggledValues(["Europe", "Asia"], ["Europe"], "Europe"), null);
  assert.equal(toggledValues(["Europe"], [], "Europe"), null);
});

test("turns a code off and on, and saves no filter once everything is on (AC-53)", () => {
  assert.deepEqual(toggledCode(CODES, SCOPE, "28"), { industry_codes: ["27", "35"], without_code: true });
  assert.deepEqual(toggledCode(CODES, { ...SCOPE, industry_codes: ["27", "35"] }, "28"), { industry_codes: [], without_code: true });
});
test("saves every code when only 'No code' is off", () => {
  assert.deepEqual(toggledCode(CODES, SCOPE, null), { industry_codes: ["27", "28", "35"], without_code: false });
  assert.deepEqual(toggledCode(CODES, { ...SCOPE, industry_codes: ["27", "28", "35"], without_code: false }, null), { industry_codes: [], without_code: true });
});
test("never turns off the last code", () => {
  assert.equal(toggledCode(CODES, { ...SCOPE, industry_codes: ["27"] }, "27"), null);
  assert.equal(toggledCode(CODES, { ...SCOPE, industry_codes: ["27"], without_code: false }, "27"), null);
});
test("shows a saved code the index does not have, with the number 0", () => {
  assert.deepEqual(codesShown([{ code: "27", count: 2, title: "x" }], ["27", "99"]).map((c) => [c.code, c.count]), [["27", 2], ["99", 0]]);
});
test("shortens a title", () => {
  assert.equal(shortTitle("Manufacture of electrical equipment"), "Electrical equipment");
  assert.equal(shortTitle("Electricity supply"), "Electricity supply");
});

test("compares lists without their order", () => {
  assert.equal(sameSettings({ ...SCOPE, regions: ["a", "b"] }, { ...SCOPE, regions: ["b", "a"] }), true);
  assert.equal(sameSettings(SCOPE, { ...SCOPE, passages: 24 }), false);
  assert.equal(sameSettings(SCOPE, { ...SCOPE, link_types: false }), false);
  assert.equal(sameSettings(SCOPE, { ...SCOPE, links: ["makes"] }), false);
  assert.equal(sameSettings({ ...SCOPE, links: ["makes", "uses"] }, { ...SCOPE, links: ["uses", "makes"] }), true);
});

test("sees a change of the ways, the models and the other settings of a run", () => {
  for (const change of [{ can_find: ["meaning"] }, { must_match: ["segments"] }, { meaning_top: 100 }, { small_models: true }, { find_in: ["pages"] }, { near_words: false }, { models: "max" }, { schema_values: true }, { whole_report: true }, { without_report: "leave_out" }])
    assert.equal(sameSettings(SCOPE, { ...SCOPE, ...change } as FullScope), false, JSON.stringify(change));
  assert.equal(sameSettings({ ...SCOPE, find_in: ["segments", "pages"] }, { ...SCOPE, find_in: ["pages", "segments"] }), true);
});
