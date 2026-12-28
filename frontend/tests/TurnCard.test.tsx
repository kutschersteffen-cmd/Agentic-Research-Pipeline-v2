// How an agent turn shows in the pinned Ask ARP panel (spec agent-panel D3, D4).
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { TurnCard } from "../src/components/TurnCard";
import { turn } from "./agentTurn";

afterEach(cleanup);

const obj = (i: number) => Object.fromEntries(Array.from({ length: 8 }, (_, k) => [`k${k}`, `v${i}.${k}`]));
const show = (over: Parameters<typeof turn>[0]) => render(<TurnCard turn={turn(over)} />);

describe("read answers", () => {
  it("shows answer_text as text, without a table", () => {
    const { container } = show({ result: { answer_text: "Acme is on track.", rows: [{ a: 1 }] } });
    expect(screen.getByText("Acme is on track.")).toBeTruthy();
    expect(container.querySelector("table")).toBeNull();
  });

  it("shows the first list as a table of 10 rows and 6 columns with a +N more line", () => {
    const { container } = show({ result: { rows: Array.from({ length: 12 }, (_, i) => obj(i)) } });
    expect([...container.querySelectorAll("th")].map((h) => h.textContent)).toEqual(["k0", "k1", "k2", "k3", "k4", "k5"]);
    expect(container.querySelectorAll("tbody tr")).toHaveLength(10);
    expect(screen.getByText("+2 more")).toBeTruthy();
  });

  it("shows no more-line for exactly 10 rows, and takes the first list key in order", () => {
    const { container } = show({ result: { total: 2, first: [{ a: 1 }], second: [{ b: 2 }] } });
    expect([...container.querySelectorAll("th")].map((h) => h.textContent)).toEqual(["a"]);
    expect(screen.queryByText(/more$/)).toBeNull();
    cleanup();
    const ten = show({ result: { rows: Array.from({ length: 10 }, (_, i) => obj(i)) } });
    expect(ten.container.querySelectorAll("tbody tr")).toHaveLength(10);
    expect(screen.queryByText(/more$/)).toBeNull();
  });

  it("shows No rows. for an empty list", () => {
    show({ result: { rows: [] } });
    expect(screen.getByText("No rows.")).toBeTruthy();
  });

  it("shows anything but a scalar as … in a cell and a missing key as —", () => {
    const { container } = show({ result: { rows: [{ a: 1, b: { x: 1 }, c: [1], d: null }, { a: 2 }] } });
    expect([...container.querySelectorAll("tbody tr")].map((r) => [...r.children].map((c) => c.textContent))).toEqual([["1", "…", "…", "—"], ["2", "…", "…", "…"]]);
  });

  it("shows the scalar keys as a list when there is no list of rows", () => {
    const { container } = show({ result: { count: 3, as_of: "2026-12-01", ok: true, nothing: null, nested: { a: 1 }, mixed: [1, 2] } });
    expect([...container.querySelectorAll("dl > div")].map((d) => [d.querySelector("dt")!.textContent, d.querySelector("dd")!.textContent])).toEqual([
      ["count", "3"], ["as_of", "2026-12-01"], ["ok", "true"], ["nothing", "—"],
    ]);
  });

  it("shows an empty list for a result that is not an object", () => {
    const { container } = show({ result: null });
    expect(container.querySelectorAll("dl > div")).toHaveLength(0);
  });
});

describe("other routes", () => {
  it("links a drafted plan", () => {
    show({ route: "plan", status: "draft", plan_id: "p1", capability: null });
    expect(screen.getByText("A plan was drafted for your approval.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Review plan" }).getAttribute("href")).toBe("#/agent/p1");
  });

  it("links the Research Desk chat of a running documents turn", () => {
    show({ route: "documents", status: "running", desk_chat_id: 7, capability: null });
    expect(screen.getByText("Reading the documents in the Research Desk.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open in Research Desk" }).getAttribute("href")).toBe("#/argus/desk/7");
  });

  it("links the exploration of a code turn", () => {
    show({ route: "code", exploration_id: "x1", capability: null });
    expect(screen.getByText("Explored with code.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open exploration" }).getAttribute("href")).toBe("#/agent/exploration/x1");
  });

  it("shows no card text for a route the panel does not use", () => {
    const { container } = show({ route: "edit", status: "running", capability: null });
    expect(container.querySelector(".ask-card > :not(details)")).toBeNull();
  });

  it("says the error of a failed turn in an alert, with the exploration link when there is one", () => {
    show({ route: "code", status: "failed", error: "E1", exploration_id: "x1", capability: null });
    expect(screen.getByRole("alert").textContent).toBe("E1");
    expect(screen.getByRole("link", { name: "Open exploration" }).getAttribute("href")).toBe("#/agent/exploration/x1");
    cleanup();
    show({ route: "documents", status: "failed", error: "documents needs context.company_id", capability: null });
    expect(screen.getByRole("alert").textContent).toBe("documents needs context.company_id");
    expect(screen.queryByRole("link")).toBeNull();
  });
});

