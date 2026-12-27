// Review polish and the run's Ask card (spec argus-assist-review, slice 4): AC-38 to AC-53, AC-55.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { PanelHost } from "./PanelHost";
import { ArgusReview } from "../src/pages/ArgusReview";
import { createQueryClient } from "../src/lib/queryClient";
import type { ItemContext, ReviewItem } from "../src/types";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const run = (params: Record<string, unknown>) => ({ run_id: "R", run_type: "extraction", status: "completed", created_at: "2026-12-06T10:00:00Z", updated_at: "2026-12-06T10:05:00Z", params,
  company_count: 3, completed_count: 3, failed_count: 0, review_count: 3, input_tokens: 0, output_tokens: 0, estimated_cost_usd: 0 });
const value = (key: string): ReviewItem => ({
  run_id: "R", run_type: "extraction", kind: "value", item_key: key, state: "pending", escalated: false, high_risk: false, decision: null,
  payload: { name: `Co ${key}`, field_id: `f_${key}`, period_end: "2025-12-31", reason_codes: ["low_confidence"], field: { field_name: `Field ${key}`, value: 61.4, value_state: "found", unit: "Mt", confidence: 0.71 } },
});
const ITEMS = [value("a"), value("b"), value("c")];
const context = (item: ReviewItem) => ({ item, etag: `etag-${item.item_key}`, value: { value: 61.4, citations: [] }, evidence: [], field_definition: null }) as unknown as ItemContext;
const message = (n: number) => `${n} of the ${n + 1} open values only need a yes: high score, one passage, second model agrees. Want to go through those first?`;

function stub({ quick = ["a", "b"], assistStatus = 200, runParams = { settings_profile: "Standard climate" } }: { quick?: string[]; assistStatus?: number; runParams?: Record<string, unknown> } = {}) {
  const decisions: Record<string, unknown>[] = [];
  const assists: string[] = [];
  const decided = new Set<string>();
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const path = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url, "http://x").pathname;
    if (path === "/api/me") return json({ user_id: "u1", role: "analyst", name: "Alice" });
    if (path === "/api/runs") return json({ runs: [run(runParams)] });
    if (path === "/api/runs/R/progress") return json({ companies: [] });
    if (path === "/api/argus/flows") return json({ flows: [] });
    if (path === "/api/review/items") return json({ items: ITEMS });
    if (path === "/api/argus/runs/R/assist") {
      assists.push(path);
      if (assistStatus !== 200) return json({ detail: "x" }, assistStatus);
      const left = quick.filter((k) => !decided.has(k));
      return json({ message: message(left.length), template: "t", issues: left.length, actions: [], quick_keys: left });
    }
    const m = /^\/api\/review\/runs\/[^/]+\/items\/([^/]+)\/(context|decision)$/.exec(path);
    if (m?.[2] === "context") return json(context(ITEMS.find((i) => i.item_key === m[1])!));
    if (m?.[2] === "decision") {
      decisions.push(JSON.parse(String(init?.body)));
      decided.add(m[1]);
      return json({ state: "first_done", snapshot_id: "s", second_reasons: [] });
    }
    return json({});
  }));
  return { decisions, assists };
}
const mount = (runId: string | null = "R") => render(<QueryClientProvider client={createQueryClient()}><PanelHost><ArgusReview runId={runId} itemKey={null} /></PanelHost></QueryClientProvider>);
const rows = () => screen.getAllByRole("row").filter((b) => b.classList.contains("rv-row"));
const chosen = () => rows().find((r) => r.getAttribute("aria-current") === "true")!;
// The panel follows the table by one effect: look the button up again on every try.
const ready = async () => await waitFor(() => expect((screen.getByRole("button", { name: "Approve" }) as HTMLButtonElement).disabled).toBe(false));
const note = () => screen.getByLabelText("Note (optional)") as HTMLTextAreaElement;

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

