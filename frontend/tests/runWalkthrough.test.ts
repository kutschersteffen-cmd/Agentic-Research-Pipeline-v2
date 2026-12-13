// walkthrough-pages slice 3: the pure helpers behind the whole-run filters, the status dots and the page lines.
import assert from "node:assert/strict";
import { test } from "node:test";
import { filtersFromSearch, searchOf, statusOf, worstStatus, costOf, showingLine, NO_FILTERS } from "../src/lib/runWalkthrough.ts";
import { markText, pageLabel, startPages } from "../src/lib/walkthrough.ts";
import type { RunWalkthrough, WalkthroughPassage } from "../src/types.ts";

const cell = (o: Record<string, unknown>) => ({ field: "F", field_id: "f", company: "A", company_id: "a", period_end: "2025-12-31", seconds: 1, steps: {}, status: "accepted", cost_usd: null, grouped: false, ...o }) as RunWalkthrough["cells"][number];

test("filters round-trip through the hash query, empty ones left out", () => {
  assert.equal(searchOf(NO_FILTERS), "");
  assert.equal(searchOf({ company: "a", field: "", status: "needs_you", min_cost: "0.5" }), "?company=a&status=needs_you&min_cost=0.5");
  assert.deepEqual(filtersFromSearch("?status=needs_you&company=a"), { company: "a", field: "", status: "needs_you", min_cost: "" });
  assert.deepEqual(filtersFromSearch(""), NO_FILTERS);
});

test("a cell with several periods shows needs_you, then rejected, not_found, accepted", () => {
  const s = (...x: string[]) => worstStatus(x.map((status) => cell({ status })));
  assert.equal(s("accepted", "not_found", "rejected"), "rejected");
  assert.equal(s("accepted", "not_found"), "not_found");
  assert.equal(s("accepted", "needs_you", "rejected"), "needs_you");
  assert.equal(s("accepted"), "accepted");
});

test("cost: the first known figure with four decimals, a dash when none, shared call when grouped", () => {
  assert.equal(costOf([cell({ cost_usd: null }), cell({ cost_usd: 0.0123456 })]), "$0.0123");
  assert.equal(costOf([cell({})]), "—");
  assert.equal(costOf([cell({ cost_usd: 0.01, grouped: true })]), "$0.0100 shared call");
  assert.equal(costOf([cell({ grouped: true })]), "— shared call");
});

test("status in words: one period alone, several by period", () => {
  assert.equal(statusOf([cell({ status: "needs_you" })]), "Needs you");
  assert.equal(statusOf([cell({ period_end: "2025-12-31", status: "needs_you" }), cell({ period_end: "2024-12-31", status: "accepted" })]), "2024: Accepted · 2025: Needs you");
});

test("showing line", () => {
  const w = { cells: [cell({}), cell({})], values: 60, truncated: false, matching: 2 };
  assert.equal(showingLine(w), "Showing 2 of 60 values");
  assert.equal(showingLine({ ...w, truncated: true, matching: 2400 }), "Showing the first 2,000 of 2,400 matching values. Narrow the filters.");
});

const p = (o: Partial<WalkthroughPassage>) => ({ rank: 1, doc_id: "d", doc_title: null, section: null, char_start: 0, char_end: 1, text: null, ...o }) as WalkthroughPassage;

test("page labels, thumbnail pages and the text to box", () => {
  assert.equal(pageLabel(p({ page_start: 2, page_end: 2 })), "p. 2");
  assert.equal(pageLabel(p({ page_start: 2, page_end: 3 })), "pp. 2–3");
  assert.equal(pageLabel(p({ page_start: null })), "");
  assert.equal(pageLabel(p({})), "");
  assert.deepEqual(startPages([p({ page_start: 3 }), p({ page_start: 1 }), p({ page_start: 3 }), p({ doc_id: "e", page_start: 9 }), p({ page_start: null })], "d"), [1, 3]);
  assert.equal(markText("Scope 1 was 61.4 Mt in 2025.", ["was 61.4", "x"]), "was 61.4");
  // the row's first citation only: a later one the passage holds does not count
  assert.equal(markText("Scope 1 was 61.4 Mt in 2025.", ["not here", "was 61.4"]), "Scope 1 was 61.4 Mt in 2025.");
  assert.equal(markText("Scope 1 was 61.4 Mt in 2025.", ["not here"]), "Scope 1 was 61.4 Mt in 2025.");
  const long = "word ".repeat(40);
  assert.equal(markText(long, []), long.slice(0, 120).slice(0, long.slice(0, 120).lastIndexOf(" ")));
});
