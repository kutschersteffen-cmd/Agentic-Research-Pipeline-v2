import test from "node:test";
import assert from "node:assert/strict";
import { codeText, failedChecks, fxSource, isZero, normalisedText, routeLabel, ruleNotes, scaleText, valueLabel, valueText, withEditedValue, writtenAmount } from "../src/lib/fieldValue.ts";
import { isTrialRun } from "../src/lib/runs.ts";

const f = (o: object) => ({ field_id: "x", field_name: "X", value: null, ...o }) as never;

test("valueLabel by state", () => {
  assert.equal(valueLabel(f({ value_state: "zero", value: 0, unit: "tCO2e" })), "0 tCO2e");
  assert.equal(valueLabel(f({ value_state: "zero", value: 0 })), "0");
  assert.equal(valueLabel(f({ value_state: "not_found" })), "not disclosed");
  assert.equal(valueLabel(f({ value_state: "not_applicable" })), "not applicable");
  assert.equal(valueLabel(f({ value_state: "found", value: 12.5, unit: "%" })), "12.5 %");
});

test("valueLabel drops the unit from a yes/no value", () => {
  assert.equal(valueLabel(f({ value_state: "found", value: true, unit: "%" })), "Yes");
  assert.equal(valueLabel(f({ value_state: "found", value: false, unit: "€ million; % of total revenue" })), "No");
});

test("valueLabel drops the unit from a category value", () => {
  assert.equal(valueLabel(f({ value_state: "found", value: "cash_flow", unit: "USD million" })), "Cash flow");
  assert.equal(valueLabel(f({ value_state: "found", value: "1,596", unit: "EUR million" })), "1,596 EUR m");
  assert.equal(valueLabel(f({ value_state: "zero", value: null, unit: "tCO2e" })), "0 tCO2e");
});

test("valueLabel separates thousands and keeps years and decimals", () => {
  const found = (value: unknown, unit?: string) => valueLabel(f({ value_state: "found", value, unit }));
  assert.equal(found(1596, "million €"), "1,596 EUR m");
  assert.equal(found("-1234567.8912", "EUR"), "-1,234,567.8912 EUR");
  assert.equal(found("0000320193"), "0000320193"); // an identifier keeps its leading zeros
  assert.equal(found(2038), "2038");
  assert.equal(found(2038, "tCO2e"), "2,038 tCO2e");
  assert.equal(found(12000), "12,000");
  assert.equal(found(1, "years"), "1 year"); // one of a time unit is not plural
  assert.equal(found("1", "years"), "1 year");
  assert.equal(found(3, "years"), "3 years");
});

test("valueLabel legacy field without value_state", () => {
  assert.equal(valueLabel(f({})), "not disclosed");
  assert.equal(valueLabel(f({ value: 42 })), "42");
});


test("withEditedValue resets state and drops stale canonical", () => {
  const base = f({ value_state: "not_found", unit: "t", canonical_value: 1, canonical_unit: "kg", fx_rate: 2 });
  const e = withEditedValue(base, "5");
  assert.equal(valueLabel(e), "5 t");
  assert.deepEqual([e.canonical_value, e.canonical_unit, e.fx_rate], [null, null, null]);
  assert.equal(withEditedValue(f({ value_state: "found", value: 3 }), "0").value_state, "zero");
});

test("withEditedValue also drops scale and FX reference", () => {
  const e = withEditedValue(f({ value: 9, scale_applied: 1000, fx_rate: 1.1, fx_rate_ref: "fx_v1:EUR:2024" }), "7");
  assert.deepEqual([e.scale_applied, e.fx_rate, e.fx_rate_ref], [null, null, null]);
});

test("isZero matches the backend rule", () => {
  for (const v of ["0", "0.0", " 0 ", 0]) assert.equal(isZero(v), true, String(v));
  for (const v of [false, true, "", "abc", null, undefined, "5"]) assert.equal(isZero(v), false, String(v));
});

test("isTrialRun reads manifest params.trial", () => {
  assert.equal(isTrialRun({ params: { trial: true } }), true);
  assert.equal(isTrialRun({ params: { trial: false } }), false);
  assert.equal(isTrialRun({ params: {} }), false);
  assert.equal(isTrialRun(null), false);
});

test("routeLabel by route; legacy shows nothing", () => {
  assert.equal(routeLabel(f({ route: "auto_accept" })), "auto-accepted (system)");
  assert.equal(routeLabel(f({ route: "review" })), "in review");
  assert.equal(routeLabel(f({ route: "hold", route_reasons: ["entity_mismatch"] })), "held: entity_mismatch");
  assert.equal(routeLabel(f({})), null);
});

test("failedChecks keeps warn and block failures only", () => {
  const c = (check_id: string, outcome: string, severity: string) => ({ check_id, layer: 1, outcome, severity, detail: "d" });
  const checks = [c("a", "fail", "warn"), c("b", "fail", "block"), c("c", "fail", "info"), c("d", "pass", "block")];
  assert.deepEqual(failedChecks(f({ checks })).map((x) => x.check_id), ["a", "b"]);
  assert.deepEqual(failedChecks(f({})), []);
});

