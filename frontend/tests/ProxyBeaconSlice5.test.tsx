// ProxyBeacon slice 5 (spec stewardiq-stewardos): split voting per client mandate, against a mocked API.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { createQueryClient } from "../src/lib/queryClient";
import * as reviewer from "../src/lib/reviewer";
import { ProxyBeacon } from "../src/features/stewardiq/proxybeacon/ProxyBeacon";
import { inTab, splitIds, votesApi, type ClientException, type MeetingItem, type SplitMatrix } from "../src/features/stewardiq/proxybeacon/votes";
import { WithPanel } from "./panelHarness";

const GUIDELINES = {
  positions: [
    { issue_id: "climate.shareholder_proposals", action: "case_by_case", vote_target: "shareholder_proposal", parameters: {}, rationale: "Case by case." },
    { issue_id: "social.shareholder_proposals", action: "case_by_case", vote_target: "shareholder_proposal", parameters: {}, rationale: "Case by case." },
  ],
};
const MATRIX: SplitMatrix = {
  mandates: [{ mandate_id: "ins", label: "Insurance Group" }, { mandate_id: "pfn", label: "Pension fund North" }],
  items: [
    { item_id: "M1-4", item_number: "4", house: "for", directions: { ins: "for", pfn: "for" } },
    { item_id: "M1-5", item_number: "5", house: "refer", directions: { ins: "refer", pfn: "against" } },
  ],
};
const rule = (over: Partial<ClientException> = {}): ClientException => ({
  exception_id: "cexc_1", client_id: "pfn", company_id: null, exception_type: "voting_override", theme: "climate.shareholder_proposals", vote_direction: "against",
  note: "Client votes climate proposals stricter", status: "open", decision: "pending", created_by: "analyst1", decided_by: null, decided_at: null, created_at: null, ...over,
});
const ROW = {
  meeting_id: "M1", company_uuid: null, company_name: "Test Corp", meeting_date: "2025-05-14T00:00:00Z", frozen_at: null, record_date: null, cutoff_at: null, market_tz: null,
  ready_by: null, items: 2, open_items: 2, open_recommendations: 2, against_items: 0,
};
const ME = { user_id: "analyst1", name: "analyst1", role: "analyst" as const };

