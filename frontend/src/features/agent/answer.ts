// What an answer of Agent ARP shows besides its text: the figure, the steps and the sources, read from the stored turn.
import { companyTable, cleanQuestion, plainRows } from "../../lib/turnExport";
import { pressedText, resultTable } from "../../lib/agent";
import { factCitation } from "../../lib/transitionWorkbench";
import type { DryRunStep } from "../../lib/plans";
import type { AgentTurn, EarlierRead, Exploration } from "../../types";

type Row = Record<string, unknown>;
const isRow = (v: unknown): v is Row => typeof v === "object" && v !== null && !Array.isArray(v);
const rowsOf = (v: unknown): Row[] => (Array.isArray(v) ? v.filter(isRow) : []);
const text = (v: unknown): string | null => (typeof v === "string" && v.trim() ? v : null);
const words = (key: string): string => key.replace(/^query_/, "").replace(/_/g, " ");
const sentence = (s: string): string => s.charAt(0).toUpperCase() + s.slice(1);

/** `annual_report` reads `annual report`, `Showcase_companies.json` reads `Showcase companies`; a text of more than one word stays as it is. */
const plainValue = (v: unknown): string => (typeof v === "string" && !/\s/.test(v) ? words(v.replace(/\.(json|csv|xlsx|pdf|html?)$/, "")) : String(v));

export { cleanQuestion };

/** `2026-11-02` reads `2 November 2026`; anything else as it is. */
export function longDate(iso: string): string {
  const d = /^\d{4}-\d{2}-\d{2}/.test(iso) ? new Date(`${iso.slice(0, 10)}T00:00:00Z`) : null;
  return d && !Number.isNaN(d.getTime()) ? d.toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" }) : iso;
}

/** The typed reads of a turn, oldest first. */
export const readsOf = (t: Pick<AgentTurn, "route" | "capability" | "result" | "earlier_reads">): EarlierRead[] =>
  [...(t.earlier_reads ?? []), ...((t.route === "read" || t.route === "assignment") && t.result != null ? [{ capability: t.capability ?? "read", result: t.result }] : [])];

// ---- The figure

/** One series of named values: what the bars and the two-column table draw. */
export type Figure = { title: string; unit: string; columns: [string, string]; rows: { name: string; value: number }[]; missing?: string[];
  /** The read took only values of this standing, so a missing one may exist and wait for review. */
  only?: "reviewed" | "published" | "comparable" };

/** Who was asked for and has no value, in words: a bar that is not there says nothing. */
export function missingText(names: string[] = [], only?: Figure["only"]): string | null {
  if (names.length === 0) return null;
  const shown = names.length > 5 ? `${names.slice(0, 5).join(", ")} and ${names.length - 5} more` : names.join(", ");
  return `ARP found no ${only ? `${only} ` : ""}value for ${shown}.`;
}

/** Thousands separated; two decimals only where they say something, so not from a thousand up. */
export const figureNumber = (n: number): string => {
  const digits = Number.isInteger(n) || Math.abs(n) >= 1000 ? 0 : 2;
  return n.toLocaleString("en-US", { maximumFractionDigits: digits, minimumFractionDigits: digits });
};
export const figureValue = (n: number, unit: string): string => (unit === "%" ? `${figureNumber(n)} %` : figureNumber(n));

/** Bars compare lengths from zero, so a series with a negative value is shown as a table only. */
export const hasChart = (f: Figure): boolean => f.rows.every((r) => r.value >= 0) && f.rows.some((r) => r.value > 0);

/** `DAX (public ETF holdings, 2026-11-02)` reads `DAX`: the date stands in the steps and the sources. */
const portfolioName = (name: string): string => name.replace(/\s*\([^)]*\)$/, "") || name;

function holdingsFigure(found: Row): Figure | null {
  const groups = rowsOf(found.groups);
  if (groups.length < 2) return null;
  const name = (g: Row) => text(g.label) ?? String(g.key);
  const rows = groups.flatMap((g) => (typeof g.value === "number" ? [{ name: name(g), value: g.value }] : []));
  if (rows.length < 2) return null;
  rows.sort((a, b) => b.value - a.value);
  const metric = text(found.metric_name) ?? sentence(words(String(found.metric_id ?? "value")));
  const unit = text(found.unit) ?? "";
  const portfolios = Array.isArray(found.portfolio_names) ? found.portfolio_names.map(String) : [];
  return { title: [`${metric}${portfolios.length === 1 ? `, ${portfolioName(portfolios[0])}` : ""}`, unit].filter(Boolean).join(", "), unit,
    columns: ["Name", metric], rows, missing: groups.filter((g) => typeof g.value !== "number").map(name) };
}

