// The Schema Workbench without React (spec schema-workbench-a, slice 1): the field form, new field ids, deletion, search, change texts.
import { describe, expect, it } from "vitest";
import { applyForm, deletionBlocked, docTypesText, EMPTY_FORM, formOf, missingLabel, withField } from "../src/features/transition/workbench/fieldForm";
import { changesText, matching } from "../src/features/transition/workbench/tables";
import type { DataPointSchema, FieldDefinition, SchemaOverviewRow } from "../src/types";

const field = (over: Partial<FieldDefinition> = {}): FieldDefinition => ({
  field_id: "a", name: "Total capex", description: "What", data_type: "currency_amount", unit: "EUR", extraction_instructions: "How", required: false,
  source_doc_types: [], seed_keywords: [], ...over,
});
const schema = (schema_id: string, fields = [field()]): DataPointSchema => ({ schema_id, name: "S", description: "", created_at: "", fields });
const filled = { ...EMPTY_FORM, name: "Plan end year", data_type: "number" as const, description: "What", extraction_instructions: "How" };

describe("field form", () => {
  it("leaves a field that was not touched exactly as it is", () => {
    const routed = field({ document_routing: { doc_types: ["10-K"], sections: ["Notes"], fallback: false }, source_doc_types: ["other"], unit: null });
    expect(applyForm(routed, formOf(routed))).toEqual(routed);
  });

  it("stores section headings and document types in the routing (AC-31b)", () => {
    const f = field({ source_doc_types: ["10-K", "sustainability_report"] });
    const form = formOf(f);
    expect(form.doc_types).toEqual(["10-K", "sustainability_report"]);
    const saved = applyForm(f, { ...form, sections: ["Investments"] });
    expect(saved.document_routing).toEqual({ doc_types: ["10-K", "sustainability_report"], sections: ["Investments"], fallback: true });
    expect(saved.source_doc_types).toEqual(f.source_doc_types);
  });

  it("stores document types without headings on the field and in a routing that exists, new ones last", () => {
    const plain = field({ source_doc_types: ["other", "10-K"] });
    const types = applyForm(plain, { ...formOf(plain), doc_types: ["annual_report", "10-K", "other"] });
    expect(types.source_doc_types).toEqual(["other", "10-K", "annual_report"]);
    expect(types.document_routing).toBeUndefined();
    const routed = field({ document_routing: { doc_types: ["10-K"], sections: ["Notes"], fallback: false } });
    const cleared = applyForm(routed, { ...formOf(routed), sections: [], doc_types: [] });
    expect(cleared).toMatchObject({ source_doc_types: [], document_routing: { doc_types: [], sections: [], fallback: false } });
  });

  it("clears a unit and the choices of another type, and drops a removed graph keyword", () => {
    const f = field({ data_type: "enum", allowed_values: ["x"], seed_keywords: ["k", "g"], graph_keywords: ["g"] });
    const saved = applyForm(f, { ...formOf(f), unit: " ", data_type: "string", seed_keywords: ["k"] });
    expect(saved).toMatchObject({ unit: null, allowed_values: null, seed_keywords: ["k"], graph_keywords: [] });
    expect(applyForm(field(), { ...formOf(field()), data_type: "enum", choices: ["Yes", "No"] }).allowed_values).toEqual(["Yes", "No"]);
  });

  it("names the first input that is missing", () => {
    expect(missingLabel(EMPTY_FORM)).toBe("Field name");
    expect(missingLabel({ ...EMPTY_FORM, name: "x" })).toBe("Type");
    expect(missingLabel({ ...filled, data_type: "enum" })).toBe("Choices");
    expect(missingLabel({ ...filled, description: " " })).toBe("What it asks");
    expect(missingLabel({ ...filled, extraction_instructions: "" })).toBe("Extraction instructions");
    expect(missingLabel(filled)).toBeNull();
  });

  it("builds a new field's id from the schema and the name", () => {
    expect(withField(schema("sch_green_plan"), null, filled).at(-1)?.field_id).toBe("green_plan_plan_end_year");
    expect(withField(schema("sch_s", [field({ field_id: "s_plan_end_year" }), field({ field_id: "s_plan_end_year_2" })]), null, filled).at(-1)?.field_id).toBe("s_plan_end_year_3");
    expect(withField(schema("sch_2030_targets"), null, filled).at(-1)?.field_id).toBe("f_2030_targets_plan_end_year");
  });

  it("keeps a field that another one reads, and the last field", () => {
    const a = field();
    const reads: Partial<FieldDefinition>[] = [
      { check_config: { le_of: ["a"] } as FieldDefinition["check_config"] },
      { rules: [{ rule_id: "r", kind: "requires", field: "a", equals: true }] },
      { rules: [{ rule_id: "r", kind: "threshold", conditions: [{ field: "a", op: ">=", value: 1 }] }] },
      { computed_from: { inputs: ["a"] } as FieldDefinition["computed_from"] },
      { derived_rule: { any_of: ["a"] } as FieldDefinition["derived_rule"] },
    ];
    for (const over of reads) {
      expect(deletionBlocked(a, [a, field({ field_id: "b", name: "Green capex", ...over })])).toBe("Green capex uses this field in a rule. Change that rule first.");
    }
    expect(deletionBlocked(a, [a, field({ field_id: "b" })])).toBeNull();
    expect(deletionBlocked(a, [a])).toBe("A schema needs at least one field.");
  });

  it("names document types", () => {
    expect(docTypesText([])).toBe("All documents");
    expect(docTypesText(["annual_report", "sustainability_report"])).toBe("Annual report, Sustainability report");
  });
});

describe("tables", () => {
  it("finds a schema by its name or one of its fields", () => {
    const row = (name: string, field_names: string[]) => ({ name, field_names }) as SchemaOverviewRow;
    const rows = [row("Plan", ["Green capex"]), row("Nature", ["Water"])];
    expect(matching(rows, " green CAP ").map((r) => r.name)).toEqual(["Plan"]);
    expect(matching(rows, "natu").map((r) => r.name)).toEqual(["Nature"]);
    expect(matching(rows, "")).toBe(rows);
    expect(matching(rows, "zzqx")).toEqual([]);
  });

  it("says what a version changed", () => {
    const v = { version: 2, state: "draft" as const, current: false, field_count: 3, added: 1, removed: 0, changed: 2, released_at: null, released_by: null };
    expect(changesText(v)).toBe("1 added, 2 changed");
    expect(changesText({ ...v, added: 0, changed: 0 })).toBe("No field changes");
    expect(changesText({ ...v, version: 1, current: true })).toBe("First version · Current version");
  });
});
