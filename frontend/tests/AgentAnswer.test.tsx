// What Agent ARP shows of a stored turn: figure, sources, steps, plan steps (features/agent/answer.ts) and the rows of its tables and files. Vitest, because these modules import without file endings.
import { test } from "vitest";
import assert from "node:assert/strict";
import { exportedTurn, figureNumber, figureOf, leftOut, figuresOf, figureValue, hasChart, longDate, missingText, planStepDetail, planStepText, singleValue, sourcesOf, states, stepsOf, unsaidFormulas, withName } from "../src/features/agent/answer";
import { plainResult, plainRows } from "../src/lib/turnExport";

const holdings = (over = {}) => ({
  metric_id: "market_value_eur", metric_name: "Market value", unit: "EUR", portfolio_names: [], provenance: { as_of: "2026-11-12" },
  groups: [{ key: "k1", label: "Energy", value: 100 }, { key: "k2", label: "Financials", value: 2500.75 }], ...over,
});
const fact = (year: number, value: number, over = {}) =>
  ({ company_id: "c1", company_name: "RWE AG", field_id: "tp_h_scope1_emissions", field_name: "Scope 1 emissions", period_end: `${year}-12-31`, value, unit: "tCO2e", citations: [], ...over });

test("a holdings read is a ranking, largest first, titled with its metric and its unit", () => {
  const f = figureOf("aggregate_holdings", holdings())!;
  assert.deepEqual([f.title, f.columns, f.rows.map((r) => r.name)], ["Market value, EUR", ["Name", "Market value"], ["Financials", "Energy"]]);
  assert.equal(figureOf("aggregate_holdings", holdings({ portfolio_names: ["DAX (public ETF holdings, 2026-11-02)"], unit: "%" }))!.title, "Market value, DAX, %");
});

test("facts of one company run over the years, of several over the companies", () => {
  const years = figureOf("query_facts", { rows: [fact(2025, 2), fact(2022, 4), fact(2024, 3)] })!;
  assert.deepEqual([years.title, years.rows.map((r) => r.name)], ["RWE AG: Scope 1 emissions, tCO2e", ["2022", "2024", "2025"]]);
  const companies = figureOf("query_facts", { rows: [fact(2025, 2), fact(2025, 5, { company_id: "c2", company_name: "E.ON SE" })] })!;
  assert.deepEqual([companies.title, companies.rows.map((r) => r.name)], ["Scope 1 emissions, tCO2e", ["RWE AG", "E.ON SE"]]);
});

test("there is no figure for one value, two fields or two units that cannot be compared", () => {
  assert.equal(figureOf("query_facts", { rows: [fact(2025, 2)] }), null);
  assert.equal(figureOf("query_facts", { rows: [fact(2025, 2), fact(2024, 2, { field_id: "x" })] }), null);
  assert.equal(figureOf("query_facts", { rows: [fact(2025, 2), fact(2024, 2, { unit: "MtCO2e" })] }), null);
  assert.equal(figureOf("query_votes", { rows: [{ a: 1 }] }), null);
});

test("the result of a calculation is a figure when it has one name and one number per row", () => {
  const f = figureOf(null, [{ company_name: "SAP", weight_pct: 11.8 }, { company_name: "Siemens", weight_pct: 11.3 }])!;
  assert.deepEqual([f.title, f.columns], ["Weight, %", ["Company name", "Weight"]]);
  assert.equal(figureOf(null, [{ a: "x", b: 1, c: 2 }, { a: "y", b: 1, c: 2 }]), null);
});

test("bars start at zero, so a negative value leaves the table only", () => {
  const f = (values: number[]) => ({ title: "", unit: "", columns: ["a", "b"] as [string, string], rows: values.map((value) => ({ name: "x", value })) });
  assert.deepEqual([[1, 2], [0, 3], [-1, 2], [0, 0]].map((v) => hasChart(f(v))), [true, true, false, false]);
});