const ONLY: Record<string, Figure["only"]> = { accepted: "reviewed", published: "published" };

/** Facts of one field and one unit, over years, over companies, or both. */
function factsFigure(found: Row): Figure | null {
  const facts = rowsOf(found.rows).filter((r) => typeof r.value === "number");
  const first = facts[0];
  if (!first || new Set(facts.map((r) => r.field_id)).size > 1) return null;
  const oneUnit = new Set(facts.map((r) => r.unit)).size === 1;
  if (!oneUnit && !(facts.every((r) => typeof r.canonical_value === "number") && new Set(facts.map((r) => r.canonical_unit)).size === 1)) return null;
  const unit = text(oneUnit ? first.unit : first.canonical_unit) ?? "";
  const year = (r: Row) => (text(r.period_end) ?? "").slice(0, 4);
  const company = (r: Row) => text(r.company_name) ?? "Company";
  const companies = new Set(facts.map(company)).size;
  const years = new Set(facts.map(year)).size;
  const value = (r: Row) => (oneUnit ? r.value : r.canonical_value) as number;
  const short = (r: Row) => (companies === 1 ? year(r) : years === 1 ? company(r) : `${company(r)} ${year(r)}`);
  const mixed = facts.some((r) => facts.some((o) => short(o) === short(r) && value(o) !== value(r))); // a plan and its previous version, say
  const name = (r: Row) => (mixed && text(r.basis) ? `${short(r)} (${words(String(r.basis))})` : short(r));
  const rows = new Map<string, number>(); // one bar per name
  for (const r of facts) {
    if (rows.has(name(r)) && rows.get(name(r)) !== value(r)) return null; // two values under one name: the table shows both
    if (name(r)) rows.set(name(r), value(r));
  }
  const missing = Array.isArray(found.companies_without_value) ? found.companies_without_value.map(String) : [];
  if (rows.size < (missing.length > 0 ? 1 : 2)) return null; // a single value is a figure only when it has to say who is missing
  const list = [...rows].map(([n, value]) => ({ name: n, value }));
  if (companies === 1) list.sort((a, b) => a.name.localeCompare(b.name));
  const field = text(first.field_name) ?? sentence(words(String(first.field_id)));
  return { title: [companies === 1 ? `${company(first)}: ${field}` : field, unit].filter(Boolean).join(", "), unit,
    columns: [companies === 1 ? "Year" : "Company", field], rows: list,
    missing, only: ONLY[String(isRow(found.provenance) ? found.provenance.trust_floor : "")] };
}

/** Companies compared by one figure; several figures side by side stay a table. */
function companiesFigure(found: Row): Figure | null {
  const columns = rowsOf(found.columns);
  const key = String(columns[0]?.key);
  const rows = rowsOf(found.rows).flatMap((r) => (typeof r[key] === "number" ? [{ name: text(r.company) ?? "Company", value: r[key] }] : []));
  if (columns.length !== 1 || rows.length < 2 || rowsOf(found.groups).length > 0) return null;
  const unit = text(columns[0].unit) ?? "";
  return { title: key, unit, columns: ["Company", unit ? key.replace(`, ${unit}`, "") : key], rows,
    missing: Array.isArray(found.companies_without_value) ? found.companies_without_value.map(String) : [], only: "comparable" };
}

/** What a comparison does not cover: the companies without a value, unless the text says it, and what the read left out, in its own words. */
export function leftOut(result: unknown, narrative = ""): string[] {
  if (!isRow(result)) return [];
  const [withValue, all] = [Number(result.companies_with_value), Number(result.companies_in_scope)];
  const covered = withValue < all && !new RegExp(`\\b${withValue} (of|von) ${all}\\b`).test(narrative) ? [`${withValue} of ${all} companies have a value and were compared.`] : [];
  return [...covered, ...(Array.isArray(result.notes) ? result.notes.map(String) : []).filter((n) => /left out/.test(n))];
}

