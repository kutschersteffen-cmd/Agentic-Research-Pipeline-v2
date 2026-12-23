// Spec engagement-desk, slice 1: what the Companies page makes of the list, and what `Save list` sends.
import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import {
  emissions, engagedText, fileQuery, filterOptions, historyText, isComplete, loadBody, millions, shownCompanies, themesText, yearOf, yearsToPick,
} from "../src/features/stewardiq/desk/engagementList.ts";

const THIS_YEAR = new Date().getUTCFullYear();
type Company = Parameters<typeof engagedText>[0];
const company = (over: Partial<Company> = {}): Company => ({
  company_uuid: "x", name: "X", isin: null, lei: null, country: "Germany", sector: "Utilities", region: "Europe", themes: ["transition"], individual_theme: null,
  lead: null, why: "", state: "none", engaged_on: null, engaged_kind: null, contacts: {}, stage: null, result: null, not_engaged_reason: null, held_eur: null,
  portfolios: null, financed_t: null, simulated: false, ...over,
});

test("Engaged in <year> tells answered, written and open apart", () => {
  const engaged = company({ state: "engaged", engaged_on: `${THIS_YEAR}-01-08`, engaged_kind: "letter", contacts: { [THIS_YEAR - 1]: 1 } });
  assert.equal(engagedText(engaged, THIS_YEAR), "8 Jan, letter answered");
  assert.equal(engagedText(engaged, THIS_YEAR - 1), "1 contact");
  assert.equal(engagedText(company({ state: "written" }), THIS_YEAR), "Written, no reply");
  assert.equal(engagedText(company(), THIS_YEAR), "Not yet");
  assert.equal(engagedText(company(), THIS_YEAR - 1), "Not engaged");
});

test("Individual is named by its own text", () => {
  assert.equal(themesText(company({ themes: ["ai", "individual"], individual_theme: "Fertiliser safety" })), "AI, Fertiliser safety");
});

test("amounts and emissions are short", () => {
  assert.deepEqual([millions(118_400_000), millions(2_340_000), emissions(38_200), emissions(640)], ["118", "2.3", "38 kt", "640 t"]);
});

test("the year of the address counts, and the picker offers the next year too", () => {
  assert.equal(yearOf("2024"), 2024);
  assert.equal(yearOf("soon"), THIS_YEAR);
  assert.deepEqual(yearsToPick([2024], 2024), [THIS_YEAR + 1, THIS_YEAR, 2024]);
});

test("the filters and the switch keep the same companies on the page and in the file", () => {
  const rows = [company({ company_uuid: "a", state: "engaged", stage: "Promised" }), company({ company_uuid: "b", state: "written", themes: ["ai"] }), company({ company_uuid: "c" })];
  assert.deepEqual(shownCompanies(rows, { stage: "none" }, "open").map((c) => c.company_uuid), ["b", "c"]);
  assert.deepEqual(shownCompanies(rows, { theme: "transition" }, "all").map((c) => c.company_uuid), ["a", "c"]);
  assert.equal(fileQuery({ stage: "none" }, "open", "list"), "scope=list&stage=none&state=written&state=none");
  assert.deepEqual(filterOptions(rows, "stage").map((o) => o.label), ["Not started", "Promised"]);
  assert.deepEqual(filterOptions(rows, "theme").map((o) => o.label), ["Transition", "AI"]);
});

test("a change of the list reads as a sentence", () => {
  const item = { at: "2026-12-23T10:00:00Z", by: "a", company_uuid: "x", reason: "r", also: {} };
  assert.equal(historyText({ ...item, action: "themes", before: ["transition"], after: ["ai"], also: { lead: [null, "A. Lead"] } }), "Themes changed from Transition to AI. Lead: A. Lead.");
  assert.equal(historyText({ ...item, action: "added", before: [], after: ["ai"] }), "Added with AI.");
  assert.equal(historyText({ ...item, action: "lead", before: null, after: "A. Lead" }), "Lead changed from none to A. Lead.");
});

test("a theme, a reason and the text of Individual are needed to save", () => {
  assert.equal(isComplete({ themes: ["ai"], individual_theme: "", reason: " " }), false);
  assert.equal(isComplete({ themes: [], individual_theme: "", reason: "r" }), false);
  assert.equal(isComplete({ themes: ["individual"], individual_theme: "", reason: "r" }), false);
  assert.equal(isComplete({ themes: ["ai"], individual_theme: "", reason: "r" }), true);
});

// The check of a file: `x` is new with an unknown word, `y` is held nowhere, `z` was changed by a person, `o` is missing in the file.
const item = (company_uuid: string, themes: string[]) => ({ company_uuid, themes, individual_theme: null, lead: null });
const change = (company_uuid: string | null, kind: string, detail: string, dflt: string, entry: ReturnType<typeof item> | null = null) =>
  ({ row: 2, company_uuid, name: "", change: kind, detail, file_themes: [], choices: [], default: dflt, entry });
const CHECK = {
  version: 7, rows: 4, on_list: 1, new: 1, not_held: 1, taken_off: 1, entries: [item("x", ["transition"]), item("z", ["ai"])],
  changes: [
    change("x", "Unknown theme", "Algorithms", "Ignore", item("x", ["transition"])), change("y", "Not held", "Nature", "Leave out", item("y", ["nature"])),
    change(null, "Not found", "XX", "Leave out"), change("z", "Themes differ", "", "Keep my change", item("z", ["nature"])), change("o", "Taken off", "", "Keep"),
    change("y", "Unknown theme", "Bees", "Ignore", item("y", ["nature"])),
  ],
};
const sent = (...choices: string[]) => loadBody(CHECK, choices, "list.csv");

test("with every default taken the file goes back as it was checked", () => {
  assert.deepEqual(sent(...CHECK.changes.map((c) => c.default)), { entries: CHECK.entries, removed: [], file_name: "list.csv", version: 7 });
});

test("the choices of a person are applied", () => {
  const { entries, removed } = sent("AI", "Add", "Leave out", "Use file", "Take off", "Individual");
  assert.deepEqual(entries.map((e) => [e.company_uuid, e.themes, e.individual_theme]), [
    ["x", ["transition", "ai"], null], ["z", ["nature"], null], ["y", ["nature", "individual"], "Bees"],
  ]);
  assert.deepEqual(removed, ["o"]);
});

test("a theme chosen for a company that is left out does not add it", () => {
  assert.ok(!sent("Ignore", "Leave out", "Leave out", "Keep my change", "Keep", "AI").entries.some((e) => e.company_uuid === "y"));
});

test("a company without any theme is not sent", () => {
  const check = { ...CHECK, entries: [], changes: [change("x", "Unknown theme", "No theme", "Ignore", item("x", []))] };
  assert.deepEqual(loadBody(check, ["Ignore"], "f").entries, []);
  assert.deepEqual(loadBody(check, ["AI"], "f").entries.map((e) => e.themes), [["ai"]]);
});

test("no company of the prototype is in the app (AC-117)", () => {
  const src = new URL("../src/", import.meta.url);
  const files = readdirSync(src, { recursive: true, encoding: "utf8" }).filter((f) => /\.(tsx?|css|json)$/.test(f));
  assert.deepEqual(files.filter((f) => /Falkenberg|Hafenbank|Nordwind/.test(readFileSync(new URL(f, src), "utf8"))), []);
});
