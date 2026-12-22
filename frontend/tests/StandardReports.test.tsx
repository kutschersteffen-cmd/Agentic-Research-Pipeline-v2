// Standard reports page (spec fast-rfp-and-reports, slice 3): four cards, a download per format, the scope filled in by a link.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { API_BASE } from "../src/api/client";
import { createQueryClient } from "../src/lib/queryClient";
import { StandardReports } from "../src/features/stewardiq/reports/StandardReports";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const FORMATS = ["pptx", "docx", "pdf", "xlsx"];
const REPORTS = [
  { id: "stewardship", title: "Stewardship", formats: FORMATS, scope: [{ name: "year", label: "Year", required: true }] },
  { id: "voting-season", title: "Voting season", formats: FORMATS, scope: [{ name: "year", label: "Year", required: true }, { name: "fund", label: "Fund", required: false }] },
  { id: "company", title: "Company", formats: FORMATS, scope: [{ name: "company", label: "Company", required: true }] },
  { id: "project-results", title: "Project results", formats: FORMATS, scope: [{ name: "project", label: "Project", required: true }, { name: "addon", label: "Add-on", required: false }] },
];

interface Posted { path: string; body: unknown }
/** The page's server: the report list, a company named RWE, and a POST that answers with a file or an error. */
function stub(posted: Posted[], post: () => Response = () => new Response("file", { headers: { "Content-Disposition": 'attachment; filename="company.pptx"' } })) {
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const req = input instanceof Request ? input : null;
    const url = new URL(req ? req.url : String(input), "http://x");
    const method = (req?.method ?? init?.method ?? "GET").toUpperCase();
    if (url.pathname === "/api/reports/standard" && method === "GET") return json(REPORTS);
    if (url.pathname.startsWith("/api/reports/standard/")) { posted.push({ path: String(input), body: JSON.parse(String(init?.body)) }); return post(); }
    if (url.pathname === "/api/company-list") return json({ total: 1, rows: [{ id: "c-rwe", name: "RWE", ticker: "RWE" }], countries: [] });
    if (url.pathname === "/api/companies/c-rwe/ledger") return json({ head: { id: "c-rwe", name: "RWE" } });
    if (url.pathname === "/api/stewardship/voting/votes/funds") return json([]);
    if (url.pathname === "/api/argus/projects") return json({ projects: [{ project_id: "esg", name: "ESG" }] });
    return json({});
  }));
}
function mount(search = "") {
  URL.createObjectURL = () => "blob:file";
  URL.revokeObjectURL = () => {};
  return render(<QueryClientProvider client={createQueryClient()}><MemoryRouter initialEntries={[`/reports${search}`]}><StandardReports /></MemoryRouter></QueryClientProvider>);
}
const card = async (name: string) => within(await screen.findByRole("region", { name }));

describe("standard reports page", () => {
  it("shows the four reports, each with its four formats", async () => {
    stub([]);
    mount();
    for (const name of ["Stewardship", "Voting season", "Company", "Project results"]) {
      const c = await card(name);
      for (const f of ["PowerPoint", "Word", "PDF", "Excel"]) expect(c.getByRole("button", { name: f })).toBeTruthy();
    }
  });

  it("downloads the company report as PowerPoint for a company typed by name", async () => {
    const posted: Posted[] = [];
    stub(posted);
    const names: string[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { names.push(this.download); });
    mount();
    const company = await card("Company");
    expect((company.getByRole("button", { name: "PowerPoint" }) as HTMLButtonElement).disabled).toBe(true); // no company chosen yet
    fireEvent.change(company.getByLabelText("Company"), { target: { value: "RWE" } });
    await waitFor(() => expect((company.getByRole("button", { name: "PowerPoint" }) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(company.getByRole("button", { name: "PowerPoint" }));
    await waitFor(() => expect(names).toEqual(["company.pptx"]));
    expect(posted).toEqual([{ path: `${API_BASE}/api/reports/standard/company`, body: { format: "pptx", scope: { company: "c-rwe" } } }]);
  });

  it("fills the scope from the link of the company page", async () => {
    const posted: Posted[] = [];
    stub(posted);
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    mount("?report=company&company=c-rwe");
    const company = await card("Company");
    await waitFor(() => expect((company.getByLabelText("Company") as HTMLInputElement).value).toBe("RWE"));
    fireEvent.click(company.getByRole("button", { name: "Excel" }));
    await waitFor(() => expect(posted).toHaveLength(1));
    expect(posted[0].body).toEqual({ format: "xlsx", scope: { company: "c-rwe" } });
  });

  it("fills the project from the link of the Results page, and keeps the add-on", async () => {
    const posted: Posted[] = [];
    stub(posted);
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    mount("?report=project-results&project=esg&addon=ad1");
    const results = await card("Project results");
    await waitFor(() => expect((results.getByLabelText("Project") as HTMLSelectElement).value).toBe("esg"));
    fireEvent.click(results.getByRole("button", { name: "Word" }));
    await waitFor(() => expect(posted).toHaveLength(1));
    expect(posted[0].body).toEqual({ format: "docx", scope: { project: "esg", addon: "ad1" } });
  });

  it("says why a report was refused, next to its buttons", async () => {
    stub([], () => json({ detail: "This report needs real holdings. The house universe is set to the sample." }, 409));
    mount();
    const stewardship = await card("Stewardship");
    fireEvent.click(stewardship.getByRole("button", { name: "PDF" }));
    expect((await stewardship.findByRole("alert")).textContent).toContain("This report needs real holdings.");
    await waitFor(() => expect((stewardship.getByRole("button", { name: "PDF" }) as HTMLButtonElement).disabled).toBe(false));
  });

  it("lists the figures the release check refused", async () => {
    const misses = [{ where: "Sheet 1, B4", text: "32.8", expected: "38.2", reason: "different" }];
    stub([], () => json({ detail: "The report was not released: 1 figures do not match the data.", misses }, 409));
    mount();
    const stewardship = await card("Stewardship");
    fireEvent.click(stewardship.getByRole("button", { name: "Excel" }));
    const alert = await stewardship.findByRole("alert");
    expect(alert.textContent).toContain("The report was not released");
    expect(within(alert).getByRole("listitem").textContent).toBe('Sheet 1, B4: "32.8", the data says "38.2" (different)');
  });
});
