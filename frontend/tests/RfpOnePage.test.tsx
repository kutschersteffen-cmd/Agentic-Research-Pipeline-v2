// The RFP page of Agent ARP as one list (spec rfp-live-figures, slice 1): all questions below each other, one open, sources as chips, a dropped file.
import { readFileSync } from "node:fs";
import { useState } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { api } from "../src/api/client";
import { rfpPlaceholder } from "../src/lib/agent";
import type { PanelSelection } from "../src/lib/contextPanel";
import * as reviewer from "../src/lib/reviewer";
import { RfpAnswers } from "../src/pages/RfpAnswers";
import { answerWrites, never, pressUnanswered } from "./noAnswer";

const agentCss = readFileSync("src/features/agent/agentPage.css", "utf8") // vitest runs in frontend/;
const signIn = (role: "viewer" | "analyst" | "approver") => vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "ada", name: "Ada", role });
const q = (id: number, extra = {}) => ({
  id, location: `A${id}`, question: `Question ${id}?`, answer: `Answer ${id}`, answer_location: `B${id}`, status: "drafted", flags: [], sources: [], segments: [], unchanged: false,
  assignee: null, last_editor: null, base_entry_id: null, document_priority: 0, kept_share: null, ...extra,
});
const project = (questions: object[], extra = {}) => ({
  id: 7, investor: "Nordic Fund", due_date: "2027-01-31", filename: "rfp.xlsx", run_status: "done", not_located: 0, question_count: questions.length,
  approved_count: 0, decided_count: 0, answered_count: questions.length, open_count: 0, not_checked: [], questions, ...extra,
});
let selection: PanelSelection | null = null;
/** The page as Agent ARP holds it: the address decides which RFP is open. */
function Page({ start = 7, focusQuestion = null }: { start?: number | null; focusQuestion?: number | null }) {
  const [id, setId] = useState<number | null>(start);
  return <RfpAnswers projectId={id} onOpen={setId} onSelection={(s) => { selection = s; }} focusQuestion={focusQuestion} />;
}
const answer = () => screen.queryByRole("textbox", { name: "Answer" }) as HTMLTextAreaElement | null;
const button = (name: string | RegExp) => screen.getByRole("button", { name }) as HTMLButtonElement;
const drop = (file: File) => fireEvent.drop(document.body, { dataTransfer: { files: [file], types: ["Files"] } });
const three = () => project([q(1), q(2), q(3)]);

beforeEach(() => {
  vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  vi.spyOn(api, "listRfpLibrary").mockResolvedValue([]);
  vi.spyOn(api, "listRfpDocuments").mockResolvedValue([]);
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  selection = null;
});

it("shows every question with its answer below the others, one of them in a field (AC-1, AC-2)", async () => {
  signIn("approver");
  vi.spyOn(api, "getRfpProject").mockResolvedValue(three() as never);
  render(<Page />);
  await screen.findByText("0 of 3 approved");
  expect(screen.getByText("rfp.xlsx")).toBeTruthy();
  expect(screen.getByText("Due 31 January 2027")).toBeTruthy();
  expect(screen.queryByRole("table", { name: "Questions" })).toBeNull();
  expect(screen.getAllByRole("textbox", { name: "Answer" })).toHaveLength(1);
  expect(answer()!.value).toBe("Answer 1");
  expect(screen.getByText("Answer 2")).toBeTruthy(); // as text
  expect(screen.getByText("Answer 3")).toBeTruthy();
});

it("opens the next open question after a decision, and the first after the last (AC-5)", async () => {
  signIn("approver");
  const done = project([q(1), q(2), q(3, { status: "approved" })]);
  vi.spyOn(api, "getRfpProject").mockResolvedValue(project([q(1), q(2), q(3, { status: "approved" })]) as never);
  vi.spyOn(api, "approveRfp").mockResolvedValue({ ...done, questions: [q(1), q(2, { status: "approved" }), q(3, { status: "approved" })] } as never);
  render(<Page />);
  await screen.findByRole("textbox", { name: "Answer" });
  fireEvent.click(button("Question 2?"));
  expect(answer()!.value).toBe("Answer 2");
  fireEvent.click(button("Approve"));
  await waitFor(() => expect(answer()!.value).toBe("Answer 1"));
});

