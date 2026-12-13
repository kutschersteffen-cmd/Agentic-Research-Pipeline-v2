// Home (spec app-layout-linear, slice 2): AC-31 to AC-37; its head and cards (AC-28 to AC-30) are replaced by app-a1b-layout slice 1.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { HomePage } from "../src/pages/Home";
import { createQueryClient } from "../src/lib/queryClient";
import { homeRows, itemChip, itemValue, pillWorkspaces, shortDate } from "../src/lib/home";
import type { ReviewItem, RunManifest } from "../src/types";

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
const run = (run_id: string, created_at: string, o: Record<string, unknown> = {}) =>
  ({ run_id, run_type: "extraction", status: "completed", created_at, updated_at: created_at, params: {}, company_count: 1, completed_count: 1, failed_count: 0, review_count: 0, input_tokens: 0, output_tokens: 0, estimated_cost_usd: 0, ...o }) as unknown as RunManifest;
const item = (run_id: string, n: number, o: Partial<ReviewItem> = {}): ReviewItem => ({ run_id, run_type: "extraction", kind: "value", item_key: `k${String(n).padStart(2, "0")}`, state: "pending", escalated: false, high_risk: false, decision: null,
  payload: { name: "RWE", field_id: `f${n}`, field: { value: `${n}.0` }, reason_codes: ["verifier_disagrees"] }, ...o });

const RUNS = [run("R2", "2026-11-30T08:00:00Z"), run("R1", "2026-11-29T08:00:00Z")];
const TEN = Array.from({ length: 10 }, (_, i) => item(i < 5 ? "R1" : "R2", i + 1));

let posted: { url: string; body: Record<string, unknown> }[] = [];
function stub(data: { items?: ReviewItem[]; runs?: RunManifest[]; afterDecision?: ReviewItem[]; waiting?: Record<string, number> } = {}) {
  posted = [];
  let items = data.items ?? TEN;
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: false, media: q, addEventListener: () => {}, removeEventListener: () => {} }));
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url, "http://x");
    if (url.pathname === "/api/me") return json({ user_id: "u1", role: "analyst", name: "Alice" });
    if (url.pathname === "/api/runs") return json({ runs: data.runs ?? RUNS });
    if (url.pathname === "/api/waiting") return json(data.waiting ?? { total: 267 });
    if (url.pathname === "/api/review/items") return json({ items });
    if (url.pathname === "/api/stewardship/drafts") return json({ drafts: [] });
    if (url.pathname === "/api/feeds") return json({ feeds: [] });
    if (url.pathname.endsWith("/context")) {
      const key = url.pathname.split("/").at(-2)!;
      return json({ item: {}, field_definition: null, value: { value: `6${Number(key.slice(1))}.0`, citations: [] }, evidence: [{ doc_id: "d", doc_type: "annual", title: "AR", source_filename: null, page: 3, quote: "q" }], route_reasons: [], etag: `E${Number(key.slice(1))}` });
    }
    if (url.pathname.endsWith("/decision")) {
      posted.push({ url: url.pathname, body: JSON.parse(String(init?.body)) });
      items = data.afterDecision ?? items.slice(1);
      return json({ state: "final", snapshot_id: "s", second_reasons: [] });
    }
    return json({});
  }));
}
const mount = () => render(<QueryClientProvider client={createQueryClient()}><HomePage /></QueryClientProvider>);

afterEach(() => {
  cleanup();
  localStorage.clear();
  vi.unstubAllGlobals();
});

