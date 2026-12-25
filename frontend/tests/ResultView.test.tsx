/** @vitest-environment jsdom */
// The bar chart of an answer writes its figures in the app's one number format, whatever the browser's language.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { BarChart } from "../src/components/BarChart";
import { AggregationView } from "../src/components/ResultView";
import type { AggregationResult } from "../src/types";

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
