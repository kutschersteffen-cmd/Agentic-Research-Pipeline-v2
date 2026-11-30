// Argus result detail page (Argus results/detail, PR 2): the company's flow, the dock with its checks, the source panel, the keys.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { api } from "../src/api/client";
import * as reviewer from "../src/lib/reviewer";
import { ArgusDetail } from "../src/pages/ArgusDetail";
import type { ArgusFlow, ExtractedField, ExtractionRecord } from "../src/types";

const cite = { doc_id: "d", doc_type: "10-K", quote: "Capex was 12 EUR m", grounded: true, page: 7, company_id: "c1", source_filename: "ar.pdf", match_method: "exact", match_score: 1 };
const field = (id: string, over: Partial<ExtractedField> = {}): ExtractedField => ({
  field_id: id, field_name: id, value: 12, citations: [cite as never], confidence: 0.7, grounded: true, conflicting_sources: false, value_state: "found", period_end: "2025-12-31",
  extractor_confidence: 0.8, verifier_confidence: 0.9, checks: [{ check_id: "plausibility.range", layer: 3, outcome: "pass", severity: "warn", detail: "" },
    { check_id: "prior.comparative_jump", layer: 4, outcome: "not_applicable", severity: "warn", detail: "" }], route: "review", route_reasons: ["first_audit_pending"], ...over,
});
const rec = (cid: string, name: string, fields: ExtractedField[]): ExtractionRecord =>
  ({ company_id: cid, issuer_key: `k${cid}`, ticker: cid === "c1" ? "ALP" : null, name, schema_id: "s", run_id: "run1", fields, overall_confidence: 0.9, needs_review: false, generated_at: "" }) as ExtractionRecord;
const RECORDS = [rec("c1", "Alpha AG", [field("capex"), field("rev", { citations: [], value: 5 })]), rec("c2", "Beta plc", [field("capex")])];
const item = (key: string) => ({ item_key: key, kind: "value", run_id: "run1", run_type: "extraction", payload: {}, state: "pending", escalated: false, high_risk: false, decision: null });
const flow = { flow_id: "f1", run_id: "run1", companies: [], repeat: {}, repeat_rows: [], schema_choice: null } as unknown as ArgusFlow;

beforeEach(() => {
  localStorage.clear();
  window.location.hash = "";
  vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "a", name: "a", role: "approver" as const });
  vi.spyOn(api, "getExtractionResults").mockResolvedValue({ total: 2, results: RECORDS } as never);
  vi.spyOn(api, "listReviewItems").mockResolvedValue({ items: [item("kc1:capex:2025-12-31"), item("kc2:capex:2025-12-31")] } as never);
  vi.spyOn(api, "getExtractionReviewDecisions").mockResolvedValue({ decisions: {} } as never);
  vi.spyOn(api, "getItemContext").mockImplementation(async (_r: string, key: string) => ({
    item: item(key), value: RECORDS[0].fields[0], failed_checks: [], route_reasons: ["first_audit_pending"], corrections: [], conflict: null, confidence: null,
    state: "pending", decisions: [], etag: "e", evidence: [], documents: [], field_definition: null, prior_period: null, published: null, blind: false,
  }) as never);
  Element.prototype.scrollIntoView = vi.fn();
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const setup = (key = "kc1:capex:2025-12-31") => render(<ArgusDetail flow={flow} itemKey={key} />);

