// Argus step 5 as a list grouped per company, with the checks list in the review (Argus results/detail, PR 1).
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { api } from "../src/api/client";
import * as reviewer from "../src/lib/reviewer";
import { ArgusResults } from "../src/pages/ArgusResults";
import { CheckList } from "../src/components/CheckList";
import type { ArgusFlow, ExtractedField, ExtractionRecord } from "../src/types";

const field = (id: string, period: string, over: Partial<ExtractedField> = {}): ExtractedField => ({
  field_id: id, field_name: id, value: 1, citations: [], confidence: 0.9, grounded: true, conflicting_sources: false, value_state: "found",
  period_end: period, ...over,
});
const cite = { doc_id: "d", doc_type: "10-K", quote: "the quote", grounded: true, page: 7, company_id: "c1", source_filename: "ar.pdf" };
const record = (cid: string, name: string, ticker: string | null, fields: ExtractedField[]): ExtractionRecord =>
  ({ company_id: cid, issuer_key: `k${cid}`, ticker, name, schema_id: "s", run_id: "run1", fields, overall_confidence: 0.9, needs_review: false, generated_at: "" }) as ExtractionRecord;

const RECORDS = [
  record("c1", "Alpha AG", "ALP", [field("capex", "2025-12-31", { citations: [cite as never] }), field("rev", "2025-12-31")]),
  record("c2", "Beta plc", null, [field("capex", "2025-12-31")]),
];
const item = (key: string) => ({ item_key: key, kind: "value", run_id: "run1", run_type: "extraction", payload: {}, state: "pending", escalated: false, high_risk: false, decision: null });

function setup(items = ["kc2:capex:2025-12-31"], decisions: Record<string, unknown> = {}) {
  Element.prototype.scrollIntoView = vi.fn();
  vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "a", name: "a", role: "approver" as const });
  vi.spyOn(api, "getExtractionResults").mockResolvedValue({ total: 2, results: RECORDS } as never);
  vi.spyOn(api, "listReviewItems").mockResolvedValue({ items: items.map(item) } as never);
  vi.spyOn(api, "getExtractionReviewDecisions").mockResolvedValue({ decisions } as never);
  const flow = { run_id: "run1", companies: [{ company_id: "c1", name: "Alpha AG" }, { company_id: "c2", name: "Beta plc" }], repeat: {}, repeat_rows: [], schema_choice: null } as unknown as ArgusFlow;
  render(<ArgusResults flow={flow} />);
}
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("Argus step 5 list", () => {
  it("groups the rows per company, the company that waits on a person first, with its counts", async () => {
    setup();
    await screen.findByRole("table", { name: "Extracted values" });
    const groups = document.querySelectorAll(".argus-group");
    expect([...groups].map((g) => g.querySelector(".argus-group-name")?.textContent)).toEqual(["Beta plc", "Alpha AG"]);
    expect(groups[0].querySelector(".argus-group-count")?.textContent).toBe("1 open · 0 approved");
    expect(groups[1].querySelector(".argus-group-ticker")?.textContent).toBe("ALP");
    expect(groups[1].querySelector(".argus-group-count")?.textContent).toBe("2 approved");
    expect(screen.getAllByText("No review needed")).toHaveLength(2);
  });

  it("marks the row whose source is open and opens the source beside the list", async () => {
    setup();
    fireEvent.click(await screen.findByRole("button", { name: "p. 7" }));
    const row = screen.getByRole("button", { name: "p. 7" }).closest("tr")!;
    expect(row.getAttribute("aria-current")).toBe("true");
    expect(document.querySelector(".argus-results-split > .source-panel")).not.toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    await waitFor(() => expect(row.getAttribute("aria-current")).toBeNull());
  });

  it("filters to what needs the person", async () => {
    setup();
    await screen.findByRole("table", { name: "Extracted values" });
    fireEvent.click(screen.getByLabelText("Only what needs me"));
    expect(document.querySelectorAll(".argus-group")).toHaveLength(1);
  });

  it("keeps a company's counts with the filter on, and marks a rejected value", async () => {
    setup(["kc1:capex:2025-12-31"], { "kc1:rev:2025-12-31": { item_key: "kc1:rev:2025-12-31", decision: "reject", decided_at: "" } });
    await screen.findByRole("table", { name: "Extracted values" });
    expect(document.querySelectorAll(".argus-mark-rejected")).toHaveLength(1);
    fireEvent.click(screen.getByLabelText("Only what needs me"));
    expect(document.querySelector(".argus-group-count")?.textContent).toBe("1 open · 0 approved · 1 rejected");
    expect(document.querySelectorAll(".argus-group tr:not(.argus-group-head)")).toHaveLength(1);
  });
});

describe("CheckList", () => {
  const steps = [
    { id: "extract", category: "EXTRACT", state: "pass", text: "The extractor read 8.7.", citation: { ...cite } },
    { id: "range", category: "RULE", state: "warn", text: "Outside the range." },
    { id: "you", category: "YOU", state: "open", text: "Waiting for your decision." },
  ] as never;

  it("counts the steps and names each state for a screen reader", () => {
    render(<CheckList steps={steps} />);
    expect(screen.getByText("1 ✓")).toBeTruthy();
    expect(screen.getByText("1 ⚠")).toBeTruthy();
    expect(screen.getByRole("list", { name: "Checks applied to this value" }).textContent).toContain("warning: ");
    expect(screen.queryAllByRole("button")).toHaveLength(0);
  });

  it("makes a step with a quote a button that reports the step", () => {
    const onSelect = vi.fn();
    render(<CheckList steps={steps} onSelect={onSelect} selectedId="extract" />);
    const buttons = screen.getAllByRole("button");
    expect(buttons).toHaveLength(1);
    expect(within(buttons[0]).getByText("EXTRACT")).toBeTruthy();
    fireEvent.click(buttons[0]);
    expect(onSelect).toHaveBeenCalledWith(expect.objectContaining({ id: "extract" }));
    expect(buttons[0].closest("li")!.getAttribute("aria-current")).toBe("true");
  });

  it("renders nothing without steps", () => {
    const { container } = render(<CheckList steps={[]} />);
    expect(container.innerHTML).toBe("");
  });
});
