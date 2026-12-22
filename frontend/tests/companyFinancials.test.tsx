// The worked-out figures of the company Overview (spec company-page AC-3 to AC-6, AC-58).
import { describe, expect, it } from "vitest";
import { commonCurrency, financialLines, financialsOf, keyFigures } from "../src/features/data_hub/companies/companyFinancials";
import { segmentName } from "../src/features/data_hub/companies/ledgerFormat";
import type { S } from "../src/types";

const row = (value: number | null, unit = "USD million") => (value == null ? null : ({ fact_id: value, value, unit }) as unknown as S["ValueRow"]);
const of = (years: number[], cagr_pct: number | null, series: Record<string, (number | null)[]>) =>
  financialsOf({ years, cagr_pct, series: Object.fromEntries(Object.entries(series).map(([k, v]) => [k, v.map((x) => row(x))])) }, undefined);
const line = (f: ReturnType<typeof of>, label: string) => financialLines(f).find((l) => l.label === label)?.cells.map((c) => c.text);

describe("keyFigures", () => {
  it("shows margin, share and net cash of the newest year", () => {
    const f = of([2023, 2024, 2025], 10, { revenue: [100, 110, 121], operating_income: [null, null, 12.1], capex: [null, null, 24.2], net_debt: [null, null, -5] });
    expect(keyFigures(f).map((k) => [k.label, k.text, k.note])).toEqual([
      ["Revenue", "121 USD m", "FY2025"], ["Revenue growth", "+10.0%", "a year, 2023–2025"], ["Operating income", "12.1 USD m", "10.0% margin"],
      ["Capex", "24.2 USD m", "20.0% of revenue"], ["Net cash", "5 USD m", "FY2025"],
    ]);
  });

  it("says net debt from zero on, and R&D without any", () => {
    expect(keyFigures(of([2025], null, { net_debt: [0] }))[4].label).toBe("Net debt");
    expect(keyFigures(of([2025], null, { rnd: [6] }))[4]).toMatchObject({ label: "R&D", text: "6 USD m" });
  });

  it("names the year of an amount older than the newest revenue, and why there is no growth", () => {
    expect(keyFigures(of([2024, 2025], null, { revenue: [100, 120], capex: [10, null] }))[3].note).toBe("10.0% of revenue, FY2024");
    expect(keyFigures(of([2025], null, { revenue: [100] }))[1]).toMatchObject({ text: "—", note: "one year stored" });
    expect(keyFigures(of([], null, {}))[1].note).toBe("no revenue stored");
  });
});

describe("financialLines", () => {
  it("shows growth only over one calendar year in one unit", () => {
    expect(line(of([2022, 2024, 2025], null, { revenue: [100, 120, 132] }), "Growth")).toEqual(["—", "—", "10.0%"]);
    expect(line(of([2022, 2024], null, { revenue: [100, 120] }), "Growth")).toEqual(["—", "—"]); // AC-58: the row stays
    const mixed = financialsOf({ years: [2024, 2025], cagr_pct: null, series: { revenue: [row(100), row(110, "EUR million")] } }, undefined);
    expect(financialLines(mixed).map((l) => [l.label, l.cells[1].text])).toEqual([["Revenue", "110 EUR m"], ["Growth", "—"]]);
    expect([commonCurrency(mixed), financialLines(mixed)[0].cells.map((c) => c.text)]).toEqual(["", ["100 USD m", "110 EUR m"]]);
  });

  it("leaves out a figure without any value", () => {
    expect(financialLines(of([2025], null, { revenue: [100], capex: [null] })).map((l) => l.label)).toEqual(["Revenue"]);
  });
});

it("segmentName makes a filing's names readable", () => {
  expect(["UNITED STATES", "Non-US", "North America Segment", "AWS", "Online Stores"].map((n) => segmentName(n, "geography"))).toEqual(["United States", "Rest of the world", "North America", "AWS", "Online Stores"]);
  expect([segmentName("EMEA", "geography"), segmentName("JAPAN", "geography"), segmentName("CMBU", "operating_segment")]).toEqual(["EMEA", "Japan", "CMBU"]);
});