describe("Review keys only in the queue", () => {
  it("AC-38, AC-39: A approves and R rejects with the row focused", async () => {
    const { decisions } = stub();
    mount();
    await ready();
    fireEvent.keyDown(chosen(), { key: "a" });
    await waitFor(() => expect(decisions).toHaveLength(1));
    expect(decisions[0]).toMatchObject({ decision: "approve", reason_code: "confirmed" });
    await waitFor(() => expect(within(chosen()).getByText("Field b")).toBeTruthy());
    await ready();
    fireEvent.keyDown(chosen(), { key: "r" });
    await waitFor(() => expect(decisions).toHaveLength(2));
    expect(decisions[1]).toMatchObject({ decision: "reject", reason_code: "other" });
  });

  it("AC-40: E opens Override, confirm sends the correction", async () => {
    const { decisions } = stub();
    mount();
    await ready();
    fireEvent.keyDown(chosen(), { key: "e" });
    fireEvent.change(await screen.findByLabelText("Corrected value"), { target: { value: "61.0" } });
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(decisions).toHaveLength(1));
    expect(decisions[0]).toMatchObject({ decision: "correct", corrected_value: { value: "61.0" } });
  });

  it("AC-41, AC-55: J and K, or the arrows, move the choice and the new row takes focus", async () => {
    stub();
    mount();
    await ready();
    fireEvent.keyDown(chosen(), { key: "j" });
    expect(within(chosen()).getByText("Field b")).toBeTruthy();
    await waitFor(() => expect(document.activeElement).toBe(chosen()));
    fireEvent.keyDown(chosen(), { key: "k" });
    expect(within(chosen()).getByText("Field a")).toBeTruthy();
    await waitFor(() => expect(document.activeElement).toBe(chosen()));
    fireEvent.keyDown(chosen(), { key: "ArrowDown" });
    expect(within(chosen()).getByText("Field b")).toBeTruthy();
  });

  it("AC-42: keys on the pills, and anywhere outside the queue, do nothing", async () => {
    const { decisions } = stub();
    mount();
    await ready();
    const pill = screen.getByRole("button", { name: /^Needs you/ });
    pill.focus();
    for (const key of ["a", "r", "e", "j"]) {
      fireEvent.keyDown(pill, { key });
      fireEvent.keyDown(document, { key });
      fireEvent.keyDown(document.body, { key });
    }
    expect(decisions).toHaveLength(0);
    expect(within(chosen()).getByText("Field a")).toBeTruthy();
    expect(screen.queryByLabelText("Corrected value")).toBeNull();
  });

  it("AC-43: O no longer opens Override", async () => {
    const { decisions } = stub();
    mount();
    await ready();
    fireEvent.keyDown(chosen(), { key: "o" });
    expect(screen.queryByLabelText("Corrected value")).toBeNull();
    expect(decisions).toHaveLength(0);
  });

  it("on load the chosen row takes focus", async () => {
    stub();
    mount();
    await ready();
    await waitFor(() => expect(document.activeElement).toBe(chosen()));
  });
});

describe("Review decision note", () => {
  it("AC-44: a key typed into the note decides nothing", async () => {
    const { decisions } = stub();
    mount();
    await ready();
    note().focus();
    fireEvent.change(note(), { target: { value: "see p. 12" } });
    fireEvent.keyDown(note(), { key: "a" });
    expect(decisions).toHaveLength(0);
  });

  it("AC-45: the note travels as the comment; the next row is chosen, focused, with an empty note", async () => {
    const { decisions } = stub();
    mount();
    await ready();
    fireEvent.change(note(), { target: { value: "  see p. 12 " } });
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(decisions).toHaveLength(1));
    expect(decisions[0]).toMatchObject({ comment: "see p. 12" });
    await waitFor(() => expect(within(chosen()).getByText("Field b")).toBeTruthy());
    await waitFor(() => expect(document.activeElement).toBe(chosen()));
    expect(note().value).toBe("");
  });

  it("AC-46: an empty note sends comment null; the note holds at most 1000 characters; choosing another row empties it", async () => {
    const { decisions } = stub();
    mount();
    await ready();
    expect(note().maxLength).toBe(1000);
    fireEvent.change(note(), { target: { value: "draft" } });
    fireEvent.click(rows()[1]);
    expect(note().value).toBe("");
    await ready();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(decisions).toHaveLength(1));
    expect(decisions[0]).toMatchObject({ comment: null });
  });
});

describe("Review note and focus follow the chosen row", () => {
  it("a note empties when the table changes under the choice (Show the 2), not only on a click", async () => {
    const { decisions } = stub({ quick: ["a", "b"] });
    mount();
    await screen.findByRole("button", { name: "Show the 2" });
    fireEvent.click(rows()[2]);
    await ready();
    fireEvent.change(note(), { target: { value: "meant for Co c" } });
    fireEvent.click(screen.getByRole("button", { name: "Show the 2" }));
    expect(within(chosen()).getByText("Field a")).toBeTruthy();
    await waitFor(() => expect(note().value).toBe(""));
    await ready();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(decisions).toHaveLength(1));
    expect(decisions[0]).toMatchObject({ comment: null });
  });

  it("J on the last row moves nothing and leaves a later table change from taking focus", async () => {
    stub({ quick: ["a", "b"] });
    mount();
    await screen.findByRole("button", { name: "Show the 2" });
    fireEvent.click(rows()[2]);
    fireEvent.keyDown(chosen(), { key: "j" });
    const show = screen.getByRole("button", { name: "Show the 2" });
    show.focus();
    fireEvent.click(show);
    expect(document.activeElement).toBe(show);
  });
});

