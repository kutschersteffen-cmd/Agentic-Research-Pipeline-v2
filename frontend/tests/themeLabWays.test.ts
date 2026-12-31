import test from "node:test";
import assert from "node:assert/strict";
import { PRESETS, choiceLine, levelOf, setLevel, type Level, type Way } from "../src/pages/theme-lab/search/ways.ts";
import { SEARCHES, keptIn, numbersOf } from "../src/pages/theme-lab/search/stages.ts";
import type { ScopeNow } from "../src/pages/theme-lab/useScope.ts";
import type { ThemeCompanies, ThemeState } from "../src/pages/theme-builder/themeApi.ts";

const NONE: ScopeNow = {
  source_id: "p1", regions: [], sectors: [], industry_codes: [], without_code: true, search_words: false, passages: 12, reported_revenue: null, company_reading: true, link_types: true, links: null,
  can_find: [], must_match: [], meaning_top: 50, small_models: null, find_in: ["segments", "pages", "earlier"], near_words: true, models: "normal", whole_report: false, without_report: "keep",
  check_anyway: [], read_again: false, profile: null, study: null, search_chosen: true,
};
const CODES = ["27", "28"];
const apply = (scope: ScopeNow, way: Way, level: Level): ScopeNow => ({ ...scope, ...setLevel(scope, way, level, CODES) }) as ScopeNow;

test("reads every way as Off, Include or Require, and writes it back the same (AC-54, AC-55, AC-56)", () => {
  for (const way of ["words", "meaning", "code", "segments", "chain"] as const) {
    for (const level of ["include", "require", "off"] as const) {
      const scope = apply(apply(NONE, way, "include"), way, level);
      assert.equal(levelOf(scope, way), level, `${way} ${level}`);
    }
  }
});

test("a way is never Include and Require at once, and the words follow the rules of the server", () => {
  const scope = apply(apply(apply(NONE, "words", "include"), "meaning", "require"), "words", "require");
  assert.deepEqual([scope.search_words, scope.can_find, scope.must_match], [true, [], ["meaning"]]); // "words" in can_find would be refused with search_words on
  const industry = apply(NONE, "code", "include");
  assert.deepEqual([industry.industry_codes, industry.can_find], [CODES, ["code"]]); // Include needs a code, so all codes of the index go in
  assert.deepEqual(apply(industry, "code", "require").can_find, []);
  assert.deepEqual(apply({ ...industry, industry_codes: ["28"] }, "code", "require").industry_codes, ["28"]); // the codes the analyst chose stay
  assert.deepEqual([apply(industry, "code", "off").industry_codes, apply(industry, "code", "off").without_code], [[], true]);
});

test("the three searches set stage 3 and nothing else, and the page tells them apart (AC-54, AC-55)", () => {
  const narrow = { ...NONE, ...PRESETS.narrow } as ScopeNow;
  const wide = { ...NONE, ...PRESETS.wide } as ScopeNow;
  const every = { ...NONE, ...PRESETS.every } as ScopeNow;
  assert.deepEqual(["words", "meaning", "code", "segments", "chain"].map((w) => levelOf(narrow, w as Way)), ["require", "off", "off", "off", "off"]);
  assert.deepEqual(["words", "meaning", "code", "segments", "chain"].map((w) => levelOf(wide, w as Way)), ["include", "include", "off", "include", "include"]);
  assert.deepEqual(["words", "meaning", "code", "segments", "chain"].map((w) => levelOf(every, w as Way)), ["off", "off", "off", "off", "off"]);
  assert.equal(wide.meaning_top, 50);
  assert.ok(SEARCHES.every((s) => PRESETS[s].near_words === true && !("passages" in PRESETS[s]) && !("models" in PRESETS[s])));
});

test("the line below stage 3 says what the choices mean together (AC-58, AC-59)", () => {
  assert.equal(choiceLine({ ...NONE, ...PRESETS.narrow } as ScopeNow), "A company needs: search words.");
  assert.equal(choiceLine(apply({ ...NONE, ...PRESETS.narrow } as ScopeNow, "segments", "include")), "A company needs: search words. “Include” has no effect beside “Require”.");
  assert.equal(choiceLine({ ...NONE, ...PRESETS.wide } as ScopeNow), "One hit is enough: search words, similar meaning, reported segments, supply chain.");
  assert.equal(choiceLine({ ...NONE, ...PRESETS.every } as ScopeNow), "The model reads every report.");
  assert.equal(choiceLine(apply(apply({ ...NONE, ...PRESETS.narrow } as ScopeNow, "meaning", "require"), "code", "require")), "A company needs: search words and similar meaning and industry.");
});

const listOf = (ids: string[]) => ({ rows: ids.map((company_id) => ({ company_id })) }) as unknown as ThemeCompanies;
const cover = (company_id: string, reports: number, values: number, fetchable = false) => ({ company_id, reports, values, fetchable, newest_report: null, oldest_report: null, newest_value: null, oldest_value: null });

test("stage 2 counts only the companies that pass the filters (AC-69)", () => {
  const numbers = numbersOf(listOf(["a", "b", "c", "d", "e"]), [cover("a", 1, 0), cover("b", 0, 3), cover("c", 0, 0, true), cover("d", 2, 1), cover("e", 0, 0), cover("f", 1, 0)]);
  assert.deepEqual(numbers, { companies: 5, report: 2, ledger: 1, neither: 2, fetchable: 1 });
  assert.deepEqual(numbersOf(listOf(["a"]), undefined), { companies: 1, report: 0, ledger: 0, neither: 0, fetchable: 0 });
});

test("a list that is kept in reviews, or a review of another version, blocks a run and says why (AC-125)", () => {
  const theme = (over: Partial<ThemeState>) => ({ version: 2, reviews: "none", last_approved: null, open_review: null, ...over }) as ThemeState;
  assert.equal(keptIn(theme({})), null);
  assert.equal(keptIn(theme({ reviews: "can_start" })), null); // no approved list yet: nothing is kept
  assert.deepEqual(keptIn(theme({ reviews: "can_start", last_approved: { version: 1, approved_at: "x", count: 4 } })), { text: "This list is kept in reviews. Start the next review first.", toChanges: true });
  assert.equal(keptIn(theme({ reviews: "open", open_review: { name: "Q1", review_id: "r", version: 2 } })), null);
  assert.equal(keptIn(theme({ reviews: "open", open_review: { name: "Q1", review_id: "r", version: 1 } }))?.text, 'The review "Q1" works on version 1.');
});
