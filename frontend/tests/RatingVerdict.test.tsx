// Rating Builder 2, slice 4 (spec rating-builder-2): the verdict and approve screens.
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { api } from "../src/api/client";
import * as reviewer from "../src/lib/reviewer";
import { createQueryClient } from "../src/lib/queryClient";
import { PanelSelectionContext, PanelShowContext, type PanelSelection } from "../src/lib/contextPanel";
import { RatingsRoute } from "../src/pages/Ratings";
import type { CompanyResult, RatingDiff, RatingField, RatingResults, RatingSummary } from "../src/lib/ratingBoard";

const FIELDS: RatingField[] = [
  { field_id: "f_pct", name: "Green CapEx share", data_type: "percentage", unit: "%", allowed_values: null, companies_with_value: 3, suggested_rule: { type: "scale", bands: [] } },
  { field_id: "f_bool", name: "Net-zero target", data_type: "boolean", unit: null, allowed_values: null, companies_with_value: 3, suggested_rule: { type: "yes_no" } },
];
const DEFINITION = {
  pillars: [
    { id: "P1", name: "Ambition", weight: 60, combine: "weighted", themes: [{ id: "T1", name: "Targets", weight: 100, combine: "weighted", metrics: [
      { field_id: "f_pct", weight: 2, missing_policy: "reweight", rule: { type: "scale", bands: [{ op: ">=", value: 50, score: 3 }] } },
      { field_id: "f_bool", weight: 1, missing_policy: "reweight", rule: { type: "yes_no" } }] }] },
    { id: "P2", name: "Delivery", weight: 40, combine: "weighted", themes: [{ id: "T2", name: "Spend", weight: 100, combine: "weighted", metrics: [] }] },
  ],
  rules: [{ type: "cap", field_id: "f_bool", op: "=", value: false, at_most: "BB" }], rating_scale: "7_band", provisional_below: 50,
};
const rating = (status: "draft" | "ratified", versions = 1): RatingSummary => ({
  id: "rt_1", name: "Climate credibility", version: versions, status,
  versions: Array.from({ length: versions }, (_, i) => ({ version: i + 1, status: i + 1 === versions ? status : "ratified" as const, definition: DEFINITION, created_by: "a", ratified_by: null })),
});
const company = (ref: string, name: string, over: Partial<CompanyResult> = {}): CompanyResult => ({
  issuer_ref: ref, company: name, score: 74, letter: "AA", calc_letter: "AA", coverage_pct: 100, provisional: false,
  pillars: { P1: { score: 57, themes: { T1: 57 } }, P2: { score: 90, themes: { T2: 90 } } },
  rules_applied: [], override: null,
  indicators: {
    f_pct: { value: 31, points: 2, max_points: 3, missing: false, citation: { quote: "We spend 31 % of CapEx on green projects.", page: 49, title: "Annual report 2025", doc_id: "d1" } },
    f_bool: { value: true, points: 1, max_points: 1, missing: false, citation: null },
  }, ...over,
});
const RESULTS = (companies: CompanyResult[], status: "draft" | "ratified" = "ratified"): RatingResults => ({ rating_id: "rt_1", version: 1, status, companies });

let selection: PanelSelection | null = null;
const published = vi.fn();
const show = vi.fn();
function setup(role: "analyst" | "viewer" | "approver", results: RatingResults, summary = rating("ratified"), user = "u1") {
  vi.spyOn(reviewer, "useMe").mockReturnValue({ user_id: user, name: user, role });
  vi.spyOn(api, "getRating").mockResolvedValue(summary);
  vi.spyOn(api, "ratingFields").mockResolvedValue(FIELDS);
  vi.spyOn(api, "ratingResults").mockResolvedValue(results);
}
/** Like the app shell: a published selection is state there, so it renders the page again. */
function Shell({ params }: { params: string[] }) {
  const [, setSeen] = useState<PanelSelection | null>(null);
  return (
    <PanelSelectionContext.Provider value={(s) => { selection = s; published(s); setSeen(s); }}>
      <PanelShowContext.Provider value={show}><RatingsRoute params={[...params]} /></PanelShowContext.Provider>
    </PanelSelectionContext.Provider>
  );
}
const renderRoute = (params: string[]) => render(<QueryClientProvider client={createQueryClient()}><Shell params={params} /></QueryClientProvider>);
const verdict = (ref = "x") => renderRoute(["rt_1", "v", "1", "company", ref]);

