// The closed part of the field editor (spec schema-workbench-more-settings): what is stored, what the lines say, and the form itself.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it } from "vitest";
import { applyForm, EMPTY_FORM, formOf, type FieldForm } from "../src/features/transition/workbench/fieldForm";
import { derivableFrom, derivedBlocked, settingsEntries, settingsLine, settingsProblem, typeBlocked, type Problem } from "../src/features/transition/workbench/fieldSettings";
import { MoreSettings } from "../src/features/transition/workbench/MoreSettings";
import { schemaRows } from "../src/features/transition/workbench/tables";
import { COUNTRY_NAMES, countryCode } from "../src/lib/country";
import type { FieldDefinition, S, SchemaOverviewRow } from "../src/types";

const field = (over: Partial<FieldDefinition> = {}): FieldDefinition => ({
  field_id: "b", name: "Green capex", description: "What", data_type: "currency_amount", unit: "EUR", extraction_instructions: "How", required: false,
  source_doc_types: [], seed_keywords: [], ...over,
});
const yes = (field_id: string, name: string, over: Partial<FieldDefinition> = {}) => field({ field_id, name, data_type: "boolean", unit: null, ...over });
const checks = { prior_change_max: 0.5, cross_source_tolerance: 0.01, le_of: ["a"] } as S["CheckConfig"];
const saved = (stored: FieldDefinition, patch: Partial<FieldForm>) => applyForm(stored, { ...formOf(stored), ...patch });
const SET = field({
  xbrl_tags: ["esrs:GreenCapex"], high_risk: true, auto_accept_min: 0.95, check_config: { ...checks, prior_change_max: null },
  applicability_rules: { sector_codes: ["241"], countries: ["DE"], regimes: ["CSRD"], unknown_sector: "exclude" },
  document_routing: { doc_types: ["annual_report"], sections: [], fallback: false },
});

describe("what is stored", () => {
  it("leaves every setting that was not touched as it is", () => {
    const derived = yes("y", "Plan exists", { derived_rule: { all_of: ["y1"], any_of: ["y2"], min_true: null } });
    for (const stored of [field(), SET, derived, field({ applicability_rules: { sector_codes: [], countries: [], regimes: [], unknown_sector: "include" } })]) {
      expect(applyForm(stored, formOf(stored))).toEqual(stored);
    }
  });

  it("keeps the other checks when a limit changes, and an empty limit means never", () => {
    const stored = field({ check_config: checks });
    expect(saved(stored, { priorChange: "30" }).check_config).toEqual({ ...checks, prior_change_max: 0.3 });
    expect(saved(stored, { priorChange: " ", crossSource: "2,5" }).check_config).toEqual({ ...checks, prior_change_max: null, cross_source_tolerance: 0.025 });
    expect(saved(stored, { acceptFrom: "92.5" }).auto_accept_min).toBe(0.925);
  });

  it("stores who a field applies to, and nothing once all of it is removed", () => {
    expect(saved(field(), { sectors: ["35"], countries: ["FR"] }).applicability_rules).toEqual({ sector_codes: ["35"], countries: ["FR"], regimes: [], unknown_sector: "include" });
    expect(saved(SET, { sectors: [], countries: [], regimes: [], unknownSector: true }).applicability_rules).toBeNull();
  });

  it("stores an order in the routing, and the types in both places", () => {
    const stored = field({ source_doc_types: ["annual_report", "sustainability_report"] });
    const moved = saved(stored, { doc_types: ["sustainability_report", "annual_report"], ordered: true });
    expect(moved.source_doc_types).toEqual(["sustainability_report", "annual_report"]);
    expect(moved.document_routing).toEqual({ doc_types: ["sustainability_report", "annual_report"], sections: [], fallback: true });
    expect(saved(stored, { fallback: false, ordered: true }).document_routing).toMatchObject({ doc_types: stored.source_doc_types, fallback: false });
  });

  it("takes an order away again", () => { // AC-40
    const stored = field({ source_doc_types: ["annual_report"], document_routing: { doc_types: ["sustainability_report", "annual_report"], sections: [], fallback: false } });
    expect(saved(stored, { ordered: false, fallback: true })).toMatchObject({ source_doc_types: ["sustainability_report", "annual_report"], document_routing: null });
  });

  it("stores how a yes or no is made, and drops it with the type", () => {
    const rule = (when: "all" | "any" | "atLeast") => saved(yes("y", "Plan exists"), { derived: { when, least: "2", parts: ["y1", "y2"] } }).derived_rule;
    expect(rule("all")).toEqual({ all_of: ["y1", "y2"], any_of: [], min_true: null });
    expect(rule("any")).toEqual({ all_of: [], any_of: ["y1", "y2"], min_true: null });
    expect(rule("atLeast")).toEqual({ all_of: [], any_of: ["y1", "y2"], min_true: 2 });
    const made = yes("y", "Plan exists", { derived_rule: { all_of: ["y1"], any_of: [], min_true: null } });
    expect(saved(made, { data_type: "string" }).derived_rule).toBeNull();
    expect(saved(made, { derived: null }).derived_rule).toBeNull();
  });
});

