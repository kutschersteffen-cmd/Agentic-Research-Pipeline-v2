import { describe, expect, it } from "vitest";
import { OWN, fold, select, showsFiled, totals, votesOf, yearsOfSource, type Dimension } from "../src/features/stewardiq/voting/cube";
import { both, filtersOf, queryOf, withFilters, type Filters } from "../src/features/stewardiq/voting/filters";
import { breachesByCompany, breachesOf, isFiltered, repeatsIn, timesAgainst } from "../src/features/stewardiq/voting/repeated";
import { MEASURES } from "../src/features/stewardiq/voting/measures";
import { KINDS, cube, filedOnly, repeats } from "./votingFixture";

const votes = votesOf(cube());
const counted = (filters: Filters) => totals(select(votes, filters));
const groups = (dimension: Dimension, filters: Filters = {}) => Object.fromEntries(fold(select(votes, filters), [dimension]).map((g) => [g.keys[0], g.counts.items]));

describe("counting votes in the browser", () => {
  it("counts a meeting once per fund, and shares of the votes cast only (AC-103)", () => {
    const one = votesOf(cube({ meetings: [["vds", "2025-05-03", 0, "DE", "Europe (ex-UK)", "Annual", [0, 1], [KINDS.for, 1, KINDS.against, 1, KINDS.doNotVote, 1]]] }));
    const c = totals(select(one, {}));
    expect([MEASURES.for_pct.of(c, c), c.fundVotes, MEASURES.share_pct.of(c, c), c.meetings]).toEqual([50, 2, 100, 1]);
  });

  it("reads our own votes unless a source is chosen", () => {
    expect(counted({})).toMatchObject({ meetings: 3, items: 12, against: 5, reasons: 2, cast: 11 });
    expect(counted({ source: ["npx_urth_demo"] }).items).toBe(3);
    expect(counted({ source: ["all"] }).meetings).toBe(4);
    expect([showsFiled(votes, {}), showsFiled(votes, { source: ["npx_urth_demo"] }), showsFiled(votesOf(filedOnly()), {})]).toEqual([false, true, true]);
  });

  it("counts an item in each of its categories and leaves out what has no value", () => {
    expect(groups("category")).toEqual({ "DIRECTOR ELECTIONS": 9, "SHAREHOLDER RIGHTS AND DEFENSES": 2, "CORPORATE GOVERNANCE": 2, "AUDIT-RELATED": 1 });
    expect(groups("topic")).toEqual({ "AI governance": 2 });
    expect(groups("sector")).toEqual({ Utilities: 9, Energy: 3 });
  });

  it("keeps an empty value apart from a missing one, and one pair of values from another", () => {
    const m = (region: string, type: string | null, funds: number[]) => ["vds", "2025-05-03", 0, "DE", region, type, funds, [KINDS.for, 1]];
    const some = select(votesOf(cube({ meetings: [m("", null, [0]), m("", "", [0, 1]), m("Asia", null, [1]), m("Asia", "", [0])] as never })), {});
    expect(fold(some, ["meeting_type"]).map((g) => [g.keys, g.counts.meetings])).toEqual([[[""], 2]]);
    expect(fold(some, ["region", "fund"]).map((g) => [...g.keys, g.counts.items])).toEqual([["", "1:1", 2], ["", "1:2", 1], ["Asia", "1:2", 1], ["Asia", "1:1", 1]]);
  });

  it("counts guidelines for votes against only", () => expect(groups("guideline")).toEqual({ "board.independence": 2, "audit.tenure": 1 }));

  it("groups by what a meeting is", () => {
    expect(groups("month")).toEqual({ 5: 9, 6: 3 });
    expect(groups("meeting_type")).toEqual({ Annual: 9, Special: 3 });
    expect(groups("company")).toEqual({ DE0000000001: 9, "Borealis Inc": 3 });
    expect(groups("fund")).toEqual({ "1:1": 9, "1:2": 8 });
    expect(groups("legal_entity", { source: ["all"] })).toEqual({ Alpha: 9, Beta: 8, npx_urth_demo: 3 });
    expect(groups("source", { source: ["all"] })).toEqual({ vds: 12, npx_urth_demo: 3 });
  });

  it("counts the votes of a fund, a legal entity, a company, a year and against management", () => {
    expect(counted({ fund: ["1:2"] })).toMatchObject({ meetings: 2, fundVotes: 2 });
    expect(counted({ legal_entity: ["Alpha"] })).toMatchObject({ meetings: 2, fundVotes: 2 });
    expect(counted({ company: ["Acme"], year: ["2025"] }).items).toBe(4);
    expect(counted({ against_only: true })).toMatchObject({ items: 5, meetings: 2 });
    expect(counted({ vote: ["for"], country: ["US"] }).items).toBe(3);
  });

  it("gives each legal entity its own fund votes", () => {
    const byEntity = fold(select(votes, {}), ["legal_entity"]).map((g) => [g.keys[0], g.counts.fundVotes]);
    expect(Object.fromEntries(byEntity)).toEqual({ Alpha: 2, Beta: 2 });
  });
});

