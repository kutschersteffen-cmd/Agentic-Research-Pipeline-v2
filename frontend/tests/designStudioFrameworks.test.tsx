// Design Studio frameworks (spec design-studio-redesign, slice 2): the list page and the six-step builder against an
// in-memory stand-in for /api/design-studio/frameworks, plus the pure helpers in lib/frameworks.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import { AppEntry } from "../src/App";
import { setToken } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { parseList, thenText, weightTotal, whenText, type Framework, type ScoringRule } from "../src/lib/frameworks";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const urlOf = (i: RequestInfo | URL) => (typeof i === "string" ? i : i instanceof URL ? i.toString() : i.url);

const DEFAULT_SCORING = {
  components: [["ambition", "Ambition", 25], ["levers", "Levers", 25], ["resources", "Resources", 20], ["governance", "Governance", 15], ["delivery", "Delivery", 15]]
    .map(([id, name, weight]) => ({ id, name, weight, metrics: [] })),
  rules: [{ reads: "barrier", field: "any_pillar", comparator: "eq", value: "blocks", action: "cap", amount: 55 }],
  grades: [{ grade: "A", min: 75 }, { grade: "B", min: 55 }, { grade: "C", min: 0 }],
};
const doc = (over: Partial<Framework> = {}): Framework => ({
  framework_id: "fw_000000000001", version: 1, name: "Climate transition", theme: { source: "blank", framework_id: null, taxonomy_id: null, taxonomy_version: null, version: null },
  description: "", standards: ["ISSB S2"], sectors: ["Power"], regions: [], unit: "tCO2e", schema_id: "transition_plan_indicators",
  pillars: { regulation: [], technology: [], demand: [], economics: [] }, pillar_map: {}, project_id: "climate_transition",
  scoring: DEFAULT_SCORING as Framework["scoring"], rule_ids: [],
  status: "live", author: "system", created_at: "2026-12-12T10:00:00.000000+00:00", submitted_at: null, ratified_by: "system", ratified_at: "2026-12-12T10:00:00.000000+00:00",
  ...over,
});

let role = "analyst";
let stored: Framework[];
let barrierRows: Record<string, unknown>[] = [];
const calls: string[] = [];
const bodies: Record<string, any> = {};

/** A step of the framework draft in Design Studio's left pane (spec workbench-shell 3.6): the item it sits in. */
async function stepItem(name: string) {
  return (await within(await screen.findByRole("complementary", { name: "Design Studio" })).findByRole("link", { name })).closest("li")!;
}

function Where() {
  return <p data-testid="where">{useLocation().pathname}</p>;
}

