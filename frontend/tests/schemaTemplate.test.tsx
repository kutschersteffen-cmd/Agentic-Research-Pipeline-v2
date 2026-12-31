// The one schema template in the browser (spec schema-template): its gaps, levels and lines, and the screens that show them.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { useState } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import gapCases from "../../backend/tests/fixtures/schema_template_gaps.json";
import { CheckRules } from "../src/features/transition/workbench/CheckRules";
import { formOf, type FieldForm } from "../src/features/transition/workbench/fieldForm";
import type { Problem } from "../src/features/transition/workbench/fieldSettings";
import { ReadyMade } from "../src/features/transition/workbench/ReadyMade";
import { NO_ACTIVITY, type Activity } from "../src/features/transition/workbench/schemaStart";
import { TemplateScreen } from "../src/features/transition/workbench/TemplateScreen";
import { schemaRules } from "../src/lib/fieldRules";
import { incompleteFields, openEntries, plausibilityOf } from "../src/lib/schemaTemplate";
import type { FieldDefinition } from "../src/types";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const BASE = gapCases.field as FieldDefinition;
const field = (over: Partial<FieldDefinition> = {}) => ({ ...BASE, ...over }) as FieldDefinition;
const serve = (body: unknown) => vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } })));
const show = (what: React.ReactNode) => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter>{what}</MemoryRouter></QueryClientProvider>);

describe("what the template still misses", () => {
  it.each(gapCases.cases)("$missing for $change", ({ change, missing }) => { // the server is tested on the same cases
    expect(openEntries({ ...BASE, ...change } as unknown as FieldDefinition)).toEqual(missing);
  });

  it("lists only the fields with gaps", () => {
    const gap = field({ field_id: "g", whose: null });
    expect(incompleteFields([field(), gap])).toEqual([{ field: gap, gaps: ["Whose value"] }]);
  });
});

describe("check rules", () => {
  it("have the level of the template", () => {
    const rules = [{ rule_id: "n", kind: "formula", test: { left: { field: "a" }, op: "<=", right: { field: "b" } }, if_broken: "note" }] as FieldDefinition["rules"];
    const fields = [field({ field_id: "a", rules, check_config: { min_value: 0, non_negative: true, le_of: ["b"] } as FieldDefinition["check_config"] }), field({ field_id: "b", check_config: null })];
    expect(schemaRules(fields).map((r) => [r.key, r.level])).toEqual([["le_of:b", 2], ["range", 1], ["non_negative", 1], ["rule:n", 3]]);
  });

  it("name the plausibility limits that are not the standard", () => {
    const own = (prior_change_max: number | null, cross_source_tolerance = 0.01) => [field({ check_config: { prior_change_max, cross_source_tolerance } as FieldDefinition["check_config"] })];
    expect(plausibilityOf(own(0.5))).toEqual([]);
    expect(plausibilityOf(own(0.2, 0.05))[0].sentences).toEqual(["Low-carbon capex share moves by at most 20 % from the year before", "Low-carbon capex share differs by at most 5 % from another source"]);
    expect(plausibilityOf(own(null))[0].sentences).toEqual(["Low-carbon capex share may move by any amount from the year before"]);
  });

  it("stand in the field form in three levels, the first with its inputs", () => { // AC-15
    let form = formOf(field());
    let noted: FieldDefinition[] | undefined;
    const other = field({ field_id: "t", name: "Total capex", check_config: { le_of: [BASE.field_id] } as FieldDefinition["check_config"] });
    function Host({ of, problem }: { of: FieldDefinition; problem: Problem | null }) {
      const [value, setValue] = useState(formOf(of));
      form = value;
      return <CheckRules field={of} fields={noted ?? [field(), other]} form={value} set={(patch: Partial<FieldForm>) => setValue({ ...value, ...patch })} problem={problem} entry={(_, input) => input} />;
    }
    render(<Host of={other} problem={{ input: "max", text: "Enter a number, or leave it empty." }} />);
    const group = screen.getByRole("group", { name: "Check rules" });
    for (const text of ["Each value", "Values against each other", "Plausibility"]) expect(within(group).getByText(text)).toBeTruthy();
    expect(within(group).getAllByRole("listitem").map((li) => li.textContent)).toEqual(["Total capex is not larger than Low-carbon capex share"]);
    expect(document.activeElement).toBe(screen.getByLabelText("Highest value"));
    expect(screen.getByRole("alert").textContent).toBe("Enter a number, or leave it empty.");
    fireEvent.change(screen.getByLabelText("Lowest value"), { target: { value: "0" } });
    fireEvent.click(screen.getByLabelText("Never negative"));
    expect([form.min, form.nonNegative]).toEqual(["0", true]);
    cleanup();
    const note = { rule_id: "n", kind: "formula", test: { left: { field: BASE.field_id }, op: "<=", right: { field: "t" } }, if_broken: "note" };
    noted = [field({ rules: [note] as FieldDefinition["rules"] }), other];
    render(<Host of={noted[0]} problem={null} />); // a rule that only leaves a note stands under Plausibility
    const sentence = schemaRules(noted).find((r) => r.level === 3)!.sentence;
    expect(screen.getByText(sentence).closest(".swb-level")!.textContent).toMatch(/^Plausibility/);
    cleanup();
    noted = undefined;
    render(<Host of={field({ data_type: "string" })} problem={null} />); // nothing to check on a text
    expect(screen.queryByRole("group")).toBeNull();
  });
});

describe("the screens", () => {
  it("show the template as the server has it", async () => {
    serve([{ name: "Unit", keys: ["unit"], needed: "Plain numbers", how: "The unit the report prints.", example: "MW", level: null },
      { name: "Limits of the value", keys: ["check_config"], needed: "Numbers", how: "The lowest or highest value.", example: "0 to 100", level: 1 }]);
    show(<TemplateScreen />);
    const rows = within(await screen.findByRole("table", { name: "Template" })).getAllByRole("row").slice(1).map((r) => [...r.children].map((c) => c.textContent));
    expect(rows).toEqual([["Unit", "Plain numbers", "The unit the report prints.", "MW"], ["Limits of the valueCheck rules 1: Each value", "Numbers", "The lowest or highest value.", "0 to 100"]]);
  });

  it("offer the ready-made values of an activity", async () => { // AC-20
    serve([{ key: "business", name: "Business", values: [
      { key: "share", name: "Revenue share", meaning: "Share of revenue", recommended: true }, { key: "capacity", name: "Installed capacity", meaning: "In MW", recommended: false }] }]);
    let activity: Activity = NO_ACTIVITY;
    function Host() {
      const [value, setValue] = useState(NO_ACTIVITY);
      activity = value;
      return <ReadyMade activity={value} onActivity={setValue} />;
    }
    show(<Host />);
    const share = await screen.findByLabelText<HTMLInputElement>("Revenue share");
    expect([share.checked, screen.getByRole("status").textContent]).toEqual([true, "1 of 2 values"]);
    fireEvent.click(screen.getByLabelText("Installed capacity"));
    expect(activity.keys).toEqual(["share", "capacity"]);
    fireEvent.click(screen.getByRole("button", { name: "None" }));
    expect(screen.getByRole("status").textContent).toBe("0 of 2 values");
    fireEvent.click(screen.getByRole("button", { name: "Recommended" }));
    fireEvent.change(screen.getByLabelText("Activity"), { target: { value: "Heat pumps" } });
    await waitFor(() => expect(activity).toEqual({ ...NO_ACTIVITY, name: "Heat pumps" }));
  });
});