describe("votes against that come back", () => {
  it("finds a breach in two years whatever year is chosen, and leaves out case by case (AC-111)", () => {
    for (const filters of [{}, { year: ["2025"] }]) expect(breachesOf(votes, filters)).toEqual([{ company: "DE0000000001", area: "board", years: { 2024: 1, 2025: 1 }, items: 2 }]);
    expect(breachesOf(votes, { country: ["US"] })).toEqual([]);
  });

  it("lists the company with the most subjects first", () => {
    const b = (company: string, area: string, years: Record<string, number>) => ({ company, area, years, items: Object.values(years).reduce((x, y) => x + y) });
    const list = breachesByCompany([b("A", "x", { 2024: 1, 2025: 1 }), b("B", "x", { 2024: 1, 2025: 1 }), b("B", "y", { 2024: 1, 2025: 1 }), b("C", "x", { 2024: 1, 2025: 5 }), b("D", "x", { 2024: 1, 2025: 1, 2026: 1 })]);
    expect(list.map((c) => c.company)).toEqual(["B", "D", "C", "A"]);
  });

  it("filters the repeat cases", () => {
    const found = (filters: Filters) => repeatsIn(votes, repeats, filters).length;
    expect([found({}), found({ year: ["2024"] }), found({ country: ["DE"] }), found({ country: ["US"] }), found({ area: ["audit.auditor_tenure"] }), found({ pillar: ["E"] }), found({ category: ["AUDIT-RELATED"] })]).toEqual([1, 1, 1, 0, 0, 0, 0]);
    expect([isFiltered({ year: ["2024"] }), isFiltered({ country: ["DE"] })]).toEqual([false, true]);
    expect([timesAgainst(repeats.items[0]), yearsOfSource(votes, OWN)]).toEqual([2, ["2024", "2025"]]);
  });
});

describe("the filters in the address", () => {
  it("keeps the rest of the address and reads back what it wrote", () => {
    const filters: Filters = { year: ["2025"], fund: ["1:1", "1:2"], against_only: true, q: "pay" };
    const params = withFilters(new URLSearchParams("view=overview&year=2024&vote=for"), filters);
    expect(params.get("view")).toBe("overview");
    expect(filtersOf(params)).toEqual(filters);
    expect(queryOf(filters)).toMatchObject({ year: [2025], fund: ["1:1", "1:2"], against_only: true });
  });

  it("applies the filters of the page and of a widget together", () => {
    expect(both({ year: ["2025"], country: ["DE"] }, { country: ["DE", "US"], region: ["Europe"] })).toMatchObject({ year: ["2025"], country: ["DE"], region: ["Europe"] });
  });
});