describe("what the lines say", () => {
  it("names two settings and counts the others", () => {
    expect(settingsLine(EMPTY_FORM)).toBe("Standard");
    expect(settingsLine(formOf(SET))).toBe("High risk · 1 XBRL tag · 5 more");
    expect(settingsLine({ ...formOf(field()), countries: ["DE", "FR"] })).toBe("2 countries");
    expect(settingsLine({ ...formOf(yes("y", "Y")), priorChange: "30" })).toBe("Standard"); // a limit that does not count for this type
  });

  it("lists the settings that differ in the details", () => {
    expect(settingsEntries(formOf(field()), [])).toEqual([]);
    expect(settingsEntries(formOf(SET), [])).toEqual([
      ["XBRL tags", ["esrs:GreenCapex"]],
      ["Other documents and sections", "Not read"],
      ["Sectors", "Iron and steel"],
      ["Countries", "Germany"],
      ["Reports under", "CSRD"],
      ["Change from last year", "Never sent to review"],
      ["Review", "High risk: read twice, and a second person confirms each review\nAccepted without a person from a confidence of 95 %"],
    ]);
    const made = yes("y", "Plan exists", { derived_rule: { all_of: [], any_of: ["y1", "gone"], min_true: 2 } });
    expect(settingsEntries(formOf(made), [yes("y1", "Target is set")])).toEqual([["Made from", "Yes when at least 2 of these are yes: Target is set, gone"]]);
  });

  it("leaves out what is read for a field with a formula", () => {
    const formula = formOf(field({ xbrl_tags: ["esrs:GreenCapex"], computed_from: { inputs: ["a"] } as FieldDefinition["computed_from"] }));
    expect([settingsLine(formula), settingsEntries(formula, [])]).toEqual(["Standard", []]);
  });

  it("finds the first input that cannot be stored, only among those that show", () => {
    const form = formOf(field());
    expect(settingsProblem(form)).toBeNull();
    expect(settingsProblem({ ...form, priorChange: "" })).toBeNull();
    expect(settingsProblem({ ...form, priorChange: "-1", acceptFrom: "x" })).toEqual({ input: "priorChange", text: "Enter a number of 0 or more." });
    expect(settingsProblem({ ...form, unknownCountry: "Atlantis", acceptFrom: "x" })).toEqual({ input: "country", text: "No country named “Atlantis”." });
    expect(settingsProblem({ ...form, crossSource: "101" })?.input).toBe("crossSource");
    expect(settingsProblem({ ...form, data_type: "string", crossSource: "101" })).toBeNull();
    expect(settingsProblem({ ...form, acceptFrom: "" })?.input).toBe("acceptFrom");
    const made = (least: string, parts: string[]) => settingsProblem({ ...form, data_type: "boolean", derived: { when: "atLeast", least, parts } });
    expect(made("1", [])).toEqual({ input: "parts", text: "Tick at least one field." });
    for (const least of ["3", "0", "1.5", ""]) expect(made(least, ["y1", "y2"])).toEqual({ input: "least", text: "Enter a number from 1 to 2." });
    expect(made("2", ["y1", "y2"])).toBeNull();
  });
});