/** How ARP works out the key figures of a comparison, unless the text says it. */
export function unsaidFormulas(result: unknown, narrative = ""): string[] {
  const formulas = isRow(result) && Array.isArray(result.formulas) ? result.formulas.map(String).filter((f) => !narrative.includes(f)) : [];
  return formulas.length > 0 ? [`Formula: ${formulas.join("; ")}.`] : [];
}

/** Whether a text states a value, in English or German notation. */
export function states(narrative: string, value: unknown): boolean {
  if (typeof value !== "number") return false;
  const size = Math.abs(value);
  return (narrative.match(/\d+(?:[.,]\d+)*/g) ?? []).some((said) => {
    if (size < 1000) return Number(said.replace(",", ".")) === Number(size.toFixed(2));
    const whole = Number(said.replace(/[.,]\d{1,2}$/, "").replace(/[.,]/g, ""));
    return whole === Math.round(size) || whole === Math.trunc(size);
  });
}

/** The result of a calculation: a list with one text column and one number column. */
function listFigure(result: unknown): Figure | null {
  const table = resultTable(result);
  if (!table || table.rows.length < 2) return null;
  const all = (i: number, type: string) => table.rows.every((r) => typeof r[i] === type);
  const numbers = table.columns.flatMap((_, i) => (all(i, "number") ? [i] : []));
  const names = table.columns.flatMap((_, i) => (all(i, "string") ? [i] : []));
  if (numbers.length !== 1 || names.length !== 1) return null;
  const unit = /pct|percent|share|weight/i.test(table.columns[numbers[0]]) ? "%" : "";
  const value = sentence(words(table.columns[numbers[0]]).replace(/ ?\b(pct|percent)\b/i, ""));
  return { title: [value, unit].filter(Boolean).join(", "), unit, columns: [sentence(words(table.columns[names[0]])), value],
    rows: table.rows.map((r) => ({ name: String(r[names[0]]), value: Number(r[numbers[0]]) })) };
}

/** The figure of one read, or of a calculation's result when `capability` is null; null when it is no single series. */
export function figureOf(capability: string | null, result: unknown): Figure | null {
  if (capability === null) return listFigure(result);
  const found = isRow(result) ? result : {};
  if (capability === "query_companies") return companiesFigure(found);
  return Array.isArray(found.groups) ? holdingsFigure(found) : capability === "query_facts" ? factsFigure(found) : null;
}

const PLAN_READ = "query_transition_plan";

/** The company a read found no assessment for. That read returns only this sentence (backend `newest_transition_plan`). */
const withoutAssessment = (result: unknown): string | null =>
  /^No completed transition plan assessment includes (.+)\.$/.exec((isRow(result) && text(result.answer_text)) || "")?.[1] ?? null;

/** Transition plan assessments of several companies, side by side: the share of disclosed indicators that is backed by action. */
function comparisonFigure(reads: EarlierRead[]): Figure | null {
  const shares = new Map(reads.filter((r) => r.capability === PLAN_READ).flatMap((r) => {
    const { company, figures } = planOf(r.result);
    return company ? [[company, figures.walk_share_pct] as const] : [];
  }));
  const named = [...shares.keys()].map((n) => n.toLowerCase());
  for (const r of reads) {
    const asked = r.capability === PLAN_READ ? withoutAssessment(r.result) : null;
    if (asked && !named.some((n) => n.includes(asked.toLowerCase()))) shares.set(asked, null); // not when a second try found it
  }
  const rows = [...shares].flatMap(([name, value]) => (typeof value === "number" ? [{ name, value }] : []));
  if (rows.length < 2) return null;
  return { title: "Share of indicators backed by action, %", unit: "%", columns: ["Company", "Share"], rows,
    missing: [...shares].flatMap(([name, value]) => (typeof value === "number" ? [] : [name])) };
}

/** The figure of each read, null where it has none. A comparison of assessments stands at the last of them. */
export function figuresOf(reads: EarlierRead[]): (Figure | null)[] {
  const comparison = comparisonFigure(reads);
  const last = reads.findLastIndex((r) => r.capability === PLAN_READ);
  return reads.map((r, i) => (comparison && i === last ? comparison : figureOf(r.capability, r.result)));
}

