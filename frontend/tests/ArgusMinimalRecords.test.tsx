import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { RunHistory } from "../src/pages/RunHistory";
import { ArgusInspector } from "../src/pages/ArgusInspector";
import { ArgusView } from "../src/pages/ArgusView";
import { createQueryClient } from "../src/lib/queryClient";
import { PanelHost } from "./PanelHost";
const json = (b: unknown) => new Response(JSON.stringify(b), { headers: { "Content-Type": "application/json" } });
const mount = (ui: React.ReactElement) => render(<QueryClientProvider client={createQueryClient()}><MemoryRouter><PanelHost>{ui}</PanelHost></MemoryRouter></QueryClientProvider>);
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const runs = [{ run_id: "rA", run_type: "extraction", status: "running" }, ...Array.from({ length: 13 }, (_, i) => ({ run_id: `r${i}`, run_type: "extraction", status: "completed" }))];
const route = (table: Record<string, unknown>) => vi.stubGlobal("fetch", vi.fn(async (i: RequestInfo | URL) => { const u = new URL(typeof i === "string" ? i : i instanceof URL ? i.toString() : i.url, "http://x"); return json(u.pathname in table ? table[u.pathname] : {}); }));

// The e2e stand-ins carry only the fields a screen needs; the pages must not break on a record with fewer fields than the API sends.
describe("records with the fewest fields", () => {
  it("the inspector lists calls without a time and shows a call with only a prompt and an answer", async () => {
    route({ "/api/runs": { runs: [] }, "/api/runs/rA/calls": [1, 2, 3, 4].map((id) => ({ call_id: id, stage: "extract", company_id: "c1", field_id: `f${id}` })), "/api/model-calls/2": { call_id: 2, prompt: "P2", answer: { v: 2 } } });
    mount(<ArgusInspector runId="rA" companyId={null} fieldId={null} />);
    const steps = await screen.findAllByRole("button", { name: /Extract/ });
    expect(steps).toHaveLength(4);
    fireEvent.click(steps[1]);
    const tab = await screen.findByRole("tabpanel", { name: "Step" });
    await waitFor(() => expect(tab.textContent).toMatch(/P2[\s\S]*"v": 2/));
  });

  it("Run History lists them and opens the chosen one", async () => {
    vi.stubGlobal("fetch", vi.fn(async (i: RequestInfo | URL) => { const u = new URL(typeof i === "string" ? i : i instanceof URL ? i.toString() : i.url, "http://x"); return u.pathname === "/api/runs" ? json({ runs }) : json({}); }));
    mount(<RunHistory search="?run=rA" />);
    await screen.findByRole("tabpanel", { name: "Run" });
    expect(screen.getAllByRole("row")).toHaveLength(15);
  });
  it("Argus View lists them", async () => {
    vi.stubGlobal("fetch", vi.fn(async (i: RequestInfo | URL) => { const u = new URL(typeof i === "string" ? i : i instanceof URL ? i.toString() : i.url, "http://x"); return u.pathname === "/api/runs" ? json({ runs }) : json({}); }));
    mount(<ArgusView search="" />);
    await screen.findByRole("tabpanel", { name: "Run" });
  });
});
