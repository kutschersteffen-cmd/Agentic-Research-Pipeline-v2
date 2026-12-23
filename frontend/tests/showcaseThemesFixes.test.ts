// Showcase fixes, R&D Lab screens (spec showcase-themes-fixes, PR 1): the wording and rules behind the pages.
import { test } from "node:test";
import assert from "node:assert/strict";
import { savedDraftLine, webSourceUrl } from "../src/lib/themeBuilder.ts";
import { runGone } from "../src/lib/runs.ts";
import type { ResearchRound } from "../src/types.ts";

const round = (over: Partial<ResearchRound>): ResearchRound => ({
  round: 1, taxonomy_version: 1, plan_status: "proposal_failed", proposal_run_id: null, plan_approved_by: null,
  plan_approved_at: null, sources: [], note: null, note_run_id: null, search_unreachable: false, ...over,
});

test("saved draft line", () => {  // AC-37
  assert.equal(savedDraftLine("Grid"),
    'Saved as draft "Grid". Ratify it and release its schema in Taxonomies, then come back and run it.');
});

test("a citation links to its web source only for http(s) and only without a stored file", () => {  // AC-40, AC-41, AC-113
  assert.equal(webSourceUrl({ source_filename: null, source_url: "https://www.sec.gov/x.htm" }), "https://www.sec.gov/x.htm");
  assert.equal(webSourceUrl({ source_filename: null, source_url: null }), null);
  assert.equal(webSourceUrl({ source_filename: null, source_url: "javascript:alert(1)" }), null);
  assert.equal(webSourceUrl({ source_filename: "r.pdf", source_url: "https://x.org/r.pdf" }), null);
});

test("a 404 poll means the run is gone; other errors are not", () => {  // AC-45, AC-116
  assert.equal(runGone("404: Run not found"), true);
  assert.equal(runGone("500: Internal Server Error"), false);
});
