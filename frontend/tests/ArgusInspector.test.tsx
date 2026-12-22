// The Inspector with its walkthrough (spec research-workbench, slice 5: AC-45; before it spec app-layout-linear, slice 7).
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { PanelHost } from "./PanelHost";
import { ArgusInspector } from "../src/pages/ArgusInspector";
import { createQueryClient } from "../src/lib/queryClient";
import { actionEntry, firstStageWithCalls, inspectorEvents, type CallSummary } from "../src/lib/runTrace";

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
const run = { run_id: "R", run_type: "extraction", status: "completed", created_at: "2026-12-06T10:00:00Z", updated_at: "2026-12-06T10:05:00Z", params: { schema_name: "S" },
  company_count: 1, completed_count: 1, failed_count: 0, review_count: 0, input_tokens: 0, output_tokens: 0, estimated_cost_usd: 0 };
const call = (id: number, stage: string, extra: Partial<CallSummary> = {}): CallSummary => ({ call_id: id, attempt_no: 1, company_id: "C", field_id: "F", field_ids: ["F"], stage: stage as CallSummary["stage"], role: "extractor",
  provider: "p", model: "gemini-x", prompt_version: "v1", input_tokens: 100, output_tokens: 10, cache_read_tokens: 38, cache_creation_tokens: 0, cost_usd: 0.11, seconds: 30, error: null, fallback_from: null, retry_no: 0,
  created_at: `2026-12-06T10:0${id}:00Z`, chunks: [], ...extra });
const calls = [call(1, "read"), call(2, "extract", { error: "timed out" }), call(3, "check")];

