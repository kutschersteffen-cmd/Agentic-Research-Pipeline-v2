// StewardIQ Reporting tab (spec stewardiq-reporting-design).
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StewardReporting } from "../src/features/stewardiq/reporting/StewardReporting";
import { canRatify, e8Label } from "../src/features/stewardiq/reporting/reporting";

const LEDGER = {
  audience: "external",
  view: "v_voice_layer_a_external",
  columns: ["case_id"],
  column_count: 50,
  row_count: 2,
  masked_l3_count: 1,
  excluded_dialogues_count: 1,
  rows: [
    { case_id: "c1", objective_id: "o1", issuer_name: "Alpha Steel", objective_description: "Set targets.", reportable_influence_level: 4, derived_voice_category: "Transformation", reporting_gate_status: "REPORTABLE" },
    { case_id: "c2", objective_id: "o2", issuer_name: "Delta Chemicals", objective_description: "Publish a plan.", reportable_influence_level: null, derived_voice_category: "Pending Assessment", reporting_gate_status: "HELD - PENDING VALIDATION" },
  ],
};

function stub(role: string) {
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    const body = url.includes("/api/me") ? { user_id: "u1", name: "u1", role, roles: [] } : LEDGER;
    return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
  }));
}

function mount() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <StewardReporting />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Reporting helpers", () => {
  it("labels the E8 result", () => {
    expect(e8Label([])).toBe("clean (0 flags)");
    expect(e8Label([{}])).toBe("flagged (1 flag)");
    expect(e8Label([{}, {}])).toBe("flagged (2 flags)");
  });
  it("lets only a different approver ratify a draft", () => {
    const draft = { status: "draft", generated_by: "analyst1" };
    expect(canRatify(draft, { role: "approver", user_id: "approver1" })).toBe(true);
    expect(canRatify(draft, { role: "approver", user_id: "Analyst1" })).toBe(false);
    expect(canRatify(draft, { role: "analyst", user_id: "x" })).toBe(false);
    expect(canRatify({ ...draft, status: "ratified" }, { role: "approver", user_id: "approver1" })).toBe(false);
    expect(canRatify(draft, null)).toBe(false);
  });
});

describe("Layer A ledger", () => {
  it("lists the rows with counts and withholds the held level", async () => {
    stub("analyst");
    mount();
    expect(await screen.findByText("Alpha Steel")).toBeTruthy();
    expect(screen.getByText(/50 columns · 2 rows · 1 held/)).toBeTruthy();
    expect(screen.getByText("withheld")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Download CSV" })).toBeTruthy();
  });
});