/** The one number of a read without groups, with its name: a portfolio's total, say. */
export function singleValue(result: unknown): { label: string; value: string } | null {
  if (!isRow(result) || typeof result.value !== "number" || !text(result.metric_name) || rowsOf(result.groups).length > 0) return null;
  const unit = text(result.unit) ?? "";
  return { label: String(result.metric_name), value: unit === "%" ? figureValue(result.value, "%") : [figureNumber(result.value), unit].filter(Boolean).join(" ") };
}

/** The turn as its files show it: a comparison is one table of all companies, not the last company's assessment. */
export function exportedTurn(t: AgentTurn): AgentTurn {
  const comparison = comparisonFigure(readsOf(t));
  if (!comparison) return t;
  return { ...t, earlier_reads: (t.earlier_reads ?? []).filter((r) => r.capability !== PLAN_READ),
    result: { rows: [...comparison.rows, ...(comparison.missing ?? []).map((name) => ({ name, value: null }))]
      .map((r) => ({ company: r.name, share_of_indicators_backed_by_action_pct: r.value })) } as AgentTurn["result"] };
}

// ---- Sources

/** One source of an answer: a cited page of a document (`page`, `quote`), notes (`text`), or stored data (`figure` when it is one series, `rows`). */
export type Source = { key: string; title: string; detail: string; quote?: string; text?: string; page?: number; rawUrl?: string; figure?: Figure; rows?: Row[] };

const DATA_SOURCE: Record<string, string> = {
  query_votes: "Votes", query_stewardship: "Engagements", query_stewardship_policy: "Stewardship policy", query_stewardship_brief: "Stewardship record",
  query_voice_ledger: "Engagement results", query_themes: "Themes", query_theme_graph: "Theme graph", query_operations: "Runs and reviews",
  query_transition_plan: "Transition plan assessments", aggregate_holdings: "Holdings", query_facts: "Company data", query_companies: "Company data", driver_impact: "Theme drivers",
  search_sections: "Reports and filings", read_annual_report: "Annual reports", list_filings: "SEC filings", valuation_figures: "Company data", value_company: "Valuation model", query_company_graph: "Company graph",
};
export const dataSourceName = (capability: string): string => DATA_SOURCE[capability] ?? sentence(words(capability));

export const dataRows = (result: Row): Row[] => {
  const found = companyTable(result);
  const key = Object.keys(found).find((k) => rowsOf(found[k]).length > 0);
  return key ? plainRows(rowsOf(found[key])) : [];
};

/** ARP files every annual report under the SEC form's name. */
const docType = (type: string): string => (/^(10-K|20-F|40-F)$/i.test(type) ? "Annual report" : sentence(words(type)));

function citedPages(found: Row): Source[] {
  return rowsOf(found.rows).flatMap((r) => rowsOf(r.citations)).flatMap((c) => {
    if (typeof c.page !== "number") return [];
    const title = plainValue(text(c.title) ?? "Document");
    const quote = text(c.quote) ?? undefined;
    const citation = factCitation(c as unknown as Parameters<typeof factCitation>[0]);
    return [{ key: `${String(c.doc_id)}:${c.page}`, title: `${title}, page ${c.page}`, detail: docType(text(c.doc_type) ?? "document"), quote, page: c.page, rawUrl: citation?.url ?? undefined }];
  });
}

function dataSource(read: EarlierRead): Source {
  const found = isRow(read.result) ? read.result : {};
  const provenance = isRow(found.provenance) ? found.provenance : {};
  const portfolios = Array.isArray(found.portfolio_names) ? found.portfolio_names.map((n) => portfolioName(String(n))) : [];
  const title = portfolios.length > 0 ? portfolios.join(", ") : dataSourceName(read.capability);
  const asOf = text(provenance.as_of);
  const rows = dataRows(found);
  const detail = [read.capability === "aggregate_holdings" ? "Holdings" : "Stored data", asOf ? `of ${longDate(asOf)}` : ""].filter(Boolean).join(" ");
  return { key: `${read.capability}:${title}`, title, detail, rows, figure: figureOf(read.capability, read.result) ?? undefined };
}

/** The passages of an annual report, each with the filing's own words and its page at SEC. */
const reportPassages = (found: Row): Source[] => rowsOf(found.rows).map((r, i) => ({
  key: `${String(r.url)}:${i}`, title: `${plainValue(String(r.company_name))}, ${words(String(r.section))}`, detail: `${String(r.form)} of ${longDate(String(r.filed_at))}`,
  quote: String(r.text), rawUrl: String(r.url),
}));

