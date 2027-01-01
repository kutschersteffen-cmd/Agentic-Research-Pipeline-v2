// One review (spec context-panel, slice 2): Needs you is the Review screen over every workspace, the chosen item sits in the panel.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { PanelHost } from "./PanelHost";
import { pickIn } from "./pick";
import { ArgusReview } from "../src/pages/ArgusReview";
import { createQueryClient } from "../src/lib/queryClient";
import type { ItemContext, ReviewItem } from "../src/types";

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
const extraction = (key: string, confidence: number, extra: Record<string, unknown> = {}): ReviewItem => ({
  run_id: "R", run_type: "extraction", kind: "value", item_key: key, state: "pending", escalated: false, high_risk: false, decision: null,
  payload: { name: `Co ${key}`, field_id: `f_${key}`, period_end: "2025-12-31", reason_codes: ["low_confidence"], ...extra, field: { field_name: `Field ${key}`, value: 61.4, value_state: "found", unit: "Mt", confidence } },
});
const theme: ReviewItem = {
  run_id: "T", run_type: "theme", kind: "value", item_key: "t1", state: "pending", escalated: false, high_risk: false, decision: null,
  payload: { name: "Heat pumps" },
};
const ITEMS = [extraction("a", 0.7), extraction("b", 0.4), theme];
const ctxOf = (item: ReviewItem, over: Record<string, unknown> = {}) => ({ item, etag: "E1", value: null, evidence: [], failed_checks: [], decisions: [], confidence: null, field_definition: null, ...over }) as unknown as ItemContext;
const call = (id: number, stage: string, model: string, seconds: number, cost: number | null, at: string) => ({ call_id: id, stage, model, seconds, cost_usd: cost, created_at: at, error: null });

function stub(contexts: Record<string, ItemContext> = {}, calls: unknown[] = []) {
  const requests: string[] = [];
  const decisions: { path: string; body: Record<string, unknown> }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url, "http://x");
    requests.push(`${init?.method ?? "GET"} ${url.pathname}${url.search}`);
    if (url.pathname === "/api/me") return json({ user_id: "u1", role: "approver", name: "Alice" });
    if (url.pathname === "/api/runs") return json({ runs: [] });
    if (url.pathname === "/api/argus/flows") return json({ flows: [] });
    if (url.pathname === "/api/review/items") return json({ items: ITEMS });
    if (url.pathname === "/api/runs/R/calls") return json(calls);
    const m = /^\/api\/review\/runs\/([^/]+)\/items\/([^/]+)\/(context|decision)$/.exec(url.pathname);
    if (m?.[3] === "context") return json(contexts[m[2]] ?? ctxOf(ITEMS.find((i) => i.item_key === m[2])!));
    if (m?.[3] === "decision") {
      decisions.push({ path: url.pathname, body: JSON.parse(String(init?.body)) });
      return json({ state: "final", snapshot_id: "s", second_reasons: [] });
    }
    return json({});
  }));
  return { requests, decisions };
}
const mount = (runId: string | null = null) =>
  render(<QueryClientProvider client={createQueryClient()}><PanelHost><ArgusReview runId={runId} itemKey={null} needsYou={runId ? undefined : { pendingReview: null, waiting: null }} /></PanelHost></QueryClientProvider>);
