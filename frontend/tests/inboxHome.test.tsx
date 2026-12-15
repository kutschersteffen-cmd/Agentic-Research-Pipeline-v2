// Home and Inbox (spec research-workbench, slice 2): AC-10 to AC-20, AC-71, AC-72.
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { HomePage } from "../src/pages/Home";
import { Inbox } from "../src/pages/Inbox";
import { PanelSelectionContext, PanelShowContext, type PanelSelection } from "../src/lib/contextPanel";
import { age, greeting, inboxRows, openValues } from "../src/lib/inbox";
import { redirectHash } from "../src/lib/nav";
import { createQueryClient } from "../src/lib/queryClient";
import type { RatingSummary } from "../src/lib/ratingBoard";
import type { ReviewItem, RunManifest } from "../src/types";

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
const run = (run_id: string, created_at: string, o: Record<string, unknown> = {}) =>
  ({ run_id, run_type: "extraction", status: "completed", created_at, updated_at: created_at, params: {}, company_count: 4, completed_count: 1, failed_count: 0, review_count: 0, input_tokens: 0, output_tokens: 0, estimated_cost_usd: 0, ...o }) as unknown as RunManifest;
const item = (n: number, o: Partial<ReviewItem> = {}): ReviewItem => ({ run_id: "R1", run_type: "extraction", kind: "sector_code", item_key: `k${n}`, state: "pending", escalated: false, high_risk: false, decision: null, payload: { name: `Co ${n}`, reason_codes: ["low_confidence"] }, ...o });
const rating = (draft: boolean): RatingSummary => ({ id: "rt1", name: "Transition rating", version: 1, status: "draft", versions: [{ version: 1, status: draft ? "draft" : "ratified", definition: {}, created_by: null, ratified_by: null }] });

const RUNS = [run("R1", "2026-12-12T08:00:00Z"), run("F1", "2026-12-13T08:00:00Z", { status: "failed", error: "model down" }), run("G1", "2026-12-14T08:00:00Z", { status: "running" }), run("G2", "2026-12-14T09:00:00Z", { status: "running" })];
// Two sector codes, one value (Argus Review), one draft rating; StewardIQ's review queue is empty.
const ITEMS = [item(1), item(2), item(3, { kind: "value", payload: { name: "Co 3", field: { value: "5" } } })];

let posted: { url: string; body: Record<string, unknown> }[] = [];
let ratified: string[] = [];
function stub(o: { fail?: string; items?: ReviewItem[]; ratings?: RatingSummary[]; runs?: RunManifest[]; queue?: unknown[]; afterDecision?: ReviewItem[] } = {}) {
  posted = [];
  ratified = [];
  let items = o.items ?? ITEMS;
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: false, media: q, addEventListener: () => {}, removeEventListener: () => {} }));
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url, "http://x");
    if (url.pathname === o.fail) return new Response("Unavailable", { status: 503 });
    if (url.pathname === "/api/me") return json({ user_id: "u1", role: "analyst", name: "Alice" });
    if (url.pathname === "/api/runs") return json({ runs: o.runs ?? RUNS });
    if (url.pathname === "/api/review/items") return json({ items });
    if (url.pathname === "/api/ratings") return json(o.ratings ?? [rating(true)]);
    if (url.pathname.endsWith("/ratify")) { ratified.push(url.pathname); return json({}); }
    if (url.pathname === "/api/stewardship/review-queue") return json({ items: o.queue ?? [], ballots: 0 });
    if (url.pathname.endsWith("/context")) return json({ item: {}, field_definition: null, value: null, evidence: [], documents: [], failed_checks: [], route_reasons: [], decisions: [], blind: false, state: "pending", escalated: false, etag: "E1" });
    if (url.pathname.endsWith("/decision")) {
      posted.push({ url: url.pathname, body: JSON.parse(String(init?.body)) });
      items = o.afterDecision ?? items.filter((i) => !url.pathname.includes(`/${i.item_key}/`));
      return json({ state: "final", snapshot_id: "s", second_reasons: [] });
    }
    return json({});
  }));
}