function stub(viewer = false, named = false) {
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url, "http://x");
    if (url.pathname === "/api/runs") return json({ runs: [run] });
    if (url.pathname === "/api/runs/R/calls") return json(calls);
    if (named && url.pathname === "/api/extraction/runs/R/results/summary") return json({ companies: 0, fields: [], field_names: { F: "Scope 1 emissions" } }); // before the first row is stored
    if (url.pathname === "/api/runs/R/progress") return json({ companies: [{ company_id: "C", name: "Acme", percent: 100, stages: {} }] });
    const m = /^\/api\/model-calls\/(\d+)$/.exec(url.pathname);
    if (m) return json({ ...calls[Number(m[1]) - 1], system: null, prompt: viewer ? null : `PROMPT-${m[1]}`, answer: viewer ? null : { v: Number(m[1]) }, redacted: viewer });
    return json({});
  }));
}
function mount(ids: [string | null, string | null, string | null]) {
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter>
        <PanelHost><ArgusInspector runId={ids[0]} companyId={ids[1]} fieldId={ids[2]} /></PanelHost>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("Inspector page (research-workbench AC-45)", () => {
  it("without a run lists the extraction runs with their schema, each linking to its inspector", async () => {
    stub();
    mount([null, null, null]);
    const table = within(await screen.findByRole("region", { name: "Runs" })).getByRole("table");
    expect(within(table).getByRole("link", { name: "S" }).getAttribute("href")).toBe("#/argus/inspector/R");
    expect(table.textContent).toContain("completed");
  });

  it("the whole row of a run opens its inspector", async () => {
    stub();
    mount([null, null, null]);
    window.location.hash = "";
    fireEvent.click(await screen.findByText("completed"));
    expect(window.location.hash).toBe("#/argus/inspector/R");
  });

  it("names the page Inspector, then has the h2 Walkthrough, a stage row per company and one row per call in time order", async () => {
    stub();
    mount(["R", null, null]);
    const callsRegion = await screen.findByRole("region", { name: "Model calls" });
    await waitFor(() => expect(within(callsRegion).getAllByRole("button")).toHaveLength(3));
    expect(screen.getByRole("heading", { level: 1 }).textContent).toContain("Inspector");
    expect([...document.querySelectorAll("h2")].map((h) => h.textContent)).toEqual(["Walkthrough"]);
    expect(screen.getByRole("link", { name: "Acme" })).toBeTruthy();
    expect(within(callsRegion).getAllByRole("button").map((b) => b.textContent)).toEqual(["Read · Acme · F", "Extract · Acme · F", "Check · Acme · F"]);
  });

  it("a step names its field where the run\'s results know it", async () => {
    stub(false, true);
    mount(["R", null, null]);
    await screen.findByRole("button", { name: "Extract · Acme · Scope 1 emissions" });
  });

  it("a click on a step opens its prompt and answer in the panel's Step tab", async () => {
    stub();
    mount(["R", null, null]);
    fireEvent.click(await screen.findByRole("button", { name: "Extract · Acme · F" }));
    const tab = await screen.findByRole("tabpanel", { name: "Step" });
    expect(await within(tab).findByText("PROMPT-2")).toBeTruthy();
    expect(within(tab).getByText(/"v": 2/)).toBeTruthy();
  });

  it("a viewer sees Hidden for your role and no prompt", async () => {
    stub(true);
    mount(["R", null, null]);
    fireEvent.click(await screen.findByRole("button", { name: "Read · Acme · F" }));
    expect(await screen.findByText("Hidden for your role")).toBeTruthy();
    expect(screen.queryByText(/PROMPT-/)).toBeNull();
  });

  it("a company narrows the walkthrough to its calls", async () => {
    stub();
    mount(["R", "other", null]);
    await screen.findByText("No model calls for this run yet.");
    expect(document.querySelectorAll("ol.dot-stepper > li")).toHaveLength(0);
  });

  it("filters calls by role/errors and toggles Prompt & Answer vs Chunks in StepDetail", async () => {
    const withChunks = [
      call(1, "read", { role: "extractor", chunks: [{ chunk_id: "ch1", rank: 1, sent: true }, { chunk_id: "ch2", rank: 2, sent: false }] }),
      call(2, "extract", { role: "verifier", error: "timed out", retry_no: 1, fallback_from: "gemini-3.8-flash" }),
    ];
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url, "http://x");
      if (url.pathname === "/api/runs") return json({ runs: [run] });
      if (url.pathname === "/api/runs/R/calls") return json(withChunks);
      if (url.pathname === "/api/runs/R/progress") return json({ companies: [{ company_id: "C", name: "Acme", percent: 100, stages: {} }] });
      if (url.pathname === "/api/model-calls/1") return json({ ...withChunks[0], system: "SYS", prompt: "P1", answer: { ok: true }, redacted: false });
      return json({});
    }));
    mount(["R", null, null]);
    const callsRegion = await screen.findByRole("region", { name: "Model calls" });
    expect(within(callsRegion).getAllByRole("button")).toHaveLength(2);
    fireEvent.click(screen.getByRole("button", { name: "Errors / Retries" }));
    expect(within(callsRegion).getAllByRole("button")).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Extractor" }));
    expect(within(callsRegion).getAllByRole("button")).toHaveLength(1);
    fireEvent.click(within(callsRegion).getByRole("button", { name: "Read · Acme · F" }));
    const chunksBtn = await screen.findByRole("button", { name: "Chunks (1/2)" });
    fireEvent.click(chunksBtn);
    expect(await screen.findByText(/1 sent · 1 dropped/)).toBeTruthy();
    expect(screen.getByText("ch1")).toBeTruthy();
  });
});

describe("inspector helpers", () => {
  it("events interleave calls and attempts by time; stage tab and entries", () => {
    const events = inspectorEvents(calls, [{ attempt_no: 1, status: "failed", started_at: "2026-12-06T09:59:00Z", ended_at: "2026-12-06T10:09:00Z", resumed_from: null, principal: null }]);
    expect(events.map((e) => e.text.split(" ")[0] + e.text.split(" ")[1])).toEqual(["Attempt1", "Read·", "Extract·", "Check·", "Attempt1"]);
    expect(firstStageWithCalls({ read: 0, find: 0, extract: 2, check: 0, combine: 0 })).toBe("extract");
    expect(firstStageWithCalls({ read: 0, find: 0, extract: 0, check: 0, combine: 0 })).toBe("read");
    expect(actionEntry(calls[1])).toMatchObject({ title: "Attempt 1 failed", failed: true });
  });
});
