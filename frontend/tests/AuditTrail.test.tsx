// The audit trail of an answer in the app (spec agent-audit-trail).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { renderWithQuery as render } from "./withQuery";
import { AuditTrailView } from "../src/features/agent/AuditTrailView";
import { ChatView } from "../src/features/agent/ChatView";
import type { AskChatState } from "../src/lib/useAskChat";
import { turn } from "./agentTurn";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const figure = (over = {}) => ({ label: "Votes", shown: 5, again: 5, agrees: true, how: "number of rows", ...over });
const view = (over = {}, trail = {}) => ({
  unchanged: true, later: [], ...over,
  trail: {
    turn_id: "u1", question: "How did we vote at Apple?", language: "en", asked_by: "ana", asked_at: "2026-12-28T10:00:00+00:00", complete: true, number: 7, previous: null, checksum: "abc",
    versions: [{ label: "ARP", value: "0.1.0" }], numbers: [{ number: "5", sentence: "5 votes", found: "Step 2, Votes" }, { number: "9", sentence: "9 more", found: null }],
    steps: [{ title: "The question", text: "What ARP was asked.", by: "person", status: "done", inputs: [{ label: "Question", value: "How did we vote at Apple?" }] },
      { title: "Read the votes", text: "Counted.", by: "database", status: "done", seconds: 0.4, call: { capability: "query_votes", args: {} },
        tables: [{ title: "Values used", columns: ["Company", "Votes"], rows: Array.from({ length: 250 }, (_, i) => [`C${i}`, 1]), total_rows: 250, figures: [figure()], formulas: [] }] }],
    ...trail,
  },
});

let served: unknown;
let again: unknown;
beforeEach(() => {
  served = view();
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const url = input instanceof Request ? input.url : String(input);
    return url.endsWith("/audit/repeat") ? json(again) : json(served);
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const opened = async () => { render(<AuditTrailView turn="u1" onBack={() => undefined} />); await screen.findByRole("heading", { name: "How did we vote at Apple?" }); };

describe("the audit trail in the app", () => {
  it("shows who worked in each step, the figures calculated again, the values and where each number stands", async () => {
    await opened();
    expect(screen.getByText("Record 7. Unchanged since it was stored.")).toBeTruthy();
    expect(screen.getByText("Stored data and fixed arithmetic · 0.4 s")).toBeTruthy();
    expect(within(screen.getByRole("region", { name: "Figures calculated again" })).getAllByRole("cell").map((c) => c.textContent)).toEqual(["Votes", "5", "5", "number of rows", "Yes"]);
    expect(within(screen.getByRole("region", { name: "Values used" })).getAllByRole("row")).toHaveLength(201);
    expect(screen.getByText("The first 200 of 250 rows. The Excel file has all.")).toBeTruthy();
    expect(within(screen.getByRole("region", { name: "Numbers of the answer" })).getByText("Not matched, please look")).toBeTruthy();
    expect(screen.getByText("This is the first record")).toBeTruthy();
  });

  it("warns when the record was changed or a figure does not agree", async () => {
    const wrong = view({ unchanged: false });
    wrong.trail.steps[1].tables![0].figures = [figure({ again: 4, agrees: false })];
    served = wrong;
    await opened();
    expect(screen.getByRole("alert").textContent).toBe("Record 7 was changed after it was stored. Do not rely on it.");
    expect(screen.getByText(/^1 figure does not agree with the values below/)).toBeTruthy();
  });

  it("tells a missing record apart from an answer older than the records", async () => {
    served = view({ unchanged: null, missing: true }, { complete: false, number: null });
    await opened();
    expect(screen.getByRole("alert").textContent).toMatch(/^The audit trail of this answer is missing\./);
    expect(screen.queryByText(/from before ARP stored audit trails/)).toBeNull();
    cleanup();
    served = view({ unchanged: null, missing: false }, { complete: false, number: null });
    await opened();
    expect(screen.getByText(/^This answer is from before ARP stored audit trails\./)).toBeTruthy();
  });

  it("runs the reads again and shows only what changed", async () => {
    again = { at: "2026-12-29T10:00:00+00:00", steps: [{ step: 2, title: "Read the votes", same: false, rows_then: 250, rows_now: 251, changed: [{ label: "Votes", then: 5, now: 6 }] }] };
    await opened();
    fireEvent.click(screen.getByRole("button", { name: /Run again on today/ }));
    await waitFor(() => expect(screen.getByRole("region", { name: "Figures that changed" })).toBeTruthy());
    expect(screen.getByText(/250 rows then, 251 now\./)).toBeTruthy();
  });

  it("offers every file", async () => {
    await opened();
    fireEvent.click(screen.getByRole("button", { name: "Export" }));
    expect(screen.getAllByRole("menuitem").map((i) => i.textContent)).toEqual(["Excel, with formulas", "Word", "PDF", "Markdown", "Text", "JSON"]);
  });

  it("is one link below every settled answer", () => {
    const open = vi.fn();
    const chat = { turns: [turn(), turn({ turn_id: "u2", status: "failed", error: "No data", result: null }), turn({ turn_id: "u3", status: "running", result: null })], asking: null, error: null, streamReads: [], putTurn: () => undefined } as unknown as AskChatState;
    render(<ChatView chat={chat} onAudit={open} {...({} as object)} />);
    const links = screen.getAllByRole("button", { name: "Audit trail" });
    expect(links).toHaveLength(2);
    fireEvent.click(links[1]);
    expect(open).toHaveBeenCalledWith("u2");
  });
});