describe("Why this answer", () => {
  it("names the route, capability and reason, and no Read as line when the question stands alone", () => {
    show({ reason: "R1" });
    fireEvent.click(screen.getByText("Why this answer"));
    const why = screen.getByText("Why this answer").closest("details")!;
    expect(within(why).getByText("Route: read")).toBeTruthy();
    expect(within(why).getByText("Capability: query_transition_plan")).toBeTruthy();
    expect(within(why).getByText("Reason: R1")).toBeTruthy();
    expect(within(why).queryByText(/^Read as:/)).toBeNull();
  });

  it("shows the standalone question when it differs, and no Capability line without one", () => {
    show({ question: "And theirs?", standalone_question: "Acme plan?", route: "plan", status: "draft", capability: null });
    const why = screen.getByText("Why this answer").closest("details")!;
    expect(within(why).getByText("Read as: Acme plan?")).toBeTruthy();
    expect(within(why).queryByText(/^Capability:/)).toBeNull();
  });
});

describe("Wave 3 — inline rich code narratives, KPIs, compliance footnotes, and CSV export", () => {
  it("renders code-route narrative Markdown, verified pill, and inline result table alongside Open exploration", () => {
    const { container } = show({
      route: "code",
      skill: "voice-portfolio-stewardship",
      exploration_id: "exp_42",
      capability: null,
      narrative: "## Bottom Line\nAM cast **18 AGAINST** votes (`MTG-2026`).\n- Alphabet: Dual-class\n- Meta: Chair split",
      narrative_unverified: [],
      result: [{ issuer: "Alphabet", vote: "FOR" }, { issuer: "Meta", vote: "FOR" }],
    });
    expect(screen.getByText("Numbers verified")).toBeTruthy();
    expect(container.querySelector("h4.ask-md-h")?.textContent).toBe("Bottom Line");
    expect(container.querySelector("strong")?.textContent).toBe("18 AGAINST");
    expect(container.querySelector("code")?.textContent).toBe("MTG-2026");
    expect(container.querySelectorAll("ul.ask-md-list li")).toHaveLength(2);
    expect(container.querySelectorAll("tbody tr")).toHaveLength(2);
    expect(screen.getByRole("link", { name: "Open exploration" }).getAttribute("href")).toBe("#/agent/exploration/exp_42");
  });

  it("shows unverified-figures warning pill when narrative_unverified is non-empty", () => {
    show({
      route: "code",
      exploration_id: "exp_99",
      capability: null,
      narrative: "Estimated 42% against management.",
      narrative_unverified: [42],
      result: { total: 10 },
    });
    expect(screen.getByText("Check figures: 42")).toBeTruthy();
    expect(screen.getByText("Estimated 42% against management.")).toBeTruthy();
  });

  it("renders summary KPI strip, VOICE external compliance footnote, and Export CSV button on read results", () => {
    const createUrl = URL.createObjectURL;
    const revokeUrl = URL.revokeObjectURL;
    URL.createObjectURL = () => "blob:test";
    URL.revokeObjectURL = () => {};
    try {
      const { container } = show({
        route: "read",
        capability: "query_voice_ledger",
        result: {
          audience: "external",
          summary: { total_items: 42, against_management_count: 18 },
          masked_l3_count: 2,
          excluded_dialogues_count: 14,
          rows: [{ issuer: "Apple, Inc.", level: "L2" }],
        },
      });
      expect(container.querySelectorAll(".ask-kpi")).toHaveLength(2);
      expect(screen.getByText("External-safe")).toBeTruthy();
      expect(screen.getByText("14 informational dialogues excluded")).toBeTruthy();
      expect(screen.getByText("2 unvalidated L3+ claims withheld")).toBeTruthy();
      fireEvent.click(screen.getByRole("button", { name: "Export CSV" }));
    } finally {
      URL.createObjectURL = createUrl;
      URL.revokeObjectURL = revokeUrl;
    }
  });
});


