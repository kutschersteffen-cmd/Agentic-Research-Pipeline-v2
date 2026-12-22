// One verdict engine, slice 1 (spec one-verdict-engine, AC-10): `Edit metrics` on a draft's Scoring step adds and removes
// the metrics of a component; a locked step lists them as text with no edit control.
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { ScoringStep } from "../src/pages/transition/frameworks/ScoringStep";
import { BLANK_FIELDS, type Fields, type Scoring } from "../src/lib/frameworks";
import { renderWithQuery } from "./withQuery";

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
const FIELD = { field_id: "f_bool", name: "Has a plan", data_type: "boolean", unit: null, allowed_values: null, companies_with_value: 3, suggested_rule: { type: "yes_no" } };
const INDICATOR = { id: "i1", field_id: "i1", question: "Is i1?", data_type: "boolean", status: "ratified", rules: [] };
const SCORING = {
  components: [{ id: "ambition", name: "Ambition", weight: 50, metrics: [] }, { id: "levers", name: "Levers", weight: 50, metrics: [] }],
  rules: [], grades: [{ grade: "A", min: 75 }, { grade: "C", min: 0 }],
} as unknown as Scoring;

let saved: Scoring | null = null;
let moreIndicators: unknown[] = [];

function Harness({ locked, initial = SCORING }: { locked: boolean; initial?: Scoring }) {
  const [fields, setFields] = useState<Fields>({ ...BLANK_FIELDS, scoring: initial });
  saved = fields.scoring;
  return <ScoringStep fields={fields} set={(p) => setFields((f) => ({ ...f, ...p }))} locked={locked} projectId="prj_x" architecture={false} />;
}

beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL) => {
    const u = (typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url).replace(/^https?:\/\/[^/]+/, "");
    if (u.endsWith("/api/ratings/fields")) return json([FIELD]);
    if (u.endsWith("/api/transition-projects/prj_x/indicators")) return json([INDICATOR, ...moreIndicators]);
    if (u.endsWith("/api/semantic/metrics")) return json([]);
    return json({});
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); moreIndicators = []; });

describe("Component metrics on the Scoring step", () => {
  it("adds an Argus field and a project indicator to a component and removes one", async () => {
    renderWithQuery(<Harness locked={false} />);
    fireEvent.click(await within(await screen.findByRole("row", { name: /Ambition/ })).findByRole("button", { name: "Edit metrics" }));
    const picker = (await screen.findByLabelText("Add a field to Ambition")) as HTMLSelectElement;
    await waitFor(() => expect(picker.options.length).toBe(3));
    fireEvent.change(picker, { target: { value: "i1" } });
    fireEvent.click(screen.getByRole("button", { name: "Add metric" }));
    fireEvent.change(screen.getByLabelText("Add a field to Ambition"), { target: { value: "f_bool" } });
    fireEvent.click(screen.getByRole("button", { name: "Add metric" }));
    expect(saved!.components[0].metrics).toEqual([
      { field_id: "i1", weight: 1, missing_policy: "reweight", rule: { type: "yes_no" } },
      { field_id: "f_bool", weight: 1, missing_policy: "reweight", rule: { type: "yes_no" } },
    ]);
    fireEvent.change(screen.getByLabelText("i1 weight"), { target: { value: "2" } });
    expect(saved!.components[0].metrics![0].weight).toBe(2);
    fireEvent.click(screen.getByRole("button", { name: "Remove f_bool" }));
    expect(saved!.components[0].metrics!.map((m) => m.field_id)).toEqual(["i1"]);
  });

  it("offers a number indicator as a rank, leaves out an indicator with listed values, and edits a metric's policy and rule", async () => {
    moreIndicators = [
      { id: "n1", field_id: "n1", question: "How many?", data_type: "number", status: "ratified", rules: [] },
      { id: "e1", field_id: "e1", question: "Which?", data_type: "enum", status: "ratified", rules: [] },
      { id: "d1", field_id: "d1", question: "Draft?", data_type: "boolean", status: "draft", rules: [] },
    ];
    renderWithQuery(<Harness locked={false} />);
    fireEvent.click(await within(await screen.findByRole("row", { name: /Ambition/ })).findByRole("button", { name: "Edit metrics" }));
    const picker = (await screen.findByLabelText("Add a field to Ambition")) as HTMLSelectElement;
    await waitFor(() => expect([...picker.options].map((o) => o.value)).toEqual(["", "f_bool", "n1", "i1"]));
    fireEvent.change(picker, { target: { value: "n1" } });
    fireEvent.click(screen.getByRole("button", { name: "Add metric" }));
    expect(saved!.components[0].metrics).toEqual([{ field_id: "n1", weight: 1, missing_policy: "reweight", rule: { type: "rank", better: "higher" } }]);
    fireEvent.change(screen.getByLabelText("n1 when missing"), { target: { value: "score_0" } });
    expect(saved!.components[0].metrics![0].missing_policy).toBe("score_0");
    fireEvent.click(screen.getByRole("button", { name: "Rule" }));
    const rule = await screen.findByRole("region", { name: "Metric How many?" });
    expect(within(rule).queryByLabelText("Missing value")).toBeNull();
    fireEvent.click(within(rule).getByRole("button", { name: "Thresholds" }));
    expect(saved!.components[0].metrics![0].rule.type).toBe("scale");
  });

  it("renames, adds and removes a component", async () => {
    renderWithQuery(<Harness locked={false} />);
    fireEvent.change(await screen.findByLabelText("Name of Ambition"), { target: { value: "Plan" } });
    expect(saved!.components[0].name).toBe("Plan");
    fireEvent.click(screen.getByRole("button", { name: "Remove Levers" }));
    expect(saved!.components.map((c) => c.id)).toEqual(["ambition"]);
    fireEvent.click(screen.getByRole("button", { name: "Add component" }));
    expect(saved!.components.map((c) => c.name)).toEqual(["Plan", "New component"]);
  });

  it("offers a field once in the whole framework", async () => {
    const used = { ...SCORING, components: [{ ...SCORING.components[0], metrics: [{ field_id: "i1", weight: 1, missing_policy: "reweight", rule: { type: "yes_no" } }] }, SCORING.components[1]] } as unknown as Scoring;
    renderWithQuery(<Harness locked={false} initial={used} />);
    fireEvent.click(await within(await screen.findByRole("row", { name: /Levers/ })).findByRole("button", { name: "Edit metrics" }));
    const picker = (await screen.findByLabelText("Add a field to Levers")) as HTMLSelectElement;
    await waitFor(() => expect([...picker.options].map((o) => o.value)).toEqual(["", "f_bool"]));
  });

  it("lists the metrics of a locked step as text with no edit control", async () => {
    const live = { ...SCORING, components: [{ ...SCORING.components[0], metrics: [{ field_id: "i1", weight: 1, missing_policy: "reweight", rule: { type: "yes_no" } }, { field_id: "i2", weight: 1, missing_policy: "reweight", rule: { type: "yes_no" } }] }, SCORING.components[1]] } as unknown as Scoring;
    renderWithQuery(<Harness locked initial={live} />);
    expect(await screen.findByText("i1, i2")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Edit metrics/ })).toBeNull();
  });
});