function renderAt(path: string) {
  setToken(`t_${role}_${Math.random()}`);
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <Where />
        <AppEntry />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const newest = (id: string) => stored.filter((f) => f.framework_id === id).sort((a, b) => b.version - a.version)[0];

beforeEach(() => {
  role = "analyst";
  stored = [doc()];
  barrierRows = [];
  calls.length = 0;
  for (const k of Object.keys(bodies)) delete bodies[k];
  vi.stubGlobal("scrollTo", vi.fn());
  vi.stubGlobal("matchMedia", vi.fn().mockImplementation((q: string) => ({ matches: false, media: q, addEventListener: vi.fn(), removeEventListener: vi.fn(), addListener: vi.fn(), removeListener: vi.fn() })));
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const u = urlOf(input).replace(/^https?:\/\/[^/]+/, "");
    const method = (input instanceof Request ? input.method : init?.method) ?? "GET";
    const text = input instanceof Request ? await input.clone().text() : init?.body ? String(init.body) : "";
    const body = text ? JSON.parse(text) : null;
    calls.push(`${method} ${u}`);
    if (u.includes("/api/me")) return json({ user_id: `${role}1`, name: role, role });
    if (u.endsWith("/api/design-studio/frameworks") && method === "GET") return json({ frameworks: stored.map((f) => ({ ...f, live_version: f.status === "live" ? f.version : null })) });
    if (u.endsWith("/api/design-studio/frameworks") && method === "POST") {
      bodies.create = body;
      const created = doc({ ...body, framework_id: "fw_00000000abcd", status: "draft", author: `${role}1`, ratified_by: null, ratified_at: null, scoring: DEFAULT_SCORING as Framework["scoring"], rule_ids: [], schema_id: null });
      stored.push(created);
      return json(created, 201);
    }
    const one = u.match(/frameworks\/(fw_\w+)(\/versions(?:\/(\d+))?(?:\/(\w+))?)?$/);
    if (one) {
      const [, id, versions, v, tail] = one;
      if (!versions) return json(newest(id));
      if (versions && !v && method === "POST") {
        const next = doc({ ...newest(id), version: newest(id).version + 1, status: "draft", author: `${role}1`, ratified_by: null });
        stored.push(next);
        return json(next, 201);
      }
      const target = stored.find((f) => f.framework_id === id && f.version === Number(v))!;
      if (method === "PUT") { bodies.put = body; Object.assign(target, body); return json(target); }
      if (tail === "submit") { bodies.submit = true; target.status = "to_ratify"; return json(target); }
      if (tail === "ratify") { target.status = "live"; target.ratified_by = `${role}1`; target.ratified_at = "2026-12-13T08:00:00.000000+00:00"; return json(target); }
      if (tail === "return") { target.status = "draft"; return json(target); }
    }
    if (u.endsWith("/framework-templates")) return json({ templates: [MINERALS] });
    if (u.endsWith("/barriers/criteria") && method === "POST") {
      (bodies.criteria ??= []).push(body);
      return json({ code: `EVB-X${bodies.criteria.length}`, ...body, status: "proposed", proposed: { by: "analyst1" } }, 201);
    }
    if (u.endsWith("/companies")) return json({ framework_id: "fw_000000000001", version: 1, companies: [{ issuer_ref: "f2a", company: "F2 Alpha" }] });
    if (u.endsWith("/companies/f2a/try")) {
      bodies.try = body;
      return json({ issuer_ref: "f2a", company: "F2 Alpha", credibility: 70, final_score: 60, grade: "B", conclusion: "Weak plan", provisional: false, rules: [], components: [], actions: [], pillars: {} });
    }
    if (u.endsWith("/barriers")) return json({ framework_id: "x", project_id: "p", regions: [], criteria: barrierRows, cells: {} });
    if (u.endsWith("/api/extraction/schema-drafts")) return json({ drafts: [] });
    if (u.endsWith("/api/extraction/schemas/overview")) return json([{ schema_id: "transition_plan_indicators", name: "Transition plan indicators", workspace: "Transition", latest_version: 1, latest_released_version: 1, state: "released", field_count: 3, read_only: false }]);
    if (u.endsWith("/api/extraction/presets")) return json([{ preset_id: "transition_plan_indicators", name: "Transition plan indicators", field_count: 3 }, { preset_id: "green_capex", name: "Green capex", field_count: 4 }]);
    if (u.includes("/api/extraction/schemas/")) return json({ schema_id: "transition_plan_indicators", name: "Transition plan indicators", description: "", created_at: "", fields: [{ field_id: "tp_target_scope", name: "Target scope" }] });
    if (u.endsWith("/api/semantic/metrics")) return json([{ field_id: "waci", name: "Weighted average carbon intensity", retired: false, domain: "climate" }]);
    if (u.endsWith("/api/taxonomies")) return json({ taxonomies: [{ taxonomy_id: "tax_water", name: "Water stress", version: 2, status: "ratified" }] });
    return json([]);
  }));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

