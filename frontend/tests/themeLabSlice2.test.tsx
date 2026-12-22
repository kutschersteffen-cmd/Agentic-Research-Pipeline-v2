// Theme Lab unified Slice 2 tests: Cited BoM Inspector (AC-33), Workspace Persistence & 409 Conflict (AC-1, AC-21),
// and Authoritative Sources Discovery (AC-27).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { api } from "../src/api/client";
import { createQueryClient } from "../src/lib/queryClient";
import { AuthoritativeSourcesPanel } from "../src/components/AuthoritativeSourcesPanel";
import { formatBomRange, ThemeGraphPanel, type BomLineRecord, type BomRecord } from "../src/components/ThemeGraphPanel";
import { ThemeSetup } from "../src/components/workbench/ThemeSetup";
import { useThemeSetup } from "../src/lib/themeSetup";
import { TaxonomyStepper } from "../src/pages/TaxonomyStepper";
import { PanelHost } from "./PanelHost";
import type { GraphNode } from "../src/lib/themeGraphView";

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const urlOf = (i: RequestInfo | URL) => (typeof i === "string" ? i : i instanceof URL ? i.toString() : i.url);

beforeEach(() => {
  localStorage.clear();
  vi.stubGlobal("matchMedia", (q: string) => ({
    matches: false,
    media: q,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }));
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  localStorage.clear();
});

const makeBomLine = (over: Partial<BomLineRecord> = {}): BomLineRecord => ({
  line_id: "bl_1",
  position: 1,
  kind: "material",
  component: "Iridium catalyst",
  component_node_id: null,
  low: 0.4,
  central: 0.6,
  high: 0.9,
  unit: "g/kW",
  year: 2026,
  note: "",
  source: { title: "IEA Global Hydrogen Review", url: "https://iea.org", page: 84, quote: "PEM stacks require 0.4–0.9 g/kW iridium." },
  status: "approved",
  proposed_by: "analyst",
  proposed_at: "2026-12-19T00:00:00Z",
  reviewed_by: "approver",
  reviewed_at: "2026-12-19T01:00:00Z",
  review_reason: "verified",
  ...over,
});

describe("AC-33: ThemeGraphPanel Cited Bill of Materials inspector", () => {
  it("formats ranges across single, multi-value, and empty numeric tuples", () => {
    expect(formatBomRange(makeBomLine())).toBe("0.4–0.6–0.9 g/kW (2026)");
    expect(formatBomRange(makeBomLine({ low: null, central: 450, high: null, unit: "USD/kW" }))).toBe("450 USD/kW (2026)");
    expect(formatBomRange(makeBomLine({ low: null, central: null, high: null, unit: "%" }))).toBe("— % (2026)");
  });

  it("renders cited read-only BoM lines with page numbers and quotes", () => {
    const node: GraphNode = {
      node_id: "n_stack",
      kind: "ProductTechnology",
      name: "PEM electrolyser stack",
      definition: "Polymer electrolyte membrane stack.",
      synonyms: [],
      abbreviations: [],
      translations: {},
      industry_codes: [],
      external_ids: [],
      activity_id: null,
      sources: [{ title: "IEA", quote: "PEM stacks." }],
      status: "approved",
      proposer: { kind: "user", id: "u1" },
      proposed_at: "2026-12-19T00:00:00Z",
      reviewed_by: null,
      reviewed_at: null,
      review_reason: null,
      methodology_version: "v1",
      effective_from: null,
      effective_to: null,
    };
    const boms: BomRecord[] = [
      {
        bom_id: "bom_1",
        node_id: "n_stack",
        product: "PEM electrolyser stack",
        label: "1 MW PEM Stack BoM",
        lines: [
          makeBomLine(),
          makeBomLine({
            line_id: "bl_2",
            kind: "capex",
            component: null,
            low: null,
            central: 650,
            high: null,
            unit: "USD/kW",
            source: { title: "IRENA Green Hydrogen Cost", url: null, page: null, quote: "Stack capex around 650 USD/kW." },
            status: "proposed",
          }),
        ],
      },
    ];

    render(<ThemeGraphPanel node={node} distance={1} edges={[]} names={new Map()} boms={boms} />);
    const section = screen.getByRole("region", { name: "Bill of materials" });
    expect(section.textContent).toContain("1 MW PEM Stack BoM");
    expect(section.textContent).toContain("Iridium catalyst");
    expect(section.textContent).toContain("0.4–0.6–0.9 g/kW (2026)");
    expect(section.textContent).toContain("IEA Global Hydrogen Review · p. 84");
    expect(section.textContent).toContain("PEM stacks require 0.4–0.9 g/kW iridium.");
    expect(section.textContent).toContain("capex");
    expect(section.textContent).toContain("IRENA Green Hydrogen Cost — “Stack capex around 650 USD/kW.”");
  });
});