const planOf = (result: unknown) => {
  const found = isRow(result) ? result : {};
  return { company: text(found.company), date: text(found.run_date), figures: isRow(found.figures) ? found.figures : {} };
};

/** The assessments an answer read, as one source: their comparison, or the figures of the only one. */
function assessments(reads: EarlierRead[]): Source {
  const plans = reads.map((r) => planOf(r.result));
  const about = [...new Set(plans.flatMap((p) => p.company ?? [])), ...new Set(plans.flatMap((p) => (p.date ? longDate(p.date) : [])))];
  const rows = plans.flatMap((p) => Object.entries(p.figures).map(([k, v]) => ({ ...(plans.length > 1 ? { company: p.company } : {}), figure: sentence(words(k).replace(/ pct$/, ", %")), value: v })));
  return { key: PLAN_READ, title: DATA_SOURCE[PLAN_READ], detail: about.join(", ") || "Stored data", rows, figure: comparisonFigure(reads) ?? undefined };
}

/** The sources of an answer in the order it read them: the cited pages of a read, else the stored data it read. */
export function sourcesOf(reads: EarlierRead[], exploration?: Pick<Exploration, "tool_calls"> | null): Source[] {
  const plans = reads.filter((r) => r.capability === PLAN_READ);
  const read = reads.flatMap((r) => {
    if (r.capability === PLAN_READ) return r === plans[0] ? [assessments(plans)] : [];
    const pages = r.capability === "read_annual_report" ? reportPassages(isRow(r.result) ? r.result : {}) : citedPages(isRow(r.result) ? r.result : {});
    return pages.length > 0 ? pages : [dataSource(r)];
  });
  const called = (exploration?.tool_calls ?? []).map((c) => ({ key: `call:${c.capability_id}`, title: dataSourceName(c.capability_id), detail: "Stored data" }));
  return [...new Map([...read, ...called].map((s) => [s.key, s])).values()];
}

// ---- Steps

export type StepMark = "ok" | "wait" | "run" | "idle" | "flag";
export type Step = { mark: StepMark; text: string; detail?: string; seconds?: number | null };

const STEP_TEXT: Record<string, string> = {
  aggregate_holdings: "Read the holdings", query_facts: "Read the company values", query_companies: "Compared the companies", query_votes: "Read the votes", query_stewardship: "Read the engagements",
  query_stewardship_policy: "Read the stewardship policy", query_stewardship_brief: "Read the stewardship record", query_voice_ledger: "Read the engagement results",
  query_themes: "Read the themes", query_theme_graph: "Read the theme graph", query_operations: "Read the runs and reviews",
  query_transition_plan: "Read the transition plan assessment", search_sections: "Searched the reports", read_annual_report: "Read the annual reports", list_filings: "Read the list of SEC filings", resolve_entities: "Found the companies",
  describe_ontology: "Looked up what ARP stores", search_metrics: "Looked up the metric", ontology_context: "Looked up what ARP stores", driver_impact: "Read the theme drivers",
  valuation_figures: "Read the company values", value_company: "Calculated the company value", query_company_graph: "Read the group and board",
};
const stepText = (capability: string): string => STEP_TEXT[capability] ?? `Read ${words(capability)}`;

const readText = (r: EarlierRead): string => {
  const company = r.capability === PLAN_READ && planOf(r.result).company;
  return company ? `Read the ${company} assessment` : stepText(r.capability);
};

/** What a read covered, for the line under its step: the companies or portfolios it names, else its date. */
function readDetail(result: unknown): string | undefined {
  const found = isRow(result) ? result : {};
  const names = Array.isArray(found.portfolio_names) ? found.portfolio_names.map((n) => portfolioName(String(n))) : [...new Set(rowsOf(found.rows).flatMap((r) => text(r.company_name) ?? text(r.company) ?? []))];
  const asOf = text(isRow(found.provenance) ? found.provenance.as_of : null) ?? planOf(result).date;
  const shown = names.length > 3 ? `${names.slice(0, 3).join(", ")} and ${names.length - 3} more` : names.join(", ");
  return [shown, asOf && longDate(asOf)].filter(Boolean).join(", ") || undefined;
}

