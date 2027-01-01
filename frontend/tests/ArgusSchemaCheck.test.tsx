// The schema check on a project's Calibration page: started without a run, grouped findings, a new text to the workbench.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { SchemaCheck } from "../src/features/argus/projects/SchemaCheck";
import { createQueryClient } from "../src/lib/queryClient";
import type { Calibration, Project } from "../src/types";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const project = { project_id: "esg", schema_ref: { schema_id: "esg__s", version: 2 } } as Project;
const DONE = {
  calibration_id: "cal_2", status: "done", proposals: [], runs_read: 0, cost_usd: 0.07,
  schema_check: {
    schema_version: 1, checked: 3, unchecked: ["Scope 3"],
    findings: [
      { kind: "calculates", field_id: "f1", name: "Scope 1 and 2", words: "add up", sentence: "Ask for the printed total.", proposal_id: null },
      { kind: "unclear", field_id: "f2", name: "Distance", words: null, sentence: "Several distances are common.", proposal_id: "cal_2.p1" },
    ],
  },
} as unknown as Calibration;

function show(latest: Calibration | null, { canEdit = true, job = DONE as unknown } = {}) {
  const posted: unknown[] = [];
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const req = new Request(input instanceof Request ? input : new URL(String(input), "http://x"), init);
    const path = new URL(req.url).pathname;
    if (req.method === "POST") {
      posted.push(await req.json());
      return json({ calibration_id: "cal_2", status: "running" }, 202);
    }
    if (path.endsWith("/schema-check")) return latest ? json(latest) : json({ detail: "The schema is not checked yet." }, 404);
    return json(job);
  }));
  render(<QueryClientProvider client={createQueryClient()}><SchemaCheck project={project} canEdit={canEdit} /></QueryClientProvider>);
  return posted;
}

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("schema check", () => {
  it("starts on a press and shows what it found, by kind", async () => {
    const posted = show(null);
    expect(await screen.findByText("Not checked yet.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Check schema" }));
    const calculation = await screen.findByRole("region", { name: "Calculation: fields" });
    expect(posted).toEqual([{ wording: false, schema_check: true }]);
    expect(within(calculation).getByText("“add up”")).toBeTruthy();
    expect(within(calculation).getByRole("button", { name: "Open schema" })).toBeTruthy();
    expect(within(screen.getByRole("region", { name: "Unclear: fields" })).getByRole("link", { name: "Try in workbench" }).getAttribute("href"))
      .toBe("#/argus/projects/esg/workbench?proposal=cal_2.p1");
    expect(screen.queryByRole("region", { name: "Assessment: fields" })).toBeNull();
  });

  it("names the fields the model left out and an older version", async () => {
    show(DONE);
    expect(await screen.findByText(/model left them out: Scope 3\./)).toBeTruthy();
    expect(screen.getByText(/so check it again/)).toBeTruthy();
  });

  it("a viewer sees the last result and no way to start or try", async () => {
    show(DONE, { canEdit: false });
    await screen.findByRole("region", { name: "Unclear: fields" });
    expect(screen.queryByRole("button", { name: "Check schema" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Try in workbench" })).toBeNull();
  });

  it("says when the check failed", async () => {
    show(null, { job: { calibration_id: "cal_2", status: "failed", proposals: [], runs_read: 0 } });
    fireEvent.click(await screen.findByRole("button", { name: "Check schema" }));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("The check failed."));
  });
});