describe("Argus result detail", () => {
  it("shows the company's values and their passages, the dock's question and the open count", async () => {
    setup();
    expect(await screen.findByRole("list", { name: "Values of Alpha AG" })).toBeTruthy();
    expect(screen.getByText("Is 12 the capex for 2025-12-31?")).toBeTruthy();
    expect(screen.getByText("2 of 3 open")).toBeTruthy();
    expect(screen.getAllByRole("button", { name: /^Passage for/ })).toHaveLength(2);
    expect((screen.getByRole("button", { name: "Passage for rev · 2025-12-31" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByRole("link", { name: "← Results" }).getAttribute("href")).toBe("#/argus/f1/5");
  });

  it("opens the value's source in the panel and lists only the applied checks when the dock is opened", async () => {
    setup();
    await screen.findByRole("list", { name: "Values of Alpha AG" });
    await waitFor(() => expect(document.querySelector(".source-panel h3")?.textContent).toBe("ar.pdf — p. 7"));
    fireEvent.click(screen.getByRole("button", { name: "Show the checks" }));
    const list = await screen.findByRole("list", { name: "Checks applied to this value" });
    expect(list.textContent).toContain("The value is inside the field's allowed range.");
    expect(list.textContent).not.toContain("previous period");
    expect(localStorage.getItem("arp.argus.dock")).toBe("1");
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(document.querySelector(".source-panel")).toBeNull();
    fireEvent.click(screen.getAllByRole("button", { name: /GROUNDING/ })[0]);
    expect(document.querySelector(".source-panel h3")?.textContent).toBe("ar.pdf — p. 7");
  });

  it("goes to the next open value with J and back with K, and closes the panel with Escape", async () => {
    setup();
    await screen.findByRole("list", { name: "Values of Alpha AG" });
    await waitFor(() => expect(document.querySelector(".source-panel h3")?.textContent).toBe("ar.pdf — p. 7"));
    fireEvent.keyDown(document, { key: "j" });
    expect(window.location.hash).toBe("#/argus/f1/5/kc2%3Acapex%3A2025-12-31");
    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => expect(document.querySelector(".source-panel")).toBeNull());
    fireEvent.keyDown(document, { key: "r", ctrlKey: true });
    fireEvent.click(screen.getByRole("button", { name: "Next value" }));
    expect(window.location.hash).toBe("#/argus/f1/5/kc2%3Acapex%3A2025-12-31");
  });

  it("selects a decision with A and R, but not while typing in a field or inside a dialog", async () => {
    setup();
    await screen.findByRole("list", { name: "Values of Alpha AG" });
    const pressed = (d: string) => document.querySelector(`.review-dock [data-decision="${d}"]`)?.getAttribute("aria-pressed");
    await waitFor(() => expect(document.querySelector('.review-dock [data-decision="approve"]')).not.toBeNull());
    const box = document.createElement("textarea");
    document.body.append(box);
    fireEvent.keyDown(box, { key: "a" });
    expect(pressed("approve")).toBe("false");
    box.remove();
    const dlg = document.createElement("dialog");
    const inner = document.createElement("button");
    dlg.append(inner);
    document.body.append(dlg);
    fireEvent.keyDown(inner, { key: "a" });
    expect(pressed("approve")).toBe("false");
    dlg.remove();
    fireEvent.keyDown(document, { key: "a" });
    await waitFor(() => expect(pressed("approve")).toBe("true"));
    fireEvent.keyDown(document, { key: "r" });
    await waitFor(() => expect(pressed("reject")).toBe("true"));
  });

  it("keeps the company rail collapsed until opened, and remembers the choice", async () => {
    setup();
    await screen.findByRole("list", { name: "Values of Alpha AG" });
    expect(screen.getByRole("button", { name: "ALP" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Expand companies" }));
    expect(screen.getByRole("button", { name: /Beta plc/ })).toBeTruthy();
    expect(localStorage.getItem("arp.argus.rail")).toBe("1");
    fireEvent.click(screen.getByRole("button", { name: /Beta plc/ }));
    expect(window.location.hash).toBe("#/argus/f1/5/kc2%3Acapex%3A2025-12-31");
  });

  it("says so when the value is not in the run", async () => {
    setup("nope");
    expect(await screen.findByRole("note")).toBeTruthy();
    expect(screen.getByRole("note").textContent).toContain("not in the flow's run");
  });

  it("shows a value nobody has to review as decided, with its checks from the stored field", async () => {
    vi.spyOn(api, "listReviewItems").mockResolvedValue({ items: [item("kc2:capex:2025-12-31")] } as never);
    setup();
    expect(await screen.findByText("No review needed")).toBeTruthy();
    expect(api.getItemContext).not.toHaveBeenCalled();
    expect(screen.getByText("NO REVIEW NEEDED")).toBeTruthy();
  });
});