describe("Home head and workspace rows (spec app-a1b-layout, slice 1)", () => {
  it("counts what waits in the head, with the oldest item and the running agents (AC-10, AC-10b)", async () => {
    stub();
    mount();
    const h1 = await screen.findByRole("heading", { level: 1, name: "267 items wait for your decision" });
    expect(h1.querySelector("span")?.textContent).toBe("267");
    expect(document.querySelector(".home-lead")?.textContent).toBe("The oldest since 29 November, in Argus View. No agent running.");
    const actions = [...document.querySelectorAll(".home-head a, .home-head button")];
    expect(actions.map((a) => a.textContent)).toEqual(["Ask ARP /", "New extraction"]); // slice 2 adds Ask ARP (AC-57)
    expect(actions[1].getAttribute("href")).toBe("#/argus/new");
    expect(screen.queryByText(/Good (morning|afternoon|evening)/)).toBeNull();
  });

  it("shows the five workspaces as ruled rows, each with its drawing and purpose (AC-22, AC-28)", async () => {
    stub();
    mount();
    const rows = await waitFor(() => {
      const r = document.querySelectorAll("li.ws-row");
      expect(r).toHaveLength(5);
      return [...r];
    });
    expect(rows.map((r) => r.querySelector(".ws-name")?.getAttribute("href"))).toEqual(["#/argus", "#/rdLab", "#/stewardiq", "#/transitionIntel", "#/dataHub"]);
    expect(rows[0].querySelector("svg")).toBeTruthy();
    expect(rows[0].textContent).toContain("Extract cited data points from disclosures and score them");
    expect(rows[0].textContent).not.toContain("score them.");
    expect([...document.querySelectorAll("h2")].map((h) => h.textContent)).toEqual(["Workspaces", "Needs you, oldest first"]);
  });

  it("lists what waits per workspace and chooses the item when its chip is pressed (AC-25, AC-27)", async () => {
    stub();
    mount();
    const argus = (await waitFor(() => document.querySelector("li.ws-row")!)) as HTMLElement;
    await waitFor(() => expect(argus.querySelector(".ws-waits-count")?.textContent).toBe("10 wait for you"));
    expect(argus.querySelectorAll("button.ws-chip")).toHaveLength(2);
    expect(argus.querySelector('.ws-waits a[href="#/argus"]')?.textContent).toBe("+8");
    expect(document.querySelectorAll("li.ws-row")[4].textContent).toContain("Nothing waits");
    fireEvent.click(argus.querySelector("button.ws-chip")!);
    expect(await screen.findByRole("region", { name: "Decision" })).toBeTruthy();
    expect(screen.getByRole("button", { name: /^Argus/ }).getAttribute("aria-pressed")).toBe("true");
  });

  it("walks the Argus chain: the running step shows its count (AC-24)", async () => {
    stub({ runs: [run("R9", "2026-11-30T09:00:00Z", { status: "running", completed_count: 0 }), run("R3", "2026-11-20T09:00:00Z", { review_count: 3 })], items: [] });
    mount();
    const chain = await waitFor(() => {
      const c = document.querySelector("li.ws-row ol.ws-chain");
      expect(c?.querySelector("li.now")).toBeTruthy();
      return c!;
    });
    expect(chain.querySelectorAll("li.now")).toHaveLength(1);
    expect(chain.querySelector("li.now")?.textContent).toContain("Extractagent working, 0 of 1");
    expect(chain.querySelector("li.now a")?.getAttribute("href")).toBe("#/argus");
    expect(chain.querySelector("li.wait")?.textContent).toContain("waits for you");
  });
});

