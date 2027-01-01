import { test } from "node:test";
import assert from "node:assert/strict";
import { setupTarget, documentsText, draftHint, extractedBeforeText, flowHref, identifierList, identityStatus, matchedText, readingText, searchStatusText } from "../src/lib/argusFlow.ts";
import type { FlowRow } from "../src/types.ts";

const row = (r: Partial<FlowRow>): FlowRow =>
  ({ company_id: "c", central_id: null, name: "C", identifiers: {}, master_identifiers: {}, sector: null, country: null, problem: null,
    extracted_before: null, documents: 0, document_types: [], ...r }) as FlowRow;

test("flow href", () => {
  assert.equal(flowHref("f1", 3), "#/argus/f1/3");
});

test("extracted before and documents read as the spec writes them", () => {
  assert.equal(extractedBeforeText({ label: "S v2", date: "2026-10-01", approved: 3, waiting: 1 }), "S v2\u20031 Oct 2026\u20033 approved\u20031 waiting");
  assert.equal(extractedBeforeText(null), "Never");
  assert.equal(documentsText(2, ["annual", "sustainability"]), "2 (annual, sustainability)");
  assert.equal(documentsText(0, []), "None");
});

test("identifiers: the company's own first, then master ones not already shown; the user's own id is left out", () => {
  const r = row({ identifiers: { LEI: ["L1"], USER: ["AAPL-X"] }, master_identifiers: { LEI: ["L1"], ISIN: ["US1"], USER: ["AAPL-X"] } });
  assert.deepEqual(identifierList(r), ["LEI L1", "ISIN US1"]);
});

test("step 2 continue counts kept files and their companies", async () => {
  const { continueFilesLabel, defaultReportingYear } = await import("../src/lib/argusFlow.ts");
  const f = (company_id: string, state: "kept" | "removed" | null) => ({ company_id, state }) as never;
  assert.deepEqual(continueFilesLabel([f("a", "kept"), f("a", "kept"), f("b", "kept"), f("c", "kept"), f("c", "kept"), f("c", "kept"), f("c", "kept"), f("d", "removed"), f("e", null)]),
    { text: "Continue with 7 files for 3 companies", disabled: false });
  assert.deepEqual(continueFilesLabel([f("a", "kept")]), { text: "Continue with 1 file for 1 company", disabled: false });
  assert.deepEqual(continueFilesLabel([f("a", "removed")]), { text: "No file kept yet", disabled: true });
  assert.equal(defaultReportingYear(new Date(2026, 10, 9)), 2025);
  assert.equal(defaultReportingYear(new Date(2027, 0, 1)), 2025);  // most reports for 2026 come out in spring
  assert.equal(defaultReportingYear(new Date(2027, 2, 31)), 2025);
  assert.equal(defaultReportingYear(new Date(2027, 3, 1)), 2026);
});

test("the repeat gate of step 3", async () => {
  const { canStart } = await import("../src/lib/argusFlow.ts");
  const same = { company_id: "a", kind: "same" } as never, added = { company_id: "b", kind: "added" } as never;
  assert.equal(canStart([same, added], {}), false);  // AC-32
  assert.equal(canStart([same, added], { a: "skip" }), true);
  assert.equal(canStart([added], {}), true);
});

test("the picker lists only each schema's newest version", async () => {
  const { newestVersions } = await import("../src/lib/argusFlow.ts");
  const s = (schema_id: string, version: number, name = schema_id) => ({ schema_id, version, name, release_flag: false });
  assert.deepEqual(newestVersions([s("a", 1), s("b", 1, "B"), s("a", 3), s("a", 2)]).map((x) => [x.schema_id, x.version]), [["a", 3], ["b", 1]]);
});

