// Schema Workbench, step Verify (spec schema-workbench, slice 4): the trial sample, Run trial, the check report, Run again.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render as plainRender, screen, waitFor, within } from "@testing-library/react";
import type { ReactElement } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../src/api/client";
import { SchemaVerifyStep } from "../src/features/data_hub/definitions/SchemaVerifyStep";
import type { CheckReport, DataPointSchema, TrialCompany } from "../src/types";

const render = (ui: ReactElement) => plainRender(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

const schema = { schema_id: "sch_a", name: "Alpha", description: "", created_at: "2026-12-01", version: 2, release_flag: false, fields: [] } as DataPointSchema;
const co = (name: string, sector = "Energy"): TrialCompany => ({ company_id: `id-${name}`, name, sector, doc_types: ["10-K"] });
const counts = { sample: 2, found: 2, cited: 1, rule_broken: 0, uncertain: 1 };
const done: CheckReport = {
  trial_id: "t1", state: "done", run_id: "r1", baseline_version: 1, companies: ["id-e1", "id-u1"],
  totals: { found: 3, cited: 2, rule_broken: 0, uncertain: 1 },
  fields: [
    { field_id: "f1", name: "Scope 1", ...counts, warnings: ["Found in 2 of 2 companies (fewer than 5)."], baseline: { ...counts, found: 1 } },
    { field_id: "f2", name: "Scope 2", ...counts, found: 1, warnings: [], baseline: null },
  ],
};
const noTrial = () => Promise.reject(new Error("404: No trial run for this version yet."));

describe("Verify step", () => {
  it("proposes companies, drops one and runs the trial on the rest (AC-88)", async () => {
    vi.spyOn(api, "trialSample").mockResolvedValue({ companies: [co("e1"), co("u1", "Utilities")] });
    vi.spyOn(api, "checkReport").mockImplementation(noTrial);
    const start = vi.spyOn(api, "startTrial").mockResolvedValue({ trial_id: "t1" });
    render(<SchemaVerifyStep schema={schema} canRun />);
    fireEvent.click(await screen.findByRole("button", { name: "Remove u1" }));
    fireEvent.click(screen.getByRole("button", { name: "Run trial" }));
    await waitFor(() => expect(start).toHaveBeenCalledWith("sch_a", 2, ["id-e1"]));
  });

  it("adds a company found by name", async () => {
    const sample = vi.spyOn(api, "trialSample").mockImplementation(async (_id, _v, q) => ({ companies: q ? [co("Utilis", "Utilities")] : [co("e1")] }));
    vi.spyOn(api, "checkReport").mockImplementation(noTrial);
    const start = vi.spyOn(api, "startTrial").mockResolvedValue({ trial_id: "t1" });
    render(<SchemaVerifyStep schema={schema} canRun />);
    fireEvent.change(await screen.findByLabelText("Add a company"), { target: { value: "uti" } });
    fireEvent.click(await screen.findByRole("button", { name: "Add Utilis" }));
    expect(sample).toHaveBeenCalledWith("sch_a", 2, "uti");
    fireEvent.click(screen.getByRole("button", { name: "Run trial" }));
    await waitFor(() => expect(start).toHaveBeenCalledWith("sch_a", 2, ["id-e1", "id-Utilis"]));
  });

  it("shows the totals, one row per field with the baseline and the warnings, and runs again on the same companies (AC-88, AC-114)", async () => {
    vi.spyOn(api, "trialSample").mockResolvedValue({ companies: [co("e1")] });
    vi.spyOn(api, "checkReport").mockResolvedValue(done);
    const start = vi.spyOn(api, "startTrial").mockResolvedValue({ trial_id: "t2" });
    render(<SchemaVerifyStep schema={schema} canRun />);
    const totals = within(await screen.findByText("Found", { selector: "dt" }).then((dt) => dt.closest("dl") as HTMLElement));
    expect(["Found", "Cited", "Rule broken", "Uncertain"].map((l) => totals.getByText(l).nextElementSibling?.textContent)).toEqual(["3", "2", "0", "1"]);
    const rows = within(screen.getByRole("list", { name: "Check report per field" })).getAllByRole("listitem");
    expect(rows).toHaveLength(2);
    expect(rows[0].textContent).toContain("2/2");
    expect(rows[0].textContent).toContain("v1 1/2");
    expect(rows[0].textContent).toContain("baseline v1 1/2");
    expect(rows[0].textContent).toContain("Found in 2 of 2 companies (fewer than 5).");
    expect(rows[1].textContent).not.toContain("v1 ");
    fireEvent.click(screen.getByRole("button", { name: "Run again" }));
    await waitFor(() => expect(start).toHaveBeenCalledWith("sch_a", 2, ["id-e1", "id-u1"]));
  });

  it("says a trial is running, and that it failed", async () => {
    vi.spyOn(api, "trialSample").mockResolvedValue({ companies: [co("e1")] });
    const report = vi.spyOn(api, "checkReport").mockResolvedValue({ ...done, state: "running", totals: undefined, fields: undefined });
    render(<SchemaVerifyStep schema={schema} canRun />);
    expect(await screen.findByText("Trial running on 2 companies.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Run again" })).toBeNull();
    expect((screen.getByRole("button", { name: "Run trial" }) as HTMLButtonElement).disabled).toBe(true);
    cleanup();
    report.mockResolvedValue({ ...done, state: "failed", totals: undefined, fields: undefined });
    render(<SchemaVerifyStep schema={schema} canRun />);
    expect(await screen.findByText("The trial failed. You can start another one.")).toBeTruthy();
  });

  it("gives a viewer the report but no way to start a trial (AC-125)", async () => {
    vi.spyOn(api, "trialSample").mockResolvedValue({ companies: [co("e1")] });
    vi.spyOn(api, "checkReport").mockResolvedValue(done);
    render(<SchemaVerifyStep schema={schema} canRun={false} />);
    expect(await screen.findByText("Scope 1")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Run trial" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Run again" })).toBeNull();
  });

  it("says so when no company is indexed", async () => {
    vi.spyOn(api, "trialSample").mockResolvedValue({ companies: [] });
    vi.spyOn(api, "checkReport").mockImplementation(noTrial);
    render(<SchemaVerifyStep schema={schema} canRun />);
    expect(await screen.findByText("No indexed companies to try this version on.")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Run trial" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("reads out how the reference cases fared and which ones differ (AC-115, AC-115b)", async () => {
    vi.spyOn(api, "trialSample").mockResolvedValue({ companies: [co("e1")] });
    const reference = { cases: 2, matched_version: 1, matched_baseline: 0, differences: [
      { company_id: "id-e1", field_id: "f1", expected: 41, version_value: 38, baseline_value: null },
      { company_id: "gone", field_id: "f2", expected: "yes", version_value: null, baseline_value: "no" },
      { company_id: "id-e1", field_id: "f1", expected: 40, version_value: 38, baseline_value: null }] };
    const report = vi.spyOn(api, "checkReport").mockResolvedValue({ ...done, reference });
    render(<SchemaVerifyStep schema={schema} canRun />);
    expect(await screen.findByText("Reference cases: 2. v2 matches 1, v1 matches 0.")).toBeTruthy();
    const rows = within(screen.getByRole("list", { name: "Reference cases that differ" })).getAllByRole("listitem");
    expect(rows[0].textContent).toBe("e1 · f1: expected 41, v2 38, v1 missing");
    expect(rows[1].textContent).toBe("gone · f2: expected yes, v2 missing, v1 no");
    expect(rows).toHaveLength(3); // the same company and field twice is two lines
    cleanup();
    report.mockResolvedValue({ ...done, baseline_version: null, reference: { cases: 1, matched_version: 0, matched_baseline: null, differences: [] } });
    render(<SchemaVerifyStep schema={schema} canRun />);
    expect(await screen.findByText("Reference cases: 1. v2 matches 0.")).toBeTruthy();
  });
});