test("valueText spells out a structured value instead of [object Object]", () => {
  assert.equal(valueText({ verdict: "exclude", exposure_estimate: "none" }), "verdict: exclude\u2003exposure estimate: none");
  assert.equal(valueText(["a", 1]), "a, 1");
  assert.equal(valueText(12.5), "12.5");
  assert.equal(valueLabel(f({ value_state: "found", value: { verdict: "include" } })), "verdict: include");
});

test("fxSource names the central bank and the year", () => {
  assert.equal(fxSource(f({ fx_rate: 1.08, fx_rate_ref: "fx_v1:EUR->USD:2023" })), "Federal Reserve annual average 2023");
  assert.equal(fxSource(f({ fx_rate: 1.08, fx_rate_ref: "fx_v2:EUR->USD:2024" })), "ECB annual average 2024");
  assert.equal(fxSource(f({ fx_rate: 1.05, period_end: "2022-12-31" })), "Federal Reserve annual average 2022");
  assert.equal(fxSource(f({})), null);
});

test("amounts in one table share one form; the report's own wording stays readable beside it", () => {
  const amount = (value: unknown, unit: string) => valueLabel(f({ value, unit, value_state: "found" }));
  assert.equal(amount(8.5, "€ billion"), "8,500 EUR m");
  assert.equal(amount(264.5, "in €m"), "264.5 EUR m");
  assert.equal(amount(22, "Million €"), "22 EUR m");
  assert.equal(amount(61.4, "Mt"), "61.4 Mt");
  assert.equal(amount(8.5, "$ billion"), "8.5 $ billion"); // which dollar?
  assert.equal(amount(8.5, "US$ billion"), "8,500 USD m");
  assert.equal(amount(500, "EUR thousand"), "0.5 EUR m");
  assert.equal(amount(0.4, "EUR thousand"), "0.4 EUR thousand");
  assert.equal(valueLabel(f({ value: 0, unit: "€ billion", value_state: "zero" })), "0 EUR m");
  assert.equal(writtenAmount(f({ value: 8.5, unit: "€ billion" })), "8.5 € billion");
  assert.equal(writtenAmount(f({ value: 61.4, unit: "Mt" })), null);
  assert.equal(codeText("eu_taxonomy"), "EU taxonomy");
  assert.equal(codeText("Free text_1"), "Free text_1");
});

test("an amount whose unit names no currency shows the one the backend read from the report", () => {
  const read = (unit: string, more: object) => f({ value_state: "found", value: 32494, unit, canonical_unit: "USD", scale_applied: 1e6, ...more });
  assert.equal(valueLabel(read("In millions", {})), "32,494 USD m");
  assert.equal(valueLabel(read("$ million", { canonical_unit: "CAD" })), "32,494 CAD m");
  assert.equal(writtenAmount(read("In millions", {})), "32494 In millions");
  assert.equal(valueLabel(read("In millions", { canonical_unit: null })), "32,494 In millions");  // the report left it open
  assert.equal(valueLabel(read("$ million", { canonical_unit: "EUR", fx_rate: 0.9 })), "32,494 $ million");  // converted: not the printed amount
});

test("a broken rule that only leaves a note is a note, not a failed check", () => { // AC-59b, AC-59c (moved here from the field detail of the old results page)
  const check = (severity: string, check_id = "rule.r1") => ({ check_id, outcome: "fail", severity, detail: "A is not larger than B. Failed. Found A = 6 EUR (p. 88), B = 1 EUR (p. 2)." });
  const value = { checks: [check("info"), check("info", "numeric.x"), { ...check("warn", "rule.r2"), detail: "Too high." }] } as unknown as Parameters<typeof ruleNotes>[0];
  assert.deepEqual(ruleNotes(value), ["A is not larger than B."]);
  assert.deepEqual(failedChecks(value).map((c) => `${c.check_id}: ${c.detail}`), ["rule.r2: Too high."]);
});

test("normalisedText writes the full amount, scaleText the scale the report uses", () => {
  assert.equal(normalisedText({ canonical_value: 1596000000, canonical_unit: "EUR" }), "1,596,000,000 EUR");
  assert.equal(normalisedText({ canonical_value: 0.5, canonical_unit: "%" }), "0.5 %");
  assert.equal(normalisedText({ canonical_value: null, canonical_unit: null }), null);
  assert.deepEqual([null, 1, 1000, 1e6, 1e9, 100000].map(scaleText), [null, null, "thousands", "millions", "billions", "100,000"]);
});

test("valueLabel takes the currency the server found for a bare $ or a scale alone (spec nine-medium-ux-findings AC-67 to AC-70)", () => {
  const a = (unit: string, currency?: string | null) => valueLabel(f({ value_state: "found", value: 30734, unit, currency }));
  assert.equal(a("$ In millions", "USD"), "30,734 USD m");
  assert.equal(a("$ millions", "$"), "30,734 $ m");
  assert.equal(a("in millions", "USD"), "30,734 USD m");
  assert.equal(a("€ million", "USD"), "30,734 EUR m"); // a currency named in the unit wins
  assert.equal(a("$ In millions"), "30,734 $ In millions"); // without a currency from the server nothing changes
  assert.equal(a("€ million; %", "EUR"), "30,734 € million; %");
  assert.equal(a("%", "USD"), "30,734 %");
});