test("a hand-over clicked twice while the first is in flight starts one flow", async () => {
  const { singleFlight } = await import("../src/lib/argusFlow.ts");
  let calls = 0;
  let release!: () => void;
  const send = singleFlight(async () => { calls++; await new Promise<void>((r) => (release = r)); });
  const first = send();
  await send();  // the double click: ignored, resolves at once
  assert.equal(calls, 1);
  release();
  await first;
  const again = send();  // after the first finished, a new send goes through
  release();
  await again;
  assert.equal(calls, 2);
  const failing = singleFlight(async () => { throw new Error("boom"); });
  await assert.rejects(failing(), /boom/);
  await assert.rejects(failing(), /boom/);  // a failure frees the guard
});

test("a finished search that found nothing says so and what to do next", () => {
  // seen live: "Search completed." above an empty list, with Continue disabled and no reason
  assert.equal(searchStatusText("completed", 0), "The search found no documents. Add an ISIN, LEI or CIK in step 1, try the other source, or upload the report.");
  assert.equal(searchStatusText("completed", 3), "Search completed.");
  assert.equal(searchStatusText("partially_completed", 2), "Search partially completed.");
  assert.equal(searchStatusText("failed", 0), "Search failed.");
  assert.equal(searchStatusText("running", 0), "Searching…");
});

test("a draft says it runs on one company and what turns it into the full run", () => {
  // seen live: nothing told the user that Release is the step between the one-company trial and the full run
  assert.equal(draftHint(false, 2, true), "A draft runs on one company only. Release it to extract all 2 companies.");
  assert.equal(draftHint(false, 3, false), "A draft runs on one company only. An approver releases it to extract all 3 companies.");
  assert.equal(draftHint(false, 1, true), null);
  assert.equal(draftHint(true, 5, true), null);
});

test("step 1 says how the identity run ended and offers it again while companies are unmatched", () => {
  // seen live: "Identity run started." stayed forever after the run had failed, and the button was gone
  assert.equal(identityStatus(null, null, 2), null);
  assert.deepEqual(identityStatus("r", null, 2), { text: "Identity run started.", again: false });
  assert.deepEqual(identityStatus("r", "running", 2), { text: "Identity run started.", again: false });
  assert.deepEqual(identityStatus("r", "partially_completed", 2), {
    text: "The identity run ended (partially completed): 2 companies still have no identifier. Add an ISIN, LEI or CIK for them, or try again.", again: true });
  assert.deepEqual(identityStatus("r", "failed", 1), {
    text: "The identity run ended (failed): 1 company still has no identifier. Add an ISIN, LEI or CIK for it, or try again.", again: true });
  assert.deepEqual(identityStatus("r", "completed", 0), { text: "Identities resolved.", again: false });
});

test("matched and reading cells, and the Research Desk box line", () => {
  assert.equal(matchedText(null), "✓ one issuer");
  assert.equal(matchedText("Two issuers match"), "● Two issuers match");
  assert.equal(readingText({ pages: 120, scanned_pages: 34 }), "scanned, 34 pages need OCR");
  assert.equal(readingText({ pages: 5, scanned_pages: 1 }), "scanned, 1 page needs OCR");
  assert.equal(readingText({ pages: 212, scanned_pages: 0 }), "born-digital");
  assert.equal(readingText({ pages: null, scanned_pages: null }), "—");
});

test("setupTarget: no step, the settings and documents steps go to step 1, steps 1, 3 and check show themselves, a step that does not exist goes to the furthest reached", () => {
  const flow = { flow_id: "F", run_id: "R", step: 2 };
  assert.deepEqual(setupTarget(undefined, flow), { to: "#/argus/F/1" });
  assert.deepEqual(setupTarget("settings", flow), { to: "#/argus/F/1" });
  assert.deepEqual(setupTarget("2", flow), { to: "#/argus/F/1" });
  assert.deepEqual(setupTarget("3", flow), { step: 3 });
  assert.deepEqual(setupTarget("check", flow), { step: "check" });
  assert.deepEqual(setupTarget("zzz", flow), { to: "#/argus/F/1" });
  assert.deepEqual(setupTarget("5", flow, "K"), { to: "#/argus/review/R/K" });
});