describe("Frameworks list", () => {
  it("shows the live Climate transition row and a New framework button for an analyst", async () => {
    renderAt("/transition/frameworks");
    expect(await screen.findByRole("heading", { level: 1, name: "Frameworks" })).toBeTruthy();
    const row = (await screen.findByRole("link", { name: "Climate transition" })).closest("tr")!;
    expect(within(row).getByText("v1, Live")).toBeTruthy();
    expect(await within(row).findByText("Transition plan indicators")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "New framework" }));
    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/transition/frameworks/new"));
  });

  it("offers no New framework button to a viewer", async () => {
    role = "viewer";
    renderAt("/transition/frameworks");
    await screen.findByRole("link", { name: "Climate transition" });
    expect(screen.queryByRole("button", { name: "New framework" })).toBeNull();
  });
});

const MINERALS = {
  template_id: "critical_minerals", name: "Critical minerals", standards: ["EU Critical Raw Materials Act"], sectors: ["EV battery OEM", "Mining and refining"], unit: "kt_mineral_eq",
  pillars: { regulation: ["Recycled-content mandate"], technology: ["Black-mass recovery rate"], demand: ["Low-cobalt adoption share"], economics: ["Refining cost premium"] },
};

describe("Framework builder", () => {
  it("fills step 1 from a template and creates its criteria as proposals on the first Next (AC-280, AC-281)", async () => {
    renderAt("/transition/frameworks/new");
    fireEvent.click(await screen.findByRole("button", { name: "From a template" }));
    fireEvent.click(await screen.findByRole("button", { name: "Use" }));
    expect((screen.getByLabelText("Name") as HTMLInputElement).value).toBe("Critical minerals");
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "AC-280 test" } });
    expect((screen.getByLabelText("Main unit") as HTMLInputElement).value).toBe("kt_mineral_eq");
    expect((screen.getByLabelText("Sectors") as HTMLInputElement).value).toBe("EV battery OEM, Mining and refining");
    expect(bodies.criteria).toBeUndefined();
    fireEvent.click(screen.getByRole("button", { name: "Next: Schema" }));
    await waitFor(() => expect(bodies.criteria?.length).toBe(4));
    expect(bodies.create).toMatchObject({ name: "AC-280 test", standards: ["EU Critical Raw Materials Act"], sectors: ["EV battery OEM", "Mining and refining"], unit: "kt_mineral_eq", theme: { source: "blank" } });
    expect(bodies.criteria).toEqual([
      { pillar: "regulation", sector: "EV battery OEM", criterion: "Recycled-content mandate" },
      { pillar: "technology", sector: "EV battery OEM", criterion: "Black-mass recovery rate" },
      { pillar: "demand", sector: "EV battery OEM", criterion: "Low-cobalt adoption share" },
      { pillar: "economics", sector: "EV battery OEM", criterion: "Refining cost premium" },
    ]);
    // a second Next creates nothing more
    fireEvent.click(await screen.findByRole("button", { name: "Next: Barriers" }));
    await screen.findByRole("button", { name: "Next: Scoring" });
    expect(bodies.criteria.length).toBe(4);
  });

  it("creates no criteria when another source is chosen after the template", async () => {
    renderAt("/transition/frameworks/new");
    fireEvent.click(await screen.findByRole("button", { name: "From a template" }));
    fireEvent.click(await screen.findByRole("button", { name: "Use" }));
    fireEvent.click(screen.getByRole("button", { name: "Start blank" }));
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Plain" } });
    fireEvent.click(screen.getByRole("button", { name: "Next: Schema" }));
    await waitFor(() => expect(bodies.create).toBeDefined());
    await screen.findByLabelText("Schema");
    expect(bodies.criteria).toBeUndefined();
  });

  it("creates a framework from the first step and moves the address to its id", async () => {
    renderAt("/transition/frameworks/new");
    expect(await screen.findByRole("heading", { level: 1, name: "New framework" })).toBeTruthy();
    expect((await stepItem("Theme")).getAttribute("aria-current")).toBe("step");
    fireEvent.click(screen.getByRole("button", { name: "From Theme Lab" }));
    fireEvent.click(await screen.findByRole("button", { name: "Use" }));
    fireEvent.change(screen.getByLabelText("Sectors"), { target: { value: "Power, Steel," } });
    fireEvent.click(screen.getByRole("button", { name: "Next: Schema" }));
    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/transition/frameworks/fw_00000000abcd/2"));
    expect(bodies.create).toMatchObject({ name: "Water stress", sectors: ["Power", "Steel"], theme: { source: "theme_lab", taxonomy_id: "tax_water", taxonomy_version: 2 } });
    expect(bodies.create.scoring).toBeUndefined();
    expect(await screen.findByLabelText("Schema")).toBeTruthy();
    expect((await stepItem("Schema")).getAttribute("aria-current")).toBe("step");
  });

  it("shows the six steps as a dot stepper in the left pane, with the step in the address and no numbered list in the page (AC-33)", async () => {
    renderAt("/transition/frameworks/fw_000000000001/2");
    expect(await screen.findByLabelText("Schema")).toBeTruthy();
    const pane = await screen.findByRole("complementary", { name: "Design Studio" });
    const items = within(pane).getAllByRole("listitem").filter((li) => li.closest("ol.dot-stepper"));
    expect(items.map((li) => li.textContent)).toEqual(["Theme", "Schema", "Barriers", "Scoring", "Rules", "Ratify and publish"]);
    expect(items.map((li) => li.getAttribute("aria-current"))).toEqual([null, "step", null, null, null, null]);
    expect(within(pane).getByRole("link", { name: "Scoring" }).getAttribute("href")).toBe("#/transition/frameworks/fw_000000000001/4");
    expect(within(pane).getByRole("link", { name: "Theme" }).getAttribute("href")).toBe("#/transition/frameworks/fw_000000000001");
    expect(screen.queryByRole("navigation", { name: "Steps" })).toBeNull();
    expect(document.querySelector("main ol.fw-steps, main .fw-n")).toBeNull();
  });

  it("names Design Studio once in the breadcrumb, and shows the Rating Architecture on step 4 only (AC-35, AC-36)", async () => {
    stored = [doc({ status: "draft", author: "analyst1", ratified_by: null })];
    renderAt("/transition/frameworks/fw_000000000001/4");
    expect(await screen.findByRole("heading", { level: 2, name: /Rating Architecture/ })).toBeTruthy();
    expect(within(screen.getByRole("navigation", { name: "Breadcrumb" })).getAllByText("Design Studio")).toHaveLength(1);
    expect(screen.getByRole("button", { name: "Open What-If" })).toBeTruthy();
    cleanup();
    renderAt("/transition/frameworks/fw_000000000001/3");
    await screen.findByRole("button", { name: "Next: Scoring" });
    expect(screen.queryByRole("heading", { name: /Rating Architecture/ })).toBeNull();
  });

  it("lists the criteria of the framework's project read-only and links to the Barriers page", async () => {
    // Replaces "saves a criterion typed under Regulation": criteria are edited on the Barriers page now (spec design-studio-part2, decision 18).
    stored = [doc({ status: "draft", author: "analyst1", ratified_by: null })];
    barrierRows = [{ code: "CLI-R1", sector: "Power", criterion: "Water permits", pillar: "regulation", status: "ratified", proposed: null }];
    renderAt("/transition/frameworks/fw_000000000001/3");
    const regulation = within(await screen.findByRole("region", { name: "Regulation" }));
    expect(await regulation.findByText("Water permits")).toBeTruthy();
    expect(regulation.getByText("CLI-R1")).toBeTruthy();
    expect(regulation.queryByRole("button", { name: "Add criterion" })).toBeNull();
    expect(screen.getByRole("link", { name: "Edit on the Barriers page" }).getAttribute("href")).toBe("#/transitionBarrier?fw=fw_000000000001");
    fireEvent.click(screen.getByRole("button", { name: "Next: Scoring" }));
    await screen.findByText("Total 100");
    expect(bodies.put).toBeUndefined();
  });

  it("files a bundled Demand & Economics criterion under a pillar on a Climate transition draft (AC-264)", async () => {
    stored = [doc({ framework_id: "fw_climate_transition", status: "draft", author: "analyst1", ratified_by: null })];
    barrierRows = [{ code: "STL-D1", sector: "Steel", criterion: "Green steel demand", pillar: "demand", status: "bundled", proposed: null }];
    renderAt("/transition/frameworks/fw_climate_transition/3");
    fireEvent.change(await screen.findByRole("combobox", { name: "Pillar" }), { target: { value: "economics" } });
    fireEvent.click(screen.getByRole("button", { name: "Next: Scoring" }));
    await screen.findByText("Total 100");
    expect(bodies.put.pillar_map).toEqual({ "STL-D1": "economics" });
  });

  it("adds a rule that reads feasibility", async () => {
    stored = [doc({ status: "draft", author: "analyst1", ratified_by: null })];
    renderAt("/transition/frameworks/fw_000000000001/4");
    fireEvent.click(await screen.findByRole("button", { name: "Add rule" }));
    fireEvent.change(screen.getByLabelText("Reads"), { target: { value: "feasibility" } });
    expect(within(screen.getByLabelText("Field")).getAllByRole("option").map((o) => o.textContent)).toEqual(["Feasibility", "Blocked share"]);
    fireEvent.change(screen.getByLabelText("Comparator"), { target: { value: "lt" } });
    fireEvent.change(screen.getByLabelText("Then"), { target: { value: "subtract" } });
    fireEvent.change(screen.getByLabelText("Value"), { target: { value: "45" } });
    fireEvent.change(screen.getByLabelText("Amount"), { target: { value: "10" } });
    fireEvent.click(screen.getByRole("button", { name: "Add this rule" }));
    const added = within(screen.getByRole("table", { name: "Scoring rules" })).getAllByRole("row")[2];
    expect(within(added).getByText("Feasibility < 45")).toBeTruthy();
    expect(within(added).getByText("Subtract 10")).toBeTruthy();
  });

  it("tries the draft's scoring on a company without saving it (AC-271)", async () => {
    stored = [doc({ status: "draft", author: "analyst1", ratified_by: null })];
    renderAt("/transition/frameworks/fw_000000000001/4");
    fireEvent.click(await screen.findByRole("button", { name: "Open What-If" }));
    await screen.findByRole("option", { name: "F2 Alpha" });
    fireEvent.change(await screen.findByLabelText("Try it on a company"), { target: { value: "f2a" } });
    const score = await screen.findByRole("list", { name: "Score" });
    expect(score.textContent?.endsWith("Final 60.0")).toBe(true);
    expect(Object.keys((bodies.try as { scoring: object }).scoring)).toEqual(["components", "rules", "grades"]);
    expect(calls.filter((c) => c.startsWith("PUT"))).toEqual([]);
  });

  it("shows the weight total in amber when it is not 100 and adds a rule that can move to the top", async () => {
    stored = [doc({ status: "draft", author: "analyst1", ratified_by: null })];
    renderAt("/transition/frameworks/fw_000000000001/4");
    expect((await screen.findByText("Total 100")).getAttribute("data-warn")).toBeNull();
    fireEvent.change(screen.getByLabelText("Ambition weight"), { target: { value: "35" } });
    expect(screen.getByText("Total 110").getAttribute("data-warn")).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: "Add rule" }));
    fireEvent.change(screen.getByLabelText("Reads"), { target: { value: "indicator" } }); // "metric" is not offered: the engine gives it no value
    await screen.findByRole("option", { name: "Target scope" });
    fireEvent.change(screen.getByLabelText("Comparator"), { target: { value: "gt" } });
    fireEvent.change(screen.getByLabelText("Then"), { target: { value: "subtract" } });
    const add = screen.getByRole("button", { name: "Add this rule" }) as HTMLButtonElement;
    expect(add.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Value"), { target: { value: "600" } });
    expect(add.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Amount"), { target: { value: "10" } });
    expect(add.disabled).toBe(false);
    fireEvent.click(add);
    fireEvent.click(screen.getByRole("button", { name: "Move rule 2 up" }));
    const first = within(screen.getByRole("table", { name: "Scoring rules" })).getAllByRole("row")[1];
    expect(within(first).getByText("Target scope > 600")).toBeTruthy();
    expect(within(first).getByText("Subtract 10")).toBeTruthy();
  });

  it("locks a live version, hides the add buttons and starts a new version on request", async () => {
    renderAt("/transition/frameworks/fw_000000000001");
    const button = await screen.findByRole("button", { name: "Edit as new version" });
    expect(screen.getByLabelText("Name")).toHaveProperty("disabled", true);
    for (const next of ["Schema", "Barriers", "Scoring"]) fireEvent.click(await screen.findByRole("button", { name: `Next: ${next}` }));
    await screen.findByLabelText("Ambition weight");
    expect(screen.queryByRole("button", { name: "Add rule" })).toBeNull();
    expect(screen.queryByLabelText("Try it on a company")).toBeNull();
    await waitFor(() => expect(button).toHaveProperty("disabled", false));
    fireEvent.click(button);
    await waitFor(() => expect(calls).toContain("POST /api/design-studio/frameworks/fw_000000000001/versions"));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Edit as new version" })).toBeNull());
  });

  it("submits a draft, then shows the waiting line to its author", async () => {
    stored = [doc({ status: "draft", author: "analyst1", ratified_by: null, sectors: ["Power"] })];
    renderAt("/transition/frameworks/fw_000000000001/6");
    expect(await screen.findByText("Climate transition v1: schema Transition plan indicators, 0 barrier criteria, 1 rules.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Submit for ratification" }));
    expect(await screen.findByText("Waiting for a second person to ratify.")).toBeTruthy();
  });

  it("lets a second approver ratify and then reads the live line", async () => {
    role = "approver";
    stored = [doc({ status: "to_ratify", author: "analyst1", ratified_by: null })];
    renderAt("/transition/frameworks/fw_000000000001/6");
    expect(await screen.findByRole("button", { name: "Return to author" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Ratify" }));
    expect(await screen.findByText("Live since 2026-12-13, ratified by approver1.")).toBeTruthy();
  });

  it("does not let an approver ratify their own submission", async () => {
    role = "approver";
    stored = [doc({ status: "to_ratify", author: "approver1", ratified_by: null })];
    renderAt("/transition/frameworks/fw_000000000001/6");
    expect(await screen.findByText("Waiting for a second person to ratify.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Ratify" })).toBeNull();
  });
});

