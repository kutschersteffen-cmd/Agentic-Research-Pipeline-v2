import { test } from "node:test";
import assert from "node:assert/strict";
import { setupTarget, askFirstLine, continueLabel, documentsText, draftHint, extractedBeforeText, flowHref, identifierList, identityStatus, matchedText, readingText, searchStatusText } from "../src/lib/argusFlow.ts";
import { argusRows } from "../src/lib/argusStart.ts";
import type { ArgusFlow, FlowRow, RunManifest } from "../src/types.ts";

const flow = (f: Partial<ArgusFlow>): ArgusFlow =>
  ({ flow_id: "f", created_at: "2026-10-05", updated_at: "2026-10-05", started_by: "alice", started_by_name: "Alice", step: 1, companies: [],
    identity_run_id: null, rows: [], ...f }) as ArgusFlow;
const row = (r: Partial<FlowRow>): FlowRow =>
  ({ company_id: "c", central_id: null, name: "C", identifiers: {}, master_identifiers: {}, sector: null, country: null, problem: null,
    extracted_before: null, documents: 0, document_types: [], ...r }) as FlowRow;

test("extracted before and documents read as the spec writes them", () => {
  assert.equal(extractedBeforeText({ label: "S v2", date: "2026-10-01", approved: 3, waiting: 1 }), "S v2 · 2026-10-01 · 3 approved · 1 waiting");
  assert.equal(extractedBeforeText(null), "Never");
  assert.equal(documentsText(2, ["annual", "sustainability"]), "2 (annual, sustainability)");
  assert.equal(documentsText(0, []), "None");
});

test("continue label and flow href", () => {
  assert.deepEqual([continueLabel(1), continueLabel(4)], ["Continue with 1 company", "Continue with 4 companies"]);
  assert.equal(flowHref("f1", 3), "#/argus/f1/3");
});

test("identifiers: the company's own first, then master ones not already shown; the user's own id is left out", () => {
  const r = row({ identifiers: { LEI: ["L1"], USER: ["AAPL-X"] }, master_identifiers: { LEI: ["L1"], ISIN: ["US1"], USER: ["AAPL-X"] } });
  assert.deepEqual(identifierList(r), ["LEI L1", "ISIN US1"]);
});

test("a draft lists as Draft at its step, newest first, opening the flow", () => {
  const run = { run_id: "r1", run_type: "extraction", status: "running", created_at: "2026-10-01", updated_at: "2026-10-01", params: { started_by: "bob" },
    company_count: 3, completed_count: 0, failed_count: 0, review_count: 0, input_tokens: 0, output_tokens: 0, estimated_cost_usd: 0 } as unknown as RunManifest;
  const rows = argusRows([run], [], [flow({ flow_id: "f1", companies: [{ company_id: "a" }, { company_id: "b" }] as ArgusFlow["companies"] })]);
  assert.deepEqual(rows.map((r) => [r.runId, r.label, r.companies, r.status, r.step, r.starterName, r.openHref]), [
    ["f1", "New extraction", 2, "Draft", 1, "Alice", "#/argus/f1/1"],
    ["r1", "Extraction", 3, "Running", 4, "bob", "#/history/r1"],
  ]);
});

test("step 2 continue counts kept files and their companies", async () => {
  const { continueFilesLabel, previousYear } = await import("../src/lib/argusFlow.ts");
  const f = (company_id: string, state: "kept" | "removed" | null) => ({ company_id, state }) as never;
  assert.deepEqual(continueFilesLabel([f("a", "kept"), f("a", "kept"), f("b", "kept"), f("c", "kept"), f("c", "kept"), f("c", "kept"), f("c", "kept"), f("d", "removed"), f("e", null)]),
    { text: "Continue with 7 files for 3 companies", disabled: false });
  assert.deepEqual(continueFilesLabel([f("a", "kept")]), { text: "Continue with 1 file for 1 company", disabled: false });
  assert.deepEqual(continueFilesLabel([f("a", "removed")]), { text: "Continue with 0 files for 0 companies", disabled: true });
  assert.equal(previousYear(new Date("2026-11-09")), 2025);
});

test("step 3 start label, new documents line and repeat gate", async () => {
  const { startLabel, newDocsLine, canStart } = await import("../src/lib/argusFlow.ts");
  assert.equal(startLabel("Green capex", 2, true, 3), "Extract Green capex v2 for 3 companies");
  assert.equal(startLabel("Green capex", 2, true, 1), "Extract Green capex v2 for 1 company");
  assert.equal(startLabel("Green capex", 3, false, 3), "Try Green capex on 1 company");  // AC-29
  assert.equal(startLabel("Financials", null, true, 2), "Extract Financials for 2 companies");
  assert.equal(startLabel(null, 1, false, 2), "Loading schema…");  // not "Try  on 1 company" before the schema arrives
  assert.deepEqual([newDocsLine(1), newDocsLine(3), newDocsLine(0)],
    ["1 new document since the last run", "3 new documents since the last run", null]);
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

test("saving edited fields bumps only the changed released fields", async () => {
  const { bumpChangedFields } = await import("../src/lib/argusFlow.ts");
  const f = (id: string, extra: object = {}) => ({ field_id: id, name: id, description: "d", data_type: "number", extraction_instructions: "", required: false,
    source_doc_types: [], seed_keywords: [], status: "released", version: 1, ...extra }) as never;
  const original = { schema_id: "s", fields: [f("a"), f("b"), f("c", { status: "draft" })] } as never;
  const edited = { schema_id: "s", fields: [
    f("a", { rules: [{ kind: "requires", field: "b", equals: true }] }),  // released, a rule added: next field version, a draft
    f("b"),                                                                   // unchanged: keeps v1
    f("c", { status: "draft", description: "new" }),                                         // a draft field changed in place: no bump needed
    f("n", { status: undefined, version: undefined }),                        // new field: untouched
  ] } as never;
  const out = bumpChangedFields(original, edited).fields as { field_id: string; version?: number; status?: string }[];
  assert.deepEqual(out.map((x) => [x.field_id, x.version, x.status]), [["a", 2, "draft"], ["b", 1, "released"], ["c", 1, "draft"], ["n", undefined, undefined]]);
  assert.equal(bumpChangedFields(null, edited), edited);  // a drafted schema has nothing released to protect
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
  assert.equal(askFirstLine([{ company_id: "a" }, { company_id: "a" }, { company_id: "b", duplicate_of: "x" }]), "2 documents · 1 company");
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