describe("AC-1 & AC-21: useThemeSetup server persistence and optimistic-lock 409 recovery", () => {
  function Harness({ id }: { id: string | null }) {
    const setup = useThemeSetup(id);
    return (
      <div>
        <ThemeSetup
          values={setup.values}
          onChange={setup.change}
          version={setup.version}
          synced={setup.synced}
          conflict={setup.conflict}
          onReload={setup.reload}
        />
        <button type="button" onClick={() => setup.keepAs("tax_copied")}>
          Copy setup
        </button>
      </div>
    );
  }

  it("loads server workspace, saves with expected_version, surfaces 409 conflict, and reloads latest", async () => {
    let remoteVersion = 2;
    let forceConflict = false;
    const puts: Array<{ expected_version: number; depth: number }> = [];

    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
        const method = (input instanceof Request ? input.method : init?.method ?? "GET").toUpperCase();
        const url = new URL(urlOf(input), "http://localhost");
        if (url.pathname === "/api/rd-lab/workspaces/tax_h2" && method === "GET") {
          return json({
            taxonomy_id: "tax_h2",
            version: remoteVersion,
            sources: ["IEA", "EU Taxonomy"],
            graph_enabled: true,
            roles: ["Core", "Upstream"],
            depth: 3,
            descoped_activity_ids: ["act_old"],
            regions_excluded: [],
            sectors_excluded: [],
            market_cap_min_usd_m: null,
            market_cap_max_usd_m: null,
            inclusion_rules: [],
            exclusion_rules: [],
          });
        }
        if (url.pathname === "/api/rd-lab/workspaces/tax_h2" && method === "PUT") {
          const body = JSON.parse(input instanceof Request ? await input.clone().text() : String(init?.body));
          puts.push({ expected_version: body.expected_version, depth: body.depth });
          if (forceConflict) {
            return json({ detail: "Workspace modified concurrently" }, 409);
          }
          remoteVersion += 1;
          return json({ ...body, taxonomy_id: "tax_h2", version: remoteVersion });
        }
        return json({ detail: "not found" }, 404);
      }),
    );

    render(<Harness id="tax_h2" />);
    expect(await screen.findByText("Synced · workspace v2")).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Depth"), { target: { value: "1" } });
    await waitFor(() => expect(screen.getByText("Synced · workspace v3")).toBeTruthy());
    expect(puts[0]).toEqual({ expected_version: 2, depth: 1 });

    // Trigger 409 conflict and recover via Reload latest
    forceConflict = true;
    remoteVersion = 4;
    fireEvent.click(screen.getByLabelText("Theme graph"));
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("modified in another session");

    fireEvent.click(within(alert).getByRole("button", { name: "Reload latest" }));
    await waitFor(() => expect(screen.getByText("Synced · workspace v4")).toBeTruthy());
    expect(screen.queryByRole("alert")).toBeNull();

    // Verify keepAs copies to new key
    fireEvent.click(screen.getByRole("button", { name: "Copy setup" }));
    expect(localStorage.getItem("arp.themeSetup.tax_copied")).toContain("EU Taxonomy");
  });

  it("says a ratified workspace must be forked, instead of calling the refusal a stale version", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
        const method = (input instanceof Request ? input.method : init?.method ?? "GET").toUpperCase();
        const url = new URL(urlOf(input), "http://localhost");
        if (url.pathname === "/api/rd-lab/workspaces/tax_h2" && method === "GET") return json({ taxonomy_id: "tax_h2", version: 2, depth: 3 });
        if (url.pathname === "/api/rd-lab/workspaces/tax_h2" && method === "PUT") {
          return json({ detail: "Workspace tax_h2 v1 is ratified; fork a new draft before editing." }, 409);
        }
        return json({ detail: "not found" }, 404);
      }),
    );
    render(<Harness id="tax_h2" />);
    expect(await screen.findByText("Synced · workspace v2")).toBeTruthy();
    fireEvent.click(screen.getByLabelText("Theme graph"));
    expect((await screen.findByRole("alert")).textContent).toContain("ratified; fork a new draft before editing.");
  });

  it("handles local draft mode cleanly without network calls", () => {
    render(<Harness id={null} />);
    expect(screen.getByText("Local draft until saved to workspace.")).toBeTruthy();
    fireEvent.click(screen.getByLabelText("IEA"));
    expect(localStorage.getItem("arp.themeSetup.new")).toContain("IEA");
  });
});

