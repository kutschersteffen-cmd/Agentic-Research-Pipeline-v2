// Theme Lab unified Slice 5 tests: Four-Eyes RBAC (AC-11, AC-12), mandatory override rationale (AC-20),
// fork after ratification (AC-19), and MNPI-redacted export (AC-23, AC-24).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { setMe } from "../src/lib/auth";
import { GovernanceControls } from "../src/components/GovernanceControls";
import type { components } from "../src/api/schema.gen";

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const urlOf = (i: RequestInfo | URL) => (typeof i === "string" ? i : i instanceof URL ? i.toString() : i.url);

type Workspace = components["schemas"]["ThemeWorkspace"];

const makeWorkspace = (over: Partial<Workspace> = {}): Workspace => ({
  taxonomy_id: "tax_h2",
  version: 0,
  sources: ["IEA"],
  graph_enabled: true,
  roles: ["Core"],
  depth: 2,
  descoped_activity_ids: [],
  regions_excluded: [],
  sectors_excluded: [],
  market_cap_min_usd_m: null,
  market_cap_max_usd_m: null,
  inclusion_rules: [],
  exclusion_rules: [],
  universe_source_id: null,
  data_rules: [],
  lifecycle_state: "draft",
  taxonomy_version: 1,
  submitted_by: null,
  ratified_by: null,
  ratified_at: null,
  override_log: [],
  mnpi_doc_ids: [],
  updated_by: null,
  updated_at: null,
  ...over,
});

beforeEach(() => {
  vi.stubGlobal("matchMedia", (q: string) => ({
    matches: false,
    media: q,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }));
});

