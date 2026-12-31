// RFP answers as a page of Agent ARP: the upload, the decisions about an answer, the file, and the Library tab.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { api } from "../src/api/client";
import * as client from "../src/api/client";
import type { PanelSelection } from "../src/lib/contextPanel";
import * as reviewer from "../src/lib/reviewer";
import { RfpAnswers } from "../src/pages/RfpAnswers";
import { RfpLibrary } from "../src/pages/RfpLibrary";

const signIn = (role: "viewer" | "analyst" | "approver") => vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "ada", name: "Ada", role });
const q = (id: number, extra = {}) => ({
  id, location: `A${id}`, question: `Question ${id}?`, answer: `Answer ${id}`, answer_location: `B${id}`, status: "drafted", flags: [], sources: [], segments: [], unchanged: false,
  assignee: null, last_editor: null, base_entry_id: null, document_priority: 0, kept_share: null, ...extra,
});
const project = (questions: object[], extra = {}) => ({
  id: 7, investor: "Nordic Fund", due_date: "2027-01-31", filename: "rfp.docx", run_status: "done", not_located: 0, question_count: questions.length,
  approved_count: 0, decided_count: 0, answered_count: questions.length, open_count: 0, not_checked: [], questions, ...extra,
});

/** The page with its panel beside it, as Agent ARP shows them. */
function Page({ onOpen = () => undefined, id = 7 }: { onOpen?: (id: number | null) => void; id?: number | null }) {
  return <RfpAnswers projectId={id} onOpen={onOpen} onSelection={(s) => { selection = s; }} />;
}
let selection: PanelSelection | null = null;
const pane = (id: string) => within(render(<>{selection!.panes!.find((p) => p.id === id)!.content}</>).container);
const button = (name: string | RegExp) => screen.getByRole("button", { name }) as HTMLButtonElement;

beforeEach(() => {
  vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  window.HTMLElement.prototype.scrollIntoView = vi.fn();
  vi.spyOn(api, "listRfpLibrary").mockResolvedValue([]);
  vi.spyOn(api, "listRfpDocuments").mockResolvedValue([]);
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  selection = null;
});