test("figures keep two decimals below a thousand and none above", () => {
  assert.deepEqual([11.765, 5, 999.5, 1234.56, 157371570].map(figureNumber), ["11.77", "5", "999.50", "1,235", "157,371,570"]);
  assert.equal(figureValue(3.3, "%"), "3.30 %");
  assert.equal(longDate("2026-11-02T00:00:00Z"), "2 November 2026");
  assert.equal(longDate("soon"), "soon");
});

test("a cited page is a source of its own, once; a read without pages is stored data", () => {
  const cite = { doc_id: "d1", page: 114, title: "RWE_annual_report_2025.pdf", doc_type: "10-K", quote: "85.74" };
  const [page, ...rest] = sourcesOf([{ capability: "query_facts", result: { rows: [fact(2025, 2, { citations: [cite] }), fact(2024, 3, { citations: [cite] })] } }]);
  assert.deepEqual([page.title, page.detail, page.page, page.quote, rest.length], ["RWE annual report 2025, page 114", "Annual report", 114, "85.74", 0]);
  const [data] = sourcesOf([{ capability: "aggregate_holdings", result: holdings() }]);
  assert.deepEqual([data.title, data.detail, data.figure?.rows.length], ["Holdings", "Holdings of 12 November 2026", 2]);
});

test("a plan step shows every setting the person approves, and leaves out only what comes from an earlier step", () => {
  assert.equal(planStepText("universe_build"), "Choose the companies");
  assert.equal(planStepText("new_kind"), "New kind");
  const extraction = { params: { schema_id: "sch_1", company_ids: ["RWE", "EOAN"], universe_run_id: "<from step 1>", source_ids: ["<from step 3>"] } };
  assert.equal(planStepDetail(extraction, { sch_1: "Scope 1 emissions" }), "Schema: Scope 1 emissions. Company: RWE, EOAN");
  assert.equal(planStepDetail(extraction), "Schema: sch_1. Company: RWE, EOAN"); // its name is not loaded
  assert.equal(planStepDetail({ params: { source: "Showcase_companies.json", doc_types: ["annual_report"], options: { a: 1 }, budget: null } }),
    'Source: Showcase companies. Document types: annual report. Options: {"a":1}');
  assert.equal(planStepDetail({ params: { companies: Array.from({ length: 22 }, (_, i) => `C${i}`) } }).slice(-14), "C19 and 2 more");
});

const assessment = (company: string, share: number) => ({ capability: "query_transition_plan",
  result: { company, run_date: "2026-11-29T11:16:47Z", figures: { walk_share_pct: share, talk_disclosed_count: 16 }, answer_text: `${company}: newest assessment.` } });

test("assessments of several companies are one comparison: chart, steps, source and file name every company", () => {
  const reads = [assessment("RWE AG", 38.2), assessment("E.ON SE", 38.2), assessment("BASF SE", 32.4)];
  const figures = figuresOf(reads);
  assert.deepEqual(figures.map((f) => f?.rows.map((r) => `${r.name} ${r.value}`) ?? null), [null, null, ["RWE AG 38.2", "E.ON SE 38.2", "BASF SE 32.4"]]);
  const turn = { route: "read", status: "done", capability: "query_transition_plan", result: reads[2].result, earlier_reads: reads.slice(0, 2), narrative: "RWE leads." } as unknown as Parameters<typeof stepsOf>[0];
  assert.deepEqual(stepsOf(turn).slice(0, 3).map((s) => [s.text, s.detail]), ["RWE AG", "E.ON SE", "BASF SE"].map((c) => [`Read the ${c} assessment`, "29 November 2026"]));
  const sources = sourcesOf(reads);
  assert.deepEqual(sources.map((s) => [s.title, s.detail, s.figure?.rows.length]), [["Transition plan assessments", "RWE AG, E.ON SE, BASF SE, 29 November 2026", 3]]);
  const file = exportedTurn(turn);
  assert.deepEqual([file.earlier_reads, (file.result as { rows: { company: string }[] }).rows.map((r) => r.company)], [[], ["RWE AG", "E.ON SE", "BASF SE"]]);
  assert.deepEqual(figuresOf(reads.slice(0, 1)), [null]);
  assert.equal(sourcesOf(reads.slice(0, 1))[0].rows?.length, 2); // one assessment opens as its own figures
});