describe("lib/frameworks", () => {
  const rule = (over: Partial<ScoringRule>): ScoringRule => ({ reads: "metric", field: "waci", comparator: "gt", value: 600, action: "subtract", amount: 10, ...over });
  it("reads a comma list, trimmed and without empty parts", () => {
    expect(parseList(" Power, Steel,, ")).toEqual(["Power", "Steel"]);
  });
  it("adds the component weights", () => {
    expect(weightTotal(DEFAULT_SCORING as Framework["scoring"])).toBe(100);
  });
  it("words a rule's condition and action", () => {
    const names = { waci: "Weighted average carbon intensity" };
    expect(whenText(rule({}), names)).toBe("Weighted average carbon intensity > 600");
    expect(whenText(rule({ reads: "barrier", field: "any_pillar", comparator: "eq", value: "blocks" }), names)).toBe("Any pillar = blocks");
    expect(whenText(rule({ reads: "feasibility", field: "blocked_share_pct", comparator: "gte", value: 50 }), names)).toBe("Blocked share ≥ 50");
    expect(whenText(rule({ reads: "indicator", field: "tp_target_scope", comparator: "missing", value: null }), { tp_target_scope: "Target scope" })).toBe("Target scope is missing");
    expect(thenText(rule({ action: "set_grade", amount: "C" }))).toBe("Set the grade to C");
    expect(thenText(rule({ action: "cap", amount: 55 }))).toBe("Cap the score at 55");
  });
});
