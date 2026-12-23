// Excluded keywords of a schema field: typed in the editor, shown on the field, sent with the search-term preview.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../src/api/client";
import { ExcludedNote } from "../src/components/ExcludedNote";
import { SchemaFieldsEditor } from "../src/components/SchemaFieldsEditor";
import { valueLabel } from "../src/lib/fieldValue";
import { PreviewHitsButton } from "../src/features/data_hub/definitions/PreviewHitsButton";
import { FieldEditor } from "../src/features/transition/workbench/FieldEditor";
import { applyForm, formOf } from "../src/features/transition/workbench/fieldForm";
import type { FieldDefinition } from "../src/types";

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

const field: FieldDefinition = {
  field_id: "fld_1", name: "Transition CapEx", description: "", data_type: "number", extraction_instructions: "", required: true,
  source_doc_types: [], seed_keywords: ["Capex", "investment"],
};

function Editor({ onSaved }: { onSaved: (f: FieldDefinition) => void }) {
  const [fields, setFields] = useState([field]);
  return <SchemaFieldsEditor fields={fields} onChange={(next) => { setFields(next); onSaved(next[0]); }} />;
}

describe("Excluded keywords", () => {
  it("are kept on the field while typing and gone again when the box is emptied", () => {
    const saved = vi.fn();
    render(<Editor onSaved={saved} />);
    const box = screen.getByLabelText(/Excluded keywords/);
    fireEvent.change(box, { target: { value: "target, forecast" } });
    expect(saved.mock.lastCall?.[0].exclusion_keywords).toEqual(["target", "forecast"]);
    expect(screen.queryByRole("alert")).toBeNull();
    fireEvent.change(box, { target: { value: "" } });
    expect(saved.mock.lastCall?.[0].exclusion_keywords).toBeUndefined();
  });

  it("warn when a word is also a seed keyword", () => {
    render(<Editor onSaved={() => undefined} />);
    fireEvent.change(screen.getByLabelText(/Excluded keywords/), { target: { value: "capex, target" } });
    expect(screen.getByRole("alert").textContent).toContain("capex is also a seed keyword");
    cleanup();
    render(<ExcludedNote seeds={["Capital expenditure"]} excluded={["target", "expenditure"]} />);
    expect(screen.getByRole("alert").textContent).toContain("expenditure is part of the seed keyword Capital expenditure");
    cleanup();
    render(<ExcludedNote seeds={["Capital expenditure"]} excluded={["expend", "%"]} />);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("go with the preview, which says how many passages they left out", async () => {
    vi.spyOn(api, "trialSample").mockResolvedValue({ companies: [{ company_id: "c1", name: "RWE", sector: "Energy", doc_types: [] }] });
    const preview = vi.spyOn(api, "previewHits").mockResolvedValue({ chunks: 4, excluded: 3, companies_with_hits: 1, companies_without_hits: [], samples: [] });
    render(<QueryClientProvider client={new QueryClient()}><PreviewHitsButton schemaId="s" version={1} keywords={["capex"]} docTypes={[]} exclude={["target"]} /></QueryClientProvider>);
    await waitFor(() => expect((screen.getByRole("button", { name: "Preview hits" }) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(screen.getByRole("button", { name: "Preview hits" }));
    expect(await screen.findByText("3 more left out by the excluded keywords")).toBeTruthy();
    expect(preview).toHaveBeenCalledWith(["capex"], ["c1"], [], ["target"]);
  });

  it("are named on a value when they left every passage out", () => {
    const missing = { value: null, value_state: "not_found", unit: null } as const;
    expect(valueLabel({ ...missing, not_found_reason: "all_excluded" })).toBe("not read: excluded keywords");
    expect(valueLabel({ ...missing, not_found_reason: "some_excluded" })).toBe("not found: some passages excluded");
    expect(valueLabel({ ...missing, not_found_reason: "no_passage" })).toBe("not disclosed");
  });

  it("can be typed in the Schema Workbench, and leave an untouched field as it is", () => {
    const changed = vi.fn();
    render(<FieldEditor form={formOf({ ...field, exclusion_keywords: ["Capex"] })} onForm={changed} missing={null} busy={false} onSubmit={() => undefined} preview={null}>{null}</FieldEditor>);
    expect(screen.getByRole("alert").textContent).toContain("Capex is also a seed keyword");
    fireEvent.click(screen.getByRole("button", { name: "Add to Excluded keywords" }));
    const input = screen.getByLabelText("New entry in Excluded keywords");
    fireEvent.change(input, { target: { value: "target" } });
    fireEvent.keyDown(input, { key: "Enter" });
    const form = changed.mock.lastCall?.[0];
    expect(applyForm(field, form).exclusion_keywords).toEqual(["Capex", "target"]);
    expect(applyForm(field, formOf(field))).toEqual(field);
  });
});
