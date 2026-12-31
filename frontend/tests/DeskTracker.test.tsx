// Spec outlook-tracker-control: the page Outlook & Tracker and its settings against a stubbed API.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { RemindersTab } from "../src/features/stewardiq/desk/RemindersTab";
import { actPath, daysText } from "../src/features/stewardiq/desk/today";
import { mailText, whenText, type Meeting } from "../src/features/stewardiq/desk/tracker";
import { TrackerPage } from "../src/features/stewardiq/desk/TrackerPage";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const MEETING: Meeting = {
  id: "m1", state: "missing", day: "2026-12-01", start: "2026-12-01T13:00:00Z", end: "2026-12-01T14:00:00Z", title: "Alpha call", people: ["R. Lind"], web_link: null,
  company_uuid: "c-a", company: "Alpha Steel", engagement_id: "e1", topics: ["Publish a plan"], lead: "Ana", problem: null, entry: null, free_entries: [], dismissed: null,
  reminders: [{ step: 1, at: "2026-12-08T09:00:00Z", to: "a@x.example", state: "sent" }], next_mail: { step: 2, on: "2026-12-15", to: "a@x.example" }, create_unsure: false,
};
const of = (id: string, state: Meeting["state"], more: Partial<Meeting> = {}): Meeting => ({ ...MEETING, id, state, reminders: [], next_mail: null, ...more });
const ALL = [
  MEETING, of("m2", "to_check", { title: "Board call", company: null, company_uuid: null, engagement_id: null, lead: null, problem: "No company recognised" }),
  of("m3", "upcoming", { title: "Beta talk", company: "Beta" }), of("m4", "upcoming", { title: "Gamma talk", company: "Gamma", engagement_id: null }),
  of("m5", "in_tracker", { title: "Delta talk", entry: { id: "RN-1", subject: "Delta note", day: "2026-12-02", linked_by: "Ana" } as Meeting["entry"] }),
  of("m6", "dismissed", { title: "Lunch", dismissed: { by: "Ben", at: "2026-12-02T10:00:00Z", reason: "Private" } }),
  of("m7", "missing", { title: "Epsilon call", company: "Epsilon", lead: null, problem: "No engagement lead known", free_entries: [{ id: "RN-7", subject: "Epsilon note", day: "2026-12-03" }] as Meeting["free_entries"] }),
];
const READ = { at: "2026-12-23T10:00:00Z", error: null };
const page = (more = {}) => ({ connections: [{ name: "Outlook", needs: [], reading: READ }, { name: "Aladdin", needs: [], reading: READ }], checking: false, reminders_on: true, team: ["Ana", "Ben"], meetings: ALL, ...more });

let shown: ReturnType<typeof page>;
let sent: { method: string; path: string; body: unknown }[];
let refuse: boolean;

const as = (role: string) => setMe({ user_id: "u", name: "Ana", role, roles: [], entitled_sources: null, wall_id: null, approves_own: false } as unknown as Parameters<typeof setMe>[0]);

beforeEach(() => {
  [shown, sent, refuse] = [page(), [], false];
  as("approver");
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(input, init);
    const { pathname } = new URL(request.url);
    if (request.method !== "GET") {
      const body = await request.json().catch(() => null);
      sent.push({ method: request.method, path: pathname.replace("/api/engagement/tracker", ""), body });
      if (refuse) return json({ detail: "Aladdin has no entry with this id." }, 404);
      return json(pathname.endsWith("/settings") ? { ...(body as object), version: 2 } : { ...shown, checking: pathname.endsWith("/check") });
    }
    if (pathname.endsWith("/draft")) return json({ subject: "Alpha call", text: "We asked for a plan.", company_code: "DE000A1" });
    if (pathname.endsWith("/tracker/settings")) return json({ version: 1, reminders_on: false, escalate_after: 28, team: [{ name: "Ana", email: "a@x.example", manager_name: "", manager_email: "" }] });
    if (pathname.endsWith("/tracker")) return json(shown);
    if (pathname.endsWith("/desk/engagements")) return json({ engagements: [{ lead: "Ben", company_uuid: "c-a" }] });
    if (pathname.includes("/desk/lists/")) return json({ year: 2026, version: 1, companies: [], history: [], holdings_as_of: null, held_companies: null });
    if (pathname === "/api/companies") return json([{ id: "c-z", name: "Zeta", country: "DE", identifiers: [] }]);
    return json({}, 404);
  });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); setMe(null); });

const open = (what = <TrackerPage />) => render(<QueryClientProvider client={createQueryClient()}><MemoryRouter>{what}</MemoryRouter></QueryClientProvider>);
const click = (name: string | RegExp, inside: HTMLElement = document.body) => fireEvent.click(within(inside).getByRole("button", { name }));
const row = async (title: string) => (await screen.findByText(title)).closest("tr") as HTMLElement;
const pick = async (name: RegExp) => click(name, await screen.findByRole("group", { name: "State" }));

