// Theme drivers slice 3 (spec theme-drivers): the list, the driver page, the review and the forms against a stubbed API.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { api } from "../src/api/client";
import * as reviewer from "../src/lib/reviewer";
import { createQueryClient } from "../src/lib/queryClient";
import { DriverPage } from "../src/pages/DriverPage";
import { Drivers } from "../src/pages/Drivers";
import { kindText, placeText, stageLabel } from "../src/lib/drivers";
import { WORKSPACES, workspaceOfRoute } from "../src/lib/processes";
import { sidebarGroups } from "../src/lib/sidebar";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const urlOf = (i: RequestInfo | URL) => (typeof i === "string" ? i : i instanceof URL ? i.toString() : i.url);
const S = { url: "https://eur-lex.europa.eu/x", quote: "The levy applies from 2026.", location: "Art. 1" };

const driver = (driver_id: string, title: string, kind: string, stage: string, approved: number, proposed: number) => ({
  driver_id, title, kind, stage, jurisdiction: "EU", summary: "", stage_date: null, source: S, keywords: [],
  links_approved: approved, links_proposed: proposed, created_by: "u1", created_at: "2026-12-13T10:00:00Z", updated_by: null, updated_at: null,
});
const DRIVERS = [
  { ...driver("drv_cbam", "CBAM", "regulation", "in_effect", 1, 1), trend: { flag: "new", share: 0.25, history: [{ period: "2026-W49", mention_count: 2, share: 0.25 }] } },
  driver("drv_ira", "IRA", "policy", "adopted", 2, 0),
];

const link = (link_id: string, status: string, proposed_by: string, extra: Record<string, unknown> = {}) => ({
  link_id, target: "node", taxonomy_id: "T", taxonomy_version: 1, node_id: "m1", node_name: "Steel input", node_kind: "InputMaterial", scheme: null, code: null,
  code_label: null, direction: "negative", mechanism: "cost", band: "strong", rationale: "Steel gets dearer", evidence: S, status, proposed_by,
  proposed_at: "2026-12-13T10:00:00Z", reviewed_by: status === "approved" ? "u2" : null, reviewed_at: null, review_reason: null, ...extra,
});
const DETAIL = { ...DRIVERS[0], summary: "Carbon border levy", links: [link("drl_1", "approved", "u1"), link("drl_2", "proposed", "u1", { node_id: "a2", node_name: "Scrap trade", direction: "positive" })] };
const IMPACT = {
  driver_id: "drv_cbam", companies_more: 0,
  nodes: [
    { taxonomy_id: "T", taxonomy_version: 1, node_id: "m1", node_name: "Steel input", node_kind: "InputMaterial", step: 0, via: "node", link_id: "drl_1", direction: "negative", mechanism: "cost", band: "strong" },
    { taxonomy_id: "T", taxonomy_version: 1, node_id: "p1", node_name: "Steel product", node_kind: "ProductTechnology", step: 1, via: "flow", link_id: "drl_1", direction: "negative", mechanism: "cost", band: "medium" },
  ],
  companies: [
    { company_id: "c-a", name: "Alpha", hits: [
      { source: "exposure", taxonomy_id: "T", taxonomy_version: 1, node_id: "a1", node_name: "Steel making", scheme: null, code: null, step: 1, direction: "negative", mechanism: "cost", band: "medium", share: 0.4, share_low: null, share_high: null, basis: null, run_id: "R" },
      { source: "classification", taxonomy_id: null, taxonomy_version: null, node_id: null, node_name: null, scheme: "HS2022", code: "7208.10", step: 0, direction: "negative", mechanism: "cost", band: "weak", share: null, share_low: null, share_high: null, basis: null, run_id: null },
    ] },
    { company_id: "c-b", name: "Beta", hits: [
      { source: "exposure", taxonomy_id: "T", taxonomy_version: 1, node_id: "a2", node_name: "Scrap trade", scheme: null, code: null, step: 2, direction: "negative", mechanism: "cost", band: "weak", share: 0.2, share_low: 0.2, share_high: 0.45, basis: null, run_id: "R" },
    ] },
  ],
};
const GRAPH = { nodes: [
  { node_id: "a2", kind: "BusinessActivity", name: "Scrap trade", status: "approved" }, { node_id: "th", kind: "Theme", name: "Theme T", status: "approved" },
  { node_id: "m1", kind: "InputMaterial", name: "Steel input", status: "proposed" }, { node_id: "x", kind: "Application", name: "Dropped", status: "rejected" },
], edges: [] };

