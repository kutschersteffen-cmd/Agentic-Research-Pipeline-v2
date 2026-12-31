// Sector schemas, slice 5 (AC-73, AC-74): the Readiness panel on a project's Setup page.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { PanelHost } from "./PanelHost";
import { SETUP } from "./projectSetup";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { ArgusProject } from "../src/pages/ArgusProject";
import type { ArgusProfileOverrides, DataPointSchema, Project } from "../src/types";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const NONE = { mode: null, passages_per_field: null, batch_size: null, send_below_score: null, model: null, ocr: null, cost_limit_usd: null, parser: null, search: null, reranker: null, rerank_candidates: null, verifier_model: null, adjudicator_model: null } as ArgusProfileOverrides;
const field = (id: string, name: string) => ({
  field_id: id, name, description: "", data_type: "number", unit: "t", extraction_instructions: "", required: false, source_doc_types: [], seed_keywords: [], status: "released", version: 1,
  check_config: { min_value: null, max_value: 100, non_negative: false, part_of: null, sum_of: [], sum_tolerance: 0.01, le_of: [], sum_target: null, sum_target_field: null, prior_change_max: 0.5, cross_source_tolerance: 0.01 },
  auto_accept_min: 0.9, rules: [],
});
const schema = { schema_id: "esg__s", name: "ESG: Climate", description: "", fields: [field("esg__f1", "Scope 1"), field("esg__f2", "Scope 2")], created_at: "2026-12-21T10:00:00Z", version: 1, release_flag: true } as unknown as DataPointSchema;
let addons: Project["addons"] = [];
const project = (): Project => ({ project_id: "esg", name: "ESG", universe: [], document_kinds: [], settings: NONE, setup: SETUP, schema_ref: { schema_id: "esg__s", version: 1 }, source_schema_ref: null, review: { sample_pct: 0, always_review_fields: [] }, addons, rev: 1 });
const row = (id: string, name: string, decided: number, right: number, status: string) =>
  ({ field_id: id, name, sector: null, decided, right, right_pct: decided ? Math.round((1000 * right) / decided) / 10 : null, status });

function mount(readiness: (addon: string | null) => Response, puts: unknown[] = []) {
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const req = input instanceof Request ? input : null;
    const url = new URL(req ? req.url : String(input), "http://x");
    const method = (req?.method ?? init?.method ?? "GET").toUpperCase();
    if (url.pathname === "/api/me") return json({ user_id: "u1", role: "analyst", name: "Alice" });
    if (url.pathname === "/api/extraction/schemas") return json([]);
    if (url.pathname.startsWith("/api/extraction/schemas/")) return json(schema);
    if (url.pathname === "/api/argus/projects/esg/readiness") return readiness(url.searchParams.get("addon"));
    if (url.pathname === "/api/argus/projects/esg/review-rules" && method === "PUT") {
      const body = JSON.parse(await (req ? req.clone().text() : String(init?.body)));
      puts.push(body);
      return json({ ...project(), review: body });
    }
    if (url.pathname === "/api/argus/projects/esg") return json(project());
    if (url.pathname === "/api/argus/profiles") return json({ profiles: [] });
    return json({});
  }));
  return render(<QueryClientProvider client={createQueryClient()}><PanelHost><ArgusProject params={["esg", "setup"]} search="" /></PanelHost></QueryClientProvider>);
}

afterEach(() => {
  addons = [];
  setMe(null);
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

describe("the Readiness panel", () => {
  it("AC-73: a project without decided values says so", async () => {
    mount(() => json({ min_decided: 20, min_right_pct: 95, fields: [row("esg__f1", "Scope 1", 0, 0, "needs_checks")] }));
    expect(await screen.findByText("No decided values yet")).toBeTruthy();
  });

  it("AC-74: a field with 20 decided values shows 95.0 % and Ready; the switch is saved with the rules", async () => {
    const puts: any[] = [];
    mount(() => json({ min_decided: 20, min_right_pct: 95, fields: [row("esg__f1", "Scope 1", 20, 19, "ready"), row("esg__f2", "Scope 2", 5, 5, "needs_checks")] }), puts);
    const table = await screen.findByRole("region", { name: "Readiness per field" });
    const first = within(table).getByRole("row", { name: /Scope 1/ });
    expect(["20", "95.0 %", "Ready"].every((t) => within(first).getByText(t))).toBe(true);
    expect(within(table).getByRole("row", { name: /Scope 2/ }).textContent).toContain("Needs checks");
    expect(screen.getByText(/1 of 2 fields ready/)).toBeTruthy();
    const switchBox = screen.getByRole("checkbox", { name: "Review every value until a field is ready" }) as HTMLInputElement;
    expect(switchBox.checked).toBe(false);
    fireEvent.click(switchBox);
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(puts).toEqual([{ sample_pct: 0, always_review_fields: [], require_ready: true }]));
  });

  it("an add-on has its own readiness, shown by choosing it", async () => {
    addons = [{ addon_id: "a1", label: "Allocation", schema_ref: { schema_id: "esg__a1__s", version: 1 }, source_schema_ref: { schema_id: "src", version: 1 } }];
    mount((addon) => json({ min_decided: 20, min_right_pct: 95, fields: [row(addon ? "esg__a1__f1" : "esg__f1", addon ? "Allocation field" : "Scope 1", 20, 20, "ready")] }));
    const table = await screen.findByRole("region", { name: "Readiness per field" });
    expect(within(table).getByRole("row", { name: /Scope 1/ })).toBeTruthy();
    fireEvent.change(screen.getByRole("combobox", { name: "Schema" }), { target: { value: "a1" } });
    expect(await screen.findByRole("row", { name: /Allocation field/ })).toBeTruthy();
  });

  it("shows the error when the readiness cannot be loaded", async () => {
    mount(() => json({ detail: "Copy a schema first." }, 409));
    expect((await screen.findByRole("alert")).textContent).toContain("The readiness could not be loaded");
  });
});
