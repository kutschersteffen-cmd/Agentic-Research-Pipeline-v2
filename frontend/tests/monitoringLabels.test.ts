import test from "node:test";
import assert from "node:assert/strict";
import {
  alertRuleName, breachTypeLabel, comparatorSymbol, fractionToPercent, percentText, percentToFraction, ruleCondition,
} from "../src/lib/monitoringLabels.ts";

const FIELDS = [{ field_id: "climate_carbon_intensity", name: "Carbon intensity", unit: "tCO2e / EUR M revenue" }];
const rule = (over: object = {}) => ({
  rule_id: "rule_a", name: "Carbon cap", rule_type: "portfolio_aggregate_threshold", field_id: "climate_carbon_intensity",
  comparator: "gt", threshold_value: 50, company_ids: [], portfolio_ids: ["core_equity_europe"], ...over,
});
const CONCENTRATION = rule({ rule_id: "rule_c", name: "Any weight", rule_type: "concentration_threshold", field_id: null, threshold_value: 0.05 });
const alert = (over: object = {}) => ({
  rule_id: "rule_c", category: "threshold_breach", scope_id: "bmw", company_id: "bmw", breach_type: "holdings_caused", ...over,
});

test("percentText: at most two decimals, trailing zeros dropped", () => {  // AC-78
  assert.deepEqual([0.05, 0.0712, 0.125, 0.07, 1, 0].map(percentText), ["5%", "7.12%", "12.5%", "7%", "100%", "0%"]);
});

test("the rule form's percent round-trips to a fraction", () => {
  assert.equal(percentToFraction(5), 0.05);
  assert.equal(percentToFraction(10), 0.1);
  assert.equal(fractionToPercent(0.07), 7);
  assert.equal(fractionToPercent(0), 0);
});

test("breachTypeLabel", () => {  // AC-79
  assert.equal(breachTypeLabel("unknown", "news_controversy"), "—");
  assert.equal(breachTypeLabel("unknown", "threshold_breach"), "No earlier breach to compare");
  assert.deepEqual(["holdings_caused", "data_caused", "mixed"].map((t) => breachTypeLabel(t, "threshold_breach")), ["Holdings-caused", "Data-caused", "Mixed"]);
});

test("a rule row names its condition", () => {
  assert.deepEqual(["gt", "gte", "lt", "lte"].map(comparatorSymbol), [">", "≥", "<", "≤"]);
  assert.equal(ruleCondition(rule(), FIELDS), "Carbon intensity > 50 tCO2e / EUR M revenue");
  assert.equal(ruleCondition(rule({ field_id: "my_field", comparator: "lte", threshold_value: 0 }), FIELDS), "my_field ≤ 0");
  assert.equal(ruleCondition(CONCENTRATION, FIELDS), "Weight of one company > 5%");
});

test("an alert row names its rule", () => {
  const rules = [rule(), CONCENTRATION];
  assert.equal(alertRuleName(alert(), rules), "Any weight");
  assert.equal(alertRuleName(alert({ rule_id: "gone" }), rules), "Deleted rule");
  assert.equal(alertRuleName(alert({ rule_id: null }), rules), "—");
});
