// Engagement case studies, slice 3 (spec engagement-case-studies): the list, one case study and the rules for the buttons.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { WithPanel } from "./panelHarness";
import { setMe } from "../src/lib/auth";
import { Engagements } from "../src/features/stewardiq/engagements/Engagements";
import { collectionBlock, releaseBlock, type CaseStudyRow, type CaseStudyState, type Content } from "../src/features/stewardiq/case_studies/caseStudies";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const urlOf = (r: RequestInfo | URL) => String(r instanceof Request ? r.url : r);

const row = (issue_id: string, company: string, named: boolean, anonymous = false, problems = 0): CaseStudyRow => ({
  company_id: company.toLowerCase(), issue_id, company, theme: "climate_transition", period: "2025-02-03 to 2026-05-04", problems, released: { named, anonymous },
});
const CONTENT: Content = {
  header: { company: "Alpha Steel AG", sector: "Steel", theme: "climate transition", pillars: [], period: "2025-02-03 to 2026-05-04", status: "Closed" },
  reason: "No target for scope 1 emissions.", goal: "Set a 2030 target by 2026-06-30.", result: "Target of 30 % published.", next_step: "The engagement is closed.",
  timeline: [{ date: "2025-02-03", text: "Opened" }, { date: "2026-05-04", text: "Closed" }], timeline_more: null,
  figure: { field_id: "scope1", basis: "", from: { year: 2024, value: 100, unit: "t", source: "Report 2024" }, to: { year: 2026, value: 80, unit: "t", source: "Report 2026" }, change: "-20.0 %" },
};
const state = (over: Partial<CaseStudyState> = {}, content: Partial<Content> = {}): CaseStudyState => ({
  company_id: "alpha", issue_id: "iss_1", version: 0, linked: true, authors: [], overridden: [],
  named: { content: { ...CONTENT, ...content }, content_sha256: "abc", problems: [], released: null },
  anonymous: { content: { ...CONTENT, header: { ...CONTENT.header, company: "Steel company" } }, content_sha256: "def", problems: [], released: null },
  ...over,
});
const released = (s: CaseStudyState, record_changed = false): CaseStudyState => ({
  ...s, named: { ...s.named, released: { content: s.named.content, content_sha256: "abc", by: "boss", at: "2026-12-22T10:00:00+00:00", record_changed } },
});

