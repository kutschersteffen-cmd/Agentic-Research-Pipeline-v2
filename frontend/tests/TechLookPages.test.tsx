// Tech-look quick fixes (design review, 2026-11-29): the pages they touch, against stubbed APIs.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { renderWithQuery as render } from "./withQuery";
import { api } from "../src/api/client";
import { ArgusFlow } from "../src/pages/ArgusFlow";
import { centreStep } from "../src/pages/ProcessHub";
import { StewardWorkflow } from "../src/pages/StewardWorkflow";
import { TaxonomyLibrary } from "../src/pages/TaxonomyLibrary";
import { Agent } from "../src/pages/Agent";
import { PanelHost } from "./PanelHost";
import { ReviewControls } from "../src/components/ReviewControls";
import * as reviewer from "../src/lib/reviewer";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const flow = (schema_choice: unknown) => ({
  flow_id: "f1", step: 4, run_id: null, companies: [], rows: [], files: [], identity_run_id: null, identity: null, schema_choice,
  settings: {}, repeat: {}, repeat_rows: [], source: "upload", reporting_year: 2025,
});

describe("Argus flow head (F1, app-layout-linear slice 5)", () => {
  // The page title is no longer the chosen schema's name: the head reads `<companies or New extraction> / <the page>` (Steffen 2026-12-22).
  it("names the page whether or not a schema is chosen", async () => {
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow({ kind: "schema", schema_id: "sch_capex", version: 1 }) as never);
    vi.spyOn(api, "getSchema").mockResolvedValue({ name: "Transition capex facts" } as never);
    render(<ArgusFlow flowId="f1" param="1" />);
    expect((await screen.findByRole("heading", { level: 1 })).textContent).toBe("Companies / New extraction");
  });

  it("keeps the same head while no schema is chosen", async () => {
    vi.spyOn(api, "getArgusFlow").mockResolvedValue(flow(null) as never);
    render(<ArgusFlow flowId="f1" param="1" />);
    expect((await screen.findByRole("heading", { level: 1 })).textContent).toBe("Companies / New extraction");
  });
});

describe("StewardIQ page titles (F8)", () => {
  it("opens Drafting when no stage is named (AC-106)", async () => {
    vi.spyOn(api, "getHouseUniverse").mockResolvedValue({ source: "sample", issuers: 3, set_by: null } as never);
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } })));
    render(<StewardWorkflow />);
    expect(screen.getByRole("heading", { level: 1, name: /Drafting/ })).toBeTruthy();
  });
});

describe("Taxonomies (F13)", () => {
  it("shows the status as text with a marker", async () => {
    vi.spyOn(api, "listTaxonomies").mockResolvedValue({
      taxonomies: [{ taxonomy_id: "t1", name: "Electrolyser makers", derivation_method: "manual", version: 1, status: "ratified", ratified_by: "approver1", theme: { activities: [] } }],
    } as never);
    const { container } = render(<TaxonomyLibrary />);
    await screen.findByText("ratified by approver1");
    expect(container.querySelector(".status-dot[data-state='ratified']")).not.toBeNull();
    expect(container.querySelector("td a")?.getAttribute("href")).toBe("#/taxonomy/theme/t1"); // the row opens the stepper instead of expanding
  });
});

