// A company analysis in the chat (spec analyst-assignment): its state stands first, on the page, in the file and in the copy.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { renderWithQuery as render } from "./withQuery";
import { AgentScreen } from "./AgentScreen";
import { turn } from "./agentTurn";

const DECIDED = { decided_by: "ada", decided_at: "2026-12-28T10:00:00Z", decision_note: "Add the risks." };
let work: Record<string, unknown>;
let more: Record<string, unknown>;
let sent: Record<string, unknown>[];
const writeText = vi.fn();

beforeEach(() => {
  sent = [];
  more = {};
  writeText.mockReset().mockResolvedValue(undefined);
  vi.stubGlobal("navigator", { clipboard: { writeText } });
  vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  window.HTMLElement.prototype.scrollTo = vi.fn();
  URL.createObjectURL = vi.fn(() => "blob:x");
  URL.revokeObjectURL = vi.fn();
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const path = new URL(input instanceof Request ? input.url : String(input), "http://x").pathname;
    if (path.startsWith("/api/agent/turns/export/")) {
      sent.push(JSON.parse(String(init.body)) as Record<string, unknown>);
      return new Response("file");
    }
    const body = path === "/api/agent/turn-threads/t1" ? [turn({ turn_id: "u1", thread_id: "t1", route: "assignment", question: "Analyse Microsoft", narrative: "Microsoft sells software.", assignment: work, ...more } as never)] : [];
    return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
  }));
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

it.each([
  ["to_approve", /^Draft, not approved\. An approver decides in the Inbox\.$/, "Draft, not approved."],
  ["approved", /^Approved by ada on 28 December 2026\.$/, "Approved by ada on 2026-12-28."],
  ["sent_back", /^Sent back by ada on 28 December 2026: Add the risks\. ARP wrote a new version below\.$/, "Draft, not approved."],
])("an analysis that is %s says so first", async (state, onPage, copied) => {
  work = { state, ...(state === "to_approve" ? {} : DECIDED) };
  render(<AgentScreen initial={{ kind: "chat", id: "t1" }} />);
  await screen.findByText("Microsoft sells software.");
  expect(screen.getByText((_, el) => el?.tagName === "P" && onPage.test(el.textContent ?? ""))).toBeTruthy();

  fireEvent.click(screen.getByRole("button", { name: "Export" }));
  fireEvent.click(await screen.findByRole("menuitem", { name: "Copy the text" }));
  await waitFor(() => expect(writeText).toHaveBeenCalledTimes(1));
  expect(writeText.mock.calls[0][0]).toContain(`${copied}\n\nMicrosoft sells software.`);

  fireEvent.click(await screen.findByRole("button", { name: "Copied" }));
  fireEvent.click(await screen.findByRole("menuitem", { name: "Word" }));
  await waitFor(() => expect(sent).toHaveLength(1));
  expect(sent[0]).toMatchObject({ assignment: { state } });
});

it("an analysis says which figures ARP left out and opens the data it read", async () => {
  work = { state: "to_approve" };
  more = {
    narrative_unverified: ["99"],
    evidence: [{ kind: "read", capability: "query_companies", title: "Company data", citations: [] }],
  };
  render(<AgentScreen initial={{ kind: "chat", id: "t1" }} />);
  expect(await screen.findByText(/^ARP left out the sentences with these figures, because the sources they name do not hold them: 99\.$/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Show the data read" }));
  expect(await screen.findByRole("tabpanel", { name: "Sources" })).toBeTruthy();
});

it("a file gets the reads as they are, and a German copy speaks German", async () => {
  work = { state: "to_approve", language: "German" };
  const companies = { columns: [{ key: "Revenue, USD million", unit: "USD million" }], rows: [{ company_id: "m", company: "Microsoft", "Revenue, USD million": 5, period_end: "2025-06-30" }] };
  more = { narrative_unverified: [7.5, 99], capability: "query_companies", result: companies, earlier_reads: [{ capability: "query_companies", result: companies }] };
  const write = vi.fn().mockResolvedValue(undefined);
  const items: Record<string, Blob>[] = [];
  vi.stubGlobal("navigator", { clipboard: { writeText, write } });
  vi.stubGlobal("ClipboardItem", class { constructor(parts: Record<string, Blob>) { items.push(parts); } });
  render(<AgentScreen initial={{ kind: "chat", id: "t1" }} />);
  fireEvent.click(await screen.findByRole("button", { name: "Export" }));
  fireEvent.click(await screen.findByRole("menuitem", { name: "Copy the text" }));
  await waitFor(() => expect(items).toHaveLength(1));
  expect(await items[0]["text/html"].text()).toMatch(/Weggelassene Zahlen: 7,5; 99.*Entwurf, nicht freigegeben\./s);

  fireEvent.click(await screen.findByRole("button", { name: "Copied" }));
  fireEvent.click(await screen.findByRole("menuitem", { name: "Word" }));
  await waitFor(() => expect(sent).toHaveLength(1));
  expect(sent[0]).toMatchObject({ result: companies, earlier_reads: [{ result: companies }] });
});