it("opens only a question the list shows: none after the last of mine, none when the open one leaves the selection", async () => {
  signIn("approver");
  const mine = (id: number, extra = {}) => q(id, { assignee: "ada", ...extra });
  vi.spyOn(api, "getRfpProject").mockResolvedValue(project([mine(1), q(2), q(3)]) as never);
  vi.spyOn(api, "approveRfp").mockResolvedValue(project([mine(1, { status: "approved" }), q(2), q(3)]) as never);
  render(<Page />);
  await screen.findByRole("textbox", { name: "Answer" });
  fireEvent.click(screen.getByLabelText("Assigned to me"));
  expect(answer()!.value).toBe("Answer 1");
  fireEvent.click(button("Approve"));
  await waitFor(() => expect(answer()).toBeNull()); // Q2 is not in the list, so it is not opened
  fireEvent.click(screen.getByLabelText("Assigned to me")); // everything again; Q1 is settled, Q2 is not opened by itself
  expect(answer()).toBeNull();
  fireEvent.click(button("Question 3?"));
  expect(answer()!.value).toBe("Answer 3");
  fireEvent.click(screen.getByLabelText("Assigned to me")); // Q3 is not mine: it leaves the list and with it the field
  expect(answer()).toBeNull();
});

it("keeps typed text when another question is opened, with Discard and Save answer (AC-9)", async () => {
  signIn("analyst");
  vi.spyOn(api, "getRfpProject").mockResolvedValue(three() as never);
  render(<Page />);
  await screen.findByRole("textbox", { name: "Answer" });
  fireEvent.change(answer()!, { target: { value: "My own words" } });
  fireEvent.click(button("Question 2?"));
  expect(answer()!.value).toBe("Answer 2");
  fireEvent.click(button("Question 1?"));
  expect(answer()!.value).toBe("My own words");
  expect(button("Discard")).toBeTruthy();
  expect(button("Save answer")).toBeTruthy();
});

it("hides the settled questions on Open and opens the one named in the address (AC-6, AC-15)", async () => {
  signIn("approver");
  vi.spyOn(api, "getRfpProject").mockResolvedValue(project([q(1, { status: "approved" }), q(2), q(3)]) as never);
  render(<Page focusQuestion={3} />);
  await waitFor(() => expect(answer()?.value).toBe("Answer 3"));
  fireEvent.click(button("Open"));
  expect(screen.queryByRole("button", { name: "Question 1?" })).toBeNull();
  expect(button("Question 2?")).toBeTruthy();
});

it("ignores a question in the address that the RFP does not have", async () => {
  signIn("approver");
  vi.spyOn(api, "getRfpProject").mockResolvedValue(three() as never);
  render(<Page focusQuestion={99} />);
  await waitFor(() => expect(answer()?.value).toBe("Answer 1"));
});

it("shows a source as a chip that opens it in the panel (AC-10)", async () => {
  signIn("analyst");
  const entry = { kind: "entry", entry_id: 3, entry_question: "Do you vote?", quote: "We vote.", file: null, location: null, source: "library" };
  const doc = { kind: "document", document_id: 4, title: "Voting policy", file: "p.pdf", page: 2, quote: "All votes" };
  vi.spyOn(api, "getRfpProject").mockResolvedValue(project([q(1, { base_entry_id: 3, kept_share: 100, segments: [{ text: "Answer 1", change: "kept" }], sources: [entry, doc] })]) as never);
  render(<Page />);
  const unchanged = await screen.findByRole("button", { name: "Approved answer Unchanged" });
  expect(unchanged.getAttribute("aria-pressed")).toBe("true");
  const policy = button("Document Voting policy");
  expect(policy.getAttribute("aria-pressed")).toBe("false");
  fireEvent.click(policy);
  expect(policy.getAttribute("aria-pressed")).toBe("true");
  expect(unchanged.getAttribute("aria-pressed")).toBe("false");
  const panel = within(render(<>{selection!.panes!.find((p) => p.id === "sources")!.content}</>).container);
  expect(panel.getByText("All votes")).toBeTruthy();
});

it("a dropped questionnaire opens the list with the file chosen, whichever RFP is open (AC-12)", async () => {
  signIn("analyst");
  vi.spyOn(api, "getRfpProject").mockResolvedValue(three() as never);
  vi.spyOn(api, "listRfpProjects").mockResolvedValue([]);
  const create = vi.spyOn(api, "createRfpProject");
  render(<Page />);
  await screen.findByRole("textbox", { name: "Answer" });
  drop(new File(["x"], "new.xlsx"));
  expect(await screen.findByText("new.xlsx")).toBeTruthy();
  await waitFor(() => expect(document.activeElement).toBe(screen.getByLabelText("Investor")));
  expect(create).not.toHaveBeenCalled();
});

