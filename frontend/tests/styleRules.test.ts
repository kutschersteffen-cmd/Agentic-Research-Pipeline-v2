import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";

// shadcn-look, AC-12: the size of a button and the font of a column head are stated once; no screen brings back the old ones.
const SRC = new URL("../src/", import.meta.url);
const RULES = readdirSync(SRC, { recursive: true, encoding: "utf8" })
  .filter((file) => file.endsWith(".css"))
  .flatMap((file) => {
    const css = readFileSync(new URL(file, SRC), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
    return [...css.matchAll(/([^{};]+)\{([^{}]*)\}/g)].map((m) => ({ file, selector: m[1].replace(/\s+/g, " ").trim(), body: m[2] }));
  });
/** What a selector names, without what its :not() leaves out. */
const named = (selector: string) => {
  let s = selector;
  for (let before = ""; before !== s;) { before = s; s = s.replace(/:not\((?:[^()]|\([^()]*\))*\)/g, ""); }
  return s;
};

/** Buttons that keep 13px, each with its reason. */
const SMALL: [RegExp, string][] = [
  [/link-button|\.ask-full|\.vo-open/, "a link in a line of 13px text"],
  [/\.seg |\.chips |\.theme-switch /, "a toggle bar or a filter chip"],
  [/\.ask-tabs button/, "the tabs of the Ask panel"],
  [/\.dk-cats > button/, "a tab with two lines"],
  [/\.vo-grid td > button/, "a cell of the scoring grid"],
  [/\.rv-passages li button/, "a row of a list"],
  [/\.defs-preview button|\.swb-delete/, "a link inside a form of the Schema Workbench"],
];

test("sl_ac12_no_button_with_13px_text", () => {
  const found = RULES.filter(({ selector, body }) => /\bbutton\b|\.[\w-]*(btn|button)\b/.test(named(selector)) && /font(-size)?:[^;]*(\b13px|--text-xs)/.test(body));
  assert.deepEqual(found.filter(({ selector }) => !SMALL.some(([kept]) => kept.test(named(selector)))).map((r) => `${r.file}: ${r.selector}`), []);
  for (const [kept, reason] of SMALL) assert.ok(found.some(({ selector }) => kept.test(named(selector))), `nothing left for "${reason}": take it off the list`);
});

test("sl_ac12_no_mono_column_head", () => {
  const found = RULES.filter(({ selector, body }) => /\bth\b|\bthead\b/.test(named(selector)) && /font[^;]*--font-mono/.test(body));
  assert.deepEqual(found.map((r) => `${r.file}: ${r.selector}`), []);
});

// A text link gets its 24px from padding that an equal negative margin gives back, so no text moves (spec recheck-findings, slice 2).
test("text_links_grow_without_moving_text", () => {
  const links = RULES.filter(({ file, selector }) => file.endsWith("targets.css") && selector.includes("a:not([class])"));
  assert.equal(links.length, 1);
  assert.match(links[0].body, /padding-block: 3\.5px; margin-block: -3\.5px/);
});

// A flex box drops the white space between its children, so the Argus results read "1,596 EUR m2024in review".
test("run_cell_keeps_value_and_status_apart", () => {
  const cells = RULES.filter(({ file, selector }) => file.endsWith("targets.css") && /\.run-cell\b/.test(selector));
  assert.ok(cells.some(({ body }) => /display: inline-flex/.test(body)) && cells.some(({ body }) => /\bgap: 0\.3em/.test(body)));
});

// Same cause: "Elect Director Norma B.Clayton" on the ballot, and the company centred over its value name in the Theme Lab review.
test("picks_keep_words_apart_and_names_left", () => {
  const targets = RULES.filter(({ file }) => file.endsWith("targets.css"));
  assert.ok(targets.some(({ selector, body }) => /\.pd-pick$/.test(selector.trim()) && /display: inline-block/.test(body)));
  assert.ok(targets.some(({ selector, body }) => /\.tl-pick:has\(\.tl-value-name\)/.test(selector) && /align-items: flex-start/.test(body)));
});
