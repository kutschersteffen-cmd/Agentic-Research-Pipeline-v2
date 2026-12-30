// Spec engagement-desk, slice 2: the Engagements pages of StewardIQ against a stubbed API.
import { pickIn } from "./pick";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes, useLocation, useParams } from "react-router-dom";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { Engagements } from "../src/features/stewardiq/engagements/Engagements";
import { PanelHost } from "./PanelHost";

const YEAR = new Date().getUTCFullYear();
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const STEPS = ["Goal set", "Contacted", "Acknowledged", "Promised", "Delivered"].map((name, i) => ({ name, date: i < 2 ? "2026-10-14" : null }));
const PROMISE = { commitment_id: "p1", text: "Publish the audits", made_at: "2026-11-01", due: "2026-12-01", status: "open", partly: false, evidence: null, contact_id: "c1" };
const PAGE = {
  engagement_id: "e1", company_id: "isin_A", company_uuid: "c-a", company: "Alpha Steel", goal: "Publish a target for 2030.", purpose: "change", theme: "Transition", theme_id: "transition",
  step: "Contacted", steps: STEPS, next_step: { text: "Call the chair", due: "2099-01-14" }, lead: "Ana", result: null, our_part: null, closed_on: null, escalation: [], escalation_stage: "private_engagement", no_reply_days: null, simulated: false,
  question: null, objective: { objective_id: "o1", description: "Publish a target for 2030.", target_date: "2027-06-30", measured_by: "25 % less" }, promises: [PROMISE],
  events: [{ at: "2026-10-28", kind: "letter", title: "Letter to the chair", text: "We ask for a target.", by: "Ana", contact_id: "c1" }, { at: "2026-10-14", kind: "started", title: "Goal set", text: "Until 2027-06-30.", by: "Ana", contact_id: null }],
  not_met: [{ text: "Suppliers are audited", value: 40, unit: "%", source: "Annual report, page 12" }], open_questions: [{ question: "When does the board decide?", asked_on: "2026-10-28" }], joint: null, investment_view: null, held_eur: 74_000_000, portfolios: 3,
};

let page: Record<string, unknown>;
let sent: [method: string, path: string, body: Record<string, unknown>][];
let refuse: [body: unknown, status: number] | null;
let meetingDate = "2099-05-12";

beforeEach(() => {
  meetingDate = "2099-05-12";
  [page, sent, refuse] = [PAGE, [], null];
  setMe({ user_id: "u", name: "Ana", role: "analyst", roles: ["holdings_reader"], entitled_sources: null, wall_id: null, approves_own: false } as Parameters<typeof setMe>[0]);
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(input, init);
    const { pathname, searchParams } = new URL(request.url);
    if (request.method !== "GET") {
      sent.push([request.method, pathname.replace(/.*\/desk\/engagements/, ""), await request.json()]);
      return refuse ? json(...refuse) : pathname.endsWith("/engagements") ? json({ engagement_id: "e1" }, 201) : json(page);
    }
    if (pathname.endsWith("/desk/engagements")) return json({ engagements: searchParams.get("state") === "closed" ? [{ ...PAGE, engagement_id: "e9", company: "Omega", result: "not_reached", our_part: "not_known", closed_on: "2026-12-01" }] : [PAGE, { ...PAGE, engagement_id: "e2", company: "Beta Power", lead: "Ben", no_reply_days: 61 }] });
    if (pathname.endsWith("/desk/engagements/e1")) return json(page);
    if (pathname.includes("/desk/lists/")) return json({ year: YEAR, version: 1, holdings_as_of: null, held_companies: null, history: [], companies: [{ company_uuid: "c-a", themes: ["nature"], individual_theme: null, lead: "Ben" }] });
    if (pathname.endsWith("/meetings")) return json({ meetings: [{ meeting_id: "m", meeting_date: meetingDate, meeting_type: "Annual", source: "vds", items: [] }] });
    if (pathname.endsWith("/analysis")) return json({ tiles: {}, sectors: [], companies: [{ issuer_ref: "isin_A", company: "Alpha Steel", walk_talk: { walk_pct: 45.8, talk_pct: 65.2 }, capex: { gap_pp: -1 } }] });
    if (pathname.endsWith("/stewardship")) return json({ programmes: [], engagements: [], contacts: [] });
    if (pathname === "/api/companies/c-a") return json({ id: "c-a", name: "Alpha Steel", identifiers: [] });
    return json({}, 404);
  });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); setMe(null); });

