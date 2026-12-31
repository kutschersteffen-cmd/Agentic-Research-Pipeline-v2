// Spec engagement-desk, slice 4: the Standards and Settings pages against a stubbed API.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes, useLocation, useParams } from "react-router-dom";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { SettingsPage } from "../src/features/stewardiq/desk/SettingsPage";
import { StandardsPage } from "../src/features/stewardiq/desk/StandardsPage";
import { PanelHost } from "./PanelHost";

const json = (body: unknown, status = 200) => new Response(status === 204 ? null : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const version = (n: number, text: string) => ({ version: n, text, what_changed: n === 1 ? "First version" : "Text", by: "A. Person", at: "2026-03-01T00:00:00Z" });
const EXPECTATION = {
  id: "exp1", text: "Targets are published", theme_id: "transition", sectors: [], objective: "Publish a target", measured_by: "The report", rule: null, manual: null, checked_with: null,
  not_met: null, with_value: null, version: 1, versions: [version(1, "Targets are published")],
};
const VOTING = { id: "board.attendance", text: "Directors attend", theme_id: "corporate_governance", checked_with: "attendance_pct", by_person: false, action: "against", not_met: 3 };
const COMPANY = { company_uuid: "c1", name: "Alpha Steel", result: "not_checked", value: null, unit: null, source: null, checked_by: null, checked_on: null, held_eur: 2_000_000, engagement_id: null, stage: null };

let expectations: Record<string, unknown>[];
let sent: [method: string, path: string, body: Record<string, unknown>][];
const signIn = (role: string) => setMe({ user_id: "u", name: "u", role, roles: ["holdings_reader"], entitled_sources: null, wall_id: null, approves_own: false } as Parameters<typeof setMe>[0]);

const answers: Record<string, () => unknown> = {
  "/guidelines": () => ({ policy: { version: 3, released_by: "B. Person", released_at: "2026-11-02T00:00:00Z" }, held: 40, voting: [VOTING], expectations }),
  "/facts": () => [{ fact: "capex", label: "Green capex", unit: "%", units: ["%"], type: "number", companies: 5 }, { fact: "plan", label: "Has a plan", unit: null, units: [], type: "yes_no", companies: 2 }],
  "/themes": () => ({ version: 2, themes: [{ id: "transition", name: "Climate transition", covers: "Emissions", pillar: "E", guidelines: 1, companies: 1 }] }),
  "/settings": () => ({ version: 1, no_reply_days: 60, stalled_days: 180, second_reader_reports: true, our_names: [] }),
  "/expectations/exp1/companies": () => [COMPANY],
  "/expectations/try": () => ({ met: 3, not_met: 1, not_checked: 36, examples: [{ company_uuid: "c1", name: "Alpha Steel", result: "not_met", value: 12, unit: "%" }] }),
};

beforeEach(() => {
  [expectations, sent] = [[EXPECTATION], []];
  signIn("analyst");
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(input, init);
    const path = new URL(request.url).pathname.replace("/api/engagement/desk", "");
    if (request.method !== "GET") sent.push([request.method, path, await request.json()]);
    return answers[path] ? json(answers[path]()) : json({}, request.method === "GET" ? 404 : 200);
  });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); setMe(null); });

const Standards = () => <StandardsPage params={(useParams()["*"] ?? "").split("/").filter(Boolean)} />;
const open = (path: string) => render(
  <QueryClientProvider client={createQueryClient()}>
    <MemoryRouter initialEntries={[`/stewardiq/${path}`]}>
      <PanelHost><Routes><Route path="/stewardiq/standards/*" element={<Standards />} /><Route path="/stewardiq/settings" element={<SettingsPage />} /></Routes></PanelHost>
    </MemoryRouter>
  </QueryClientProvider>,
);
const press = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

it("lists both kinds and changes a voting guideline only in the Proxy Desk (AC-69)", async () => {
  open("standards/guidelines");
  fireEvent.click(await screen.findByRole("button", { name: "Directors attend" }));
  expect((await screen.findByRole("link", { name: "Open in Proxy Desk" })).getAttribute("href")).toBe("#/proxybeacon/policy");
  expect(screen.queryByRole("link", { name: "Edit" })).toBeNull();
  expect(screen.getAllByText("Meeting attendance")).toHaveLength(2);
  press(/^Engagement expectations, 1$/);
  expect(screen.queryByRole("button", { name: "Directors attend" })).toBeNull();
  expect(screen.getByText("Not linked yet")).toBeTruthy();
  expect(await screen.findByRole("cell", { name: "Climate transition" })).toBeTruthy();
});

it("adds an expectation and goes back to the list (AC-70)", async () => {
  open("standards/guidelines/new");
  type(await screen.findByLabelText("What we expect") && "What we expect", "Water use is published");
  fireEvent.click(screen.getByLabelText("Energy"));
  expect((screen.getByLabelText("All companies") as HTMLInputElement).checked).toBe(false);
  press("Save");
  expect(await screen.findByRole("link", { name: "Add expectation" })).toBeTruthy();
  expect(sent).toEqual([["POST", "/expectations", { text: "Water use is published", theme_id: null, sectors: ["Energy"], objective: "", measured_by: "" }]]);
});