let calls: { method: string; path: string; search: string; body: unknown }[] = [];
let drivers = DRIVERS;
let impact: unknown = IMPACT;
let detail: unknown = DETAIL;

beforeEach(() => {
  calls = [];
  drivers = DRIVERS;
  impact = IMPACT;
  detail = DETAIL;
  vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "u2", name: "u2", role: "approver" });
  vi.spyOn(api, "listTaxonomies").mockResolvedValue({ taxonomies: [{ taxonomy_id: "T" }] } as never);
  vi.spyOn(api, "listTaxonomyVersions").mockResolvedValue({ versions: [{ version: 1 }, { version: 2 }] } as never);
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const req = input instanceof Request ? input : null;
    const url = new URL(urlOf(input), "http://localhost");
    const method = req?.method ?? init?.method ?? "GET";
    const body = req && method !== "GET" ? await req.clone().json() : init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ method, path: url.pathname, search: url.search, body });
    if (method === "POST" && url.pathname === "/api/drivers/links/review") return json({ ...link(body.link_id, body.decision === "approve" ? "approved" : "rejected", "u1") });
    if (method === "POST") return json({ ...link("drl_9", "proposed", "u2") }, 201);
    if (url.pathname === "/api/drivers") {
      const kind = url.searchParams.get("kind");
      return json(drivers.filter((d) => !kind || d.kind === kind));
    }
    if (url.pathname === "/api/drivers/drv_cbam/impact") return json(impact);
    if (url.pathname === "/api/drivers/drv_cbam") return json(detail);
    if (url.pathname === "/api/theme-graph/T/2") return json(GRAPH);
    return json({ detail: "not found" }, 404);
  }));
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const renderIn = (ui: React.ReactElement) => render(<QueryClientProvider client={createQueryClient()}>{ui}</QueryClientProvider>);
const rowsOf = (table: HTMLElement) => within(table).getAllByRole("row").slice(1).map((r) => [...r.querySelectorAll("td")].map((c) => c.textContent));

describe("the words of the driver screens", () => {
  it("says kinds, places and stages in words", () => {
    expect([kindText("regulation"), kindText("technology")]).toEqual(["Law", "Technology"]);
    expect([placeText("EU"), placeText("US"), placeText("DE"), placeText("global")]).toEqual(["European Union", "United States", "Germany", "Global"]);
    expect([stageLabel("in_effect"), stageLabel("adopted")]).toEqual(["In force", "Adopted"]);
  });
});

