// What the widgets of Portfolio Analytics show (spec portfolios-workspace, slice 4), on the positions of Fixture P.
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { READY_MADE } from "../src/features/data_hub/portfolios/dashboards";
import { csvOf } from "../src/features/data_hub/portfolios/exportFile";
import type { Position } from "../src/features/data_hub/portfolios/figures";
import { inExport } from "../src/features/data_hub/portfolios/WidgetBoard";
import { changed, figureOf, measuresFor, rowsOf, subtitleOf, titleOf, type PortfolioWidget } from "../src/features/data_hub/portfolios/widgets";
import { totals } from "../src/features/data_hub/portfolios/figures";

const P1: Position[] = JSON.parse(readFileSync("tests/fixtures/portfolioFixtureP.json", "utf8")).positions.P1;
const [overview, esgAndClimate] = READY_MADE.map((d) => d.widgets);
const sectors = overview[0];
const show = (change: Partial<PortfolioWidget>) => ({ ...sectors, title: "", ...change });
const shares = (widget: PortfolioWidget) => figureOf(P1, widget).rows.map((r) => [r.label, r.values[0]]);

describe("the rows", () => {
  it("are the parts of the portfolio, the largest first", () => {
    expect(shares(sectors)).toEqual([["Utilities", 0.625], ["Materials", 0.3125], ["Cash and other", 0.0625]]);
  });
  it("add up to the totals of the portfolio in every grouping", () => {
    const whole = totals(P1);
    for (const group of ["sector", "region", "country", "company"] as const)
      for (const [measure, total] of [["market_value", whole.market_value_eur], ["financed_emissions", whole.financed_emissions_tco2e]] as const)
        expect(rowsOf(P1, show({ group, measure })).reduce((sum, r) => sum + (r.figures[measure] ?? 0), 0), `${group}, ${measure}`).toBeCloseTo(total!, 6);
  });
  it("keep a missing fact missing", () => {
    expect(shares(show({ measure: "esg" }))).toEqual([["Materials", 6], ["Utilities", 3], ["Cash and other", null]]);
  });
  it("keep the order of the grades", () => {
    const grades = rowsOf(P1, esgAndClimate[3]).map((r) => r.label);
    expect(grades).toEqual([...grades].sort());
  });
  it("cut the weight by a second grouping into shares of the whole portfolio", () => {
    const figure = figureOf(P1, show({ chart: "stacked", split_by: "region" }));
    expect(figure.rows.map((r) => r.values.reduce<number>((a, b) => a + (b ?? 0), 0))).toEqual([0.625, 0.3125, 0.0625]);
  });
});

describe("a change of the settings", () => {
  it("offers a chart of parts only measures that add up", () => {
    expect(measuresFor(show({ chart: "donut" }))).toEqual(["weight", "market_value", "financed_emissions", "holdings"]);
    expect(changed(show({ measure: "waci" }), { chart: "donut" }).measure).toBe("weight");
  });
  it("draws a ranking when the chart cannot show the new group", () => {
    expect(changed(show({ chart: "treemap" }), { group: "esg_criterion" }).chart).toBe("ranking");
  });
  it("names a widget anew, but keeps the title a person has written", () => {
    expect(changed(sectors, { group: "country" }).title).toBe("Weight by country");
    expect(changed(sectors, { measure: "esg" }, [sectors.title]).title).toBe("ESG score by sector");
    expect(changed({ ...sectors, title: "Mine" }, { measure: "esg" }, [sectors.title]).title).toBe("Mine");
    expect(titleOf(show({}))).toBe("Weight by sector");
    expect(subtitleOf(show({ chart: "heatmap", split_by: "region" }))).toBe("Weight by sector and region");
  });
});

describe("an export", () => {
  it("holds bare numbers under heads with their unit (AC-83)", () => {
    const lines = csvOf([inExport(sectors, P1)]).trim().split(/\r?\n/);
    expect(lines[0]).toBe("Sector,Weight (%),Market value (EUR),Holdings,ESG score");
    expect(lines).toHaveLength(4);
    expect(lines[1]).toBe("Utilities,62.5,100000000,1,3");
  });
  it("puts several widgets below each other and disarms texts that a spreadsheet would run", () => {
    const table = { ...inExport(sectors, P1), rows: [["=1+1", 2]] };
    const text = csvOf([table, { ...table, title: "Again" }]);
    expect(text).toContain("'=1+1,2");
    expect(text).toMatch(/^Sector allocation/);
    expect(text).toMatch(/\n\nAgain/);
  });
});