it("leaves a file dropped on the side panel to the panel, as the Library tab has its own place for it", async () => {
  signIn("analyst");
  vi.spyOn(api, "getRfpProject").mockResolvedValue(three() as never);
  render(<Page />);
  await screen.findByRole("textbox", { name: "Answer" });
  const panel = document.createElement("div");
  panel.className = "ctx-panel";
  document.body.append(panel);
  fireEvent.drop(panel, { dataTransfer: { files: [new File(["x"], "new.xlsx")], types: ["Files"] } });
  expect(screen.queryByLabelText("Investor")).toBeNull();
  expect(answer()).toBeTruthy();
  panel.remove();
});

it("refuses other file types and a drop while text is unsaved, and a viewer cannot drop (AC-13, AC-77)", async () => {
  signIn("analyst");
  vi.spyOn(api, "getRfpProject").mockResolvedValue(three() as never);
  render(<Page />);
  await screen.findByRole("textbox", { name: "Answer" });
  drop(new File(["x"], "new.pdf"));
  expect((await screen.findByRole("alert")).textContent).toBe("Only Excel (.xlsx) and Word (.docx) files can be read.");
  fireEvent.change(answer()!, { target: { value: "Typed" } });
  drop(new File(["x"], "new.xlsx"));
  expect((await screen.findByRole("alert")).textContent).toBe("Save or discard your text first.");
  expect(answer()!.value).toBe("Typed");
  cleanup();
  signIn("viewer");
  render(<Page />);
  await screen.findByText("0 of 3 approved");
  drop(new File(["x"], "new.xlsx"));
  expect(screen.getByText("0 of 3 approved")).toBeTruthy();
});

it("shows the drop text while a file is dragged over the page, and no border on more than one side (AC-76)", async () => {
  signIn("approver");
  vi.spyOn(api, "getRfpProject").mockResolvedValue(three() as never);
  vi.spyOn(api, "listRfpProjects").mockResolvedValue([{ id: 7, investor: "Nordic Fund", due_date: null, run_status: "done", question_count: 3, approved_count: 0, decided_count: 0 }] as never);
  const style = document.createElement("style");
  style.textContent = agentCss.replace(/var\(--[\w-]+\)/g, "#888"); // jsdom drops a border that holds a variable
  document.head.append(style);
  try {
    for (const start of [7, null]) {
      const { container } = render(<Page start={start} />);
      await screen.findByText(start === null ? "Nordic Fund" : "0 of 3 approved");
      fireEvent.dragOver(document.body, { dataTransfer: { types: ["Files"] } });
      expect(await screen.findByText("Drop the questionnaire to start an RFP")).toBeTruthy();
      const framed = [...container.querySelectorAll("*")].filter((el) => {
        if (el.matches("input, textarea, button, select")) return false;
        const css = getComputedStyle(el);
        return ["Top", "Right", "Bottom", "Left"].filter((side) => parseFloat(css.getPropertyValue(`border-${side.toLowerCase()}-width`)) > 0 && css.getPropertyValue(`border-${side.toLowerCase()}-style`) !== "none").length > 1;
      });
      expect(framed.map((el) => el.className)).toEqual([]);
      cleanup();
    }
  } finally {
    style.remove();
  }
});

it("names the open question in the chat box (AC-14)", () => {
  expect(rfpPlaceholder(2)).toBe("Change Q2, for example: make it shorter");
  expect(rfpPlaceholder(null)).toBe("Change the answers, for example: make Q2 shorter");
});

// ---- Figures as a source (spec rfp-live-figures, slice 2)

const year = new Date().getFullYear();
const figure = (extra = {}) => ({
  kind: "figure", figure: "engagements", year, label: "Engagements", value: "286", of: "400", as_of: "2026-12-23", simulated: false, quote: "", file: null,
  rows: [{ label: "Companies", value: "120" }, { label: "Net zero", value: "90" }], ...extra,
});

