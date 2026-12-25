/** @vitest-environment jsdom */
// Answers, charts and the facts of a company write their figures in the app's one number format, whatever the browser's language.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { BarChart } from "../src/components/BarChart";
import { AggregationView } from "../src/components/ResultView";
import { FactsTable } from "../src/pages/company/FactsTable";
import type { AggregationResult, CompanyFactRow } from "../src/types";

beforeEach(() => vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} }));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const result = (metric: string): AggregationResult => ({
  spec_name: "Holdings", metric, group_by: "sector", as_of: "2026-04-30", total_market_value_eur: 1234567.8, unresolved_market_value_eur: 0,
  rows: [{ group_value: "Energy", market_value_eur: 1234567.8, holding_count: 1234, weighted_avg_value: 1234.567, coverage_pct: 1 }],
}) as AggregationResult;

it.each([["weighted_avg_datapoint", "1,234.57 t"], ["count", "1,234"], ["market_value", "EUR 1,234,568"]])("%s reads %s", (metric, text) => {
  render(<AggregationView result={result(metric)} unit="t" />);
  fireEvent.click(screen.getByRole("button", { name: "Chart" }));
  expect(screen.getByText(text)).toBeTruthy();
});

it("a chart without a format of its own keeps one decimal", () => {
  render(<BarChart data={[{ label: "A", value: 1234.56 }]} />);
  expect(screen.getByText("1,234.6")).toBeTruthy();
});

it("the table of an answer writes an average with its thousands, and says where there is none", () => {
  const averages = result("weighted_avg_datapoint");
  render(<AggregationView result={{ ...averages, rows: [...averages.rows, { ...averages.rows[0], group_value: "Banks", weighted_avg_value: null }] }} />);
  expect(screen.getByText("1,234.567")).toBeTruthy();
  expect(screen.getByText("no data")).toBeTruthy();
});

it("the facts of a company show a converted amount beside the reported one, and only the unit where both are the same", () => {
  const fact = (fact_id: number, value: number, canonical_unit: string | null = "EUR") => ({ fact_id, field_id: `f${fact_id}`, value, canonical_value: 1596000, canonical_unit, status: "approved", conflicting_sources: false, source_label: "Report" }) as unknown as CompanyFactRow;
  render(<FactsTable rows={[fact(1, 1596), fact(2, 1596000), fact(3, 1596, null), fact(4, 1596000, null)]} selected={null} onSelect={() => undefined} />);
  expect(screen.getByText("= 1,596,000 EUR")).toBeTruthy();
  expect(screen.getByText("= 1,596,000")).toBeTruthy(); // a figure without a unit
  expect(screen.getByText("EUR")).toBeTruthy();
});
