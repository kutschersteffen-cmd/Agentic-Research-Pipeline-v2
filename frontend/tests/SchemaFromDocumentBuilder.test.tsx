// Schema from a document, slice 3 (spec schema-from-document): `Draft from a document` in step 2 of the framework builder
// and the way back from the Schema Workbench (`?schema=&draft=`).
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FrameworkBuilder } from "../src/pages/transition/frameworks/FrameworkBuilder";
import { BLANK_FIELDS, type Framework } from "../src/lib/frameworks";
import type { SchemaDraft, SchemaDraftRow } from "../src/types";

let role = "analyst";
vi.mock("../src/lib/reviewer", async (importOriginal) => ({
  ...await importOriginal<typeof import("../src/lib/reviewer")>(),
  useMe: () => ({ user_id: "analyst1", name: "A", role }),
}));

HTMLDialogElement.prototype.showModal = function showModal() { this.setAttribute("open", ""); };
HTMLDialogElement.prototype.close = function close() { this.removeAttribute("open"); this.dispatchEvent(new Event("close")); };

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const urlOf = (i: RequestInfo | URL) => (typeof i === "string" ? i : i instanceof URL ? i.toString() : i.url);

const framework = (over: Partial<Framework> = {}): Framework => ({
  framework_id: "fw_000000000001", version: 1, name: "Climate transition", theme: { source: "blank", framework_id: null, taxonomy_id: null, taxonomy_version: null, version: null },
  description: "", standards: [], sectors: [], regions: [], unit: "", schema_id: null, pillars: { regulation: [], technology: [], demand: [], economics: [] }, pillar_map: {}, project_id: "prj_000000000001",
  scoring: BLANK_FIELDS.scoring, rule_ids: [],
  status: "draft", author: "analyst1", created_at: "2026-12-13T08:00:00.000000+00:00", submitted_at: null, ratified_by: null, ratified_at: null, ...over,
});
const draftRow = (over: Partial<SchemaDraftRow> = {}): SchemaDraftRow => ({
  draft_id: "sdr_aaaaaaaaaaaa", name: "Climate transition schema", schema_id: "sch_climate_transition_schema", status: "done", message: null,
  created_at: "2026-12-13T08:30:00Z", framework_id: "fw_000000000001", ...over,
});

let stored: Framework;
let drafts: SchemaDraftRow[];
let titleFails: boolean;
let startFails: boolean;
let draftStatus: "running" | "done";
const puts: Record<string, unknown>[] = [];
let started: FormData | null;

function Where() {
  const l = useLocation();
  return <p data-testid="where">{l.pathname + l.search}</p>;
}

