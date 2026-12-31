// Cash is no holding, and a small amount never reads as zero (spec ten-small-ux-findings, slice 1).
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { formatDifference, formatPoints, formatRelative, formatShare, formatSmallShare, formatVolume } from "../src/features/data_hub/portfolios/format";
import { groupRows, simulate, totals, type Position } from "../src/features/data_hub/portfolios/figures";
import { ALL_HOLDINGS, FACETS, companiesIn, facetRows, listed, overlap } from "../src/features/data_hub/portfolios/holdings";
import { joinedRows } from "../src/features/data_hub/portfolios/widgets";

const STORED: Record<"P1" | "P2", Position[]> = JSON.parse(readFileSync("tests/fixtures/portfolioFixtureP.json", "utf8")).positions;
const cash = STORED.P1.find((p) => p.key === "cash")!;

describe("cash is no holding", () => {
  it("is left out of the holdings of the totals and of every widget group (AC-7, AC-8)", () => {
    expect(totals(STORED.P1).holdings).toBe(2);
    expect(totals(STORED.P1).market_value_eur).toBe(160_000_000);
    expect(groupRows(STORED.P1, "sector").find((r) => r.key === "Cash and other")!.figures.holdings).toBe(0);
  });
  it("is in both portfolios without being counted, and the row says it is held in both (AC-6)", () => {
    const both = [{ name: "A", positions: [cash, STORED.P1[0]] }, { name: "B", positions: [{ ...cash }, STORED.P1[0]] }];
    const rows = joinedRows(both, "company");
    expect(overlap(rows)).toMatchObject({ both: 1, first: 0, second: 0 });
    expect(listed(rows, { ...ALL_HOLDINGS, heldIn: "both" }, ["A", "B"]).map((r) => r.key)).toContain("cash");
  });
  it("is no company that a rule takes out (AC-64)", () => {
    const { out } = simulate(STORED.P1, [{ criterion: "sector", value: "Cash and other" }, { criterion: "company", value: "00000000-0000-0000-0000-000000000002" }], "all");
    expect(out.map((p) => p.key)).toHaveLength(2);
    expect(totals(out).holdings).toBe(1);
  });
});

describe("a small amount does not read as zero", () => {
  it("in volumes (AC-10, AC-12)", () => {
    expect([0, 40, 49_000, 51_000, 30_000_000, 160_000_000].map(formatVolume)).toEqual(
      ["EUR 0.0m", "<EUR 0.0001m", "EUR 0.049m", "EUR 0.1m", "EUR 30.0m", "EUR 160.0m"]);
    expect([-30_000, -40].map(formatVolume)).toEqual(["EUR -0.03m", ">EUR -0.0001m"]);
    expect(formatVolume(100_000_000 / 3369)).toBe("EUR 0.03m");
  });
  it("in shares (AC-11)", () => {
    expect([0, 0.000000042, 0.000042, 0.0004, 0.313].map(formatShare)).toEqual(["0.0%", "<0.0001%", "0.0042%", "0.04%", "31.3%"]);
    expect(formatShare(null)).toBe("–");
  });
  it("but not in differences (AC-13, AC-68)", () => {
    expect(formatRelative(1.0001, 1)).toBe("0.0%");
    expect(formatDifference(30_000, 0, formatVolume)).toBe("EUR 0.0m");
    expect(formatDifference(60_000, 0, formatVolume)).toBe("+EUR 0.1m");
    expect(formatDifference(0.0004, 0, formatPoints)).toBe("0.0 pp");
    expect(formatSmallShare(0.00004)).toBe("0.00%");
  });
});

describe("cash in the filters of Holdings (spec recheck-findings, slice 2)", () => {
  const counted = (rows: { count: number }[]) => rows.reduce((all, r) => all + r.count, 0);
  it("is not counted, and its own sector and country stay with 0 (AC-29)", () => {
    const rows = joinedRows([{ name: "P1", positions: STORED.P1 }], "company");
    expect(FACETS.map(({ id }) => counted(facetRows(rows, ALL_HOLDINGS, ["P1"], id)))).toEqual([2, 2]);
    expect(facetRows(rows, ALL_HOLDINGS, ["P1"], "country")).toContainEqual({ value: "Not linked", count: 0 });
  });
  it("can still be filtered: the cash row is then the only one (AC-30)", () => {
    const onlyCash = STORED.P1.map((p) => (p.key === "cash" ? { ...p, country: "Luxembourg" } : p));
    const rows = joinedRows([{ name: "P1", positions: onlyCash }], "company");
    expect(facetRows(rows, ALL_HOLDINGS, ["P1"], "country").find((r) => r.value === "Luxembourg")?.count).toBe(0);
    expect(listed(rows, { ...ALL_HOLDINGS, country: "Luxembourg" }, ["P1"]).map((r) => r.key)).toEqual(["cash"]);
  });
  it("is not counted in a comparison either: both bars add up to the companies of the title (AC-31)", () => {
    const names = ["P1", "P2"];
    const rows = joinedRows([{ name: "P1", positions: STORED.P1 }, { name: "P2", positions: [...STORED.P2, cash] }], "company");
    const companies = companiesIn(rows).length;
    expect(companies).toBe(3);
    expect(FACETS.map(({ id }) => counted(facetRows(rows, ALL_HOLDINGS, names, id)))).toEqual([companies, companies]);
  });
});