test("a figure names who has no value, on the page and in the comparison's file", () => {
  assert.deepEqual(figureOf("query_facts", { rows: [fact(2025, 2), fact(2024, 3)], companies_without_value: ["E.ON SE"] })!.missing, ["E.ON SE"]);
  const groups = [...holdings().groups, { key: "k3", label: "Utilities", value: null }];
  assert.deepEqual(figureOf("aggregate_holdings", holdings({ groups }))!.missing, ["Utilities"]);
  const reads = [assessment("RWE AG", 38.2), assessment("E.ON SE", 38.2), assessment("BASF SE", null as unknown as number)];
  assert.deepEqual(figuresOf(reads)[2]!.missing, ["BASF SE"]);
  const file = exportedTurn({ route: "read", capability: "query_transition_plan", result: reads[2].result, earlier_reads: reads.slice(0, 2) } as unknown as Parameters<typeof exportedTurn>[0]);
  assert.deepEqual((file.result as { rows: unknown[] }).rows[2], { company: "BASF SE", share_of_indicators_backed_by_action_pct: null });
  assert.deepEqual([missingText([]), missingText(["A"]), missingText(["A", "B", "C", "D", "E", "F", "G"])], [null, "ARP found no value for A.", "ARP found no value for A, B, C, D, E and 2 more."]);
});

test("a read of reviewed values says that no reviewed value was found, also with one bar left", () => {
  const f = figureOf("query_facts", { rows: [fact(2025, 2)], companies_without_value: ["E.ON SE"], provenance: { trust_floor: "accepted" } })!;
  assert.deepEqual([f.title, f.rows, missingText(f.missing, f.only)], ["RWE AG: Scope 1 emissions, tCO2e", [{ name: "2025", value: 2 }], "ARP found no reviewed value for E.ON SE."]);
  assert.equal(figureOf("query_facts", { rows: [fact(2025, 2), fact(2024, 2)], provenance: { trust_floor: "include_unreviewed" } })!.only, undefined);
});

test("a comparison names the company without an assessment, unless a second try found it", () => {
  const none = (name: string) => ({ capability: "query_transition_plan", result: { answer_text: `No completed transition plan assessment includes ${name}.` } });
  const reads = [assessment("RWE AG", 38.2), none("E.ON"), assessment("E.ON SE", 38.2), none("Nucor")];
  assert.deepEqual(figuresOf(reads)[3]!.missing, ["Nucor"]);
  const file = exportedTurn({ route: "read", capability: "query_transition_plan", result: reads[3].result, earlier_reads: reads.slice(0, 3) } as unknown as Parameters<typeof exportedTurn>[0]);
  assert.deepEqual((file.result as { rows: unknown[] }).rows[2], { company: "Nucor", share_of_indicators_backed_by_action_pct: null });
});

test("two values under one name are told apart by their basis, or there is no figure", () => {
  const rows = [fact(2025, 68, { basis: "planned" }), fact(2025, 67, { basis: "previous_plan" }), fact(2024, 60, { basis: "planned" })];
  assert.deepEqual(figureOf("query_facts", { rows })!.rows.map((r) => [r.name, r.value]), [["2024 (planned)", 60], ["2025 (planned)", 68], ["2025 (previous plan)", 67]]);
  assert.equal(figureOf("query_facts", { rows: [fact(2025, 68), fact(2025, 67), fact(2024, 1)] }), null);
});

test("one number without groups reads as a person writes it", () => {
  assert.deepEqual(singleValue({ metric_id: "w", metric_name: "Portfolio weight", unit: "%", value: 99.99999999999999, numerator_count: 40 }), { label: "Portfolio weight", value: "100.00 %" });
  assert.deepEqual(singleValue({ metric_name: "Market value", unit: "EUR", value: 1234567.8 }), { label: "Market value", value: "1,234,568 EUR" });
  assert.equal(singleValue(holdings()), null);
});