const home = () => render(<QueryClientProvider client={createQueryClient()}><HomePage /></QueryClientProvider>);
function Harness({ search = "", onShow }: { search?: string; onShow?: () => void }) {
  const [sel, setSel] = useState<PanelSelection | null>(null);
  const [queries] = useState(createQueryClient);
  return (
    <QueryClientProvider client={queries}>
      <PanelSelectionContext.Provider value={setSel}>
        <PanelShowContext.Provider value={() => onShow?.()}>
          <Inbox search={search} />
        </PanelShowContext.Provider>
        <aside className="ctx-panel">{sel?.actions}</aside>
      </PanelSelectionContext.Provider>
    </QueryClientProvider>
  );
}
const bodyRows = () => [...document.querySelectorAll("tbody tr")];

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 11, 14, 21, 0)); // 21:00 local, 14 December
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("Home (AC-10 to AC-13)", () => {
  it("greets by the hour and lists every decision once, then the workspaces and the running runs (AC-10)", async () => {
    stub();
    home();
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Good evening");
    await waitFor(() => expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual(["Needs your decision 5", "Workspaces", "Running now 2"]));
    const [decisions, running] = [...document.querySelectorAll("table")];
    const rows = within(decisions).getAllByRole("row").slice(1).map((r) => [...r.children].map((c) => c.textContent));
    expect(rows.map((r) => r[0])).toEqual(["Classification", "Classification", "Rating", "Values", "Failed run"]);
    expect(rows[3][1]).toBe("Argus Review: 1 extracted value");
    expect([rows[4][1], ...rows[4].slice(2, 4)]).toEqual([expect.stringMatching(/^Argus View: /), "—", "model down"]);
    expect(rows[4][4]).toBe("1 d");
    expect(within(running).getAllByRole("row")).toHaveLength(3);
  });

  it("has no start buttons, intro or coverage lists, and names each workspace once outside tables (AC-11, AC-12)", async () => {
    stub();
    home();
    await screen.findByText("Running now");
    const hubs = document.querySelector(".hubs")!;
    expect(hubs.querySelectorAll("button")).toHaveLength(0);
    expect(hubs.querySelectorAll("a")).toHaveLength(5);
    expect(document.querySelector(".welcome")).toBeNull();
    for (const t of ["My coverage", "Themes I follow", "My portfolios"]) expect(screen.queryByText(t)).toBeNull();
    const outside = document.querySelector(".home")!.cloneNode(true) as HTMLElement;
    outside.querySelectorAll("table").forEach((t) => t.remove());
    for (const name of ["Argus View", "Theme Lab", "StewardIQ", "Design Studio", "Data Hub"]) expect(outside.textContent!.split(name)).toHaveLength(2);
    expect(within(hubs as HTMLElement).getByRole("link", { name: /Design Studio/ }).getAttribute("href")).toBe("#/transitionIntel");
  });

  it("says Nothing running. with no table when no run runs (AC-13)", async () => {
    stub({ runs: [RUNS[0]] });
    home();
    expect(await screen.findByText("Nothing running.")).toBeTruthy();
    expect(document.querySelectorAll("table")).toHaveLength(1);
  });

  it("says Nothing needs you. when no row waits, and shows StewardIQ's second-person items", async () => {
    stub({ items: [], ratings: [], runs: [], queue: [] });
    home();
    expect(await screen.findByText("Nothing needs you.")).toBeTruthy();
    cleanup();
    stub({ items: [], ratings: [], runs: [], queue: [{ kind: "triage_item" }, { kind: "triage_item" }] });
    home();
    expect((await screen.findByRole("link", { name: "StewardIQ Review: 2 items for a second person" })).getAttribute("href")).toBe("#/stewardship/review");
  });
});

