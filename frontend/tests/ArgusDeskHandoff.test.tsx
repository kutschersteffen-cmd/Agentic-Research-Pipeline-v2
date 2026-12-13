// Research Desk hand-offs (spec argus-assist-review, slice 3): ?flow= and ?run= fill the scope; "Send to full extraction".
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, useNavigate } from "react-router-dom";
import { DeskStart } from "../src/pages/desk/DeskStart";
import { DeskChat } from "../src/pages/desk/DeskChat";
import { flowScope } from "../src/lib/deskOrigin";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
type Call = { key: string; body: unknown };

function routeFetch(routes: Record<string, (body: unknown) => unknown>) {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
    const u = new URL(url, "http://x");
    const key = `${init.method ?? "GET"} ${u.pathname}`;
    const body = init.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ key, body });
    const hit = Object.entries(routes).find(([k]) => key === k || (k.endsWith("*") && key.startsWith(k.slice(0, -1))));
    if (!hit) return json({ detail: `unrouted ${key}` }, 500);
    const out = hit[1](body);
    return out instanceof Response ? out : json(out);
  }));
  return calls;
}

const company = (id: string, name: string) => ({ company_id: id, name });
const file = (id: string, over: Record<string, unknown> = {}) => ({ company_id: id, state: "kept", duplicate_of: null, ...over });
const flowOf = (companies: unknown[], files: unknown[]) => ({ flow_id: "F", companies, files });
const startRoutes = { "GET /api/desk/chats": () => [], "GET /api/desk/companies": () => ({ items: [], total: 0 }), "GET /api/outputs": () => ({ outputs: [] }) };