it("links a fact once the rule was tried, and keeps the other fields", async () => {
  open("standards/guidelines?open=exp1");
  fireEvent.click(await screen.findByRole("button", { name: "Link to data" }));
  fireEvent.change(await screen.findByLabelText("Fact"), { target: { value: "green" } });
  expect(screen.queryByRole("button", { name: /Has a plan/ })).toBeNull();
  press(/Green capex/);
  type("Limit", "50");
  expect((screen.getByRole("button", { name: "Save" }) as HTMLButtonElement).disabled).toBe(true);
  press("Try it on our companies");
  expect(await screen.findByText("Result for 40 companies")).toBeTruthy();
  press("Save");
  await waitFor(() => expect(sent).toHaveLength(2));
  const rule = { fact: "capex", op: "at_least", value: 50, unit: "%" };
  expect(sent[0]).toEqual(["POST", "/expectations/try", { rule, sectors: [] }]);
  expect(sent[1]).toEqual(["PUT", "/expectations/exp1", { text: "Targets are published", theme_id: "transition", sectors: [], objective: "Publish a target", measured_by: "The report", rule, manual: null, version: 1 }]);
});

it("shows the versions, the newest first (AC-149)", async () => {
  expectations = [{ ...EXPECTATION, text: "New text", version: 2, versions: [version(1, "Targets are published"), version(2, "New text")] }];
  open("standards/guidelines?open=exp1");
  fireEvent.click(await screen.findByRole("button", { name: "Versions" }));
  const rows = within(screen.getByRole("region", { name: "Versions" })).getAllByRole("row").slice(1);
  expect(rows.map((r) => r.firstChild!.textContent)).toEqual(["2", "1"]);
});

it("records what a person found at a company (AC-164)", async () => {
  expectations = [{ ...EXPECTATION, manual: { who: "Lead", every: "year" }, checked_with: "Checked by a person" }];
  open("standards/guidelines/exp1/companies");
  fireEvent.click(await screen.findByRole("button", { name: "Record a result for Alpha Steel" }));
  fireEvent.click(await screen.findByLabelText("Not met"));
  type("What was found", "Nothing in the report");
  type("Checked on", "2026-01-05");
  press("Save");
  await waitFor(() => expect(sent).toEqual([["POST", "/expectations/exp1/checks", { company_uuid: "c1", result: "not_met", found: "Nothing in the report", checked_on: "2026-01-05" }]]));
});

it("removes only after a second press", async () => {
  open("standards/guidelines?open=exp1");
  fireEvent.click(await screen.findByRole("button", { name: "Remove" }));
  expect(sent).toEqual([]);
  press("Remove");
  await waitFor(() => expect(sent).toEqual([["POST", "/expectations/exp1/remove", { version: 1 }]]));
});

it("renames a theme with the version it showed", async () => {
  open("standards/themes/transition/edit");
  type(await screen.findByLabelText("Theme") && "Theme", "Net zero");
  press("Save");
  await waitFor(() => expect(sent).toEqual([["PUT", "/themes/transition", { name: "Net zero", covers: "Emissions", pillar: "E", version: 2 }]]));
});

it.each([["analyst", true], ["approver", false]])("lets an %s change the days, and only an approver the second reader (AC-166)", async (role, locked) => {
  signIn(role);
  open("settings");
  type(await screen.findByLabelText("No reply after, days") && "No reply after, days", "30");
  expect((screen.getByLabelText("Reports") as HTMLInputElement).disabled).toBe(locked);
  press("Save");
  await waitFor(() => expect(sent).toEqual([["PUT", "/settings", { version: 1, no_reply_days: 30, stalled_days: 180, second_reader_reports: true, our_names: [] }]]));
});

it("keeps our names in company documents (spec voice-influence, AC-69)", async () => {
  open("settings");
  fireEvent.change(await screen.findByLabelText("Our names in company documents"), { target: { value: "Example House, Clean Steel ," } });
  press("Save");
  await waitFor(() => expect(sent[0]?.[2]).toMatchObject({ our_names: ["Example House", "Clean Steel"] }));
});

const Where = () => <output aria-label="address">{useLocation().search}</output>;

it("keeps the search q in the address while a guideline is opened and closed (nine-medium-ux-findings AC-19)", async () => {
  render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter initialEntries={["/stewardiq/standards/guidelines?q=attend"]}>
        <PanelHost><Routes><Route path="/stewardiq/standards/*" element={<><Standards /><Where /></>} /></Routes></PanelHost>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  const field = await screen.findByRole("searchbox", { name: "Search guidelines" });
  expect((field as HTMLInputElement).value).toBe("attend");
  fireEvent.click(await screen.findByRole("button", { name: "Directors attend" }));
  expect(screen.getByLabelText("address").textContent).toBe("?q=attend&open=board.attendance");
  expect((screen.getByRole("searchbox", { name: "Search guidelines" }) as HTMLInputElement).value).toBe("attend");
  fireEvent.click(await screen.findByRole("button", { name: /^Close/ }));
  expect(screen.getByLabelText("address").textContent).toBe("?q=attend");
  expect((screen.getByRole("searchbox", { name: "Search guidelines" }) as HTMLInputElement).value).toBe("attend");
});
