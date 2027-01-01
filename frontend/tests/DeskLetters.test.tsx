// Spec engagement-desk, slice 6: one letter on an engagement and the letters to many companies, against a stubbed API.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes, useLocation, useParams } from "react-router-dom";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { Engagements } from "../src/features/stewardiq/engagements/Engagements";
import { firstWords } from "../src/features/stewardiq/desk/letters";
import type { OnePage } from "../src/features/stewardiq/desk/engagements";
import { PanelHost } from "./PanelHost";
import { answerWrites, never, pressUnanswered } from "./noAnswer";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const PAGE = {
  engagement_id: "e1", company_id: "isin_A", company_uuid: "c-a", company: "Alpha Steel", goal: "Publish a target", purpose: "change", theme: "Transition", theme_id: "transition", step: "Contacted", steps: [],
  next_step: { text: "Call in March", due: null }, lead: "Ana", result: null, our_part: null, closed_on: null, escalation: [], no_reply_days: null, simulated: false, question: null,
  objective: { objective_id: "o1", description: "Publish a target", target_date: "2027-06-30", measured_by: null }, promises: [],
  events: [{ at: "2026-10-28", kind: "letter", title: "Letter", text: "", by: "Ana", contact_id: "k1" }],
  not_met: [{ text: "Suppliers are audited", value: 40, unit: "%", source: "Annual report, page 12" }], open_questions: [], joint: null, investment_view: null, held_eur: null, portfolios: null,
};
const THREAT = "We will vote against the board.";
const DRAFT = {
  draft_id: "drf_1", company_id: "isin_A", company: "Alpha Steel", issue_id: "e1", theme: "Transition", type: "letter", text: `Suppliers are audited. ${THREAT}`, style_flags: [], status: "draft",
  recipient: "Chair", subject: "Our question", version: 3, kept: {}, legal_check: null, legal: "needed", pressure: [{ sentence: THREAT, start: 24, end: 54 }], sent_back: null,
  history: [{ at: "2026-12-01", by: "ana", action: "created" }],
};
const letter = (company_uuid: string, company: string, more = {}) => ({
  company_uuid, company, ticked: true, left_out: false, keys: ["transition"], reasons: ["Transition"], recipient: "Chair", own_text: null, state: "ready", needs_legal: false, legal_check: null,
  findings: [{ key: "f1", passage: "transition", expectation: "Suppliers are audited.", found: "40 %", source: "Annual report, page 12", request: "Audit them.", left_out: false, changed: false }],
  to_read: false, read_by: null, reply: null, replied_on: null, ...more,
});
const CAMPAIGN = {
  id: "g1", version: 7, name: "Themes 2026", kind: "themes", year: 2026, state: "draft", subject: "Topics", common_text: "Dear {company}", common_read_by: null, may_approve: false, send_back_reason: null, sent_on: null,
  passages: [{ key: "transition", label: "Transition", text: "We expect more.", read_by: null }], letters: [letter("c-a", "Alpha Steel"), letter("c-b", "Beta Power")],
};

let page: Record<string, unknown>;
let drafts: Record<string, unknown>[];
let campaign: Record<string, unknown>;
let changedOnly: () => unknown = () => null; // the answer to a change, when it is not the whole campaign
let sent: [method: string, path: string, body: unknown][];
const signIn = (user_id: string, role: string) => setMe({ user_id, name: user_id, role, roles: [], entitled_sources: null, wall_id: null, approves_own: false } as Parameters<typeof setMe>[0]);

