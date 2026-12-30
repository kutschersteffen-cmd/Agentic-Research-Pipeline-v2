// The block "Controversial activities" of the ledger (spec non-involvement-verdict, slice 3): what the API says is visible, and each change is sent; stubbed API.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { setMe } from "../src/lib/auth";
import { createQueryClient } from "../src/lib/queryClient";
import { ControversialActivities } from "../src/features/data_hub/companies/ControversialActivities";
import { ConfirmVerdict, InvolvementTrail } from "../src/features/data_hub/companies/InvolvementTrail";
import { useInvolvement } from "../src/features/data_hub/companies/involvement";

const json = (body: unknown, status = 200) => new Response(status === 204 ? null : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const ITEM = { id: "i1", activity: "coal", effect: "for", kind: "published", block: null, quote: "The sale of coal brought EUR 7 million.", doc_id: "ar", doc_year: 2025, page: 4, url: null, note: null, share_low_pct: 0.7, share_high_pct: 0.7, rejected_by: null, added_by: null };
const FIT = { block: "segment-1", answer: "unlikely", level: "high", quote: null, note: null, corrected_by: null, entailment: null };
const activity = (id: string, name: string, over = {}) => ({
  activity: id, name, verdict: "not_involved_derived", confidence: "high", reasons: [], evidence_outdated: false, fits: [{ ...FIT, activity: id }], items: [], denial_counts: false, denial_reasons: [],
  search: { words: ["coal", "lignite"], documents: 3, passages: 0, search_complete: true }, confirmed: null, changed_since_confirmed: false, ...over,
});
const OVERVIEW = {
  year: 2025, newer_year_available: false, collection: "done", collection_error: null, collected_at: "2026-12-29T10:00:00Z", evidence_version: 4, rules_version: 1, unexplained_pct: 0.4,
  blocks: [{ id: "segment-1", kind: "segment", segment: "Cars", text: "Cars develops and sells cars.", source: { doc_id: "ar", doc_year: 2025, page: 7 }, nace: [], amount: null }],
  dropped_corrections: [] as unknown[], activities: [activity("coal", "Thermal coal", { verdict: "involved", confidence: null, items: [ITEM] }), activity("gas", "Gas production")],
};
const RULES = {
  version: 1, saved_by: null, saved_at: null, involved_above_pct: 0, accept_denial: true, denial_max_age_years: 0, max_unexplained_pct: 1, min_confidence: "medium", use_profile: true, require_search: true, nli_threshold: 0.8,
  open_wording: ["among other things"], activities: [{ id: "coal", name: "Thermal coal", definition: "Mining coal.", search_words: ["coal"], related_nace: ["05"], published_ids: { coal: "proves" } }],
};

let overview: Record<string, unknown>;
let sent: [string, string, unknown][];
let refuse: string | null;
let rules: Omit<typeof RULES, "nli_threshold"> & { nli_threshold: number | null };
beforeEach(() => {
  setMe({ user_id: "u1", name: "Ana", role: "analyst" } as unknown as Parameters<typeof setMe>[0]);
  overview = OVERVIEW;
  sent = [];
  refuse = null;
  rules = RULES;
  Element.prototype.scrollIntoView = vi.fn();
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (input: Request | string, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(new URL(String(input), "http://localhost"), init);
    const url = new URL(request.url);
    if (request.method !== "GET") {
      const text = await request.text();
      sent.push([request.method, url.pathname + url.search, text ? JSON.parse(text) : null]);
      if (refuse) return json({ detail: refuse }, 409);
      if (url.pathname.endsWith("/preview")) return json({ before: { involved: 1, limited: 0 }, after: { involved: 0, limited: 1 } });
      if (url.pathname.endsWith("/collect")) overview = { ...overview, collection: "running" };
      if (request.method === "PUT" && url.pathname.endsWith("/rules")) rules = { ...rules, ...JSON.parse(text), version: 2 };
      return request.method === "PUT" && !url.pathname.endsWith("/rules") ? json(null, 204) : json({ ...rules, version: 2 });
    }
    if (url.pathname.endsWith("/involvement")) return json(overview);
    if (url.pathname.endsWith("/involvement/rules")) return json(rules);
    if (url.pathname.endsWith("/ledger")) return json({ head: {}, tab: "sources", content: { documents: [{ doc_id: "ar", title: "Annual report 2025", doc_type: "report", published_at: null }] } });
    return json({ detail: "unexpected " + url.pathname }, 500);
  }));
});
afterEach(() => { cleanup(); setMe(null); vi.unstubAllGlobals(); });