describe("made from other fields", () => {
  const [y1, y2, y3] = [yes("y1", "Target is set"), yes("y2", "Year is named"), yes("y3", "Plan exists")];
  const made = { ...y3, derived_rule: { all_of: ["y1"], any_of: [], min_true: null } };

  it("offers the other yes or no fields that are not made themselves", () => {
    expect(derivableFrom(y2, [field(), y1, y2, made])).toEqual([y1]);
    expect(derivableFrom(null, [y1, y2])).toEqual([y1, y2]);
  });

  it("says why a field cannot be made from others", () => {
    const reads = (rule: unknown) => field({ rules: [rule] as FieldDefinition["rules"] });
    expect(derivedBlocked(y1, [field(), y1])).toBe("This schema has no other yes or no field.");
    expect(derivedBlocked(y1, [y1, y2, made])).toBe("Plan exists is made from this field.");
    expect(derivedBlocked({ ...y1, rules: [{ rule_id: "r", kind: "requires", field: "b", equals: true }] }, [y1, y2])).toBe("This field has rules. Delete them first.");
    expect(derivedBlocked(y1, [y1, y2, reads({ rule_id: "r", kind: "requires", field: "y1", equals: true })])).toBe("Green capex uses this field in a rule.");
    expect(derivedBlocked(y1, [y1, y2])).toBeNull();
    expect(derivedBlocked(null, [y1])).toBeNull();
  });

  it("keeps the type of a field another one is made from", () => {
    expect(typeBlocked(y1, { ...formOf(y1), data_type: "string" }, [y1, made])).toBe("Plan exists is made from this field. Change that field first.");
    expect(typeBlocked(y1, formOf(y1), [y1, made])).toBeNull();
    expect(typeBlocked(y2, { ...formOf(y2), data_type: "string" }, [y2, made])).toBeNull();
  });
});

describe("search and countries", () => {
  it("finds a schema by its technical id and shows it only then", () => {
    const row = (schema_id: string, name: string) => ({ schema_id, name, field_names: [], workspace: "Argus", field_count: 1, state: "draft" }) as unknown as SchemaOverviewRow;
    const rows = [row("sch_capex", "Capex plan"), row("sch_nature", "Water")];
    expect(schemaRows(rows, "SCH_NAT").map((r) => [r.name, r.technicalId])).toEqual([["Water", "sch_nature"]]);
    expect(schemaRows(rows, "capex").map((r) => r.technicalId)).toEqual([undefined]);
    expect(schemaRows(rows, "")).toHaveLength(2);
  });

  it("knows a country by its name or code", () => {
    expect([countryCode(" germany "), countryCode("fr"), countryCode("Atlantis"), countryCode("DD"), countryCode("EU")]).toEqual(["DE", "FR", null, null, null]);
    expect(["Turkey", "USA", "UK"].map(countryCode)).toEqual(["TR", "US", "GB"]);
    expect(COUNTRY_NAMES).toContain("Germany");
    expect(new Set(COUNTRY_NAMES).size).toBe(COUNTRY_NAMES.length);
  });
});

