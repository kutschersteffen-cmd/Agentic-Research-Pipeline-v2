import { describe, expect, it } from "vitest";
import indicators from "../../backend/arp/transition_data/data/indicators.json";
import { label, runHeadline } from "../src/lib/argusStart";
import { companyIdText, fieldTitle } from "../src/lib/fieldNames";
import { valueText } from "../src/lib/fieldValue";

describe("names a person reads instead of stored codes", () => {
  it("every transition-plan indicator has a short name of its own", () => {
    const names = indicators.map((i) => fieldTitle(i.identifier));
    expect(names.filter((n) => /_\d+$|^A /.test(n))).toEqual([]);
    expect(new Set(names).size).toBe(indicators.length);
  });

  it("turns a code into words and leaves a written name alone", () => {
    expect([fieldTitle("net_sales"), fieldTitle("Absolute target year"), fieldTitle("W2")]).toEqual(["Net sales", "Absolute target year", "W2"]);
    expect([companyIdText("quest_one"), companyIdText("RWE"), companyIdText("isin_DE0007236101")]).toEqual(["Quest One", "RWE", "isin_DE0007236101"]);
    expect([valueText(true), valueText(false), valueText("true")]).toEqual(["Yes", "No", "true"]);
  });

  it("names a run by its schema or theme, never by its id", () => {
    const run = (run_type: string, params: Record<string, unknown>) => ({ run_id: "r_0123456789", run_type, params, created_at: "2026-11-29T21:59:00" });
    expect(label(run("theme", { theme_name: "Electrolyser makers" }))).toBe("Electrolyser makers");
    expect(label(run("emerging_themes", {}))).toBe("Emerging themes");
    expect(runHeadline(run("extraction", { schema_name: "Plan", schema_version: "s:v2" }))).toBe("Plan v2\u200329 Nov 2026, 21:59");
  });
});