describe("Outlook & Tracker", () => {
  it("shows what is open and only counts what is settled", async () => { // TC-25
    open();
    await row("Alpha call");
    expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual(["Matched meetings"]);
    expect(screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent)).toEqual(["Missing in tracker", "To check", "Upcoming"]);
    expect(within(screen.getByRole("group", { name: "State" })).getAllByRole("button").map((b) => b.textContent)).toEqual(["2Missing in tracker", "1To check", "2Upcoming", "1In tracker", "1Not an engagement"]);
    expect(screen.getByText("Reminder 1 on 8 Dec 2026, then reminder 2 from 15 Dec 2026")).toBeTruthy();
    await pick(/In tracker/);
    expect(screen.getByText("Delta note · RN-1 · linked by Ana")).toBeTruthy();
    expect(screen.queryByText("Alpha call")).toBeNull();
    await pick(/Not an engagement/);
    click("Take back");
    await waitFor(() => expect(sent[0]).toMatchObject({ path: "/meetings/m6/reopen" }));
  });

  it("shows Outlook, Aladdin and the reminders as cards, and keeps the server settings in a closed fold (AC-27)", async () => {
    shown = page({ meetings: [], connections: [{ name: "Outlook", needs: ["ARP_OUTLOOK_TENANT"], reading: { at: null, error: null } }, { name: "Aladdin", needs: ["ARP_ALADDIN_URL"], reading: { at: null, error: null } }], reminders_on: false });
    open();
    expect(await screen.findByText("No meetings yet")).toBeTruthy();
    expect(screen.getAllByText("Not connected").length).toBe(2);
    expect(within(screen.getByRole("region", { name: "Reminders" })).getByText("Off")).toBeTruthy();
    // ten-small-ux-findings AC-32: Log a contact is the blue one
    expect(screen.getByRole("link", { name: "Turn on in Settings" }).classList.contains("secondary")).toBe(true);
    expect(screen.getByRole("link", { name: "Log a contact" }).classList.contains("secondary")).toBe(false);
    const fold = screen.getByText("For the administrator").closest("details")!;
    expect(fold.open).toBe(false);
    fireEvent.click(fold.querySelector("summary")!);
    expect(fold.open).toBe(true);
  });

  it("leads an upcoming meeting to its preparation", async () => { // TC-25
    open();
    expect(within(await row("Beta talk")).getByRole("link", { name: "Prepare" }).getAttribute("href")).toBe("#/engagements/e1/prepare");
    expect(within(await row("Gamma talk")).getByRole("link", { name: "New engagement" }).getAttribute("href")).toBe("#/engagements/new?company=c-a");
  });

  it("creates an entry from the logged contact", async () => { // TC-26
    open();
    click("Create entry", await row("Alpha call"));
    const note = await screen.findByLabelText(/Note/) as HTMLTextAreaElement;
    expect(note.value).toBe("We asked for a plan.");
    fireEvent.change(note, { target: { value: "They will publish a plan." } });
    fireEvent.change(screen.getByLabelText("Title"), { target: { value: "Alpha: plan" } });
    click("Create entry");
    await row("Alpha call");
    expect(sent).toEqual([{ method: "POST", path: "/meetings/m1/entry", body: { subject: "Alpha: plan", text: "They will publish a plan.", looked: false } }]);
  });

  it("creates it again after a lost answer only once somebody looked in Aladdin", async () => { // TC-30
    shown = page({ meetings: [{ ...MEETING, create_unsure: true }] });
    open();
    expect(await screen.findByText("Not known if the entry was created. Look in Aladdin.")).toBeTruthy();
    click("Create entry", await row("Alpha call"));
    expect(await screen.findByText("DE000A1")).toBeTruthy(); // TC-34
    const looked = screen.getByLabelText(/I looked in Aladdin/) as HTMLInputElement;
    expect(looked.required).toBe(true);
    fireEvent.click(looked);
    click("Create entry");
    await waitFor(() => expect(sent[0]).toMatchObject({ path: "/meetings/m1/entry", body: { looked: true } }));
  });

  it("links an entry and says when Aladdin does not have it", async () => { // TC-26
    open();
    click("Link entry", await row("Epsilon call"));
    fireEvent.click(screen.getByLabelText(/Epsilon note/));
    refuse = true;
    click("Link entry");
    expect((await screen.findByRole("alert")).textContent).toBe("Aladdin has no entry with this id.");
    refuse = false;
    click("Link entry");
    await row("Alpha call");
    expect(sent.at(-1)).toMatchObject({ path: "/meetings/m7/link", body: { entry_id: "RN-7" } });
  });

  it("takes a reason, a company and a lead", async () => { // TC-27
    open();
    click("Not an engagement", await row("Alpha call"));
    fireEvent.change(screen.getByLabelText(/Why/), { target: { value: "Lunch" } });
    click("Leave out");
    click("Is an engagement", await row("Board call"));
    fireEvent.change(screen.getByLabelText("Company"), { target: { value: "Zeta" } });
    fireEvent.click(await screen.findByRole("button", { name: /Zeta/ }));
    click("Save");
    click("Choose lead", await row("Epsilon call"));
    fireEvent.change(screen.getByLabelText(/Who led it/), { target: { value: "Ben" } });
    click("Save");
    await row("Alpha call");
    expect(sent.map((s) => [s.path, s.body])).toEqual([["/meetings/m1/dismiss", { reason: "Lunch" }], ["/meetings/m2/assign", { company_uuid: "c-z" }], ["/meetings/m7/assign", { lead: "Ben" }]]);
  });

  it("checks now and shows that it runs", async () => { // TC-25
    open();
    await row("Alpha call");
    click("Check now");
    expect((await screen.findByRole("button", { name: "Checking…" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("names what is missing before both are connected", async () => { // TC-28
    shown = page({ meetings: [], connections: [{ name: "Outlook", needs: ["ARP_OUTLOOK_MAILBOX"], reading: { at: null, error: null } }, { name: "Aladdin", needs: [], reading: { at: null, error: "Aladdin did not answer." } }] });
    open();
    expect(await screen.findByText("ARP_OUTLOOK_MAILBOX")).toBeTruthy();
    expect(screen.getByText("Aladdin did not answer.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Check now" })).toBeNull();
  });

  it("shows a viewer no buttons", async () => { // TC-28
    as("viewer");
    open();
    expect(within(await row("Alpha call")).queryByRole("button")).toBeNull();
    expect(screen.queryByRole("button", { name: "Check now" })).toBeNull();
  });
});

describe("Reminders", () => {
  it("stores who gets them; who leads and is not set up yet is offered", async () => { // TC-29
    open(<RemindersTab />);
    expect((await screen.findByLabelText("Name, row 2") as HTMLInputElement).value).toBe("Ben");
    click("Add person");
    click("Remove row 3");
    fireEvent.change(screen.getByLabelText("E-mail, row 1"), { target: { value: "ana@x.example" } });
    fireEvent.change(screen.getByLabelText(/Days until/), { target: { value: "30" } });
    fireEvent.click(screen.getByLabelText("Send e-mails"));
    click("Save");
    await waitFor(() => expect(sent).toEqual([{ method: "PUT", path: "/settings", body: { version: 1, reminders_on: true, escalate_after: 30, team: [{ name: "Ana", email: "ana@x.example", manager_name: "", manager_email: "" }] } }]));
  });

  it("is read only for who is not an approver", async () => { // TC-29
    as("analyst");
    open(<RemindersTab />);
    expect((await screen.findByLabelText("Send e-mails") as HTMLInputElement).disabled).toBe(true);
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
  });
});

describe("the words", () => {
  const date = (d: string) => d.slice(0, 10);
  it("says how far a day is", () => {
    const today = new Date("2026-12-23T12:00:00Z");
    expect(["2026-12-23", "2026-12-22", "2026-12-30"].map((d) => whenText(d, today))).toEqual(["today", "1 day ago", "in 7 days"]);
  });
  it("says which mail went out and which comes", () => { // TC-25
    const mail = (step: number, state: "sent" | "failed" | "sending") => ({ step, state, at: "2026-12-08T09:00:00Z", to: "a" });
    expect(mailText({ ...MEETING, reminders: [mail(4, "sent")], next_mail: null }, true, date)).toBe("Line manager told on 2026-12-08");
    expect(mailText({ ...MEETING, reminders: [mail(1, "failed")], next_mail: null }, true, date)).toBe("Reminder 1 could not be sent");
    expect(mailText({ ...MEETING, reminders: [mail(1, "sending")], next_mail: null }, true, date)).toBe("Reminder 1: not known if it was sent");
    expect(mailText({ ...MEETING, reminders: [], next_mail: { step: 4, on: "2026-12-29", to: null } }, true, date)).toBe("No address of the line manager");
    expect(mailText({ ...MEETING, reminders: [] }, false, date)).toBe("");
  });
  it("leads from Today to the page", () => { // TC-20
    const line = { kind: "not_in_tracker", action: "Open", days: 9, due: "2026-12-14", company_uuid: "c-a", engagement_id: "e1" } as unknown as Parameters<typeof actPath>[0];
    expect(actPath(line)).toBe("#/stewardiq/tracker");
    expect(daysText(line)).toContain("9 days ago");
  });
});