const rows = () => screen.getAllByRole("row").filter((b) => b.classList.contains("rv-row"));
const chosen = () => rows().find((r) => r.getAttribute("aria-current") === "true")!;
const head = () => document.querySelector<HTMLElement>(".ctx-head")!;

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Needs you is Review over every workspace", () => {
  it("AC-27: the lowest confidence first, items without one last, one request for the list, no card list", async () => {
    const { requests } = stub();
    mount();
    expect(await screen.findByRole("heading", { level: 1, name: "Needs you" })).toBeTruthy();
    await waitFor(() => expect(rows()).toHaveLength(3));
    expect([...document.querySelectorAll(".rv-group th")].map((g) => g.textContent)).toEqual(["Co b", "Co a", "Heat pumps"]);
    expect(screen.getByLabelText("Show").textContent).toBe("All runs (3 items)");
    expect(document.querySelector(".review-item")).toBeNull();
    expect(requests.filter((r) => r === "GET /api/review/items")).toHaveLength(1);
  });

  it("AC-28, AC-29: a theme item is decided in the panel head with its own controls; A presses Approve", async () => {
    stub();
    mount();
    await waitFor(() => expect(rows()).toHaveLength(3));
    fireEvent.click(rows()[2]);
    expect(within(chosen()).getByText("Thematic universe Value")).toBeTruthy();
    await waitFor(() => expect([...head().querySelectorAll("button[data-decision]")].map((b) => b.getAttribute("data-decision"))).toEqual(["approve", "correct", "reject", "escalate"]));
    expect(within(head()).queryByRole("button", { name: "Change" })).toBeNull();
    expect(screen.getAllByRole("tabpanel").map((t) => t.getAttribute("aria-label"))).toEqual(["checks"]);
    fireEvent.keyDown(chosen(), { key: "a" });
    expect(head().querySelector('button[data-decision="approve"]')!.getAttribute("aria-pressed")).toBe("true");
  });

  it("AC-29b: the decision is one POST to the review decision route with the context's etag; the row leaves the table", async () => {
    const { decisions } = stub();
    mount();
    await waitFor(() => expect(rows()).toHaveLength(3));
    fireEvent.click(rows()[2]);
    fireEvent.click(await waitFor(() => { const b = head().querySelector<HTMLButtonElement>('button[data-decision="approve"]'); expect(b).toBeTruthy(); return b!; }));
    fireEvent.click(await screen.findByRole("button", { name: "Submit" }));
    await waitFor(() => expect(decisions).toHaveLength(1));
    expect(decisions[0].path).toBe("/api/review/runs/T/items/t1/decision");
    expect(decisions[0].body).toMatchObject({ decision: "approve", context_etag: "E1" });
    await waitFor(() => expect(rows()).toHaveLength(2));
    expect(screen.getByLabelText("Show").textContent).toBe("All runs (2 items)");
  });

  it("AC-30: Show narrows the table to one run", async () => {
    stub();
    mount();
    await waitFor(() => expect(rows()).toHaveLength(3));
    await pickIn(screen.getByLabelText("Show"), /: T \(1\)$/);
    expect(rows()).toHaveLength(1);
  });

  it("AC-33: an item of a kind that is not a value has no link to Needs you and offers its own choices", async () => {
    const conflict: ReviewItem = { ...extraction("c", 0.3), kind: "conflict" };
    ITEMS.push(conflict);
    try {
      stub();
      mount();
      await waitFor(() => expect(rows()).toHaveLength(4));
      fireEvent.click(rows()[0]);
      await waitFor(() => expect(head().querySelector("button[data-decision]")).toBeTruthy());
      expect([...head().querySelectorAll("button[data-decision]")].map((b) => b.getAttribute("data-decision")).sort()).toEqual(["approve", "escalate", "reject"]);
      expect(screen.queryByText("Decide in Needs you →")).toBeNull();
    } finally {
      ITEMS.pop();
    }
  });
});

describe("An item this person decided first", () => {
  it("goes last, says it waits for a second reviewer and cannot be decided again", async () => {
    const mine = { ...extraction("m", 0.1), state: "first_done" as const, decision: { mine: true } as ReviewItem["decision"] };
    ITEMS.push(mine);
    try {
      stub();
      mount();
      await waitFor(() => expect(rows()).toHaveLength(4));
      expect(rows()[3].textContent).toContain("Waiting for a second reviewer");
      expect(within(chosen()).getByText("Field b")).toBeTruthy(); // not the waiting one, though it has the lowest confidence
      fireEvent.click(rows()[3]);
      await waitFor(() => expect((within(head()).getByRole("button", { name: "Approve" }) as HTMLButtonElement).disabled).toBe(true));
    } finally {
      ITEMS.pop();
    }
  });
});