describe("the Drivers list (AC-30, AC-31b, AC-34)", () => {
  it("lists title, kind, jurisdiction, stage, the link counts and the trend, the title linking to the driver", async () => {
    renderIn(<Drivers />);
    const table = await screen.findByRole("table");
    expect(rowsOf(table)).toEqual([
      ["CBAM", "Law", "European Union", "In force", "1 approved\u20031 proposed to approve\u2003Trend: new"],
      ["IRA", "Policy", "European Union", "Adopted", "2 approved"],
    ]);
    expect(within(table).getByRole("link", { name: "CBAM" }).getAttribute("href")).toBe("#/drivers/drv_cbam");
    expect(document.querySelector(".page-bar")!.textContent).toMatch(/^Theme RadarDrivers/); // the way back to Theme Radar, then the title
  });

  it("filters by kind through the API", async () => {
    renderIn(<Drivers />);
    await screen.findByText("CBAM");
    fireEvent.click(within(screen.getByRole("group", { name: "Kind" })).getByRole("button", { name: "Policy" }));
    await waitFor(() => expect(screen.queryByText("CBAM")).toBeNull());
    expect(screen.getByText("IRA")).toBeTruthy();
    expect(calls.some((c) => c.search.includes("kind=policy"))).toBe(true);
  });

  it("takes a kind and a stage back with All and Any stage, and a second press on the same chip does the same", async () => {
    renderIn(<Drivers />);
    await screen.findByText("CBAM");
    const kind = within(screen.getByRole("group", { name: "Kind" }));
    const stage = within(screen.getByRole("group", { name: "Stage" }));
    fireEvent.click(kind.getByRole("button", { name: "Policy" }));
    await waitFor(() => expect(screen.queryByText("CBAM")).toBeNull());
    fireEvent.click(kind.getByRole("button", { name: "All" }));
    expect(await screen.findByText("CBAM")).toBeTruthy();
    fireEvent.click(kind.getByRole("button", { name: "Policy" }));
    fireEvent.click(kind.getByRole("button", { name: "Policy" }));
    expect(await screen.findByText("CBAM")).toBeTruthy();
    expect(kind.getByRole("button", { name: "All" }).getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(stage.getByRole("button", { name: "Adopted" }));
    expect(stage.getByRole("button", { name: "Adopted" }).getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(stage.getByRole("button", { name: "Any stage" }));
    expect(stage.getByRole("button", { name: "Any stage" }).getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(stage.getByRole("button", { name: "Adopted" }));
    fireEvent.click(stage.getByRole("button", { name: "Adopted" }));
    expect(stage.getByRole("button", { name: "Any stage" }).getAttribute("aria-pressed")).toBe("true");
  });

  it("says how to import when there are no drivers, and that a filter matched none", async () => {
    drivers = [];
    renderIn(<Drivers />);
    expect(await screen.findByText("No drivers yet")).toBeTruthy();
    expect(screen.getByText("Add one, or import a folder with arp drivers import.")).toBeTruthy();
    cleanup();
    drivers = DRIVERS;
    renderIn(<Drivers />);
    await screen.findByText("CBAM");
    fireEvent.click(within(screen.getByRole("group", { name: "Stage" })).getByRole("button", { name: "Ended" }));
    fireEvent.click(within(screen.getByRole("group", { name: "Kind" })).getByRole("button", { name: "Technology" }));
    expect(await screen.findByText("No driver of this kind")).toBeTruthy();
  });

  it("New driver opens the form, posts the fields and goes to the new driver (AC-33b)", async () => {
    window.location.hash = "#/drivers";
    renderIn(<Drivers />);
    fireEvent.click(await screen.findByRole("button", { name: "New driver" }));
    expect(screen.queryByRole("group", { name: "Kind" })).toBeNull(); // the filters are gone while the form is open
    fireEvent.change(screen.getByLabelText("Key"), { target: { value: "nzia2" } });
    fireEvent.change(screen.getByLabelText("Title"), { target: { value: "NZIA 2" } });
    fireEvent.change(screen.getByLabelText("Jurisdiction"), { target: { value: "EU" } });
    fireEvent.change(screen.getByLabelText("Stage"), { target: { value: "adopted" } });
    fireEvent.change(screen.getByLabelText("Source URL"), { target: { value: "https://eur-lex.europa.eu/y" } });
    fireEvent.change(screen.getByLabelText("Quote"), { target: { value: "q" } });
    fireEvent.change(screen.getByLabelText("Location"), { target: { value: "Art. 2" } });
    fireEvent.change(screen.getByLabelText("Search words"), { target: { value: "net zero, nzia" } });
    fireEvent.change(screen.getByLabelText("As of"), { target: { value: "31 Dec 2026" } });
    fireEvent.click(screen.getByRole("button", { name: "Save driver" }));
    await waitFor(() => expect(window.location.hash).toBe("#/drivers/drv_nzia2"));
    expect(calls.find((c) => c.method === "POST")!.body).toEqual({
      key: "nzia2", kind: "regulation", title: "NZIA 2", summary: "", jurisdiction: "EU", stage: "adopted", stage_date: "2026-12-31",
      source: { url: "https://eur-lex.europa.eu/y", quote: "q", location: "Art. 2" }, keywords: ["net zero", "nzia"],
    });
  });

  it("shows no New driver button to a viewer", async () => {
    vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "v", name: "v", role: "viewer" });
    renderIn(<Drivers />);
    await screen.findByText("CBAM");
    expect(screen.queryByRole("button", { name: "New driver" })).toBeNull();
  });
});

describe("the driver page (AC-31, AC-32, AC-32b, AC-32c, AC-33)", () => {
  it("says when a link rests on no document", async () => {
    detail = { ...DETAIL, links: [link("drl_1", "proposed", "u1", { evidence: {} })] };
    renderIn(<DriverPage driverId="drv_cbam" />);
    const why = (await screen.findByText("Reason and source")).closest("details")!;
    why.open = true;
    fireEvent(why, new Event("toggle"));
    expect(await within(why).findByText("ARP has no original of this source.")).toBeTruthy();
  });

  it("shows the source quote, the links with their evidence, and the impact", async () => {
    renderIn(<DriverPage driverId="drv_cbam" />);
    const links = (await screen.findByRole("heading", { name: "Which activities it moves" })).closest("section")!;
    expect(screen.getAllByText("The levy applies from 2026.", { exact: false })).toHaveLength(1); // the source of the driver
    const why = within(links).getAllByText("Reason and source")[0].closest("details")!;
    why.open = true;
    fireEvent(why, new Event("toggle"));
    expect(await within(links).findByRole("button", { name: "Original" })).toBeTruthy();
    fireEvent.click(within(links).getByRole("button", { name: "Passage" }));
    expect(within(links).getByText("“The levy applies from 2026.”")).toBeTruthy();
    why.open = false;
    fireEvent(why, new Event("toggle"));
    expect(within(links).getAllByRole("link", { name: "Steel input" })[0].getAttribute("href")).toBe("#/rdLab/activities/T/1");
    expect(rowsOf(within(links).getByRole("table")).map((r) => [r[0].split("Reason and source")[0], ...r.slice(1, 4), r[4]?.replace(/ApproveReject/, "")])).toEqual([
      ["Steel input Material\u2003T", "Negative", "Cost", "Strong", "Approved"],
      ["Scrap trade Material\u2003T", "Positive", "Cost", "Strong", "Proposed"],
    ]);
    expect(document.querySelector(".page-bar")!.textContent).toBe("Theme RadarDriversCBAM");
    expect(document.querySelector(".scr-lead")?.textContent ?? "").toContain("Law, European Union, in force");
    const section = (await screen.findByRole("heading", { name: "Companies" })).parentElement!.parentElement!;
    await within(section).findByText("Alpha");
    const companies = within(section).getByRole("table");
    expect(rowsOf(companies)).toEqual([
      ["Alpha", "Steel making +1 more", "Negative", "Medium", "40 %"],
      ["Beta", "Scrap trade", "Negative", "Weak", "20–45 %"],
    ]);
    fireEvent.click(screen.getByText("What else it reaches"));
    const nodes = screen.getAllByRole("table").find((t) => within(t).queryByText("Distance"))!;
    expect(rowsOf(nodes)).toEqual([
      ["Steel input", "T", "Direct", "Negative", "Cost", "Strong"],
      ["Steel product", "T", "1 step further", "Negative", "Cost", "Medium"],
    ]);
    expect(within(companies).getByRole("link", { name: "Alpha" }).getAttribute("href")).toBe("#/companies/c-a");
  });

  it("says so when no link is approved, or no company is exposed", async () => {
    impact = { driver_id: "drv_cbam", nodes: [], companies: [], companies_more: 0 };
    renderIn(<DriverPage driverId="drv_cbam" />);
    expect(await screen.findByText("No approved links yet.")).toBeTruthy();
    cleanup();
    impact = { ...IMPACT, companies: [] };
    renderIn(<DriverPage driverId="drv_cbam" />);
    expect(await screen.findByText("No companies exposed to these activities yet.")).toBeTruthy();
  });

  it("shows the companies of a driver that has only code links, without a Nodes table", async () => {
    impact = { ...IMPACT, nodes: [] };
    renderIn(<DriverPage driverId="drv_cbam" />);
    const section = (await screen.findByRole("heading", { name: "Companies" })).parentElement!.parentElement!;
    await within(section).findByText("Alpha");
    expect(screen.queryByText("What else it reaches")).toBeNull();
    expect(within(section).queryByText("No approved links yet.")).toBeNull();
    expect(rowsOf(within(section).getByRole("table"))[0][0]).toBe("Alpha");
  });

  it("an approver approves a link someone else proposed", async () => {
    renderIn(<DriverPage driverId="drv_cbam" />);
    fireEvent.click(await screen.findByRole("button", { name: "Approve" }));
    await waitFor(() => expect(calls.find((c) => c.path === "/api/drivers/links/review")?.body).toEqual({ link_id: "drl_2", decision: "approve", reason: "" }));
  });

  it("disables both buttons with a title on the approver's own proposal (AC-32b)", async () => {
    detail = { ...DETAIL, links: [link("drl_2", "proposed", "u2")] };
    renderIn(<DriverPage driverId="drv_cbam" />);
    for (const name of ["Approve", "Reject"]) {
      const button = await screen.findByRole("button", { name });
      expect((button as HTMLButtonElement).disabled).toBe(true);
      expect(button.getAttribute("title")).toBe("You proposed this link");
    }
  });

  it("lets the dev sign-in decide its own proposal", async () => {
    vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "u2", name: "u2", role: "approver", approves_own: true });
    detail = { ...DETAIL, links: [link("drl_2", "proposed", "u2")] };
    renderIn(<DriverPage driverId="drv_cbam" />);
    expect(((await screen.findByRole("button", { name: "Approve" })) as HTMLButtonElement).disabled).toBe(false);
  });

  it("Reject asks for a reason and sends it (AC-32c)", async () => {
    renderIn(<DriverPage driverId="drv_cbam" />);
    fireEvent.click(await screen.findByRole("button", { name: "Reject" }));
    const confirm = screen.getByRole("button", { name: "Confirm reject" }) as HTMLButtonElement;
    expect(confirm.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "wrong" } });
    fireEvent.click(confirm);
    await waitFor(() => expect(calls.find((c) => c.path === "/api/drivers/links/review")?.body).toEqual({ link_id: "drl_2", decision: "reject", reason: "wrong" }));
  });

  it("shows no review buttons to an analyst, and a rejected link with its reason", async () => {
    vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "u1", name: "u1", role: "analyst" });
    detail = { ...DETAIL, links: [...DETAIL.links, link("drl_3", "rejected", "u1", { review_reason: "wrong" })] };
    renderIn(<DriverPage driverId="drv_cbam" />);
    await screen.findByText("Rejected");
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
    expect(screen.getByText("wrong")).toBeTruthy();
  });

  it("Add link posts a node link: taxonomy, version and node chosen from the graph without Theme and rejected nodes (AC-33)", async () => {
    renderIn(<DriverPage driverId="drv_cbam" />);
    fireEvent.click(await screen.findByRole("button", { name: "Add link" }));
    await screen.findByRole("option", { name: "Scrap trade" });
    const options = [...(screen.getByLabelText("Node") as HTMLSelectElement).options].map((o) => o.textContent);
    expect(options).toEqual(["Choose a node", "Scrap trade", "Steel input"]);
    fireEvent.change(screen.getByLabelText("Node"), { target: { value: "a2" } });
    fireEvent.change(screen.getByLabelText("Direction"), { target: { value: "positive" } });
    fireEvent.change(screen.getByLabelText("Band"), { target: { value: "weak" } });
    fireEvent.change(screen.getByLabelText("Rationale"), { target: { value: "More scrap" } });
    fireEvent.change(screen.getByLabelText("Evidence URL"), { target: { value: "https://eur-lex.europa.eu/z" } });
    fireEvent.change(screen.getByLabelText("Quote"), { target: { value: "q" } });
    fireEvent.change(screen.getByLabelText("Location"), { target: { value: "Art. 3" } });
    fireEvent.click(screen.getByRole("button", { name: "Save link" }));
    await waitFor(() => expect(calls.find((c) => c.path === "/api/drivers/drv_cbam/links")?.body).toEqual({
      target: "node", taxonomy_id: "T", version: 2, node_id: "a2", direction: "positive", mechanism: "demand", band: "weak", rationale: "More scrap",
      evidence: { url: "https://eur-lex.europa.eu/z", quote: "q", location: "Art. 3" },
    }));
  });

  it("Add link says the version has no graph yet when the server answers empty lists", async () => {
    const base = vi.mocked(fetch).getMockImplementation()!;
    vi.mocked(fetch).mockImplementation(async (input, init) => {
      const url = new URL(urlOf(input), "http://localhost");
      return url.pathname === "/api/theme-graph/T/2" ? json({ taxonomy_id: "T", version: 2, taxonomy_status: "draft", nodes: [], edges: [], entries: [] }) : base(input, init);
    });
    renderIn(<DriverPage driverId="drv_cbam" />);
    fireEvent.click(await screen.findByRole("button", { name: "Add link" }));
    expect(await screen.findByText("This version has no graph yet.")).toBeTruthy();
  });

  it("Add link posts a code link", async () => {
    renderIn(<DriverPage driverId="drv_cbam" />);
    fireEvent.click(await screen.findByRole("button", { name: "Add link" }));
    fireEvent.change(screen.getByLabelText("Target type"), { target: { value: "code" } });
    fireEvent.change(screen.getByLabelText("Scheme"), { target: { value: "HS2022" } });
    fireEvent.change(screen.getByLabelText("Code"), { target: { value: "7208.10" } });
    fireEvent.change(screen.getByLabelText("Rationale"), { target: { value: "Flat steel" } });
    fireEvent.change(screen.getByLabelText("Evidence URL"), { target: { value: "https://eur-lex.europa.eu/z" } });
    fireEvent.change(screen.getByLabelText("Quote"), { target: { value: "q" } });
    fireEvent.change(screen.getByLabelText("Location"), { target: { value: "Annex I" } });
    fireEvent.click(screen.getByRole("button", { name: "Save link" }));
    await waitFor(() => expect(calls.find((c) => c.path === "/api/drivers/drv_cbam/links")?.body).toMatchObject({ target: "code", scheme: "HS2022", code: "7208.10" }));
  });
});

describe("the sidebar (AC-30)", () => {
  it("lists Drivers under More, and #/drivers belongs to Theme Lab", () => {
    const rdLab = WORKSPACES.find((w) => w.id === "rdLab")!;
    const more = sidebarGroups(rdLab).find((g) => g.title === "More")!;
    expect(more.links.map(([, label]) => label)).toEqual(["Research Desk", "Drivers"]);
    expect(workspaceOfRoute("#/drivers")).toBe("rdLab");
    expect(workspaceOfRoute("#/drivers/drv_cbam")).toBe("rdLab");
  });
});
