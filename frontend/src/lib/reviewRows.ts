import { decodeEntities } from "./entities";
import { fieldTitle } from "./fieldNames";
import { valueLabel } from "./fieldValue";
import type { EvidenceSpan, ExtractedField, ItemContext, ReviewItem, ReviewItemKind } from "../types";
import { ITEM_KIND_LABEL, type Me } from "./reviewKeys";
import { reasonSentence } from "./routeReasons";
import { GAP } from "./gap.ts";

/** Kinds that need more than approve or reject: they are decided in Needs you, so a panel only links there. */
export const OPEN_ONLY: ReviewItemKind[] = ["conflict", "identity", "security", "barrier_cell", "no_documents", "quarantined_document"];

/** What a row says while it waits for the second person. */
export const WAITING = "Waiting for a second reviewer";

export interface ReviewRow {
  /** `<run id>/<item key>`: unique across runs. */
  key: string;
  item: ReviewItem;
  company: string;
  field: string;
  period: string;
  value: string;
  confidence: string;
  verifier: "agrees" | "disagrees" | "failed" | "—";
  reason: string;
  /** What the critical review says is wrong with the value, with page and quote; null when it has no doubt. */
  finding: string | null;
}

/** The item's reason codes, from the payload the extraction wrote. */
const reasonCodes = (item: ReviewItem): string[] => {
  const codes = item.payload.reason_codes;
  return Array.isArray(codes) ? codes.map(String) : [];
};

/** A period end as the table shows it: `2025-12-31` is `FY25`. */
const periodLabel = (end: unknown) => (typeof end === "string" && /^\d{4}/.test(end) ? `FY${end.slice(2, 4)}` : "—");

/** The chip of the values the critical review doubts. */
export const CRITICAL_REVIEW = "Critical review";

const findingOf = (field: Partial<ExtractedField>): string | null =>
  field.checks?.find((c) => c.check_id === "critical_review" && c.outcome === "fail")?.detail.replace(/^Critical review: /, "") ?? null;

/** One table line of a review item. */
export function reviewRow(item: ReviewItem): ReviewRow {
  const p = item.payload;
  const field = (p.field ?? {}) as Partial<ExtractedField>;
  const codes = reasonCodes(item);
  const finding = findingOf(field);
  const verifier = codes.includes("extraction_failed") ? "failed" : codes.includes("verifier_disagrees") ? "disagrees" : typeof field.verifier_confidence === "number" ? "agrees" : "—";
  const value = valueLabel({ ...field, currency: item.currency } as Pick<ExtractedField, "value" | "value_state" | "unit" | "not_found_reason">);
  return {
    key: `${item.run_id}/${item.item_key}`,
    item,
    company: typeof p.name === "string" ? p.name : "—",
    field: field.field_name ? fieldTitle(field.field_name) : typeof p.field_id === "string" ? p.field_id : item.kind,
    period: periodLabel(p.period_end),
    value,
    confidence: typeof field.confidence === "number" ? field.confidence.toFixed(2) : "—",
    verifier,
    finding,
    reason: finding ? "The critical review doubts this value" : codes[0] ? reasonSentence(codes[0]).replace(/\.$/, "") : item.kind === "value" ? "Waits for a person" : item.kind,
  };
}

/** The one chip a row stands under: what was just decided, a second person's turn, a doubt of the critical review, a failed or disputed verifier check, else the
 * reason the app words today (an item that is not a value has no reason, so its kind). Chips of every row add up to `All`. */
export function reasonChip(r: ReviewRow, decided: boolean): string {
  if (decided) return "Decided";
  if (r.reason === WAITING) return WAITING;
  if (r.finding) return CRITICAL_REVIEW;
  if (r.verifier === "failed") return "Failed";
  if (r.verifier === "disagrees") return "Verifier disagrees";
  return r.reason === r.item.kind ? ITEM_KIND_LABEL[r.item.kind] : r.reason;
}

/** Where a row is listed: under its company, a list field's object (`Annual incentive · Nucor Corp`) under its own name; one group per run. */
export function groupOf(r: ReviewRow): { key: string; title: string } {
  const object = (r.item.payload.field as { object_name?: string | null } | undefined)?.object_name;
  const title = object ? `${object}${GAP}${r.company}` : r.company;
  return { key: `${r.item.run_id}|${title}`, title };
}

/** The rows with each group together, groups and rows in the order they came. */
export function grouped(rows: ReviewRow[]): ReviewRow[] {
  const groups = new Map<string, ReviewRow[]>();
  for (const r of rows) {
    const { key } = groupOf(r);
    const group = groups.get(key);
    if (group) group.push(r);
    else groups.set(key, [r]);
  }
  return [...groups.values()].flat();
}

/** Approved once by the signed-in person: the second decision has to come from someone else, unless they approve their own work. */
export const waitsForSecond = (i: ReviewItem, me: Me | null) => !me?.approves_own && i.state === "first_done" && !!i.decision?.mine;

const DECIDED = { approve: "You approved it", correct: "You changed it", reject: "You rejected it", escalate: "You escalated it" };
/** `at`: the stored time of the decision, which Undo names. */
export type DecidedAs = { decision: keyof typeof DECIDED; state: ReviewItem["state"]; at?: string | null };
/** What the table says of an item its viewer just decided, and whether somebody else still has to confirm it. */
export const decidedText = ({ decision, state }: DecidedAs) => `${DECIDED[decision]}${state === "first_done" ? ", a second person confirms" : state === "disagreed" ? ", the reviewers disagree" : ""}`;