beforeEach(() => {
  [page, drafts, campaign, sent, changedOnly] = [PAGE, [DRAFT], CAMPAIGN, [], () => null];
  signIn("ana", "analyst");
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(input, init);
    const { pathname } = new URL(request.url);
    if (request.method !== "GET") {
      sent.push([request.method, pathname.replace(/.*\/(campaigns|drafts)/, ""), await request.json().catch(() => null)]);
      if (pathname.endsWith("/campaigns") || pathname.endsWith("/remind")) return json({ id: "g1" }, 201);
      const some = request.url.includes("changed_only=true") && changedOnly();
      if (some) return json(some);
      return json(pathname.includes("/campaigns") ? (campaign = { ...campaign, version: (campaign.version as number) + 1 }) : {});
    }
    if (pathname.endsWith("/desk/engagements/e1")) return json(page);
    if (pathname.endsWith("/stewardship/drafts")) return json({ drafts });
    if (pathname.endsWith("/desk/campaigns")) return json({ campaigns: [{ id: "g1", name: "Themes 2026", kind: "themes", year: 2026, state: "sent", letters: 2, answered: 0, sent_on: "2026-12-01" }] });
    if (pathname.endsWith("/desk/campaigns/g1")) return json(campaign);
    if (pathname.includes("/desk/campaigns/g1/letters/")) return json({ text: `Dear ${pathname.endsWith("c-a") ? "Alpha Steel" : "Beta Power"}` });
    if (pathname.endsWith("/desk/engagements")) return json({ engagements: [] });
    return json({}, 404);
  });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); setMe(null); });

function Page() {
  const rest = (useParams()["*"] ?? "").split("/").filter(Boolean);
  const { pathname, search } = useLocation();
  return <><output>{pathname}</output><Engagements sub={rest[0]} rest={rest.slice(1)} search={search} /></>;
}
const open = (path: string) => render(
  <QueryClientProvider client={createQueryClient()}>
    <MemoryRouter initialEntries={[`/engagements${path}`]}><PanelHost><Routes><Route path="/engagements/*" element={<Page />} /></Routes></PanelHost></MemoryRouter>
  </QueryClientProvider>,
);
const find = (name: string | RegExp) => screen.findByRole("button", { name }) as Promise<HTMLButtonElement>;
const press = async (name: string | RegExp) => fireEvent.click(await find(name));
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const leave = (label: string, value: string) => { type(label, value); fireEvent.blur(screen.getByLabelText(label)); };

describe("the first words of a letter", () => {
  it("come from the goal, what falls short with its source, and the next step", () => {
    const { subject, text } = firstWords(PAGE as unknown as OnePage);
    expect(subject).toBe("Publish a target");
    for (const words of ["by 30 Jun 2027: Publish a target.", "We expect: Suppliers are audited.\nWe found: 40 % (source: Annual report, page 12).", "Call in March.", "Kind regards\nAna"]) expect(text).toContain(words);
  });

  it("remind when nobody answered, and leave our own reminder out", () => {
    const { subject, text } = firstWords({ ...PAGE, no_reply_days: 61, next_step: { text: "Check for a reply", due: null } } as unknown as OnePage);
    expect(subject).toBe("Reminder: Publish a target");
    expect(text).toContain("We wrote to you on 28 Oct 2026");
    expect(text).not.toContain("Check for a reply");
  });

  // Spec nine-medium-ux-findings, slice 1 (AC-3, AC-81): the goal is the subject, never the theme
  it("have an empty subject without a goal, also after an earlier letter", () => {
    expect(firstWords({ ...PAGE, goal: null, no_reply_days: 61 } as unknown as OnePage).subject).toBe("");
  });

  it("make one line of the goal and drop one full stop at its end", () => {
    expect(firstWords({ ...PAGE, goal: "Exit coal\nby 2030!" } as unknown as OnePage).subject).toBe("Exit coal by 2030!");
    expect(firstWords({ ...PAGE, goal: "2030 coal exit in Germany." } as unknown as OnePage).subject).toBe("2030 coal exit in Germany");
  });
});

