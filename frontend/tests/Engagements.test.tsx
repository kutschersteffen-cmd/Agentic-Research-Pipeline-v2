// The page of the thematic universes (spec stewardiq-stewardos, slice 7), against a stubbed API.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { WithPanel } from "./panelHarness";
import { Engagements } from "../src/features/stewardiq/engagements/Engagements";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const urlOf = (r: RequestInfo | URL) => String(r instanceof Request ? r.url : r);

const PROGRAMMES = [
  { programme_id: "coal", name: "Coal exit", built_in: false, created_by: null, created_at: null, confirmed: 1, proposed: 0 },
  { programme_id: "climate", name: "Climate engagement programme", built_in: true, created_by: null, created_at: null, confirmed: 0, proposed: 1 },
];
const member = (issuer_id: string, company: string, status: string) => ({ issuer_id, company, status });
const DETAIL: Record<string, unknown> = {
  coal: { ...PROGRAMMES[0], members: [member("A", "Alpha", "confirmed"), member("B", "Beta", "confirmed")] },
  climate: { ...PROGRAMMES[1], members: [member("B", "Beta", "proposed"), member("C", "Gamma", "proposed")] },
};

function stub(o: { createFails?: boolean } = {}) {
  const calls: { url: string; method: string; body: string | null }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const req = input instanceof Request ? input : null;
    const url = urlOf(input);
    const method = (req?.method ?? init?.method ?? "GET").toUpperCase();
    calls.push({ url, method, body: req ? await req.clone().text() : ((init?.body as string) ?? null) });
    if (url.includes("/api/me")) return json({ user_id: "u1", name: "Ana", role: "analyst" });
    if (url.includes("/suggestions")) return json({ suggestions: url.includes("/climate/") ? [{ issuer_id: "S1", company: "Sugg Corp", issues: [{ issue_id: "x", fir_theme: "climate_mitigation" }] }] : [] });
    if (url.includes("/confirm")) return json({ confirmed: 1 });
    if (url.includes("/members")) return json(DETAIL.climate);
    const one = /\/programmes\/([a-z_]+)$/.exec(url);
    if (one && method === "GET") return json(DETAIL[one[1]]);
    if (url.endsWith("/programmes") && method === "POST") return o.createFails ? json({ detail: "A programme named Coal exit exists" }, 422) : json({ ...PROGRAMMES[0], programme_id: "new", name: "New one" });
    if (url.endsWith("/programmes")) return json({ programmes: PROGRAMMES });
    return json({});
  }));
  return calls;
}

function show(sub: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><WithPanel><Engagements sub={sub} /></WithPanel></QueryClientProvider>);
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Engagements: thematic universes", () => {
  it("merges the ticked universes as a union or an intersection (AC-91)", async () => {
    stub();
    show("universes");
    expect(await screen.findByText("Saved universes (2)")).toBeTruthy();
    expect(screen.getByText("1 confirmed, 0 proposed")).toBeTruthy();
    fireEvent.click(screen.getByRole("checkbox", { name: "Coal exit" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Climate engagement programme" }));
    expect(await screen.findByText("Merged set (3)")).toBeTruthy();
    const merged = within(screen.getByText("Merged set (3)").closest("section")!);
    expect(merged.getByText("Coal exit, Climate engagement programme")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Intersection" }));
    expect(await screen.findByText("Merged set (1)")).toBeTruthy();
  });

  it("saves a universe and shows the route's refusal under the field (AC-90)", async () => {
    stub({ createFails: true });
    show("universes");
    fireEvent.change(await screen.findByLabelText("Universe name"), { target: { value: "Coal exit" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("A programme named Coal exit exists")).toBeTruthy();
  });

  it("selects a universe, proposes a suggestion and confirms (AC-95)", async () => {
    const calls = stub();
    show("universes");
    fireEvent.click(await screen.findByRole("button", { name: /Climate engagement programme/ }));
    fireEvent.click(await screen.findByRole("checkbox", { name: "Sugg Corp" }));
    fireEvent.click(screen.getByRole("button", { name: "Propose" }));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/climate/members") && c.method === "POST")).toBe(true));
    expect(JSON.parse(calls.find((c) => c.url.endsWith("/climate/members"))!.body!)).toEqual({ add: ["S1"] });
    fireEvent.click(screen.getByRole("button", { name: "Confirm proposed" }));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/climate/confirm"))).toBe(true));
  });
});
