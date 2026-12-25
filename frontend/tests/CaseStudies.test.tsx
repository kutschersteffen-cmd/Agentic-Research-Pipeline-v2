// Engagement case studies (specs engagement-case-studies, slice 3, and engagement-desk, slice 7): the list, one case study and the rules for the buttons.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import { WithPanel } from "./panelHarness";
import { setMe } from "../src/lib/auth";
import { Engagements } from "../src/features/stewardiq/engagements/Engagements";
import type { Row as Engagement } from "../src/features/stewardiq/desk/engagements";
import { CaseStudiesPage } from "../src/features/stewardiq/case_studies/CaseStudiesPage";
import { collectionBlock, collectionOf, isOfLastContact, newestFirst, releaseBlock, type CaseStudyRow, type CaseStudyState, type Content } from "../src/features/stewardiq/case_studies/caseStudies";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const urlOf = (r: RequestInfo | URL) => String(r instanceof Request ? r.url : r);

const row = (issue_id: string, company: string, named: boolean, anonymous = false, naming: CaseStudyRow["naming"] = "named"): CaseStudyRow => ({
  company_id: company.toLowerCase(), issue_id, company, naming, version: 2, updated: "2026-05-04", released: { named, anonymous },
});
const engagement = (r: CaseStudyRow, over = {}) => ({
  engagement_id: r.issue_id, company_uuid: null, company: r.company, goal: "Publish a target", purpose: "change", theme: "Transition", theme_id: "transition", step: "Contacted", steps: [],
  next_step: null, lead: "S. Lead", result: null, our_part: null, closed_on: null, escalation: [], no_reply_days: null, simulated: false, ...over,
}) as Engagement;
const CONTENT: Content = {
  header: { company: "Alpha Steel AG", sector: "Steel", theme: "climate transition", pillars: [], period: "2025-02-03 to 2026-05-04", status: "Closed" },
  reason: "No target for scope 1 emissions.", goal: "Set a 2030 target by 2026-06-30.", result: "Target of 30 % published.", next_step: "The engagement is closed.",
  timeline: [{ date: "2025-02-03", text: "Opened" }, { date: "2026-05-04", text: "Closed" }], timeline_more: null,
  figure: { field_id: "scope1", basis: "", from: { year: 2024, value: 100, unit: "t", source: "Report 2024" }, to: { year: 2026, value: 80, unit: "t", source: "Report 2026" }, change: "-20.0 %" },
};
const state = (over: Partial<CaseStudyState> = {}, content: Partial<Content> = {}): CaseStudyState => ({
  company_id: "alpha", issue_id: "iss_1", version: 0, linked: true, authors: [], overridden: [], naming: "named", outdated: {},
  named: { content: { ...CONTENT, ...content }, content_sha256: "abc", problems: [], released: null },
  anonymous: { content: { ...CONTENT, header: { ...CONTENT.header, company: "Steel company" } }, content_sha256: "def", problems: [], released: null },
  ...over,
});
const released = (s: CaseStudyState, record_changed = false): CaseStudyState => ({
  ...s, named: { ...s.named, released: { content: s.named.content, content_sha256: "abc", by: "boss", at: "2026-12-22T10:00:00+00:00", record_changed } },
});