/** The steps of a stored turn: what it read, whether its figures were checked, and what the person still has to decide. */
export function stepsOf(t: AgentTurn, exploration?: Exploration | null): Step[] {
  const reads = readsOf(t);
  const timed = (t.steps ?? []).filter((s) => s.kind === "read");
  const all: Step[] = reads.map((r, i) => ({ mark: "ok", text: readText(r), detail: readDetail(r.result), seconds: timed[i]?.seconds }));
  const read = t.route === "assignment" ? oncePerStep(all) : all;
  if (t.status === "running") return [...read, { mark: "run", text: t.route === "plan" ? "Draft the plan" : t.route === "assignment" ? "Write the company analysis" : "Write and run the calculation" }];
  if (t.status === "failed" && t.choice) return [...read, { mark: "wait", text: "Your choice", detail: `“${t.choice.typed}” can mean several` }];
  if (t.status === "failed") {
    return [...read, ...(exploration ? explorationSteps(exploration) : []),
      t.error === "stopped" ? { mark: "idle", text: "Stopped by you" } : { mark: "flag", text: "No answer", detail: "The question is kept" }];
  }
  if (t.route === "plan") return [{ mark: "ok", text: "Drafted a research plan" }, { mark: "wait", text: "Your approval", detail: "Nothing has run yet" }];
  if (t.route === "act") return proposalSteps(t.proposal);
  if (t.route === "documents") return [{ mark: "ok", text: "Handed the question to the Research Desk" }];
  if (t.route === "code") return exploration ? explorationSteps(exploration) : [{ mark: "ok", text: "Wrote and ran the calculation" }];
  return [...read, ...figureCheck(t.narrative, t.narrative_unverified ?? []), ...(t.assignment ? [ASSIGNMENT_STEP[t.assignment.state]] : [])];
}

/** A company analysis reads the same source several times: one line for each source, with the time of all its reads. */
function oncePerStep(steps: Step[]): Step[] {
  const seen = new Map<string, Step>();
  for (const s of steps) {
    const key = `${s.text}|${s.detail ?? ""}`;
    const first = seen.get(key);
    seen.set(key, first ? { ...first, seconds: (first.seconds ?? 0) + (s.seconds ?? 0) } : s);
  }
  return [...seen.values()];
}

const ASSIGNMENT_STEP: Record<NonNullable<AgentTurn["assignment"]>["state"], Step> = {
  to_approve: { mark: "wait", text: "Waits for approval", detail: "In the Inbox" }, approved: { mark: "ok", text: "Approved" }, sent_back: { mark: "flag", text: "Sent back" },
};

const PROPOSAL_STEP: Record<string, Step> = {
  PENDING_APPROVAL: { mark: "wait", text: "Waits for approval", detail: "In the Inbox" }, REJECTED: { mark: "flag", text: "Rejected" },
  FAILED: { mark: "flag", text: "Approved, but not carried out" }, EXECUTED: { mark: "ok", text: "Approved and written" }, APPROVED: { mark: "ok", text: "Approved" },
};
const proposalSteps = (p: AgentTurn["proposal"]): Step[] => {
  if (p?.kind === "suggestion" || p?.kind === "run" || p?.kind === "new_field") {
    const prepared = p.kind === "run" ? "Prepared a run" : "Prepared a suggestion";
    const pressed = pressedText(p);
    return pressed ? [{ mark: "ok", text: prepared }, { mark: "ok", text: pressed }] : [{ mark: "ok", text: prepared, detail: p.kind === "run" ? "Nothing has started yet" : "Nothing is saved yet" }];
  }
  return [{ mark: "ok", text: "Prepared the change" }, p?.state ? PROPOSAL_STEP[p.state] : { mark: "wait", text: "Your confirmation", detail: "Nothing is changed yet" }];
};

function figureCheck(narrative: string | null | undefined, unverified: number[]): Step[] {
  if (!narrative?.trim() && unverified.length === 0) return [];
  return unverified.length === 0 ? [{ mark: "ok", text: "Checked the figures against the data" }]
    : [{ mark: "flag", text: "Some figures were not found in the data", detail: unverified.join(", ") }];
}