describe("Agent empty state (F10)", () => {
  it("offers example questions that fill the composer", async () => {
    vi.stubGlobal("fetch", vi.fn().mockImplementation(() => Promise.resolve(new Response("[]", { status: 200, headers: { "Content-Type": "application/json" } }))));
    vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
    vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener: () => {}, removeEventListener: () => {}, addListener: () => {}, removeListener: () => {} }));
    render(<Agent selected={null} onSelect={() => {}} canAsk focusToken={0} pendingAsk={null} onPendingAskTaken={() => {}} />);
    const q = await screen.findByRole("button", { name: "What is our total equity exposure by sector?" });
    fireEvent.click(q);
    expect((screen.getByRole("textbox") as HTMLTextAreaElement).value).toBe("What is our total equity exposure by sector?");
  });

  it("says Steps on the tab and in the placeholder when no plan is selected (AC-20)", async () => {
    vi.stubGlobal("fetch", vi.fn().mockImplementation(() => Promise.resolve(new Response("[]", { status: 200, headers: { "Content-Type": "application/json" } }))));
    vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
    vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener: () => {}, removeEventListener: () => {}, addListener: () => {}, removeListener: () => {} }));
    render(<PanelHost><Agent selected={{ kind: "plan", id: "p1" }} onSelect={() => {}} canAsk focusToken={0} pendingAsk={null} onPendingAskTaken={() => {}} /></PanelHost>);
    fireEvent.click(await screen.findByRole("tab", { name: "Steps" }));
    expect(screen.getByText("The selected plan’s steps, changes and audit trail show here.")).toBeTruthy();
    expect(screen.queryByRole("tab", { name: "Script" })).toBeNull();
  });
});

describe("Review controls (F2, F11, F12)", () => {
  it("puts Review, History, comment and the extra link in one quiet row, and names the document type", async () => {
    vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "a1", name: "a1", role: "approver" } as never);
    vi.spyOn(api, "getItemContext").mockResolvedValue({
      etag: "e", blind: false, decisions: [{ decision: "approve", role: "analyst", decided_at: "2026-11-29T09:05:00", step: "first" }],
      evidence: [{ doc_type: "10-K", quote: "q", page: 3, page_text: null, company_id: null, source_filename: null }],
      documents: [{ doc_id: "d1", doc_type: "10-K", title: "RWE report", pages: 12 }],
      failed_checks: [], route_reasons: [], field_definition: null, value: null, confidence: null,
    } as never);
    const { container } = render(
      <ReviewControls runId="r1" itemKey="k1" item={{ kind: "value", state: "pending", escalated: false, decision: null }} onDone={() => {}} onOpenSource={() => {}} extra={<a href="#/x">How was this found?</a>} />,
    );
    const quiet = container.querySelector(".review-quiet")!;
    expect(Array.from(quiet.children).map((c) => c.textContent)).toEqual(["Review", "History", "Add a comment", "How was this found?"]);
    fireEvent.click(screen.getByRole("button", { name: "Review" }));
    await waitFor(() => expect(screen.getByText(/"q"/).textContent).toContain("[Annual report (SEC 10-K)]"));
    expect(screen.getByRole("option", { name: /RWE report \[Annual report \(SEC 10-K\)\]/ })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "History" }));
    expect(await screen.findByText(/29 Nov 2026, 09:05/)).toBeTruthy();
  });
});

describe("Process board opening position (F3)", () => {
  /** A board 5 cards wide: card i is 180 px wide at x = 200 i, in a window `width` px wide. */
  function board(width: number) {
    const ol = document.createElement("ol");
    ol.style.paddingLeft = "0px";
    ol.style.paddingRight = "0px";
    let left = 0;
    Object.defineProperty(ol, "scrollLeft", { configurable: true, get: () => left, set: (v: number) => (left = Math.max(0, Math.min(v, 1000 - width))) });
    Object.defineProperty(ol, "clientWidth", { configurable: true, value: width });
    ol.getBoundingClientRect = () => ({ left: 0, right: width, width, top: 0, bottom: 0, height: 0, x: 0, y: 0, toJSON: () => ({}) });
    for (let i = 0; i < 5; i++) {
      const li = document.createElement("li");
      li.getBoundingClientRect = () => ({ left: 200 * i - left, right: 200 * i - left + 180, width: 180, top: 0, bottom: 0, height: 0, x: 0, y: 0, toJSON: () => ({}) });
      ol.append(li);
    }
    document.body.append(ol);
    return ol;
  }

  it("moves the cut card out of view and stays scrolled to the waiting step", () => {
    const ol = board(400);
    centreStep(ol, 3);
    expect(ol.scrollLeft).toBe(580); // card 3 is now the first card
    ol.remove();
  });
});
