import { DOC_TYPES } from "../../../lib/argusFlow";
import { codeText } from "../../../lib/fieldValue";
import { valueText } from "../companies/ledgerFormat";
import type { Answer, Kind, Use } from "./api";

/** Every kind a document can have, as the Add page offers them. */
export const KINDS: [string, string][] = [
  ...DOC_TYPES.filter(([code]) => code !== "other"),
  ["earnings_transcript", "Earnings call"],
  ["investor_presentation", "Investor presentation"],
  ["product_page", "Product page"],
  ["research_paper", "Research paper"],
  ["other", "Other"],
];
export const kindLabel = (code: string): string => KINDS.find(([c]) => c === code)?.[1] ?? code;

/** The page above a document or a value. */
export const LIBRARY = { label: "Data Library", href: "#/library" };
export const documentHref = (id: string, page?: number | null, mark?: string): string => {
  const query = new URLSearchParams();
  if (page) query.set("page", String(page));
  if (mark) query.set("mark", mark);
  return `#/library/document/${encodeURIComponent(id)}${query.size ? `?${query}` : ""}`;
};
export const valueHref = (id: number): string => `#/library/value/${id}`;

/** Where a result, a list or a user of one is opened; null when it has no page of its own. */
export function hrefOf(use: Pick<Use, "kind" | "id">): string | null {
  const id = encodeURIComponent(use.id);
  if (use.kind === "run") return `#/argus/runs?run=${id}`;
  if (use.kind === "report") return `#/agent?mode=presentation&id=${id}`;
  return use.kind === "company" ? `#/companies/${id}` : null;
}
export function listHref(list: Answer["lists"]["rows"][number]): string | null {
  switch (list.kind) {
    case "Schema": return `#/transition/workbench/${encodeURIComponent(list.id)}`;
    case "Theme map": return `#/rdLab/theme/${encodeURIComponent(list.id)}`;
    case "Portfolio": return `#/portfolios/${encodeURIComponent(list.id)}`;
    case "Argus dataset": return `#/argus/projects/${encodeURIComponent(list.id.split(":")[0])}`;
    case "Company list": return "#/argus/new";
  }
}

/** What stands for a value in a row; a list or a record is named, not printed, and a stored code (`severance_cap`) reads as words. */
export const shownValue = (value: unknown, unit: string | null): string =>
  value == null ? "Not found" : Array.isArray(value) ? `${value.length} entries` : typeof value === "object" ? "Several details" : typeof value === "string" ? codeText(valueText(value, unit)) : valueText(value, unit);

/** One pattern for each word searched for. A figure counts only as a whole one: 3 is not found in 13% or 2030. */
const words = (q: string): string[] =>
  q.split(/\s+/).filter(Boolean).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).map((w) => (/^\d/.test(w) ? `(?<![\\w.,])${w}(?!\\d|[.,]\\d)` : w));

/** A passage without the marks of a heading or a table that its text was stored with. */
export const plain = (text: string): string => text.replace(/^#+\s+/gm, "").replace(/\s*\|[\s|-]*/g, " ").trim();

/** The sentence of a passage that holds most of the words searched for: that is what the page marks. */
export function bestSentence(text: string, q: string): string {
  const sentences = plain(text).split(/(?<=[.!?])\s+(?=[A-Z“"])/);
  const score = (s: string) => words(q).filter((w) => new RegExp(w, "i").test(s)).length;
  return sentences.reduce((best, s) => (score(s) > score(best) ? s : best)).slice(0, 400);
}

/** The parts of a passage, with every word searched for marked. */
export function markedWords(text: string, q: string): { text: string; marked: boolean }[] {
  const wanted = words(q);
  if (!wanted.length) return [{ text, marked: false }];
  return text.split(new RegExp(`(${wanted.join("|")})`, "i")).map((part, i) => ({ text: part, marked: i % 2 === 1 })).filter((p) => p.text);
}

/** The text cut into plain and marked parts; `mark` is found whatever the line breaks and capitals. */
export function markedParts(text: string, mark: string): { text: string; marked: boolean }[] {
  const pattern = mark.trim().split(/\s+/).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("\\s+");
  const at = pattern ? new RegExp(pattern, "i").exec(text) : null;
  if (!at) return [{ text, marked: false }];
  return [
    { text: text.slice(0, at.index), marked: false },
    { text: at[0], marked: true },
    { text: text.slice(at.index + at[0].length), marked: false },
  ].filter((p) => p.text);
}

const count = (n: number, one: string, many: string) => `${n.toLocaleString("en")} ${n === 1 ? one : many}`;
export const counted: Record<Kind, (n: number) => string> = {
  documents: (n) => count(n, "document", "documents"),
  values: (n) => count(n, "value", "values"),
  results: (n) => count(n, "result", "results"),
  lists: (n) => count(n, "list", "lists"),
};

/** A field that has no name of its own stands as its code (`severance_cap`): shown as words. */
export const fieldWords = (field: string): string => /^[a-z0-9]+(_[a-z0-9]+)+$/.test(field) ? field.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase()) : field;

const ACRONYMS = new Set(["eu", "esg", "ghg", "co2", "tcfd", "csrd", "sfdr", "sec", "us", "uk"]);
/** `short_term` or `base-salary` as words: `Short term`, `Base salary`; known acronyms in capitals. Text with spaces stays as it is. */
function slugWords(slug: string): string {
  const words = slug.split(/[_-]/).map((w) => (ACRONYMS.has(w.toLowerCase()) ? w.toUpperCase() : w));
  return words.join(" ").replace(/^./, (c) => c.toUpperCase());
}
const SLUG = /^[a-z0-9]+([_-][a-z0-9]+)+$/;

/** A stored text value as words (`eu_taxonomy` → `EU taxonomy`); a sentence stays as it is. */
export const valueWords = (text: string): string => (SLUG.test(text) ? slugWords(text) : text);

/** What a value is about within its field, as words: `object:pay_component:base-salary` is `Base salary`; a bare key such as `r10` says nothing and is left out.
 * Any other text, a sentence with a colon in it too, stays as it is. */
export function entryWords(basis: string): string {
  const named = basis.startsWith("object:") ? basis.slice("object:".length).split(":").pop() ?? "" : basis;
  if (/^[a-z]{1,2}\d+$/i.test(named)) return "";
  return basis.startsWith("object:") && SLUG.test(named) ? slugWords(named) : named;
}