test("tables and files show names instead of the ids beside them, and keep ids that have no name", () => {
  const id = "0b0e6f0e-6f3c-4a7e-9d59-0a1b2c3d4e5f";
  assert.deepEqual(plainRows([{ key: id, label: "SAP", value: 1 }]), [{ name: "SAP", value: 1 }]);
  assert.deepEqual(plainRows([{ company_id: id, company_name: "SAP", field_id: "f", field_name: "Scope 1", stored_field_id: "f", value: 1 }]), [{ company_name: "SAP", field_name: "Scope 1", value: 1 }]);
  assert.deepEqual(plainRows([{ company_id: id, value: 1 }]), [{ company_id: id, value: 1 }]);
  assert.deepEqual(plainResult({ groups: [{ key: "k", label: "SAP", value: 1 }], total: 1 }), { groups: [{ name: "SAP", value: 1 }], total: 1 });
});

test("companies compared by one figure are bars, by several a table", () => {
  const columns = [{ key: "Revenue, USD million", unit: "USD million" }];
  const rows = [{ company: "BMW", "Revenue, USD million": 153770 }, { company: "SAP", "Revenue, USD million": 41560 }];
  const f = figureOf("query_companies", { columns, rows, companies_without_value: ["RWE"] })!;
  assert.deepEqual([f.title, f.columns, f.rows[0], f.missing], ["Revenue, USD million", ["Company", "Revenue"], { name: "BMW", value: 153770 }, ["RWE"]]);
  assert.equal(figureOf("query_companies", { columns, rows: rows.slice(0, 1) }), null);
  assert.equal(figureOf("query_companies", { columns: [...columns, { key: "Margin, %", unit: "%" }], rows }), null);
});

test("companies compared by several figures are one table in the order asked, not the list that describes the columns", () => {
  const columns = [{ key: "Revenue, USD million", unit: "USD million" }, { key: "Margin, %", unit: "%" }];
  const rows = [{ rank: 1, sector: "Autos", company: "BMW", company_id: "x", period_end: "2025-12-31", "Margin, %": 20.3292, "Revenue, USD million": 153770.4 }];
  assert.deepEqual(plainResult({ columns, rows, companies_in_scope: 2 }),
    { rows: [{ Company: "BMW", "Revenue, USD million": 153770, "Margin, %": 20.33, "Fiscal year to": "2025-12-31" }] });
});

test("a comparison by sector shows the groups", () => {
  const found = { columns: [{ key: "Revenue, USD million", unit: "USD million" }], rows: [{ company: "BMW", "Revenue, USD million": 5 }, { company: "SAP", "Revenue, USD million": 3 }],
    sorted_by: "Revenue, USD million", grouped_by: "sector", groups: [{ key: "Industrials", companies: 12, median: 1200.4, total: 9000 }] };
  assert.deepEqual(plainResult(found), { rows: [{ Sector: "Industrials", Companies: 12, "Median Revenue, USD million": 1200, "Total Revenue, USD million": 9000 }] });
  assert.equal(figureOf("query_companies", found), null);
});

test("a comparison says how many companies it covers, once", () => {
  const found = { companies_with_value: 28, companies_in_scope: 40, notes: ["1 company left out: no year before.", "Fiscal years differ."] };
  assert.deepEqual(leftOut(found), ["28 of 40 companies have a value and were compared.", "1 company left out: no year before."]);
  assert.deepEqual(leftOut(found, "28 von 40 Firmen haben einen Wert."), ["1 company left out: no year before."]);
  assert.deepEqual(leftOut({ companies_with_value: 40, companies_in_scope: 40 }), []);
});