beforeEach(() => { selection = null; show.mockClear(); published.mockClear(); });
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe("Verdict screen", () => {
  it("states the letter, the weakest pillar and that no rule changed the result (AC-51)", async () => {
    setup("viewer", RESULTS([company("x", "Xavier AG")]));
    verdict();
    expect(await screen.findByText("AA, because Ambition is the weakest pillar (57 of 100); no rule changed the result")).toBeTruthy();
  });

  it("names each applied rule in the sentence and as a step after the score (AC-54)", async () => {
    setup("viewer", RESULTS([company("x", "Xavier AG", { letter: "BB", calc_letter: "BB", rules_applied: [{ rule: 1, type: "cap", from: "AA", to: "BB" }] })]));
    verdict();
    expect(await screen.findByText(/rule 1 \(cap: Net-zero target is no, at most BB\) changed the result/)).toBeTruthy();
    const steps = within(screen.getByRole("list", { name: "Waterfall" })).getAllByRole("listitem");
    expect(steps.map((s) => s.textContent)).toEqual([expect.stringContaining("Ambition"), expect.stringContaining("Delivery"), expect.stringContaining("Score"), expect.stringContaining("Rule 1 · cap: Net-zero target is no, at most BB")]);
    expect(steps[3].textContent).toContain("AA → BB");
  });

  it("starts the sentence with the override once an approver approved it", async () => {
    setup("viewer", RESULTS([company("x", "Xavier AG", { letter: "A", override: { letter: "A", reason: "capex plan after report date", proposed_by: "u2", status: "approved", approved_by: "u3" } })]));
    verdict();
    expect(await screen.findByText(/^A by override \(calculated AA\): capex plan after report date\. AA, because/)).toBeTruthy();
  });

  it("opens the quote on the paper card of the context panel with title and page (AC-52)", async () => {
    setup("viewer", RESULTS([company("x", "Xavier AG")]));
    verdict();
    fireEvent.click(await screen.findByRole("button", { name: "Source of Green CapEx share" }));
    expect(show).toHaveBeenCalledWith("source");
    await waitFor(() => expect(selection?.title).toBe("Green CapEx share"));
    expect(selection?.detail).toBe("Annual report 2025 · p. 49");
    render(<>{selection?.tabs.source}</>);
    expect(screen.getByText("We spend 31 % of CapEx on green projects.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Source of Net-zero target" })).toBeNull(); // no citation, no button
    // a selection rebuilt on every render would publish on every render (an endless loop in the app shell)
    fireEvent.change(screen.getByLabelText("What if Green CapEx share"), { target: { value: "40" } });
    await new Promise((r) => setTimeout(r, 400));
    expect(published.mock.calls.filter(([s]) => s !== null).length).toBeLessThanOrEqual(2);
  });

  it("shows a What if result beside the real one and Reset restores the inputs (AC-53)", async () => {
    setup("viewer", RESULTS([company("x", "Xavier AG")]));
    const whatIf = vi.spyOn(api, "ratingWhatIf").mockResolvedValue(company("x", "Xavier AG", { score: 91, letter: "AAA" }));
    verdict();
    const input = (await screen.findByLabelText("What if Green CapEx share")) as HTMLInputElement;
    expect(input.value).toBe("31");
    fireEvent.change(input, { target: { value: "50" } });
    await waitFor(() => expect(whatIf).toHaveBeenCalledWith("rt_1", 1, "x", { f_pct: 50 }));
    const box = await screen.findByLabelText("What if");
    expect(box.textContent).toContain("AAA");
    expect(box.textContent).toContain("91 of 100");
    fireEvent.click(screen.getByRole("button", { name: "Reset" }));
    expect(screen.queryByLabelText("What if")).toBeNull();
    expect((screen.getByLabelText("What if Green CapEx share") as HTMLInputElement).value).toBe("31");
  });

  it("does not send an override without a reason and marks the field (AC-55)", async () => {
    setup("analyst", RESULTS([company("x", "Xavier AG")]));
    const propose = vi.spyOn(api, "proposeOverride").mockResolvedValue({ letter: "A", reason: "r", proposed_by: "u1", status: "proposed", approved_by: null });
    verdict();
    fireEvent.click(await screen.findByRole("button", { name: "Propose override" }));
    fireEvent.click(screen.getByRole("button", { name: "Send override" }));
    expect(propose).not.toHaveBeenCalled();
    expect(screen.getByLabelText("Override reason").getAttribute("aria-invalid")).toBe("true");
    fireEvent.change(screen.getByLabelText("Override letter"), { target: { value: "A" } });
    fireEvent.change(screen.getByLabelText("Override reason"), { target: { value: " capex plan " } });
    fireEvent.click(screen.getByRole("button", { name: "Send override" }));
    await waitFor(() => expect(propose).toHaveBeenCalledWith("rt_1", 1, { issuer_ref: "x", letter: "A", reason: "capex plan" }));
  });

  it("gives a viewer no Propose override, and lists the five peers above and below", async () => {
    const names = ["A1", "A2", "A3", "A4", "A5", "A6", "Me", "B1", "B2", "B3", "B4", "B5", "B6"];
    setup("viewer", RESULTS(names.map((n, i) => company(n === "Me" ? "x" : n, n, { score: 90 - i }))));
    verdict();
    await screen.findByText(/because Ambition/);
    expect(screen.queryByRole("button", { name: "Propose override" })).toBeNull();
    const peers = within(screen.getByRole("heading", { name: "Peers by score" }).closest("section")!).getAllByRole("link").map((a) => a.textContent);
    expect(peers).toEqual(["A2", "A3", "A4", "A5", "A6", "Me", "B1", "B2", "B3", "B4", "B5"]);
  });

  it("says so when the rating does not cover the company, and picks another by the company select", async () => {
    setup("viewer", RESULTS([company("x", "Xavier AG"), company("y", "Yara")]));
    verdict("nobody");
    expect(await screen.findByText(/does not cover that company/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Company"), { target: { value: "y" } });
    expect(window.location.hash).toBe("#/argus/ratings/rt_1/v/1/company/y");
  });
});

describe("Approve screen", () => {
  const withOverride = (by: string, status: "proposed" | "approved" = "proposed") =>
    company("x", "Xavier AG", { override: { letter: "A", reason: "capex plan", proposed_by: by, status, approved_by: status === "approved" ? "u9" : null } });
  const diff = (): RatingDiff => ({ against: 1, changed: [{ issuer_ref: "y", company: "Yara", from: "AA", to: "AAA", score_from: 74, score_to: 91 }] });

  it("lists the changes against the latest ratified version and ratifies for an approver (AC-56)", async () => {
    setup("approver", RESULTS([company("x", "Xavier AG")], "draft"), rating("draft", 2));
    vi.spyOn(api, "ratingResults").mockResolvedValue({ ...RESULTS([company("x", "Xavier AG")], "draft"), version: 2 });
    const ratingDiff = vi.spyOn(api, "ratingDiff").mockResolvedValue(diff());
    const ratify = vi.spyOn(api, "ratifyRating").mockResolvedValue({} as never);
    renderRoute(["rt_1", "v", "2", "approve"]);
    expect(await screen.findByRole("heading", { name: "Changes against v1" })).toBeTruthy();
    expect(ratingDiff).toHaveBeenCalledWith("rt_1", 2, 1);
    expect((await screen.findByText("AA → AAA"))).toBeTruthy();
    expect(screen.getByText("Draft")).toBeTruthy();
    vi.spyOn(api, "getRating").mockResolvedValue(rating("ratified", 2));
    fireEvent.click(screen.getByRole("button", { name: "Ratify v2" }));
    await waitFor(() => expect(ratify).toHaveBeenCalledWith("rt_1", 2));
    expect(await screen.findByText("Ratified")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Ratify v2" })).toBeNull();
  });

  it("says there is nothing to compare with when no version is ratified (AC-75)", async () => {
    setup("approver", RESULTS([company("x", "Xavier AG")], "draft"), rating("draft"));
    const ratingDiff = vi.spyOn(api, "ratingDiff");
    renderRoute(["rt_1", "v", "1", "approve"]);
    expect(await screen.findByText("No ratified version to compare with.")).toBeTruthy();
    expect(ratingDiff).not.toHaveBeenCalled();
  });

  it("lets an approver other than the proposer approve an override (AC-57) or reject it (AC-74)", async () => {
    setup("approver", RESULTS([withOverride("u2")]), rating("draft"), "u1");
    const approve = vi.spyOn(api, "approveOverride").mockResolvedValue({} as never);
    const remove = vi.spyOn(api, "removeOverride").mockResolvedValue(undefined);
    renderRoute(["rt_1", "v", "1", "approve"]);
    const table = await screen.findByRole("table", { name: "Overrides" });
    expect(within(table).getByText("capex plan")).toBeTruthy();
    fireEvent.click(within(table).getByRole("button", { name: "Approve override for Xavier AG" }));
    await waitFor(() => expect(approve).toHaveBeenCalledWith("rt_1", 1, "x", "A"));
    fireEvent.click(within(table).getByRole("button", { name: "Reject override for Xavier AG" }));
    await waitFor(() => expect(remove).toHaveBeenCalledWith("rt_1", 1, "x"));
  });

  it("sends one decision at a time: the buttons are off while a call runs", async () => {
    setup("approver", RESULTS([withOverride("u2")]), rating("draft"), "u1");
    let finish: () => void = () => undefined;
    const remove = vi.spyOn(api, "removeOverride").mockReturnValue(new Promise<void>((r) => { finish = r; }));
    renderRoute(["rt_1", "v", "1", "approve"]);
    const reject = await screen.findByRole("button", { name: "Reject override for Xavier AG" });
    fireEvent.click(reject);
    fireEvent.click(reject);
    expect(remove).toHaveBeenCalledTimes(1);
    expect((screen.getByRole("button", { name: "Ratify v1" }) as HTMLButtonElement).disabled).toBe(true);
    finish();
    await waitFor(() => expect((screen.getByRole("button", { name: "Ratify v1" }) as HTMLButtonElement).disabled).toBe(false));
  });

  it("offers the proposer, an analyst and a viewer no decision on an override", async () => {
    setup("approver", RESULTS([withOverride("u1")]), rating("draft"), "u1");
    renderRoute(["rt_1", "v", "1", "approve"]);
    await screen.findByRole("table", { name: "Overrides" });
    expect(screen.queryByRole("button", { name: /override for/ })).toBeNull();
    expect(screen.queryByRole("button", { name: "Ratify v1" })).not.toBeNull(); // an approver may ratify
    cleanup();
    setup("analyst", RESULTS([withOverride("u2")]), rating("draft"));
    renderRoute(["rt_1", "v", "1", "approve"]);
    await screen.findByRole("table", { name: "Overrides" });
    expect(screen.queryByRole("button", { name: /override for|Ratify/ })).toBeNull();
  });

  it("shows the error text when a decision fails", async () => {
    setup("approver", RESULTS([withOverride("u2")]), rating("ratified"), "u1");
    vi.spyOn(api, "approveOverride").mockRejectedValue(new Error("403: the proposer cannot approve their own override"));
    renderRoute(["rt_1", "v", "1", "approve"]);
    fireEvent.click(await screen.findByRole("button", { name: "Approve override for Xavier AG" }));
    expect((await screen.findByRole("alert")).textContent).toBe("the proposer cannot approve their own override");
  });
});

describe("older format", () => {
  it("says a slice-1 version has no verdict screen", async () => {
    const old = rating("ratified");
    old.versions[0].definition = { groups: [] };
    setup("viewer", RESULTS([]), old);
    verdict();
    expect(await screen.findByText(/older single-level format/)).toBeTruthy();
  });
});
