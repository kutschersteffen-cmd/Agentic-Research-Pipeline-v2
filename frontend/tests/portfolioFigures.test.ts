import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { totals, type Position } from "../src/features/data_hub/portfolios/figures.ts";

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