function open(path: string) {
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}>
        <Where />
        <FrameworkBuilder frameworkId="fw_000000000001" />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  role = "analyst";
  stored = framework();
  drafts = [];
  titleFails = false;
  startFails = false;
  draftStatus = "running";
  started = null;
  puts.length = 0;
  vi.stubGlobal("scrollTo", vi.fn());
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const u = urlOf(input).replace(/^https?:\/\/[^/]+/, "");
    const method = (input instanceof Request ? input.method : init?.method) ?? "GET";
    if (u.endsWith("/api/design-studio/frameworks/fw_000000000001") && method === "GET") return json(stored);
    if (u.includes("/frameworks/fw_000000000001/versions/1") && method === "PUT") {
      const body = JSON.parse(input instanceof Request ? await input.clone().text() : String(init?.body));
      puts.push(body);
      stored = { ...stored, ...body };
      return json(stored);
    }
    if (u.endsWith("/api/extraction/schema-drafts")) return json({ drafts });
    if (u.endsWith("/api/extraction/schemas/draft-from-document")) {
      if (startFails) return json({ detail: "This PDF cannot be read." }, 422);
      started = init?.body as FormData;
      return json({ draft_id: "sdr_bbbbbbbbbbbb", run_id: "run_1", schema_id: "sch_x" }, 202);
    }
    if (u.includes("/api/extraction/schema-drafts/")) {
      if (titleFails) return json({ detail: "Draft not found" }, 404);
      return json({ draft_id: "sdr_aaaaaaaaaaaa", status: draftStatus, name: "x", schema_id: "sch_x", message: null, progress: null, document: { document_id: "d", title: "fixture", pages: 3 }, kind: "disclosures", focus: null, framework_id: null, report: null, schema: null });
    }
    if (u.endsWith("/api/extraction/schemas/overview")) return json([{ schema_id: "sch_climate_transition_schema", name: "Climate transition schema", workspace: "Transition", latest_version: 1, latest_released_version: null, state: "draft", field_count: 1, read_only: false }]);
    return json([]);
  }));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Draft from a document in framework step 2", () => {
  it("opens the dialog with Disclosure requirements and the framework's name, and starts the draft for this framework (AC-38)", async () => {
    open("/transition/frameworks/fw_000000000001");
    fireEvent.click(await screen.findByRole("button", { name: /2 Schema/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Draft from a document" }));
    expect((screen.getByLabelText("Kind") as HTMLSelectElement).value).toBe("disclosures");
    expect((screen.getByLabelText("Schema name") as HTMLInputElement).value).toBe("Climate transition schema");
    expect((screen.getByRole("button", { name: "Draft" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("File"), { target: { files: [new File(["%PDF-1.4"], "fixture.pdf", { type: "application/pdf" })] } });
    fireEvent.click(screen.getByRole("button", { name: "Draft" }));
    expect(await screen.findByText("Reading fixture…")).toBeTruthy();
    expect(started?.get("framework_id")).toBe("fw_000000000001");
    expect(started?.get("name")).toBe("Climate transition schema");
    expect(started?.get("kind")).toBe("disclosures");
    expect(screen.getByText(/the link to review it appears under the button/)).toBeTruthy();
  });

  it("closes the dialog when the draft is ready, so the link under the button can be used", async () => {
    draftStatus = "done";
    open("/transition/frameworks/fw_000000000001");
    fireEvent.click(await screen.findByRole("button", { name: /2 Schema/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Draft from a document" }));
    fireEvent.change(screen.getByLabelText("File"), { target: { files: [new File(["%PDF-1.4"], "fixture.pdf", { type: "application/pdf" })] } });
    fireEvent.click(screen.getByRole("button", { name: "Draft" }));
    await waitFor(() => expect(screen.queryByRole("dialog", { hidden: true })).toBeNull());
    expect(screen.queryByText(/Reading fixture/)).toBeNull();
  });

  it("says why a draft cannot start and keeps the form", async () => {
    startFails = true;
    open("/transition/frameworks/fw_000000000001");
    fireEvent.click(await screen.findByRole("button", { name: /2 Schema/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Draft from a document" }));
    fireEvent.change(screen.getByLabelText("File"), { target: { files: [new File(["x"], "bad.pdf")] } });
    fireEvent.click(screen.getByRole("button", { name: "Draft" }));
    expect((await screen.findByRole("alert")).textContent).toBe("This PDF cannot be read.");
    expect(screen.getByLabelText("File")).toBeTruthy();
  });

  it("offers a viewer no Draft from a document button (AC-39b)", async () => {
    role = "viewer";
    open("/transition/frameworks/fw_000000000001");
    fireEvent.click(await screen.findByRole("button", { name: /2 Schema/ }));
    await screen.findByLabelText("Schema");
    expect(screen.queryByRole("button", { name: "Draft from a document" })).toBeNull();
  });

  it("offers no button on a live version", async () => {
    stored = framework({ status: "live", ratified_by: "system" });
    open("/transition/frameworks/fw_000000000001");
    fireEvent.click(await screen.findByRole("button", { name: /2 Schema/ }));
    await screen.findByLabelText("Schema");
    expect(screen.queryByRole("button", { name: "Draft from a document" })).toBeNull();
  });

  it("shows Drafting… while the newest draft of this framework runs, and a link to the workbench once it is ready", async () => {
    drafts = [draftRow({ draft_id: "sdr_old", status: "done", created_at: "2026-12-13T07:00:00Z" }), draftRow({ draft_id: "sdr_new", status: "running", created_at: "2026-12-13T09:00:00Z" })];
    const view = open("/transition/frameworks/fw_000000000001");
    fireEvent.click(await screen.findByRole("button", { name: /2 Schema/ }));
    expect(await screen.findByText("Drafting…")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Review in Schema Workbench" })).toBeNull();
    view.unmount();
    drafts = [draftRow({ draft_id: "sdr_other", framework_id: "fw_other", created_at: "2026-12-13T10:00:00Z" }), draftRow()];
    open("/transition/frameworks/fw_000000000001");
    fireEvent.click(await screen.findByRole("button", { name: /2 Schema/ }));
    const link = await screen.findByRole("link", { name: "Review in Schema Workbench" });
    expect(link.getAttribute("href")).toBe(`#/definitions/extraction?draft=sdr_aaaaaaaaaaaa&return=${encodeURIComponent("/transition/frameworks/fw_000000000001")}`);
  });

  it("says when the newest draft failed", async () => {
    drafts = [draftRow({ status: "failed", message: "Model unavailable." })];
    open("/transition/frameworks/fw_000000000001");
    fireEvent.click(await screen.findByRole("button", { name: /2 Schema/ }));
    expect(await screen.findByText("Drafting failed. Model unavailable.")).toBeTruthy();
  });
});

describe("Back from the Schema Workbench", () => {
  const back = "/transition/frameworks/fw_000000000001?schema=sch_climate_transition_schema&draft=sdr_aaaaaaaaaaaa";

  it("opens step 2, sets the schema and the document's title as the standard, and cleans the address (AC-39)", async () => {
    open(back);
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0]).toMatchObject({ schema_id: "sch_climate_transition_schema", standards: ["fixture"] });
    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/transition/frameworks/fw_000000000001"));
    expect(screen.getByRole("button", { name: /2 Schema/ }).getAttribute("aria-current")).toBe("step");
    expect((await screen.findByLabelText("Schema") as HTMLSelectElement).value).toBe("sch_climate_transition_schema");
  });

  it("keeps the standards the framework already names (AC-39c)", async () => {
    stored = framework({ standards: ["ESRS E1"] });
    open(back);
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0]).toMatchObject({ schema_id: "sch_climate_transition_schema", standards: ["ESRS E1"] });
  });

  it("still sets the schema when the draft's title cannot be read", async () => {
    titleFails = true;
    open(back);
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0]).toMatchObject({ schema_id: "sch_climate_transition_schema", standards: [] });
    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/transition/frameworks/fw_000000000001"));
  });

  it("changes nothing for a viewer, who cannot save", async () => {
    role = "viewer";
    open(back);
    await screen.findByLabelText("Schema");
    expect(puts).toHaveLength(0);
  });

  it("opens on step 1 without the parameters, and sends no PUT", async () => {
    open("/transition/frameworks/fw_000000000001");
    expect((await screen.findByRole("button", { name: /1 Theme/ })).getAttribute("aria-current")).toBe("step");
    expect(puts).toHaveLength(0);
    expect(within(screen.getByRole("navigation", { name: "Steps" })).getAllByRole("listitem")).toHaveLength(6);
  });
});
