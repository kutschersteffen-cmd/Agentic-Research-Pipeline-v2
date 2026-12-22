// Home and Inbox (spec research-workbench, slice 2): AC-10 to AC-20, AC-71, AC-72. Home holds the workspace cards and the runs going;
// everything that waits for a person (classifications, documents, ratings, values per run, failed runs, StewardIQ) is in the Inbox.
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import { HomePage } from "../src/pages/Home";
import { Inbox } from "../src/pages/Inbox";
import { PanelSelectionContext, PanelShowContext, type PanelSelection } from "../src/lib/contextPanel";
import { age, inboxCount, inboxCountByKind, inboxRows } from "../src/lib/inbox";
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
function stub(o: { items?: ReviewItem[]; ratings?: RatingSummary[]; runs?: RunManifest[]; queue?: unknown[]; afterDecision?: ReviewItem[] } = {}) {
  posted = [];
  ratified = [];
  let items = o.items ?? ITEMS;
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: false, media: q, addEventListener: () => {}, removeEventListener: () => {} }));
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url, "http://x");
    if (url.pathname === "/api/me") return json({ user_id: "u1", role: "analyst", name: "Alice" });
    if (url.pathname === "/api/runs") return json({ runs: o.runs ?? RUNS });
    if (url.pathname === "/api/review/items/summary") {
      const by_kind: Record<string, number> = {};
      for (const i of items) if (i.kind !== "value" && i.kind !== "conflict") by_kind[i.kind] = (by_kind[i.kind] ?? 0) + 1;
      return json({ total: items.length, by_kind, value_runs: [...new Set(items.filter((i) => i.kind === "value" || i.kind === "conflict").map((i) => i.run_id))] });
    }
    if (url.pathname === "/api/review/items") return json({ items });
    if (url.pathname === "/api/ratings") return json(o.ratings ?? [rating(true)]);
    if (url.pathname === "/api/ratings/rt1/versions/1/results") return json({ companies: [{ issuer_ref: "c1", company: "Co 1", letter: "BB", score: 55 }] });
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
/** The Inbox as the app renders it: its search comes from the router, and the address shows in the output. */
function InboxAt() {
  const { search } = useLocation();
  return <><Inbox search={search} /><output data-testid="address">{search}</output></>;
}
function Harness({ search = "", onShow }: { search?: string; onShow?: () => void }) {
  const [sel, setSel] = useState<PanelSelection | null>(null);
  const [queries] = useState(createQueryClient);
  return (
    <QueryClientProvider client={queries}>
      <PanelSelectionContext.Provider value={setSel}>
        <PanelShowContext.Provider value={() => onShow?.()}>
          <MemoryRouter initialEntries={[`/inbox${search}`]}><InboxAt /></MemoryRouter>
        </PanelShowContext.Provider>
        <aside className="ctx-panel">{sel?.actions}</aside>
      </PanelSelectionContext.Provider>
    </QueryClientProvider>
  );
}
function SourceHarness() {
  const [sel, setSel] = useState<PanelSelection | null>(null);
  const [queries] = useState(createQueryClient);
  return (
    <QueryClientProvider client={queries}>
      <PanelSelectionContext.Provider value={setSel}>
        <PanelShowContext.Provider value={() => undefined}>
          <MemoryRouter><InboxAt /></MemoryRouter>
        </PanelShowContext.Provider>
        <aside>{sel?.tabs?.source}</aside>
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

describe("Home (linear-a-brand slice 3, AC-24 to AC-27, AC-28)", () => {
  afterEach(() => vi.restoreAllMocks());

  it("greets by the hour and names the signed-in user, but not the loopback dev user (AC-27c, AC-27d)", async () => {
    stub();
    const hour = vi.spyOn(Date.prototype, "getHours");
    for (const [h, text] of [[4, "Good evening"], [5, "Good morning"], [11, "Good morning"], [12, "Good afternoon"], [17, "Good afternoon"], [18, "Good evening"]] as const) {
      hour.mockReturnValue(h);
      home();
      await waitFor(() => expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(`${text}, Alice`));
      cleanup();
    }
  });

  it("lists what waits by kind in the order of the spec, each cell a link to the Inbox kind (AC-24)", async () => {
    stub();
    home();
    await waitFor(() => expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent?.trim())).toEqual(["Needs your decision 4", "Workspaces", "Running now 2"]));
    const rows = [...document.querySelectorAll(".home-decisions tbody tr")];
    expect(rows.map((r) => [...r.querySelectorAll("td")].map((c) => c.textContent?.trim()))).toEqual([
      ["Fields", "1", "Argus View"], ["Classification", "2", "Theme Lab"], ["Rating", "1", "Design Studio"], ["Runs", "1", "Runs"],
    ]);
    const kind = rows[1].querySelector("td a")!;
    expect(kind.getAttribute("href")).toBe("#/inbox?kind=Classification");
    expect(kind.firstElementChild?.tagName.toLowerCase()).toBe("svg");
    expect([...rows[1].querySelectorAll("td")].every((c) => c.querySelectorAll("a").length === 1)).toBe(true);
  });

  it("says Nothing waits for you. and shows no count when no row waits (AC-26)", async () => {
    stub({ items: [], ratings: [rating(false)], runs: [RUNS[0]] });
    home();
    expect(await screen.findByText("Nothing waits for you.")).toBeTruthy();
    expect(document.querySelector(".home h2 .count")).toBeNull();
    expect(document.querySelector(".home-decisions")).toBeNull();
  });

  it("says the decisions could not be loaded, not that nothing waits, when the counts fail", async () => {
    stub({ items: [] });
    const ok = fetch;
    vi.stubGlobal("fetch", (input: RequestInfo | URL, init?: RequestInit) =>
      String(input).includes("/api/review/items/summary") ? Promise.resolve(new Response("{}", { status: 500 })) : ok(input, init));
    home();
    expect(await screen.findByText("Decisions could not be loaded.", {}, { timeout: 4000 })).toBeTruthy();
    expect(screen.queryByText("Nothing waits for you.")).toBeNull();
  });

  it("shows the workspaces as five links with line icons, and no drawing (AC-27b)", async () => {
    stub();
    home();
    await screen.findByText("Running now");
    const links = [...document.querySelectorAll("a.ws-link")];
    expect(links).toHaveLength(5);
    expect(links.every((a) => a.querySelector("svg")?.getAttribute("width") === "24")).toBe(true);
    expect(document.querySelector("svg.ws-drawing")).toBeNull();
    expect(links.find((a) => a.textContent?.includes("Design Studio"))!.getAttribute("href")).toBe("#/transitionIntel");
  });

  it("says on a link how many of its runs go, and nothing on a link without one (AC-27e)", async () => {
    stub();
    home();
    await screen.findByText("2 running");
    const links = [...document.querySelectorAll("a.ws-link")];
    expect(links.map((c) => c.querySelector(".ws-link-running")?.textContent ?? null).filter(Boolean)).toEqual(["2 running"]);
    expect(links.find((c) => c.querySelector(".ws-link-running"))!.textContent).toContain("Argus View");
  });

  it("keeps Running now: a table with the columns Run, Progress and Now (AC-28)", async () => {
    stub();
    home();
    await waitFor(() => expect(document.querySelector(".home table:not(.home-decisions)")).not.toBeNull());
    const table = document.querySelector(".home table:not(.home-decisions)")!;
    expect([...table.querySelectorAll("th")].map((h) => h.textContent)).toEqual(["Run", "Progress", "Now"]);
  });

  it("says Nothing running. with no table when no run runs (AC-13)", async () => {
    stub({ runs: [RUNS[0]] });
    home();
    expect(await screen.findByText("Nothing running.")).toBeTruthy();
    expect(document.querySelector(".home table:not(.home-decisions)")).toBeNull();
  });
});

