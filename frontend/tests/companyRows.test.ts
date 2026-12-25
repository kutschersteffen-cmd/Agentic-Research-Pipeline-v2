import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { sortRows, type CompanyRow } from "../src/features/data_hub/companies/companyRows.ts";

const row = (id: string, name: string, country: string | null): CompanyRow => ({ id, name, country, ticker: null, sector: null, revenue: null, capexPct: null, rndPct: null });
const ROWS = [row("1", "Zeta", "france"), row("2", "beta", null), row("3", "Alpha", "Germany"), row("4", "Acme", "France"), row("5", "Übung", ""), row("6", "acme", "France")];
const ids = (rows: CompanyRow[]) => rows.map((r) => r.id).join("");

describe("sortRows (shadcn-look decision 11)", () => {
  it("keeps the order without a sort", () => assert.equal(ids(sortRows(ROWS, null)), "123456"));
  it("sorts capital and small letters alike, ties by name and then id, rows without a value last", () => {
    assert.equal(ids(sortRows(ROWS, { by: "country", desc: false })), "461325");
    assert.equal(ids(sortRows(ROWS, { by: "country", desc: true })), "346125");
  });
  it("sorts by code point, as the server does", () => assert.equal(ids(sortRows(ROWS, { by: "name", desc: false })), "463215"));
});