function mount(sub: string | undefined, as: { user_id: string; name: string; role: "viewer" | "analyst" | "approver" } = ME, rules: ClientException[] = []) {
  vi.spyOn(reviewer, "useMe").mockReturnValue(as);
  vi.spyOn(votesApi, "meetings").mockResolvedValue([ROW]);
  vi.spyOn(votesApi, "meeting").mockResolvedValue({
    meeting_id: "M1", company_id: "TC1", company_uuid: null, company_name: "Test Corp", isin: null, meeting_date: "2025-05-14T00:00:00Z", meeting_type: "annual", frozen_at: null,
    record_date: null, cutoff_at: null, market_tz: null, ready_by: null, facts: [],
    items: MATRIX.items.map((i) => ({ item_id: i.item_id, item_number: i.item_number, description: `Item ${i.item_number}`, kind: "other", director_name: null, management_recommendation: "for", recommendation: null, filed_votes: [] })),
  });
  vi.spyOn(votesApi, "split").mockResolvedValue(MATRIX);
  vi.spyOn(votesApi, "splitSummary").mockResolvedValue({ split_items: 1, mandates: [
    { mandate_id: "ins", label: "Insurance Group", voting_overrides: 0, split_items: 0 }, { mandate_id: "pfn", label: "Pension fund North", voting_overrides: 1, split_items: 1 }] });
  vi.spyOn(votesApi, "mandates").mockResolvedValue([
    { mandate_id: "ins", label: "Insurance Group", kind: "client", portfolio_ids: [], aum_eur: 0, company_count: 0 },
    { mandate_id: "pfn", label: "Pension fund North", kind: "client", portfolio_ids: [], aum_eur: 0, company_count: 0 }]);
  vi.spyOn(votesApi, "votingRules").mockImplementation((id) => Promise.resolve(id === "pfn" ? rules : []));
  vi.spyOn(votesApi, "check").mockResolvedValue({ source: "npx", frozen_meetings: 0, reopened_meetings: 0, policy_versions: [], checked: 0, agreement_pct: null, not_checkable: 0, disagreements: [], by_class: { factual_error: 0, policy_difference: 0, timing: 0, judgment: 0, open: 0 } });
  vi.spyOn(votesApi, "significant").mockResolvedValue([]);
  vi.spyOn(votesApi, "readiness").mockResolvedValue({ meetings: 0, items: 0, ready: 0, ready_pct: null, late: 0, automatic: { items: 0, ready: 0 }, specialist: { items: 0, ready: 0 }, target_pct: 95 });
  vi.spyOn(votesApi, "guidelinesVersion").mockResolvedValue(0);
  vi.spyOn(votesApi, "policy").mockResolvedValue({ active_version: 0, active: GUIDELINES, versions: [{ version: 0, note: "", created_by: "system", created_at: null }], activations: [] } as never);
  vi.spyOn(votesApi, "catalogue").mockResolvedValue({ categories: ["climate", "social"], issues: [
    { issue_id: "climate.shareholder_proposals", category: "climate", title: "Climate shareholder proposals" }, { issue_id: "social.shareholder_proposals", category: "social", title: "Social shareholder proposals" }] });
  return render(<QueryClientProvider client={createQueryClient()}><MemoryRouter><WithPanel><ProxyBeacon sub={sub} search="?meeting=M1&view=guidelines" /></WithPanel></MemoryRouter></QueryClientProvider>);
}
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("split helpers", () => {
  it("finds the items a mandate votes differently and tabs by them", () => {
    expect(splitIds(MATRIX)).toEqual(["M1-5"]);
    const item = { item_id: "M1-5", recommendation: null } as MeetingItem;
    expect(inTab(item, "split", new Set(), new Set(["M1-5"]))).toBe(true);
    expect(inTab(item, "split")).toBe(false);
  });
});

