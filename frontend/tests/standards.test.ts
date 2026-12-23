// Spec engagement-desk, slice 4: what the Standards pages make of guidelines, rules and people.
import test from "node:test";
import assert from "node:assert/strict";
import { editBody, metWhen, opsFor, rowsOf, ruleOf, teamOf, typedLimit, valueText, type Expectation, type Fact, type Voting } from "../src/features/stewardiq/desk/standards.ts";
import { historyText, loadBody, themesText, THEMES } from "../src/features/stewardiq/desk/engagementList.ts";

const voting = (over: Partial<Voting>): Voting => ({ id: "v", text: "V", theme_id: null, checked_with: null, by_person: false, action: "against", not_met: null, ...over });
const expectation = (over: Partial<Expectation> = {}): Expectation => ({
  id: "e", text: "E", theme_id: "transition", sectors: ["Energy"], objective: "O", measured_by: "M", rule: null, manual: { who: "Lead", every: "year" }, checked_with: "Checked by a person",
  not_met: 2, with_value: 3, version: 4, versions: [], ...over,
});
const fact = (type: Fact["type"]): Fact => ({ fact: "f", label: "F", unit: null, units: [], type, companies: 1 });

test("both kinds stand theme by theme, those without a theme last", () => {
  const rows = rowsOf({ voting: [voting({ id: "none", by_person: true }), voting({ id: "climate", theme_id: "transition", checked_with: "target" })], expectations: [expectation(), expectation({ id: "gov", theme_id: "corporate_governance" })] }, (key) => `<${key}>`);
  assert.deepEqual(rows.map((r) => [r.id, r.checkedWith]), [["gov", "Checked by a person"], ["climate", "<target>"], ["e", "Checked by a person"], ["none", "Checked by a person"]]);
});

test("a rule reads as a sentence and comes back into its fields", () => {
  assert.equal(metWhen({ fact: "f", op: "at_least", value: 50, unit: "%" }), "At least 50 %");
  assert.equal(metWhen({ fact: "f", op: "is", value: true }), "Is Yes");
  assert.equal(metWhen({ fact: "f", op: "exists" }), "A value exists");
  assert.deepEqual([typedLimit({ fact: "f", op: "is", value: false }), typedLimit({ fact: "f", op: "at_most", value: 0 }), typedLimit(null)], ["no", "0", ""]);
  assert.deepEqual([valueText(null), valueText(false), valueText(1234.567, "EUR"), valueText("Two of nine")], ["—", "No", "1,234.57 EUR", "Two of nine"]);
});

test("a rule needs a fact and a limit of its type", () => {
  assert.equal(ruleOf(null, "exists", ""), null);
  assert.equal(ruleOf(fact("number"), "at_least", " "), null);
  assert.equal(ruleOf(fact("number"), "at_least", "many"), null);
  assert.deepEqual(ruleOf(fact("number"), "at_least", "12.5"), { fact: "f", op: "at_least", value: 12.5, unit: null });
  const several = { ...fact("number"), units: ["EUR", "USD"] };
  assert.equal(ruleOf(several, "at_least", "5"), null);
  assert.deepEqual(ruleOf(several, "at_least", "5", "USD"), { fact: "f", op: "at_least", value: 5, unit: "USD" });
  assert.deepEqual(ruleOf(fact("yes_no"), "is", "no"), { fact: "f", op: "is", value: false });
  assert.deepEqual(ruleOf(fact("text"), "is", " High "), { fact: "f", op: "is", value: "High" });
  assert.deepEqual(ruleOf(fact("text"), "exists", ""), { fact: "f", op: "exists" });
  assert.deepEqual(opsFor("text"), ["is", "exists"]);
});

test("an edit keeps what it does not change", () => {
  assert.deepEqual(editBody(expectation(), { text: "New" }), {
    text: "New", theme_id: "transition", sectors: ["Energy"], objective: "O", measured_by: "M", rule: null, manual: { who: "Lead", every: "year" }, version: 4 });
});

test("the team counts open engagements and listed companies per lead", () => {
  assert.deepEqual(teamOf([{ lead: "B" }, { lead: "B" }, { lead: null }], [{ lead: "A" }, { lead: "B" }]), [{ name: "B", open: 2, listed: 1 }, { name: "A", open: 0, listed: 1 }]);
});

test("a renamed theme has its new name in the list, its history and a loaded file", () => {
  const names = { ...THEMES, transition: "Climate transition" };
  assert.equal(themesText({ themes: ["transition"], individual_theme: null }, names), "Climate transition");
  assert.equal(historyText({ company_uuid: "x", at: "", by: "", reason: "", action: "added", before: [], after: ["transition"], also: {} }, names), "Added with Climate transition.");
  const item = { company_uuid: "x", themes: [], individual_theme: null, lead: null };
  const change = { row: 2, company_uuid: "x", name: "X", change: "Unknown theme", detail: "Climate", file_themes: [], choices: [], default: "Ignore", entry: item };
  const check = { version: 0, rows: 1, on_list: 0, new: 1, not_held: 0, taken_off: 0, changes: [change], entries: [] };
  assert.deepEqual(loadBody(check, ["Climate transition"], "f", names).entries.map((e) => e.themes), [["transition"]]);
});