describe("one letter", () => {
  it("is written on the engagement", async () => {
    drafts = [];
    open("/e1/letter");
    expect(((await screen.findByLabelText("Text")) as HTMLTextAreaElement).value).toContain("Suppliers are audited");
    type("Kind", "email"); type("Recipient", "Chair"); type("Text", "Hello");
    await press("Save");
    await waitFor(() => expect(sent).toEqual([["POST", "", { type: "email", recipient: "Chair", subject: "Publish a target", text: "Hello", company_id: "isin_A", issue_id: "e1" }]]));
  });

  it("shows what to look at before it goes out: pressure, facts and the legal check (AC-87, 136)", async () => {
    open("/e1/letter");
    expect(await screen.findByText("Legal has to read this letter first.")).toBeTruthy();
    expect(screen.getByText("Found: 40 %, Annual report, page 12")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull(); // its author
    await press("Keep"); type("Why it stays", "Agreed"); await press("Keep");
    type("Checked by", "L. Counsel"); type("Checked on", "2026-12-02"); type("Note", "Fine");
    await press("Record check");
    await waitFor(() => expect(sent).toEqual([
      ["PUT", "/drf_1", { version: 3, kept: { [THREAT]: "Agreed" } }],
      ["POST", "/drf_1/legal-check", { checked_by: "L. Counsel", checked_on: "2026-12-02", note: "Fine", version: 3 }],
    ]));
  });

  it("marks the sentence to rewrite", async () => {
    open("/e1/letter");
    await press("Rewrite");
    const text = screen.getByLabelText("Text") as HTMLTextAreaElement;
    expect([text.selectionStart, text.selectionEnd]).toEqual([24, 54]);
  });

  it("is approved by a second person only after the legal check, or sent back with a reason", async () => {
    signIn("ben", "approver");
    open("/e1/letter");
    expect((await find("Approve")).disabled).toBe(true);
    await press("Send back"); type("What should change", "Shorter"); await press("Send back");
    await waitFor(() => expect(sent).toEqual([["POST", "/drf_1/send-back", { reason: "Shorter" }]]));
  });

  it("is approved as the version that was read, and a sentence with pressure needs a reason", async () => {
    signIn("ben", "approver");
    drafts = [{ ...DRAFT, legal: "not_needed" }];
    open("/e1/letter");
    expect((await find("Approve")).disabled).toBe(true);
    type("Why the marked phrases stay", "Agreed");
    await press("Approve");
    await waitFor(() => expect(sent).toEqual([["POST", "/drf_1/approve", { version: 3, note: "Agreed" }]]));
  });

  it("asks about a company that is not linked", async () => {
    drafts = [{ ...DRAFT, legal: "not_linked" }];
    open("/e1/letter");
    expect(await screen.findByText(/This company is not linked. Is it a US company\?/)).toBeTruthy();
  });

  it("is marked as sent on a day, and the page goes back to the engagement", async () => {
    drafts = [{ ...DRAFT, status: "approved", approved_by: "ben", legal: "not_needed" }];
    open("/e1/letter");
    fireEvent.change(await screen.findByLabelText("Sent on"), { target: { value: "2026-12-03" } });
    await press("Mark as sent");
    await waitFor(() => expect(sent).toEqual([["POST", "/drf_1/sent", { sent_on: "2026-12-03" }]]));
    expect(await screen.findByText("What happened")).toBeTruthy();
  });
});

describe("letters to many companies", () => {
  it("lists them with the replies (AC-101)", async () => {
    open("/letters");
    const row = (await screen.findByRole("link", { name: "Themes 2026" })).closest("tr")!;
    for (const text of ["Sent", "0 of 2"]) expect(within(row).getByText(text)).toBeTruthy();
  });

  it("starts with a reason for writing", async () => {
    open("/letters/new");
    fireEvent.click(await screen.findByLabelText("After votes against management"));
    type("Shareholder meetings in", "2025");
    await press("Start");
    await waitFor(() => expect(sent).toEqual([["POST", "", { name: "Votes against management 2025", kind: "votes", year: 2025 }]]));
    expect(await find("1 Companies")).toBeTruthy();
  });

  it("sends each change with the version the one before it left", async () => {
    open("/letters/g1");
    fireEvent.click(await screen.findByLabelText("Alpha Steel"));
    fireEvent.click(screen.getByLabelText("Beta Power"));
    await waitFor(() => expect(sent.map(([, , body]) => body)).toEqual([{ version: 7, letters: [{ company_uuid: "c-a", ticked: false }] }, { version: 8, letters: [{ company_uuid: "c-b", ticked: false }] }]));
  });

  it("saves a text when the person leaves it, and only a changed one", async () => {
    open("/letters/g1");
    await press("2 Text");
    fireEvent.blur(screen.getByLabelText("Same in every letter"));
    leave("Transition", "We ask you.");
    await waitFor(() => expect(sent).toEqual([["PUT", "/g1", { version: 7, passages: [{ key: "transition", text: "We ask you." }] }]]));
  });

  it("goes to the reader only when every letter is ready", async () => {
    campaign = { ...CAMPAIGN, letters: [letter("c-a", "Alpha Steel"), letter("c-b", "Beta Power", { recipient: null, state: "recipient_missing" })] };
    open("/letters/g1");
    await press("3 Check");
    expect(screen.getByText("2 letters, 1 ready")).toBeTruthy();
    expect((await find("Send for reading")).disabled).toBe(true);
    await press("Same recipient for the rest"); type("Recipient where none is set", "Chair of the board"); await press("Same recipient for the rest");
    await waitFor(() => expect(sent).toEqual([["PUT", "/g1", { version: 7, letters: [{ company_uuid: "c-b", recipient: "Chair of the board" }] }]]));
  });

  it("takes in the changed letters and keeps the others", async () => {
    campaign = { ...CAMPAIGN, letters: [letter("c-a", "Alpha Steel"), letter("c-b", "Beta Power", { recipient: null, state: "recipient_missing" })] };
    const beta = (recipient: string) => letter("c-b", "Beta Power", { recipient });
    open("/letters/g1");
    await press("3 Check");
    changedOnly = () => ({ ...campaign, version: 8, letters: [beta("Chair")] });
    leave("Recipient at Beta Power", "Chair");
    expect(await screen.findByText("2 letters, 2 ready")).toBeTruthy();
    // a later version than the next one: somebody else changed letters too, so the page asks for all of them
    changedOnly = () => ({ ...campaign, version: 10, letters: [beta("Board")] });
    campaign = { ...campaign, version: 10, letters: [letter("c-a", "Alpha Steel", { left_out: true }), beta("Board")] };
    leave("Recipient at Beta Power", "Board");
    expect(await screen.findByText("1 letters, 1 ready")).toBeTruthy();
    expect((screen.getByLabelText("Recipient at Beta Power") as HTMLInputElement).value).toBe("Board");
  });

  it("changes a finding in one letter alone", async () => {
    open("/letters/g1");
    await press("3 Check"); await press("Alpha Steel");
    await waitFor(() => expect(screen.getByRole("article", { name: "Letter to Alpha Steel" }).textContent).toContain("Dear Alpha Steel"));
    leave("What we found", "42 %");
    await waitFor(() => expect(sent).toEqual([["PUT", "/g1", { version: 7, letters: [{ company_uuid: "c-a", findings: [{ key: "f1", found: "42 %" }] }] }]]));
    await press("Next");
    expect(screen.getByRole("article", { name: "Letter to Beta Power" })).toBeTruthy();
  });

  it("shows the record again after a change is taken back", async () => {
    open("/letters/g1");
    await press("3 Check"); await press("Alpha Steel");
    leave("What we ask for", "My own request");
    await waitFor(() => expect(sent).toHaveLength(1));
    const changed = (request: string, by_hand: boolean) => ({ ...campaign, letters: [letter("c-a", "Alpha Steel", { findings: [{ ...letter("c-a", "").findings[0], request, changed: by_hand }] })] });
    campaign = changed("My own request", true);
    fireEvent.click(screen.getByRole("button", { name: "Leave out of this letter" })); // any change brings the stored one
    const back = await find("Back to the record");
    campaign = changed("Audit them.", false);
    fireEvent.click(back);
    await waitFor(() => expect((screen.getByLabelText("What we ask for") as HTMLTextAreaElement).value).toBe("Audit them."));
    const before = sent.length;
    fireEvent.blur(screen.getByLabelText("What we ask for"));
    expect(sent).toHaveLength(before);
  });

  it("is approved once every text is read (AC-96)", async () => {
    campaign = { ...CAMPAIGN, state: "in_review", may_approve: true, common_read_by: "ben", letters: [letter("c-a", "Alpha Steel", { to_read: true, own_text: "PS" })] };
    open("/letters/g1");
    expect(await screen.findByText("2 of 3 texts to read")).toBeTruthy();
    expect((await find("Approve all")).disabled).toBe(true);
    await press("Mark as read: Changed by hand: Alpha Steel");
    await waitFor(() => expect(sent).toEqual([["POST", "/g1/read", { version: 7, parts: ["c-a"] }]]));
  });

  it("goes the whole way: legal check, reading, back or approved, and sent", async () => {
    campaign = { ...CAMPAIGN, letters: [letter("c-a", "Alpha Steel", { needs_legal: true, state: "legal_check" })] };
    const next = (more: object) => { const answer = { ...campaign, version: (campaign.version as number) + 1, ...more }; changedOnly = () => (campaign = answer); };
    open("/letters/g1");
    await press("3 Check"); await press("Alpha Steel"); await find("Record check");
    type("Checked by", "L. Counsel"); type("Note", "Fine");
    next({ letters: [letter("c-a", "Alpha Steel", { needs_legal: true, legal_check: { checked_by: "L. Counsel", checked_on: "2026-12-01", note: "Fine" } })] });
    await press("Record check");
    expect(await screen.findByText(/Checked by L. Counsel/)).toBeTruthy();
    await press("All letters");
    next({ state: "in_review", may_approve: true, common_read_by: "ben", passages: [{ ...CAMPAIGN.passages[0], read_by: "ben" }] });
    await press("Send for reading");
    await press("Send back"); type("What should change", "Shorter");
    next({});
    await press("Send back");
    await waitFor(() => expect(sent.at(-1)).toEqual(["POST", "/g1/send-back", { reason: "Shorter" }]));
    next({ state: "approved" });
    await press("Approve all");
    await press("Mark as sent");
    await waitFor(() => expect(sent.map(([, path]) => path)).toEqual(["/g1/legal-check", "/g1/review", "/g1/send-back", "/g1/approve", "/g1/sent"]));
  });

  it("collects the replies and reminds who is still waiting (AC-99, 146)", async () => {
    campaign = { ...CAMPAIGN, state: "sent", sent_on: "2026-12-01", letters: [letter("c-a", "Alpha Steel", { reply: "answered", replied_on: "2026-12-05" }), letter("c-b", "Beta Power", { reply: "waiting" })] };
    open("/letters/g1");
    expect(await screen.findByText("1 of 2 answered")).toBeTruthy();
    expect(within(screen.getByRole("link", { name: "Alpha Steel" }).closest("tr")!).getByText("5 Dec 2026")).toBeTruthy();
    await press("Address not valid: Beta Power");
    await waitFor(() => expect(sent).toHaveLength(1));
    await press("Remind 1 still waiting");
    await waitFor(() => expect(sent.map(([, path]) => path)).toEqual(["/g1/reply", "/g1/remind"]));
  });
});

it("says after 30 s that sending a letter back got no answer, and keeps the reason (spec recheck-findings, AC-13)", async () => {
  signIn("ben", "approver");
  open("/e1/letter");
  await press("Send back"); type("What should change", "Shorter");
  answerWrites(/send-back$/, never);
  await pressUnanswered(() => screen.getByRole("button", { name: "Send back" }));
  expect((screen.getByLabelText("What should change") as HTMLInputElement).value).toBe("Shorter");
});
