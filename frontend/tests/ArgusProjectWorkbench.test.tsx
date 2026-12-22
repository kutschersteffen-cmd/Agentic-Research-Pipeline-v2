// Argus projects, slice 6 (spec argus-projects): the workbench page, AC-77 to AC-79.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { PanelHost } from "./PanelHost";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import type { DryRun, Project } from "../src/lib/argusProjects";
import { ArgusProject } from "../src/pages/ArgusProject";
import type { ArgusProfileOverrides, ArgusProfileSettings, DataPointSchema } from "../src/types";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const NONE = { mode: null, passages_per_field: null, batch_size: null, send_below_score: null, model: null, ocr: null, cost_limit_usd: null, run_review: null, parser: null, search: null, reranker: null, rerank_candidates: null, verifier_model: null, adjudicator_model: null } as ArgusProfileOverrides;
const STANDARD = { mode: "normal", passages_per_field: 12, batch_size: 0, send_below_score: 0.6, model: null, ocr: "auto", cost_limit_usd: 25, run_review: true, parser: null, search: null, reranker: null, rerank_candidates: null, verifier_model: null, adjudicator_model: null } as ArgusProfileSettings;
const NAMES: Record<string, string> = { c1: "Acme", c2: "Beta", c3: "Gamma", c4: "Delta", c5: "Eta", c6: "Zeta" };
const project = (over: Partial<Project> = {}): Project => ({ project_id: "esg", name: "ESG", universe: ["c1", "c2", "c3", "c4"], document_kinds: [], settings: NONE, schema_ref: { schema_id: "esg__s", version: 1 }, source_schema_ref: null, review: { sample_pct: 0, always_review_fields: [] }, rev: 1, ...over });
const SCHEMA = { schema_id: "esg__s", name: "ESG: Climate", description: "", version: 1, release_flag: true, created_at: "2026-12-21T10:00:00Z", fields: [{ field_id: "f1", name: "Emissions", unit: "t", description: "", type: "number", check_config: { max_value: 100 }, rules: [] }] } as unknown as DataPointSchema;
const cell = (value: number | null, route: string | null, failed: string[] = []) => ({ value, route, failed_checks: failed });
const dryRun = (status: DryRun["status"]): DryRun => ({
  workbench_id: "wb_1", status,
  variants: { A: { run_id: "ra", cost_usd: 0.5, counts: status === "done" ? { values: 3, review: 0, failed: 0 } : null }, B: { run_id: "rb", cost_usd: 0.75, counts: status === "done" ? { values: 3, review: 1, failed: 0 } : null } },
  rows: status === "done" ? [
    { company_id: "c1", company: "Acme", field_id: "f1", field: "Emissions", a: cell(10, "auto_accept"), b: cell(10, "auto_accept"), differs: false, reference: null },
    { company_id: "c2", company: "Beta", field_id: "f1", field: "Emissions", a: cell(20, "auto_accept"), b: cell(20, "review", ["plausibility.range"]), differs: true, reference: { value: 20, a_matches: true, b_matches: true } },
  ] : [],
});