describe("Policy and backtest: client mandates and split voting", () => {
  it("lists each mandate with its rules, split items and the matrix, a differing cell with an amber dot", async () => {
    mount("policy", ME, [rule({ decision: "adopt", status: "active" })]);
    const section = await screen.findByLabelText("Client mandates and split voting");
    const pfn = (await within(section).findByText("Pension fund North", { selector: "td" })).closest("tr")!;
    expect(within(pfn).getByText("Climate shareholder proposals: against")).toBeTruthy();
    expect(within(section.querySelector("tbody")!.querySelectorAll("tr")[0] as HTMLElement).getByText("House guidelines")).toBeTruthy();
    const matrix = await within(section).findByRole("table", { name: "Split decisions" });
    const row5 = within(matrix).getByText("5").closest("tr")!;
    const cell = within(row5).getByText("against");
    expect(cell.className).toContain("pb-amber");
    expect(within(row5).getAllByText("refer").every((e) => !e.className.includes("pb-amber"))).toBe(true);
  });

  it("adds a voting rule once the note has 20 characters and shows a pending one as waiting", async () => {
    const add = vi.spyOn(votesApi, "addVotingRule").mockResolvedValue(rule());
    mount("policy");
    const row = (await screen.findByText("Pension fund North", { selector: "td" })).closest("tr")!;
    fireEvent.click(within(row).getByRole("button", { name: "Add voting rule" }));
    const send = within(row).getByRole("button", { name: "Add rule" }) as HTMLButtonElement;
    expect(send.disabled).toBe(true);
    fireEvent.change(within(row).getByLabelText("Position"), { target: { value: "climate.shareholder_proposals" } });
    fireEvent.change(screen.getByLabelText("Direction"), { target: { value: "against" } });
    fireEvent.change(screen.getByLabelText("Note"), { target: { value: "Client votes climate proposals stricter" } });
    expect(send.disabled).toBe(false);
    fireEvent.click(send);
    await waitFor(() => expect(add).toHaveBeenCalledWith("pfn", { theme: "climate.shareholder_proposals", vote_direction: "against", note: "Client votes climate proposals stricter" }));
  });

  it("shows a pending rule as waiting; only an approver other than its author may adopt or decline it", async () => {
    mount("policy", ME, [rule()]);
    expect(await screen.findByText("Waiting for a second person")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Adopt" })).toBeNull();
    cleanup();
    vi.restoreAllMocks();
    const decide = vi.spyOn(votesApi, "decideVotingRule").mockResolvedValue(rule({ decision: "adopt" }));
    mount("policy", { user_id: "approver1", name: "approver1", role: "approver" }, [rule()]);
    fireEvent.click(await screen.findByRole("button", { name: "Adopt" }));
    await waitFor(() => expect(decide).toHaveBeenCalledWith("pfn", "cexc_1", "adopt"));
    cleanup();
    vi.restoreAllMocks();
    mount("policy", { user_id: "analyst1", name: "analyst1", role: "approver" }, [rule()]);
    await screen.findByText("Waiting for a second person");
    expect(screen.queryByRole("button", { name: "Adopt" })).toBeNull();
  });

  it("gives a viewer no way to add a rule", async () => {
    mount("policy", { user_id: "viewer1", name: "viewer1", role: "viewer" });
    await screen.findByText("Pension fund North", { selector: "td" });
    expect(screen.queryByRole("button", { name: /Add voting rule/ })).toBeNull();
  });
});

describe("Ballots and grounding: Split", () => {
  it("counts the split items in the key figures and the Split tab, and filters by them", async () => {
    mount("ballots");
    const kpis = await screen.findByLabelText("Key figures");
    await waitFor(() => expect(within(kpis).getByText("split across mandates").previousSibling?.textContent).toBe("1"));
    const tab = await screen.findByRole("button", { name: /^Split \d/ });
    await waitFor(() => expect(tab.textContent).toContain("1"));
    fireEvent.click(tab);
    fireEvent.click(await screen.findByText("Test Corp", { selector: ".pb-name" }));
    await screen.findByText("Item 5");
    expect(screen.queryByText("Item 4")).toBeNull();
  });

  it("downloads the split CSV of the selected meeting", async () => {
    const exportText = vi.spyOn(votesApi, "exportText").mockResolvedValue("company\r\n");
    URL.createObjectURL = vi.fn(() => "blob:x");
    mount("ballots");
    fireEvent.click(await screen.findByText("Test Corp", { selector: ".pb-name" }));
    const button = screen.getByRole("button", { name: "Split decisions (CSV)" }) as HTMLButtonElement;
    await waitFor(() => expect(button.disabled).toBe(false));
    fireEvent.click(button);
    await waitFor(() => expect(exportText).toHaveBeenCalledWith("export-split.csv", "M1"));
  });
});

describe("split API calls", () => {
  it("reads the client mandates and voting rules, posts a rule and decides it", async () => {
    const seen: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (req: Request) => {
      seen.push(`${req.method} ${new URL(req.url).pathname}${req.method === "POST" ? ` ${await req.text()}` : ""}`);
      const path = new URL(req.url).pathname;
      const body = path.endsWith("/mandates/clients")
        ? { mandates: [{ mandate_id: "pfn", label: "Pension fund North" }] }  // the client mandates only: the house and the holdings are not read
        : path.endsWith("/exceptions") && req.method === "GET"
          ? { exceptions: [rule(), rule({ exception_id: "cexc_2", exception_type: "exclusion_list" })] }
          : rule();
      return new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } });
    }));
    expect((await votesApi.mandates()).map((m) => m.mandate_id)).toEqual(["pfn"]);
    expect((await votesApi.votingRules("pfn")).map((e) => e.exception_id)).toEqual(["cexc_1"]);
    await votesApi.addVotingRule("pfn", { theme: "climate.shareholder_proposals", vote_direction: "against", note: "n" });
    await votesApi.decideVotingRule("pfn", "cexc_1", "adopt");
    expect(seen.at(-2)).toContain('"exception_type":"voting_override"');
    expect(seen.at(-1)).toBe('POST /api/stewardship/mandates/pfn/exceptions/cexc_1/decision {"decision":"adopt"}');
    vi.unstubAllGlobals();
  });
});