describe("Review Ask card", () => {
  it("AC-47, AC-48: the card shows the sentence; Show the 2 narrows the table, Show all undoes it", async () => {
    stub();
    mount();
    const card = await screen.findByRole("region", { name: "Ask ARP" });
    expect(card.textContent).toContain(message(2));
    expect(card.closest("aside")).toBeTruthy(); // in the panel, not above the pills
    expect(rows()).toHaveLength(3);
    fireEvent.click(within(card).getByRole("button", { name: "Show the 2" }));
    expect(rows()).toHaveLength(2);
    fireEvent.click(within(card).getByRole("button", { name: "Show all" }));
    expect(rows()).toHaveLength(3);
  });

  it("the filter stays on when a pill is chosen", async () => {
    stub();
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Show the 2" }));
    fireEvent.click(screen.getByRole("button", { name: /^Needs you/ }));
    expect(rows()).toHaveLength(2);
  });

  it("context-panel AC-19b: Ask about these results opens the panel's Ask tab with the run as context", async () => {
    stub();
    const about = vi.fn();
    render(<QueryClientProvider client={createQueryClient()}><PanelHost about={about}><ArgusReview runId="R" itemKey={null} /></PanelHost></QueryClientProvider>);
    fireEvent.click(await screen.findByRole("button", { name: "Ask about these results" }));
    expect(about).toHaveBeenCalledWith({ workspace: "argus", run_id: "R" }, "About these 2 open values of R: ");
  });

  it("AC-50: without a run id there is no card and no assist request", async () => {
    const { assists } = stub();
    mount(null);
    await waitFor(() => expect(rows().length).toBeGreaterThan(0));
    expect(screen.queryByRole("region", { name: "Ask ARP" })).toBeNull();
    expect(assists).toHaveLength(0);
  });

  it("AC-51: a decision asks again; the card and its button follow the new answer", async () => {
    const { decisions, assists } = stub();
    mount();
    await screen.findByRole("button", { name: "Show the 2" });
    await ready();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(decisions).toHaveLength(1));
    expect(await screen.findByRole("button", { name: "Show the 1" })).toBeTruthy();
    expect(screen.getByRole("region", { name: "Ask ARP" }).textContent).toContain(message(1));
    expect(assists).toHaveLength(2);
  });

  it("no card, and no filter, when the call fails or nothing is quick", async () => {
    stub({ assistStatus: 500 });
    mount();
    await waitFor(() => expect(rows()).toHaveLength(3));
    expect(screen.queryByRole("region", { name: "Ask ARP" })).toBeNull();
    cleanup();
    stub({ quick: [] });
    mount();
    await waitFor(() => expect(rows()).toHaveLength(3));
    expect(screen.queryByRole("region", { name: "Ask ARP" })).toBeNull();
  });
});

const atWidth = (w: number) => vi.stubGlobal("matchMedia", (q: string) => {
  const min = /min-width: (\d+)px/.exec(q); const max = /max-width: (\d+)px/.exec(q);
  return { matches: (min ? w >= +min[1] : true) && (max ? w <= +max[1] : true), media: q, addEventListener: () => undefined, removeEventListener: () => undefined, addListener: () => undefined, removeListener: () => undefined };
});

describe("the panel on Review (spec research-workbench, slice 5; Steffen 2026-12-20: on load only from 1101 px)", () => {
  it("from 1101 px it opens with the first row, once, and on a click on another row", async () => {
    atWidth(1440);
    stub();
    const show = vi.fn();
    render(<QueryClientProvider client={createQueryClient()}><PanelHost show={show}><ArgusReview runId="R" itemKey={null} /></PanelHost></QueryClientProvider>);
    await waitFor(() => expect(rows()).toHaveLength(3));
    await waitFor(() => expect(show).toHaveBeenCalledTimes(1)); // once, with the first row chosen
    fireEvent.click(rows()[2]);
    expect(show).toHaveBeenCalledTimes(2);
  });

  it("below 1101 px it starts closed and opens on a click on a row", async () => {
    atWidth(1000);
    stub();
    const show = vi.fn();
    render(<QueryClientProvider client={createQueryClient()}><PanelHost show={show}><ArgusReview runId="R" itemKey={null} /></PanelHost></QueryClientProvider>);
    await waitFor(() => expect(rows()).toHaveLength(3));
    expect(show).not.toHaveBeenCalled();
    fireEvent.click(rows()[2]);
    expect(show).toHaveBeenCalledTimes(1);
  });
});