describe("the form", () => {
  afterEach(cleanup);
  let form: FieldForm;
  const fields = [field(), yes("y1", "Target is set"), yes("y2", "Year is named")];
  function Host({ stored, problem }: { stored: FieldDefinition; problem: Problem | null }) {
    const [value, setValue] = useState(formOf(stored));
    form = value;
    return <MoreSettings field={stored} fields={fields} form={value} set={(patch) => setValue({ ...value, ...patch })} problem={problem} />;
  }
  const show = (stored: FieldDefinition) => {
    const view = render(<Host stored={stored} problem={null} />);
    return (problem: Problem) => view.rerender(<Host stored={stored} problem={problem} />);
  };
  const more = () => screen.getByRole("button", { name: /More settings/ });
  const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
  const enter = (label: string, value: string) => {
    fireEvent.change(screen.getByLabelText(label), { target: { value } });
    fireEvent.keyDown(screen.getByLabelText(label), { key: "Enter" });
  };

  it("is closed, and opens at the input with a problem", () => {
    const refuse = show(field());
    expect(more().getAttribute("aria-expanded")).toBe("false");
    refuse({ input: "acceptFrom", text: "Enter a number from 0 to 100." });
    expect(more().getAttribute("aria-expanded")).toBe("true");
    expect(document.activeElement).toBe(screen.getByLabelText(/Accept without a person/));
    expect(screen.getByRole("alert").textContent).toBe("Enter a number from 0 to 100.");
  });

  it("shows only the groups that count for the type", () => {
    show(field());
    fireEvent.click(more());
    expect(screen.getAllByRole("group").map((g) => g.querySelector("legend")?.textContent).filter(Boolean)).toEqual(["Reading", "Applies to", "Checks", "Review"]);
    cleanup();
    show(fields[1]);
    fireEvent.click(more());
    fireEvent.click(screen.getByRole("radio", { name: /Work it out/ }));
    expect(screen.getAllByRole("group").map((g) => g.querySelector("legend")?.textContent).filter(Boolean)).toEqual(["Where the answer comes from", "Applies to", "Review"]);
    fireEvent.click(screen.getByRole("checkbox", { name: "Year is named" }));
    expect(form.derived).toEqual({ when: "all", least: "2", parts: ["y2"] });
    fireEvent.click(screen.getByRole("radio", { name: "Read it in the documents" }));
    expect(form.derived).toBeNull();
    fireEvent.click(screen.getByRole("radio", { name: /Work it out/ }));
    expect(form.derived?.parts).toEqual(["y2"]); // a change of mind loses nothing
  });

  it("moves a document type and keeps the button focusable at the end", () => {
    show(field({ source_doc_types: ["annual_report", "sustainability_report"] }));
    fireEvent.click(more());
    expect(screen.getByRole("status").textContent).toBe("All of these are read. Move one to set an order.");
    press("Move Sustainability report up");
    expect(form.doc_types).toEqual(["sustainability_report", "annual_report"]);
    expect(screen.getByRole("status").textContent).toBe("Only the first of these that a company has is read.");
    press("Move Sustainability report up");
    expect(form.doc_types).toEqual(["sustainability_report", "annual_report"]);
    press("Read all of these");
    expect([form.ordered, screen.getByRole("status").textContent]).toEqual([false, "All of these are read. Move one to set an order."]);
    expect(screen.queryByRole("button", { name: "Read all of these" })).toBeNull();
    expect(document.activeElement).toBe(screen.getByRole("group", { name: "Read the documents in this order" }));
  });

  it("adds and removes tags, countries and sectors", () => {
    show(field());
    fireEvent.click(more());
    enter("Add a tag", " ifrs-full:Capex ");
    fireEvent.change(screen.getByLabelText("Add a country"), { target: { value: "Atlantis" } });
    fireEvent.blur(screen.getByLabelText("Add a country"));
    expect([screen.queryByRole("alert"), screen.getByLabelText("Add a country").getAttribute("aria-invalid")]).toEqual([null, "true"]); // nothing moves under the pointer
    enter("Add a country", "Atlantis");
    expect(screen.getByRole("alert").textContent).toBe("No country named “Atlantis”.");
    fireEvent.blur(screen.getByLabelText("Add a country"));
    expect(screen.getByRole("alert").textContent).toBe("No country named “Atlantis”."); // it stays for the same reason
    fireEvent.change(screen.getByLabelText("Add a country"), { target: { value: "" } });
    fireEvent.blur(screen.getByLabelText("Add a country"));
    expect(screen.queryByRole("alert")).toBeNull();
    enter("Add a country", "Germany");
    expect(screen.queryByRole("alert")).toBeNull();
    press("+ Choose");
    fireEvent.change(screen.getByLabelText("Find a sector"), { target: { value: "iron" } });
    const list = within(screen.getByRole("group", { name: "All sectors" }));
    fireEvent.click(list.getByRole("checkbox", { name: "Iron and steel" }));
    expect([form.xbrl_tags, form.countries, form.sectors]).toEqual([["ifrs-full:Capex"], ["DE"], ["241"]]);
    fireEvent.click(screen.getByRole("checkbox", { name: "Also companies whose sector is not known" }));
    press("Remove Iron and steel");
    expect([form.sectors, form.unknownSector]).toEqual([[], true]);
  });
});
