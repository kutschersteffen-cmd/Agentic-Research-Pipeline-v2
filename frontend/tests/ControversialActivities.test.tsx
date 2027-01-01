// The block "Controversial activities" of the ledger (specs non-involvement-verdict, slice 3, and involvement-evidence-map): what the API says is visible, and each change is sent; stubbed API.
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
const SORTS = { sells: 0, denied: 0, own_use: 0, mention: 0, unsorted: 0 };
const activity = (id: string, name: string, over = {}) => ({
  activity: id, name, verdict: "not_involved_derived", confidence: "high", reasons: [], evidence_outdated: false, fits: [{ ...FIT, activity: id }], items: [], denial_counts: false, denial_reasons: [],
  search: { words: ["coal", "lignite"], documents: 3, passages: 0, sorts: SORTS, uncleared: 0, search_complete: true }, confirmed: null, changed_since_confirmed: false, ...over,
});
const OVERVIEW = {
  year: 2025, newer_year_available: false, collection: "done", collection_error: null, collected_at: "2026-12-29T10:00:00Z", evidence_version: 4, rules_version: 1, unexplained_pct: 0.4, group_revenue: { value: 1e9, unit: "EUR" },
  blocks: [{ id: "segment-1", kind: "segment", segment: "Cars", text: "Cars develops and sells cars.", source: { doc_id: "ar", doc_year: 2025, page: 7 }, nace: [], amount: { value: 996e6, unit: "EUR" } }],
  documents: null as unknown, dropped_corrections: [] as unknown[], activities: [activity("coal", "Thermal coal", { verdict: "involved", confidence: null, items: [ITEM] }), activity("gas", "Gas production")],
};
const RULES = {
  version: 1, saved_by: null, saved_at: null, involved_above_pct: 0, accept_denial: true, denial_max_age_years: 0, max_unexplained_pct: 1, min_confidence: "medium", use_profile: true, require_search: true, nli_threshold: 0.8,
  open_wording: ["among other things"], activities: [{ id: "coal", name: "Thermal coal", definition: "Mining coal.", search_words: ["coal"], related_nace: ["05"], published_ids: { coal: "proves" } }],
};

let overview: Record<string, unknown>;
let sent: [string, string, unknown][];
let asked: string[];
let refuse: string | null;
let rules: Omit<typeof RULES, "nli_threshold"> & { nli_threshold: number | null };
beforeEach(() => {
  setMe({ user_id: "u1", name: "Ana", role: "analyst" } as unknown as Parameters<typeof setMe>[0]);
  overview = OVERVIEW;
  sent = [];
  asked = [];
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
    asked.push(decodeURIComponent(url.pathname + url.search));
    if (url.pathname.startsWith("/api/originals/")) return json({ detail: "ARP does not hold this document" }, 404);
    if (url.pathname.endsWith("/involvement")) return json(overview);
    if (url.pathname.endsWith("/involvement/rules")) return json(rules);
    if (url.pathname.endsWith("/ledger")) return json({ head: {}, tab: "sources", content: { documents: [{ doc_id: "ar", title: "Annual report 2025", doc_type: "report", published_at: null }] } });
    return json({ detail: "unexpected " + url.pathname }, 500);
  }));
});
afterEach(() => { cleanup(); setMe(null); vi.unstubAllGlobals(); });

function Block() {
  const o = useInvolvement("c1").data;
  return o ? <ControversialActivities companyId="c1" company="Acme" overview={o} open={null} onOpen={() => undefined} /> : null;
}
const show = (node: React.ReactNode) => render(<QueryClientProvider client={createQueryClient()}>{node}</QueryClientProvider>);
const button = (name: string) => screen.findByRole("button", { name });
const trail = (id: string) => show(<><InvolvementTrail companyId="c1" company="Acme" activity={id} /><ConfirmVerdict companyId="c1" activity={id} /></>);