beforeEach(() => {
  window.location.hash = "";
  vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const start = (search: string) => render(<MemoryRouter initialEntries={[`/argus/desk${search}`]}><DeskStart /></MemoryRouter>);
const chips = () => [...document.querySelectorAll(".desk-chip")].map((c) => c.textContent?.replace(/\s*[×✕x]$/, "").trim());

describe("the scope an extraction hands over", () => {
  it("keeps the companies with a kept file and counts their documents (AC-31)", () => {
    const { scope, banner } = flowScope(flowOf([company("ACME", "Acme"), company("BETA", "Beta")], [file("ACME"), file("ACME", { duplicate_of: "x" }), file("BETA", { state: "dropped" })]));
    expect(scope.map((s) => s.label)).toEqual(["Acme"]);
    expect(banner).toBe("From an extraction: 1 company with 1 document.");
  });

  it("falls back to every company when none has a kept file (AC-31b)", () => {
    const { scope, banner } = flowScope(flowOf([company("ACME", "Acme"), company("BETA", "Beta")], []));
    expect(scope.map((s) => s.ref)).toEqual(["ACME", "BETA"]);
    expect(banner).toBe("From an extraction: 2 companies with 0 documents.");
  });

  it("stops at the desk's 50 companies", () => {
    const many = Array.from({ length: 60 }, (_, i) => company(`C${i}`, `Company ${i}`));
    expect(flowScope(flowOf(many, [])).scope).toHaveLength(50);
  });
});

describe("#/argus/desk?flow= and ?run=", () => {
  it("shows the extraction's companies and a banner, and the first question saves that scope (AC-31, AC-32)", async () => {
    const calls = routeFetch({
      ...startRoutes,
      "GET /api/argus/flows/F": () => flowOf([company("ACME", "Acme"), company("BETA", "Beta")], [file("ACME")]),
      "POST /api/desk/chats": () => ({ id: 9 }),
      "PUT /api/desk/chats/9/scope": () => ({ scope: [] }),
      "POST /api/desk/chats/9/turns": () => ({ turn_id: 1, chat_id: 9 }),
    });
    start("?flow=F");
    const banner = await screen.findByRole("region", { name: "From an extraction" });
    expect(banner.textContent).toBe("From an extraction: 1 company with 1 document.");
    expect(chips()).toEqual(["Acme"]);
    fireEvent.change(screen.getByRole("textbox", { name: "Ask anything about the companies you pick" }), { target: { value: "What is Acme's capex?" } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    await waitFor(() => expect(window.location.hash).toBe("#/argus/desk/9"));
    expect(calls.find((c) => c.key === "PUT /api/desk/chats/9/scope")?.body).toEqual({ items: [{ kind: "company", ref: "ACME" }] });
  });

  it("says so when the extraction does not exist and leaves the scope empty (AC-33)", async () => {
    routeFetch({ ...startRoutes, "GET /api/argus/flows/NOPE": () => json({ detail: "Extraction not found" }, 404) });
    start("?flow=NOPE");
    expect((await screen.findByRole("alert")).textContent).toBe("That extraction was not found.");
    expect(chips()).toEqual([]);
  });

  it("drops an earlier scope when a later ?flow= is not found while the page stays mounted (AC-33)", async () => {
    routeFetch({ ...startRoutes, "GET /api/argus/flows/NOPE": () => json({ detail: "Extraction not found" }, 404) });
    function Go() {
      const go = useNavigate();
      return <button type="button" onClick={() => go("/argus/desk?flow=NOPE")}>go</button>;
    }
    render(<MemoryRouter initialEntries={["/argus/desk?run=R1234567890"]}><Go /><DeskStart /></MemoryRouter>);
    await waitFor(() => expect(chips()).toEqual(["Run R1234567"]));
    fireEvent.click(screen.getByRole("button", { name: "go" }));
    expect((await screen.findByRole("alert")).textContent).toBe("That extraction was not found.");
    expect(chips()).toEqual([]);
  });

  it("takes a run as one chip with its short id (AC-34)", async () => {
    routeFetch(startRoutes);
    start("?run=R1234567890");
    expect((await screen.findByRole("region", { name: "From an extraction" })).textContent).toBe("From run R1234567: its companies.");
    expect(chips()).toEqual(["Run R1234567"]);
  });
});

describe("Send to full extraction", () => {
  const chat = (status: string) => ({
    "GET /api/desk/chats": () => [], "GET /api/outputs": () => ({ outputs: [] }),
    "GET /api/desk/chats/7": () => ({ id: 7, title: "Capex", created_at: "2026-01-01T00:00:00Z", scope: [], turns: [{ id: 2, question: "Grid capex 2025?", status, mode: "quick", created_at: "2026-01-01T00:00:00Z" }] }),
    "GET /api/desk/turns/2": () => ({ id: 2, chat_id: 7, question: "Grid capex 2025?", mode: "quick", status, error: null, created_at: "2026-01-01T00:00:00Z", stages: [], sources: [],
      answer: status === "done" ? { sentences: [{ n: 1, text: "It was 5.", status: "found", calculation: null, citations: [] }], calculations: [], check: { found: 1, calculated: 0, to_check: 0 } } : null }),
  });
  const drafted = { schema_id: "s", name: "d", fields: [
    { field_id: "f1", name: "Grid capex", description: "d1", data_type: "number", unit: "EUR m" }, { field_id: "f2", name: "Total capex", description: "d2", data_type: "number", unit: null }] };
  const open = () => render(<DeskChat chatId="7" />);

  it("drafts fields from the question, hands them over and opens step 3 (AC-35)", async () => {
    const calls = routeFetch({ ...chat("done"), "POST /api/extraction/schemas/draft": () => drafted, "POST /api/argus/flows/from-desk": () => ({ flow_id: "NEW" }) });
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Send to full extraction" }));
    await waitFor(() => expect(window.location.hash).toBe("#/argus/NEW/3"));
    expect(calls.find((c) => c.key.endsWith("/schemas/draft"))?.body).toEqual({ criteria_text: "Grid capex 2025?" });
    const handed = calls.find((c) => c.key === "POST /api/argus/flows/from-desk")?.body as { chat_id: number; fields: { name: string; type: string; unit: string | null }[] };
    expect(handed.chat_id).toBe(7);
    expect(handed.fields.map((f) => [f.name, f.type, f.unit])).toEqual([["Grid capex", "number", "EUR m"], ["Total capex", "number", null]]);
  });

  it("says so in words when no field could be drafted, without calling the server (AC-37)", async () => {
    const calls = routeFetch({ ...chat("done"), "POST /api/extraction/schemas/draft": () => ({ ...drafted, fields: [] }) });
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Send to full extraction" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Could not send to extraction: no fields could be drafted from this question.");
    expect(calls.some((c) => c.key === "POST /api/argus/flows/from-desk")).toBe(false);
  });

  it("is not offered while the question is still running (AC-36)", async () => {
    routeFetch({ ...chat("running"), "GET /api/desk/turns/2/events": () => new Response("", { status: 200 }) });
    open();
    await screen.findByRole("region", { name: "Ask ARP" });
    expect(screen.queryByRole("button", { name: "Send to full extraction" })).toBeNull();
  });

  it("shows the server's reason and stays on the chat when the hand-over fails (AC-37)", async () => {
    routeFetch({ ...chat("done"), "POST /api/extraction/schemas/draft": () => drafted,
      "POST /api/argus/flows/from-desk": () => json({ detail: "Universe file must be a saved universe." }, 400) });
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Send to full extraction" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Could not send to extraction: Universe file must be a saved universe.");
    expect(window.location.hash).toBe("");
  });
});
