// What Agent ARP shows of a stored turn: figure, sources, steps, plan steps (features/agent/answer.ts) and the rows of its tables and files. Vitest, because these modules import without file endings.
import { test } from "vitest";
import assert from "node:assert/strict";
import { figureNumber, figureOf, figureValue, hasChart, longDate, planStepDetail, planStepText, sourcesOf } from "../src/features/agent/answer";
import { plainResult, plainRows } from "../src/lib/turnExport";

const holdings = (over = {}) => ({
  metric_id: "market_value_eur", metric_name: "Market value", unit: "EUR", portfolio_names: [], provenance: { as_of: "2026-11-12" },
  groups: [{ key: "k1", label: "Energy", value: 100 }, { key: "k2", label: "Financials", value: 2500.75 }], ...over,
});
const fact = (year: number, value: number, over = {}) =>
  ({ company_id: "c1", company_name: "RWE AG", field_id: "tp_h_scope1_emissions", field_name: "Scope 1 emissions", period_end: `${year}-12-31`, value, unit: "tCO2e", citations: [], ...over });

test("a holdings read is a ranking, largest first, titled with its metric and its unit", () => {
  const f = figureOf("aggregate_holdings", holdings())!;
  assert.deepEqual([f.title, f.columns, f.rows.map((r) => r.name)], ["Market value, EUR", ["Name", "Market value"], ["Financials", "Energy"]]);
  assert.equal(figureOf("aggregate_holdings", holdings({ portfolio_names: ["DAX (public ETF holdings, 2026-11-02)"], unit: "%" }))!.title, "Market value, DAX, %");
});

test("facts of one company run over the years, of several over the companies", () => {
  const years = figureOf("query_facts", { rows: [fact(2025, 2), fact(2022, 4), fact(2024, 3)] })!;
  assert.deepEqual([years.title, years.rows.map((r) => r.name)], ["RWE AG: Scope 1 emissions, tCO2e", ["2022", "2024", "2025"]]);
  const companies = figureOf("query_facts", { rows: [fact(2025, 2), fact(2025, 5, { company_id: "c2", company_name: "E.ON SE" })] })!;
  assert.deepEqual([companies.title, companies.rows.map((r) => r.name)], ["Scope 1 emissions, tCO2e", ["RWE AG", "E.ON SE"]]);
});

test("there is no figure for one value, two fields or two units that cannot be compared", () => {
  assert.equal(figureOf("query_facts", { rows: [fact(2025, 2)] }), null);
  assert.equal(figureOf("query_facts", { rows: [fact(2025, 2), fact(2024, 2, { field_id: "x" })] }), null);
  assert.equal(figureOf("query_facts", { rows: [fact(2025, 2), fact(2024, 2, { unit: "MtCO2e" })] }), null);
  assert.equal(figureOf("query_votes", { rows: [{ a: 1 }] }), null);
});

test("the result of a calculation is a figure when it has one name and one number per row", () => {
  const f = figureOf(null, [{ company_name: "SAP", weight_pct: 11.8 }, { company_name: "Siemens", weight_pct: 11.3 }])!;
  assert.deepEqual([f.title, f.columns], ["Weight, %", ["Company name", "Weight"]]);
  assert.equal(figureOf(null, [{ a: "x", b: 1, c: 2 }, { a: "y", b: 1, c: 2 }]), null);
});

test("bars start at zero, so a negative value leaves the table only", () => {
  const f = (values: number[]) => ({ title: "", unit: "", columns: ["a", "b"] as [string, string], rows: values.map((value) => ({ name: "x", value })) });
  assert.deepEqual([[1, 2], [0, 3], [-1, 2], [0, 0]].map((v) => hasChart(f(v))), [true, true, false, false]);
});

test("figures keep two decimals below a thousand and none above", () => {
  assert.deepEqual([11.765, 5, 999.5, 1234.56, 157371570].map(figureNumber), ["11.77", "5", "999.50", "1,235", "157,371,570"]);
  assert.equal(figureValue(3.3, "%"), "3.30 %");
  assert.equal(longDate("2026-11-02T00:00:00Z"), "2 November 2026");
  assert.equal(longDate("soon"), "soon");
});

test("a cited page is a source of its own, once; a read without pages is stored data", () => {
  const cite = { doc_id: "d1", page: 114, title: "RWE_annual_report_2025.pdf", doc_type: "10-K", quote: "85.74" };
  const [page, ...rest] = sourcesOf([{ capability: "query_facts", result: { rows: [fact(2025, 2, { citations: [cite] }), fact(2024, 3, { citations: [cite] })] } }]);
  assert.deepEqual([page.title, page.detail, page.page, page.quote, rest.length], ["RWE annual report 2025, page 114", "Annual report", 114, "85.74", 0]);
  const [data] = sourcesOf([{ capability: "aggregate_holdings", result: holdings() }]);
  assert.deepEqual([data.title, data.detail, data.figure?.rows.length], ["Holdings", "Holdings of 12 November 2026", 2]);
});

test("a plan step reads in words: no ids, file endings, underscores or writer settings", () => {
  assert.equal(planStepText("universe_build"), "Choose the companies");
  assert.equal(planStepText("new_kind"), "New kind");
  assert.equal(planStepDetail({ params: { source: "Showcase_companies.json", universe_run_id: "r1", doc_types: ["annual_report"], options: { a: 1 } } }),
    "Source: Showcase companies. Document types: annual report");
  assert.equal(planStepDetail({ params: { goal: "Summarise it.", title: "Scope 1", detail: "balanced", purpose: "review" } }), "Goal: Summarise it. Title: Scope 1");
  assert.ok(planStepDetail({ params: { goal: "long ".repeat(80) } }).length <= 200);
});

test("tables and files show names instead of the ids beside them, and keep ids that have no name", () => {
  const id = "0b0e6f0e-6f3c-4a7e-9d59-0a1b2c3d4e5f";
  assert.deepEqual(plainRows([{ key: id, label: "SAP", value: 1 }]), [{ name: "SAP", value: 1 }]);
  assert.deepEqual(plainRows([{ company_id: id, company_name: "SAP", field_id: "f", field_name: "Scope 1", stored_field_id: "f", value: 1 }]), [{ company_name: "SAP", field_name: "Scope 1", value: 1 }]);
  assert.deepEqual(plainRows([{ company_id: id, value: 1 }]), [{ company_id: id, value: 1 }]);
  assert.deepEqual(plainResult({ groups: [{ key: "k", label: "SAP", value: 1 }], total: 1 }), { groups: [{ name: "SAP", value: 1 }], total: 1 });
});
