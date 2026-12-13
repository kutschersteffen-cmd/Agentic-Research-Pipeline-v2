// The `Ask about …` buttons hand the page's context to the Ask tab (spec agent-panel D2; spec context-panel, decision 7).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { api } from "../src/api/client";
import { askContext } from "../src/lib/askContext";
import * as reviewer from "../src/lib/reviewer";
import { AskPanelContext } from "../src/lib/useAskChat";
import { ArgusDetail } from "../src/pages/ArgusDetail";
import { ArgusResults } from "../src/pages/ArgusResults";
import type { ArgusFlow, ExtractedField, ExtractionRecord } from "../src/types";

const about = vi.fn();
const inPanel = (page: React.ReactNode) => <AskPanelContext.Provider value={{ show: vi.fn(), about }}>{page}</AskPanelContext.Provider>;

beforeEach(() => {
  Element.prototype.scrollIntoView = vi.fn();
  window.location.hash = "";
  about.mockClear();
  vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "a", name: "a", role: "analyst" as const });
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const field = (id: string): ExtractedField => ({ field_id: id, field_name: id, value: 12, citations: [], confidence: 0.9, grounded: true, conflicting_sources: false,
  value_state: "found", period_end: "2025-12-31", route: "review", route_reasons: [], checks: [] }) as unknown as ExtractedField;
const record = { company_id: "c1", issuer_key: "kc1", ticker: null, name: "Alpha AG", schema_id: "s", run_id: "run1", fields: [field("capex")], overall_confidence: 0.9, needs_review: false, generated_at: "" } as unknown as ExtractionRecord;
const item = { item_key: "kc1:capex:2025-12-31", kind: "value", run_id: "run1", run_type: "extraction", payload: {}, state: "pending", escalated: false, high_risk: false, decision: null };
const flow = { flow_id: "f1", run_id: "run1", companies: [{ company_id: "c1", name: "Alpha AG" }], repeat: {}, repeat_rows: [], schema_choice: null } as unknown as ArgusFlow;

function stubResults() {
  vi.spyOn(api, "getExtractionResults").mockResolvedValue({ total: 1, results: [record] } as never);
  vi.spyOn(api, "listReviewItems").mockResolvedValue({ items: [item] } as never);
  vi.spyOn(api, "getExtractionReviewDecisions").mockResolvedValue({ decisions: {} } as never);
}

describe("the Ask about buttons", () => {
  it("Argus Results: the run it shows", async () => {
    stubResults();
    vi.spyOn(api, "flowAssist").mockResolvedValue({ message: "m", template: "t", issues: 1, actions: [], quick_keys: [item.item_key] });
    render(inPanel(<ArgusResults flow={flow} />));
    fireEvent.click(await screen.findByRole("button", { name: "Ask about these results" }));
    expect(about).toHaveBeenCalledWith({ workspace: "argus", run_id: "run1" }, "About these 1 open values of this run: ");
  });

  it("Argus Detail: the row's run and company", async () => {
    stubResults();
    vi.spyOn(api, "itemAssist").mockResolvedValue({ definition: "d", suggestion: "Approve", message: "m", template: "t" } as never);
    vi.spyOn(api, "getItemContext").mockResolvedValue({ item, value: record.fields[0], failed_checks: [], route_reasons: [], corrections: [], conflict: null, confidence: null,
      state: "pending", decisions: [], etag: "e", evidence: [], documents: [], field_definition: null, prior_period: null, published: null, blind: false } as never);
    render(inPanel(<ArgusDetail flow={flow} itemKey={item.item_key} title="Capex facts" />));
    fireEvent.click(await screen.findByRole("button", { name: "Ask about this value" }));
    expect(about).toHaveBeenCalledWith({ workspace: "argus", run_id: "run1", company_id: "c1" }, expect.stringMatching(/^About Alpha AG, capex/));
  });

  it("the workspace hubs: the router's name of each workspace", () => {
    // The workspace pages' head button now opens the Ask drawer, which sends the page's context (app-a1b-layout AC-48..55).
    const seen = (["transitionIntel", "rdLab", "dataHub"] as const).map((id) => askContext(`#/${id}`, "x").context.workspace);
    expect(seen).toEqual(["transition", "rd_lab", "data_hub"]);
  });
});