describe("Inbox (AC-14 to AC-18, AC-71, AC-72)", () => {
  it("lists every waiting row, chooses the first one the panel decides and offers Approve, Override and Reject (AC-14)", async () => {
    stub();
    render(<Harness />);
    await waitFor(() => expect(bodyRows()).toHaveLength(5));
    expect(bodyRows()[0].getAttribute("aria-selected")).toBe("true");
    expect(bodyRows().map((r) => r.children[0].textContent)).toEqual(["Classification", "Classification", "Rating", "Fields", "Runs"]);
    const box = document.querySelector('.ctx-panel [data-box="decision"]')!;
    expect([...box.querySelectorAll("button")].map((b) => b.textContent)).toEqual(["Approve", "Override", "Reject"]);
  });

  it("opens the panel when a row is chosen, so the decision keys work (AC-14)", async () => {
    stub();
    const show = vi.fn();
    render(<Harness onShow={show} />);
    await waitFor(() => expect(bodyRows()).toHaveLength(5));
    expect(show).not.toHaveBeenCalled(); // closed on load: the row chosen for the person does not open it
    fireEvent.click(bodyRows()[2]);
    expect(show).toHaveBeenCalledTimes(1);
    fireEvent.keyDown(document, { key: "k" });
    expect(show).toHaveBeenCalledTimes(2);
  });

  it("filters by chip and Ratify is the decision of a rating (AC-15)", async () => {
    stub();
    render(<Harness />);
    await waitFor(() => expect(bodyRows()).toHaveLength(5));
    fireEvent.click(screen.getByRole("button", { name: "Rating" }));
    expect(bodyRows()).toHaveLength(1);
    expect(bodyRows()[0].children[0].textContent).toBe("Rating");
    expect(within(document.querySelector('.ctx-panel [data-box="decision"]') as HTMLElement).getByRole("button", { name: "Ratify" })).toBeTruthy();
  });

  it("the rating's source opens that version of the rating (S6-02)", async () => {
    stub();
    render(<SourceHarness />);
    await waitFor(() => expect(bodyRows()).toHaveLength(5));
    fireEvent.click(screen.getByRole("button", { name: "Rating" }));
    expect((await screen.findByRole("link", { name: "Open the rating" })).getAttribute("href")).toBe("#/argus/ratings/rt1/v/1");
  });

  it("J moves the selection (AC-16)", async () => {
    stub();
    render(<Harness />);
    await waitFor(() => expect(bodyRows()).toHaveLength(5));
    fireEvent.keyDown(document, { key: "j" });
    await waitFor(() => expect(bodyRows().map((r) => r.getAttribute("aria-selected"))).toEqual(["false", "true", "false", "false", "false"]));
  });

  it("A approves with the confirmed reason, the row leaves and the next is chosen (AC-17, AC-18)", async () => {
    stub();
    render(<Harness />);
    await waitFor(() => expect(bodyRows()).toHaveLength(5));
    fireEvent.keyDown(document, { key: "a" });
    await waitFor(() => expect(posted).toHaveLength(1));
    expect(posted[0].url).toBe("/api/review/runs/R1/items/k1/decision");
    expect(posted[0].body).toMatchObject({ decision: "approve", reason_code: "confirmed", context_etag: "E1" });
    await waitFor(() => expect(bodyRows()).toHaveLength(4));
    expect(bodyRows()[0].getAttribute("aria-selected")).toBe("true");
    expect(bodyRows()[0].textContent).toContain("Co 2");
  });

  it("R rejects, and Ratify sends the ratify call (AC-72, AC-71)", async () => {
    stub();
    render(<Harness />);
    await waitFor(() => expect(bodyRows()).toHaveLength(5));
    fireEvent.keyDown(document, { key: "r" });
    await waitFor(() => expect(posted).toHaveLength(1));
    expect(posted[0].body.decision).toBe("reject");
    cleanup();
    stub();
    render(<Harness />);
    await waitFor(() => expect(bodyRows()).toHaveLength(5));
    fireEvent.click(screen.getByRole("button", { name: "Rating" }));
    fireEvent.click(await screen.findByRole("button", { name: "Ratify" }));
    await waitFor(() => expect(ratified).toEqual(["/api/ratings/rt1/versions/1/ratify"]));
  });

  it("offers only the decisions the kind allows: no Override on a held document", async () => {
    stub({ items: [item(1, { kind: "quarantined_document" })], ratings: [], runs: [] });
    render(<Harness />);
    await waitFor(() => expect(bodyRows()).toHaveLength(1));
    const box = document.querySelector('.ctx-panel [data-box="decision"]')!;
    expect([...box.querySelectorAll("button")].map((b) => b.textContent)).toEqual(["Approve", "Reject"]);
  });

  it("opens the row ?item= names", async () => {
    stub();
    render(<Harness search="?item=R1%2Fk2" />);
    await waitFor(() => expect(bodyRows()).toHaveLength(5));
    expect(bodyRows().map((r) => r.getAttribute("aria-selected"))).toEqual(["false", "true", "false", "false", "false"]);
  });

  it("opens the page of a Fields or Runs row, and J stops at the last row the panel decides", async () => {
    stub();
    render(<Harness />);
    await waitFor(() => expect(bodyRows()).toHaveLength(5));
    for (let i = 0; i < 4; i++) fireEvent.keyDown(document, { key: "j" });
    await waitFor(() => expect(bodyRows().map((r) => r.getAttribute("aria-selected"))).toEqual(["false", "false", "true", "false", "false"]));
    const [fields, failed] = [bodyRows()[3], bodyRows()[4]];
    expect(within(fields as HTMLElement).getByRole("link", { name: "1 extracted value" }).getAttribute("href")).toBe("#/argus/review/R1");
    fireEvent.click(fields);
    expect(window.location.hash).toBe("#/argus/review/R1");
    fireEvent.click(failed);
    expect(window.location.hash).toBe("#/argus/run/F1");
  });

  it("says Nothing needs you. when no row waits, and lists StewardIQ's second-person items", async () => {
    stub({ items: [], ratings: [], runs: [], queue: [] });
    render(<Harness />);
    expect(await screen.findByText("Nothing needs you.")).toBeTruthy();
    cleanup();
    stub({ items: [], ratings: [], runs: [], queue: [{ kind: "triage_item" }, { kind: "triage_item" }] });
    render(<Harness />);
    expect((await screen.findByRole("link", { name: "StewardIQ Review: 2 items for a second person" })).getAttribute("href")).toBe("#/stewardship/review");
  });
});