/** The question with the name the person picked in place of the one that can mean several. */
export function withName(question: string, typed: string, name: string): string {
  const word = typed.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const places = [...question.matchAll(new RegExp(`(?<![\\p{L}\\p{N}])${word}(?![\\p{L}\\p{N}])`, "giu"))].map((m) => m.index);
  const alone = (i: number) => !/^ [\p{Lu}\d]/u.test(question.slice(i + typed.length)); // not the start of "SIEMENS ENERGY N AG"
  const asTyped = (i: number) => question.startsWith(typed, i);
  const at = places.find((i) => alone(i) && asTyped(i)) ?? places.find(alone) ?? places.find(asTyped) ?? places[0] ?? -1;
  if (at < 0) return `${question} (${name})`;
  const rest = question.slice(at + typed.length);
  return question.slice(0, at) + name + (/^['’](?=\s)/.test(rest) ? `'s${rest.slice(1)}` : rest); // "Siemens' revenue"
}

/** A person threw the result away. A calculation that hit the turn, cost or call limit is `stopped` too, with the limit as its error. */
export const isDiscarded = (e: Pick<Exploration, "status" | "error">) => e.status === "stopped" && !!e.error?.startsWith("Discarded by");

/** The steps of a calculation: the data its code read, the run, and the person's decision on the result. */
export function explorationSteps(e: Exploration): Step[] {
  const calls = [...new Map(e.tool_calls.map((c) => [c.capability_id, c])).values()].map((c): Step => ({ mark: "ok", text: stepText(c.capability_id) }));
  if (isDiscarded(e)) return [...calls, { mark: "ok", text: "Wrote and ran the calculation" }, { mark: "flag", text: "You discarded the result" }];
  if (e.status === "stopped") return [...calls, { mark: "flag", text: "ARP stopped the calculation", detail: e.error ?? undefined }];
  if (e.status !== "done") return [...calls, { mark: "flag", text: e.status === "timeout" ? "The calculation took too long" : "The calculation failed" }];
  return [...calls, { mark: "ok", text: "Wrote and ran the calculation" },
    e.accepted_at ? { mark: "ok", text: `Accepted by ${e.accepted_by}` } : { mark: "wait", text: "Your review" }];
}

// ---- Plan steps in plain words

const PLAN_STEP: Record<string, string> = {
  universe_build: "Choose the companies", identity_resolution: "Match the company names", document_discovery: "Find the documents",
  extraction: "Extract the values", xbrl_facts: "Read the filed figures", report_render: "Write the report",
};
export const planStepText = (kind: string): string => PLAN_STEP[kind] ?? sentence(words(kind));

const FROM_STEP = /^<from step \d+>$/; // the API writes a reference to an earlier step so
const MAX_ITEMS = 20;
/** The steps that work on an Argus project (spec task-files). */
export const PROJECT_STEPS: ReadonlySet<string> = new Set(["read_reports", "list_gaps"]);
const SCOPE: Record<string, string> = { all: "all companies again", failed: "only failed companies" };

/** A step's settings as one line, for the person who approves them. Only what comes from an earlier step is left out: the plan says so once.
 * `names` has the names of schemas and themes by id. */
export function planStepDetail(step: Pick<DryRunStep, "params"> & Partial<DryRunStep>, names: Record<string, string> = {}): string {
  if (PROJECT_STEPS.has(step.kind ?? "")) {
    const { project_id, scope, year } = step.params;
    return [names[String(project_id)] ?? project_id, SCOPE[String(scope)], year].filter(Boolean).join(", ");
  }
  const shown = (v: unknown, isId: boolean): string => (typeof v === "string" ? names[v] ?? (isId ? v : plainValue(v)) : typeof v === "object" ? JSON.stringify(v) : String(v));
  const parts = Object.entries(step.params).flatMap(([k, v]) => {
    const list = (Array.isArray(v) ? v : [v]).filter((x) => x !== null && x !== undefined && x !== "" && !(typeof x === "string" && FROM_STEP.test(x)));
    if (list.length === 0) return [];
    const label = sentence(words(k.replace(/_ids?$/, "")).replace(/^doc /, "document ").replace(/^taxonomy$/, "theme"));
    const more = list.length > MAX_ITEMS ? ` and ${list.length - MAX_ITEMS} more` : "";
    return [`${label}: ${list.slice(0, MAX_ITEMS).map((v) => shown(v, /_ids?$/.test(k))).join(", ")}${more}`.replace(/\.$/, "")];
  });
  return parts.join(". ");
}