function Block() {
  const o = useInvolvement("c1").data;
  return o ? <ControversialActivities companyId="c1" overview={o} open={null} onOpen={() => undefined} /> : null;
}
const show = (node: React.ReactNode) => render(<QueryClientProvider client={createQueryClient()}>{node}</QueryClientProvider>);
const button = (name: string) => screen.findByRole("button", { name });
const trail = (id: string) => show(<><InvolvementTrail companyId="c1" activity={id} /><ConfirmVerdict companyId="c1" activity={id} /></>);

describe("the block", () => {
  it("without segment revenue nothing can be collected, and says why", async () => {
    overview = { ...OVERVIEW, year: null, evidence_version: null, collection: "none" };
    show(<Block />);
    expect((await button("Collect evidence") as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText("No evidence collected yet.")).toBeTruthy();
    expect(screen.getByText("Extract revenue by segment first.")).toBeTruthy();
  });

  it("collects the evidence and says that it runs", async () => {
    overview = { ...OVERVIEW, year: null, evidence_version: null, collection: "none", newer_year_available: true };
    show(<Block />);
    fireEvent.click(await button("Collect evidence"));
    expect(await screen.findByText("Collecting evidence for 2 activities…")).toBeTruthy();
    expect(sent).toEqual([["POST", "/api/companies/c1/involvement/collect", null]]);
  });

  it("a failed collection, dropped answers, outdated evidence and an unknown share are said above the table", async () => {
    overview = {
      ...OVERVIEW, collection: "failed", collection_error: "The model did not answer", unexplained_pct: null, newer_year_available: true,
      dropped_corrections: [{ kind: "segment", segment: "Cars", activity: "gas", answer: "possible", note: "Sells gas", corrected_by: "Ben" }],
      activities: [activity("coal", "Thermal coal", { evidence_outdated: true }), activity("gas", "Gas production")],
    };
    show(<Block />);
    expect((await screen.findByRole("alert")).textContent).toBe("The evidence could not be collected: The model did not answer");
    expect(screen.getByText(/A corrected fit was dropped.*Gas production\./)).toBeTruthy();
    expect(screen.getByText(/Evidence is outdated.*Thermal coal\./)).toBeTruthy();
    expect(screen.getByText(/Revenue of a newer year than 2025/)).toBeTruthy();
    expect(screen.getByText("Not known")).toBeTruthy();
  });

  it("the table shows who confirmed and what changed since; the search keeps the rows that match", async () => {
    const confirmed = { verdict: "not_involved_derived", confirmed_by: "Ana", confirmed_at: "2026-12-29T10:00:00Z" };
    overview = { ...OVERVIEW, activities: [activity("coal", "Thermal coal", { verdict: "involved", confidence: null, confirmed, changed_since_confirmed: true }), activity("gas", "Gas production", { confirmed })] };
    show(<Block />);
    const rows = within(await screen.findByRole("table", { name: "Controversial activities" })).getAllByRole("row").slice(1).map((r) => [...r.children].map((c) => c.textContent));
    expect(rows).toEqual([["Thermal coal", "Involved", "–", "Changed since confirmed"], ["Gas production", "Not involved, derived", "high", "Ana, 29 Dec 2026"]]);
    fireEvent.change(screen.getByRole("searchbox", { name: "Search activities" }), { target: { value: "gas" } });
    expect(screen.queryByText("Thermal coal")).toBeNull();
  });

  it("a viewer sees the table, but no button that changes something", async () => {
    setMe({ user_id: "u2", name: "Vic", role: "viewer" } as unknown as Parameters<typeof setMe>[0]);
    show(<Block />);
    fireEvent.click(await button("Rules"));
    expect((await screen.findByLabelText("Involved above, % of revenue") as HTMLInputElement).matches(":disabled")).toBe(true);
    expect(["Save", "Preview", "Collect again"].map((name) => screen.queryByRole("button", { name, hidden: true }))).toEqual([null, null, null]);
  });
});

describe("the rules", () => {
  it("Preview shows the counts of the rules typed, Save sends them with the version they came from", async () => {
    show(<Block />);
    fireEvent.click(await button("Rules"));
    fireEvent.change(await screen.findByLabelText("Unexplained at most, % of revenue"), { target: { value: "0.1" } });
    fireEvent.change(screen.getByLabelText("Search words, one per line"), { target: { value: "coal\n lignite \n" } });
    fireEvent.click(screen.getByRole("button", { name: "Preview" }));
    expect(within(await screen.findByRole("table", { name: "Preview" })).getByText("Involved").closest("tr")!.textContent).toBe("Involved10");
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Preview" })).toBeNull());
    const { version: _version, saved_by: _by, saved_at: _at, ...rules } = RULES;
    const typed = { ...rules, max_unexplained_pct: 0.1, activities: [{ ...RULES.activities[0], search_words: ["coal", "lignite"] }] };
    expect(sent).toEqual([["POST", "/api/involvement/rules/preview", typed], ["PUT", "/api/involvement/rules", { ...typed, base_version: 1 }]]);
  });

  it("an empty text match switches the check off, a number switches it on", async () => { // AC-88
    const save = async (value: string) => {
      fireEvent.click(await button("Rules"));
      fireEvent.change(await screen.findByLabelText("Text match counts as named from, 0 to 1"), { target: { value } });
      fireEvent.click(screen.getByRole("button", { name: "Save" }));
      await waitFor(() => expect(screen.queryByRole("button", { name: "Preview" })).toBeNull());
    };
    rules = { ...RULES, nli_threshold: null };
    show(<Block />);
    fireEvent.click(await button("Rules"));
    expect((await screen.findByLabelText("Text match counts as named from, 0 to 1") as HTMLInputElement).value).toBe("");
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    await save("0.8");
    await save("");
    expect(sent.map(([, , body]) => (body as typeof RULES).nli_threshold)).toEqual([0.8, null]);
  });

  it("closing the window gives the focus back to its button, also when the rules were still loading", async () => {
    show(<Block />);
    const rules = await button("Rules");
    rules.focus();
    fireEvent.click(rules);
    await screen.findByLabelText("Involved above, % of revenue");
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(document.activeElement).toBe(rules));
  });

  it("rules somebody else saved meanwhile: the window stays, says so and offers the newest", async () => {
    show(<Block />);
    fireEvent.click(await button("Rules"));
    fireEvent.change(await screen.findByLabelText("Involved above, % of revenue"), { target: { value: "2" } });
    refuse = "The rules were changed meanwhile.";
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect((await screen.findByRole("alert")).textContent).toBe(refuse);
    fireEvent.click(screen.getByRole("button", { name: "Load the newest rules" }));
    await waitFor(() => expect((screen.getByLabelText("Involved above, % of revenue") as HTMLInputElement).value).toBe("0"));
  });
});