it("shows a Markdown table of the answer as a table, with its heading and the list after it", () => {
  const { container } = show({ narrative: "## Comparison\n\n| Company | With a reason |\n| --- | --- |\n| **Acme** | 3 |\n\n- done", result: {} as never });
  const table = container.querySelector("table")!;
  expect([...table.querySelectorAll("th")].map((c) => c.textContent)).toEqual(["Company", "With a reason"]);
  expect([...table.querySelectorAll("td")].map((c) => c.textContent)).toEqual(["Acme", "3"]);
  expect(table.compareDocumentPosition(screen.getByText("done")) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(container.textContent).not.toContain("|");
});

it("calls the votes of a plain question what they are, not votes naming a reason", () => {
  const rows = [{ issuer_name: "Acme", meeting_date: "2025-01-02T00:00:00+00:00", description: "Elect A", vote: "against" }];
  show({ capability: "query_votes", narrative: "1 vote", result: { rows, total_matching: 1, summary: { total_items: 1, reason: null }, report: { language: "en", charts: [] } } as never });
  expect(screen.getByText("Votes in this answer (1)")).toBeTruthy();
});

it("draws the sections of a report as charts in the language of the question, with a table one click away, and lists the votes", async () => {
  const chart = { heading: "Vergleich", kind: "bar", columns: ["Unternehmen", "Gegen das Management", "Stimmen", "Davon begründet", "Mangelnde Unabhängigkeit"],
    rows: [["Acme", 5, 9, 4, 3], ["Bee", 2, 8, 2, 0]], plotted: [3, 4] };
  const rows = [{ issuer_name: "Bee", meeting_date: "2026-01-02T00:00:00+00:00", description: "Elect B", vote: "against" }, { issuer_name: "Acme", meeting_date: "2025-01-02T00:00:00+00:00", description: "Elect A", vote: "withhold" }];
  const narrative = "**3 von 6**\n\n## Vergleich\n\n| Unternehmen | Davon begründet |\n| --- | --- |\n| Acme | 4 |\n\n## Unsere Regel\n\n- Regel";
  const { container } = show({ capability: "query_votes", narrative, result: { rows, total_matching: 3, summary: { reason: { items: 3 } }, report: { language: "de", charts: [chart] } } as never });
  expect(screen.getByRole("group", { name: "Vergleich" })).toBeTruthy();
  expect(container.querySelectorAll("table")).toHaveLength(1); // the votes; the Markdown table is the chart's
  expect([...container.querySelectorAll("td")].map((c) => c.textContent)).toEqual(["2025-01-02", "Acme", "Elect A", "Stimme verweigert", "2026-01-02", "Bee", "Elect B", "Dagegen"]);
  expect(screen.getByText("Stimmen mit diesem Grund (2 von 3)")).toBeTruthy();
  expect(screen.getByText("Regel")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Table" }));
  expect([...container.querySelectorAll("table")[0].querySelectorAll("tbody tr")[0].children].map((c) => c.textContent)).toEqual(["Acme", "5 von 9", "4", "3"]);
});

describe("proxy-vote answers (spec ask-voting-answers)", () => {
  const votes = (over: Record<string, unknown> = {}, scope: Record<string, unknown> = {}) => ({
    summary: { total_items: 65, meetings_count: 3, for_count: 44, against_count: 21, abstain_count: 0, against_management_count: 21, override_count: 0 },
    total_matching: 65, rows: [], provenance: { warnings: [] },
    scope: { companies: [], date_from: null, date_to: null, category: null, ...scope }, ...over,
  });
  const vote = (result: unknown, over: Parameters<typeof turn>[0] = {}) => show({ capability: "query_votes", result: result as never, ...over });
  const tiles = (c: HTMLElement) => [...c.querySelectorAll(".ask-kpi")].map((k) => [k.querySelector("span")!.textContent, k.querySelector("strong")!.textContent]);

  it("leads the table with date, issuer, item and vote even when the stored row comes back in JSONB key order", () => {
    // JSONB orders keys by length, so a reopened turn's row starts with "vote", "item_id", ... (AC-40 evaluator note)
    const row = { vote: "AGAINST", item_id: "i1", proponent: "shareholder", rationale: "r", categories: ["X"], company_id: "c",
      meeting_id: "m1", issuer_name: "Tesla, Inc.", description: "Elect director", meeting_date: "2025-06-12",
      against_management: true, management_recommendation: "FOR" };
    const { container } = vote({ ...votes({}), rows: [row] });
    expect([...container.querySelectorAll("th")].map((h) => h.textContent)).toEqual(
      ["meeting_date", "issuer_name", "description", "vote", "management_recommendation", "against_management"]);
  });

  it("shows the scope line, four fixed tiles and no No rows. for a summary-only read", () => {
    const { container } = vote(votes({}, { companies: [{ query: "Microsoft", matched_issuers: ["MICROSOFT CORPORATION", "Microsoft Corporation"], meetings: 3 }] }));
    expect(screen.getByText("Scope: MICROSOFT CORPORATION, Microsoft Corporation · all dates to today")).toBeTruthy();
    expect(tiles(container)).toEqual([["Total Items", "65"], ["Meetings", "3"], ["Against management", "21"], ["Overrides", "0"]]);
    expect(screen.queryByText("No rows.")).toBeNull();
  });

  it("names all companies, a name without a match, the dates and the category", () => {
    vote(votes({}, { companies: [] }));
    expect(screen.getByText("Scope: all companies · all dates to today")).toBeTruthy();
    cleanup();
    vote(votes({}, { companies: [{ query: "Zzyzx", matched_issuers: [], meetings: 0 }] }));
    expect(screen.getByText("Scope: Zzyzx (no match) · all dates to today")).toBeTruthy();
    cleanup();
    vote(votes({}, { date_from: "2026-01-01", date_to: "2026-12-31", category: "SAY-ON-PAY" }));
    expect(screen.getByText("Scope: all companies · 2026-01-01 to 2026-12-31 · SAY-ON-PAY")).toBeTruthy();
    cleanup();
    vote(votes({ voted_by: ["our own funds"] }));
    expect(screen.getByText("Scope: all companies · all dates to today · votes of our own funds")).toBeTruthy();
  });

  it("shows the narrative above the first tile, and every warning as one line", () => {
    const { container } = vote(votes({ provenance: { warnings: ['No votes found for "Zzyzx".', "Second."] } }), { narrative: "## Bottom line\nText.", narrative_unverified: [] });
    const heading = screen.getByText("Bottom line");
    expect(heading.compareDocumentPosition(container.querySelector(".ask-kpi")!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getByText("Numbers verified")).toBeTruthy();
    expect(screen.getByText('No votes found for "Zzyzx".')).toBeTruthy();
    expect(container.querySelectorAll(".ask-warning")).toHaveLength(2);
  });

  it("puts the scope line before the narrative and hides the fixed brief text when there is a narrative", () => {
    const { container } = vote(votes({ answer_text: "Fixed English brief text." }, { companies: [{ query: "Tesla", matched_issuers: ["Tesla, Inc."], meetings: 1 }] }), { narrative: "## Bottom line\nText.", narrative_unverified: [] });
    const scope = screen.getByText(/^Scope:/);
    expect(scope.compareDocumentPosition(screen.getByText("Bottom line")) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(container.textContent).not.toContain("Fixed English brief text.");
    cleanup();
    vote(votes({ answer_text: "Fixed English brief text." }));
    expect(screen.getByText("Fixed English brief text.")).toBeTruthy();
  });

  it("flags figures the narrative states but the result lacks", () => {
    vote(votes(), { narrative: "12345 votes.", narrative_unverified: [12345] });
    expect(screen.getByText("Check figures: 12345")).toBeTruthy();
  });

  it("still shows the rows of a vote read that has some", () => {
    const { container } = vote(votes({ rows: [{ issuer_name: "Acme", vote: "for" }] }));
    expect(container.querySelectorAll("tbody tr")).toHaveLength(1);
  });
});

describe("a turn that read more than once (spec one-ask-loop)", () => {
  const two = (over: Parameters<typeof turn>[0] = {}) => turn({
    capability: "query_stewardship", narrative: "Both read.", narrative_unverified: [],
    result: { rows: [{ company_name: "RWE AG" }] },
    earlier_reads: [{ capability: "query_facts", result: { rows: [{ field_id: "scope1", value: 1 }, { field_id: "scope1", value: 2 }, { field_id: "scope1", value: 3 }] } }],
    ...over,
  });

  it("shows the earlier read's table above the last one, with the narrative text", () => {
    const { container } = render(<TurnCard turn={two()} />);
    const tables = container.querySelectorAll("table");
    expect(tables).toHaveLength(2);
    expect(tables[0].querySelectorAll("tbody tr")).toHaveLength(3);
    expect(tables[1].textContent).toContain("RWE AG");
    expect(screen.getByText("Both read.")).toBeTruthy();
  });

  it("puts the written answer first and names each read", () => {
    const { container } = render(<TurnCard turn={two()} />);
    const text = container.textContent ?? "";
    expect(text.indexOf("Both read.")).toBeLessThan(text.indexOf("query_facts"));
    expect(text.indexOf("query_facts")).toBeLessThan(text.indexOf("query_stewardship"));
  });

  it("shows one table for a turn with no earlier reads", () => {
    const { container } = render(<TurnCard turn={two({ earlier_reads: [] })} />);
    expect(container.querySelectorAll("table")).toHaveLength(1);
  });
});