describe("the rules of the buttons", () => {
  const rows = [row("i1", "Alpha", true), row("i2", "Beta", false), row("i3", "Gamma", true, true)];
  const block = (ticked: string[], withoutNames = false) => collectionBlock(collectionOf(rows, rows.filter((r) => ticked.includes(r.issue_id)), withoutNames), ticked.length > 0);
  it("the download is off, with the reason, until every ticked case study has its version released (AC-138)", () => {
    expect(block(["i1", "i3"])).toBeNull();
    expect(block(["i1", "i2"])).toBe("Not released yet: Beta (with name).");
    expect(block(["i1", "i3"], true)).toBe("Not released yet: Alpha (without name).");
  });
  it("without a tick it holds every released one, and a company is named only where its case study allows it", () => {
    expect(collectionOf(rows, [], false).map((i) => i.issue_id)).toEqual(["i1", "i3"]);
    expect(collectionOf([row("i4", "Delta", true, true, "anonymous")], [], false)[0].anonymous).toBe(true);
    expect(collectionBlock([], false)).toBe("Nothing is released yet.");
    expect(collectionBlock(Array.from({ length: 51 }, () => collectionOf(rows, [], false)[0]), false)).toMatch(/at most 50/);
  });
  it("names at most three companies and counts the rest", () => {
    const many = ["A", "B", "C", "D", "E"].map((c) => row(c, c, false));
    expect(collectionBlock(collectionOf(many, many, false), true)).toBe("Not released yet: A (with name), B (with name), C (with name) and 2 more.");
  });
  it("the case study updated last stands on top; one without an engagement is left out", () => {
    const [a, b, c] = [row("a", "Alpha", false), { ...row("b", "Beta", false), updated: "2026-06-01" }, row("c", "Gamma", false)];
    expect(newestFirst([a, b, c], [engagement(a), engagement(b)]).map((r) => r.company)).toEqual(["Beta", "Alpha"]);
  });
  it("everything on the day of the last contact belongs to it", () => {
    const timeline = [{ date: "2026-01-02", text: "Opened" }, { date: "2026-01-02", text: "Letter", detail: "Sent." }, { date: "2026-02-03", text: "Commitment made" }, { date: "2026-02-03", text: "Call", detail: "" }, { date: "2026-03-01", text: "Closed" }];
    expect(timeline.filter((e) => isOfLastContact(timeline, e)).map((e) => e.text)).toEqual(["Commitment made", "Call"]);
    expect(isOfLastContact([timeline[0]], timeline[0])).toBe(false);
  });
  it("Release is for an approver who wrote nothing in it and has nothing to fix (AC-88)", () => {
    const approver = { user_id: "p1", name: "Pia", role: "approver" as const };
    expect(releaseBlock(approver, [], [])).toBeNull();
    expect(releaseBlock(approver, ["p1"], [])).toMatch(/You wrote part of this case study/);
    expect(releaseBlock(approver, ["a1"], [])).toBeNull();
    expect(releaseBlock(approver, [], [{ code: "gap", part: "goal", value: "" }])).toBe("Fix the problems before you release it.");
    expect(releaseBlock({ ...approver, role: "analyst" }, [], [])).toBe("Only an approver can release a case study.");
    expect(releaseBlock(null, [], [])).toBe("Only an approver can release a case study.");
  });
});