describe("The chosen item in the panel", () => {
  it("AC-20, AC-23: the head has the value and Approve, Change, Reject; Checks reads the context", async () => {
    stub({ b: ctxOf(ITEMS[1], {
      field_definition: { field_id: "f_b", name: "Scope 1", description: "Scope 1 emissions in t CO2e", rules: [] },
      failed_checks: [{ check_id: "u", severity: "high", plain: "Unit is not allowed", detail: "" }],
      confidence: { final: 0.5, extractor: 0.6, verifier: 0.4, auto_accept_min: 0.8 },
      decisions: [{ item_key: "b", decision: "approve", role: "approver", decided_at: "2026-12-13T05:00:00Z" }],
    }) });
    mount();
    await waitFor(() => expect(rows()).toHaveLength(3));
    expect(within(head()).getByRole("heading", { level: 2 }).textContent).toBe("Co b, Field b");
    for (const name of ["Approve", "Change", "Reject"]) expect(within(head()).getByRole("button", { name })).toBeTruthy();
    const box = head().querySelector<HTMLElement>('[data-box="decision"]'); // research-workbench AC-46: the decision is the one framed box
    for (const name of ["Approve", "Change", "Reject"]) expect(within(box!).getByRole("button", { name })).toBeTruthy();
    const checks = await waitFor(() => { const t = screen.getByRole("tabpanel", { name: "checks" }); expect(t.textContent).toContain("Unit is not allowed"); return t; });
    for (const text of ["Scope 1 emissions in t CO2e", "0.50", "0.60", "0.40", "0.80", "approve\u2003approver"]) expect(checks.textContent).toContain(text);
  });

  it("the Source tab steps through the passages, zooms the page and switches to the PDF", async () => {
    const span = (page: number, quote: string) => ({ doc_id: "D", company_id: "C1", doc_type: "annual_report", source_filename: "ar.pdf", title: null, page, quote, char_start: page, char_end: page + 1, context: quote });
    stub({ b: ctxOf(ITEMS[1], { evidence: [span(3, "first quote"), span(7, "second quote")] }) });
    mount();
    const source = within(await screen.findByRole("tabpanel", { name: "source" }));
    const next = await source.findByRole("button", { name: "Next passage" });
    expect(source.getByText("ar.pdf")).toBeTruthy();
    expect(source.getByRole("region", { name: "Page viewer" })).toBeTruthy(); // the original page comes first
    fireEvent.click(source.getByRole("button", { name: "Passage" }));
    fireEvent.click(next);
    expect(source.getByText("second quote", { selector: "mark" })).toBeTruthy();
    fireEvent.click(source.getByRole("button", { name: "Previous passage" }));
    expect(source.getByText("first quote", { selector: "mark" })).toBeTruthy();
    fireEvent.click(source.getByRole("button", { name: "Zoom in" }));
    expect(source.getByText("110 %")).toBeTruthy();
    fireEvent.click(source.getByRole("button", { name: "Zoom out" }));
    expect(source.getByText("100 %")).toBeTruthy();
    fireEvent.click(source.getByRole("button", { name: "Full PDF" }));
    expect(source.getByRole("region", { name: "Page viewer" })).toBeTruthy();
    fireEvent.click(source.getByRole("button", { name: "Passage" }));
    expect(source.queryByRole("region", { name: "Page viewer" })).toBeNull();
  });

  it("AC-24: the Trace lists the item's calls, newest last, from one request with the company and the field", async () => {
    const item = { ...ITEMS[1], payload: { ...ITEMS[1].payload, company_id: "C1", field_id: "F1" } };
    ITEMS[1] = item;
    try {
      const { requests } = stub({}, [
        call(2, "check", "claude-opus-5-5", 2.1, 0.03, "2026-12-13T05:50:02Z"),
        call(1, "extract", "claude-sonnet-5-5", 3.2, 0.04, "2026-12-13T05:47:10Z"),
      ]);
      mount();
      const trace = await screen.findByRole("tabpanel", { name: "trace" });
      const lines = await waitFor(() => { const l = [...trace.querySelectorAll("li")]; expect(l).toHaveLength(2); return l; });
      // The time is the browser's local time; the stage, model, seconds and cost follow it.
      expect(lines.map((l) => l.textContent!.replace(/\s+/g, " ").replace(/^\S+ /, ""))).toEqual(["Extract claude-sonnet-5-5 3.2 s $0.04", "Check claude-opus-5-5 2.1 s $0.03"]);
      expect(requests.filter((r) => r.startsWith("GET /api/runs/R/calls"))).toEqual(["GET /api/runs/R/calls?company_id=C1&field_id=F1"]);
    } finally {
      ITEMS[1] = extraction("b", 0.4);
    }
  });
});