describe("the evidence of an activity", () => {
  it("shows the checks, the quote with its share and a link to the page, and rejects the item", async () => {
    trail("coal");
    expect(await screen.findByText(ITEM.quote)).toBeTruthy();
    expect(screen.getByText("For involvement").parentElement!.textContent).toBe("For involvement, 0.7 % of revenue");
    expect((await screen.findByRole("link", { name: "Annual report 2025, p. 4" })).getAttribute("href")).toBe("#/library/document/ar?page=4&mark=The+sale+of+coal+brought+EUR+7+million.");
    expect(screen.getByText("3 documents, 0 passages found. Search words: coal, lignite.")).toBeTruthy();
    expect(await screen.findByText("0.4 % unexplained, limit 1 %.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    await waitFor(() => expect(sent).toEqual([["PUT", "/api/companies/c1/involvement/items/i1?year=2025", { rejected: true }]]));
  });

  it("confirms the verdict and the versions the person reads, and shows a refusal", async () => {
    refuse = "The verdict changed. Read it again.";
    trail("gas");
    fireEvent.click(await button("Confirm"));
    expect((await screen.findByRole("alert")).textContent).toBe(refuse);
    expect(sent).toEqual([["POST", "/api/companies/c1/involvement/gas/confirm?year=2025", { verdict: "not_involved_derived", rules_version: 1, evidence_version: 4 }]]);
  });

  it("a denial that the rules do not count is not met, and says why", async () => {
    const denied = { items: [{ ...ITEM, effect: "against" }], denial_reasons: ["A denial by the company is not accepted."] };
    overview = { ...OVERVIEW, activities: [activity("coal", "Thermal coal", denied), activity("gas", "Gas production", { ...denied, denial_counts: true, denial_reasons: [] })] };
    trail("coal");
    expect((await screen.findByText("Denied by the company")).parentElement!.textContent).toBe("Denied by the company, not metYes, but it does not count. A denial by the company is not accepted.");
    cleanup();
    trail("gas");
    expect((await screen.findByText("Denied by the company")).parentElement!.textContent).toBe("Denied by the company, metYes, see the evidence.");
  });

  it("the focus stays: on the button after Confirm, on the first field of a form that opens", async () => {
    trail("gas");
    const confirm = await button("Confirm");
    confirm.focus();
    overview = { ...OVERVIEW, activities: [activity("gas", "Gas production", { confirmed: { verdict: "not_involved_derived", confirmed_by: "Ana", confirmed_at: "2026-12-29T10:00:00Z" } })] };
    fireEvent.click(confirm);
    await waitFor(() => expect(confirm.textContent).toBe("Confirmed"));
    await waitFor(() => expect(document.activeElement).toBe(confirm));
    fireEvent.click(confirm);
    expect(sent.length).toBe(1);
    fireEvent.click(screen.getByRole("button", { name: "Add evidence" }));
    expect(document.activeElement).toBe(screen.getByLabelText("Effect"));
    fireEvent.click(screen.getByRole("button", { name: "Correct fit" }));
    expect(document.activeElement).toBe(screen.getByLabelText("The activity in this description is"));
  });

  it("outdated evidence cannot be confirmed", async () => {
    overview = { ...OVERVIEW, activities: [activity("gas", "Gas production", { evidence_outdated: true })] };
    trail("gas");
    expect((await button("Confirm") as HTMLButtonElement).disabled).toBe(true);
  });

  it("a dropped answer stands at its description and fills the form that answers it again", async () => {
    overview = { ...OVERVIEW, dropped_corrections: [
      { kind: "segment", segment: "Cars", activity: "gas", answer: "possible", note: "Sells gas", corrected_by: "Ben" },
      { kind: "segment", segment: "Heating", activity: "gas", answer: "stated", note: "Gas boilers", corrected_by: "Ben" },
    ] };
    trail("gas");
    expect(await screen.findByText(/Ben had set “stated” for Segment Heating, which is no longer described/)).toBeTruthy();
    expect(screen.getByText(/Ben had set “possible” \(Sells gas\)/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Correct fit" }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(sent).toEqual([["PUT", "/api/companies/c1/involvement/fits/segment-1/gas?year=2025", { answer: "possible", note: "Sells gas" }]]));
    await waitFor(() => expect(screen.queryByRole("form", { name: "Correct fit" })).toBeNull());
  });

  it("adds evidence from a web page", async () => {
    trail("gas");
    fireEvent.click(await button("Add evidence"));
    fireEvent.change(screen.getByLabelText("Note"), { target: { value: "Sold its gas field" } });
    fireEvent.change(screen.getByLabelText("Link"), { target: { value: "https://example.com/gas" } });
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    await waitFor(() => expect(sent).toEqual([["POST", "/api/companies/c1/involvement/items?year=2025",
      { activity: "gas", effect: "for", note: "Sold its gas field", quote: null, doc_year: 2025, url: "https://example.com/gas" }]]));
  });
});