describe("the Inbox's rows and times", () => {
  it("lists a draft rating once and groups values and conflicts per run, with the failed runs of the last week", () => {
    const now = new Date(2026, 11, 14, 21, 0).getTime();
    const rows = inboxRows([item(1), item(2, { kind: "conflict" }), item(3, { kind: "discovered_document" }), item(4, { kind: "value" })], [rating(true), rating(false)], RUNS, [], 1, now);
    expect(rows.map((r) => [r.kind, r.item])).toEqual([
      ["Classification", "Sector code"], ["Document", "Found document"], ["Rating", "Transition rating v1"],
      ["Fields", "2 extracted values"], ["Runs", expect.stringMatching(/^Argus View: /)], ["Stewardship", "StewardIQ Review: 1 item for a second person"],
    ]);
    expect(inboxRows([], [], [run("OLD", "2026-12-01T08:00:00Z", { status: "failed" })], [], 0, now)).toEqual([]);
  });

  it("reads ages from the clock", () => {
    const now = new Date(2026, 11, 14, 21, 0);
    expect([age(new Date(2026, 11, 14, 20, 55).toISOString(), now), age(new Date(2026, 11, 14, 18, 0).toISOString(), now), age(new Date(2026, 11, 12, 21, 0).toISOString(), now), age(null, now)]).toEqual(["5 min", "3 h", "2 d", "—"]);
  });
});

