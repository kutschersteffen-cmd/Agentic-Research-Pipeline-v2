import type { CompanyCase } from "./contents.ts";
import { numbers } from "./words.ts";

/** What stands in the fields of one company, as typed. */
export type TypedEffect = { low: string; change: string; high: string; passed: string };
export type TypedCase = { growth: string; terminal: string; wacc: string; effects: TypedEffect[] };

export const typedOf = ({ valuation: v }: CompanyCase): TypedCase => ({
  growth: v.revenue_growth_pct.join(", "), terminal: String(v.terminal_growth_pct), wacc: v.wacc_pct == null ? "" : String(v.wacc_pct),
  effects: (v.effects ?? []).map((e) => ({
    low: e.change_range ? String(e.change_range[0]) : "", change: String(e.change), high: e.change_range ? String(e.change_range[1]) : "", passed: (e.pass_through_pct ?? [0]).join(", "),
  })),
});

/** The company with what was typed, or a sentence that names the field no number can be read from. */
export function edited(one: CompanyCase, typed: TypedCase): CompanyCase | string {
  const read = (text: string) => { const found = numbers(text); return found?.length === 1 ? found[0] : null; };
  const fault = (what: string) => `${one.company}: ${what} is not a number.`;
  const growth = numbers(typed.growth), terminal = read(typed.terminal), wacc = read(typed.wacc);
  if (!growth) return fault("growth of revenue");
  if (terminal === null) return fault("growth after the forecast");
  if (wacc === null && !one.valuation.capital_cost) return fault("cost of capital");
  const effects = [];
  for (const [i, e] of (one.valuation.effects ?? []).entries()) {
    const t = typed.effects[i], change = read(t.change), passed = numbers(t.passed);
    const range = t.low.trim() || t.high.trim() ? ([read(t.low), read(t.high)] as const) : null;
    if (change === null) return fault(`the expected change of ${e.cause}`);
    if (range?.includes(null)) return fault(`the range of ${e.cause}`);
    if (!passed) return fault(`the share of ${e.cause} passed on`);
    effects.push({ ...e, change, change_range: range as [number, number] | null, pass_through_pct: passed });
  }
  return { ...one, valuation: { ...one.valuation, revenue_growth_pct: growth, terminal_growth_pct: terminal, wacc_pct: one.valuation.capital_cost ? null : wacc, effects } };
}