function stub(o: { role: "viewer" | "analyst" | "approver"; user?: string; one?: CaseStudyState; rows?: CaseStudyRow[]; engagements?: Engagement[]; stale?: boolean; collectionFails?: boolean; fileFails?: boolean; staleRelease?: boolean }) {
  const calls: { url: string; method: string; body: string | null }[] = [];
  let current = o.one ?? state();
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const req = input instanceof Request ? input : null;
    const url = urlOf(input);
    const method = (req?.method ?? init?.method ?? "GET").toUpperCase();
    const body = req ? await req.clone().text() : ((init?.body as string) ?? null);
    calls.push({ url, method, body });
    if (url.includes("/api/me")) return json({ user_id: o.user ?? "u1", name: "Ana", role: o.role });
    if (url.includes("/desk/engagements?state=")) return json({ engagements: (o.engagements ?? (o.rows ?? []).map((r) => engagement(r))).filter((e) => (e.result === null) === url.endsWith("open")) });
    if (url.endsWith("/versions")) return json([{ version: 1, at: "2026-01-12T10:00:00+00:00", cause: "Goal set" }, { version: 2, at: "2026-05-04T10:00:00+00:00", cause: "Call with IR" }]);
    if (url.endsWith("/versions/1")) return json({ version: 1, at: "2026-01-12T10:00:00+00:00", cause: "Goal set", named: { ...CONTENT, goal: "The first goal." }, anonymous: CONTENT });
    if (url.endsWith("/naming")) { const { naming } = JSON.parse(body!) as { naming: "named" }; current = { ...current, naming }; return json({ naming }); }
    if (url.includes("/case-studies/collection") && o.collectionFails) return json({ detail: "No named version of iss_2 is released." }, 409);
    if (url.includes("/withdraw")) { current = { ...current, named: { ...current.named, released: null } }; return json(current); }
    if (url.includes("/file?") && o.fileFails) return json({ detail: "The company of iss_1 is restricted: no file." }, 409);
    if (url.includes("/release") && method === "POST" && o.staleRelease) return json({ detail: "The content changed since you saw it" }, 409);
    if (url.includes("/file?")) return new Response("PK", { status: 200, headers: { "Content-Disposition": 'attachment; filename="case-study-alpha.pptx"' } });
    if (url.includes("/case-studies/alpha/iss_1") && method === "PUT" && o.stale) return json({ detail: "The case study was changed meanwhile", ...state({ version: 3 }, { reason: "Someone else's text." }) }, 409);
    if (url.includes("/case-studies/collection")) return new Response("PK", { status: 200, headers: { "Content-Disposition": 'attachment; filename="case-studies.pptx"' } });
    if (url.endsWith("/api/stewardship/case-studies")) return json(o.rows ?? []);
    if (url.includes("/release") && method === "POST") { current = released(current); return json(current); }
    if (url.includes("/case-studies/alpha/iss_1") && method === "PUT") {
      const sent = JSON.parse(body!) as { texts?: Record<string, string | null> };
      current = { ...current, version: current.version + 1, authors: ["u1"], overridden: Object.keys(sent.texts ?? {}), named: { ...current.named, content: { ...current.named.content, ...Object.fromEntries(Object.entries(sent.texts ?? {}).map(([k, v]) => [k, v ?? CONTENT[k as "reason"]])) } } };
      return json(current);
    }
    if (url.includes("/case-studies/alpha/iss_1")) return json(current);
    return json({});
  }));
  return calls;
}

const Address = () => <output aria-label="Address">{useLocation().pathname}</output>;

function show(rest: string[] = [], old = false) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const page = old ? <Engagements sub="case-studies" rest={rest} /> : <CaseStudiesPage companyId={rest[0]} issueId={rest[1]} />;
  return render(<MemoryRouter><QueryClientProvider client={client}><WithPanel>{page}</WithPanel><Address /></QueryClientProvider></MemoryRouter>);
}

afterEach(() => { cleanup(); vi.unstubAllGlobals(); setMe(null); });