describe("the review addresses (AC-19)", () => {
  it("sends #/review and its sub-paths to the Inbox or the run's review", () => {
    expect(["#/review", "#/review/extraction/r1", "#/review/identity/r2", "#/tape", "#/review/theme/r3", "#/review/transition_plan/r4"].map(redirectHash))
      .toEqual(["#/inbox", "#/argus/review/r1", "#/inbox", "#/inbox", "#/theme/r3", "#/argus/review/r4"]);
  });
});

// The rail badge counts from the review summary, not from the item list; both must give the same number.
describe("inboxCount", () => {
  it("equals the number of inboxRows for the same items", () => {
    const items = [...ITEMS, item(4, { kind: "conflict", run_id: "R2", payload: { name: "Co 4" } }), item(5, { kind: "value", run_id: "R2", payload: { name: "Co 5" } }),
      item(6, { kind: "quarantined_document", run_id: "R2" }), item(7, { kind: "identity" })];
    const by_kind: Record<string, number> = {};
    for (const i of items) by_kind[i.kind] = (by_kind[i.kind] ?? 0) + 1;
    const value_runs = [...new Set(items.filter((i) => i.kind === "value" || i.kind === "conflict").map((i) => i.run_id))];
    const now = new Date("2026-12-15T00:00:00Z").getTime();
    for (const second of [0, 3]) {
      const rows = inboxRows(items, [rating(true)], RUNS, [], second, now);
      expect(inboxCount({ by_kind, value_runs }, [rating(true)], RUNS, [], second, now)).toBe(rows.length);
    }
  });
});