describe("Stewardship decisions and choosing rows", () => {
  it("shows stewardship decisions in StewardIQ only (AC-25, AC-26)", async () => {
    stub({ items: [], waiting: { review: 0, decisions: 2, ballots: 0, total: 2 } });
    mount();
    await waitFor(() => expect(document.querySelectorAll("li.ws-row")).toHaveLength(5));
    const rows = [...document.querySelectorAll("li.ws-row")];
    expect(rows[2].querySelector('a[href="#/stewardship"]')?.textContent).toBe("2 stewardship decisions");
    expect(rows[2].textContent).not.toContain("Nothing waits");
    for (const i of [0, 1, 3, 4]) {
      expect(rows[i].textContent).toContain("Nothing waits");
      expect(rows[i].querySelector('a[href="#/stewardship"]')).toBeNull();
    }
  });

  it("keeps working when scrollIntoView returns a Promise and a second row is chosen (AC-30)", async () => {
    // Chromium's scrollIntoView returns a Promise; as an effect's return value React would call it as the cleanup.
    const scroll = vi.fn(() => Promise.resolve());
    Element.prototype.scrollIntoView = scroll as never;
    stub();
    mount();
    await screen.findByText("Showing 8 of 10");
    const row = (i: number) => document.querySelectorAll<HTMLElement>(".home-row")[i];
    fireEvent.click(row(0));
    fireEvent.click(row(1));
    await waitFor(() => expect(row(1).hasAttribute("data-chosen")).toBe(true));
    expect(scroll).toHaveBeenCalled();
    expect(document.querySelector(".home")).toBeTruthy();
    delete (Element.prototype as { scrollIntoView?: unknown }).scrollIntoView;
  });
});

describe("Home keys (spec app-a1b-layout, slice 1)", () => {
  const press = (key: string, init: KeyboardEventInit = {}) => fireEvent.keyDown(document.body, { key, ...init });

  it("J and K move through the rows, stopping at both ends (AC-30)", async () => {
    stub();
    mount();
    await screen.findByText("Showing 8 of 10");
    const chosen = () => [...document.querySelectorAll(".home-row")].findIndex((r) => r.hasAttribute("data-chosen"));
    press("j");
    await waitFor(() => expect(chosen()).toBe(0));
    press("j");
    await waitFor(() => expect(chosen()).toBe(1));
    press("k");
    press("k");
    await waitFor(() => expect(chosen()).toBe(0));
    for (let i = 0; i < 10; i++) press("j");
    await waitFor(() => expect(chosen()).toBe(7));
    expect(await screen.findByRole("region", { name: "Decision" })).toBeTruthy();
  });

  it("A approves and R sends back the open panel's item (AC-31, AC-32)", async () => {
    stub();
    mount();
    await screen.findByText("Showing 8 of 10");
    press("j");
    await screen.findByRole("button", { name: "Approve" });
    press("a");
    await waitFor(() => expect(posted).toHaveLength(1));
    expect(posted[0].url).toBe("/api/review/runs/R1/items/k01/decision");
    expect(posted[0].body).toMatchObject({ decision: "approve", context_etag: "E1" });
  });

  it("R rejects (AC-32)", async () => {
    stub();
    mount();
    await screen.findByText("Showing 8 of 10");
    press("j");
    await screen.findByRole("button", { name: "Send back" });
    press("r");
    await waitFor(() => expect(posted).toHaveLength(1));
    expect(posted[0].body).toMatchObject({ decision: "reject" });
  });

  it("ignores keys with a modifier, with no panel open, and typed into a field (AC-33)", async () => {
    stub();
    mount();
    await screen.findByText("Showing 8 of 10");
    press("a");
    press("r");
    press("j", { altKey: true });
    const input = document.body.appendChild(document.createElement("input"));
    fireEvent.keyDown(input, { key: "j" });
    input.remove();
    expect(document.querySelector("[data-chosen]")).toBeNull();
    expect(posted).toHaveLength(0);
  });
});

