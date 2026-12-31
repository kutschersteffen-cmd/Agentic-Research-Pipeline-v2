// Evidence chain, slice 2 (spec evidence-chain-pilot): a value's trail shows its model calls and what it was published as.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { api } from "../src/api/client";
import { createQueryClient } from "../src/lib/queryClient";
import { FactTrailPanel } from "../src/pages/company/FactTrailPanel";
import type { FactTrail, FactVersion } from "../src/types";

const call = (call_id: number, role: string, available = true) =>
  ({ call_id, role, model: "m1", prompt_version: "p1", called_at: "2026-12-14T10:42:00", available });
const release = (version: number, over = {}) =>
  ({ fact_id: `f${version}`, version, release_id: "r", valid_from: "2026-12-15T09:00:00", restored: false, withdrawn_at: null, ...over });

function show(over: Partial<FactVersion>) {
  const version = {
    fact_id: 1, status: "approved", value: 100, valid_from: "2026-12-14T11:00:00Z", valid_to: null, superseded_by: null, load: null,
    observation: { id: 7, source_kind: "extraction", run_id: "R", value: 100, value_state: "found", unit: null, confidence: null, route: null, created_at: "2026-12-14T11:00:00Z" },
    citations: [], calls: [], calls_state: "none", decisions: [], published: [], ...over,
  };
  const trail = { fact_id: 1, company_id: "c", field_id: "scope1", period_end: "2025-12-31", basis: "", versions: [version] } as unknown as FactTrail;
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <FactTrailPanel trail={trail} error="" onClose={() => {}} onOpenCitation={() => {}} />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.spyOn(api, "getModelCall").mockResolvedValue({ call_id: 1, model: "m1", prompt: "Read the table", answer: "100 tonnes", chunks: [] } as never);
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe("model steps", () => {
  it("one line per call, named by its role", () => {
    show({ calls_state: "linked", calls: ["gate", "extractor", "verifier", "adjudicator", "vision"].map((role, i) => call(i + 1, role)) });
    expect(screen.getAllByRole("button", { expanded: false }).map((b) => b.textContent)).toEqual(
      ["Evidence gate", "Extractor", "Verifier", "Adjudicator", "Page check"].map((role) => `${role}\u2003m1\u200314 Dec 2026, 10:42`));
  });

  it("a click opens the prompt and the answer, a second click closes them", async () => {
    show({ calls_state: "linked", calls: [call(1, "extractor")] });
    const line = screen.getByRole("button", { name: /^Extractor/ });
    fireEvent.click(line);
    expect(await screen.findByText("Read the table")).toBeTruthy();
    expect(screen.getByText("100 tonnes")).toBeTruthy();
    fireEvent.click(line);
    expect(screen.queryByText("Read the table")).toBeNull();
  });

  it("a deleted call keeps its line, but it is no button", () => {
    show({ calls_state: "linked", calls: [call(1, "extractor", false)] });
    expect(screen.queryByRole("button", { name: /Extractor/ })).toBeNull();
    expect(screen.getByText("Prompt and answer were deleted after the retention period")).toBeTruthy();
  });

  it("says when no steps were recorded, and nothing for a value no model read", () => {
    show({ calls_state: "not_recorded" });
    expect(screen.getByText("No model steps recorded for this value")).toBeTruthy();
    cleanup();
    show({});
    expect(screen.queryByRole("heading")).toBeNull();
  });
});

describe("published", () => {
  it("one line per version, with restored and withdrawn", () => {
    show({ published: [release(1), release(2, { withdrawn_at: "2026-12-16T09:00:00" }), release(3, { restored: true })] });
    expect(screen.getAllByRole("listitem").slice(1).map((li) => li.textContent)).toEqual([
      "Version 1\u200315 Dec 2026", "Version 2\u200315 Dec 2026, withdrawn 16 Dec 2026", "Version 3\u200315 Dec 2026, restored"]);
  });

  it("comes last: source, model steps, decision, release", () => {
    const { container } = show({
      citations: [{ doc_id: "d", title: "Annual report", page: 4, quote: "100", role: "primary", grounded: true }] as never,
      calls_state: "linked", calls: [call(1, "extractor")],
      decisions: [{ decision: "approve", reviewer: "Bob", decided_at: "2026-12-15T08:00:00Z", comment: null }], published: [release(1)] });
    const text = container.textContent ?? "";
    const places = ["Annual report", "Extractor", "approve by Bob", "Version 1"].map((t) => text.indexOf(t));
    expect(places).toEqual([...places].sort((a, b) => a - b));
    expect(places[0]).toBeGreaterThan(-1);
  });
});