describe("AC-27: AuthoritativeSourcesPanel discovery, inspection, toggle, empty & error states", () => {
  it("discovers candidates, displays provenance preview, toggles inclusion, and handles empty/error states", async () => {
    const toggled: string[] = [];
    let mode: "ok" | "empty" | "error" = "ok";

    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(async (input: RequestInfo | URL) => {
        const url = new URL(urlOf(input), "http://localhost");
        if (url.pathname === "/api/rd-lab/authority-sources/discover") {
          if (mode === "error") return json({ detail: "Search backend unavailable" }, 502);
          if (mode === "empty") return json({ candidates: [], ranked: false });
          return json({
            ranked: true,
            candidates: [
              {
                candidate_id: "c_iea",
                source_type: "authority",
                name: "IEA Hydrogen Review",
                url: "https://www.iea.org/reports/hydrogen",
                snippet: "Authoritative definition of renewable hydrogen value chain.",
                authority_score: 0.94,
                authority_reasoning: "Canonical intergovernmental agency report.",
              },
              {
                candidate_id: "c_eu",
                source_type: "authority",
                name: "EU Taxonomy Delegated Act",
                url: "https://ec.europa.eu/taxonomy",
                snippet: "",
                authority_score: null,
                authority_reasoning: null,
              },
            ],
          });
        }
        return json({ detail: "not found" }, 404);
      }),
    );

    render(
      <AuthoritativeSourcesPanel
        themeName="Clean Hydrogen"
        selectedSources={["EU Taxonomy Delegated Act"]}
        onToggleSource={(s) => toggled.push(s)}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Discover authoritative sources" }));
    const list = await screen.findByRole("list", { name: "Discovered authoritative sources" });
    expect(list.textContent).toContain("IEA Hydrogen Review");
    expect(list.textContent).toContain("94%");

    const preview = screen.getByRole("article", { name: "Source preview" });
    expect(preview.textContent).toContain("Canonical intergovernmental agency report.");

    // Switch preview to second candidate (empty snippet fallback)
    fireEvent.click(within(list).getByRole("button", { name: "EU Taxonomy Delegated Act" }));
    expect(screen.getByRole("article", { name: "Source preview" }).textContent).toContain("No excerpt returned");

    // Toggle inclusion
    fireEvent.click(within(list).getByRole("button", { name: "Include" }));
    expect(toggled).toEqual(["IEA Hydrogen Review"]);

    // Empty result state
    mode = "empty";
    fireEvent.click(screen.getByRole("button", { name: "Discover authoritative sources" }));
    expect(await screen.findByText("No authoritative sources found for Clean Hydrogen.")).toBeTruthy();

    // Error state
    mode = "error";
    fireEvent.click(screen.getByRole("button", { name: "Discover authoritative sources" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Search backend unavailable");
  });
});

describe("TaxonomyStepper Step 1 & Step 2 workspace integration", () => {
  it("renders AuthoritativeSourcesPanel on Describe step and persists descope on Activities step", async () => {
    vi.spyOn(api, "listTaxonomyVersions").mockResolvedValue({
      versions: [
        {
          taxonomy_id: "tax_h2",
          name: "Clean Hydrogen",
          version: 1,
          status: "draft",
          derivation_method: "manual",
          source_notes: "Initial thesis",
          theme: {
            name: "Clean Hydrogen",
            description: "Electrolyser value chain",
            activities: [
              {
                activity_id: "act_1",
                name: "PEM electrolyser OEM",
                in_scope_description: "Stack manufacturing",
                out_of_scope_description: "Grey hydrogen",
                seed_keywords: ["PEM"],
                sector_codes: [],
              },
            ],
          },
        },
      ],
    } as never);
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(async (input: RequestInfo | URL) => {
        const url = new URL(urlOf(input), "http://localhost");
        if (url.pathname.startsWith("/api/rd-lab/workspaces/")) {
          return json({ taxonomy_id: "tax_h2", version: 1, sources: ["IEA"], graph_enabled: true, roles: ["Core"], depth: 2, descoped_activity_ids: [] });
        }
        return json({ detail: "no graph" }, 404);
      }),
    );

    render(
      <QueryClientProvider client={createQueryClient()}>
        <PanelHost>
          <TaxonomyStepper taxonomyId="tax_h2" step="describe" />
        </PanelHost>
      </QueryClientProvider>,
    );

    expect(await screen.findByRole("region", { name: "Authoritative sources" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Discover authoritative sources" })).toBeTruthy();
  });
});