describe("Inbox (AC-14 to AC-18, AC-71, AC-72)", () => {
  it("lists classification and rating rows (not the value), chooses row 1 and offers Approve, Override and Reject (AC-14)", async () => {
    stub();
    render(<Harness />);
    await waitFor(() => expect(bodyRows()).toHaveLength(3));
    expect(bodyRows()[0].getAttribute("aria-selected")).toBe("true");
    expect(bodyRows().map((r) => r.children[0].textContent)).toEqual(["Classification", "Classification", "Rating"]);
    const box = document.querySelector('.ctx-panel [data-box="decision"]')!;
    expect([...box.querySelectorAll("button")].map((b) => b.textContent)).toEqual(["Approve", "Override", "Reject"]);
  });

  it("opens the panel when a row is chosen, so the decision keys work below 1600 px (AC-14)", async () => {
    stub();
    const show = vi.fn();
    render(<Harness onShow={show} />);
    await waitFor(() => expect(bodyRows()).toHaveLength(3));
    expect(show).toHaveBeenCalledTimes(1); // once on load, for the row chosen for the person
    fireEvent.click(bodyRows()[2]);
    expect(show).toHaveBeenCalledTimes(2);
    fireEvent.keyDown(document, { key: "k" });
    expect(show).toHaveBeenCalledTimes(3);
  });

  it("filters by chip and Ratify is the decision of a rating (AC-15)", async () => {
    stub();
    render(<Harness />);
    await waitFor(() => expect(bodyRows()).toHaveLength(3));
    fireEvent.click(screen.getByRole("button", { name: "Rating" }));
    expect(bodyRows()).toHaveLength(1);
    expect(bodyRows()[0].children[0].textContent).toBe("Rating");
    expect(within(document.querySelector('.ctx-panel [data-box="decision"]') as HTMLElement).getByRole("button", { name: "Ratify" })).toBeTruthy();
  });

  it("J moves the selection (AC-16)", async () => {
    stub();
    render(<Harness />);
    await waitFor(() => expect(bodyRows()).toHaveLength(3));
    fireEvent.keyDown(document, { key: "j" });
    await waitFor(() => expect(bodyRows().map((r) => r.getAttribute("aria-selected"))).toEqual(["false", "true", "false"]));
  });

  it("A approves with the confirmed reason, the row leaves and the next is chosen (AC-17, AC-18)", async () => {
    stub();
    render(<Harness />);
    await waitFor(() => expect(bodyRows()).toHaveLength(3));
    fireEvent.keyDown(document, { key: "a" });
    await waitFor(() => expect(posted).toHaveLength(1));
    expect(posted[0].url).toBe("/api/review/runs/R1/items/k1/decision");
    expect(posted[0].body).toMatchObject({ decision: "approve", reason_code: "confirmed", context_etag: "E1" });
    await waitFor(() => expect(bodyRows()).toHaveLength(2));
    expect(bodyRows()[0].getAttribute("aria-selected")).toBe("true");
    expect(bodyRows()[0].textContent).toContain("Co 2");
  });

  it("R rejects, and Ratify sends the ratify call (AC-72, AC-71)", async () => {
    stub();
    render(<Harness />);
    await waitFor(() => expect(bodyRows()).toHaveLength(3));
    fireEvent.keyDown(document, { key: "r" });
    await waitFor(() => expect(posted).toHaveLength(1));
    expect(posted[0].body.decision).toBe("reject");
    cleanup();
    stub();
    render(<Harness />);
    await waitFor(() => expect(bodyRows()).toHaveLength(3));
    fireEvent.click(screen.getByRole("button", { name: "Rating" }));
    fireEvent.click(await screen.findByRole("button", { name: "Ratify" }));
    await waitFor(() => expect(ratified).toEqual(["/api/ratings/rt1/versions/1/ratify"]));
  });

  it("offers only the decisions the kind allows: no Override on a held document", async () => {
    stub({ items: [item(1, { kind: "quarantined_document" })], ratings: [] });
    render(<Harness />);
    await waitFor(() => expect(bodyRows()).toHaveLength(1));
    const box = document.querySelector('.ctx-panel [data-box="decision"]')!;
    expect([...box.querySelectorAll("button")].map((b) => b.textContent)).toEqual(["Approve", "Reject"]);
  });

  it("opens the row ?item= names", async () => {
    stub();
    render(<Harness search="?item=R1%2Fk2" />);
    await waitFor(() => expect(bodyRows()).toHaveLength(3));
    expect(bodyRows().map((r) => r.getAttribute("aria-selected"))).toEqual(["false", "true", "false"]);
  });
});

describe("the Inbox's rows and times", () => {
  it("leaves values and conflicts to Argus Review and lists a draft rating once", () => {
    const rows = inboxRows([item(1), item(2, { kind: "conflict" }), item(3, { kind: "discovered_document" })], [rating(true), rating(false)], []);
    expect(rows.map((r) => [r.kind, r.item])).toEqual([["Classification", "Sector code"], ["Document", "Found document"], ["Rating", "Transition rating v1"]]);
    expect(openValues([item(1), item(2, { kind: "conflict" }), item(3, { kind: "value" })])).toBe(2);
  });

  it("reads ages and the greeting from the clock", () => {
    const now = new Date(2026, 11, 14, 21, 0);
    expect([age(new Date(2026, 11, 14, 20, 55).toISOString(), now), age(new Date(2026, 11, 14, 18, 0).toISOString(), now), age(new Date(2026, 11, 12, 21, 0).toISOString(), now), age(null, now)]).toEqual(["5 min", "3 h", "2 d", "—"]);
    expect([greeting(new Date(2026, 11, 14, 9)), greeting(new Date(2026, 11, 14, 12)), greeting(new Date(2026, 11, 14, 18))]).toEqual(["Good morning", "Good afternoon", "Good evening"]);
  });
});

describe("the review addresses (AC-19)", () => {
  it("sends #/review and its sub-paths to the Inbox or the run's review", () => {
    expect(["#/review", "#/review/extraction/r1", "#/review/identity/r2", "#/tape", "#/review/theme/r3", "#/review/transition_plan/r4"].map(redirectHash))
      .toEqual(["#/inbox", "#/argus/review/r1", "#/inbox?run=r2", "#/inbox", "#/theme/r3", "#/argus/review/r4"]);
  });
});

it("does not claim a clean queue when the second review request fails", async () => {
  stub({ items: [], runs: [], ratings: [], fail: "/api/stewardship/review-queue" });
  home();
  expect(await screen.findByText(/StewardIQ queue unavailable/)).toBeTruthy();
  expect(screen.queryByText("Nothing needs you.")).toBeNull();
});

it("never substitutes a decision from another run", async () => {
  stub();
  render(<Harness search="?run=absent" />);
  expect(await screen.findByText("No decisions match this filter.")).toBeTruthy();
  expect(screen.queryByText("Co 1")).toBeNull();
});