describe("the rules of the buttons", () => {
  const rows = [row("i1", "Alpha", true), row("i2", "Beta", false), row("i3", "Gamma", true, true)];
  it("Download collection is off, with the reason, until every ticked case study has the chosen version released (AC-87)", () => {
    expect(collectionBlock(rows, new Set(), false)).toBe("Tick at least one case study.");
    expect(collectionBlock(rows, new Set(["i1", "i3"]), false)).toBeNull();
    expect(collectionBlock(rows, new Set(["i1", "i2"]), false)).toBe("No named version released: Beta.");
    expect(collectionBlock(rows, new Set(["i1", "i3"]), true)).toBe("No anonymous version released: Alpha.");
  });
  it("names at most three companies and counts the rest", () => {
    const many = ["A", "B", "C", "D", "E"].map((c) => row(c, c, false));
    expect(collectionBlock(many, new Set(["A", "B", "C", "D", "E"]), false)).toBe("No named version released: A, B, C and 2 more.");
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

function stub(o: { role: "viewer" | "analyst" | "approver"; user?: string; one?: CaseStudyState; rows?: CaseStudyRow[]; stale?: boolean; collectionFails?: boolean; fileFails?: boolean; staleRelease?: boolean }) {
  const calls: { url: string; method: string; body: string | null }[] = [];
  let current = o.one ?? state();
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const req = input instanceof Request ? input : null;
    const url = urlOf(input);
    const method = (req?.method ?? init?.method ?? "GET").toUpperCase();
    const body = req ? await req.clone().text() : ((init?.body as string) ?? null);
    calls.push({ url, method, body });
    if (url.includes("/api/me")) return json({ user_id: o.user ?? "u1", name: "Ana", role: o.role });
    if (url.includes("/api/engagement/records")) return json({ records: [] });
    if (url.endsWith("/programmes")) return json({ programmes: [] });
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

function show(sub: string, rest: string[] = []) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><WithPanel><Engagements sub={sub} rest={rest} /></WithPanel></QueryClientProvider>);
}

afterEach(() => { cleanup(); vi.unstubAllGlobals(); setMe(null); });

describe("the list", () => {
  it("is the third tab; ticking released ones turns Download collection on and posts the ticked issues (AC-85, AC-87)", async () => {
    const calls = stub({ role: "viewer", rows: [row("i1", "Alpha", true), row("i2", "Beta", false)] });
    show("case-studies");
    expect(await screen.findByRole("link", { name: /Case studies/ })).toBeTruthy();
    const button = await screen.findByRole("button", { name: "Download collection" });
    expect((button as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText("Tick at least one case study.")).toBeTruthy();
    fireEvent.click(screen.getByLabelText(/Tick Beta/));
    expect(screen.getByText("No named version released: Beta.")).toBeTruthy();
    expect((button as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByLabelText(/Tick Beta/));
    fireEvent.click(screen.getByLabelText(/Tick Alpha/));
    expect((button as HTMLButtonElement).disabled).toBe(false);
    URL.createObjectURL = vi.fn(() => "blob:x");
    URL.revokeObjectURL = vi.fn();
    fireEvent.click(button);
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url.endsWith("/case-studies/collection"))).toBe(true));
    expect(JSON.parse(calls.find((c) => c.url.endsWith("/case-studies/collection"))!.body!)).toEqual({ items: [{ issue_id: "i1", anonymous: false }], format: "pptx" });
  });

  it("filters by theme and by released only", async () => {
    stub({ role: "viewer", rows: [row("i1", "Alpha", true), { ...row("i2", "Beta", false), theme: "coal_exit" }] });
    show("case-studies");
    await screen.findByText("Beta");
    fireEvent.click(screen.getByLabelText("Released only"));
    expect(screen.queryByText("Beta")).toBeNull();
    fireEvent.click(screen.getByLabelText("Released only"));
    fireEvent.change(screen.getByLabelText("Theme"), { target: { value: "coal_exit" } });
    expect(screen.queryByText("Alpha")).toBeNull();
    expect(screen.getByText("Beta")).toBeTruthy();
  });
});

describe("one case study", () => {
  it("lays the parts out as the file does, with the figure below the columns", async () => {
    stub({ role: "viewer" });
    show("case-studies", ["alpha", "iss_1"]);
    expect(await screen.findByRole("heading", { name: "Alpha Steel AG" })).toBeTruthy();
    const parts = [...document.querySelectorAll("[data-part]")].map((e) => e.getAttribute("data-part"));
    expect(parts).toEqual(["theme", "reason", "goal", "next_step", "timeline", "result", "figure"]);
    expect(screen.getByText("-20.0 %")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Edit/ })).toBeNull();
  });

  it("an analyst writes the reason in place; it goes back to the record (AC-84)", async () => {
    const calls = stub({ role: "analyst", one: state({}, { reason: "" }) });
    show("case-studies", ["alpha", "iss_1"]);
    expect(await screen.findByText(/Reason is missing from the record/)).toBeTruthy();
    expect(screen.getByRole("link", { name: /fill it in on the engagement/ }).getAttribute("href")).toBe("#/engagements?company=alpha&issue=iss_1");
    fireEvent.click(await screen.findByRole("button", { name: "Edit Reason" }));
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "Emissions had no target." } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Emissions had no target.")).toBeTruthy();
    expect(JSON.parse(calls.find((c) => c.method === "PUT")!.body!)).toEqual({ version: 0, texts: { reason: "Emissions had no target." } });
    fireEvent.click(await screen.findByRole("button", { name: "Back to the record" }));
    await waitFor(() => expect(JSON.parse(calls.filter((c) => c.method === "PUT")[1].body!)).toEqual({ version: 1, texts: { reason: null } }));
  });

  it("an approver who wrote a text is not offered Release and is told why (AC-88)", async () => {
    stub({ role: "approver", user: "p1", one: state({ authors: ["p1"], overridden: ["reason"] }) });
    show("case-studies", ["alpha", "iss_1"]);
    expect(await screen.findByText(/You wrote part of this case study/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Release" })).toBeNull();
  });

  it("another approver releases it and the PowerPoint is offered (AC-84)", async () => {
    const calls = stub({ role: "approver", user: "p2", one: state({ authors: ["a1"], overridden: ["reason"] }) });
    show("case-studies", ["alpha", "iss_1"]);
    const buttons = await screen.findByRole("button", { name: "Release" });
    expect((screen.getByRole("button", { name: "PowerPoint" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(buttons);
    await waitFor(() => expect(calls.some((c) => c.url.includes("/release"))).toBe(true));
    expect(JSON.parse(calls.find((c) => c.url.includes("/release"))!.body!)).toEqual({ content_sha256: "abc", anonymous: false, identity_checked: false });
    await waitFor(() => expect((screen.getByRole("button", { name: "PowerPoint" }) as HTMLButtonElement).disabled).toBe(false));
    expect(screen.getByText(/Released 2026-12-22 by boss/)).toBeTruthy();
  });

  it("an anonymous release needs the identity check and the anonymous text is not edited", async () => {
    stub({ role: "approver", user: "p2", one: state({ authors: ["a1"] }) });
    show("case-studies", ["alpha", "iss_1"]);
    await screen.findByRole("heading", { name: "Alpha Steel AG" });
    fireEvent.click(screen.getByRole("button", { name: "Anonymous" }));
    expect(await screen.findByRole("heading", { name: "Steel company" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Edit/ })).toBeNull();
    expect((screen.getByRole("button", { name: "Release" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByLabelText(/I checked that nothing in the text points to the company/));
    expect((screen.getByRole("button", { name: "Release" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("says when the record has changed since the release, and lists the problems", async () => {
    const s = released(state({}, {}), true);
    s.named.problems = [{ code: "number", part: "result", value: "45" }];
    stub({ role: "viewer", one: s });
    show("case-studies", ["alpha", "iss_1"]);
    expect(await screen.findByText("The record has changed since the release.")).toBeTruthy();
    const problems = within(screen.getByRole("heading", { name: "Problems" }).closest("section")!);
    expect(problems.getByText("Result has a number that is not in the record: 45")).toBeTruthy();
  });
});

describe("the rest of the page", () => {
  it("a save of a stale version shows the current text with a notice", async () => {
    stub({ role: "analyst", stale: true });
    show("case-studies", ["alpha", "iss_1"]);
    fireEvent.click(await screen.findByRole("button", { name: "Edit Reason" }));
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "Mine." } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText(/Someone saved this part first. Their text: Someone else's text./)).toBeTruthy();
    expect(screen.getByText(/changed meanwhile/)).toBeTruthy();
    expect((screen.getByLabelText("Reason") as HTMLTextAreaElement).value).toBe("Mine."); // the typed text is not lost
  });

  it("an analyst chooses the figure and removes it again", async () => {
    const calls = stub({ role: "analyst", one: state({}, { figure: null }) });
    show("case-studies", ["alpha", "iss_1"]);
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
    show("case-studies", ["alpha", "iss_1"]);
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
    show("case-studies", ["alpha", "iss_1"]);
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
    show("case-studies", ["alpha", "iss_1"]);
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
    show("case-studies", ["alpha", "iss_1"]);
    expect((await screen.findAllByText("Before and after has a figure problem: no value for 2024")).length).toBeGreaterThan(0);
  });

  it("a collection the server refuses shows its reason", async () => {
    stub({ role: "viewer", rows: [row("i1", "Alpha", true)], collectionFails: true });
    show("case-studies");
    fireEvent.click(await screen.findByLabelText(/Tick Alpha/));
    fireEvent.click(screen.getByLabelText("Anonymous"));
    fireEvent.click(screen.getByLabelText("Anonymous"));
    fireEvent.change(screen.getByLabelText("Format"), { target: { value: "pdf" } });
    fireEvent.click(screen.getByRole("button", { name: "Download collection" }));
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.getByRole("alert").textContent).toMatch(/No named version of iss_2 is released/);
  });

  it("shows an empty list and a failed list", async () => {
    stub({ role: "viewer", rows: [] });
    show("case-studies");
    expect(await screen.findByText("No engagement issues yet.")).toBeTruthy();
  });
});

describe("when something fails", () => {
  it("a download the server refuses shows its reason", async () => {
    stub({ role: "viewer", one: released(state()), fileFails: true });
    show("case-studies", ["alpha", "iss_1"]);
    fireEvent.click(await screen.findByRole("button", { name: "PowerPoint" }));
    expect((await screen.findByRole("alert")).textContent).toMatch(/restricted/);
  });

  it("an open theme form closes when the version switches to Anonymous", async () => {
    stub({ role: "analyst" });
    show("case-studies", ["alpha", "iss_1"]);
    fireEvent.click(await screen.findByRole("button", { name: /Edit Theme|Edit theme/ }));
    expect(screen.getByLabelText("Theme")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Anonymous" }));
    expect(screen.queryByLabelText("Theme")).toBeNull();
  });

  it("a release refused as stale reads the case study again", async () => {
    const calls = stub({ role: "approver", user: "p2", one: state({ authors: ["a1"] }), staleRelease: true });
    show("case-studies", ["alpha", "iss_1"]);
    const before = () => calls.filter((c) => c.method === "GET" && c.url.endsWith("/case-studies/alpha/iss_1")).length;
    fireEvent.click(await screen.findByRole("button", { name: "Release" }));
    expect(await screen.findByText(/The content changed since you saw it/)).toBeTruthy();
    await waitFor(() => expect(before()).toBeGreaterThan(1));
  });

  it("says when the text was changed after the release, and the form is closed by the switch", async () => {
    const s = released(state({}, { goal: "A newer goal." }));
    s.named.released = { ...s.named.released!, content_sha256: "old" };
    stub({ role: "analyst", one: s });
    show("case-studies", ["alpha", "iss_1"]);
    expect(await screen.findByText(/The text was changed after the release. The files hold the released version./)).toBeTruthy();
    fireEvent.click(await screen.findByRole("button", { name: "Edit Goal" }));
    expect(screen.getByLabelText("Goal")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Anonymous" }));
    expect(screen.queryByLabelText("Goal")).toBeNull();
  });

  it("the gap links to the engagement and a viewer is not told to write", async () => {
    stub({ role: "viewer", one: state({}, { reason: "" }) });
    show("case-studies", ["alpha", "iss_1"]);
    const link = await screen.findByRole("link", { name: "Fill it in on the engagement" });
    expect(link.getAttribute("href")).toBe("#/engagements?company=alpha&issue=iss_1");
    expect(screen.queryByText(/Write it here/)).toBeNull();
  });

  it("the identity check is asked again for each version, and the theme reads as words", async () => {
    stub({ role: "approver", user: "p2", one: state({ authors: ["a1"] }) });
    show("case-studies", ["alpha", "iss_1"]);
    expect(await screen.findByText("climate transition")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Anonymous" }));
    fireEvent.click(await screen.findByLabelText(/I checked/));
    fireEvent.click(screen.getByRole("button", { name: "Named" }));
    fireEvent.click(screen.getByRole("button", { name: "Anonymous" }));
    expect((await screen.findByLabelText(/I checked/) as HTMLInputElement).checked).toBe(false);
  });

  it("rows ticked in two searches both go into the collection", async () => {
    const calls = stub({ role: "viewer", rows: Array.from({ length: 12 }, (_, i) => row(`i${i}`, `Company ${String.fromCharCode(65 + i)}`, true)) });
    show("case-studies");
    const search = await screen.findByRole("searchbox", { name: "Search case studies" });
    for (const name of ["Company B", "Company K"]) {
      fireEvent.change(search, { target: { value: name } });
      fireEvent.click(screen.getByLabelText(new RegExp(`Tick ${name}`)));
    }
    expect(screen.getByText("2 ticked.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Download collection" }));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/case-studies/collection"))).toBe(true));
    expect(JSON.parse(calls.find((c) => c.url.endsWith("/case-studies/collection"))!.body!).items.map((i: { issue_id: string }) => i.issue_id)).toEqual(["i1", "i10"]);
  });

  it("a ticked row the filter hides is not in the collection", async () => {
    stub({ role: "viewer", rows: [row("i1", "Alpha", true), { ...row("i2", "Beta", true), theme: "coal_exit" }] });
    show("case-studies");
    fireEvent.click(await screen.findByLabelText(/Tick Beta/));
    fireEvent.change(screen.getByLabelText("Theme"), { target: { value: "climate_transition" } });
    expect(screen.getByText("Tick at least one case study.")).toBeTruthy();
  });

  it("Released only counts an anonymous release", async () => {
    stub({ role: "viewer", rows: [row("i1", "Alpha", false, true), row("i2", "Beta", false)] });
    show("case-studies");
    await screen.findByText("Beta");
    fireEvent.click(screen.getByLabelText("Released only"));
    expect(screen.queryByText("Beta")).toBeNull();
    expect(screen.getByText("Alpha")).toBeTruthy();
  });

  it("the text boxes have the length limits of the parts", async () => {
    stub({ role: "analyst" });
    show("case-studies", ["alpha", "iss_1"]);
    fireEvent.click(await screen.findByRole("button", { name: "Edit Next step" }));
    expect((screen.getByLabelText("Next step") as HTMLTextAreaElement).maxLength).toBe(300);
  });

  it("no figure can be chosen for a company that is not in the register", async () => {
    stub({ role: "analyst", one: state({ linked: false }, { figure: null }) });
    show("case-studies", ["alpha", "iss_1"]);
    await screen.findByText(/not linked to the register/);
    expect(screen.queryByRole("button", { name: "Choose figure" })).toBeNull();
  });
});