interface World { current: Project; run: DryRun["status"]; me?: string; calls: { method: string; path: string; body?: unknown }[]; startError?: string; adoptsRules?: boolean }
function stub(w: World) {
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const req = input instanceof Request ? input : null;
    const url = new URL(req ? req.url : String(input), "http://x");
    const method = (req?.method ?? init?.method ?? "GET").toUpperCase();
    const raw = req && method !== "GET" ? await req.clone().text() : init?.body;
    const body = raw ? JSON.parse(String(raw)) : undefined;
    const path = url.pathname;
    w.calls.push({ method, path, body });
    if (path === "/api/me") return json({ user_id: "u1", role: w.me ?? "analyst", name: "Alice" });
    if (path === "/api/argus/projects") return json({ projects: [] });
    if (path === "/api/argus/projects/esg") return json(w.current);
    if (path === "/api/argus/projects/esg/results") return json({ year: 2025, fields: [{ field_id: "f1", name: "Emissions", unit: "t" }], rows: [] });
    if (path === "/api/extraction/schemas/esg__s") {
      const v = Number(url.searchParams.get("version") ?? 1);
      return json(v === 1 ? SCHEMA : ({ ...SCHEMA, version: v, fields: SCHEMA.fields.map((f) => ({ ...f, check_config: { ...f.check_config, max_value: 80 } })) } as DataPointSchema));
    }
    if (path === "/api/argus/profiles") return json({ profiles: [{ name: "Standard", default: true, settings: STANDARD }] });
    if (path === "/api/argus/projects/esg/workbench" && method === "POST") {
      if (w.startError) return json({ detail: w.startError }, 422);
      return json({ workbench_id: "wb_1", status: "running" }, 202);
    }
    if (path === "/api/argus/projects/esg/workbench/wb_1/adopt") {
      w.current = { ...w.current, settings: { ...w.current.settings, cost_limit_usd: 10 }, schema_ref: w.adoptsRules ? { schema_id: "esg__s", version: 2 } : w.current.schema_ref, rev: w.current.rev + 1 };
      return json(w.current);
    }
    if (path === "/api/argus/projects/esg/workbench/wb_1") return json(dryRun(w.run));
    const company = /^\/api\/companies\/(c\d)$/.exec(path);
    if (company) return json({ id: company[1], name: NAMES[company[1]] });
    return json({});
  }));
}
const world = (over: Partial<World> = {}): World => ({ current: project(), run: "done", calls: [], ...over });
const mount = (w: World) => {
  stub(w);
  return render(<QueryClientProvider client={createQueryClient()}><PanelHost><ArgusProject params={["esg", "workbench"]} search="" /></PanelHost></QueryClientProvider>);
};
const choose = async (...names: string[]) => { for (const n of names) fireEvent.click(await screen.findByRole("button", { name: n })); };

