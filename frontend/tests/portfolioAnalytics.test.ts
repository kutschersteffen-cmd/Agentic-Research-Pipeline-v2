import test from "node:test";
import assert from "node:assert/strict";
import { coverageLine, csvName, formatValue, measureProblem, metricSections, scatterPoints, seriesCsv, tableCsv, type Analytics } from "../src/lib/portfolioAnalytics.ts";

const metric = (metric_id: string, name: string, unit: string | null, covered: number | null) => ({ metric_id, name, unit, aggregation: "sum", covered_weight_pct: covered });
const analytics: Analytics = {
  as_of: null,
  group_by: "company_id",
  metrics: [metric("market_value_eur", "Market value", "EUR", 100), metric("waci", "WACI", null, null)],
  rows: [
    { key: "a", label: "Alpha, Power", values: { market_value_eur: 120000000, waci: 3.5 }, matched_rule_ids: [] },
    { key: "b", label: "Beta Steel", values: { market_value_eur: 50, waci: null }, matched_rule_ids: [] },
  ],
  rows_before_filter: 2,
};

test("scatter needs two measures and over time one", () => {
  assert.equal(measureProblem("scatter", 1), "Scatter needs exactly two measures.");
  assert.equal(measureProblem("series", 2), "Over time needs exactly one measure.");
  assert.equal(measureProblem("scatter", 2), null);
  assert.equal(measureProblem("table", 6), null);
});

test("the table CSV has the group label and measure headers, raw numbers, empty for null, and quotes a comma", () => {
  assert.equal(tableCsv(analytics), 'Company,Market value (EUR),WACI\n"Alpha, Power",120000000,3.5\nBeta Steel,50,\n');
});

test("the series CSV has a column per portfolio name", () => {
  const csv = seriesCsv({ metric_id: "m", unit: "EUR", labels: { P1: "Fund One", P2: "Fund Two" }, points: [{ as_of: "2026-07-31", values: { P1: 1, P2: null } }] });
  assert.equal(csv, "Month end,Fund One,Fund Two\n2026-07-31,1,\n");
});

test("coverage rounds to whole percent and says n/a for a missing figure", () => {
  assert.equal(coverageLine(analytics.metrics), "Coverage: Market value 100% · WACI n/a");
});

test("scatter leaves out rows without both values and counts them", () => {
  const { points, left } = scatterPoints(analytics);
  assert.deepEqual(points, [{ label: "Alpha, Power", x: 120000000, y: 3.5 }]);
  assert.equal(left, 1);
});

test("numbers, the empty dash and the file name", () => {
  assert.equal(formatValue(120000000), "120,000,000");
  assert.equal(formatValue(null), "–");
  assert.equal(csvName(undefined), "portfolio-analytics-latest.csv");
  assert.equal(csvName("2026-07-31"), "portfolio-analytics-2026-07-31.csv");
});

test("a domain id reads as a heading", () => {
  assert.equal(metricSections([{ domain: "rd_lab" }])[0][0], "Rd lab");
});

test("measures sit under their domain, sorted, with no domain last as Other", () => {
  const sections = metricSections([{ domain: "transition" }, { domain: null }, { domain: "climate" }, { domain: "climate" }]);
  assert.deepEqual(sections.map(([h, items]) => [h, items.length]), [["Climate", 2], ["Transition", 1], ["Other", 1]]);
});