function Page() {
  const rest = (useParams()["*"] ?? "").split("/").filter(Boolean);
  const { pathname, search } = useLocation();
  return <><output>{pathname}</output><Engagements sub={rest[0]} rest={rest.slice(1)} search={search} /></>;
}
const open = (path = "") => render(
  <QueryClientProvider client={createQueryClient()}>
    <MemoryRouter initialEntries={[`/engagements${path}`]}><PanelHost><Routes><Route path="/engagements/*" element={<Page />} /></Routes></PanelHost></MemoryRouter>
  </QueryClientProvider>,
);
const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

describe("the lists", () => {
  it("shows the open ones, mine only on request, and opens one with a click", async () => {
    open();
    const beta = (await screen.findByRole("link", { name: "Beta Power" })).closest("tr")!;
    expect(within(beta).getByText("No reply for 61 days")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open, 2" }).getAttribute("aria-current")).toBe("page");
    press("Mine");
    expect(screen.queryByText("Beta Power")).toBeNull();
    fireEvent.click(screen.getByText("Publish a target for 2030."));
    expect(await screen.findByRole("heading", { name: "Publish a target for 2030." })).toBeTruthy();
  });

  it("shows how the closed ones ended", async () => {
    open("/closed");
    const row = (await screen.findByRole("link", { name: "Omega" })).closest("tr")!;
    for (const text of ["Not reached", "Not known", "1 Dec 2026"]) expect(within(row).getByText(text)).toBeTruthy();
  });
});

describe("the page of an engagement", () => {
  it("shows goal, steps, next step, promises and what happened at once, and the holding beside it", async () => {
    open("/e1");
    expect(await screen.findByText("Transition · Measured by: 25 % less · Until 30 Jun 2027 · Lead: Ana")).toBeTruthy();
    expect(screen.getByRole("list", { name: "Steps" }).querySelectorAll("[data-done]").length).toBe(2);
    expect(screen.getByText("Call the chair")).toBeTruthy();
    expect(screen.getByText("Until 30 Jun 2027.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Letter to the chair" }).getAttribute("href")).toBe("#/companies/c-a/stewardship/c1");
    expect(screen.getByText("€74m")).toBeTruthy();
    expect(await screen.findByText("12 May 2099")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Case study" }).getAttribute("href")).toBe("#/stewardiq/reports/case-studies/isin_A/e1");
  });

  it("asks for the rest and a new date when a promise is partly kept", async () => {
    open("/e1");
    fireEvent.click(await screen.findByRole("button", { name: "Check" }));
    expect(screen.queryByLabelText("New date")).toBeNull();
    fireEvent.click(screen.getByLabelText("Partly"));
    type("Evidence", "Report, p. 12"); type("What is missing", "9 audits"); type("New date", "2027-03-31");
    press("Save");
    await screen.findByText("Call the chair");
    expect(sent).toEqual([["POST", "/e1/promises/p1/check", { kept: "partly", evidence: "Report, p. 12", rest: "9 audits", rest_due: "2027-03-31" }]]);
  });

  it("offers only stronger stages", async () => {
    page = { ...PAGE, escalation_stage: "escalation_to_chair", escalation: [{ step: "escalation_to_chair", reason: "r", agreed_with: null, owner: null, meeting: null, at: "2026-12-01", by: "Ana" }] };
    open("/e1");
    fireEvent.click(await screen.findByRole("button", { name: "Escalate" }));
    expect(screen.queryByLabelText("Stage 3 · Escalation to Chair")).toBeNull();
    fireEvent.click(screen.getByLabelText("Stage 4 · Vote Against Management"));
    expect(screen.getByText("ARP recommends a vote, it never casts one")).toBeTruthy();
    expect(screen.getByLabelText("Stage 5 · File / Co-file Resolution")).toBeTruthy();
    expect(screen.getByLabelText("Stage 6 · Public Statement")).toBeTruthy();
  });

  it("opens the investors from a button of its own", async () => {
    open("/e1");
    fireEvent.click(await screen.findByRole("button", { name: "Join other investors" }));
    type("Investor 1", "Investor A");
    fireEvent.change(screen.getByLabelText("Role of investor 1"), { target: { value: "lead" } });
    press("Add investor"); type("Investor 2", "Investor B");
    fireEvent.change(screen.getByLabelText("Role of investor 2"), { target: { value: "lead" } });
    press("Save");
    await waitFor(() => expect(sent).toEqual([["POST", "/e1/joint", { our_role: "supports", our_part: "", investors: [{ name: "Investor A", role: "supports" }, { name: "Investor B", role: "lead" }] }]]));
  });

  it("tells a promise kept in part from one kept in full, and has nothing to save once every stage is reached", async () => {
    page = { ...PAGE, promises: [{ ...PROMISE, status: "verified", partly: true }, { ...PROMISE, commitment_id: "p2", status: "verified" }], escalation_stage: "public_statement", escalation: [{ step: "public_statement", reason: "R", agreed_with: null, owner: null, meeting: null, at: "2026-12-01", by: "Ana" }] };
    open("/e1");
    expect(await screen.findByText("Partly kept")).toBeTruthy();
    expect(screen.getByText("Kept")).toBeTruthy();
    press("Escalate");
    expect(screen.getByText("The strongest stage is reached already.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
  });

  it("says that nothing is shared until compliance has checked", async () => {
    page = { ...PAGE, joint: { state: "waiting", investors: [{ name: "Investor A", role: "supports" }], our_role: "lead", our_part: null, check: null } };
    open("/e1");
    expect(await screen.findByText("Waiting for compliance")).toBeTruthy();
    type("Checked by", "C. Check"); type("Note", "No voting agreement");
    press("Record the check");
    await waitFor(() => expect(sent[0]?.slice(0, 2)).toEqual(["POST", "/e1/joint/check"]));
  });

  it("asks what to do after 60 days without a reply", async () => {
    page = { ...PAGE, no_reply_days: 61 };
    open("/e1");
    expect(await screen.findByText("No reply for 61 days")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Send a reminder" }).getAttribute("href")).toBe("#/engagements/e1/letter");
    press("Wait 30 days");
    await waitFor(() => expect(sent).toEqual([["POST", "/e1/wait", { days: 30 }]]));
  });

  it("closes with evidence for a reached goal, and shows the server's refusal", async () => {
    refuse = [{ detail: "This engagement is closed." }, 409];
    open("/e1");
    fireEvent.click(await screen.findByRole("button", { name: "Close" }));
    const evidence = screen.getByLabelText("Evidence") as HTMLTextAreaElement;
    fireEvent.click(screen.getByLabelText("Not reached"));
    expect(evidence.required).toBe(false);
    fireEvent.click(screen.getByLabelText("Reached"));
    expect(evidence.required).toBe(true);
    type("What changed", "A target"); type("Evidence", "Report"); press("Close engagement");
    expect((await screen.findByRole("alert")).textContent).toBe("This engagement is closed.");
  });

  it("offers only `Open again` on a closed one", async () => {
    page = { ...PAGE, result: "reached", our_part: "one_of_several", closed_on: "2026-12-20" };
    open("/e1");
    expect(await screen.findByText("We were one of several investors. Closed on 20 Dec 2026")).toBeTruthy();
    for (const name of ["Edit goal", "Close", "Escalate", "Check", "Log contact", "Hand over"]) expect(screen.queryByRole("button", { name })).toBeNull();
    expect(screen.getByRole("button", { name: "Open again" })).toBeTruthy();
  });

  it("lets a viewer read and change nothing", async () => {
    setMe({ user_id: "v", name: "v", role: "viewer", roles: [], entitled_sources: null, wall_id: null, approves_own: false } as Parameters<typeof setMe>[0]);
    page = { ...PAGE, held_eur: null, portfolios: null };
    open("/e1");
    expect(await screen.findByText("You may not see holdings.")).toBeTruthy();
    expect(within(document.querySelector<HTMLElement>(".dk-page")!).queryAllByRole("button").map((b) => b.textContent)).toEqual(["Company"]);
  });

  it("turns an information talk into an engagement without asking for a reason", async () => {
    page = { ...PAGE, purpose: "information", goal: null, objective: null, question: "How do you choose candidates?", step: null, steps: [], promises: [] };
    open("/e1");
    expect(await screen.findByRole("heading", { name: "How do you choose candidates?" })).toBeTruthy();
    expect(screen.queryByRole("list", { name: "Steps" })).toBeNull();
    press("Turn into an engagement");
    expect(screen.queryByLabelText("Why the change")).toBeNull();
    type("What should change", "An independent board"); type("Until", "2027-06-30"); press("Save");
    await waitFor(() => expect(sent[0]?.slice(0, 2)).toEqual(["PUT", "/e1/goal"]));
  });

  it("prepares the next talk from the record", async () => {
    open("/e1/prepare");
    expect(await screen.findByText("When does the board decide?")).toBeTruthy();
    expect(screen.getByText("Internal")).toBeTruthy();
    expect(screen.getByText("Publish the audits")).toBeTruthy();
    expect(screen.getByText(/Suppliers are audited/).textContent).toBe("Suppliers are audited. Found: 40 %, Annual report, page 12");
  });

  it("says none on file when the last meeting is past, and links to logging this meeting", async () => {
    meetingDate = "2025-04-30";
    open("/e1/prepare");
    const meeting = within(await screen.findByRole("region", { name: "Shareholder meeting" }));
    expect(await meeting.findByText("None on file")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Log this meeting" }).getAttribute("href")).toBe("#/stewardiq/log");
  });

  it("shows the holding, the plan against action and the shareholder meeting beside the page (AC-28)", async () => {
    page = { ...PAGE, held_eur: 2_700_000, portfolios: 3 };
    open("/e1/prepare");
    const holding = within(await screen.findByRole("region", { name: "Our holding" }));
    expect(holding.getByText("€2.7m")).toBeTruthy();
    expect(holding.getByText("3")).toBeTruthy();
    const plan = within(await screen.findByRole("region", { name: "Plan against action" }));
    expect(plan.getByText("45.8 %")).toBeTruthy();
    expect(plan.getByText("−1 pp")).toBeTruthy();
    expect(plan.getByRole("link", { name: "Open plan assessment" }).getAttribute("href")).toBe("#/transition/company/isin_A");
    const meeting = within(screen.getByRole("region", { name: "Shareholder meeting" }));
    expect(await meeting.findByText("12 May 2099")).toBeTruthy();
    expect(meeting.getByText("Stage 1, Private Engagement")).toBeTruthy();
  });
});

  // spec engagement-votes-targets, AC-37: the list has the company on Nature
  it("takes the theme of the address before the one of the list", async () => {
    open("/new?company=c-a&theme=transition");
    const theme = await screen.findByLabelText<HTMLSelectElement>(/^Theme/);
    await screen.findByText("On the list for");
    expect(theme.value).toBe("transition");
    cleanup();
    open("/new?company=c-a&theme=weather");
    await screen.findByText("On the list for");
    expect(screen.getByLabelText<HTMLSelectElement>(/^Theme/).value).toBe("nature");
  });

describe("a new engagement", () => {
  it("starts on a theme of the list, notes another one and links the one that is open already", async () => {
    refuse = [{ detail: "There is already an open engagement on Transition.", engagement_id: "e1" }, 409];
    open("/new?company=c-a");
    await screen.findByText("Alpha Steel");
    await waitFor(() => expect((screen.getByLabelText("Theme") as HTMLSelectElement).value).toBe("nature"));
    expect((screen.getByLabelText("Lead") as HTMLInputElement).value).toBe("Ben");
    type("Theme", "transition");
    expect(screen.getByText(`Not on the engagement list ${YEAR} for this company.`)).toBeTruthy();
    fireEvent.click(screen.getByLabelText("Ask for information"));
    expect(screen.queryByLabelText("Until")).toBeNull();
    type("What we want to know", "How?"); press("Start");
    expect((await screen.findByRole("link", { name: "Open it" })).getAttribute("href")).toBe("#/engagements/e1");
    expect(sent[0][2]).toEqual({ company_uuid: "c-a", purpose: "information", theme_id: "transition", lead: "Ben", question: "How?" });
  });
});

it("opens the page of an engagement from its older address", async () => {
  open("?company=isin_A&issue=e1");
  expect(await screen.findByRole("heading", { name: "Publish a target for 2030." })).toBeTruthy();
  expect(screen.getByText("/engagements/e1")).toBeTruthy();
});

describe("the ideas of December 2026", () => {
  it("changes the lead in its row as a hand-over, says so, and takes it back", async () => {
    open();
    await pickIn(await screen.findByRole("combobox", { name: "Lead of Beta Power" }), "Ana");
    await waitFor(() => expect(sent).toEqual([["POST", "/e2/hand-over", { lead: "Ana", note: null }]]));
    expect(await screen.findByText("Ana leads Beta Power now.")).toBeTruthy();
    press("Undo");
    await waitFor(() => expect(sent[1]).toEqual(["POST", "/e2/hand-over", { lead: "Ben", note: null }]));
  });
  it("keeps Undo when the row leaves the list with its new lead, and says why an Undo failed", async () => {
    open();
    await screen.findByRole("link", { name: "Beta Power" });
    press("Mine");
    page = { ...PAGE, lead: "Ben" };
    await pickIn(screen.getByRole("combobox", { name: "Lead of Alpha Steel" }), "Ben");
    expect(await screen.findByText("Ben leads Alpha Steel now.")).toBeTruthy();
    refuse = [{ detail: "Closed meanwhile." }, 409];
    press("Undo");
    expect(await screen.findByText("Alpha Steel could not be given back to Ana: Closed meanwhile.")).toBeTruthy();
    expect(sent.map(([, path, body]) => [path, body.lead])).toEqual([["/e1/hand-over", "Ben"], ["/e1/hand-over", "Ana"]]);
  });
  it("puts a slow Undo on its own engagement, and tells its refusal after a later change", async () => {
    open();
    await pickIn(await screen.findByRole("combobox", { name: "Lead of Beta Power" }), "Ana");
    await screen.findByText("Ana leads Beta Power now.");
    const answered = vi.mocked(fetch);
    const answers: ((r: Response) => void)[] = [];
    vi.stubGlobal("fetch", (input: RequestInfo | URL, init?: RequestInit) => (new Request(input, init).method === "GET" ? answered(input, init) : new Promise<Response>((done) => answers.push(done))));
    press("Undo");
    await waitFor(() => expect(answers.length).toBe(1));
    await pickIn(screen.getByRole("combobox", { name: "Lead of Alpha Steel" }), "Ben");
    await waitFor(() => expect(answers.length).toBe(2));
    answers[1](json({ ...PAGE, lead: "Ben" }));
    await screen.findByText("Ben leads Alpha Steel now.");
    press("Undo");
    await waitFor(() => expect(answers.length).toBe(3));
    answers[0](json({ detail: "Closed meanwhile." }, 409));
    expect(await screen.findByText("Beta Power could not be given back to Ben: Closed meanwhile.")).toBeTruthy();
    press("Dismiss");
    expect(screen.queryByText(/could not be given back/)).toBeNull();
  });
  it("opens no engagement with the click that closes the list of names", async () => {
    open();
    fireEvent.click(await screen.findByRole("combobox", { name: "Lead of Beta Power" }));
    const row = screen.getByRole("link", { name: "Alpha Steel" }).closest("tr")!;
    fireEvent.pointerDown(row);
    fireEvent.click(row);
    expect(screen.getByText("/engagements")).toBeTruthy();
    fireEvent.keyDown(document.activeElement ?? document.body, { key: "Escape" });
    await waitFor(() => expect(screen.getByRole("combobox", { name: "Lead of Beta Power" }).getAttribute("aria-expanded")).toBe("false"));
    fireEvent.pointerDown(row);
    fireEvent.click(row);
    expect(await screen.findByText("/engagements/e1")).toBeTruthy();
  });
  it("lets a viewer read the lead, not change it", async () => {
    setMe({ user_id: "u", name: "Vic", role: "viewer", roles: [], entitled_sources: null, wall_id: null, approves_own: false } as unknown as Parameters<typeof setMe>[0]);
    open();
    expect(await screen.findByText("Ben")).toBeTruthy();
    expect(screen.queryByRole("combobox")).toBeNull();
  });
  it("shows the engagements by stage", async () => {
    open();
    await screen.findByRole("link", { name: "Beta Power" });
    press("Board");
    const contacted = within(screen.getByRole("region", { name: "Contacted" }));
    expect(contacted.getAllByRole("link").map((a) => a.getAttribute("href"))).toEqual(["#/engagements/e1", "#/engagements/e2"]);
    expect(contacted.getByText("No reply for 61 days")).toBeTruthy();
    expect(within(screen.getByRole("region", { name: "Delivered" })).queryAllByRole("link")).toEqual([]);
    press("List");
    expect(screen.getByRole("table")).toBeTruthy();
  });
  it("says how many the filters hide, and shows them again", async () => {
    open();
    await screen.findByRole("link", { name: "Beta Power" });
    press("Mine");
    expect(screen.getByText("1 engagement is hidden by filters.")).toBeTruthy();
    press("Show all");
    expect(screen.getByRole("link", { name: "Beta Power" })).toBeTruthy();
  });
});
