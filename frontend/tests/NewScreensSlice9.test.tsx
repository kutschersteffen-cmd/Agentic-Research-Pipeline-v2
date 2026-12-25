// new-screens slice 9 (AC-47, AC-46, AC-65): the wording list in Settings, the two tabs of Reports and the letters that wait to be sent.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { renderWithQuery as render } from "./withQuery";
import { api } from "../src/api/client";
import * as reviewer from "../src/lib/reviewer";
import { Wording } from "../src/features/stewardiq/desk/Wording";
import { ReportTabs } from "../src/features/stewardiq/desk/ReportTabs";
import { ApprovedLetters } from "../src/features/stewardiq/review/ApprovedLetters";
import { drafts } from "../src/features/stewardiq/desk/lettersApi";

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("Settings, tab Wording (AC-47)", () => {
  it("adds a phrase, saves it as a version and activates it", async () => {
    vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "a", name: "Ada", role: "approver" });
    const info = { active_version: 1, active: { phrases: [{ phrase: "we secured", category: "overclaiming", suggestion: "" }] }, versions: [{ version: 1, note: "", created_by: "Bo", created_at: null }, { version: 2, note: "", created_by: "Bo", created_at: null }], activations: [] };
    vi.spyOn(api, "getStewardPolicy").mockResolvedValue(info as never);
    const save = vi.spyOn(api, "saveStewardPolicyVersion").mockResolvedValue({ version: 3 } as never);
    const activate = vi.spyOn(api, "activateStewardPolicy").mockResolvedValue({} as never);
    render(<Wording />);
    fireEvent.change(await screen.findByLabelText("New phrase"), { target: { value: "test phrase" } });
    fireEvent.click(screen.getByRole("button", { name: "Add phrase" }));
    expect(document.activeElement).toBe(screen.getAllByLabelText("Phrase")[1]); // the new row is in sight and has the cursor
    fireEvent.click(screen.getByRole("button", { name: "Save as new version" }));
    await waitFor(() => expect(save).toHaveBeenCalled());
    expect(save.mock.calls[0][1].content).toEqual({ phrases: [{ phrase: "we secured", category: "overclaiming", suggestion: "" }, { phrase: "test phrase", category: "other", suggestion: "" }] });
    fireEvent.click(screen.getByRole("button", { name: /Activate/ }));
    await waitFor(() => expect(activate).toHaveBeenCalledWith("phrase_blocklist", { version: 2 }));
  });
});

describe("Wording, a row stays while it is edited", () => {
  it("keeps the row in the list when the corrected phrase no longer matches the search, and the chip", async () => {
    vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: "a", name: "Ada", role: "approver" });
    const phrases = [{ phrase: "risk-free", category: "unsupported_claim", suggestion: "" }, { phrase: "guarantee", category: "unsupported_claim", suggestion: "" }];
    vi.spyOn(api, "getStewardPolicy").mockResolvedValue({ active_version: 1, active: { phrases }, versions: [{ version: 1, note: "", created_by: "Bo", created_at: null }], activations: [] } as never);
    vi.spyOn(api, "getStewardPolicyVersion").mockResolvedValue({ phrases } as never);
    render(<Wording />);
    fireEvent.change(await screen.findByLabelText("Search phrase"), { target: { value: "risk-free" } });
    expect(screen.getAllByLabelText("Phrase")).toHaveLength(1);
    fireEvent.change(screen.getByLabelText("Phrase"), { target: { value: "risk-fre" } });
    expect((screen.getByLabelText("Phrase") as HTMLInputElement).value).toBe("risk-fre"); // still there, not matching the search any more
    fireEvent.change(screen.getByRole("combobox", { name: "Category" }), { target: { value: "legal_risk" } });
    expect(screen.getAllByLabelText("Phrase")).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Remove" }));
    expect(screen.getByText("No phrase matches.")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Search phrase"), { target: { value: "" } }); // a new search starts from the list as it is
    fireEvent.click(within(screen.getByRole("group", { name: "Category" })).getByRole("button", { name: "All" }));
    expect(screen.getAllByLabelText("Phrase")).toHaveLength(1);
    fireEvent.click(within(screen.getByRole("group", { name: "Category" })).getByRole("button", { name: "No evidence" }));
    expect(screen.getAllByLabelText("Phrase")).toHaveLength(1);
  });
});

describe("Reports, the two tabs of the FIR VOICE reporting (AC-45, AC-46)", () => {
  it("names the ledger and the outcome texts and marks the open one", () => {
    render(<ReportTabs current="outcomes" />);
    const tabs = screen.getAllByRole("link");
    expect(tabs.map((a) => [a.textContent, a.getAttribute("href"), a.getAttribute("aria-current")])).toEqual(expect.arrayContaining([
      ["Engagement ledger", "#/stewardiq/reports/ledger", null], ["Outcome texts", "#/stewardiq/reports/outcomes", "page"],
    ]));
  });
});

describe("Review Queue, approved letters (AC-65)", () => {
  it("lists an approved letter that belongs to no engagement and marks it as sent on the day", async () => {
    const draft = { draft_id: "d1", issue_id: "x", company: "Oxy", theme: "climate", type: "letter", interaction_type: "advocacy_pressure", style_flags: [], status: "approved", approved_by: "Bo", history: [] };
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input instanceof Request ? input.url : input);
      if (url.includes("/api/engagement/desk/engagements")) return json({ engagements: [{ engagement_id: "e9" }] });
      return json({ drafts: [draft] });
    }));
    const sent = vi.spyOn(drafts, "sent").mockResolvedValue({} as never);
    render(<ApprovedLetters />);
    expect(await screen.findByText("Approved, to be sent")).toBeTruthy();
    expect(screen.getByText(/Oxy/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Mark as sent" }));
    await waitFor(() => expect(sent).toHaveBeenCalledWith("d1", expect.stringMatching(/^\d{4}-\d{2}-\d{2}$/)));
  });
});
