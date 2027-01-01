// A missing fact is not a zero: what Portfolio Analytics says when companies have no data (spec six-severe-ux-findings, slice 1).
import { describe, expect, it } from "vitest";
import { READY_MADE } from "../src/features/data_hub/portfolios/dashboards";
import { checkedBy, notChecked, type Position, type Rule } from "../src/features/data_hub/portfolios/figures";
import { esgNote, withCompanies } from "../src/features/data_hub/portfolios/gaps";
import { columnsOf, contentOf, figureOf, type PortfolioWidget } from "../src/features/data_hub/portfolios/widgets";

const company = (key: string, market_value_eur: number, facts: Partial<Position> = {}) => ({ key, name: key, sector: "S", market_value_eur, ...facts }) as Position;
/** P: A (60) has facts, B (30) and C (10) have none. */
const A = company("A", 60, { esg: 6.2, oil_gas: 0.1, controversial_weapons: false, coal: null, intensity: 100, financed_12: 5, transition_grade: "B" });
const P = [A, company("B", 30), company("C", 10)];
const CASH = company("cash", 20);
const COMPLETE = [company("X", 1, { esg: 5, controversy: 1, norms_violation: false, controversial_weapons: false, coal: 0, oil_gas: 0, tobacco: 0, weapons: 0, green: 0 })];

const base = READY_MADE[0].widgets[0];
const widget = (change: Partial<PortfolioWidget>): PortfolioWidget => ({ ...base, title: "", show: "chart", chart: "ranking", ...change });
const criterion = widget({ group: "esg_criterion", measure: "weight" });
const texts = (positions: Position[]) => Object.fromEntries(figureOf([{ name: "P", positions }], criterion).rows.map((r) => [r.label, r.text?.[0] ?? r.values[0]]));

describe("the note under the key figures (AC-1, AC-3, AC-6, AC-8)", () => {
  it("says how many companies have ESG data and that the others are not checked", () => {
    expect(esgNote(P)).toBe("ESG data for 1 of 3 companies, 60.0% of the value. The other 2 are not checked.");
  });
  it("does not count the cash line as a company", () => {
    expect(esgNote([...P, CASH])).toBe(esgNote(P));
  });
  it("says there is no ESG data at all", () => {
    expect(esgNote([company("B", 1), company("C", 1)])).toBe("No ESG data for this portfolio. Its 2 companies are not checked.");
  });
  it("is left out when every company has a score", () => {
    expect(esgNote(COMPLETE)).toBeNull();
  });
  it("starts with the name of the portfolio when two are compared", () => {
    expect(esgNote(P, "Fund P")).toMatch(/^Fund P: ESG data for 1 of 3 companies/);
  });
});

describe("the key figures (AC-61)", () => {
  it("name the companies behind them while others lack the fact", () => {
    expect(withCompanies("of 10", P, "esg")).toBe("of 10, 1 company");
    expect(withCompanies("tCO2e/EUR m", P, "intensity")).toBe("tCO2e/EUR m, 1 company");
  });
  it("stay as they are when every company has the fact, or none has it", () => {
    expect(withCompanies("of 10", COMPLETE, "esg")).toBe("of 10");
    expect(withCompanies("of 10", [company("B", 1)], "esg")).toBe("of 10");
  });
  it("write the number of companies in the second line of the ESG score and Transition grade widgets", () => {
    const sides = [{ name: "P", positions: P }];
    expect(contentOf(sides, widget({ group: "esg_score", measure: "esg" })).subtitle).toBe("ESG score and its three pillars, 1 company");
    expect(contentOf(sides, widget({ group: "transition_grade", measure: "weight" })).subtitle).toBe("Weight by transition grade, 2 without a grade");
  });
});

describe("Exposure to ESG criteria (AC-2, AC-63, AC-62, AC-64)", () => {
  it("reads 'hit of known', and a dash without a bar where no company has the fact", () => {
    const figure = figureOf([{ name: "P", positions: P }], criterion);
    const row = (label: string) => figure.rows.find((r) => r.label === label)!;
    expect(row("Oil and gas revenue above 5%").text).toEqual(["1 of 1"]);
    expect(row("Controversial weapons").text).toEqual(["0 of 1"]);
    expect(row("Coal revenue above 5%").text).toEqual(["—"]);
    expect(row("Coal revenue above 5%").values).toEqual([null]);
  });
  it("keeps percentages where every company has a score and the fact", () => {
    const figure = figureOf([{ name: "P", positions: COMPLETE }], criterion);
    expect(figure.rows.every((r) => r.text === undefined)).toBe(true);
    expect(texts(COMPLETE)["Oil and gas revenue above 5%"]).toBe(0);
  });
  it("changes only the criterion without data when every company has a score", () => {
    const rated = [company("X", 1, { esg: 5, oil_gas: 0 }), company("Y", 1, { esg: 4, oil_gas: 0.2 })];
    const t = texts(rated);
    expect(t["Oil and gas revenue above 5%"]).toBe(0.5);
    expect(t["Coal revenue above 5%"]).toBe("—");
  });
  it("keeps the Weight column of the table a number, empty where no company has the fact", () => {
    const sides = [{ name: "P", positions: P }];
    const { rows } = contentOf(sides, criterion);
    const [weight] = columnsOf(criterion, sides);
    expect(rows.map((r) => [r.label, weight.value(r)]).filter(([label]) => /Coal|Oil/.test(label as string))).toEqual([["Oil and gas revenue above 5%", 100], ["Coal revenue above 5%", null]]);
  });
  it("names the companies behind the share in the second line", () => {
    expect(contentOf([{ name: "P", positions: P }], criterion).subtitle).toBe("Share of the 1 company with ESG data, by market value");
    expect(contentOf([{ name: "P", positions: COMPLETE }], criterion).subtitle).not.toMatch(/ESG data/);
  });
  it("reads 'hit of known' on both sides of a comparison, with no difference, when either has a gap", () => {
    const sides = [{ name: "P", positions: P }, { name: "Q", positions: COMPLETE }];
    const content = contentOf(sides, criterion);
    const oil = content.rows.find((r) => r.label === "Oil and gas revenue above 5%")!;
    const [first, second, difference] = content.columns;
    expect([first.text(oil), second.text(oil), difference.text(oil), difference.value(oil)]).toEqual(["1 of 1", "0 of 1", "—", null]);
    expect(content.subtitle).toBe("Share of the companies with ESG data, by market value");
  });
});

describe("Exclusions (AC-4, AC-5)", () => {
  const weapons: Rule = { criterion: "controversial_weapons", value: true };
  const sector: Rule = { criterion: "sector", value: "Other" };
  it("counts the companies that no rule took out and that lack the fact a rule needs", () => {
    expect(notChecked([...P, CASH], [weapons]).map((p) => p.key)).toEqual(["B", "C"]);
  });
  it("does not count a company that another rule takes out", () => {
    expect(notChecked(P, [weapons, { criterion: "company", value: "B" }]).map((p) => p.key)).toEqual(["C"]);
  });
  it("counts nothing for a rule by sector", () => {
    expect(notChecked(P, [sector])).toEqual([]);
  });
  it("tells how many of the checked companies a rule takes out", () => {
    expect(checkedBy(weapons, [...P, CASH])).toEqual({ known: 1, hit: 0, gap: true });
    expect(checkedBy({ criterion: "oil_gas_above", value: 5 }, P)).toEqual({ known: 1, hit: 1, gap: true });
    expect(checkedBy(sector, P)).toBeNull();
  });
});
