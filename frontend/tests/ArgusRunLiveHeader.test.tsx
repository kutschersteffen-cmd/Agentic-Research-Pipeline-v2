// The header follows a live run: the total is every company of the run, the done count follows the summary (review of PR 727).
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { ArgusRunPage } from "../src/pages/ArgusRunPage";
import { createQueryClient } from "../src/lib/queryClient";
import { PanelHost } from "./PanelHost";

const json = (b: unknown) => new Response(JSON.stringify(b), { status: 200, headers: { "Content-Type": "application/json" } });
const field = (id: string, value: number | null) => ({ field_id: id, field_name: `Field ${id}`, value, citations: value === null ? [] : [{ doc_id: "d", page: 4, quote: "q" }], confidence: 0.9, grounded: true, conflicting_sources: false });
const record = (id: string, v: (number | null)[]) => ({ company_id: id, name: `Company ${id}`, schema_id: "s", run_id: "rA", fields: v.map((x, i) => field(`f${i}`, x)), overall_confidence: 0.9, needs_review: false, generated_at: "" });
const st = (status: string) => ({ status, done_fields: 0, total_fields: 2, started_at: null, ended_at: null, error: null });
const co = (id: string, done: boolean) => ({ company_id: id, name: `Company ${id}`, percent: null, stages: { read: st("done"), find: st("done"), extract: st(done ? "done" : "running"), check: st(done ? "done" : "not_reached"), combine: st(done ? "done" : "not_reached") } });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

it("live run: the header follows the run while it is live", async () => {
  let phase = 0;
  let clock = 0;
  vi.spyOn(Date, "now").mockImplementation(() => clock);
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url, "http://x");
    const p = url.pathname;
    if (p === "/api/runs") return json({ runs: [{ run_id: "rA", run_type: "extraction", status: "running", created_at: "2026-12-14T10:00:00Z", updated_at: "2026-12-14T10:00:00Z", params: {}, company_count: 3, completed_count: 0, failed_count: 0, review_count: 0, input_tokens: 0, output_tokens: 0, cache_read_tokens: 0, estimated_cost_usd: 0 }] });
    if (p === "/api/runs/rA/progress") return json({ companies: [co("c1", true), co("c2", phase > 0), co("c3", phase > 0)] });
    if (p === "/api/extraction/runs/rA/results/summary") return json(phase === 0 ? { companies: 1, fields: [{ field_id: "f0", field_name: "Field f0", found: 1 }, { field_id: "f1", field_name: "Field f1", found: 0 }] } : { companies: 3, fields: [{ field_id: "f0", field_name: "Field f0", found: 3 }, { field_id: "f1", field_name: "Field f1", found: 3 }] });
    if (p === "/api/extraction/runs/rA/results") return json(phase === 0 ? { total: 1, results: [record("c1", [1, null])] } : { total: 3, results: [record("c1", [1, 1]), record("c2", [1, 1]), record("c3", [1, 1])] });
    if (/\/calls$/.test(p)) return json([]);
    return json({});
  }));
  render(<QueryClientProvider client={createQueryClient()}><MemoryRouter><PanelHost><ArgusRunPage runId="rA" /></PanelHost></MemoryRouter></QueryClientProvider>);
  await screen.findByText(/1 of 6 values/);
  phase = 1;
  clock = 60_000; // the last reload is more than the throttle ago: the next company that finishes reloads at once
  await new Promise((r) => setTimeout(r, 4500));
  expect(document.querySelector("h2.run-progress")?.textContent).toMatch(/6 of 6 values/);
}, 10000);

it("live run: a company that finishes within the throttle does not reload the summary at once", async () => {
  let phase = 0;
  let summaries = 0;
  vi.spyOn(Date, "now").mockImplementation(() => 0);
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url, "http://x");
    const p = url.pathname;
    if (p === "/api/runs") return json({ runs: [{ run_id: "rA", run_type: "extraction", status: "running", created_at: "2026-12-14T10:00:00Z", updated_at: "2026-12-14T10:00:00Z", params: {}, company_count: 3, completed_count: 0, failed_count: 0, review_count: 0, input_tokens: 0, output_tokens: 0, cache_read_tokens: 0, estimated_cost_usd: 0 }] });
    if (p === "/api/runs/rA/progress") return json({ companies: [co("c1", true), co("c2", phase > 0), co("c3", phase > 0)] });
    if (p === "/api/extraction/runs/rA/results/summary") { summaries += 1; return json({ companies: 1, fields: [{ field_id: "f0", field_name: "Field f0", found: 1 }, { field_id: "f1", field_name: "Field f1", found: 0 }] }); }
    if (p === "/api/extraction/runs/rA/results") return json({ total: 1, results: [record("c1", [1, null])] });
    if (/\/calls$/.test(p)) return json([]);
    return json({});
  }));
  render(<QueryClientProvider client={createQueryClient()}><MemoryRouter><PanelHost><ArgusRunPage runId="rA" /></PanelHost></MemoryRouter></QueryClientProvider>);
  await screen.findByText(/1 of 6 values/);
  const before = summaries;
  phase = 1;
  await new Promise((r) => setTimeout(r, 4500)); // the progress poll sees two more finished companies
  expect(summaries).toBe(before);
}, 10000);

it("a stopped run names the companies it has not read", async () => {
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const p = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url, "http://x").pathname;
    if (p === "/api/runs") return json({ runs: [{ run_id: "rA", run_type: "extraction", status: "cancelled", created_at: "2026-12-14T10:00:00Z", updated_at: "2026-12-14T10:00:00Z", params: {}, company_count: 2, completed_count: 1, failed_count: 0, review_count: 0, input_tokens: 0, output_tokens: 0, cache_read_tokens: 0, estimated_cost_usd: 0 }] });
    if (p === "/api/runs/rA/progress") return json({ companies: [co("c1", true), { ...co("c2", false), stages: Object.fromEntries(["read", "find", "extract", "check", "combine"].map((s) => [s, st("not_reached")])) }] });
    if (p === "/api/extraction/runs/rA/results/summary") return json({ companies: 1, fields: [{ field_id: "f0", field_name: "Field f0", found: 1 }] });
    if (p === "/api/extraction/runs/rA/results") return json({ total: 1, results: [record("c1", [1])] });
    if (/\/calls$/.test(p)) return json([]);
    return json({});
  }));
  render(<QueryClientProvider client={createQueryClient()}><MemoryRouter><PanelHost><ArgusRunPage runId="rA" /></PanelHost></MemoryRouter></QueryClientProvider>);
  expect((await screen.findByText("Not read")).closest("tr")?.textContent).toBe("Company c2 Not read—");
});