it("shows a figure as a chip with its value and target, and its rows and link in the panel (AC-40)", async () => {
  signIn("analyst");
  const votes = figure({ figure: "votes", label: "Votes", value: "1,204", of: null, year: year - 1, rows: [{ label: "Meetings", value: "88" }] });
  vi.spyOn(api, "getRfpProject").mockResolvedValue(project([q(1, { sources: [figure(), votes] })]) as never);
  render(<Page />);
  const chip = await screen.findByRole("button", { name: "Engagements 286 of 400" });
  const earlier = button(`Votes ${year - 1} 1,204`);
  fireEvent.click(chip);
  let panel = within(render(<>{selection!.panes!.find((p) => p.id === "sources")!.content}</>).container);
  expect(panel.getByText("StewardIQ, as of 23 December 2026", { selector: "p" })).toBeTruthy();
  expect(panel.getByRole("cell", { name: "120" })).toBeTruthy();
  expect(panel.getByRole("link", { name: "Open the figures" }).getAttribute("href")).toBe("#/stewardiq/reports");
  fireEvent.click(earlier);
  panel = within(render(<>{selection!.panes!.find((p) => p.id === "sources")!.content}</>).container);
  expect(panel.getByRole("link", { name: "Open the votes" }).getAttribute("href")).toBe("#/proxybeacon/analytics");
});

it("says nothing of the library for an answer with a figure, and asks for the simulated flag (AC-35, AC-73)", async () => {
  signIn("approver");
  vi.spyOn(api, "getRfpProject").mockResolvedValue(project([q(1, { flags: ["check figure", "simulated figures"], sources: [figure({ simulated: true })] })]) as never);
  render(<Page />);
  await screen.findByRole("textbox", { name: "Answer" });
  expect(document.body.textContent).not.toMatch(/library/i);
  expect(button("Approve").disabled).toBe(true);
  fireEvent.click(screen.getByLabelText("Figures checked"));
  expect(button("Approve").disabled).toBe(true);
  fireEvent.click(screen.getByLabelText("Simulated figures seen"));
  expect(button("Approve").disabled).toBe(false);
  const steps = within(render(<>{selection!.panes!.find((p) => p.id === "steps")!.content}</>).container);
  expect(steps.queryByText("From approved answers only")).toBeNull();
});

// ---- Case studies as a source (spec rfp-live-figures, slice 3)

const caseStudy = (extra = {}) => ({
  kind: "case_study", title: "Alpha Steel AG, Climate target", issue_id: "iss 1", company_id: "isin_X", slot: "named", released_at: "2026-10-01",
  quote: "Alpha Steel AG set a target of 30 % by 2030", file: null, withdrawn: false, ...extra,
});

it("shows a case study as a chip with its title, and its release day, quote and link in the panel (slice 3)", async () => {
  signIn("analyst");
  vi.spyOn(api, "getRfpProject").mockResolvedValue(project([q(1, { sources: [caseStudy()] })]) as never);
  render(<Page />);
  fireEvent.click(await screen.findByRole("button", { name: "Case study Alpha Steel AG, Climate target" }));
  const panel = within(render(<>{selection!.panes!.find((p) => p.id === "sources")!.content}</>).container);
  expect(panel.getByText("Released on 1 October 2026")).toBeTruthy();
  expect(panel.getByText("Alpha Steel AG set a target of 30 % by 2030")).toBeTruthy();
  expect(panel.getByRole("link", { name: "Open the case study" }).getAttribute("href")).toBe("#/stewardiq/reports/case-studies/isin_X/iss%201");
});

it("calls a withdrawn case study withdrawn and asks for its tick (slice 3)", async () => {
  signIn("approver");
  vi.spyOn(api, "getRfpProject").mockResolvedValue(
    project([q(1, { flags: ["check figure", "withdrawn case study"], sources: [caseStudy({ withdrawn: true })] })]) as never);
  render(<Page />);
  await screen.findByRole("button", { name: "Case study withdrawn" });
  fireEvent.click(screen.getByLabelText("Figures checked"));
  expect(button("Approve").disabled).toBe(true);
  fireEvent.click(screen.getByLabelText("Withdrawn case study: text checked"));
  expect(button("Approve").disabled).toBe(false);
});

it("says after 30 s that the approval of an answer got no answer (spec recheck-findings, AC-13)", async () => {
  signIn("approver");
  vi.spyOn(api, "getRfpProject").mockResolvedValue(three() as never);
  render(<Page />);
  await screen.findByRole("textbox", { name: "Answer" });
  answerWrites(/approve$/, never);
  await pressUnanswered(() => button("Approve"));
  expect(answer()!.value).toBe("Answer 1");
});
