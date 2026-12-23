import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { activeShare, excludes, simulate, totals, withScope3, type Position, type Rule } from "../src/features/data_hub/portfolios/figures.ts";

// What the API answers for Fixture P; backend/tests/test_portfolio_workspace_pg.py fails when it no longer does.
const stored = JSON.parse(readFileSync(new URL("./fixtures/portfolioFixtureP.json", import.meta.url), "utf8")) as {
  positions: Record<"P1" | "P2", Position[]>;
  summary: ({ portfolio_id: string } & ReturnType<typeof totals>)[];
};

for (const id of ["P1", "P2"] as const)
  test(`the totals of ${id} equal the server's summary (AC-12)`, () => {
    const row = stored.summary.find((r) => r.portfolio_id === id)!;
    for (const [figure, value] of Object.entries(totals(stored.positions[id]))) {
      const served = row[figure as keyof typeof row] as number;
      assert.ok(value !== null && Math.abs(value - served) <= 0.01, `${figure}: ${value}, served ${served}`);
    }
  });

test("a group without positions has no means and no emissions", () => {
  assert.deepEqual(totals([]), {
    market_value_eur: 0, holdings: 0, esg: null, waci: null, financed_emissions_tco2e: null, financed_per_eur_m: null, coverage: null,
  });
});

const position = (key: string, sector: string, market_value_eur: number, facts: Partial<Position> = {}) => ({ key, name: key, sector, market_value_eur, ...facts }) as Position;
const without = (...keys: string[]): Rule[] => keys.map((value) => ({ criterion: "company", value }));
const volumes = (positions: Position[]) => Object.fromEntries(positions.map((p) => [p.key, Number(p.market_value_eur.toFixed(2))]));

test("the freed weight goes to the same sector first, or to all pro rata (AC-60)", () => {
  const held = [position("X1", "S", 20), position("X2", "S", 20), position("Y", "T", 60)];
  assert.deepEqual(volumes(simulate(held, without("X1"), "sector").after), { X2: 40, Y: 60 });
  assert.deepEqual(volumes(simulate(held, without("X1"), "all").after), { X2: 25, Y: 75 });
});

test("what has no neighbour in its sector goes to all (AC-91)", () => {
  const held = [position("X1", "S", 20), position("X2", "S", 20), position("Y", "T", 30), position("Z", "U", 30)];
  const { out, after } = simulate(held, without("X1", "Z"), "sector");
  assert.deepEqual(out.map((p) => p.key), ["X1", "Z"]);
  assert.deepEqual(volumes(after), { X2: 57.14, Y: 42.86 });
  assert.equal(Number(activeShare(held, after).toFixed(4)), 0.5);
});

test("a missing fact never excludes (AC-61)", () => {
  const bare = position("X", "S", 1, { coal: null });
  for (const criterion of ["coal_above", "oil_gas_above", "esg_below", "controversy_from", "intensity_above", "norms_violation", "transition_grade"] as const)
    assert.equal(excludes({ criterion, value: 0 }, bare), false, criterion);
});

test("only the controversy level excludes at its boundary (AC-62)", () => {
  const at = position("X", "S", 1, { esg: 4, controversy: 4, intensity: 500, coal: 0.07, oil_gas: 0.29, tobacco: 0.05, weapons: 0.05 });
  const limits = { esg_below: 4, controversy_from: 4, intensity_above: 500, coal_above: 7, oil_gas_above: 29, tobacco_above: 5, weapons_above: 5 } as const;
  const hit = Object.entries(limits).filter(([criterion, value]) => excludes({ criterion, value } as Rule, at)).map(([criterion]) => criterion);
  assert.deepEqual(hit, ["controversy_from"]);
  assert.ok(excludes({ criterion: "coal_above", value: 6.9 }, at) && excludes({ criterion: "esg_below", value: 4.1 }, at));
});

test("nothing is left when every company drops out", () => {
  const held = [position("X", "S", 1)];
  assert.deepEqual(simulate(held, without("X"), "sector").after, []);
});

test("Scope 3 counts where it is known, and a position without data stays without", () => {
  const factors = withScope3([position("A", "S", 1, { financed_12: 100, financed_3: 300 }), position("B", "S", 1, { financed_12: 50 }), position("C", "S", 1)]);
  assert.deepEqual(factors.map((p) => p.financed_12), [400, 50, undefined]);
});
