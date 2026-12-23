import { test } from "node:test";
import assert from "node:assert/strict";
import { detailHref, fieldOf } from "../src/lib/argusDetail.ts";
import type { ExtractedField, ExtractionRecord } from "../src/types.ts";

// Argus results/detail, PR 2: the pure parts of the detail page.

test("the detail address carries the item key, encoded", () => {
  assert.equal(detailHref("flow1", "k1:capex:2025-12-31|a"), "#/argus/flow1/5/k1%3Acapex%3A2025-12-31%7Ca");
});

const field = (id: string, over: Partial<ExtractedField> = {}): ExtractedField =>
  ({ field_id: id, field_name: id, value: 1, citations: [], confidence: 0.7, grounded: true, conflicting_sources: false, period_end: "2025-12-31", ...over });

test("a row's stored field is found by its run, company and key", () => {
  const rec = { company_id: "c1", issuer_key: "k1", run_id: "r1", name: "A", fields: [field("capex")] } as unknown as ExtractionRecord;
  assert.equal(fieldOf([rec], "r1", "c1", "k1:capex:2025-12-31")?.field.field_id, "capex");
  assert.equal(fieldOf([rec], "r2", "c1", "k1:capex:2025-12-31"), null);
  assert.equal(fieldOf([rec], "r1", "c1", "k1:other:2025-12-31"), null);
});