describe("Needs you first", () => {
  it("lists 8 of 10 oldest first with All 10 pressed (AC-31)", async () => {
    stub();
    mount();
    expect(await screen.findByText("Showing 8 of 10")).toBeTruthy();
    expect(screen.getAllByRole("button").filter((b) => b.classList.contains("home-row"))).toHaveLength(8);
    expect(screen.getByRole("button", { name: "All 10" }).getAttribute("aria-pressed")).toBe("true");
  });

  it("filters by workspace pill (AC-32)", async () => {
    stub({ items: [item("R1", 1), item("R1", 2), item("R2", 3, { run_type: "theme" })] });
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Theme Lab 1" }));
    expect(screen.getByRole("button", { name: "Theme Lab 1" }).getAttribute("aria-pressed")).toBe("true");
    expect(document.querySelectorAll(".home-row")).toHaveLength(1);
  });

  it("opens the Decision panel on Enter and approves with the item's etag (AC-33, AC-34)", async () => {
    stub();
    mount();
    await screen.findByText("Showing 8 of 10");
    const first = document.querySelector<HTMLElement>(".home-row")!;
    fireEvent.keyDown(first, { key: "Enter" });
    const panel = await screen.findByRole("region", { name: "Decision" });
    await waitFor(() => expect(within(panel).getByText("61.0")).toBeTruthy());
    expect(panel.parentElement?.className).toContain("home-panel");
    fireEvent.click(within(panel).getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(posted).toHaveLength(1));
    expect(posted[0].url).toBe("/api/review/runs/R1/items/k01/decision");
    expect(posted[0].body).toMatchObject({ decision: "approve", reason_code: "confirmed", context_etag: "E1" });
  });

  it("drops the decided row, lowers the counts and announces it (AC-35, AC-35b)", async () => {
    stub();
    mount();
    await screen.findByText("Showing 8 of 10");
    fireEvent.click(document.querySelector<HTMLElement>(".home-row")!);
    fireEvent.click(await screen.findByRole("button", { name: "Approve" }));
    expect(await screen.findByRole("button", { name: "All 9" })).toBeTruthy();
    expect(document.querySelector('[aria-live="polite"]')?.textContent).toContain("Approved: ");
  });

  it("sends back with reason other (AC-36)", async () => {
    stub();
    mount();
    await screen.findByText("Showing 8 of 10");
    fireEvent.click(document.querySelectorAll<HTMLElement>(".home-row")[1]);
    fireEvent.click(await screen.findByRole("button", { name: "Send back" }));
    await waitFor(() => expect(posted).toHaveLength(1));
    expect(posted[0].body).toMatchObject({ decision: "reject", reason_code: "other" });
  });

  it("opens a bottom sheet on a phone (AC-37)", async () => {
    stub();
    mount();
    vi.stubGlobal("matchMedia", (q: string) => ({ matches: q.includes("640px"), media: q, addEventListener: () => {}, removeEventListener: () => {} }));
    cleanup();
    mount();
    await screen.findByText("Showing 8 of 10");
    fireEvent.click(document.querySelector<HTMLElement>(".home-row")!);
    expect(await screen.findByRole("dialog")).toBeTruthy();
  });
});

describe("home helpers", () => {
  it("sorts oldest run first, then item key, and cuts at 8", () => {
    const { rows, total } = homeRows([...TEN].reverse(), RUNS, null);
    expect(total).toBe(10);
    expect(rows.map((i) => i.item_key)).toEqual(["k01", "k02", "k03", "k04", "k05", "k06", "k07", "k08"]);
  });

  it("puts an item whose run is unknown last", () => {
    expect(homeRows([item("X", 1), item("R2", 2)], RUNS, null).rows.map((i) => i.item_key)).toEqual(["k02", "k01"]);
  });

  it("orders pills by count, ties in workspace order", () => {
    const items = [item("R1", 1), item("R1", 2), item("R1", 3, { run_type: "theme" }), item("R1", 4, { run_type: "theme" }), item("R1", 5, { run_type: "xbrl_fetch" })];
    expect(pillWorkspaces(items).map((w) => w.id)).toEqual(["argus", "rdLab"]);
  });

  it("reads chip, value and date", () => {
    expect(itemChip(item("R1", 1))).toBe("Verifier disagrees");
    expect(itemChip(item("R1", 1, { payload: {} }))).toBe("Value");
    expect(itemValue(item("R1", 7))).toBe("7.0");
    expect(itemValue(item("R1", 1, { payload: {} }))).toBe("—");
    expect(shortDate("2026-11-29T23:00:00Z")).toBe("29 Nov");
    expect(shortDate(undefined)).toBe("—");
  });
});