const VERB: Record<string, string> = { approve: "Approved", correct: "Changed", edit: "Changed", reject: "Rejected", escalate: "Escalated" };
const ending = (states: ReviewItem["state"][]) => (states.includes("first_done") ? ", a second person confirms" : states.includes("disagreed") ? ", the reviewers disagree" : "");

/** The line above the table after one decision: `Approved: Acme, Scope 1.`, with the ending of a value that still needs somebody. */
export const decidedLine = (decision: string | undefined, company: string, field: string, state?: ReviewItem["state"]): string =>
  `${(decision && VERB[decision]) ?? "Decided"}: ${company}, ${field}${ending(state ? [state] : [])}.`;

/** The line after several values were approved at once: `Approved 3 values.` */
export const approvedLine = (decided: DecidedAs[]): string => `Approved ${decided.length} value${decided.length === 1 ? "" : "s"}${ending(decided.map((d) => d.state))}.`;

/** The panel head of a value: `<company> · <field>` over `<period> · <value> · <reason>`. */
export const valueHead = (r: ReviewRow) => ({ title: `${r.company}, ${r.field}`, detail: `${r.period === "—" ? "" : `${r.period}, `}${r.value}, ${r.reason}` });

/** One line of the Passages list: a quoted passage with the page, chunk and score its citation gave. */
export interface PassageLine { page: number | null; chunk: string | null; score: number | null; evidence: EvidenceSpan }

/** What the critical review cites against the value comes first. */
export function passageLines(ctx: ItemContext): PassageLine[] {
  const citations = ctx.value?.citations ?? [];
  const evidence = ctx.evidence ?? [];
  return [...evidence.filter((e) => e.doubt), ...evidence.filter((e) => !e.doubt)].map((e) => {
    const c = e.doubt ? undefined : citations.find((x) => x.doc_id === e.doc_id && (x.page ?? null) === e.page);
    return { page: e.page, chunk: c?.passage_id ?? null, score: c?.match_score ?? null, evidence: e };
  });
}

/** Where the number of `value` stands in a quote from a table and how it is written there (`264.5`, `1,926.1`, `1.926,1`); null when it is
 * not there. A cell that holds only the number wins over one in a name or a year: in `Scope 2 emissions | 2` it is the second 2. */
export function numberInQuote(quote: string, value: unknown): { at: number; text: string } | null {
  if (value === null || value === undefined || value === "" || typeof value === "boolean") return null;
  const wanted = Math.abs(Number(String(value).replace(/,/g, "")));
  if (!Number.isFinite(wanted)) return null;
  const english = (t: string) => Number(t.replace(/,(?=\d{3})/g, ""));
  const german = (t: string) => Number(t.replace(/\.(?=\d{3})/g, "").replace(",", "."));
  const hits = [...quote.matchAll(/(?<![\p{L}\d.,])\d(?:[\d.,]*\d)?/gu)] // the 2 of "CO2" and the 5 of "Note.5" are no numbers
    .map((m) => ({ at: m.index, text: m[0] }))
    .filter(({ text }) => english(text) === wanted || german(text) === wanted);
  const isAlone = ({ at, text }: { at: number; text: string }) => {
    const before = quote.slice(0, at).split(CELL_END).pop();
    const after = quote.slice(at + text.length).split(CELL_END)[0];
    return !/[\p{L}\d]/u.test(`${before}${after}`);
  };
  return hits.find(isAlone) ?? hits.at(-1) ?? null;
}

/** Between two cells of a table: its bar, a new line, or the space `plainTable` leaves. */
const CELL_END = /\||\n| {3}/;

/** A quote from a table: its text has the table's bars in it. */
export const isTableText = (text: string): boolean => text.includes("|");

/** A table's rows without the bars and the ruled line under the head, one space between two cells: how the stored text of a table reads. */
export const plainTable = (text: string): string =>
  text.split("\n").filter((l) => !/^[\s|:-]*-{3}[\s|:-]*$/.test(l)).map((l) => (l.includes("|") ? l.split("|").map((c) => c.trim()).filter(Boolean).join("   ") : l)).join("\n");

/** What the page text says before and after the quote, so the quote sits in its paragraph. */
export function aroundQuote(evidence: EvidenceSpan): [before: string, after: string] {
  const text = evidence.page_text ?? "";
  const quote = evidence.quote ?? "";
  const cut = (from: number, to: number): [string, string] => [decodeEntities(text.slice(0, from)), decodeEntities(text.slice(to))];
  // The span's own offsets place a quote that occurs twice on the page; the first match is the fallback.
  // An older reading holds "R&amp;D" where the quote says "R&D", so both sides are compared decoded.
  const start = evidence.char_start - (evidence.page_start ?? 0);
  const end = start + (evidence.char_end ?? evidence.char_start) - evidence.char_start;
  if (start >= 0 && end > start && decodeEntities(text.slice(start, end)) === decodeEntities(quote)) return cut(start, end);
  const at = text.indexOf(quote);
  return at < 0 ? ["", ""] : cut(at, at + quote.length);
}