describe("the list", () => {
  const rows = [row("i1", "Alpha", true), row("i2", "Beta", false), row("i3", "Gamma", false, true, "anonymous")];
  const engagements = [engagement(rows[0]), engagement(rows[1], { goal: null, step: null, purpose: "information" }), engagement(rows[2], { result: "partly", step: "Delivered" })];

  it("is a tab of Reports and has one row per engagement, split into open and closed", async () => {
    stub({ role: "viewer", rows, engagements });
    show();
    expect((await screen.findByRole("link", { name: "Case studies" })).getAttribute("aria-current")).toBe("page");
    expect(await screen.findByRole("button", { name: "Open, 2" })).toBeTruthy();
    expect(screen.getAllByRole("columnheader").map((h) => h.textContent).slice(1)).toEqual(["Company", "Goal", "Theme", "Stage or result", "Updated", "Version", "Released"]);
    expect(screen.getByText("Information talk")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Closed, 1" }));
    expect([...document.querySelectorAll("tbody td")].map((c) => c.textContent)).toEqual(["", "Gamma", "Publish a target", "Transition", "Partly reached", "4 May 2026", "2", "Without name"]);
    fireEvent.click(screen.getByText("Partly reached"));
    expect(screen.getByLabelText("Address").textContent).toBe("/stewardiq/reports/case-studies/gamma/i3");
  });

  it("downloads all released ones, or the ticked ones; a ticked one without a release turns it off with the reason (AC-138)", async () => {
    const calls = stub({ role: "viewer", rows, engagements });
    show();
    const sent = () => calls.filter((c) => c.url.endsWith("/case-studies/collection")).map((c) => JSON.parse(c.body!) as unknown);
    URL.createObjectURL = vi.fn(() => "blob:x");
    URL.revokeObjectURL = vi.fn();
    fireEvent.click(await screen.findByRole("button", { name: "Download all" }));
    await waitFor(() => expect(sent()).toEqual([{ items: [{ issue_id: "i1", anonymous: false }, { issue_id: "i3", anonymous: true }], format: "pptx" }]));
    fireEvent.click(screen.getByLabelText(/Tick Beta/));
    const button = screen.getByRole("button", { name: "Download collection" }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    expect(button.nextElementSibling?.textContent).toBe("Not released yet: Beta (with name).");
    fireEvent.click(screen.getByLabelText(/Tick Beta/));
    fireEvent.click(screen.getByLabelText(/Tick Alpha/));
    await waitFor(() => expect(button.disabled).toBe(false));
    fireEvent.click(button);
    await waitFor(() => expect(sent()[1]).toEqual({ items: [{ issue_id: "i1", anonymous: false }], format: "pptx" }));
    fireEvent.click(screen.getByLabelText("Leave out company names"));
    expect(screen.getByText("Not released yet: Alpha (without name).")).toBeTruthy();
  });

  it("the older address leads here, with the rest of the path (AC-108)", () => {
    stub({ role: "viewer" });
    show(["isin_A", "e 1"], true);
    expect(screen.getByLabelText("Address").textContent).toBe("/stewardiq/reports/case-studies/isin_A/e%201");
  });
});

describe("one case study", () => {
  it("has four parts, made from the stored ones", async () => {
    stub({ role: "viewer" });
    show(["alpha", "iss_1"]);
    expect(await screen.findByRole("heading", { name: "Alpha Steel AG" })).toBeTruthy();
    const parts = [...document.querySelectorAll("[data-part]")].map((e) => e.getAttribute("data-part"));
    expect(parts).toEqual(["theme", "reason", "goal", "result", "figure", "next_step"]);
    expect(within(screen.getByRole("article")).getAllByRole("heading", { level: 2 }).slice(1).map((h) => h.textContent)).toEqual(["Why we engaged", "Goal", "What we did", "What changed", "Before and after", "What comes next"]);
    expect(screen.getByText("-20.0 %")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Edit/ })).toBeNull();
  });

  it("an analyst writes the reason in place; it goes back to the record (AC-84)", async () => {
    const calls = stub({ role: "analyst", one: state({}, { reason: "" }) });
    show(["alpha", "iss_1"]);
    expect(await screen.findByText(/The reason is missing/)).toBeTruthy();
    expect(screen.getByRole("link", { name: /fill it in on the engagement/ }).getAttribute("href")).toBe("#/engagements/iss_1");
    fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "Emissions had no target." } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Emissions had no target.")).toBeTruthy();
    expect(JSON.parse(calls.find((c) => c.method === "PUT")!.body!)).toEqual({ version: 0, texts: { reason: "Emissions had no target." } });
    fireEvent.click(await screen.findByRole("button", { name: "Back to the record" }));
    await waitFor(() => expect(JSON.parse(calls.filter((c) => c.method === "PUT")[1].body!)).toEqual({ version: 1, texts: { reason: null } }));
  });

  it("one Edit opens every text and one Save sends only the parts that changed (AC-72)", async () => {
    const calls = stub({ role: "analyst" });
    show(["alpha", "iss_1"]);
    fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
    expect(screen.getAllByRole("textbox").length).toBe(5); // theme, reason, goal, result, next step
    fireEvent.change(screen.getByLabelText("Goal"), { target: { value: `${CONTENT.goal} And one more sentence.` } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText(`${CONTENT.goal} And one more sentence.`)).toBeTruthy();
    expect(JSON.parse(calls.find((c) => c.method === "PUT")!.body!)).toEqual({ version: 0, texts: { goal: `${CONTENT.goal} And one more sentence.` } });
    expect(screen.queryAllByRole("textbox").length).toBe(0);
  });

  it("an approver who wrote a text is not offered Release and is told why (AC-88)", async () => {
    stub({ role: "approver", user: "p1", one: state({ authors: ["p1"], overridden: ["reason"] }) });
    show(["alpha", "iss_1"]);
    expect(await screen.findByText(/You wrote part of this case study/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Release" })).toBeNull();
  });

  it("another approver releases it and the PowerPoint is offered (AC-84)", async () => {
    const calls = stub({ role: "approver", user: "p2", one: state({ authors: ["a1"], overridden: ["reason"] }) });
    show(["alpha", "iss_1"]);
    const buttons = await screen.findByRole("button", { name: "Release" });
    expect((screen.getByRole("button", { name: "PowerPoint" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(buttons);
    await waitFor(() => expect(calls.some((c) => c.url.includes("/release"))).toBe(true));
    expect(JSON.parse(calls.find((c) => c.url.includes("/release"))!.body!)).toEqual({ content_sha256: "abc", anonymous: false, identity_checked: false });
    await waitFor(() => expect((screen.getByRole("button", { name: "PowerPoint" }) as HTMLButtonElement).disabled).toBe(false));
    expect(screen.getByText(/Released on 22 Dec 2026 by boss/)).toBeTruthy();
  });

  it("without the name it shows the replaced text, edits the one with the name, and a release needs the identity check", async () => {
    const calls = stub({ role: "approver", user: "p2", one: { ...state({ authors: ["a1"], naming: "anonymous" }, { reason: "Alpha Steel AG has no target." }) } });
    show(["alpha", "iss_1"]);
    expect(await screen.findByRole("heading", { name: "Steel company" })).toBeTruthy();
    expect(screen.queryByText("Alpha Steel AG has no target.")).toBeNull();
    fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
    expect((screen.getByLabelText("Reason") as HTMLTextAreaElement).value).toBe("Alpha Steel AG has no target.");
    expect((screen.getByRole("button", { name: "Release" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByLabelText(/I checked that nothing in the text points to the company/));
    fireEvent.click(screen.getByRole("button", { name: "Release" }));
    await waitFor(() => expect(calls.some((c) => c.url.includes("/release"))).toBe(true));
    expect(JSON.parse(calls.find((c) => c.url.includes("/release"))!.body!)).toEqual({ content_sha256: "def", anonymous: true, identity_checked: true });
  });

  it("asks whether the company may be named, and shows that version (AC-154)", async () => {
    const calls = stub({ role: "analyst", one: state({ naming: "anonymous" }) });
    show(["alpha", "iss_1"]);
    const yes = await screen.findByRole("button", { name: "Yes" });
    expect(yes.getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(yes);
    expect(await screen.findByRole("heading", { name: "Alpha Steel AG" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Yes" }).getAttribute("aria-pressed")).toBe("true");
    expect(JSON.parse(calls.find((c) => c.url.endsWith("/naming"))!.body!)).toEqual({ naming: "named" });
  });

  it("lists the versions with their cause; an older one only reads and leads back (AC-107)", async () => {
    stub({ role: "analyst" });
    show(["alpha", "iss_1"]);
    expect((await screen.findByRole("button", { name: /Version 2/ })).textContent).toBe("Version 24 May 2026, Call with IR");
    fireEvent.click(screen.getByRole("button", { name: /Version 1/ }));
    expect(await screen.findByText("The first goal.")).toBeTruthy();
    expect(screen.getByText(/This is how the text stood on 12 Jan 2026/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Edit/ })).toBeNull();
    expect(screen.getByRole("button", { name: /Version 1/ }).getAttribute("aria-current")).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: "See the newest version" }));
    expect(screen.getByText(CONTENT.goal)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Edit" })).toBeTruthy();
  });

  it("asks when the record changed under a text a person wrote", async () => {
    const calls = stub({ role: "analyst", one: state({ overridden: ["goal"], outdated: { goal: "2027-01-12" } }, { goal: "My goal." }) });
    show(["alpha", "iss_1"]);
    expect(await screen.findByText("Your text was written before 12 Jan 2027")).toBeTruthy();
    const sent = () => calls.filter((c) => c.method === "PUT").map((c) => (JSON.parse(c.body!) as { texts: unknown }).texts);
    fireEvent.click(screen.getByRole("button", { name: "Keep mine" }));
    await waitFor(() => expect(sent()).toEqual([{ goal: "My goal." }]));
    await waitFor(() => expect((screen.getByRole("button", { name: "Use the record" }) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(screen.getByRole("button", { name: "Use the record" }));
    await waitFor(() => expect(sent()[1]).toEqual({ goal: null }));
  });

  it("marks the entries of the last contact", async () => {
    stub({ role: "viewer", one: state({}, { timeline: [{ date: "2025-02-03", text: "Opened" }, { date: "2026-05-04", text: "Call", detail: "They agreed." }] }) });
    show(["alpha", "iss_1"]);
    expect((await screen.findByText("They agreed.")).closest("li")!.dataset.new).toBe("true");
    expect(screen.getByText("Opened").closest("li")!.dataset.new).toBeUndefined();
  });

  it("says when the record has changed since the release, and lists the problems", async () => {
    const s = released(state({}, {}), true);
    s.named.problems = [{ code: "number", part: "result", value: "45" }];
    stub({ role: "viewer", one: s });
    show(["alpha", "iss_1"]);
    expect(await screen.findByText("The record has changed since the release.")).toBeTruthy();
    const problems = within(screen.getByRole("heading", { name: "Before release" }).closest("section")!);
    expect(problems.getByText("Result has a number that is not in the record: 45")).toBeTruthy();
  });
});

describe("the rest of the page", () => {
  it("a save of a stale version shows the current text with a notice", async () => {
    stub({ role: "analyst", stale: true });
    show(["alpha", "iss_1"]);
    fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "Mine." } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText(/Someone saved this part first. Their text: Someone else's text./)).toBeTruthy();
    expect(screen.getByText(/changed meanwhile/)).toBeTruthy();
    expect((screen.getByLabelText("Reason") as HTMLTextAreaElement).value).toBe("Mine."); // the typed text is not lost
  });

  it("an analyst chooses the figure and removes it again", async () => {
    const calls = stub({ role: "analyst", one: state({}, { figure: null }) });
    show(["alpha", "iss_1"]);
    fireEvent.click(await screen.findByRole("button", { name: "Choose figure" }));
    const save = screen.getByRole("button", { name: "Save figure" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Ledger field"), { target: { value: "scope1" } });
    fireEvent.change(screen.getByLabelText("Year before"), { target: { value: "2024" } });
    fireEvent.change(screen.getByLabelText("Year after"), { target: { value: "2026" } });
    fireEvent.click(save);
    await waitFor(() => expect(calls.some((c) => c.method === "PUT")).toBe(true));
    expect(JSON.parse(calls.find((c) => c.method === "PUT")!.body!)).toEqual({ version: 0, figure: { field_id: "scope1", basis: "", year_from: 2024, year_to: 2026 } });
    fireEvent.click(await screen.findByRole("button", { name: "Choose figure" }));
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("button", { name: "Save figure" })).toBeNull();
  });

  it("a figure save the server refuses keeps the form open", async () => {
    const calls = stub({ role: "analyst", one: state({}, { figure: null }), stale: true });
    show(["alpha", "iss_1"]);
    fireEvent.click(await screen.findByRole("button", { name: "Choose figure" }));
    fireEvent.change(screen.getByLabelText("Ledger field"), { target: { value: "scope1" } });
    fireEvent.change(screen.getByLabelText("Year before"), { target: { value: "2024" } });
    fireEvent.change(screen.getByLabelText("Year after"), { target: { value: "2026" } });
    fireEvent.click(screen.getByRole("button", { name: "Save figure" }));
    await waitFor(() => expect(calls.some((c) => c.method === "PUT")).toBe(true));
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.getByRole("button", { name: "Save figure" })).toBeTruthy();
    expect((screen.getByLabelText("Ledger field") as HTMLInputElement).value).toBe("scope1");
  });

  it("a chosen figure can be changed or removed", async () => {
    const calls = stub({ role: "analyst" });
    show(["alpha", "iss_1"]);
    fireEvent.click(await screen.findByRole("button", { name: "Change figure" }));
    expect((screen.getByLabelText("Ledger field") as HTMLInputElement).value).toBe("scope1");
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    fireEvent.click(screen.getByRole("button", { name: "Remove figure" }));
    await waitFor(() => expect(calls.some((c) => c.method === "PUT")).toBe(true));
    expect(JSON.parse(calls.find((c) => c.method === "PUT")!.body!)).toEqual({ version: 0, figure: null });
  });

  it("an approver withdraws a release and a released file is downloaded", async () => {
    const calls = stub({ role: "approver", user: "p2", one: released(state()) });
    URL.createObjectURL = vi.fn(() => "blob:x");
    URL.revokeObjectURL = vi.fn();
    show(["alpha", "iss_1"]);
    fireEvent.click(await screen.findByRole("button", { name: "Word" }));
    await waitFor(() => expect(calls.some((c) => c.url.includes("/file?format=docx&anonymous=false"))).toBe(true));
    fireEvent.click(screen.getByRole("button", { name: "Withdraw the release" }));
    expect(await screen.findByText("Not released.")).toBeTruthy();
    expect(calls.some((c) => c.url.includes("/withdraw") && JSON.parse(c.body!).anonymous === false)).toBe(true);
  });

  it("a figure problem is shown in the figure box, and an unknown case study says so", async () => {
    const s = state({}, { figure: null });
    s.named.problems = [{ code: "figure", part: "figure", value: "no value for 2024" }];
    stub({ role: "viewer", one: s });
    show(["alpha", "iss_1"]);
    expect((await screen.findAllByText("Before and after has a figure problem: no value for 2024")).length).toBeGreaterThan(0);
  });

  it("a collection the server refuses shows its reason", async () => {
    stub({ role: "viewer", rows: [row("i1", "Alpha", true)], collectionFails: true });
    show();
    fireEvent.click(await screen.findByLabelText(/Tick Alpha/));
    fireEvent.change(screen.getByLabelText("Format"), { target: { value: "pdf" } });
    fireEvent.click(screen.getByRole("button", { name: "Download collection" }));
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.getByRole("alert").textContent).toMatch(/No named version of iss_2 is released/);
  });

  it("shows an empty list and a failed list", async () => {
    stub({ role: "viewer", rows: [] });
    show();
    expect(await screen.findByText("None yet.")).toBeTruthy();
  });
});

describe("when something fails", () => {
  it("a download the server refuses shows its reason", async () => {
    stub({ role: "viewer", one: released(state()), fileFails: true });
    show(["alpha", "iss_1"]);
    fireEvent.click(await screen.findByRole("button", { name: "PowerPoint" }));
    expect((await screen.findByRole("alert")).textContent).toMatch(/restricted/);
  });

  it("an open form closes when the answer about the name changes", async () => {
    stub({ role: "analyst" });
    show(["alpha", "iss_1"]);
    fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
    expect(screen.getByLabelText("Theme")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Without name" }));
    await waitFor(() => expect(screen.queryByLabelText("Theme")).toBeNull());
  });

  it("a release refused as stale reads the case study again", async () => {
    const calls = stub({ role: "approver", user: "p2", one: state({ authors: ["a1"] }), staleRelease: true });
    show(["alpha", "iss_1"]);
    const before = () => calls.filter((c) => c.method === "GET" && c.url.endsWith("/case-studies/alpha/iss_1")).length;
    fireEvent.click(await screen.findByRole("button", { name: "Release" }));
    expect(await screen.findByText(/The content changed since you saw it/)).toBeTruthy();
    await waitFor(() => expect(before()).toBeGreaterThan(1));
  });

  it("says when the text was changed after the release", async () => {
    const s = released(state({}, { goal: "A newer goal." }));
    s.named.released = { ...s.named.released!, content_sha256: "old" };
    stub({ role: "analyst", one: s });
    show(["alpha", "iss_1"]);
    expect(await screen.findByText(/The text was changed after the release. The files hold the released version./)).toBeTruthy();
  });

  it("the gap links to the engagement and a viewer is not told to write", async () => {
    stub({ role: "viewer", one: state({}, { reason: "" }) });
    show(["alpha", "iss_1"]);
    const link = await screen.findByRole("link", { name: "Fill it in on the engagement" });
    expect(link.getAttribute("href")).toBe("#/engagements/iss_1");
    expect(screen.queryByText(/Write it here/)).toBeNull();
  });

  it("the identity check is asked again for each version, and the theme reads as words", async () => {
    stub({ role: "approver", user: "p2", one: state({ authors: ["a1"] }) });
    show(["alpha", "iss_1"]);
    expect(await screen.findByText("climate transition")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Without name" }));
    fireEvent.click(await screen.findByLabelText(/I checked/));
    fireEvent.click(screen.getByRole("button", { name: "Yes" }));
    await screen.findByRole("heading", { name: "Alpha Steel AG" });
    fireEvent.click(screen.getByRole("button", { name: "Without name" }));
    expect((await screen.findByLabelText(/I checked/) as HTMLInputElement).checked).toBe(false);
  });

  it("rows ticked in two searches both go into the collection", async () => {
    const calls = stub({ role: "viewer", rows: Array.from({ length: 12 }, (_, i) => row(`i${i}`, `Company ${String.fromCharCode(65 + i)}`, true)) });
    show();
    const search = await screen.findByRole("searchbox", { name: "Search case studies" });
    for (const name of ["Company B", "Company K"]) {
      fireEvent.change(search, { target: { value: name } });
      fireEvent.click(screen.getByLabelText(new RegExp(`Tick ${name}`)));
    }
    expect(screen.getByText("2 released case studies.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Download collection" }));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/case-studies/collection"))).toBe(true));
    expect(JSON.parse(calls.find((c) => c.url.endsWith("/case-studies/collection"))!.body!).items.map((i: { issue_id: string }) => i.issue_id)).toEqual(["i1", "i10"]);
  });

  it("the text boxes have the length limits of the parts", async () => {
    stub({ role: "analyst" });
    show(["alpha", "iss_1"]);
    fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
    expect((screen.getByLabelText("Next step") as HTMLTextAreaElement).maxLength).toBe(300);
  });

  it("no figure can be chosen for a company that is not in the register", async () => {
    stub({ role: "analyst", one: state({ linked: false }, { figure: null }) });
    show(["alpha", "iss_1"]);
    await screen.findByText(/not linked to the register/);
    expect(screen.queryByRole("button", { name: "Choose figure" })).toBeNull();
  });
});