it("uploads a questionnaire from the list and opens it; a refused one keeps the form", async () => {
  signIn("analyst");
  vi.spyOn(api, "listRfpProjects").mockResolvedValue([]);
  const create = vi.spyOn(api, "createRfpProject").mockRejectedValueOnce(new Error("No questions in this file")).mockResolvedValue(project([]) as never);
  const onOpen = vi.fn();
  render(<Page id={null} onOpen={onOpen} />);
  await screen.findByText("No RFPs yet.");
  const file = new File(["x"], "nordic.xlsx");
  const pickFile = () => fireEvent.change(screen.getByLabelText("Investor's questionnaire"), { target: { files: [file] } });
  pickFile();
  fireEvent.click(button("Cancel"));
  expect(button("Upload a questionnaire").classList.contains("secondary")).toBe(true); // ten-small-ux-findings AC-32
  expect(button("Upload a questionnaire")).toBeTruthy();
  pickFile();
  expect(screen.getByText("nordic.xlsx")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Investor"), { target: { value: "Nordic Fund" } });
  fireEvent.change(screen.getByLabelText("Due date (optional)"), { target: { value: "2027-01-31" } });
  const form = screen.getByRole("form", { name: "New questionnaire" });
  fireEvent.submit(form);
  expect((await screen.findByRole("alert")).textContent).toBe("No questions in this file");
  expect(onOpen).not.toHaveBeenCalled();
  fireEvent.submit(form);
  await waitFor(() => expect(onOpen).toHaveBeenCalledWith(7));
  expect(create).toHaveBeenLastCalledWith(file, "Nordic Fund", "2027-01-31");
});

it("a viewer cannot upload, and an error of the list shows", async () => {
  signIn("viewer");
  vi.spyOn(api, "listRfpProjects").mockRejectedValue(new Error("The list is not available"));
  render(<Page id={null} />);
  expect((await screen.findByRole("alert")).textContent).toBe("The questionnaires could not be loaded: The list is not available.Try again");
  expect(screen.queryByRole("form", { name: "New questionnaire" })).toBeNull();
});

it("approves an answer with its checked flags, leaves one blank and reopens it", async () => {
  signIn("approver");
  const flagged = q(1, { flags: ["check figure"] });
  vi.spyOn(api, "getRfpProject").mockResolvedValue(project([flagged, q(2)]) as never);
  const approve = vi.spyOn(api, "approveRfp").mockResolvedValue(project([q(1, { status: "approved" }), q(2)]) as never);
  const blank = vi.spyOn(api, "leaveRfpBlank").mockResolvedValue(project([q(1, { status: "approved" }), q(2, { status: "left blank" })]) as never);
  const edit = vi.spyOn(api, "editRfpAnswer").mockResolvedValue(project([q(1, { status: "approved" }), q(2, { status: "edited" })]) as never);
  render(<Page />);
  await screen.findByRole("textbox", { name: "Answer" });
  fireEvent.click(screen.getByLabelText("Figures checked"));
  fireEvent.click(screen.getByLabelText("Figures checked"));
  expect(button("Approve").disabled).toBe(true); // unticked again
  fireEvent.click(screen.getByLabelText("Figures checked"));
  fireEvent.click(button("Approve"));
  expect(approve).toHaveBeenCalledWith(7, 1, ["check figure"]);
  await waitFor(() => expect(within(screen.getByRole("region", { name: "Question A1" })).getByText("Approved")).toBeTruthy());
  expect((screen.getByRole("textbox", { name: "Answer" }) as HTMLTextAreaElement).value).toBe("Answer 2"); // the next open question opened
  fireEvent.click(button("Leave blank"));
  expect(await screen.findByRole("heading", { name: "All 2 questions are done" })).toBeTruthy();
  expect(blank).toHaveBeenCalledWith(7, 2);
  expect(screen.queryByRole("textbox", { name: "Answer" })).toBeNull(); // none is open
  fireEvent.click(button("Question 2?"));
  fireEvent.click(button("Reopen"));
  expect((await screen.findByRole("textbox", { name: "Answer" }) as HTMLTextAreaElement).value).toBe("Answer 2");
  expect(edit).toHaveBeenCalledWith(7, 2, "Answer 2");
});

it("names the reason when an action is refused, and shows only my questions on request", async () => {
  signIn("approver");
  vi.spyOn(api, "getRfpProject").mockResolvedValue(project([q(1), q(2, { assignee: "ada" })]) as never);
  vi.spyOn(api, "approveRfp").mockRejectedValue(new Error("Somebody else approved it"));
  render(<Page />);
  await screen.findByRole("textbox", { name: "Answer" });
  fireEvent.click(button("Approve"));
  expect((await screen.findByRole("alert")).textContent).toBe("Somebody else approved it");
  fireEvent.click(screen.getByLabelText("Assigned to me"));
  expect(screen.queryByRole("button", { name: "Question 1?" })).toBeNull();
  expect(button("Question 2?")).toBeTruthy();
});

it("says that an answer with live figures goes into the file only", async () => {
  signIn("approver");
  const live = { sources: [{ kind: "document", document_id: null, title: "StewardIQ Live External Evidence", quote: "42 ballot items", file: null }] };
  vi.spyOn(api, "getRfpProject").mockResolvedValue(project([q(1, live), q(2, { ...live, status: "approved" })]) as never);
  render(<Page />);
  expect(await screen.findByText(/It then goes into the investor’s file\./)).toBeTruthy();
  fireEvent.click(button("Question 2?"));
  expect(screen.getByText("It is in the investor’s file.")).toBeTruthy();
});

it("compares an answer with the approved one it comes from, and warns of prohibited wording", async () => {
  signIn("analyst");
  const changed = q(1, { base_entry_id: 3, kept_share: 90, segments: [{ text: "We do", change: "kept" }, { text: "not", change: "removed" }, { text: "vote", change: "added" }],
    sources: [{ kind: "entry", entry_id: 3, entry_question: "Do you vote?", quote: "We do not", file: "library.xlsx", location: "A7", source: "x" }] });
  vi.spyOn(api, "getRfpProject").mockResolvedValue(project([changed]) as never);
  render(<Page />);
  expect(await screen.findByText(/90% unchanged from the approved answer/)).toBeTruthy();
  const compare = screen.getByText("Compare with the approved answer").closest("details")!;
  compare.open = true;
  fireEvent(compare, new Event("toggle"));
  await waitFor(() => expect(compare.querySelector("del")?.textContent).toBe("removed: not"));
  expect(compare.querySelector("ins")?.textContent).toBe("added: vote");
  fireEvent.change(screen.getByRole("textbox", { name: "Answer" }), { target: { value: "We guarantee returns." } });
  expect(screen.getByText(/disclosure wording/i)).toBeTruthy();
});

it("drafts open questions again from the Steps pane and downloads the file from the bar", async () => {
  signIn("analyst");
  vi.spyOn(api, "getRfpProject").mockResolvedValue(project([q(1, { status: "no source", answer: "" })]) as never);
  const again = vi.spyOn(api, "autofillRfp").mockResolvedValue(project([q(1)]) as never);
  const download = vi.spyOn(client, "downloadFile").mockRejectedValue(new Error("The file is gone"));
  render(<Page />);
  expect(await screen.findByText(/do not cover the whole question, so ARP left it blank/)).toBeTruthy();
  const steps = pane("steps");
  const fold = steps.getByText("Draft again").closest("details")!;
  fold.open = true;
  fireEvent(fold, new Event("toggle"));
  expect(steps.queryByText("File")).toBeNull(); // the file is downloaded from the bar
  expect(steps.queryByLabelText(/Live StewardIQ evidence/)).toBeNull(); // figures are offered by the words of the question, with no tick
  fireEvent.click(button("Download Word"));
  expect((await screen.findByRole("alert")).textContent).toBe("The file is gone");
  expect(download).toHaveBeenCalledWith(api.rfpExportUrl(7), "rfp.docx");
  fireEvent.click(steps.getByRole("button", { name: "Draft open questions" }));
  expect(await screen.findByRole("textbox", { name: "Answer" })).toBeTruthy();
  expect(again).toHaveBeenCalledWith(7);
});

const entry = { id: 3, question: "Do you vote?", answer: "Yes.", source: "RFP 2025", review_by: "2027-01-01", status: "active" };
const doc = { id: 4, priority: 1, title: "Voting policy", filename: "policy.pdf", document_date: "2026-01-01", review_by: "2027-01-01", status: "active" };

it("the Library tab imports, retires and names a failure", async () => {
  signIn("approver");
  vi.mocked(api.listRfpLibrary).mockResolvedValue([entry] as never);
  const load = vi.spyOn(api, "importRfpLibrary").mockResolvedValueOnce({ imported: 2, dropped: ["row 9: no answer"] } as never).mockRejectedValue(new Error("Not an Excel file"));
  const retire = vi.spyOn(api, "retireRfpEntry").mockResolvedValue(entry as never);
  render(<RfpLibrary />);
  fireEvent.click(within((await screen.findByText("Do you vote?")).closest("tr")!).getByRole("button", { name: "Retire" }));
  await waitFor(() => expect(retire).toHaveBeenCalledWith(3));
  await waitFor(() => expect(button("Import past responses").disabled).toBe(false));
  const form = button("Import past responses").closest("form")!;
  fireEvent.submit(form);
  expect(await screen.findByText("Imported 2 entries, dropped 1: row 9: no answer")).toBeTruthy();
  expect(load).toHaveBeenCalledTimes(1);
  await waitFor(() => expect(button("Import past responses").disabled).toBe(false));
  fireEvent.submit(form);
  expect((await screen.findByRole("alert")).textContent).toBe("Not an Excel file");
});

it("the Library tab uploads a document in place of another and retires one", async () => {
  signIn("approver");
  vi.mocked(api.listRfpDocuments).mockResolvedValue([doc] as never);
  const upload = vi.spyOn(api, "uploadRfpDocument").mockResolvedValue(doc as never);
  const retire = vi.spyOn(api, "retireRfpDocument").mockRejectedValueOnce(new Error("It is in use")).mockResolvedValue(doc as never);
  render(<RfpLibrary />);
  const row = (await screen.findByText("policy.pdf")).closest("tr")!;
  fireEvent.change(screen.getByLabelText("Title"), { target: { value: "Voting policy 2027" } });
  fireEvent.change(screen.getByLabelText("Document date"), { target: { value: "2027-01-01" } });
  fireEvent.change(screen.getByLabelText("Priority (1 = first)"), { target: { value: "2" } });
  fireEvent.change(screen.getByLabelText("Replaces"), { target: { value: "4" } });
  fireEvent.submit(button("Upload document").closest("form")!);
  await waitFor(() => expect(upload).toHaveBeenCalledWith(expect.anything(), "Voting policy 2027", "2027-01-01", 2, 4));
  await waitFor(() => expect((screen.getByLabelText("Title") as HTMLInputElement).value).toBe("")); // ready for the next one
  await waitFor(() => expect(button("Upload document").getAttribute("aria-disabled")).toBe("false"));
  fireEvent.click(within(row).getByRole("button", { name: "Retire" }));
  expect((await screen.findByRole("alert")).textContent).toContain("It is in use");
  await waitFor(() => expect(button("Upload document").getAttribute("aria-disabled")).toBe("false"));
  fireEvent.click(within(row).getByRole("button", { name: "Retire" }));
  await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Reference documents" })));
  expect(retire).toHaveBeenCalledTimes(2);
});
