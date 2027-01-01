// Provider benchmark, slice 2 (spec provider-benchmark): the text the comparison shows.
import { describe, expect, it } from "vitest";
import { arpText, filterRows, interval, pct, providerText, reviewHref, runLabel, sourceText, stepOf, type Row } from "../src/features/data_hub/definitions/benchmarks/format";

const row = (over: Partial<Row>): Row => ({ company_id: "c", company_name: "C", field_id: "f", outcome: "different", provider_code: "p", ...over });
const cell = (over: object) => ({ value_state: "found", ...over }) as Row["arp"];

describe("benchmark texts", () => {
  it("writes percentages, intervals and missing numbers", () => {
    expect([pct(0.5), pct(0.666), pct(null), interval(0.09, 0.91), interval(null, 0.9)]).toEqual(["50 %", "67 %", "–", "9–91 %", "–"]);
  });

  it("shows the ARP value with its unit, not found, not applicable, and a no-result reason (AC-25d)", () => {
    expect(arpText(row({ arp: cell({ value: 1100, unit: "t" }) }))).toBe("1,100 t");
    expect(arpText(row({ arp: cell({ value_state: "not_found" }) }))).toBe("not found");
    expect(arpText(row({ arp: cell({ value_state: "not_applicable" }) }))).toBe("not applicable");
    const none = (arp_reason: string | null) => arpText(row({ arp: null, arp_reason, outcome: "no_result" }));
    expect([none("no_documents"), none("documents_held"), none("field_held"), none("no_result_row"), none(null)]).toEqual([
      "no result (no document)", "no result (documents held)", "no result (value held)", "no result (company not extracted)", "no result",
    ]);
  });

  it("shows the provider value with its unit, and the source as page and quote", () => {
    expect(providerText(row({ provider_value: 1000, provider_unit: "t" }))).toBe("1,000 t");
    expect(providerText(row({ provider_value: null }))).toBe("–");
    expect(sourceText(row({ arp: cell({ page: 14, quote: "Scope 1: 1,100 t" }) }))).toBe('p. 14: "Scope 1: 1,100 t"');
    expect(sourceText(row({ arp: cell({ page: 3 }) }))).toBe("p. 3");
    expect(sourceText(row({ arp: cell({}) }))).toBeNull();
    expect(sourceText(row({ arp: null }))).toBeNull();
  });

  it("filters rows by outcome; Differences is the default set", () => {
    const rows = ["equal", "different", "arp_only", "provider_only", "no_result", "both_empty"].map((outcome) => row({ outcome }));
    expect(filterRows(rows, "Differences").map((r) => r.outcome)).toEqual(["different", "arp_only", "provider_only", "no_result"]);
    expect(filterRows(rows, "Equal")).toHaveLength(1);
    expect(filterRows(rows, "Both empty")).toHaveLength(1);
    expect(filterRows(rows, "All")).toHaveLength(6);
  });

  it("parses steps and builds the run label and review link", () => {
    expect([stepOf("1"), stepOf("4"), stepOf("9"), stepOf("0"), stepOf("x"), stepOf(undefined)]).toEqual([1, 4, null, null, null, null]);
    expect(runLabel({ reporting_year: 2024, schema_version: 1, profile: null } as never, "Alpha")).toBe("2024\u2003Alpha v1\u2003default");
    expect(reviewHref("run 1", "a/b")).toBe("#/argus/review/run%201/a%2Fb");
  });
});