test("the formula of a key figure is shown unless the text says it", () => {
  const found = { formulas: ["EBITDA margin = EBITDA / Revenue", "EBITDA = Operating income + Depreciation and amortization"] };
  assert.deepEqual(unsaidFormulas(found), ["Formula: EBITDA margin = EBITDA / Revenue; EBITDA = Operating income + Depreciation and amortization."]);
  assert.deepEqual(unsaidFormulas(found, `35.81%. Formula: ${found.formulas.join("; ")}.`), []);
  assert.deepEqual(unsaidFormulas({ formulas: [] }), []);
  assert.deepEqual(unsaidFormulas(null), []);
});

test("a figure counts as said only when the text holds it", () => {
  assert.ok(states("Apple Inc.: Revenue 478,834 USD million.", 478834) && states("Umsatz 478.834 Mio. USD", 478834) && states("It is 20.33%.", 20.329));
  assert.ok(!states("Not read: No company matches \"Zzyzx\".", 478834));
  assert.ok(!states("The figure for fiscal year 2025 is in the table.", 5.2) && states("It is 5.20%.", 5.2) && states("Es sind 85.115,92 Mio. USD", 85115.92));
});

test("the name the person picks replaces the one that can mean several", () => {
  assert.equal(withName("What is Siemens' revenue?", "Siemens", "SIEMENS ENERGY"), "What is SIEMENS ENERGY's revenue?");
  assert.equal(withName("Compare merck and Pfizer", "Merck", "MERCK & CO INC"), "Compare MERCK & CO INC and Pfizer");
  const both = withName("Compare the revenue of Siemens Energy and Siemens", "Siemens Energy", "SIEMENS ENERGY N AG");
  assert.equal(withName(both, "Siemens", "SIEMENS N AG"), "Compare the revenue of SIEMENS ENERGY N AG and SIEMENS N AG");
  assert.equal(withName("Its revenue?", "Tata", "TATA STEEL"), "Its revenue? (TATA STEEL)");
});

test("a passage of an annual report is a source with the filing's words and its page at SEC", () => {
  const row = { company_id: "c", company_name: "Microsoft Corp.", section: "risk_factors", text: "We face competition.", form: "10-K", filed_at: "2026-07-29", url: "https://www.sec.gov/a.htm" };
  const [source] = sourcesOf([{ capability: "read_annual_report", result: { rows: [row], notes: [] } }]);
  assert.deepEqual([source.title, source.detail, source.quote, source.rawUrl], ["Microsoft Corp., risk factors", "10-K of 29 July 2026", "We face competition.", "https://www.sec.gov/a.htm"]);
});

test("a list of filings has readable columns", () => {
  const row = { company_id: "c", company_name: "Intel", kind: "event", form: "8-K", filed_at: "2026-10-29", period: "2026-10-29", about: "results", url: "https://www.sec.gov/b.htm" };
  const [source] = sourcesOf([{ capability: "list_filings", result: { rows: [row], notes: [] } }]);
  assert.equal(source.title, "SEC filings");
  assert.deepEqual(source.rows, [{ Company: "Intel", Filing: "8-K", Filed: "2026-10-29", "What it reports": "results", Period: "2026-10-29" }]);
});

test("a company analysis shows one line for each source it read, with the time of all its reads, and who has to decide", () => {
  const reads = [{ capability: "query_companies", result: {} }, { capability: "query_companies", result: {} }];
  const turn = { route: "assignment", status: "done", capability: "query_votes", result: { rows: [{ votes: 58 }] }, earlier_reads: reads, narrative: "Text.",
    steps: [1, 2, 3].map((seconds) => ({ kind: "read", seconds })), assignment: { state: "to_approve" } } as unknown as Parameters<typeof stepsOf>[0];
  const steps = stepsOf(turn).map((s) => [s.text, s.seconds, s.detail]);
  assert.deepEqual(steps.filter(([text]) => text !== "Checked the figures against the data"),
    [["Compared the companies", 3, undefined], ["Read the votes", 3, undefined], ["Waits for approval", undefined, "In the Inbox"]]);
});