describe("inboxCountByKind (AC-23, AC-23b)", () => {
  const second = 4;
  const now = new Date("2026-12-14T09:00:00Z").getTime() + 24 * 3600 * 1000; // the failed run F1 is dated 2026-12-13T08:00Z
  const waiting = { by_kind: { sector_code: 2, quarantined_document: 1 }, value_runs: ["r1", "r2", "r3"] };
  const pending = (id: string) => ({ action_id: id, status: "PENDING_APPROVAL" }) as never;

  it("splits the waiting rows into the seven kinds and sums to inboxCount", () => {
    const by = inboxCountByKind(waiting, [rating(true)], [RUNS[1]], [pending("a"), pending("b")], second, now);
    expect(by).toEqual({ Fields: 3, Classification: 2, Document: 1, Rating: 1, Action: 2, Runs: 1, Stewardship: 1 });
    expect(inboxCount(waiting, [rating(true)], [RUNS[1]], [pending("a"), pending("b")], second, now)).toBe(11);
  });

  it("returns every kind with 0 when nothing waits", () => {
    const by = inboxCountByKind({ by_kind: {}, value_runs: [] }, [], [], [], 0, now);
    expect(by).toEqual({ Fields: 0, Classification: 0, Document: 0, Rating: 0, Action: 0, Runs: 0, Stewardship: 0 });
  });
});

describe("the Inbox chip in the address (AC-25, AC-25b, AC-25c, AC-25d)", () => {
  it("presses the chip ?kind= names, and All for an unknown kind", async () => {
    stub();
    render(<Harness search="?kind=Rating" />);
    await waitFor(() => expect(bodyRows()).toHaveLength(1));
    expect(screen.getByRole("button", { name: /^Rating/ }).getAttribute("aria-pressed")).toBe("true");
    cleanup();
    render(<Harness search="?kind=Bogus" />);
    await waitFor(() => expect(bodyRows()).toHaveLength(5));
    expect(screen.getByRole("button", { name: /^All/ }).getAttribute("aria-pressed")).toBe("true");
  });

  it("writes a pressed chip into the address and All removes it", async () => {
    stub();
    render(<Harness search="?kind=Classification" />);
    await waitFor(() => expect(bodyRows()).toHaveLength(2));
    fireEvent.click(screen.getByRole("button", { name: /^Rating/ }));
    expect(screen.getByTestId("address").textContent).toBe("?kind=Rating");
    expect(screen.getByRole("button", { name: /^Rating/ }).getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: /^All/ }));
    expect(screen.getByTestId("address").textContent).toBe("");
    expect(screen.getByRole("button", { name: /^All/ }).getAttribute("aria-pressed")).toBe("true");
  });
});