afterEach(() => {
  sessionStorage.clear();
  setMe(null);
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

describe("the workbench page", () => {
  it("AC-77: with 2 companies chosen, Run dry run is disabled and says to choose 3 to 5", async () => {
    mount(world());
    await choose("Acme", "Beta");
    expect(screen.getByText("Choose 3 to 5 companies.")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Run dry run" }) as HTMLButtonElement).disabled).toBe(true);
    await choose("Gamma");
    await waitFor(() => expect((screen.getByRole("button", { name: "Run dry run" }) as HTMLButtonElement).disabled).toBe(false));
    expect(screen.queryByText("Choose 3 to 5 companies.")).toBeNull();
  });

  it("is disabled again for a sixth company", async () => {
    mount(world({ current: project({ universe: ["c1", "c2", "c3", "c4", "c5", "c6"] }) }));
    await choose("Acme", "Beta", "Gamma", "Delta", "Eta");
    expect((screen.getByRole("button", { name: "Run dry run" }) as HTMLButtonElement).disabled).toBe(false);
    await choose("Zeta");
    expect(screen.getByText("Choose 3 to 5 companies.")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Run dry run" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("is disabled for a project without a schema", async () => {
    mount(world({ current: project({ schema_ref: null }) }));
    await choose("Acme", "Beta", "Gamma");
    expect((screen.getByRole("button", { name: "Run dry run" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText("This project has no schema yet. Copy one first.")).toBeTruthy();
  });

  it("Adopt takes the candidate the dry run started with: a changed form disables it until the next run", async () => {
    const w = world();
    mount(w);
    await choose("Acme", "Beta", "Gamma");
    fireEvent.change(await screen.findByLabelText("Cost limit for the candidate"), { target: { value: "10" } });
    fireEvent.click(screen.getByRole("button", { name: "Run dry run" }));
    const adopt = await screen.findByRole("button", { name: "Adopt candidate" });
    expect((adopt as HTMLButtonElement).disabled).toBe(false);
    fireEvent.change(screen.getByLabelText("Cost limit for the candidate"), { target: { value: "20" } });
    await waitFor(() => expect((screen.getByRole("button", { name: "Adopt candidate" }) as HTMLButtonElement).disabled).toBe(true));
    expect(screen.getByText("The candidate changed since this dry run. Run it again to adopt it.")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Cost limit for the candidate"), { target: { value: "10" } });
    await waitFor(() => expect((screen.getByRole("button", { name: "Adopt candidate" }) as HTMLButtonElement).disabled).toBe(false));
  });

  it("a candidate number that is out of range is not taken, and leaving the box empties it again", async () => {
    const w = world();
    mount(w);
    const box = (await screen.findByLabelText("Cost limit for the candidate")) as HTMLInputElement;
    fireEvent.change(box, { target: { value: "0" } });
    expect(box.value).toBe("0");
    fireEvent.blur(box);
    expect(box.value).toBe("");
    expect(box.placeholder).toBe("Current: 25");
  });

  it("a dry run survives leaving the page: the form and the result come back", async () => {
    const w = world();
    mount(w);
    await choose("Acme", "Beta", "Gamma");
    fireEvent.change(await screen.findByLabelText("Cost limit for the candidate"), { target: { value: "10" } });
    fireEvent.click(screen.getByRole("button", { name: "Run dry run" }));
    await screen.findByRole("button", { name: "Adopt candidate" });
    cleanup();
    mount(w);
    expect(await screen.findByRole("button", { name: "Adopt candidate" })).toBeTruthy();
    expect((screen.getByLabelText("Cost limit for the candidate") as HTMLInputElement).value).toBe("10");
    expect(screen.getByRole("button", { name: "Acme" }).getAttribute("aria-pressed")).toBe("true");
  });

  it("AC-78: runs, shows the result, adopts the candidate", async () => {
    const w = world();
    mount(w);
    await choose("Acme", "Beta", "Gamma");
    fireEvent.change(await screen.findByLabelText("Cost limit for the candidate"), { target: { value: "10" } });
    fireEvent.click(screen.getByRole("button", { name: "Run dry run" }));
    await waitFor(() => expect(w.calls.some((c) => c.method === "POST" && c.path === "/api/argus/projects/esg/workbench")).toBe(true));
    const post = w.calls.find((c) => c.method === "POST" && c.path === "/api/argus/projects/esg/workbench")!;
    expect(post.body).toEqual({ companies: ["c1", "c2", "c3"], variant: { settings: expect.objectContaining({ cost_limit_usd: 10 }), review: null, rules: null } });
    fireEvent.click(await screen.findByRole("button", { name: "Adopt candidate" }));
    await waitFor(() => expect(screen.getByText(/Adopted\./)).toBeTruthy());
    expect(w.calls.some((c) => c.path === "/api/argus/projects/esg/workbench/wb_1/adopt" && (c.body as { variant: string }).variant === "B")).toBe(true);
    expect(w.current.settings.cost_limit_usd).toBe(10);
  });

  it("sends the review rules only when they differ from the project's", async () => {
    const w = world();
    mount(w);
    await choose("Acme", "Beta", "Gamma");
    fireEvent.change(await screen.findByLabelText(/Sample of automatically accepted values/), { target: { value: "100" } });
    fireEvent.click(await screen.findByRole("button", { name: "Emissions" }));
    fireEvent.click(screen.getByRole("button", { name: "Run dry run" }));
    await waitFor(() => expect(w.calls.some((c) => c.method === "POST" && c.path.endsWith("/workbench"))).toBe(true));
    const post = w.calls.find((c) => c.method === "POST" && c.path.endsWith("/workbench"))!;
    expect(post.body).toMatchObject({ variant: { settings: null, review: { sample_pct: 100, always_review_fields: ["f1"] } } });
  });

  it("sends field rule changes as the candidate's rules, and none when the schema is untouched", async () => {
    const w = world();
    mount(w);
    await choose("Acme", "Beta", "Gamma");
    const max = (await screen.findByLabelText("Maximum for Emissions")) as HTMLInputElement;
    expect(max.value).toBe("100");
    fireEvent.change(max, { target: { value: "80" } });
    fireEvent.click(screen.getByRole("button", { name: "Run dry run" }));
    await waitFor(() => expect(w.calls.some((c) => c.method === "POST" && c.path.endsWith("/workbench"))).toBe(true));
    const post = w.calls.find((c) => c.method === "POST" && c.path.endsWith("/workbench"))!;
    expect(post.body).toMatchObject({ variant: { settings: null, review: null, rules: { fields: { f1: { check_config: { max_value: 80 } } } } } });
    expect(w.calls.some((c) => c.path === "/api/argus/projects/esg/schema/rules")).toBe(false);
  });

  it("a rule change after the dry run disables Adopt until it runs again, and survives leaving the page", async () => {
    const w = world();
    mount(w);
    await choose("Acme", "Beta", "Gamma");
    fireEvent.change(await screen.findByLabelText("Maximum for Emissions"), { target: { value: "80" } });
    fireEvent.click(screen.getByRole("button", { name: "Run dry run" }));
    await screen.findByRole("button", { name: "Adopt candidate" });
    fireEvent.change(screen.getByLabelText("Maximum for Emissions"), { target: { value: "70" } });
    await waitFor(() => expect((screen.getByRole("button", { name: "Adopt candidate" }) as HTMLButtonElement).disabled).toBe(true));
    fireEvent.change(screen.getByLabelText("Maximum for Emissions"), { target: { value: "80" } });
    await waitFor(() => expect((screen.getByRole("button", { name: "Adopt candidate" }) as HTMLButtonElement).disabled).toBe(false));
    cleanup();
    mount(w);
    expect(((await screen.findByLabelText("Maximum for Emissions")) as HTMLInputElement).value).toBe("80");
    expect((await screen.findByRole("button", { name: "Adopt candidate" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("after adopting a rule change the table shows the adopted rules and the next dry run does not send them back", async () => {
    const w = world({ adoptsRules: true });
    mount(w);
    await choose("Acme", "Beta", "Gamma");
    fireEvent.change(await screen.findByLabelText("Maximum for Emissions"), { target: { value: "80" } });
    expect(await screen.findByText("Candidate changes rules for 1 field: Emissions.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Run dry run" }));
    fireEvent.click(await screen.findByRole("button", { name: "Adopt candidate" }));
    await waitFor(() => expect(screen.getByText(/Adopted\./)).toBeTruthy());
    await waitFor(() => expect((screen.getByLabelText("Maximum for Emissions") as HTMLInputElement).value).toBe("80"));
    expect(screen.queryByText(/Candidate changes rules/)).toBeNull();
    fireEvent.change(screen.getByLabelText("Cost limit for the candidate"), { target: { value: "20" } });
    fireEvent.click(screen.getByRole("button", { name: "Run dry run" }));
    await waitFor(() => expect(w.calls.filter((c) => c.method === "POST" && c.path.endsWith("/workbench")).length).toBe(2));
    const second = w.calls.filter((c) => c.method === "POST" && c.path.endsWith("/workbench"))[1];
    expect(second.body).toMatchObject({ variant: { rules: null } });
  });

  it("a viewer sees the field rules but cannot change them", async () => {
    setMe({ user_id: "u1", role: "viewer", name: "V" } as never);
    mount(world({ me: "viewer" }));
    expect(((await screen.findByLabelText("Maximum for Emissions")) as HTMLInputElement).disabled).toBe(true);
  });

  it("AC-79: differing rows say differs; cost and counts show for both variants", async () => {
    mount(world());
    await choose("Acme", "Beta", "Gamma");
    fireEvent.click(screen.getByRole("button", { name: "Run dry run" }));
    const result = await screen.findByRole("region", { name: "Dry run result" });
    const rows = within(result).getAllByRole("row").slice(1);
    expect(rows).toHaveLength(2);
    expect(within(rows[0]).queryByText("differs")).toBeNull();
    expect(within(rows[1]).getByText("differs")).toBeTruthy();
    expect(within(rows[1]).getByText("fails plausibility.range")).toBeTruthy();
    const figures = within(screen.getByRole("region", { name: "Cost and counts" }));
    expect(figures.getByText("$0.50")).toBeTruthy();
    expect(figures.getByText("$0.75")).toBeTruthy();
    fireEvent.click(screen.getByLabelText("Only rows that differ"));
    expect(within(screen.getByRole("region", { name: "Dry run result" })).getAllByRole("row")).toHaveLength(2);
  });

  it("a running dry run shows progress and no adopt; a failed one says so", async () => {
    const running = world({ run: "running" });
    mount(running);
    await choose("Acme", "Beta", "Gamma");
    fireEvent.click(screen.getByRole("button", { name: "Run dry run" }));
    expect(await screen.findByText(/The dry run is working on 3 companies/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Adopt candidate" })).toBeNull();
    cleanup();
    mount(world({ run: "failed" }));
    await choose("Acme", "Beta", "Gamma");
    fireEvent.click(screen.getByRole("button", { name: "Run dry run" }));
    expect((await screen.findByRole("alert")).textContent).toMatch(/The dry run failed/);
  });

  it("shows the server's reason when the dry run cannot start", async () => {
    mount(world({ startError: "Gamma has no indexed documents." }));
    await choose("Acme", "Beta", "Gamma");
    fireEvent.click(screen.getByRole("button", { name: "Run dry run" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Gamma has no indexed documents.");
  });

  it("a viewer can read but not run", async () => {
    setMe({ user_id: "u1", role: "viewer", name: "V" } as never);
    mount(world({ me: "viewer" }));
    expect(await screen.findByText("Only analysts can run a dry run.")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Run dry run" }) as HTMLButtonElement).disabled).toBe(true);
  });
});