const stepOf = (title: string) => screen.getByRole("heading", { name: title }).closest("li")!;
const step = (title: string) => stepOf(title).textContent;
/** The mark of a step, by its title. */
const markOf = async (title: string) => { await screen.findByRole("heading", { name: title }); return within(stepOf(title)).queryByRole("img", { name: /involvement|Open/ })?.getAttribute("aria-label"); };
const table = () => screen.findByRole("table", { name: "Controversial activities" });
const rowOf = async (name: string) => [...within(await table()).getByRole("button", { name }).closest("tr")!.children].slice(1).map((c) => c.textContent);

describe("the block", () => {
  it("without segment revenue nothing can be collected, and says why", async () => {
    overview = { ...OVERVIEW, year: null, evidence_version: null, collection: "none" };
    show(<Block />);
    expect((await button("Collect evidence") as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText("No evidence collected yet.")).toBeTruthy();
    expect(screen.getByText("Extract revenue by segment first.")).toBeTruthy();
    expect([screen.queryByRole("table"), screen.queryByText(/ruled out|not involved in/)]).toEqual([null, null]);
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
    expect(screen.getByText("The unexplained share of revenue is not known.")).toBeTruthy();
  });

  it("the table shows who confirmed and what changed since; the search keeps the rows that match", async () => {
    const confirmed = { verdict: "not_involved_derived", confirmed_by: "Ana", confirmed_at: "2026-12-29T10:00:00Z" };
    overview = { ...OVERVIEW, activities: [activity("coal", "Thermal coal", { verdict: "involved", confidence: null, confirmed, changed_since_confirmed: true }), activity("gas", "Gas production", { confirmed })] };
    show(<Block />);
    const rows = within(await screen.findByRole("table", { name: "Controversial activities" })).getAllByRole("row").slice(1).map((r) => [...r.children].map((c) => c.textContent));
    expect(rows).toEqual([["Thermal coal", "no room for it", "Word not found", "InvolvedChanged since confirmed"], ["Gas production", "no room for it", "Word not found", "Not involved, derivedAna, 29 Dec 2026"]]);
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

describe("the evidence map", () => {
  const PARTS = { ...OVERVIEW.blocks[0], id: "segment-2", segment: "Parts", text: null, amount: { value: 12e6, unit: "EUR" } };
  const passage = (over = {}) => ({ ...ITEM, id: "p1", activity: "gas", kind: "passage", effect: "open", share_low_pct: null, share_high_pct: null, ...over });

  it("counts what is ruled out, and a part of the bar keeps only its rows until the next click", async () => {
    show(<Block />);
    expect(await screen.findByRole("heading", { name: "Acme is not involved in 1 of 2 activities" })).toBeTruthy();
    const bar = within(screen.getByRole("group", { name: "Show only one verdict" }));
    expect(bar.getAllByRole("button").map((b) => b.textContent)).toEqual(["1 involved", "1 derived"]);
    const rows = async () => within(await table()).getAllByRole("rowheader").map((r) => r.textContent);
    fireEvent.click(bar.getByRole("button", { name: "1 derived" }));
    expect(await rows()).toEqual(["Gas production"]);
    fireEvent.click(bar.getByRole("button", { name: "1 derived" }));
    expect(await rows()).toEqual(["Thermal coal", "Gas production"]);
  });

  it("a segment without text: nothing ruled out, the share said, its cells not described", async () => { // AC-10
    const limited = { verdict: "limited", confidence: null, fits: [{ ...FIT, activity: "gas" }, { ...FIT, block: "segment-2", activity: "gas", answer: "unclear", level: null }] };
    overview = { ...OVERVIEW, unexplained_pct: 1.2, blocks: [OVERVIEW.blocks[0], PARTS], activities: [activity("gas", "Gas production", limited)] };
    show(<Block />);
    expect(await screen.findByRole("heading", { name: "Acme: no activity can be ruled out yet" })).toBeTruthy();
    expect(await screen.findByText("1.2 % of revenue is not explained. The rule allows 1 %.")).toBeTruthy();
    expect(within(await table()).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Activity", "Cars 100 %", "Parts 1.2 %", "In the report", "Proposal"]);
    expect(await rowOf("Gas production")).toEqual(["no room for it", "not described", "Word not found", "Evidence incomplete"]);
    cleanup();
    trail("gas");
    expect(await markOf("1 of 2 descriptions not judged")).toBe("Open");
    expect(await markOf("Part of the revenue is not explained")).toBe("Open");
  });

  it("a level below the rule could contain it, and step 2 has no green tick", async () => { // AC-20
    overview = { ...OVERVIEW, activities: [activity("gas", "Gas production", { verdict: "limited", fits: [{ ...FIT, activity: "gas", level: "low" }] })] };
    show(<Block />);
    expect((await rowOf("Gas production"))[0]).toBe("?could contain it");
    cleanup();
    trail("gas");
    expect(await markOf("1 of 1 descriptions could contain it")).toBe("Open");
  });

  it("a rejected passage is named in the row and in step 4, which then speaks against", async () => { // AC-21
    const search = { words: ["gas"], documents: 1, passages: 1, sorts: { ...SORTS, unsorted: 1 }, uncleared: 0, search_complete: true };
    overview = { ...OVERVIEW, activities: [activity("gas", "Gas production", { items: [passage({ rejected_by: "Ana" })], search })] };
    show(<Block />);
    expect((await rowOf("Gas production"))[1]).toBe("1 rejected");
    cleanup();
    trail("gas");
    expect(await markOf("1 passage found")).toBe("Speaks against involvement");
    expect(step("1 passage found")).toContain("1 not sorted. 1 rejected by a person.");
  });

  it("sales in the search make step 4 red", async () => { // AC-26
    const search = { words: ["coal"], documents: 1, passages: 1, sorts: { ...SORTS, sells: 1 }, uncleared: 1, search_complete: true };
    overview = { ...OVERVIEW, activities: [activity("coal", "Thermal coal", { verdict: "involved", items: [ITEM], search })] };
    trail("coal");
    expect(await markOf("1 passage found")).toBe("Sign of involvement");
    expect(step("1 passage found")).toContain("1 show sales");
  });

  it.each([ // AC-27 and the lines after it
    [{ sorts: { ...SORTS, unsorted: 1 }, passages: 1 }, [], "1 not read, older report"],
    [{ sorts: { ...SORTS, sells: 1, mention: 1 }, passages: 2 }, [], "Sales only in an older report"],
    [{ sorts: { ...SORTS, own_use: 2 }, passages: 2 }, [], "2 read, no sale"],
    [{}, [passage({ effect: "against", page: null }), passage({ effect: "against", page: 9 })], "Denied, p. 9"],
    [{}, [passage({ effect: "for", page: null })], "Sells it"],
    [{}, [passage({ kind: "fit", effect: "for" })], "Word not found"],
    [{}, [passage(), passage()], "2 to check"],
  ])("in the report: %o, %o", async (found, items, text) => {
    overview = { ...OVERVIEW, activities: [activity("gas", "Gas production", { items, search: { words: [], documents: 1, passages: 0, sorts: SORTS, uncleared: 0, search_complete: true, ...found } })] };
    show(<Block />);
    expect((await rowOf("Gas production"))[1]).toBe(text);
  });

  const found = (over: object) => ({ words: ["gas"], documents: 1, passages: 1, sorts: SORTS, uncleared: 0, search_complete: true, ...over });
  const START = "Acme does not say it outright. Its revenue is explained and no description has room for it.";

  it.each([ // AC-28 to AC-30, AC-35, AC-37: never more than the search can show, and no green over a passage nobody cleared
    [{ passages: 1, sorts: { ...SORTS, sells: 1 }, uncleared: 1 }, {}, `${START} The search found sales that do not count, see step 4.`, "Open"],
    [{ passages: 2, sorts: { ...SORTS, sells: 2 }, uncleared: 1 }, { items: [passage({ effect: "for", rejected_by: "Ana" })] }, `${START} The search found sales that do not count, see step 4.`, "Open"],
    [{ passages: 1, sorts: { ...SORTS, unsorted: 1 }, uncleared: 1 }, {}, `${START} The search found older passages that were not read.`, "Open"],
    [{ passages: 1, sorts: { ...SORTS, sells: 1 }, uncleared: 0 }, { items: [passage({ effect: "for", rejected_by: "Ana" })] }, `${START} A person rejected what the search found.`, "Speaks against involvement"],
    [{ passages: 1, sorts: { ...SORTS, mention: 1 }, search_complete: false }, {}, `${START} The search was not complete.`, "Open"],
    [{ passages: 1, sorts: { ...SORTS, mention: 1 } }, { denial_reasons: ["Too old."] }, "Acme denies it, but that denial does not count. Its revenue is explained, no description has room for it, and the search found no sale.", "Speaks against involvement"],
  ])("a derived verdict says what the search found: %o, %o", async (search, over, sentence, mark) => {
    overview = { ...OVERVIEW, activities: [activity("gas", "Gas production", { search: found(search), ...over })] };
    trail("gas");
    expect((await screen.findByText(/Its revenue is explained/)).textContent).toBe(`${sentence} Confidence: high.`);
    expect(await markOf(`${search.passages} passage${search.passages === 1 ? "" : "s"} found`)).toBe(mark);
  });

  it.each([[1, "Not fully searched", "Not fully searched"], [0, "Not searched", "Not searched yet"]])("a search of %i documents that is not complete claims no missing word", async (documents, row, title) => { // AC-32
    overview = { ...OVERVIEW, activities: [activity("gas", "Gas production", { search: found({ documents, passages: 0, search_complete: false }) })] };
    show(<Block />);
    expect((await rowOf("Gas production"))[1]).toBe(row);
    cleanup();
    trail("gas");
    expect(await markOf(title)).toBe("Open");
  });

  it("outdated evidence shows no green, neither in the row nor in the steps", async () => { // AC-33
    const outdated = { verdict: "limited", evidence_outdated: true, denial_counts: true, items: [passage({ effect: "against", page: 5 })], search: found({ sorts: { ...SORTS, denied: 1 } }) };
    overview = { ...OVERVIEW, activities: [activity("gas", "Gas production", outdated)] };
    show(<Block />);
    expect((await rowOf("Gas production")).slice(0, 2)).toEqual(["not judged", "Denied, p. 5"]);
    expect(screen.getByText("Denied, p. 5").getAttribute("data-sign")).toBeNull();
    cleanup();
    trail("gas");
    expect(await Promise.all(["The company denies it", "1 of 1 descriptions not judged", "1 passage found"].map(markOf))).toEqual(["Open", "Open", "Open"]);
  });

  it("a dropped answer that saw room for it leaves the segment not judged", async () => { // AC-36
    overview = { ...OVERVIEW, dropped_corrections: [{ kind: "segment", segment: "Cars", activity: "gas", answer: "possible", note: "Sells gas", corrected_by: "Ben" }] };
    show(<Block />);
    expect([(await rowOf("Gas production"))[0], (await rowOf("Thermal coal"))[0]]).toEqual(["not judged", "no room for it"]);
    cleanup();
    trail("gas");
    expect(await markOf("1 of 1 descriptions not judged")).toBe("Open");
  });

  it("the revenue bar never adds up to more than 100 %", async () => {
    const other = { ...OVERVIEW.blocks[0], id: "other-1", kind: "other", text: null, amount: { value: 100e6, unit: "EUR" } };
    overview = { ...OVERVIEW, unexplained_pct: 10.4, blocks: [...OVERVIEW.blocks, other] };
    trail("gas");
    expect(await screen.findByRole("img", { name: "Revenue: Cars 90 %, not explained 10 %" })).toBeTruthy();
    cleanup();
    overview = { ...OVERVIEW, unexplained_pct: 20, blocks: [{ ...OVERVIEW.blocks[0], amount: { value: 1200e6, unit: "EUR" } }] };
    trail("gas");
    expect(await screen.findByRole("img", { name: "Revenue: Cars 80 %, not explained 20 %" })).toBeTruthy();
  });

  it("a denial is green in the map only when the rules count it", async () => { // AC-31
    const denied = { items: [passage({ effect: "against", page: 5 })] };
    overview = { ...OVERVIEW, activities: [activity("gas", "Gas production", { ...denied, denial_reasons: ["Too old."] }), activity("coal", "Thermal coal", { ...denied, denial_counts: true })] };
    show(<Block />);
    await table();
    expect(screen.getAllByText("Denied, p. 5").map((c) => c.getAttribute("data-sign"))).toEqual([null, "against"]);
  });

  it("an activity added after the collection: not judged, and still five steps", async () => { // AC-23
    overview = { ...OVERVIEW, activities: [activity("gas", "Gas production", { verdict: "no_statement", confidence: null, fits: [], search: null })] };
    show(<Block />);
    expect(await rowOf("Gas production")).toEqual(["not judged", "Not searched", "No statement possible"]);
    cleanup();
    trail("gas");
    await screen.findByText("No evidence was collected for this activity.");
    expect(screen.getAllByRole("heading").map((h) => h.textContent)).toEqual(["No statement by the company", "No description to judge", "Almost all revenue is explained", "Not searched yet", "The rule's result"]);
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
  it("shows the quote at once when the source is not stored", async () => {
    overview = { ...OVERVIEW, activities: OVERVIEW.activities.map((a) => ({ ...a, items: a.items.map((i) => ({ ...i, doc_id: null, url: null, page: null })) })) };
    trail("coal");
    expect(await screen.findByText(`“${ITEM.quote}”`)).toBeTruthy();
    expect(screen.getByText("ARP has no original of this source. This is the text it read.")).toBeTruthy();
  });

  it("shows the steps, the quote with its share and its original page, and rejects the item", async () => {
    trail("coal");
    const source = (await screen.findByRole("button", { name: "Annual report 2025, page 4" })).closest("li")!; // the original is open at once
    await waitFor(() => expect(asked).toContain(`/api/originals/library/${btoa("ar").replace(/=+$/, "")}/place?q=${ITEM.quote}&page=4`));
    expect((await within(source).findByRole("link", { name: "Open in the Data Library" })).getAttribute("href")).toBe("#/library/document/ar"); // ARP does not hold the file
    fireEvent.click(within(source).getByRole("button", { name: "Passage" }));
    expect(within(source).getByText(`“${ITEM.quote}”`)).toBeTruthy();
    expect(screen.getByText("For involvement").parentElement!.textContent).toBe("For involvement, 0.7 % of revenue");
    expect(step("The words do not appear")).toContain("Word search in 3 documents");
    expect(step("The words do not appear")).toContain("coal, lignite");
    expect(step("Almost all revenue is explained")).toContain("0.4 % of 1.00 EUR bn is not explained. The rule allows 1 %.");
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    await waitFor(() => expect(sent).toEqual([["PUT", "/api/companies/c1/involvement/items/i1?year=2025", { rejected: true }]]));
  });

  it("the word search lists its documents, those it could not fully read first and with the reason", async () => { // nine-fact-schemas AC-24
    const document = (title: string, over = {}) => ({ doc_id: title, title, year: 2025, searched: true, pages: 8, empty_pages: [], language: "en", words_fit: true, ...over });
    overview = { ...OVERVIEW, documents: [
      document("Report"), document("Scan", { empty_pages: [3, 7, 8, 9] }), document("Rapport", { year: 2024, pages: 1, language: "fr", words_fit: false }),
      document("Note", { searched: false, pages: null, language: null, words_fit: null }), document("Table", { year: null, pages: null, language: null, words_fit: null })] };
    trail("gas");
    const rows = within(await screen.findByRole("list", { name: "Documents of the search" })).getAllByRole("listitem").map((li) => [...li.children].map((c) => c.textContent));
    expect(rows).toEqual([
      ["Scan", "2025, 8 pages, English", "No readable text on pages 3, 7 to 9."],
      ["Rapport", "2024, 1 page, French", "No search words in French, only in English and German."],
      ["Note", "2025", "Not searched: the document is not in the search index."],
      ["Report", "2025, 8 pages, English"],
      ["Table", "year not known, language not recognised"]]);
    expect(screen.getByRole("link", { name: "Scan" }).getAttribute("href")).toBe("#/library/document/Scan");
  });

  it("evidence collected before the documents were recorded says so", async () => { // nine-fact-schemas AC-22
    trail("gas");
    expect(await screen.findByText("This search did not record its documents. Collect again.")).toBeTruthy();
  });

  it("confirms the verdict and the versions the person reads, and shows a refusal", async () => {
    refuse = "The verdict changed. Read it again.";
    trail("gas");
    fireEvent.click(await button("Confirm"));
    expect((await screen.findByRole("alert")).textContent).toBe(refuse);
    expect(sent).toEqual([["POST", "/api/companies/c1/involvement/gas/confirm?year=2025", { verdict: "not_involved_derived", rules_version: 1, evidence_version: 4 }]]);
  });

  it("a denial that the rules do not count has no green mark, and says why", async () => {
    const denied = { items: [{ ...ITEM, effect: "against" }], denial_reasons: ["A denial by the company is not accepted."] };
    overview = { ...OVERVIEW, activities: [activity("coal", "Thermal coal", denied), activity("gas", "Gas production", { ...denied, denial_counts: true, denial_reasons: [] })] };
    trail("coal");
    expect(await markOf("A denial that does not count")).toBe("Open");
    expect(step("A denial that does not count")).toContain("A denial by the company is not accepted.");
    cleanup();
    trail("gas");
    expect(await markOf("The company denies it")).toBe("Speaks against involvement");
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

  it("sales below the limit of the rules are said as such", async () => { // AC-22
    rules = { ...RULES, involved_above_pct: 5 };
    overview = { ...OVERVIEW, activities: [activity("coal", "Thermal coal", { verdict: "limited", confidence: null, items: [ITEM] })] };
    trail("coal");
    expect(await screen.findByText("The report shows sales, but not above the limit of 5 %.")).toBeTruthy();
  });

  it("the profile counts only when the rules use it", async () => {
    overview = { ...OVERVIEW, blocks: [...OVERVIEW.blocks, { ...OVERVIEW.blocks[0], id: "profile", kind: "profile", segment: null }],
      activities: [activity("gas", "Gas production", { fits: [{ ...FIT, activity: "gas" }, { ...FIT, block: "profile", activity: "gas", answer: "possible", level: null }] })] };
    trail("gas");
    expect(await markOf("1 of 2 descriptions could contain it")).toBe("Open");
    cleanup();
    rules = { ...RULES, use_profile: false };
    trail("gas");
    expect(await markOf("No description has room for it")).toBe("Speaks against involvement");
    expect(step("No description has room for it")).toContain("Company profilenot used by the rules");
  });

  it("a viewer reads the trail, but changes nothing", async () => { // AC-15
    setMe({ user_id: "u2", name: "Vic", role: "viewer" } as unknown as Parameters<typeof setMe>[0]);
    trail("coal");
    expect(await screen.findByRole("button", { name: "Annual report 2025, page 4" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Reject|Add evidence|Correct fit|Confirm/ })).toBeNull();
  });

  it("outdated evidence cannot be confirmed, and an earlier confirmation is marked as changed", async () => { // AC-24
    const confirmed = { verdict: "limited", confirmed_by: "Ana", confirmed_at: "2026-12-29T10:00:00Z" };
    overview = { ...OVERVIEW, activities: [activity("gas", "Gas production", { evidence_outdated: true, confirmed, changed_since_confirmed: true })] };
    trail("gas");
    expect(await screen.findByText(/^Evidence is outdated/)).toBeTruthy();
    expect(screen.getByText(/^Changed since confirmed\. Confirmed “Evidence incomplete” by Ana/)).toBeTruthy();
    expect((await button("Confirm") as HTMLButtonElement).disabled).toBe(true);
  });

  it("a dropped answer stands at its description and fills the form that answers it again", async () => {
    overview = { ...OVERVIEW, dropped_corrections: [
      { kind: "segment", segment: "Cars", activity: "gas", answer: "possible", note: "Sells gas", corrected_by: "Ben" },
      { kind: "segment", segment: "Heating", activity: "gas", answer: "stated", note: "Gas boilers", corrected_by: "Ben" },
    ] };
    trail("gas");
    expect(await screen.findByText(/Ben had set “stated” for Segment Heating, which is no longer described/)).toBeTruthy();
    expect(screen.getByText(/Ben had set “possible” \(Sells gas\)/).closest("details")).toBeNull(); // AC-14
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