afterEach(() => {
  cleanup();
  setMe(null);
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("AC-11, AC-12, AC-20, AC-23: GovernanceControls lifecycle, Four-Eyes RBAC, overrides & MNPI export", () => {
  it("hides write controls for viewer role", () => {
    setMe({ user_id: "u_view", name: "Viewer", role: "viewer" });
    render(<GovernanceControls taxonomyId="tax_h2" initialWorkspace={makeWorkspace()} companyCount={5} />);
    expect(screen.queryByRole("button", { name: "Submit for review" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Record override" })).toBeNull();
    expect(screen.getByRole("button", { name: "Export CSV" })).toBeTruthy();
  });

  it("lets the dev sign-in ratify what it submitted itself", () => {
    setMe({ user_id: "dev", name: "dev", role: "approver", approves_own: true });
    render(<GovernanceControls taxonomyId="tax_h2" initialWorkspace={makeWorkspace({ lifecycle_state: "in_review", submitted_by: "dev" })} companyCount={5} />);
    expect(screen.getByText(/Submit it for review here, then ratify it\./)).toBeTruthy();
    expect(screen.getByRole("button", { name: /ratify/i }).hasAttribute("disabled")).toBe(false);
  });

  it("enforces mandatory rationale, runs full submit -> Four-Eyes ratify -> fork lifecycle, and exports with MNPI redaction", async () => {
    let failExport = false;
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = new URL(urlOf(input), "http://localhost");
        const body = JSON.parse(input instanceof Request ? await input.clone().text() : String(init?.body ?? "{}"));
        if (url.pathname.endsWith("/override")) {
          return json(
            makeWorkspace({
              version: 1,
              override_log: [
                {
                  override_id: "ovr_1",
                  company_id: body.company_id,
                  old_tier: body.old_tier,
                  new_tier: body.new_tier,
                  rationale: body.rationale,
                  actor: "analyst_1",
                  mnpi: body.mnpi,
                },
              ],
            }),
          );
        }
        if (url.pathname.endsWith("/submit")) {
          return json(makeWorkspace({ version: 2, lifecycle_state: "in_review", submitted_by: "analyst_1" }));
        }
        if (url.pathname.endsWith("/ratify")) {
          return json(
            makeWorkspace({
              version: 3,
              lifecycle_state: "ratified",
              submitted_by: "analyst_1",
              ratified_by: "approver_2",
            }),
          );
        }
        if (url.pathname.endsWith("/fork")) {
          return json(makeWorkspace({ version: 4, lifecycle_state: "draft", taxonomy_version: 2 }));
        }
        if (url.pathname.endsWith("/export")) {
          if (failExport) return json({ detail: "Export failed" }, 500);
          return json({
            taxonomy_id: "tax_h2",
            taxonomy_version: 1,
            ratified_at: null,
            audience: body.audience,
            redacted_count: body.audience === "public" ? 1 : 0,
            rows: [{ company_id: "c1", name: "Restricted", mnpi: true }],
            csv: "ISIN,LEI\n",
          });
        }
        return json({ detail: "not found" }, 404);
      }),
    );

    // 1. Analyst records override (blank rationale blocked first!)
    setMe({ user_id: "analyst_1", name: "Analyst", role: "analyst" });
    const { rerender } = render(
      <GovernanceControls
        taxonomyId="tax_h2"
        initialWorkspace={makeWorkspace()}
        companyCount={5}
        exportRows={[{ company_id: "c1", name: "Restricted", isin: "", lei: "", exposure: "High", role: "", provenance: "", quote: "MNPI", filing_url: "", mnpi: true, stale: false }]}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Record override" }));
    expect(screen.getByRole("alert").textContent).toContain("Override rationale is required");

    fireEvent.change(screen.getByLabelText("Override rationale"), { target: { value: "Confirmed 61% revenue." } });
    fireEvent.click(screen.getByRole("button", { name: "Record override" }));
    expect(screen.getByRole("alert").textContent).toContain("Name the company to override"); // no default company

    fireEvent.change(screen.getByLabelText("Company ID"), { target: { value: "c_nel" } });
    fireEvent.change(screen.getByLabelText("From tier"), { target: { value: "Medium" } });
    fireEvent.change(screen.getByLabelText("To tier"), { target: { value: "High" } });
    fireEvent.click(screen.getByLabelText("MNPI restricted"));
    fireEvent.change(screen.getByLabelText("Override rationale"), { target: { value: "Confirmed 61% revenue." } });
    fireEvent.click(screen.getByRole("button", { name: "Record override" }));

    const audit = await screen.findByRole("list", { name: "Override audit trail" });
    expect(audit.textContent).toContain("c_nel");
    expect(audit.textContent).toContain("MNPI");

    // 2. Analyst submits for review
    fireEvent.click(screen.getByRole("button", { name: "Submit for review" }));
    await waitFor(() => expect(screen.getByText(/In Review · v1 · submitted by analyst_1/)).toBeTruthy());

    // 3. Same user as approver cannot self-ratify (Four-Eyes!)
    setMe({ user_id: "analyst_1", name: "Same", role: "approver" });
    rerender(<GovernanceControls taxonomyId="tax_h2" initialWorkspace={makeWorkspace()} companyCount={5} />);
    expect((screen.getByRole("button", { name: "Ratify v1" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText(/another approver must ratify/)).toBeTruthy();

    // 4. Independent approver ratifies and forks v2 draft
    setMe({ user_id: "approver_2", name: "Approver", role: "approver" });
    rerender(<GovernanceControls taxonomyId="tax_h2" initialWorkspace={makeWorkspace()} companyCount={5} />);
    fireEvent.click(screen.getByRole("button", { name: "Ratify v1" }));
    await waitFor(() => expect(screen.getByText(/Ratified · v1/)).toBeTruthy());

    fireEvent.click(screen.getByRole("button", { name: "Fork v2 draft" }));
    await waitFor(() => expect(screen.getByText(/Draft · v2/)).toBeTruthy());

    // 5. MNPI redacted export + error path
    fireEvent.click(screen.getByRole("button", { name: "Export CSV" }));
    expect(await screen.findByText(/1 MNPI rows redacted/)).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Export audience"), { target: { value: "internal" } });
    failExport = true;
    fireEvent.click(screen.getByRole("button", { name: "Export CSV" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Export failed");
  });
});
